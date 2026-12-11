"""Post-hypo Rebound Rate — DVĚ MĚŘÍTKA, OBĚ VIDĚT (rozhodnutí majitele 23. 9. 2026).

ROZHODNUTÍ MAJITELE 23. 9. 2026 (`GB-REP-REBOUND`, část „práh")
---------------------------------------------------------------
*„nechat 10 do reportu, nechat 10 — a případně dát další metriku uživatelské
prahy → to už jsme jednou řešili!"*

Týž vzor jako TIR 18. 9. 2026 („DVĚ MĚŘÍTKA, OBĚ VŽDY VIDĚT — hlavní za
cílem PACIENTA, vedlejší mezinárodní 3,9–10,0", `build_tir_scale_note`),
jen s obrácenými rolemi:

  * **HLAVNÍ** = mezinárodní práh > 10,0 mmol/L (`_REBOUND_THRESHOLD_MMOL`).
    ⛔ NEMĚNÍ SE — bit-identické s dneškem. Verdikt („nízké/střední/vysoké
    riziko") je JEN z něj.
  * **VEDLEJŠÍ** = táž data, týž jmenovatel (jen hodnotitelné příhody), ale
    práh = horní mez PACIENTA (`user_profiles.target_high`).

⭐⭐ *Chybějící údaj je NEZNALOST, ⛔ ne výchozí hodnota.* Pacient bez vlastní
meze ⇒ druhé číslo se NEDOSAZUJE (žádné tiché 10,0). Pacient s mezí přesně
10,0 ⇒ ⛔ ne dvakrát totéž, řekne se, že se shodují.

⚠️ Testy běží BEZ DB (``--noconftest``). Sekce nad ``report_html`` potřebují
Python 3.12 (sandbox 3.10 ⇒ ty se přeskočí, ⛔ ne zelené).

Spuštění::

    DATABASE_URL=postgresql+asyncpg://u:p@localhost/x JWT_SECRET_KEY=x \\
    python -m pytest tests/test_report_rebound_dve_meritka_2026_09_23.py -q --noconftest
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from routers import export_report as er

try:  # report_html má f-stringy, které Python 3.10 nepřeloží
    import routers.report_html as rh
    _RH_DUVOD = None
except SyntaxError as e:  # pragma: no cover — jen sandbox 3.10
    rh = None
    _RH_DUVOD = f"report_html potřebuje Python 3.12: {e}"

_BACKEND = Path(__file__).resolve().parents[1]
_T0 = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)


# ═══════════════════════════════════════════════════════════════════════════
#  Pomůcky
# ═══════════════════════════════════════════════════════════════════════════

def _hypo(start_min: int, duration_min: int = 20) -> dict:
    return {"start": (_T0 + timedelta(minutes=start_min)).isoformat(),
            "duration_min": duration_min}


def _rows(points: list[tuple[int, float]]) -> list:
    return sorted(
        (SimpleNamespace(timestamp=_T0 + timedelta(minutes=m), value=v) for m, v in points),
        key=lambda r: r.timestamp,
    )


# 4 hypo, všechny hodnotitelné; vrcholy v okně: 12,0 / 8,5 / 7,0 / 10,0
#   > 10,0  ⇒ 1 rebound   (hlavní)
#   > 7,8   ⇒ 3 reboundy  (pacient s přísnějším cílem)
_HYPOS = [_hypo(i * 600) for i in range(4)]
_PTS = _rows([(40, 12.0), (640, 8.5), (1240, 7.0), (1840, 10.0)])


# ═══════════════════════════════════════════════════════════════════════════
#  1. ⭐ Výpočet — dvě čísla vedle sebe
# ═══════════════════════════════════════════════════════════════════════════

def test_pacient_s_prahem_7_8_dostane_obe_cisla():
    out = er._calc_rebound_rate(_HYPOS, _PTS, patient_threshold=7.8)
    # hlavní — beze změny
    assert out["rebound_count"] == 1
    assert out["rebound_evaluable"] == 4
    assert out["rebound_rate_pct"] == 25.0
    assert out["threshold_mmol"] == 10.0
    # vedlejší — týž jmenovatel, jiný práh
    assert out["patient_threshold_mmol"] == 7.8
    assert out["patient_threshold_is_intl"] is False
    assert out["rebound_count_patient"] == 3
    assert out["rebound_rate_patient_pct"] == 75.0


def test_pacient_bez_vlastniho_prahu_ma_druhe_cislo_nevime():
    """⭐⭐ Chybějící mez v profilu = NEZNALOST. ⛔ Ne 10,0 „jako jeho"."""
    out = er._calc_rebound_rate(_HYPOS, _PTS)  # patient_threshold nezadán
    assert out["rebound_rate_pct"] == 25.0
    assert out["patient_threshold_mmol"] is None
    assert out["patient_threshold_is_intl"] is None
    assert out["rebound_count_patient"] is None
    assert out["rebound_rate_patient_pct"] is None
    # explicitní None = totéž
    out2 = er._calc_rebound_rate(_HYPOS, _PTS, patient_threshold=None)
    assert out2 == out


def test_pacient_s_prahem_presne_10_je_oznacen_jako_shodny():
    out = er._calc_rebound_rate(_HYPOS, _PTS, patient_threshold=10.0)
    assert out["patient_threshold_is_intl"] is True
    # čísla se nutně shodují — šablona je proto ⛔ nepíše dvakrát
    assert out["rebound_rate_patient_pct"] == out["rebound_rate_pct"] == 25.0
    assert out["rebound_count_patient"] == out["rebound_count"] == 1


def test_hranice_prahu_pacienta_je_ostra_stejne_jako_mezinarodni():
    """10,0 ⛔ není rebound za 10,0; u pacienta 7,8 je 7,8 ⛔ ne, 7,9 ano."""
    hypo = _hypo(0)
    assert er._calc_rebound_rate([hypo], _rows([(30, 7.8)]), patient_threshold=7.8)["rebound_count_patient"] == 0
    assert er._calc_rebound_rate([hypo], _rows([(30, 7.9)]), patient_threshold=7.8)["rebound_count_patient"] == 1


def test_vedlejsi_cislo_ma_tyz_jmenovatel_nehodnotitelne_nevstupuji():
    """⭐ Jmenovatel zůstává „jen hodnotitelné" — pro OBĚ čísla."""
    hypos = [_hypo(0), _hypo(600), _hypo(1200)]
    rows = _rows([(30, 9.0), (630, 7.0), (2000, 6.0)])  # 3. hypo bez dat v okně
    out = er._calc_rebound_rate(hypos, rows, patient_threshold=7.8)
    assert out["rebound_evaluable"] == 2 and out["rebound_unevaluable"] == 1
    assert out["rebound_rate_pct"] == 0.0            # 0 z 2 (> 10,0)
    assert out["rebound_rate_patient_pct"] == 50.0   # 1 z 2 (> 7,8)


def test_zadna_hodnotitelna_je_none_i_pro_pacienta():
    out = er._calc_rebound_rate([_hypo(0)], _rows([(2000, 6.0)]), patient_threshold=7.8)
    assert out["rebound_rate_pct"] is None
    assert out["rebound_rate_patient_pct"] is None
    assert out["patient_threshold_mmol"] == 7.8


# ═══════════════════════════════════════════════════════════════════════════
#  2. ⭐⭐ HLAVNÍ ČÍSLO BIT-IDENTICKÉ S DNEŠKEM — ve všech případech
# ═══════════════════════════════════════════════════════════════════════════

_HLAVNI_KLICE = ("rebound_count", "total_hypos", "rebound_evaluable",
                 "rebound_unevaluable", "rebound_rate_pct", "threshold_mmol", "window_min")


@pytest.mark.parametrize("patient_threshold", [None, 7.8, 10.0, 8.9, 11.5])
@pytest.mark.parametrize("scenar", [
    # (hypo start-minuty, [(minuta, hodnota)])
    ([0, 600, 1200, 1800], [(40, 12.0), (640, 8.5), (1240, 7.0), (1840, 10.0)]),
    ([0, 600, 1200], [(30, 9.0), (630, 7.0), (2000, 6.0)]),          # 1 nehodnotitelná
    ([0, 600], [(2000, 6.0)]),                                        # žádná hodnotitelná
    ([], [(0, 6.0)]),                                                 # bez hypo
    ([0, 600, 1200, 1800, 2400], [(20, 10.1), (620, 10.0), (1220, 13.9), (1820, 3.5), (2420, 7.8)]),
])
def test_hlavni_cislo_je_bit_identicke_s_dneskem(scenar, patient_threshold):
    starts, pts = scenar
    hypos = [_hypo(s) for s in starts]
    rows = _rows(pts)
    stary = er._calc_rebound_rate(hypos, rows)                     # dnešní volání (bez prahu)
    novy = er._calc_rebound_rate(hypos, rows, patient_threshold=patient_threshold)
    for k in _HLAVNI_KLICE:
        assert novy[k] == stary[k], f"hlavní klíč {k} se změnil (práh pacienta {patient_threshold})"
    assert er._REBOUND_THRESHOLD_MMOL == 10.0


def test_endpoint_posila_surovou_mez_z_profilu_ne_fallback_10():
    """🪤 `_tir_high` v jádru má fallback `or 10.0` — do reboundu ⛔ nesmí.
    Volání musí číst surové `target_high` a při None poslat None."""
    src = inspect.getsource(er._build_report_data_core)
    call_i = src.index("_calc_rebound_rate(")
    blok = src[call_i - 600:call_i + 200]
    assert "patient_threshold=_rebound_patient_high" in blok
    assert re.search(r"_up_rd\.target_high is not None", blok), "chybí kontrola None"
    assert "else None" in blok
    assert not re.search(r"patient_threshold\s*=\s*_tir_high\b", src), (
        "do reboundu se posílá _tir_high s fallbackem 10,0 — chybějící mez by se tvářila jako pacientova")


# ═══════════════════════════════════════════════════════════════════════════
#  3. 🔴 V REPORTU: u obou čísel je napsáno, co to je; verdikt z 10,0
# ═══════════════════════════════════════════════════════════════════════════

def _render(rebound: dict, target_high: float | None = 10.0) -> str:
    now = datetime.now(timezone.utc)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=1.0, tar1_percent=24.0,
            below_target_percent=1.0, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(period_days=14),
        # B21 (2. 10. 2026): MAGE odstraněno (B21.6) ⇒ tabulku zapíná modd.
        advanced={"user_profile": {"target_low": 3.9, "target_high": target_high or 10.0},
                  "tir_std_pct": 75.0, "modd": 2.0, "rebound_rate": rebound},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


_rh = pytest.mark.skipif(rh is None, reason=_RH_DUVOD or "")


def _radek_ukazatele(html: str) -> str:
    """Jen buňky řádku „Post-hypo Rebound Rate" (bez popisku pod ním)."""
    i = html.index("Post-hypo Rebound Rate</b>")
    return html[i:html.index('<tr class="dr">', i)]


@_rh
def test_report_pacient_7_8_obe_cisla_obe_popsana_verdikt_z_10():
    out = er._calc_rebound_rate(_HYPOS, _PTS, patient_threshold=7.8)
    html = _render(out, target_high=7.8)
    radek = _radek_ukazatele(html)
    # hlavní — přesně jako dnes
    assert "25% (1 z 4 hodnotitelných příhod)" in radek
    # vedlejší — s popisem, čí práh to je
    assert "Vedlejší</b> (za horní mezí <b>pacienta</b> &gt;7,8 mmol/L): <b>75%</b> (3 z 4 hodnotitelných příhod)" in radek
    assert "ze stejných dat, ale za jiný práh" in radek
    assert "nejde o rozpor" in radek
    # ⚠️ popis vpravo z HLAVNÍHO čísla: 25 % (1 z 4), ⛔ ne 75 %
    # 🟡 D6-4 (5. 10. 2026, S5-06): verdikt „Stredni / Vysoke riziko" zrušen ⇒
    # kontroluje se popis dat z hlavního čísla a „Popis vpravo…" místo „Verdikt…".
    assert "riziko rebound hyperglykemie" not in radek
    assert "následoval po <b>1</b> z <b>4</b> hypo epizod (25 %)." in radek
    # 🟡 R-1.6 (6. 10. 2026, N-7): „Popis vpravo" → „Popis ve sloupci Co meri".
    assert "Popis vpravo" not in radek
    assert "Popis ve sloupci Co měří je jen z hlavního čísla (mezinárodní práh 10,0)" in radek


@_rh
def test_report_verdikt_nizke_riziko_plati_i_kdyz_pacientske_cislo_je_vysoke():
    """Přísnější cíl ⛔ nesmí vyrobit riziko, které za 10,0 není."""
    hypos = [_hypo(i * 600) for i in range(6)]
    pts = _rows([(i * 600 + 40, 9.5) for i in range(6)])  # 6× > 7,8; 0× > 10,0
    out = er._calc_rebound_rate(hypos, pts, patient_threshold=7.8)
    assert out["rebound_rate_pct"] == 0.0 and out["rebound_rate_patient_pct"] == 100.0
    radek = _radek_ukazatele(_render(out, target_high=7.8))
    assert "0% (0 z 6 hodnotitelných příhod)" in radek
    assert "<b>100%</b> (6 z 6 hodnotitelných příhod)" in radek
    # 🟡 D6-4 (5. 10. 2026, S5-06): bez verdiktu — popis z hlavního čísla (0 z 6).
    assert "následoval po <b>0</b> z <b>6</b> hypo epizod (0 %)." in radek
    assert "riziko" not in radek


@_rh
def test_report_pacient_bez_prahu_jen_hlavni_druhe_nedosazene():
    out = er._calc_rebound_rate(_HYPOS, _PTS)  # bez prahu pacienta
    html = _render(out, target_high=None)
    radek = _radek_ukazatele(html)
    assert "25% (1 z 4 hodnotitelných příhod)" in radek
    assert "nemá v profilu vlastní horní mez, druhé číslo nelze spočítat" in radek
    # ⛔ žádné druhé procento, ⛔ žádné „10,0 = práh pacienta"
    assert radek.count("hodnotitelných příhod") == 1
    assert "za horní mezí <b>pacienta</b>" not in radek
    assert "se shoduje" not in radek


@_rh
def test_report_pacient_s_prahem_10_neukazuje_dvakrat_totez():
    out = er._calc_rebound_rate(_HYPOS, _PTS, patient_threshold=10.0)
    radek = _radek_ukazatele(_render(out, target_high=10.0))
    assert "25% (1 z 4 hodnotitelných příhod)" in radek
    assert "Horní mez pacienta (10,0 mmol/L) se shoduje s mezinárodním prahem, obě čísla jsou proto stejná" in radek
    assert radek.count("hodnotitelných příhod") == 1, "totéž číslo dvakrát"
    assert "Vedlejší</b>" not in radek


@_rh
def test_stary_snapshot_bez_klicu_druheho_meritka_se_kresli_jako_dnes():
    """🪤 Starší snapshoty klíče `patient_threshold_mmol` nemají ⇒ nic se
    nedomýšlí — ani „nemá mez", ani „shoduje se"."""
    radek = _radek_ukazatele(_render({"rebound_count": 1, "total_hypos": 4, "rebound_evaluable": 4,
                                      "rebound_unevaluable": 0, "rebound_rate_pct": 25.0}))
    assert "25% (1 z 4 hodnotitelných příhod)" in radek
    assert "Vedlejší" not in radek and "shoduje" not in radek and "nemá v profilu" not in radek


@_rh
def test_helper_note_sam_o_sobe_ctyri_stavy():
    """Module-level helper (vzor `build_tir_scale_note`) — bez DTO."""
    assert rh.build_rebound_scale_note({"rebound_rate_pct": 25.0}) == ''
    assert "nelze spočítat" in rh.build_rebound_scale_note({"patient_threshold_mmol": None})
    assert "se shoduje" in rh.build_rebound_scale_note(
        {"patient_threshold_mmol": 10.0, "patient_threshold_is_intl": True})
    # liší se, ale nic hodnotitelného ⇒ '' (hlavní buňka už říká „nedostatek dat")
    assert rh.build_rebound_scale_note(
        {"patient_threshold_mmol": 7.8, "patient_threshold_is_intl": False,
         "rebound_rate_patient_pct": None}) == ''


def test_popisek_v_sablone_vysvetluje_obe_meritka():
    """Statika nad textem šablony (běží i na 3.10): popisek říká, které
    číslo je které, že verdikt je z 10,0 a že se chybějící mez nedosazuje."""
    src = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    m = re.search(r"Post-hypo Rebound Rate = %.*?</td></tr>", src)
    assert m, "popisek ukazatele zmizel"
    popisek = m.group(0)
    assert "Ukazatel se uvádí ve dvou měřítkách" in popisek
    assert "<b>hlavní</b> = mezinárodní práh &gt;10,0 mmol/L" in popisek
    # 🟡 D6-4 (5. 10. 2026, S5-06): verdikt „riziko" zrušen ⇒ ani v popisku.
    assert "z něj je verdikt riziko" not in popisek
    assert "<b>vedlejší</b> = horní mez pacienta z jeho profilu" in popisek
    assert "nedosazuje se 10,0" in popisek
    # verdikt v kódu je JEN z `_rebound_pct` (hlavní), ⛔ ne z pacientského
    assert not re.search(r"_rebound_interp\s*=.*patient", src)
    assert "rebound_rate_patient_pct\") > 50" not in src
