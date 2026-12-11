"""PER-PACIENTSKÝ DOHLED — testy bez databáze (2026-08-31).

Celá rozhodovací logika (``services/patient_ops_service``) je schválně
napsaná jako **čisté funkce**, takže se dá otestovat bez PostgreSQL. To není
kosmetika: pravidlo „u cizího pacienta si výpadku nevšimne nikdo" musí jít
ověřit i tam, kde testovací DB není (a hlavně rychle, při každé změně prahů).

Čtyři věci, které tenhle soubor hlídá:

1. ⛔ **Do dohledu neuteče zdravotní údaj.** Kontrola je STRUKTURÁLNÍ
   (reflexe nad schématem, modelem i výstupem), ne „přečti si to očima".
2. **Stavy se nesmí splést mezi pacienty.**
3. **Chybějící tep JE nález**, ne prázdné políčko.
4. ⛔ **Krátký výpadek nebudí, dlouhý noční ano.** Poplach, který chodí každou
   noc, se za týden ignoruje — a pak proteče ten skutečný.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os

# Musí být PŘED importem `config` — settings je singleton čtoucí env při vzniku.
# (Pod `tests/conftest.py` už jsou nastavené; tohle je pro samostatný běh.)
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from models.device_monitor_heartbeat import DeviceMonitorHeartbeat  # noqa: E402
from schemas.monitor_heartbeat import MonitorHeartbeatIn  # noqa: E402
from services.patient_ops_service import (  # noqa: E402
    Thresholds,
    evaluate_patient,
    is_night,
    is_service_account,
    max_gap_seconds,
    night_window,
    pseudonym,
    service_account_emails,
    split_service_accounts,
    worst_state,
)

PRAGUE = ZoneInfo("Europe/Prague")
TH = Thresholds()


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _healthy_hb(now: datetime, **overrides) -> dict:
    base = {
        "received_at": now - timedelta(minutes=5),
        "monitoring_enabled": True,
        "fgs_running": True,
        "last_cycle_fgs_at": now - timedelta(minutes=3),
        "last_cycle_wm_at": now - timedelta(minutes=12),
        "last_cycle_fg_at": None,
        "last_reading_measured_at": now - timedelta(minutes=4),
        "last_reading_source": "dexcom_g7",
        "last_push_success_at": now - timedelta(minutes=4),
        "consecutive_failures": 0,
        "last_error_code": None,
        "last_error_at": None,
        "backend_token_fault_code": None,
        "watchdog_armed_for": now + timedelta(minutes=40),
        "watchdog_last_fired_at": None,
        "watchdog_fired_count": 0,
        "perm_notifications": True,
        "perm_battery_unrestricted": True,
        "perm_exact_alarms": True,
        "perm_dnd_policy": True,
        "dnd_bypass_active": True,
        "alarm_low_enabled": True,
        "alarm_high_enabled": True,
        "alarm_signal_loss_enabled": True,
        "cgm_source": "dexcom",
        "cgm_source_connected": True,
        # 🪤🪤 22. 9. 2026: TOHLE POLE TU CHYBĚLO — a brána na celou
        # sadu to chytila při prvním běhu po zapnutí `hc_permissions_unknown`.
        #
        # Fixtura se jmenuje `_healthy_hb` = **zdravý** tep. Tvrdí o sobě, že
        # běží na `app_version` **1.42.0** — tedy na appce, která
        # `hc_permissions_granted` posílat UMÍ (od 1.12.0). A přesto ho
        # neposílala. ⇒ Nové pravidlo ji správně označilo za ❔ `unknown`.
        #
        # ⭐⭐ ⛔ TO NENÍ „oprava červené změnou testu". Fixtura **lhala**:
        # předstírala moderní telefon, který mlčí o oprávnění — a takový
        # telefon ⛔ **není zdravý**, je to přesně ten případ, kvůli kterému
        # `hc_permissions_unknown` vzniklo.
        # ⭐⭐ *Sdílená „zdravá" fixtura zastará potichu — každé nové pole,
        #   které do ní nikdo nedoplní, ji dělá o kousek méně zdravou.*
        # 🔒 Proti opakování hlídá `test_zdrava_fixtura_zna_VSECHNA_tristavova_pole`.
        "hc_permissions_granted": True,
        "app_version": "1.42.0+142",
        "os_name": "android",
        "os_sdk": 36,
    }
    base.update(overrides)
    return base


def _series(end: datetime, *, minutes_back: int, step_min: int = 5) -> list[datetime]:
    """Hustá CGM řada končící v ``end``."""
    return [
        end - timedelta(minutes=offset)
        for offset in range(0, minutes_back + 1, step_min)
    ]


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⛔ ŽÁDNÁ ZDRAVOTNÍ DATA — strukturálně, ne očima
# ═══════════════════════════════════════════════════════════════════════════


def test_heartbeat_schema_has_no_float_fields():
    """Glykémie/sacharidy/dávky jsou v celé aplikaci ``float``. Když v kontraktu
    tepu žádné desetinné pole není, nemá zdravotní údaj kudy projít — a tenhle
    test to udrží i po budoucím rozšíření schématu."""
    offenders = [
        name
        for name, field in MonitorHeartbeatIn.model_fields.items()
        if "float" in str(field.annotation).lower()
    ]
    assert offenders == [], f"Do tepu se dostalo desetinné pole: {offenders}"


def test_heartbeat_model_has_no_float_columns():
    offenders = [
        column.name
        for column in DeviceMonitorHeartbeat.__table__.columns
        if column.type.__class__.__name__.lower() in {"float", "numeric", "real", "double"}
    ]
    assert offenders == [], f"Do tabulky tepu se dostal desetinný sloupec: {offenders}"


def test_heartbeat_rejects_unknown_field():
    """``extra="forbid"`` — omylem přibalená glykémie shodí CELÝ request (422),
    neuloží se nic. Fail-closed je tu správně: ztráta tepu nikoho neohrozí,
    tichý průnik zdravotního údaje ano."""
    with pytest.raises(ValidationError):
        MonitorHeartbeatIn(device_id="abcd1234", glucose_value=5.4)


def test_heartbeat_rejects_naive_timestamp():
    with pytest.raises(ValidationError):
        MonitorHeartbeatIn(device_id="abcd1234", sent_at=datetime(2026, 8, 31, 2, 0))


def _walk(value, path="$"):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _walk(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk(item, f"{path}[{index}]")
    else:
        yield path, value


def test_patient_payload_has_no_floats():
    """Nejsilnější pojistka: v CELÉM výstupu per pacienta není jediné desetinné
    číslo. Kdyby někdo do řezu přidal ``last_value`` nebo průměr glykémie,
    spadne to tady — bez ohledu na to, jak se pole jmenuje."""
    now = _utc(2026, 8, 31, 3, 0)
    patient = evaluate_patient(
        now=now,
        label="P-test",
        cgm_last_at=now - timedelta(minutes=6),
        night_timestamps=_series(now, minutes_back=300),
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    floats = [
        (path, value)
        for path, value in _walk(patient)
        if isinstance(value, float) and not isinstance(value, bool)
    ]
    assert floats == [], f"Do per-pacientského řezu prosákla desetinná čísla: {floats}"


def test_pseudonym_is_stable_and_hides_user_id():
    label_a, label_b = pseudonym(1, "s"), pseudonym(2, "s")
    assert label_a == pseudonym(1, "s")          # stabilní napříč requesty
    assert label_a != label_b                    # neslévá pacienty
    assert pseudonym(1, "s") != pseudonym(1, "jina-sul")  # sůl se opravdu použije
    assert label_a.startswith("P-") and len(label_a) == 8


# ═══════════════════════════════════════════════════════════════════════════
# 2) NOC V LOKÁLNÍM ČASE + MĚŘENÍ DÍRY
# ═══════════════════════════════════════════════════════════════════════════


def test_night_window_uses_local_time_not_utc():
    """V létě je Praha UTC+2. Kdyby se noc počítala v UTC, hlídali bychom
    okno posunuté o dvě hodiny — tedy jinou noc, než ve které pacient spal."""
    now = _utc(2026, 8, 31, 9, 0)  # 11:00 v Praze, noc už skončila
    start, end = night_window(now, tz=PRAGUE, start_hour=22, end_hour=8)
    assert start == _utc(2026, 8, 30, 20, 0)   # 22:00 CEST
    assert end == _utc(2026, 8, 31, 6, 0)      # 08:00 CEST


def test_night_window_is_clipped_while_night_is_still_running():
    """Okno nesmí sahat do budoucnosti — jinak by „díra do konce noci"
    vyrobila poplach z ničeho hned po půlnoci."""
    now = _utc(2026, 8, 31, 1, 0)  # 03:00 v Praze
    start, end = night_window(now, tz=PRAGUE)
    assert start == _utc(2026, 8, 30, 20, 0)
    assert end == now


def test_is_night_wraps_around_midnight():
    assert is_night(_utc(2026, 8, 31, 1, 0), tz=PRAGUE) is True    # 03:00
    assert is_night(_utc(2026, 8, 31, 12, 0), tz=PRAGUE) is False  # 14:00
    assert is_night(_utc(2026, 8, 30, 21, 0), tz=PRAGUE) is True   # 23:00


def test_max_gap_counts_edges_not_just_spacing():
    start, end = _utc(2026, 8, 30, 20, 0), _utc(2026, 8, 31, 6, 0)
    # Prázdná noc = celé okno je jedna díra (jinak by vypadala zdravěji než
    # noc s jedním výpadkem).
    assert max_gap_seconds([], start, end) == 10 * 3600
    # Poslední bod ve 22:00 a pak nic → díra až do konce okna.
    assert max_gap_seconds([_utc(2026, 8, 30, 20, 0)], start, end) == 10 * 3600
    # Díra uprostřed.
    stamps = [start, _utc(2026, 8, 31, 2, 0), end]
    assert max_gap_seconds(stamps, start, end) == 6 * 3600


# ═══════════════════════════════════════════════════════════════════════════
# 2b) 🔒 ZDRAVÁ FIXTURA MUSÍ ZŪSTAT ZDRAVÁ
# ═══════════════════════════════════════════════════════════════════════════


def test_zdrava_fixtura_zna_VSECHNA_tristavova_pole():
    """🪤🪤 Pojistka proti tomu, co se stalo 22. 9. 2026.

    Každé nové třístavové pole (`… is None` ⇒ ❔) udělá ze staré
    `_healthy_hb` tep, který už **není zdravý** — a pozná se to až tím,
    že spadne úplně jiný test o pacientech.

    ⭐⭐ *Dva seznamy téže věci se vždycky rozejdou.* Tenhle test je
    ten most: pročte základní fixturu, **spustí hodnocení** a žádá,
    aby zdravý telefon neměl ⛔ **žádný** nález a ⛔ **žádný** ❔ stav.

    ⭐ Když tohle zervená, ⛔ **neopravuj to vyhozením tvrzení** — doplň
    chybějící pole do `_healthy_hb`. Hláška níž ti řekne které.
    """
    now = _utc(2026, 8, 31, 1, 0)
    vysledek = evaluate_patient(
        now=now,
        label="P-fixtura",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    assert vysledek["reasons"] == [], (
        "⛔ `_healthy_hb` už ⛔ NENÍ zdravý tep — hodnocení u něj našlo: "
        f"{vysledek['reasons']}. ⭐ Přibylo nové pole a do fixtury se "
        "⛔ nedoplnilo. Doplň ho (ať třístavová logika má co měřit), "
        "⛔ NEmaž tenhle test."
    )
    assert vysledek["state"] == "ok", (
        f"⛔ Zdravý tep dal stav `{vysledek['state']}` místo `ok`."
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2c) 🪤 HEALTH CONNECT: TŘI STAVY — MĚŘÍ SE VĚTEV, ⛔ NE POMOCNÍK
# ═══════════════════════════════════════════════════════════════════════════


def _hc(now, granted, verze="1.42.0+142"):
    """Zdravý tep s dosazeným `hc_permissions_granted` a verzí appky.

    🩺 B7 (30. 9. 2026): pacient Health Connect POUŽÍVÁ (`hc_expected=True`)
    — jinak nálezy HC nevznikají vůbec (`test_b7_hc_volitelny_2026_09_30.py`).
    """
    return evaluate_patient(
        now=now,
        label="P-hc",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=_healthy_hb(now, hc_permissions_granted=granted, app_version=verze),
        thresholds=TH,
        hc_expected=True,
    )


def test_hc_TRUE_nedava_zadny_nalez():
    """🪤🪤 PŘESNĚ TENHLE PŘÍPAD BYL 22. 9. 2026 ROZBITÝ.

    Původní kód měl `elif _appka_umi_hc_pole(…)` bez `is None`.
    `elif` chytá všechno, co ⛔ není `False` — tedy i **`True`**.
    ⇒ Telefon, který oprávnění **má**, dostával ❔ „nevíme".

    ⭐⭐ *U třístavového pole se `elif` chová jako „všechno ostatní" —
    a „všechno ostatní" zahrnuje i tu dobrou třetinu.*
    """
    v = _hc(_utc(2026, 8, 31, 1, 0), True)
    assert "hc_permissions_unknown" not in v["reasons"], (
        "⛔ Telefon, který oprávnění MÁ, dostal ❔ „nevíme“. "
        "⭐ Chybí `is None` ve větvi — `elif` sám nestačí."
    )
    assert "hc_permissions_missing" not in v["reasons"]
    assert v["state"] == "ok"


def test_hc_FALSE_je_degraded():
    """⛔ Prokazatelně chybí ⇒ vidět ano, budit ne."""
    v = _hc(_utc(2026, 8, 31, 1, 0), False)
    assert "hc_permissions_missing" in v["reasons"]
    assert "hc_permissions_unknown" not in v["reasons"]
    assert v["state"] == "degraded"


def test_hc_NONE_na_nove_appce_je_NEVIME():
    """❔ Umí to poslat a neposlala ⇒ skutečná nevědomost."""
    v = _hc(_utc(2026, 8, 31, 1, 0), None)
    assert "hc_permissions_unknown" in v["reasons"]
    assert v["state"] == "unknown"


def test_hc_NONE_na_STARE_appce_MLCI():
    """⭐⭐ *Každé tvrzení o NEPŘÍTOMNOSTI potřebuje napřed důkaz, že se
    dívalo na něco neprázdného.*

    APK 1.9.0 pole poslat ⛔ NEUMÍ — jeho mlčení ⛔ není nevědomost,
    je to očekávané ticho. ⛔ Žádný nález.
    """
    v = _hc(_utc(2026, 8, 31, 1, 0), None, verze="1.9.0+15")
    assert v["reasons"] == [], (
        f"⛔ Stará appka dostala nález {v['reasons']} kvůli poli, které "
        f"⛔ neumí poslat. To je pláný poplach na celé kohortě."
    )
    assert v["state"] == "ok"


# ═══════════════════════════════════════════════════════════════════════════
# 3) STAVY SE NESMÍ SPLÉST MEZI PACIENTY
# ═══════════════════════════════════════════════════════════════════════════


def test_two_patients_do_not_share_state():
    """⭐ Přesně ten nález, kvůli kterému tohle vzniklo: globální
    ``func.max()`` bez filtru na uživatele. Uživateli A tečou data, uživateli B
    ne — a karta svítí zeleně."""
    now = _utc(2026, 8, 31, 1, 0)  # 03:00 v Praze, noc
    healthy = evaluate_patient(
        now=now,
        label="P-aaa",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    dead = evaluate_patient(
        now=now,
        label="P-bbb",
        cgm_last_at=now - timedelta(hours=5),
        night_timestamps=[now - timedelta(hours=5)],
        heartbeat=_healthy_hb(now, received_at=now - timedelta(hours=5)),
        thresholds=TH,
    )
    assert healthy["state"] == "ok"
    assert dead["state"] == "critical"
    assert "cgm_gap_night_now" in dead["reasons"]
    assert "heartbeat_stale" in dead["reasons"]
    # Nejhorší z kohorty se propíše nahoru, ale zdravý pacient zůstane zdravý.
    assert worst_state([healthy, dead]) == "critical"
    assert healthy["reasons"] == []


# ═══════════════════════════════════════════════════════════════════════════
# 4) CHYBĚJÍCÍ TEP JE NÁLEZ
# ═══════════════════════════════════════════════════════════════════════════


def test_missing_heartbeat_is_a_finding_not_a_blank():
    now = _utc(2026, 8, 31, 1, 0)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=None,          # starší APK bez hlášení
        thresholds=TH,
    )
    assert result["state"] == "degraded"
    assert "heartbeat_never" in result["reasons"]
    assert result["heartbeat"]["supported"] is False


def test_stale_heartbeat_is_critical_even_when_cgm_flows():
    """Server může dostávat CGM z vlastního polleru (Dexcom Share / LLU), takže
    „tečou data" NEznamená „telefon žije". Právě tenhle rozdíl rozhoduje o tom,
    jestli v noci zazvoní alarm — ten se vyhodnocuje NA TELEFONU."""
    now = _utc(2026, 8, 31, 1, 0)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=_healthy_hb(now, received_at=now - timedelta(hours=4)),
        thresholds=TH,
    )
    assert result["state"] == "critical"
    assert "heartbeat_stale" in result["reasons"]


def test_never_started_is_not_an_alarm():
    now = _utc(2026, 8, 31, 1, 0)
    result = evaluate_patient(
        now=now, label="P-x", cgm_last_at=None, night_timestamps=[],
        heartbeat=None, thresholds=TH,
    )
    assert result["state"] == "not_started"
    assert result["reasons"] == ["never_reported"]


# ═══════════════════════════════════════════════════════════════════════════
# 5) ⛔ ANTI-SPAM: krátký výpadek nebudí, dlouhý noční ano
# ═══════════════════════════════════════════════════════════════════════════


def test_short_outage_does_not_raise_alarm():
    """40 minut bez dat v noci = sprcha / přendání senzoru / výtah.
    ŽLUTÁ na obrazovce ano, notifikace NE."""
    now = _utc(2026, 8, 31, 1, 0)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=40),
        night_timestamps=_series(now - timedelta(minutes=40), minutes_back=120),
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    assert result["state"] == "degraded"
    assert "cgm_gap_short" in result["reasons"]
    assert "cgm_gap_night_now" not in result["reasons"]


def test_long_night_outage_raises_alarm():
    now = _utc(2026, 8, 31, 1, 0)  # 03:00 Praha
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(hours=4),
        night_timestamps=[now - timedelta(hours=4)],
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    assert result["state"] == "critical"
    assert "cgm_gap_night_now" in result["reasons"]


def test_same_gap_in_daytime_is_only_degraded():
    """Ve dne je člověk vzhůru a výpadku si všimne sám → volnější práh.
    Stejná díra, jiná doba, jiná naléhavost."""
    now = _utc(2026, 8, 31, 12, 0)  # 14:00 Praha
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(hours=4),
        night_timestamps=_series(_utc(2026, 8, 31, 6, 0), minutes_back=600),
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    assert result["state"] == "degraded"
    assert "cgm_gap_short" in result["reasons"]
    assert "cgm_gap_now" not in result["reasons"]


def test_last_night_gap_is_visible_in_the_morning_but_does_not_page():
    """⭐ „Ráno se podívám na jednu obrazovku." Noční díra MUSÍ být vidět —
    ale budit kvůli události, která už skončila, by po týdnu vedlo k tomu, že
    se poplachy ignorují."""
    now = _utc(2026, 8, 31, 7, 0)  # 09:00 Praha, po noci
    night_end = _utc(2026, 8, 31, 6, 0)
    # Data do 23:00 místní (21:00 UTC), pak díra až do konce noci.
    stamps = _series(_utc(2026, 8, 30, 21, 0), minutes_back=60)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),  # ráno už zase teče
        night_timestamps=stamps,
        heartbeat=_healthy_hb(now),
        thresholds=TH,
    )
    assert result["state"] == "degraded"          # ⛔ NE critical → žádná notifikace
    assert "cgm_gap_last_night" in result["reasons"]
    assert result["cgm"]["night_max_gap_seconds"] >= 3 * 3600
    assert result["night_window"]["end"] == night_end.isoformat().replace("+00:00", "Z")


# ═══════════════════════════════════════════════════════════════════════════
# 6) OPRÁVNĚNÍ — alarm, který nezazvoní, je alarm, který neexistuje
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "override,expected_reason",
    [
        ({"perm_notifications": False}, "notifications_denied"),
        ({"monitoring_enabled": False}, "monitoring_disabled"),
        ({"alarm_low_enabled": False}, "low_alarm_off"),
        ({"backend_token_fault_code": "no_token"}, "backend_token_fault"),
    ],
)
def test_alarm_blocking_states_are_critical(override, expected_reason):
    now = _utc(2026, 8, 31, 1, 0)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=_healthy_hb(now, **override),
        thresholds=TH,
    )
    assert result["state"] == "critical"
    assert expected_reason in result["reasons"]


@pytest.mark.parametrize(
    "override,expected_reason",
    [
        ({"perm_exact_alarms": False}, "exact_alarms_denied"),
        ({"perm_battery_unrestricted": False}, "battery_optimized"),
        ({"dnd_bypass_active": False}, "dnd_may_silence"),
        ({"fgs_running": False}, "fgs_not_running"),
        ({"watchdog_armed_for": None}, "watchdog_not_armed"),
    ],
)
def test_degrading_states_are_visible_but_do_not_page(override, expected_reason):
    now = _utc(2026, 8, 31, 1, 0)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=_healthy_hb(now, **override),
        thresholds=TH,
    )
    assert result["state"] == "degraded"
    assert expected_reason in result["reasons"]


def test_watchdog_fired_is_reported():
    """Pojistka mrtvého muže vystřelila = sběr dat se prokazatelně zastavil.
    I když je teď zase všechno v pořádku, majitel to musí ráno vidět."""
    now = _utc(2026, 8, 31, 7, 0)
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=600),
        heartbeat=_healthy_hb(now, watchdog_last_fired_at=now - timedelta(hours=5), watchdog_fired_count=1),
        thresholds=TH,
    )
    assert "watchdog_fired_recently" in result["reasons"]
    assert result["watchdog"]["fired_count"] == 1


def test_unknown_is_never_reported_as_healthy():
    """Pozitivní detekce: co se neohlásilo jako zdravé, není zdravé."""
    now = _utc(2026, 8, 31, 1, 0)
    unknown_hb = {"received_at": now - timedelta(minutes=5)}  # samé None
    result = evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=unknown_hb,
        thresholds=TH,
    )
    assert result["state"] != "ok"


# ═══════════════════════════════════════════════════════════════════════════
# KDO JE PACIENT (2026-08-31)
#
# V produkci byly dva účty se stejným `created_via='seed'`: majitel (pacient)
# a servisní účet dohledu. Ten druhý se vypisoval jako pacient „Ještě nezačal"
# a zbarvoval celou platformu. ⛔ Poplach, který je špatně hned první den, se
# do třetího dne naučí uživatel ignorovat — a pak mu proteče ten skutečný.
#
# Definice: pacient = účet, u kterého OČEKÁVÁME, že bude používat mobilní
# appku. Dva explicitní zdroje pravdy (`created_via='service'` a seznam
# e-mailů v configu), fail-safe směr = při nejistotě PACIENT.
# ═══════════════════════════════════════════════════════════════════════════

SERVICE = ["admin@dohled.example.com"]


def test_seed_account_is_a_patient_unless_explicitly_listed():
    """⛔ `created_via='seed'` NESTAČÍ — má ho i majitel, a ten je pacient."""
    assert not is_service_account(
        email="pacient-a@example.test", created_via="seed", service_emails=SERVICE
    )
    assert is_service_account(
        email="admin@dohled.example.com", created_via="seed", service_emails=SERVICE
    )


def test_created_via_service_needs_no_config_change():
    """Kanonický DB příznak: další servisní účet se dá založit bez redeploye."""
    assert is_service_account(
        email="integrace@glucobite.local", created_via="service", service_emails=[]
    )


def test_unknown_account_is_treated_as_a_patient():
    """⭐ Fail-safe směr: přehlédnutý pacient je horší než řádek navíc."""
    assert not is_service_account(email=None, created_via=None, service_emails=SERVICE)
    assert not is_service_account(email="", created_via="", service_emails=SERVICE)
    assert not is_service_account(
        email="kdovi@example.com", created_via="invite", service_emails=SERVICE
    )
    # Podobný, ale JINÝ e-mail se nesmí chytit „skoro shodou".
    assert not is_service_account(
        email="admin@dohled.example.com.example.net", created_via="seed", service_emails=SERVICE
    )


def test_config_list_tolerates_spaces_and_capitals():
    """V .env se dřív nebo později objeví „ Admin@Dohled.example.com ". Tichý
    nefunkční filtr by byl horší než žádný."""
    parsed = service_account_emails(" Admin@Dohled.Example.COM , ops@glucobite.local ,, ")
    assert parsed == frozenset({"admin@dohled.example.com", "ops@glucobite.local"})
    assert service_account_emails("") == frozenset()
    assert is_service_account(
        email=" ADMIN@dohled.example.com ", created_via="seed", service_emails=parsed
    )


def test_split_keeps_owner_and_drops_the_service_account():
    """Přesně produkční situace: id 1 = majitel, id 2 = dohled."""
    rows = [
        (1, "pacient-a@example.test", "seed"),
        (2, "admin@dohled.example.com", "seed"),
        (3, "tester@example.com", "invite"),
        (4, "integrace@glucobite.local", "service"),
    ]
    patients, excluded = split_service_accounts(rows, service_emails=SERVICE)
    assert patients == [1, 3]
    assert excluded == 2


def test_excluded_service_account_cannot_affect_platform_state():
    """⛔ Vyloučený účet nesmí propašovat stav do `worst_state`: do seznamu
    pacientů se vůbec nedostane, takže není z čeho počítat."""
    rows = [(1, "pacient-a@example.test", "seed"), (2, "admin@dohled.example.com", "seed")]
    patients, excluded = split_service_accounts(rows, service_emails=SERVICE)
    assert 2 not in patients and excluded == 1
    # Kdyby se tam přece dostal, vypadalo by to takhle — a tenhle stav
    # ZHORŠOVAL platformu, i když ten účet appku z principu nikdy nespustí.
    would_be = worst_state([{"state": "ok"}, {"state": "not_started"}])
    assert would_be == "not_started"
    assert worst_state([{"state": "ok"}]) == "ok"


def test_real_finding_still_wins():
    """⛔ REGRESE: vyloučení servisních účtů nesmí umlčet skutečný nález."""
    assert worst_state([
        {"state": "ok"}, {"state": "degraded"}, {"state": "critical"}
    ]) == "critical"


def test_empty_config_excludes_nothing():
    """Prázdný seznam = nikoho nevyloučit. ⛔ Nikdy ne „vylouč všechno"."""
    rows = [(1, "a@example.com", "seed"), (2, "admin@dohled.example.com", "seed")]
    patients, excluded = split_service_accounts(rows, service_emails=[])
    assert patients == [1, 2]
    assert excluded == 0


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
