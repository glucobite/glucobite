"""SYAI-1 (vlna Syai + R1 + Tvůj server, 27. 10. 2026) — Syai je TŘETÍ CGM
zdroj ve skupině „vím, kolik mám cukru?" (`policy.CGM_INGEST_SOURCES`).

⭐ Rozhodnutí majitele (25. 10. 2026, Q5): Syai = *„dalsi moznost pripojeni
senzoru"* — plnohodnotná volba vedle Libre / Dexcom. Runbook vlny §3.4 + Syai
runbook §3.3 A1: bez `syai` ve skupině by pacient JEN se Syai byl
„NEPŘITÉKAJÍ DATA" (falešný poplach) a Syai by se nepočítal do „glykémie teče".

CO SE ZAMYKÁ
------------
1. 🔴 Dnes spadne: Syai teče, Dexcom i Libre mlčí ⇒ dnes poplach
   „NEPŘITÉKÁ GLYKÉMIE"; po opravě glykémie teče (Syai) a ⛔ poplach.
2. Syai, který zatím NIKDO nemá (`not_instrumented` / `not_configured`), ⛔ nedrží
   skupinu v poruše a ⛔ nikam nezvoní.
3. Mlčí-li Syai a teče Dexcom ⇒ jen ⚠️ tichá poznámka (ztracená záloha).
4. Mlčí VŠECHNO ⇒ poplach jde ven dál (⛔ Syai nic neschová).
5. Popisky „Syai" na obrazovce i ve zprávě (⛔ syrový klíč).
"""
from __future__ import annotations

from pathlib import Path

from app.policy import (
    CGM_INGEST_SOURCES,
    INGEST_SOURCE_LABELS,
    PATIENT_SOURCE_LABELS,
    classify_ingest,
    ingest_source_text,
)

_SABLONY = Path(__file__).resolve().parents[1] / "app" / "templates"


def test_syai_je_ve_skupine_cgm_2026_10_27():
    assert "syai" in CGM_INGEST_SOURCES
    # ⛔ Garmin / Oura / HC CGM nejsou ani dál.
    assert not ({"garmin", "oura", "health_connect"} & CGM_INGEST_SOURCES)


def test_jen_syai_tece_neni_falesny_poplach_dohledu_2026_10_27():
    """🔴 Dnes: `syai` mimo skupinu ⇒ Dexcom + Libre `stale` = „neteče nic"."""
    verdict = classify_ingest([
        ("dexcom", "stale"), ("libre", "stale"), ("syai", "ok"),
    ])
    assert verdict.glucose_flowing is True
    assert verdict.cgm_flowing == ("syai",)
    assert verdict.alerting == ()
    assert set(verdict.cgm_backup_lost) == {"dexcom", "libre"}


def test_syai_nikdo_nema_nedrzi_skupinu_v_poruse_2026_10_27():
    for stav in ("not_instrumented", "not_configured"):
        verdict = classify_ingest([("dexcom", "ok"), ("syai", stav)])
        assert verdict.glucose_flowing is True, stav
        assert verdict.alerting == (), stav
        assert "syai" not in verdict.cgm_backup_lost, stav


def test_syai_mlci_dexcom_tece_jen_ticha_poznamka_2026_10_27():
    verdict = classify_ingest([("dexcom", "ok"), ("syai", "stale")])
    assert verdict.alerting == ()
    assert verdict.cgm_backup_lost == ("syai",)


def test_mlci_vsechno_poplach_dal_jde_ven_2026_10_27():
    verdict = classify_ingest([("dexcom", "stale"), ("libre", "stale"), ("syai", "stale")])
    assert verdict.glucose_flowing is False
    assert set(verdict.alerting) == {"dexcom", "libre", "syai"}


def test_zapadka_bez_dat_syai_nezvoni_2026_10_27():
    """Hlídač zvoní jen na zdroje, od kterých MÁ důvod čekat data (západka)."""
    verdict = classify_ingest(
        [("dexcom", "stale"), ("syai", "stale")], watched={"dexcom"},
    )
    assert verdict.alerting == ("dexcom",)


def test_popisky_syai_2026_10_27():
    assert INGEST_SOURCE_LABELS["syai"] == "Syai"
    assert ingest_source_text("syai") == "Syai"
    assert PATIENT_SOURCE_LABELS["syai"] == "🩸 Syai"
    system = (_SABLONY / "system.html").read_text(encoding="utf-8")
    assert "'syai':'Syai'" in system
