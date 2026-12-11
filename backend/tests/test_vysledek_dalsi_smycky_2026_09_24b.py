# -*- coding: utf-8 -*-
"""⭐ Které DALŠÍ smyčky měří výsledek — a proč většina ⛔ NE (24. 9. 2026 b).

## Zadání majitele

*„Zjisti, které další smyčky mají výsledek zaznamenávat. ⛔ Nepřidávej to
tam, kde se nic nepředpovídá."* ⇒ Prošly se VŠECHNY smyčky v ``tasks/`` a
rozhodnutí je zapsané na JEDNOM místě: ``task_registry.OUTCOME_TASKS``
(komentář u něj nese zdůvodnění per smyčka). Tenhle soubor to rozhodnutí
ZAMYKÁ, aby se ``record_outcome`` ⛔ tiše nerozlezl do smyček, kde by
vyráběl nesmysl (výsledek jídla ≠ trefnost varování; návrh dávky ⛔ nic
nepředpovídá; alarmová cesta je ⛔ nedotknutelná).

⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*
⇒ druhá půlka souboru hlídá, že se součty DOSTANOU do projekce pro dohled
(``admin_dashboard_service._scheduler_summary``) ve TŘECH stavech:
  🎯 měří a MÁ data · ❔ měří, ale ZATÍM nevíme · ⚪ tahle smyčka NEMĚŘÍ.
⛔ A že ❔ ⛔ nikdy nevypadá jako 0 % ani jako ⚪.

⛔ Tenhle soubor ⛔ nesahá na klasifikaci, prahy ani bolusovou matematiku.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from services import admin_dashboard_service as ads
from tasks import task_registry as reg

_BACKEND = Path(__file__).resolve().parents[1]
_TASKS_DIR = _BACKEND / "tasks"


@pytest.fixture(autouse=True)
def _cisty_registr(monkeypatch):
    from config import settings

    reg.reset_for_tests()
    monkeypatch.setattr(settings, "task_outcome_recording_enabled", True, raising=False)
    yield
    reg.reset_for_tests()


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⭐ ROZHODNUTÍ: kdo měří (ANO) a kdo ⛔ ne — zamčeno strukturálně
# ═══════════════════════════════════════════════════════════════════════════

def test_vysledek_meri_JEN_notification_outcome_monitor():
    """⭐ Jediná smyčka, která vyhodnocuje PŘEDPOVĚĎ/VAROVÁNÍ proti realitě.
    Ostatní buď nic nepředpovídají (ingest, meal protocol, bolus návrh,
    regrese modelu A), nebo JSOU alarmová cesta (proactive / post_meal /
    risk). Zdůvodnění per smyčka: komentář u ``task_registry.OUTCOME_TASKS``."""
    assert set(reg.OUTCOME_TASKS) == {reg.TASK_NOTIFICATION_OUTCOME}
    # Každá smyčka, která výsledek MĚŘÍ, musí být zároveň OČEKÁVANÁ (jinak by
    # se v dohledu nikdy neobjevila).
    assert set(reg.OUTCOME_TASKS) <= set(reg.EXPECTED_TASKS)


def test_smycky_ktere_NEMERI_o_record_outcome_vubec_nevi():
    """🔴 Negativní kotva rozhodnutí: v ``tasks/*.py`` smí ``record_outcome``
    VOLAT jen smyčky z ``OUTCOME_TASKS`` (+ registr sám). Kdo by ho přidal
    do outcome_monitor / bolus_outcome_monitor / proactive / post_meal /
    risk / model_shadow / ingestů, spadne tady — a musí nejdřív rozhodnutí
    v ``OUTCOME_TASKS`` změnit (a zdůvodnit)."""
    povoleno = {"task_registry.py", "notification_outcome_monitor.py", "__init__.py"}
    volani = re.compile(r"\brecord_outcome\s*\(")
    for soubor in sorted(_TASKS_DIR.glob("*.py")):
        text = soubor.read_text(encoding="utf-8")
        if soubor.name in povoleno:
            continue
        assert not volani.search(text), (
            f"tasks/{soubor.name} volá record_outcome — ⛔ tahle smyčka výsledek "
            "neměří (viz task_registry.OUTCOME_TASKS a zdůvodnění u něj)"
        )
        assert "record_outcome" not in text, (
            f"tasks/{soubor.name} zná record_outcome, ačkoli neměří"
        )


def test_smycka_ktera_MERI_record_outcome_opravdu_vola():
    """⛔ Obrácená chyba: ``OUTCOME_TASKS`` ⛔ nesmí slibovat měření, které
    v kódu smyčky není — dohled by pak ukazoval věčné ❔ „zatím nevíme" a
    nikdo by nepoznal, že se jen zapomnělo volat."""
    mapa = {reg.TASK_NOTIFICATION_OUTCOME: "notification_outcome_monitor.py"}
    for nazev in reg.OUTCOME_TASKS:
        text = (_TASKS_DIR / mapa[nazev]).read_text(encoding="utf-8")
        assert re.search(r"\brecord_outcome\s*\(", text), (
            f"{mapa[nazev]} je v OUTCOME_TASKS, ale record_outcome nevolá"
        )


def test_zduvodneni_je_zapsane_u_rozhodnuti():
    """Rozhodnutí bez důvodu se za půl roku přepíše. Komentář u
    ``OUTCOME_TASKS`` musí jmenovat KAŽDOU smyčku, která ⛔ neměří."""
    zdroj = inspect.getsource(reg)
    blok = zdroj[zdroj.index("OUTCOME_TASKS") - 2500: zdroj.index("OUTCOME_TASKS: tuple")]
    for smycka in (
        "outcome_monitor", "bolus_outcome_monitor", "proactive_alerts_monitor",
        "post_meal_monitor", "risk_monitor", "model_shadow",
    ):
        assert smycka in blok, f"u OUTCOME_TASKS chybí zdůvodnění pro {smycka}"


# ═══════════════════════════════════════════════════════════════════════════
# 2) ⭐ snapshot() říká, KDO měří — ❔ „zatím nevíme" ≠ ⚪ „neměří"
# ═══════════════════════════════════════════════════════════════════════════

def test_snapshot_odlisi_meri_od_nemeri():
    snap = reg.snapshot()["tasks"]
    assert snap[reg.TASK_NOTIFICATION_OUTCOME]["outcome_measured"] is True
    for nazev in (reg.TASK_OUTCOME, reg.TASK_BOLUS_OUTCOME, reg.TASK_PROACTIVE,
                  reg.TASK_POST_MEAL, reg.TASK_RISK, reg.TASK_MODEL_SHADOW,
                  reg.TASK_DEXCOM):
        assert snap[nazev]["outcome_measured"] is False, nazev
        # ⚪ Neměřící smyčka má nuly a ``None`` — ⛔ ne vymyšlené procento.
        assert snap[nazev]["outcome_total"] == 0
        assert snap[nazev]["outcome_hit_rate_pct"] is None


def test_snapshot_meri_i_kdyz_smycka_jeste_netikla():
    """Smyčka, která ještě nikdy netikla, je v snapshotu jako ``ever_ran=False``
    — ⭐ ale ``outcome_measured`` musí říct pravdu i tak (dohled jinak
    neodliší „neměří" od „ještě nestartovala")."""
    t = reg.snapshot()["tasks"][reg.TASK_NOTIFICATION_OUTCOME]
    assert t["ever_ran"] is False
    assert t["outcome_measured"] is True
    assert t["outcome_hit_rate_pct"] is None  # ❔ zatím nevíme, ⛔ ne 0


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⭐⭐ PROJEKCE PRO DOHLED (``/system`` → ``schedulers.items[].outcome``)
# ═══════════════════════════════════════════════════════════════════════════

def _polozka(nazev: str) -> dict:
    _, _, items = ads._scheduler_summary(reg.snapshot())
    return next(i for i in items if i["name"] == nazev)


def test_dohled_dostane_tri_stavy():
    """🎯 má data · ❔ zatím nevíme · ⚪ neměří — všechny tři z JEDNOHO
    snapshotu, ⛔ ne z dohadu na straně dohledu."""
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_HIT, key="a")
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_HIT, key="b")
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_MISS, key="c")
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_UNKNOWN, key="d")

    # 🎯 měří a má data
    o = _polozka(reg.TASK_NOTIFICATION_OUTCOME)["outcome"]
    assert o == {
        "measured": True, "hit": 2, "miss": 1, "unknown": 1, "total": 4,
        "hit_rate_pct": 66.7,  # ⭐ z hit+miss (2/3), ⛔ bez ❔ unknown
    }

    # ⚪ neměří
    o2 = _polozka(reg.TASK_OUTCOME)["outcome"]
    assert o2["measured"] is False and o2["total"] == 0
    assert o2["hit_rate_pct"] is None


def test_dohled_u_bez_dat_dostane_None_a_ne_nulu():
    """❔ Zatím nevíme: měří, ale ještě nic nevyhodnotila ⇒ ``hit_rate_pct``
    je ``None``. ⛔ Ne 0.0 — nula procent by na obrazovce byla „všechno
    plané" a někdo by podle toho alarmy utlumil."""
    o = _polozka(reg.TASK_NOTIFICATION_OUTCOME)["outcome"]
    assert o["measured"] is True
    assert (o["hit"], o["miss"], o["unknown"], o["total"]) == (0, 0, 0, 0)
    assert o["hit_rate_pct"] is None


def test_projekce_neobsahuje_pacientska_data():
    """⛔ Do ``/system`` jdou JEN celočíselné součty per smyčka. Žádné user_id,
    žádná glykémie, žádný volný text — registr je ani nemá."""
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_HIT, key="x")
    o = _polozka(reg.TASK_NOTIFICATION_OUTCOME)["outcome"]
    assert set(o) == {"measured", "hit", "miss", "unknown", "total", "hit_rate_pct"}
    for k in ("hit", "miss", "unknown", "total"):
        assert isinstance(o[k], int) and not isinstance(o[k], bool)


def test_projekce_prezije_starsi_registr_bez_vysledku():
    """Registr bez polí ``outcome_*`` (starší kód / cizí snapshot) ⇒ položka
    ``outcome`` chybí ⇒ dohled řekne „nevíme". ⛔ Nic nespadne."""
    snap = {
        "tasks": {"x": {"ever_ran": True, "last_success_at": None,
                        "consecutive_failures": 0, "processed_count": 1,
                        "interval_sec": 60}},
        "missing_tasks": [], "stale_tasks": [], "failing_tasks": [], "all_ok": True,
    }
    _, _, items = ads._scheduler_summary(snap)
    assert "outcome" not in items[0]
    # a nesmysl v polích taky nespadne
    assert ads._outcome_projection({"outcome_hit": "x", "outcome_miss": None}) == {
        "measured": False, "hit": 0, "miss": 0, "unknown": 0, "total": 0,
        "hit_rate_pct": None,
    }
    assert ads._outcome_projection(None) is None


def test_projekce_prepocitava_procento_ze_souctu():
    """Kdyby snapshot poslal procento, které nesedí na součty (chyba, jiná
    verze), dohled dostane to PŘEPOČÍTANÉ — čísla vedle sebe si ⛔ nesmí
    protiřečit."""
    o = ads._outcome_projection({
        "outcome_measured": True, "outcome_hit": 1, "outcome_miss": 3,
        "outcome_unknown": 10, "outcome_hit_rate_pct": 99.0,
    })
    assert o["hit_rate_pct"] == 25.0
    assert o["total"] == 14


# ═══════════════════════════════════════════════════════════════════════════
# 4) 🔴 Mantinely, které platí i pro TENHLE krok
# ═══════════════════════════════════════════════════════════════════════════

def test_projekce_pro_dohled_je_cista_pamet():
    """Projekce čte JEN hotový snapshot — ⛔ žádná DB, ⛔ žádný await.
    (Kdyby se dohledová projekce začala ptát DB per smyčka, ⛔ zpomalila by
    ``/system`` — a tím ranní pohled na alarmy.)"""
    assert not inspect.iscoroutinefunction(ads._outcome_projection)
    zdroj = inspect.getsource(ads._outcome_projection)
    for zakazane in ("await ", "AsyncSessionLocal", "db.execute", "select("):
        assert zakazane not in zdroj


def test_vypinac_vypne_i_to_co_vidi_dohled(monkeypatch):
    """⭐ Jeden přepínač: vypnuto ⇒ součty se ⛔ nezapisují ⇒ dohled vidí
    ❔ „zatím nevíme" (⛔ ne 0 %). Liveness smyčky na tom ⛔ nezávisí."""
    from config import settings

    monkeypatch.setattr(settings, "task_outcome_recording_enabled", False)
    reg.record_outcome(reg.TASK_NOTIFICATION_OUTCOME, reg.OUTCOME_MISS, key="v")
    reg.record_tick(reg.TASK_NOTIFICATION_OUTCOME, interval_sec=1800)
    reg.record_success(reg.TASK_NOTIFICATION_OUTCOME, processed=1)
    p = _polozka(reg.TASK_NOTIFICATION_OUTCOME)
    assert p["state"] == ads.STATE_OK  # smyčka žije
    assert p["outcome"]["total"] == 0 and p["outcome"]["hit_rate_pct"] is None
    assert p["outcome"]["measured"] is True  # měří, jen je zrovna vypnuto
