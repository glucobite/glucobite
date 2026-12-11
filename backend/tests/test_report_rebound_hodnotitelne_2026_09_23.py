"""Post-hypo Rebound Rate — jmenovatel jen z HODNOTITELNÝCH příhod (2026-09-23).

⭐ `GB-REP-REBOUND` (část „jmenovatel") — zbytek z AUD8-037
--------------------------------------------------------------
Rebound rate (M203) dělil VŠEMI hypoglykémiemi — i těmi, po kterých CGM
120 minut ⛔ vůbec neměřil. Ty se tiše počítaly jako „bez reboundu"
a procento stlačovaly dolů. Sesterská sekce „Léčba hypoglykémie"
(``_build_rescue_section``) to od 7/2026 dělá správně (``rebound_evaluable``)
— M203 ne. Dvě definice téže veličiny v jednom dokumentu.

⭐⭐ Doktrína projektu: *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*

🔴 MĚNÍ KLINICKÉ ČÍSLO (u pacienta s výpadkem senzoru po hypo procento
STOUPNE) ⇒ v reportu MUSÍ být vidět, z kolika příhod se počítalo a kolik
zůstalo bez dat. Bez výpadků = BIT-IDENTICKÝ výsledek.

⚠️ Práh (> 10,0 mmol/L, mezinárodní TAR) se tímto ⛔ NEMĚNÍ — část „práh"
z `GB-REP-REBOUND` je rozhodnutí majitele (viz `_REBOUND_THRESHOLD_MMOL`).
Tady se hlídá jen, že obě sekce používají JEDNU konstantu.

⚠️ Testy běží BEZ DB (``--noconftest``). Sekce nad ``report_html`` potřebují
Python 3.12 (sandbox 3.10 ⇒ ty se přeskočí, ⛔ ne zelené).

Spuštění::

    DATABASE_URL=postgresql+asyncpg://u:p@localhost/x JWT_SECRET_KEY=x \\
    python -m pytest tests/test_report_rebound_hodnotitelne_2026_09_23.py -q --noconftest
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
    """CGM řádky (minuta od _T0, hodnota) — seřazené vzestupně."""
    return sorted(
        (SimpleNamespace(timestamp=_T0 + timedelta(minutes=m), value=v) for m, v in points),
        key=lambda r: r.timestamp,
    )


# ═══════════════════════════════════════════════════════════════════════════
#  1. ⭐ Jmenovatel = hodnotitelné příhody
# ═══════════════════════════════════════════════════════════════════════════

def test_priboda_bez_cgm_v_okne_je_nehodnotitelna_ne_bez_reboundu():
    """3 hypo: 1× rebound, 1× bez reboundu, 1× senzor v okně mlčel.

    Dřív: 1 z 3 = 33,3 %. Správně: 1 z 2 hodnotitelných = 50 %.
    """
    hypos = [_hypo(0), _hypo(600), _hypo(1200)]
    rows = _rows([
        (30, 12.5),          # po 1. hypo: rebound
        (630, 7.0), (660, 8.0),  # po 2. hypo: bez reboundu
        # po 3. hypo (1200–1340): ⛔ nic
        (1500, 6.0),         # až po okně
    ])
    out = er._calc_rebound_rate(hypos, rows)
    assert out["rebound_count"] == 1
    assert out["total_hypos"] == 3, "`total_hypos` zůstává = všechny hypo (zpětná kompatibilita)"
    assert out["rebound_evaluable"] == 2
    assert out["rebound_unevaluable"] == 1
    assert out["rebound_rate_pct"] == 50.0
    assert out["rebound_rate_pct"] != pytest.approx(33.3), "pořád se dělí všemi hypo"


def test_zadna_hodnotitelna_je_nevime_ne_nula_procent():
    """Hypo jsou, ale CGM po žádné neměřil ⇒ ❔ None, ⛔ ne 0 % („bez rizika")."""
    hypos = [_hypo(0), _hypo(600)]
    out = er._calc_rebound_rate(hypos, _rows([(2000, 6.0)]))
    assert out["rebound_rate_pct"] is None
    assert out["rebound_evaluable"] == 0 and out["rebound_unevaluable"] == 2
    assert out["total_hypos"] == 2


def test_bez_hypo_je_none_a_nuly():
    out = er._calc_rebound_rate([], _rows([(0, 6.0)]))
    assert out == {**out, "rebound_count": 0, "total_hypos": 0,
                   "rebound_evaluable": 0, "rebound_unevaluable": 0,
                   "rebound_rate_pct": None}


@pytest.mark.parametrize("n_hypo,n_rebound", [(1, 0), (4, 1), (8, 5), (10, 10)])
def test_plna_data_daji_bit_identicky_vysledek(n_hypo, n_rebound):
    """Každá hypo má čtení v okně ⇒ starý vzorec (count / všechny) == nový."""
    hypos = [_hypo(i * 600) for i in range(n_hypo)]
    pts = []
    for i in range(n_hypo):
        pts.append((i * 600 + 40, 12.0 if i < n_rebound else 7.0))
    out = er._calc_rebound_rate(hypos, _rows(pts))
    stary = round(n_rebound / n_hypo * 100, 1)
    assert out["rebound_rate_pct"] == stary
    assert out["rebound_evaluable"] == n_hypo and out["rebound_unevaluable"] == 0


def test_okno_je_inkluzivni_od_konce_prihody_120_min():
    """Čtení přesně na hraně okna (konec + 120 min) se počítá; o minutu dál ne.
    (Stejné INKLUZIVNÍ okno jako před refaktorem — AUD8-015.)"""
    hypo = _hypo(0, duration_min=20)  # konec = 20 min, okno do 140 min
    assert er._calc_rebound_rate([hypo], _rows([(140, 11.0)]))["rebound_count"] == 1
    out = er._calc_rebound_rate([hypo], _rows([(141, 11.0)]))
    assert out["rebound_count"] == 0 and out["rebound_evaluable"] == 0
    # čtení PŘED koncem příhody do okna nepatří
    out2 = er._calc_rebound_rate([hypo], _rows([(10, 11.0)]))
    assert out2["rebound_evaluable"] == 0


def test_prah_je_sdilena_konstanta_a_neni_cil_pacienta():
    """⚠️ Práh se tímto ⛔ nemění (rozhodnutí majitele). Hlídá se: (a) hodnota
    10,0 na hraně — 10,0 ⛔ není rebound, 10,1 ano; (b) obě sekce reportu
    (M203 i „Léčba hypoglykémie") čtou JEDNU konstantu, ⛔ dvě kopie."""
    hypo = _hypo(0)
    assert er._calc_rebound_rate([hypo], _rows([(30, 10.0)]))["rebound_count"] == 0
    assert er._calc_rebound_rate([hypo], _rows([(30, 10.1)]))["rebound_count"] == 1
    assert er._REBOUND_THRESHOLD_MMOL == 10.0
    src_rescue = inspect.getsource(er._build_rescue_section)
    assert "_REBOUND_THRESHOLD_MMOL" in src_rescue, (
        "sekce Léčba hypoglykemie má vlastní kopii prahu - dvě pravdy téhož")
    assert "> 10.0" not in src_rescue.split('"""', 2)[-1], "natvrdo 10.0 v kódu rescue sekce"


def test_endpoint_vola_helper_a_nema_vlastni_smycku():
    """🪤 Funkce, kterou nikdo nevolá, nic neopravuje."""
    src = (_BACKEND / "routers" / "export_report.py").read_text(encoding="utf-8")
    # 23. 9. 2026 (druhé měřítko): volání dostalo `patient_threshold=` — viz
    # test_report_rebound_dve_meritka_2026_09_23.py; helper je pořád ten jediný.
    assert re.search(r'advanced\["rebound_rate"\] = _calc_rebound_rate\(\s*hypo_ev, cgm_rows',
                     src), "endpoint už nevolá _calc_rebound_rate"
    # stará inline smyčka je pryč
    assert "_total_hypos_rb" not in src


# ═══════════════════════════════════════════════════════════════════════════
#  2. 🔴 V REPORTU JE VIDĚT, Z ČEHO SE POČÍTALO
# ═══════════════════════════════════════════════════════════════════════════

def _render(rebound: dict) -> str:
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
        # ⚠️ Tabulka „Pokrocile CGM metriky" se kreslí jen při modd/lbgi/hbgi > 0
        # (B21 2. 10. 2026: MAGE odstraněno v B21.6 ⇒ tabulku zapíná modd).
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 75.0, "modd": 2.0, "rebound_rate": rebound},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


_rh = pytest.mark.skipif(rh is None, reason=_RH_DUVOD or "")


@_rh
def test_report_pise_hodnotitelne_a_kolik_bylo_bez_dat():
    html = _render({"rebound_count": 1, "total_hypos": 3, "rebound_evaluable": 2,
                    "rebound_unevaluable": 1, "rebound_rate_pct": 50.0})
    assert "50% (1 z 2 hodnotitelných příhod" in html
    assert "1 bez CGM dat v okně (nehodnoceno)" in html
    assert "(1 z 3 příhod)" not in html, "šablona pořád píše starý jmenovatel"


@_rh
def test_report_bez_vypadku_nepise_nic_o_nehodnocenych():
    html = _render({"rebound_count": 2, "total_hypos": 8, "rebound_evaluable": 8,
                    "rebound_unevaluable": 0, "rebound_rate_pct": 25.0})
    assert "25% (2 z 8 hodnotitelných příhod)" in html
    assert "bez CGM dat v okně" not in html


@_rh
def test_report_nizke_riziko_vyzaduje_5_hodnotitelnych_ne_5_hypo():
    """8 hypo, ale jen 3 hodnotitelné ⇒ ⛔ „Nizke riziko" z 3 příhod neunese."""
    html = _render({"rebound_count": 0, "total_hypos": 8, "rebound_evaluable": 3,
                    "rebound_unevaluable": 5, "rebound_rate_pct": 0.0})
    assert "Nízké riziko rebound hyperglykemie" not in html
    # 🟡 D6-4 (5. 10. 2026, S5-06): verdikt „riziko" zrušen úplně ⇒ ani „Prilis
    # malo prihod pro zaver"; místo něj popis dat s počtem hodnotitelných příhod.
    assert "Příliš málo příhod pro závěr" not in html
    assert "následoval po <b>0</b> z <b>3</b> hypo epizod (0 %)." in html


@_rh
def test_report_vsechny_nehodnotitelne_rekne_proc_a_nedava_nulu():
    html = _render({"rebound_count": 0, "total_hypos": 4, "rebound_evaluable": 0,
                    "rebound_unevaluable": 4, "rebound_rate_pct": None})
    assert "4 příhod, žádná s CGM daty v okně" in html
    assert "Nedostatek dat" in html
    # 🪤 Jen řádek ukazatele — jinde v reportu „0% (idealne)" (TAR2) je legitimně.
    _i = html.index("Post-hypo Rebound Rate</b>")
    _radek = html[_i:html.index('<tr class="dr">', _i)]
    assert "0% (" not in _radek


@_rh
def test_stary_snapshot_bez_evaluable_se_kresli_jako_driv():
    """🪤 Starší snapshoty klíč `rebound_evaluable` nemají ⇒ fallback na
    `total_hypos`, ⛔ ne pád a ⛔ ne „0 hodnotitelných"."""
    html = _render({"rebound_count": 1, "total_hypos": 8, "rebound_rate_pct": 12.5})
    assert "12% (1 z 8 hodnotitelných příhod)" in html or "13% (1 z 8 hodnotitelných příhod)" in html
    # 🟡 D6-4 (5. 10. 2026, S5-06): místo verdiktu „Nizke riziko…" popis dat
    # (starý snapshot bez `threshold_mmol` ⇒ práh 10,0 = STD_TIR_HIGH).
    assert "Nízké riziko rebound hyperglykemie" not in html
    assert "Vzestup nad 10,0 mmol/L následoval po <b>1</b> z <b>8</b> hypo epizod" in html


def test_popisek_v_sablone_vysvetluje_jmenovatel_i_prah():
    """Statika nad textem šablony (běží i na 3.10): popisek u ukazatele říká,
    že jmenovatel jsou jen příhody s daty a že práh je mezinárodní."""
    src = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    m = re.search(r"Post-hypo Rebound Rate = %[^<]*", src)
    assert m, "popisek ukazatele zmizel"
    popisek = m.group(0)
    assert "Jmenovatel = jen příhody, po kterých CGM v tom okně měřil" in popisek
    assert "nehodnotitelná" in popisek
    assert "mezinárodní práh" in popisek
    assert "23. 9. 2026" in popisek, "změna klinického čísla musí být v reportu datovaná"
