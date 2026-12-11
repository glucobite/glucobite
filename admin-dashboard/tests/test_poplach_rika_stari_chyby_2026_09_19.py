"""🔔 Poplach o chybách říká, KDY se to stalo — ⛔ ne jen že to zná.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
🔎 15. 9. 2026, 8:41 a 9:21 (`docs/BACKLOG.md`, položka „Poplach dohledu
hlásí jako „novou" chybu, která je stará"): do HA přišlo *„1× nová/narůstající
chyba — `DioException.connectionTimeout` (nový)"* — a ta chyba ⛔ nebyla
v `app_error_log` za posledních 48 hodin.

KOŘEN (ověřeno proti kódu, ⛔ ne z textu backlogu):
  * `_collect_error_notables` řekl „nový" = *klíč nebyl v baseline minulého
    cyklu*. To je porovnání dvou slovníků, ⛔ žádné časové razítko.
  * Baseline vidí jen **top 10** (`backend/services/admin_dashboard_service.py`,
    `_ERRORS_TOP_N`) nad **sedmidenním** oknem (`/errors/top?window=7d`).
    Jak hlučnější chyby z okna vypadnou, vyleze do desítky chyba stará šest
    dní — a detektor ji poctivě ohlásí jako „nový v baseline", což majitel
    na telefonu čte jako „stalo se to teď".
  * Backend přitom `last_seen` (= `MAX(occurred_at)` skupiny) POSÍLÁ —
    `_error_counts` ho jen zahodil a dál nesl jen počet.

OPRAVA: razítko se nese až do zprávy. Každý klíč má „(důvod, naposledy před
X)". ❔ Bez razítka „stáří neznámé" — ⛔ nikdy se z chybějícího údaje nedělá
„teď". ⛔ Prahy poplachů beze změny (rozhodnutí majitele) — cílem ⛔ nebylo
méně poplachů, ale pravdivé.

🧬 MUTACE (19. 9. 2026): vrácení `self._error_pending[key] = reason` (bez
razítka) ⇒ `test_sest_dni_stara_chyba_se_nehlasi_jako_cerstva` a
`test_bez_razitka_se_prizna_nevime` padají. Test ⛔ není mrtvý.

    cd admin-dashboard && python3 -m pytest tests/test_poplach_rika_stari_chyby_2026_09_19.py -q
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path

from app.alerting import _error_age_label, _error_slices

from tests.test_alerting import FakeClock, WatchClient, errors_envelope, make_watcher

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _collect(sent):
    async def sender(_url, payload):
        sent.append(payload)
    return sender


def _stamp(clock: FakeClock, **ago) -> str:
    """ISO razítko „před tolika a tolika" vůči falešným hodinám — ve tvaru,
    jaký posílá backend (`_iso` → `+00:00`)."""
    return (clock.value - timedelta(**ago)).isoformat()


def _envelope_with_ages(kinds: dict[str, tuple[int, str | None]]):
    """`errors_envelope`, ale s VLASTNÍM `last_seen` per klíč (nebo bez něj)."""
    env = errors_envelope({key: events for key, (events, _seen) in kinds.items()})
    slices = env["data"]["channels"]["server"]["slices"]["kind"]
    for item in slices:
        seen = kinds[item["key"]][1]
        if seen is None:
            item.pop("last_seen", None)
        else:
            item["last_seen"] = seen
    return env


def _watcher(errors, sent, clock):
    client = WatchClient(errors=errors)
    return client, make_watcher(client, _collect(sent), now=clock)


# ═══════════════════════════════════════════════════════════════════════════
# Regrese přesně na 15. 9. 2026
# ═══════════════════════════════════════════════════════════════════════════

def test_sest_dni_stara_chyba_se_nehlasi_jako_cerstva():
    """Scénář z HA: chyba vleze do top 10 (baseline ji neznala), ale poslední
    výskyt je 6 dní starý. Zpráva to MUSÍ říct."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher(errors_envelope({"AttributeError": 50}), sent, clock)
    asyncio.run(watcher.run_cycle())  # baseline

    client.errors = _envelope_with_ages({
        "AttributeError": (50, _stamp(clock, minutes=10)),
        "DioException.connectionTimeout": (3, _stamp(clock, days=6, hours=2)),
    })
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())

    assert len(sent) == 1
    message = sent[0]["message"]
    assert "DioException.connectionTimeout (nový, naposledy před 6 d)" in message
    # ⛔ Nikde se nesmí tvářit, že se to stalo teď.
    assert "před 0 min" not in message
    assert "před 5 min" not in message


def test_cerstva_chyba_rika_minuty():
    """Protiklad: chyba, která se stala před chvílí, se od té staré liší
    na první pohled — o to celé jde."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher(errors_envelope({"A": 5}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = _envelope_with_ages({
        "A": (5, _stamp(clock, hours=3)),
        "_TypeError": (1, _stamp(clock, minutes=2)),
    })
    clock.advance(minutes=5)  # razítko je 2 min před STARÝM časem ⇒ 7 min před novým
    asyncio.run(watcher.run_cycle())
    assert "_TypeError (nový, naposledy před 7 min)" in sent[0]["message"]


def test_bez_razitka_se_prizna_nevime():
    """❔ Když backend `last_seen` nepošle, ⛔ NESMÍ se tvrdit „teď" ani
    vymýšlet číslo — zpráva přizná, že stáří nevíme."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher(errors_envelope({"A": 5}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = _envelope_with_ages({
        "A": (5, None),
        "B": (2, None),
    })
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    message = sent[0]["message"]
    assert "B (nový, stáří neznámé)" in message
    assert "naposledy před" not in message


def test_necitelne_razitko_je_totez_co_zadne():
    sent = []
    clock = FakeClock()
    client, watcher = _watcher(errors_envelope({"A": 5}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = _envelope_with_ages({
        "A": (5, "2026-09-15T08:41:00+00:00"),
        "B": (2, "včera někdy"),
    })
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert "B (nový, stáří neznámé)" in sent[0]["message"]


def test_naraz_nese_stari_taky():
    """Stáří není jen pro „nový" — i „náraz" musí říct, kdy naposled."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher(errors_envelope({"A": 10}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = _envelope_with_ages({"A": (500, _stamp(clock, hours=26))})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert "A (náraz, naposledy před 26 h)" in sent[0]["message"]


def test_ve_fronte_vyhraje_novejsi_razitko():
    """Klíč, který čeká v globálním cooldownu, může mezitím přijít znovu.
    Zpráva pak musí nést NOVĚJŠÍ výskyt — jinak by říkala „před 6 d", i když
    to před hodinou spadlo znovu."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher(errors_envelope({"A": 1}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = _envelope_with_ages({"A": (1, None), "B": (1, _stamp(clock, minutes=1))})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())  # odejde B ⇒ globální brzda běží
    assert len(sent) == 1
    # C se objeví jako starý…
    client.errors = _envelope_with_ages({
        "A": (1, None), "B": (1, None), "C": (2, _stamp(clock, days=6)),
    })
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())  # C čeká ve frontě
    # …a než brzda povolí, přijde znovu. Per-key cooldown ho ⛔ NEBLOKUJE
    # (ještě nebyl odeslán), takže se ve frontě přepíše novějším razítkem.
    client.errors = _envelope_with_ages({
        "A": (1, None), "B": (1, None), "C": (3, _stamp(clock, minutes=1)),
    })
    clock.advance(minutes=40)
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 2
    assert "C (nový, naposledy před 41 min)" in sent[1]["message"]
    assert "před 6 d" not in sent[1]["message"]


# ═══════════════════════════════════════════════════════════════════════════
# Jednotky a hrany popisku stáří
# ═══════════════════════════════════════════════════════════════════════════

def test_popisek_stari_hrany():
    """Odkud jsou čísla: <60 min → minuty (aby „před 12 min" nebylo „před
    0 h"), <48 h → hodiny (aby „před 30 h" nebylo „před 1 d", což by
    znělo jako včera odpoledne), dál dny."""
    clock = FakeClock()
    now = clock.value
    cases = [
        (timedelta(seconds=30), "naposledy před 0 min"),
        (timedelta(minutes=59), "naposledy před 59 min"),
        (timedelta(minutes=60), "naposledy před 1 h"),
        (timedelta(hours=47, minutes=59), "naposledy před 47 h"),
        (timedelta(hours=48), "naposledy před 2 d"),
        (timedelta(days=6, hours=23), "naposledy před 6 d"),
        (timedelta(days=7), "naposledy před 7 d"),
    ]
    for age, expected in cases:
        assert _error_age_label(now - age, now) == expected, age


def test_razitko_z_budoucnosti():
    """Malý posun hodin (do 1 h) = „před 0 min", ⛔ ne záporné číslo. Větší
    posun = razítku nevěříme ⇒ ❔ „stáří neznámé", ⛔ ne vymyšlená nula."""
    now = FakeClock().value
    assert _error_age_label(now + timedelta(minutes=30), now) == "naposledy před 0 min"
    assert _error_age_label(now + timedelta(hours=2), now) == "stáří neznámé"
    assert _error_age_label(None, now) == "stáří neznámé"


def test_parser_bere_oba_tvary_razitka():
    """Backend posílá `+00:00` (`_iso`), starší fixtury `Z`. Naivní razítko
    bereme jako UTC, ⛔ nespadneme."""
    for stamp in ("2026-09-15T08:41:00+00:00", "2026-09-15T08:41:00Z", "2026-09-15T08:41:00"):
        env = _envelope_with_ages({"A": (1, stamp)})
        seen = _error_slices({"errors": env})["server:A"].last_seen
        assert seen is not None and seen.utcoffset() == timedelta(0), stamp
        assert seen.isoformat() == "2026-09-15T08:41:00+00:00"


# ═══════════════════════════════════════════════════════════════════════════
# Kontrakt s backendem — bez `last_seen` by VŠECHNO tiše bylo „stáří neznámé"
# ═══════════════════════════════════════════════════════════════════════════

def test_backend_last_seen_v_rezu_posila():
    """🪤 Kdyby backend `last_seen` z řezu `kind` vyhodil, dohled by nespadl —
    jen by každý poplach říkal „stáří neznámé" a nikdo by si nevšiml. Proto
    se kontrakt hlídá tady, ⛔ ne jen slibem."""
    zdroj = (_REPO_ROOT / "backend" / "services" / "admin_dashboard_service.py").read_text(
        encoding="utf-8"
    )
    repo = (_REPO_ROOT / "backend" / "repositories" / "app_error_log_repo.py").read_text(
        encoding="utf-8"
    )
    # Obě větve (celkový řez i serverový) mají `last_seen` z pátého sloupce…
    assert zdroj.count('"last_seen": _iso(r[4])') >= 2
    # …a pátý sloupec agregátu je MAX(occurred_at), ⛔ ne první výskyt.
    assert 'func.max(AppErrorLog.occurred_at).label("last_seen")' in repo
