"""„Dny bez hypoglykémie" se počítají JEN ze ZMĚŘENÝCH dnů (2026-09-23).

⭐ ROZHODNUTÍ MAJITELE 23. 9. 2026 (`GB-REP-WELLNESS-HYPOFREE`)
------------------------------------------------------------
Ukazatel „Bez hypo" ve wellness skóre reportu dělil počtem VŠECH dnů období
(``period_days``). Den, kdy senzor neměřil, se tak počítal jako den bez
hypoglykémie ⇒ delší výpadek senzoru report NADHODNOCOVAL.

⭐⭐ Doktrína projektu: *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
Stejný vzor jako sesterské rozhodnutí 16. 9. 2026 („0 % TIR dává 0 bodů",
``if tir is not None``).

⚠️ „ZMĚŘENÝ DEN" = EXISTUJÍCÍ DEFINICE, ne nová:
``quality.valid_days`` = ``len(cgm.daily_tir)`` = počet lokálních
kalendářních dnů s aspoň jedním čtením senzoru (``CGM_SENSOR_ONLY``).
Report ji předává do ``_calc_gbite_wellness(measured_days=...)``.

🔴 Je to klinické číslo, které vidí lékař ⇒ v reportu MUSÍ být vidět,
z kolika dnů se počítalo.

⚠️ Testy běží BEZ DB (``--noconftest``); DB se nikde nedotýkají.

Spuštění (⚠️ sandbox má Python 3.10, report_html potřebuje 3.12):

    DATABASE_URL=... JWT_SECRET_KEY=... \\
    python -m pytest tests/test_wellness_hypo_free_measured_days_2026_09_23.py -q --noconftest
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh


# ═══════════════════════════════════════════════════════════════════════════
#  Pomůcky
# ═══════════════════════════════════════════════════════════════════════════

def _hypo(day: int) -> dict:
    """Jedna hypoglykemická událost v daném dni období (lokální datum)."""
    return {"start_date_local": f"2026-09-{day:02d}", "start": f"2026-09-{day:02d}T03:00:00"}


def _score(*, period_days: int, hypo_days: list[int], measured_days=None,
           tir: float = 75.0, **extra) -> dict:
    """Wellness jen z CGM složek (bez prstenu) — čistá otázka „Bez hypo"."""
    kw = dict(tir=tir, period_days=period_days,
              hypo_events=[_hypo(d) for d in hypo_days],
              oura_readiness=None, oura_sleep_score=None, oura_hrv_trend=None,
              cgm_readings=1000, oura_state="not_used")
    if measured_days is not None:
        kw["measured_days"] = measured_days
    kw.update(extra)
    return er._calc_gbite_wellness(**kw)


def _render(wellness: dict, *, period_days: int = 30) -> str:
    """Plný render ``_build_html`` s daným wellness objektem."""
    now = datetime.now(timezone.utc)
    data = er.ReportDataResponse(
        period_days=period_days,
        period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=1.0, tar1_percent=24.0,
            below_target_percent=1.0, total_readings=1000,
            avg_glucose=6.5, sensor_active_percent=60.0,
        ),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(period_days=period_days),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 75.0, "gbite_wellness": wellness},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


# ═══════════════════════════════════════════════════════════════════════════
#  1. ⭐ Jmenovatel = ZMĚŘENÉ dny, ⛔ ne dny období
# ═══════════════════════════════════════════════════════════════════════════

def test_hypo_free_pocita_ze_zmerenych_dnu_16_z_18_ne_28_z_30():
    """30denní období, 18 změřených dnů, 2 s hypoglykémií ⇒ 16 z 18.

    Dřív: 30 − 2 = 28 z 30 = 93,3 % ⇒ 19 bodů — a 12 dnů, kdy senzor neměřil,
    se tvářilo jako 12 dnů bez hypoglykémie.
    """
    w = _score(period_days=30, hypo_days=[3, 11], measured_days=18)
    c = w["components"]["hypo_free"]

    assert c["days"] == 16, "dny bez hypo se musí odečítat od ZMĚŘENÝCH dnů"
    assert c["measured_days"] == 18
    assert c["total"] == 30, "`total` zůstává = dny období (zpětná kompatibilita)"
    assert c["value"] == pytest.approx(round(16 / 18 * 100, 1))
    assert c["value"] != pytest.approx(round(28 / 30 * 100, 1)), "pořád se dělí obdobím"
    assert c["contribution"] == round(16 / 18 * 20)
    assert c["included"] is True and c["status"] == "included"


def test_hypo_free_stara_cesta_bez_measured_days_zustava_beze_zmeny():
    """``measured_days=None`` = volající nepředal ⇒ jmenovatel ``period_days``
    (stejný vzor jako ``cgm_readings=None``). ⛔ Nezměnit tiše starší volání."""
    w = _score(period_days=30, hypo_days=[3, 11])  # measured_days nepředáno
    c = w["components"]["hypo_free"]
    assert c["days"] == 28 and c["measured_days"] == 30 and c["total"] == 30
    assert c["value"] == pytest.approx(round(28 / 30 * 100, 1))


# ═══════════════════════════════════════════════════════════════════════════
#  2. ⭐⭐ 0 změřených dnů ⇒ ❔ NEVÍME (⛔ ne 0, ⛔ ne 100 %)
# ═══════════════════════════════════════════════════════════════════════════

def test_nula_zmerenych_dnu_znamena_nevime_ne_nulu_ani_sto_procent():
    """Bez jediného změřeného dne ukazatel NEEXISTUJE.

    ⛔ Ne 0 % (tvrdilo by „hypo každý den"), ⛔ ne 100 % (tvrdilo by bezpečí,
    které nikdo neviděl). Složka se ze skóre vynechá jako ``missing_data`` —
    týž mechanismus jako u chybějící složky z prstenu.
    """
    w = _score(period_days=30, hypo_days=[], measured_days=0)
    c = w["components"]["hypo_free"]

    assert c["value"] is None, "❔ nevíme — ne číslo"
    assert c["days"] is None
    assert c["contribution"] is None
    assert c["included"] is False
    assert c["status"] == "missing_data"
    assert c["measured_days"] == 0 and c["total"] == 30

    cf = w["computed_from"]
    assert "hypo_free" in cf["excluded"]
    assert "hypo_free" in cf["missing_data"]
    assert "hypo_free" not in cf["included"]
    assert w["partial"] is True
    # skóre se přeškáluje jen na TIR (30 b.) — ⛔ žádná náhrada za Bez hypo
    assert cf["weight_total"] == 30
    assert w["score"] == round(min(75.0 / 70.0, 1.0) * 100)


def test_nula_zmerenych_dnu_neni_falsy_zamena_s_none():
    """🪤 `0` a `None` ⛔ NEJSOU totéž: 0 = změřeno nic (nevíme),
    None = nepředáno (staré chování). Falsy test by je smíchal."""
    w0 = _score(period_days=14, hypo_days=[], measured_days=0)
    wn = _score(period_days=14, hypo_days=[])
    assert w0["components"]["hypo_free"]["value"] is None
    assert wn["components"]["hypo_free"]["value"] == 100.0


def test_nula_zmerenych_dnu_v_reportu_nekresli_sloupec_a_rekne_proc():
    """Šablona: ❔ nevíme se kreslí šedě jako „nehodnoceno" + důvod,
    ⛔ ne jako plný zelený sloupec 20/20, ⛔ ne jako 0/20."""
    w = _score(period_days=30, hypo_days=[], measured_days=0)
    markup = _render(w, period_days=30)
    assert "GlucoBite Wellness Score" in markup  # TIR drží skóre nad nulou
    m = re.search(r"Bez hypo</span>(.{0,400}?)</div>", markup, re.S)
    assert m, "řádek Bez hypo v boxu skóre chybí"
    row = m.group(1)
    assert "nehodnoceno" in row
    assert "žádný změřený den" in row
    assert "20/20" not in row and "0/20" not in row
    assert "žádný změřený den z 30 dnů období" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  3. ⭐ Všechny dny změřené ⇒ BIT-IDENTICKÝ výsledek se starým výpočtem
# ═══════════════════════════════════════════════════════════════════════════

def _stary_vypocet(period_days: int, hypo_events: list) -> tuple[int, float]:
    """Přesná kopie starého kódu (ř. ~1889–1890 před 23. 9. 2026)."""
    hypo_dates = set()
    for ev in hypo_events:
        d = ev.get("start_date_local") or ev.get("start", "")[:10]
        if d:
            hypo_dates.add(d)
    hypo_free = max(0, period_days - len(hypo_dates))
    hypo_norm = hypo_free / period_days if period_days > 0 else 0.5
    return hypo_free, hypo_norm


@pytest.mark.parametrize("period_days,hypo_days", [
    (30, []), (30, [1]), (30, [2, 5, 9]), (14, [1, 2, 3, 4, 5, 6, 7]),
    (7, [1, 2, 3, 4, 5, 6, 7]), (90, [10, 20, 30, 40]), (1, []), (1, [1]),
])
def test_plna_data_daji_bit_identicky_vysledek(period_days, hypo_days):
    """Plná data (``measured_days == period_days``): ⛔ žádná tichá změna."""
    events = [_hypo(d) for d in hypo_days]
    old_free, old_norm = _stary_vypocet(period_days, events)

    new = _score(period_days=period_days, hypo_days=hypo_days,
                 measured_days=period_days)
    legacy = _score(period_days=period_days, hypo_days=hypo_days)  # bez parametru

    for w in (new, legacy):
        c = w["components"]["hypo_free"]
        assert c["days"] == old_free
        assert c["value"] == round(old_norm * 100, 1)
        assert c["contribution"] == round(old_norm * 20)
    assert new["score"] == legacy["score"]
    assert new["components"]["hypo_free"]["contribution"] == \
        legacy["components"]["hypo_free"]["contribution"]


# ═══════════════════════════════════════════════════════════════════════════
#  4. ⭐ V REPORTU JE VIDĚT, z kolika dnů se počítalo
# ═══════════════════════════════════════════════════════════════════════════

def test_report_ukaze_z_kolika_dnu_se_bez_hypo_pocitalo():
    """🔴 Klinické číslo, které vidí lékař: u ukazatele musí být napsáno
    „18 z 30 dnů se změřilo". Údaj, který nikdo neuvidí, neexistuje."""
    w = _score(period_days=30, hypo_days=[3, 11], measured_days=18)
    markup = _render(w, period_days=30)
    assert "GlucoBite Wellness Score" in markup
    assert "18 změřených dnů" in markup
    assert "18 z 30 dnů období se změřilo" in markup
    assert "16 bez hypo" in markup
    # a disclaimer říká, že podíl je ze dnů, kdy senzor měřil
    assert "ze dnů, kdy senzor měřil" in markup


def test_report_ukaze_zaklad_i_pri_plnych_datech():
    """I při 30 z 30 se základ píše — lékař nemá hádat, kdy se to ukazuje."""
    w = _score(period_days=30, hypo_days=[], measured_days=30)
    markup = _render(w, period_days=30)
    assert "30 z 30 dnů období se změřilo" in markup


def test_stary_json_bez_measured_days_pise_poctive_dny_obdobi():
    """Snapshot/JSON před 23. 9. 2026 nemá ``measured_days`` ⇒ jmenovatel byl
    ``total`` ⇒ šablona ho napíše jako základ, ⛔ nespadne."""
    w = _score(period_days=14, hypo_days=[2], measured_days=14)
    del w["components"]["hypo_free"]["measured_days"]
    markup = _render(w, period_days=14)
    assert "14 z 14 dnů období se změřilo" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  5. ⛔ WIRING: report předává EXISTUJÍCÍ ``quality.valid_days``
# ═══════════════════════════════════════════════════════════════════════════

def test_report_krmi_wellness_existujici_definici_zmereneho_dne():
    """Stráž nad ZDROJEM: do skóre jde ``quality.valid_days`` (existující
    „platné dny" = ``len(cgm.daily_tir)``), ⛔ žádná nová definice."""
    src = inspect.getsource(er._build_report_data_core)
    call = src[src.index("_calc_gbite_wellness("):]
    # 🪤 ⛔ ne `")\n"` — to by skončilo na „(viz fce)" v komentáři uvnitř volání.
    call = call[:call.index("\n    )\n")]
    assert re.search(r"measured_days\s*=\s*quality\.valid_days\b", call), (
        "Wellness Score nedostava `quality.valid_days` — den bez CGM by se "
        "zase pocital jako den bez hypoglykemie (rozhodnutí majitele 23. 9. 2026).")
    assert re.search(r"valid_days\s*=\s*len\(cgm\.daily_tir\)", src), (
        "definice `quality.valid_days` se zmenila — over, že pořád znamená "
        "počet dnů s aspoň jednim ctenim senzoru.")


def test_co_zlepsit_nevybere_nevime_jako_nejslabsi_slozku():
    """Blok „Co zlepšit": ❔ nevíme ⛔ není „nejslabší složka" — render
    nesmí spadnout na ``None / 20`` ani doporučit řešení hypoglykémií,
    které nikdo neviděl."""
    w = _score(period_days=30, hypo_days=[], measured_days=0, tir=40.0)
    markup = _render(w, period_days=30)
    assert "mate příliš mnoho dní s hypoglykemií" not in markup
