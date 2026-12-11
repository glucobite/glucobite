"""Poplach o denní záloze — poslední dluh z OPS vlny 0.

⚠️ ⭐ 2026-09-10: hláška se jmenovala „ZÁLOHA NEPROBĚHLA" a od dneška zní
❔ „NEVÍME, jestli denní ZÁLOHA proběhla" — ⛔ poplach ⛔ nezmizel ani se
neztišil, ⭐ jen přestal tvrdit víc, než dohled ví (podrobně
`tests/test_sourozenci_potvrzenek_2026_09_10.py`).

PROČ TENHLE TEST EXISTUJE
-------------------------
6. 8. 2026 se zjistilo, že zálohy **tiše neběžely 22 dní** (15. 7. → 6. 8.).
Cron byl nastavený správně, ale `scripts/backup.sh` neměl v gitu právo na
spuštění. Hlídalo se přitom „spadla záloha?" — jenže ona vůbec nestartovala,
takže nebylo co spadnout.

**Nepřítomnost chyby není důkaz úspěchu.** Proto se hlídá STÁŘÍ poslední
ÚSPĚŠNÉ zálohy, ne příznak selhání.

Řetěz: `scripts/backup.sh` zapíše na konci běhu `backup_status.json`
→ backend ho čte v `/api/health/ops` a spočítá stáří
→ tenhle detektor z toho udělá poplach do Home Assistantu.
"""
from __future__ import annotations

from app.alerting import ALERTS, evaluate_sources
from app.policy import BACKUP_LOG_PATH


def _sources(backup: object) -> dict[str, dict]:
    return {
        "overview": {"state": "ok", "data": {"system": {"backup": backup}}},
        "system": {"state": "ok", "data": {}},
    }


def test_cerstva_zaloha_nebudi():
    stav = evaluate_sources(_sources({"ok": True, "age_hours": 8.0, "status": "ok"}))
    assert stav.get("backup") is False


def test_stara_zaloha_poplach():
    stav = evaluate_sources(
        _sources({"ok": False, "age_hours": 40.0, "status": "stale"})
    )
    assert stav["backup"] is True


def test_nikdy_nebezela_poplach():
    """⭐ Přesně ten stav z 6. 8. — skript nikdy nestartoval.

    Dřív se to nedalo odlišit od „všechno v pořádku", protože se čekalo
    na chybovou hlášku, která nikdy nepřišla.
    """
    stav = evaluate_sources(
        _sources({"ok": False, "age_hours": None, "status": "never_ran"})
    )
    assert stav["backup"] is True


def test_prazdna_zaloha_je_taky_poplach():
    """Záloha o nulové velikosti je HORŠÍ než žádná — vypadá jako splněná."""
    stav = evaluate_sources(
        _sources(
            {
                "ok": False,
                "age_hours": 1.0,
                "status": "empty_artifact",
                "db_bytes": 0,
                "uploads_bytes": 0,
            }
        )
    )
    assert stav["backup"] is True


def test_neznamy_stav_NEbudi():
    """`ok: None` = starý backend nebo se stav nedal zjistit.

    Záměrně se nevyhodnocuje jako porucha — budit kvůli chybějícímu poli by
    naučilo majitele poplachy ignorovat, a to je nejhorší možný výsledek.
    """
    stav = evaluate_sources(_sources({"ok": None, "status": "check_failed"}))
    assert "backup" not in stav


def test_uplne_chybejici_pole_NEbudi():
    stav = evaluate_sources(_sources(None))
    assert "backup" not in stav


def test_hlaska_nehlida_selhani_ale_NEPRITOMNOST_DUKAZU():
    """Formulace je ta pointa: 22 dní se čekalo na „selhala", která nepřišla.

    ⚠️ 2026-09-10 — TEST PŘEJMENOVÁN A PŘEPSÁN. Do dneška tvrdil, že ve
    zprávě musí být slovo „NEPROBĚHLA". ⛔ Jenže `scripts/backup.sh:143` píše
    potvrzenku **fail-open** (`if [ -w … ]`) — přesně jako `backup-to-nas.sh`,
    který téhož dne vyrobil dvě falešná buzení nad zálohami, které běžely.
    ⇒ ⭐ Dohled ⛔ neví, že záloha neproběhla; ví, že **nemá důkaz**.

    ⭐ Původní pointa (⛔ nečekat na „selhala") ⛔ nezmizela — je to pořád
    detekce STAVU, ⛔ ne příznaku selhání. Zůstalo i to podstatné:
    ⭐ zpráva **hoří** („HNED") a ⭐ posílá tam, kde je pravda (log).
    """
    definice = ALERTS["backup"]
    # ⛔ Slovo, které tvrdí víc, než dohled ví.
    assert "NEPROBĚHLA" not in definice.message
    assert "NEVÍME" in definice.message
    assert "ZÁLOHA" in definice.message  # ⛔ ať se to neplete s kopií na NAS
    # ⭐ Naléhavost: ⛔ ze zprávy se ⛔ nesmí stát pouhá informace.
    assert "HNED" in definice.message
    assert BACKUP_LOG_PATH in definice.message
    assert "{hours}" in definice.reminder
    assert definice.path == "/system"
