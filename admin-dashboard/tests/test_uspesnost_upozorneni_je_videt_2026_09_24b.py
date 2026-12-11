"""🎯 Úspěšnost upozornění (trefná / planá / ❔) musí být na `/system` vidět (2026-09-24 b).

PROČ TENHLE TEST EXISTUJE
-------------------------
Backend od 24. 9. sčítá, JAK DOPADLA upozornění (`task_registry.record_outcome`,
~90 min PO doručení, best-effort) a posílá to v `/system` →
`schedulers.items[].outcome`. ⛔ Bez tohohle souboru by ta čísla ležela v JSONu,
který si nikdo neotevře — a údaj, který nikdo neuvidí, je totéž jako údaj,
který neexistuje.

⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.*

CO SE TU ZAMYKÁ
---------------
1. ⭐ Tři stavy mají v `policy.py` popisek: 🎯 měří se / ❔ zatím nevíme /
   ⚪ neměří se — a ❔ ⛔ neříká „v pořádku" ani „0 %";
2. `outcome_summary`: úspěšnost = hit/(hit+miss) ⛔ BEZ ❔; bez dat ``None``
   (⛔ ne 0); ⚪ neměřící smyčky se ⛔ nevypisují; starší backend bez pole ⇒
   `present=False`; nesmysl ⇒ nespadne;
3. `/system` vypíše KOLIK trefných / planých / ❔ a úspěšnost — ve všech
   třech stavech (má data · zatím nevíme · starší backend);
4. ⛔ ŽÁDNÝ POPLACH: řádek ⛔ není `status-badge` (dashboard.js z něj
   ⛔ nepočítá stav platformy) a hlídač na samé plané poplachy ⛔ nepošle nic.
"""
from __future__ import annotations

import asyncio

from app.policy import (
    OUTCOME_MEASURED,
    OUTCOME_NOT_MEASURED,
    OUTCOME_STATE_LABELS,
    OUTCOME_TASK_LABELS,
    OUTCOME_UNKNOWN,
    outcome_summary,
)
from tests.test_cgm_jako_skupina_2026_09_07 import _client_for, _flow, _sources, _watcher


def _smycka(name, outcome=None, state="ok"):
    row = {
        "name": name, "state": state, "last_success_at": "2026-09-24T07:59:00+00:00",
        "consecutive_failures": 0, "processed_count": 3, "interval_sec": 1800,
    }
    if outcome is not None:
        row["outcome"] = outcome
    return row


def _vysledek(hit=0, miss=0, unknown=0, measured=True):
    rozhodnuto = hit + miss
    return {
        "measured": measured, "hit": hit, "miss": miss, "unknown": unknown,
        "total": hit + miss + unknown,
        "hit_rate_pct": round(100.0 * hit / rozhodnuto, 1) if rozhodnuto else None,
    }


MA_DATA = [
    _smycka("notification_outcome_monitor", _vysledek(hit=7, miss=3, unknown=5)),
    _smycka("outcome_monitor", _vysledek(measured=False)),
    _smycka("dexcom_sync", _vysledek(measured=False)),
]
ZATIM_NEVIME = [
    _smycka("notification_outcome_monitor", _vysledek()),
    _smycka("outcome_monitor", _vysledek(measured=False)),
]
STARSI_BACKEND = [_smycka("notification_outcome_monitor"), _smycka("outcome_monitor")]


# ── 1) popisky ──────────────────────────────────────────────────────────────

def test_tri_stavy_maji_popisek_a_nevime_neni_ok_ani_nula():
    assert set(OUTCOME_STATE_LABELS) == {OUTCOME_MEASURED, OUTCOME_UNKNOWN, OUTCOME_NOT_MEASURED}
    icon, short, help_text = OUTCOME_STATE_LABELS[OUTCOME_UNKNOWN]
    assert icon == "❔" and "nevíme" in short
    assert "v pořádku" not in short
    assert "0 %" in help_text and "nevíme" in help_text.lower()
    assert OUTCOME_STATE_LABELS[OUTCOME_MEASURED][0] == "🎯"
    assert OUTCOME_STATE_LABELS[OUTCOME_NOT_MEASURED][0] == "⚪"
    # ⛔ Informace, ne tlak.
    assert "nepípá" in OUTCOME_STATE_LABELS[OUTCOME_MEASURED][2]


def test_merici_smycka_ma_cesky_popisek():
    """Seznam opsaný z `task_registry.OUTCOME_TASKS` v backendu (⛔ ne import —
    dohled je samostatný balík)."""
    assert {"notification_outcome_monitor"} <= set(OUTCOME_TASK_LABELS)
    for key, label in OUTCOME_TASK_LABELS.items():
        assert label and label != key


# ── 2) souhrn ───────────────────────────────────────────────────────────────

def test_souhrn_pocita_uspesnost_bez_nevime():
    s = outcome_summary(MA_DATA)
    assert s["present"] is True
    assert [r["name"] for r in s["rows"]] == ["notification_outcome_monitor"]
    r = s["rows"][0]
    assert r["state"] == OUTCOME_MEASURED and r["icon"] == "🎯"
    assert (r["hit"], r["miss"], r["unknown"], r["total"]) == (7, 3, 5, 15)
    assert r["hit_rate_pct"] == 70.0  # 7/(7+3) — ❔ 5 do jmenovatele ⛔ nevstupuje
    assert r["label"].startswith("🔔")


def test_souhrn_bez_dat_je_nevime_a_ne_nula():
    s = outcome_summary(ZATIM_NEVIME)
    assert s["present"] is True
    r = s["rows"][0]
    assert r["state"] == OUTCOME_UNKNOWN
    assert r["hit_rate_pct"] is None
    assert r["total"] == 0


def test_jen_nevime_neni_nula_procent():
    """Samé ❔ (výpadek CGM) ⇒ úspěšnost ``None``, ⛔ ne 0 % a ⛔ ne 100 %."""
    s = outcome_summary([_smycka("notification_outcome_monitor", _vysledek(unknown=9))])
    r = s["rows"][0]
    assert r["state"] == OUTCOME_MEASURED and r["hit_rate_pct"] is None


def test_procento_se_pocita_ze_souctu_ne_z_backendu():
    """Kdyby backend poslal procento, které nesedí na součty, obrazovka ukáže
    to přepočítané — čísla vedle sebe si ⛔ nesmí protiřečit."""
    o = _vysledek(hit=1, miss=3)
    o["hit_rate_pct"] = 99.0
    r = outcome_summary([_smycka("notification_outcome_monitor", o)])["rows"][0]
    assert r["hit_rate_pct"] == 25.0


def test_nemerici_smycky_se_nevypisuji_ale_soucet_u_nich_je_nalez():
    s = outcome_summary(MA_DATA)
    assert all(r["name"] != "outcome_monitor" for r in s["rows"])
    # ⚠️ Součet u smyčky, která měřit nemá — to je nález, ⛔ ne ticho.
    s2 = outcome_summary([_smycka("outcome_monitor", _vysledek(hit=2, measured=False))])
    assert s2["rows"][0]["state"] == OUTCOME_NOT_MEASURED


def test_starsi_backend_bez_pole_neni_present():
    s = outcome_summary(STARSI_BACKEND)
    assert s["present"] is False and s["rows"] == []


def test_souhrn_prezije_nesmysl():
    for bad in (None, 3, "x", [None, 4, {"name": 7, "outcome": "x"},
                               {"name": "a", "outcome": {"measured": "ano", "hit": True,
                                                         "miss": "2", "unknown": None}}]):
        s = outcome_summary(bad)
        assert isinstance(s["rows"], list)
        for r in s["rows"]:
            assert r["total"] == 0 and r["hit_rate_pct"] is None


# ── 3) obrazovka /system ───────────────────────────────────────────────────

def test_system_vypise_trefne_plane_a_nevime(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["schedulers"]["items"] = MA_DATA
    text = admin_client.get("/system").text
    assert "🎯 Úspěšnost upozornění" in text
    assert "system.schedulers[notification_outcome_monitor].outcome" in text
    assert "trefných 7 · planých 3 · ❔ nevíme 5 · úspěšnost 70.0 %" in text
    # ⚪ neměřící smyčky ⛔ nezaplevelí tabulku
    assert "system.schedulers[outcome_monitor].outcome" not in text
    assert "system.schedulers[dexcom_sync].outcome" not in text


def test_system_bez_dat_rekne_zatim_nevime_a_ne_nulu(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["schedulers"]["items"] = ZATIM_NEVIME
    text = admin_client.get("/system").text
    assert "system.schedulers[notification_outcome_monitor].outcome" in text
    assert "zatím nevíme — zatím 0 vyhodnocených" in text
    assert "úspěšnost 0.0 %" not in text and "úspěšnost 0 %" not in text


def test_system_starsi_backend_netvrdi_nic(admin_client, fake_api):
    fake_api.responses["/system"]["data"]["schedulers"]["items"] = STARSI_BACKEND
    text = admin_client.get("/system").text
    assert 'data-code="system.schedulers.outcome"' in text
    assert "netvrdíme nic" in text
    assert "trefných" not in text


def test_system_bez_smycek_vubec_rekne_nevime(admin_client, fake_api):
    """Výchozí fixtura: `items: []` (⛔ nic nepřišlo) ⇒ ❔, ⛔ ne prázdno."""
    text = admin_client.get("/system").text
    assert 'data-code="system.schedulers.outcome"' in text
    assert "netvrdíme nic" in text


def test_system_radek_neni_status_badge(admin_client, fake_api):
    """`dashboard.js` počítá stav platformy z `.status-badge` — úspěšnost
    alarmů ⛔ nesmí platformu barvit (je to informace, ne poplach)."""
    fake_api.responses["/system"]["data"]["schedulers"]["items"] = MA_DATA
    text = admin_client.get("/system").text
    zacatek = text.index("system.schedulers[notification_outcome_monitor].outcome")
    radek_od = text.rfind('<div class="metric-row', 0, zacatek)
    radek_do = text.index("</div>\n", zacatek + 200) if "</div>\n" in text[zacatek:] else len(text)
    radek = text[radek_od:radek_do]
    assert "status-badge" not in radek
    assert "data-alert-state" not in radek


# ── 4) ⛔ žádný poplach ────────────────────────────────────────────────────

def test_same_plane_poplachy_neposlou_zadny_poplach():
    """Deset planých, nula trefných ⇒ hlídač MLČÍ. Úspěšnost alarmů je
    rozhodnutí člověka (prahy, model), ⛔ ne buzení do telefonu."""
    sent: list = []
    watcher = _watcher(sent)
    zdroje = _sources([_flow("dexcom", "ok", 120)])
    zdroje["system"]["data"]["schedulers"] = {
        "state": "ok", "counts": {}, "items": [
            _smycka("notification_outcome_monitor", _vysledek(hit=0, miss=10)),
        ],
    }
    watcher._client = _client_for(zdroje)
    asyncio.run(watcher.run_cycle())
    assert sent == []
    # ⛔ Pojistka proti bezzubému testu: cyklus opravdu proběhl a hodnotil.
    assert watcher._critical["ingest_pipeline"] is False
