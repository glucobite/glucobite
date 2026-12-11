"""Životnost CGM senzoru — ČISTÝ výpočet „kolik dní zbývá" (vč. přetečení).

Bez DB a bez FastAPI → běží i s ``pytest --noconftest`` (stejně jako
test_iob_model.py). Kryje pravidla z
``docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md``:

  * výchozí délky Libre 2 Plus 15 / Libre 3 14 / Dexcom ONE+ 10,
  * konzervativní zaokrouhlení zbývajících dní (dolů),
  * **přetečení = stav `overdue`, který NEZMIZÍ** (karta zežloutne s textem
    „možná jsi zapomněl zaznamenat výměnu"),
  * prahy notifikací 2 dny / 1 den předem.
"""
from datetime import datetime, timedelta, timezone

import pytest

from services.sensor_lifetime import (
    DEFAULT_DURATION_DAYS,
    DEXCOM_GRACE_HOURS,
    FALLBACK_DURATION_DAYS,
    MAX_DURATION_DAYS,
    MIN_DURATION_DAYS,
    WARN_DAYS,
    clamp_duration_days,
    default_duration_days,
    evaluate,
    family_of,
    notification_times,
)

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)


# ── výchozí délky (návrh §4) ────────────────────────────────────────────────
def test_default_durations_match_design():
    assert DEFAULT_DURATION_DAYS["libre2plus"] == 15
    assert DEFAULT_DURATION_DAYS["libre3"] == 14
    assert DEFAULT_DURATION_DAYS["dexcom_one_plus"] == 10


def test_default_duration_unknown_type_falls_back():
    assert default_duration_days("nesmysl") == FALLBACK_DURATION_DAYS
    assert default_duration_days(None) == FALLBACK_DURATION_DAYS
    assert default_duration_days("  LIBRE3  ") == 14  # case/whitespace insensitive


# ── clamp uživatelského vstupu ──────────────────────────────────────────────
@pytest.mark.parametrize(
    "raw,expected",
    [
        (15, 15),
        (0, MIN_DURATION_DAYS),      # 0 by znamenalo „konec v okamžiku nasazení"
        (-5, MIN_DURATION_DAYS),
        (999, MAX_DURATION_DAYS),
        (14.4, 14),
        ("14", 14),
        (None, FALLBACK_DURATION_DAYS),
        ("blbost", FALLBACK_DURATION_DAYS),
    ],
)
def test_clamp_duration_days(raw, expected):
    assert clamp_duration_days(raw) == expected


# ── normální odpočet ────────────────────────────────────────────────────────
def test_remaining_days_counts_down():
    started = NOW - timedelta(days=3)
    life = evaluate(started, 15, now=NOW)
    assert life.duration_days == 15
    assert life.ends_at == started + timedelta(days=15)
    assert life.remaining_days == 12
    assert life.overdue_days == 0
    assert life.state == "ok"
    assert not life.is_overdue


def test_remaining_days_rounds_down_conservatively():
    """11,9 dne zbývá → hlásíme 11, ne 12. Podle toho se balí náhradní senzor."""
    started = NOW - timedelta(days=3, hours=2)
    life = evaluate(started, 15, now=NOW)
    assert life.remaining_days == 11
    assert life.state == "ok"


def test_state_ending_at_warn_threshold():
    started = NOW - timedelta(days=13)
    life = evaluate(started, 15, now=NOW)  # zbývají přesně 2 dny
    assert life.remaining_days == WARN_DAYS
    assert life.state == "ending"


def test_state_ending_last_hours():
    started = NOW - timedelta(days=14, hours=20)
    life = evaluate(started, 15, now=NOW)  # zbývají 4 hodiny
    assert life.remaining_days == 0
    assert life.state == "ending"
    assert life.remaining_seconds == pytest.approx(4 * 3600)


# ── PŘETEČENÍ — karta nesmí zmizet ──────────────────────────────────────────
def test_overflow_reports_overdue_not_zero_state():
    """Senzor běží déle, než měl → `overdue` (ne „ok", ne prázdno)."""
    started = NOW - timedelta(days=18)
    life = evaluate(started, 15, now=NOW)
    assert life.state == "overdue"
    assert life.is_overdue
    assert life.remaining_days == 0
    assert life.overdue_days == 3
    assert life.remaining_seconds < 0


def test_overflow_first_hour_already_overdue():
    """Hodinu po expiraci už hlásíme přetečení (radši dřív než později)."""
    started = NOW - timedelta(days=15, hours=1)
    life = evaluate(started, 15, now=NOW)
    assert life.state == "overdue"
    assert life.overdue_days == 1  # ceil → „už 1 den navíc"


def test_exact_expiry_moment_is_overdue():
    started = NOW - timedelta(days=15)
    life = evaluate(started, 15, now=NOW)
    assert life.state == "overdue"
    assert life.overdue_days == 0


def test_overflow_survives_absurd_duration_input():
    """I nesmyslná délka se ošetří clampem — nikdy výjimka, nikdy dělení nulou."""
    life = evaluate(NOW - timedelta(days=40), 0, now=NOW)
    assert life.duration_days == MIN_DURATION_DAYS
    assert life.state == "overdue"


# ── zpětné zadání + naivní čas ──────────────────────────────────────────────
def test_backdated_start_is_supported():
    """Uživatel zadá výměnu zpětně („včera ráno") — odpočet z toho vychází."""
    started = NOW - timedelta(days=1)
    life = evaluate(started, 10, now=NOW)
    assert life.remaining_days == 9
    assert life.state == "ok"


def test_naive_datetime_treated_as_utc():
    naive = (NOW - timedelta(days=1)).replace(tzinfo=None)
    life = evaluate(naive, 10, now=NOW)
    assert life.started_at.tzinfo is not None
    assert life.remaining_days == 9


def test_future_start_never_negative_days():
    """Překlep v čase (senzor „nasazen zítra") nesmí rozbít zobrazení.

    Konec = start + životnost, takže odpočet je o den delší — hlavní věc je,
    že nevznikne záporný počet dní ani falešné `overdue`.
    """
    life = evaluate(NOW + timedelta(days=1), 10, now=NOW)
    assert life.remaining_days == 11
    assert life.overdue_days == 0
    assert life.state == "ok"


# ── ROZDÍL „O DEN": 24h bloky vs. kalendář (2026-08) ────────────────────────
# Uživatel hlásil, že mu appka ukazuje jinou dobu do výměny, než si spočítá —
# „třeba i o den". Odpočet jede v celých 24h blocích a zaokrouhluje DOLŮ,
# kdežto člověk počítá podle data konce po kalendářních dnech. Tyhle testy
# hlídají, že se rozdíl dá vysvětlit (vedle dní jsou k dispozici i hodiny)
# a že se dny NIKDY nezaokrouhlují nahoru.
def test_remaining_hours_complements_days_at_the_break_point():
    """Zbývá 1 d 22 h: dny říkají 1, člověk podle kalendáře napočítá 2.

    Přesně tady vzniká hlášený rozdíl. Klient proto musí mít i hodiny —
    jinak nemá z čeho složit „zbývá 1 den a 22 h".
    """
    life = evaluate(NOW - timedelta(days=8, hours=2), 10, now=NOW)
    assert life.remaining_days == 1
    assert life.remaining_hours == 46  # 1 d 22 h, ne 24
    assert life.remaining_hours - life.remaining_days * 24 == 22
    assert life.state == "ending"


def test_half_day_left_is_zero_days_but_still_ending():
    """Zbývá 0,5 dne → 0 dní / 12 h a pořád `ending`, nikdy `overdue`."""
    life = evaluate(NOW - timedelta(days=9, hours=12), 10, now=NOW)
    assert life.remaining_days == 0
    assert life.remaining_hours == 12
    assert life.state == "ending"
    assert not life.is_overdue


def test_one_and_half_day_left_never_rounds_up():
    """Zbývá 1,5 dne → 1 den (dolů). Nahoru by appka slíbila víc, než má."""
    life = evaluate(NOW - timedelta(days=8, hours=12), 10, now=NOW)
    assert life.remaining_days == 1
    assert life.remaining_hours == 36


def test_sensor_applied_just_before_midnight_keeps_wall_time():
    """Nasazeno 23:40 → konec je 23:40, ne o půlnoci.

    Konec se počítá ABSOLUTNĚ (N × 24 h), takže „poslední den" senzoru zasahuje
    do dalšího kalendářního dne — proto se konec v UI ukazuje i s hodinou.
    """
    started = datetime(2026, 8, 6, 23, 40, tzinfo=timezone.utc)
    life = evaluate(started, 10, now=datetime(2026, 8, 16, 20, 0, tzinfo=timezone.utc))
    assert life.ends_at == datetime(2026, 8, 16, 23, 40, tzinfo=timezone.utc)
    assert life.remaining_days == 0
    assert life.remaining_hours == 3
    assert life.state == "ending"


def test_elapsed_time_is_absolute_not_calendar():
    """Konec = start + N × 24 h. Pojistka proti „opravě" na kalendářní dny.

    Kalendářní počítání by na podzimním přechodu letního času slíbilo hodinu,
    kterou senzor nemá — a to je ten směr chyby, po kterém člověk zůstane
    bez senzoru.
    """
    started = datetime(2026, 10, 20, 0, 30, tzinfo=timezone.utc)
    life = evaluate(started, 10, now=started)
    assert (life.ends_at - life.started_at) == timedelta(hours=240)


# ── Dexcom vs Libre: nesmí se prohodit životnosti ───────────────────────────
def test_dexcom_never_gets_libre_lifetime():
    """Dexcom 10 dní, Libre 14–15 — záměna by byla chyba o 4–5 DNÍ."""
    for key in ("dexcom", "dexcom_one_plus", "dexcom_g6", "dexcom_g7"):
        assert default_duration_days(key) == 10, key
    for key in ("libre2", "libre3"):
        assert default_duration_days(key) == 14, key
    for key in ("libre2plus", "libre3plus"):
        assert default_duration_days(key) == 15, key


def test_dexcom_grace_is_documented_but_not_counted():
    """Grace period se do odpočtu NEPŘIČÍTÁ (jinak slíbíme půl dne navíc)."""
    started = NOW - timedelta(days=10)
    life = evaluate(started, 10, now=NOW)
    assert life.state == "overdue"  # ne „ještě 12 h grace"
    assert life.ends_at == started + timedelta(days=10)
    assert DEXCOM_GRACE_HOURS == 12


# ── notifikace s předstihem ─────────────────────────────────────────────────
def test_notification_times_two_and_one_day_before():
    started = NOW
    times = notification_times(started, 15)
    assert [days for days, _ in times] == [2, 1]
    ends = started + timedelta(days=15)
    assert times[0][1] == ends - timedelta(days=2)
    assert times[1][1] == ends - timedelta(days=1)


def test_notification_times_skip_threshold_longer_than_lifetime():
    """Životnost 1 den → předstih 2 dny by padl před nasazení; vyhodíme ho."""
    times = notification_times(NOW, 1)
    assert times == []


# ── rodina senzoru (souběžné senzory, 8/2026) ───────────────────────────────
# Podle tohohle dělení se pozná, KTERÝ z dvou souběžně běžících senzorů se
# vyměňuje a na který se vztahuje detekce z LibreLinkUp. Dvojník mobilního
# ``SensorSessionService.familyOf`` — obě strany musí dávat totéž.
def test_family_of_splits_libre_and_dexcom():
    for key in ("libre2plus", "libre3", "libre3plus", "libre2", "LIBRE2PLUS"):
        assert family_of(key) == "libre", key
    for key in ("dexcom_one_plus", "dexcom_g6", "dexcom_g7", "dexcom", "  Dexcom "):
        assert family_of(key) == "dexcom", key


def test_family_of_unknown_is_none():
    """Neznámý/prázdný typ = „nevím" → nesmí se tvářit jako konkrétní zdroj."""
    for key in (None, "", "   ", "none", "nesmysl"):
        assert family_of(key) is None, key


def test_every_catalog_type_has_a_family():
    """Každý typ z katalogu délek musí jít zařadit — jinak by u dvou senzorů
    nešlo poznat, který se vyměňuje."""
    for key in DEFAULT_DURATION_DAYS:
        # ⭐ 27. 10. 2026 (SYAI-1): třetí rodina `syai` (senzor `syai_tag`).
        assert family_of(key) in ("libre", "dexcom", "syai"), key
