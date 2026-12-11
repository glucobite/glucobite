"""🧹 V5-Z3 (26. 9. 2026) — dohled čte deník selhání ÚKLIDU (`cleanup_failures.json`).

⭐⭐ PROČ: od V5-A (OPS01) `scripts/cleanup.sh` při selhání ⛔ nezapíše potvrzenku
a zapíše deník `data/cleanup_failures.json` (stejný tvar jako
`nas_copy_failures.json`). ⛔ Nikdo ho ale nečetl: dohled nad spadlým úklidem
hlásil jen ❔ „NEVÍME, jestli proběhl" — přestože skript **věděl**, že selhal.
⭐ *Pojistka, která zná svou chybu a mlčí o ní, vypadá jako „zatím nic".*
(V5-A Předat 2.)

⛔ Co se NESMÍ rozbít (třístavovost):
  · žádný deník / nula selhání ⇒ beze změny (✅ u čerstvé, ❔ „NEVÍME" u staré),
  · doložené selhání ⇒ 🔴 „ÚKLID DAT SELHAL N×" — na obrazovce i v telefonu.
⚠️ Rod: „úklid" je mužského rodu ⇒ ⛔ „úklid dat SELHALA" (obecný text záloh).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import inspect
import json
from pathlib import Path
import re

from app.alerting import HAAlertWatcher, cleanup_definition
from app.backup_status import STATE_ERROR, STATE_OK, snapshot
from tests.test_alerting import WatchClient

TED = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)
KOREN = Path(__file__).resolve().parents[1]


def _snap(tmp_path: Path, *, potvrzenka: str | None, denik: dict | None) -> dict:
    cesty = {k: tmp_path / f"{k}.json" for k in ("backup", "nas", "server", "cert", "cleanup")}
    if potvrzenka is not None:
        cesty["cleanup"].write_text(json.dumps({"finished_at": potvrzenka}), encoding="utf-8")
    denik_cesta = tmp_path / "cleanup_failures.json"
    if denik is not None:
        denik_cesta.write_text(json.dumps(denik), encoding="utf-8")
    return snapshot(
        backup_path=cesty["backup"],
        nas_copy_path=cesty["nas"],
        server_backup_path=cesty["server"],
        cert_path=cesty["cert"],
        cleanup_path=cesty["cleanup"],
        cleanup_failures_path=denik_cesta,
        now=TED,
    )


# Neděle 20. 9. 4:00 — poslední doložený úklid (176 h před TED, pod prahem 180 h).
CERSTVA = "2026-09-20T04:00:00Z"
# Neděle 13. 9. 4:00 — zestárlá (344 h).
STARA = "2026-09-13T04:00:00Z"
SELHANI = {
    "failed_at": "2026-09-27T04:00:05Z",
    "consecutive": 2,
    "last_error": "cleanup_all skoncil kodem 1",
    "script": "cleanup.sh",
}


def test_snapshot_prijme_denik_uklidu() -> None:
    assert "cleanup_failures_path" in inspect.signature(snapshot).parameters


def test_stara_potvrzenka_plus_denik_je_SELHAL_ne_nevime(tmp_path: Path) -> None:
    """⭐ Dnes: ❔ „stale" (NEVÍME). Po opravě: 🔴 `failing` s počtem a důvodem."""
    r = _snap(tmp_path, potvrzenka=STARA, denik=SELHANI)["cleanup"]
    assert r["state"] == STATE_ERROR
    assert r["reason"] == "failing"
    assert r["failures_count"] == 2
    text = str(r["reason_label"])
    assert "SELHAL 2×" in text
    assert "cleanup_all skoncil kodem 1" in text
    assert "/var/log/glucobite-cleanup.log" in text
    assert "SELHALA" not in text, "úklid je mužského rodu"
    assert not re.search(r"\{[a-z_]+\}", text), text


def test_cerstva_potvrzenka_a_novejsi_selhani_je_videt_hned(tmp_path: Path) -> None:
    """⭐ Q24 A (V5-D) i pro úklid: selhání NOVĚJŠÍ než poslední úspěch ⇒ 🔴 hned."""
    r = _snap(tmp_path, potvrzenka=CERSTVA, denik=SELHANI)["cleanup"]
    assert r["state"] == STATE_ERROR
    assert r["reason"] == "failing"
    assert r.get("failing_po_uspechu") is True
    text = str(r["reason_label"])
    assert "POSLEDNÍ POKUS SELHAL" in text
    assert "DOBRÁ úklid" not in text and "SELHALA" not in text
    assert not re.search(r"\{[a-z_]+\}", text), text


def test_bez_deniku_a_s_nulou_se_nic_nemeni(tmp_path: Path) -> None:
    """⛔ Třístavovost: chybějící deník i `consecutive: 0` ⛔ nesmí vyrobit červenou."""
    (tmp_path / "a").mkdir()
    assert _snap(tmp_path / "a", potvrzenka=CERSTVA, denik=None)["cleanup"]["state"] == STATE_OK
    (tmp_path / "b").mkdir()
    nula = {"ok_at": "2026-09-27T04:00:05Z", "consecutive": 0, "last_error": "", "script": "cleanup.sh"}
    assert _snap(tmp_path / "b", potvrzenka=CERSTVA, denik=nula)["cleanup"]["state"] == STATE_OK
    (tmp_path / "c").mkdir()
    # prázdný deník, který zakládá redeploy.sh ⇒ ❔, ⛔ ne „nula selhání" ani porucha
    zalozeny = {"consecutive": None, "poznamka": "zatim nic - soubor zalozil redeploy.sh"}
    stara = _snap(tmp_path / "c", potvrzenka=STARA, denik=zalozeny)["cleanup"]
    assert stara["reason"] == "stale"


def test_poplach_do_telefonu_rika_SELHAL_ne_NEVIME(tmp_path: Path) -> None:
    """⭐ Celý `run_cycle`, jak to půjde do telefonu (⛔ ne jen definice)."""
    poslane: list[dict] = []

    async def sender(_url, payload):
        poslane.append(payload)

    watcher = HAAlertWatcher(
        client=WatchClient(),
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: TED,
        backup_reader=lambda: _snap(tmp_path, potvrzenka=STARA, denik=SELHANI),
    )
    asyncio.run(watcher.run_cycle())
    assert [p["component"] for p in poslane] == ["cleanup"]
    zprava = poslane[0]["message"]
    assert "ÚKLID DAT SELHAL" in zprava
    assert "NEVÍME" not in zprava
    assert "SELHALA" not in zprava
    assert len(zprava) <= 180, len(zprava)


def test_definice_bez_deniku_dal_rika_NEVIME() -> None:
    """⛔ Zestárlá potvrzenka bez deníku zůstává „NEVÍME" (beze změny)."""
    d = cleanup_definition({"state": "error", "reason": "stale", "age_hours": 300.0})
    assert "NEVÍME" in d.message and "SELHAL" not in d.message


def test_main_a_config_predavaji_cestu() -> None:
    main = (KOREN / "app" / "main.py").read_text(encoding="utf-8")
    assert "cleanup_failures_path=settings.cleanup_failures_path" in main
    config = (KOREN / "app" / "config.py").read_text(encoding="utf-8")
    assert 'cleanup_failures_path: str = "/data/cleanup_failures.json"' in config


# G-2 (19. 11. 2026): test_redeploy_mountuje_denik_uklidu_se_zalozenim -> test_v5z3_uklid_selhal_soukrome_2026_11_19.py
# (čte soukromý deploy/redeploy.sh, veřejný export ho nenese).
