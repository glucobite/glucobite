"""⭐ D7-7 (6. 10. 2026) — drobnosti z KONTROLA-D6 a T-08.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
„D7-7 · Drobnosti" a ``PROMPT-NASAZENI-D6-A-D7-2026-10-05.md`` část B „### D7-7":

* K-D6-2 (S5-129) — „Bez techto N kandidatu by podil korekcnich bolusu byl X %
  (se vsemi Y %)" — výpočet ale kandidáty počítá jako JÍDELNÍ bolusy (jmenovatel
  se nemění) ⇒ „Kdyby techto N kandidatu byly jidelni bolusy, podil korekcnich
  bolusu by byl X % (ted Y %)"; komentář u ``PHANTOM_MIN_DAVKA_U`` S5-52 → S5-129;
* K-D6-3 — „Ranni glykemie nalacno (median): X" → „(02–05 h, median)", hodiny
  z ``export_report.NALACNO_OKNO_HOD`` (výpočet beze změny);
* T-08 (S5-47) — zelené „✓ Na zaklade dat … nebyly detekovany vyznamne signaly
  k diskusi. Pokracujte …" a „✓ Zadne vyznamne signaly k diskusi." ⇒ neutrálně
  „Zadne pravidlo se nespustilo."

Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from tests.test_report_en_p3b_2026_09_28 import _czech_hits
from tests import test_d6_2_fakta_2026_10_05 as d62
from tests import test_d6_6_inzulin_bazal_nalacno_2026_10_05 as d66

UTC = timezone.utc


# ── K-D6-2 · nezaznamenaná jídla ─────────────────────────────────────────────

def test_phantom_veta_kdyby_byly_jidelni_bolusy_2026_10_06():
    # 20 korekcí, 30 jídelních, 4 kandidáti ⇒ (20 − 4) / 50 = 32 %; teď 40 %
    html = d62._render(d62._phantom_adv())
    assert "Bez těchto" not in html and "se všemi" not in html
    assert ("Kdyby těchto <b>4</b> kandidátů byly jídelní bolusy, podíl korekčních "
            "bolusů by byl <b>32%</b> (teď 40%).</div>") in html


def test_phantom_veta_en_bez_cestiny_2026_10_06():
    html = d62._render(d62._phantom_adv(), locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Without these" not in html and "with all of them" not in html
    assert ("If these <b>4</b> candidates were meal boluses, the share of correction "
            "boluses would be <b>32%</b> (now 40%).") in html


def test_phantom_komentar_stitek_s5_129_2026_10_06():
    src = inspect.getsource(er)
    i = src.index("PHANTOM_MIN_DAVKA_U = 5.0")
    komentar = src[src.rindex("#: ⭐ D6-2 b", 0, i):i]
    assert "S5-129" in komentar
    assert "(5. 10. 2026, S5-52)" not in komentar
    assert er.PHANTOM_MIN_DAVKA_U == 5.0


# ── K-D6-3 · ranní glykémie nalačno ──────────────────────────────────────────

def test_nalacno_okno_02_05_v_textu_2026_10_06():
    html = d66._render(d66._adv(fasting=6.0))
    assert "Ranní glykemie nalačno (medián):" not in html
    assert ("Ranní glykemie nalačno (02&#8211;05 h, median): 6,0 mmol/L. "
            "ADA 2026 uvádí cíl před jídlem") in html


def test_nalacno_okno_z_konstanty_kodu_2026_10_06(monkeypatch):
    assert er.NALACNO_OKNO_HOD == (2, 5)
    src = inspect.getsource(er._calc_fasting_stats)
    assert "NALACNO_OKNO_HOD[0] <= to_local(r.timestamp).hour < NALACNO_OKNO_HOD[1]" in src
    assert "2 <= to_local(r.timestamp).hour < 5" not in src
    monkeypatch.setattr(er, "NALACNO_OKNO_HOD", (3, 6))
    html = d66._render(d66._adv(fasting=6.0))
    assert "Ranní glykemie nalačno (03&#8211;06 h, median): 6,0" in html


def test_nalacno_en_bez_cestiny_2026_10_06():
    html = d66._render(d66._adv(fasting=6.0), locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Fasting morning glucose (02&#8211;05 h, median): 6.0 mmol/L." in html


# ── T-08 · žádné pravidlo ────────────────────────────────────────────────────

def _render_bez_pravidel(locale: str = "cs") -> str:
    """Pokrytí 95 %, TIR 85 %, nic dalšího ⇒ žádné pravidlo (dřív zelené ✓)."""
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=85.0, tbr1_percent=1.0, tar1_percent=14.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.0,
            sd_glucose=2.0, cv_percent=28.0, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(days_with_data=14),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 85.0},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


@pytest.fixture(scope="module")
def html_bez_pravidel() -> str:
    return _render_bez_pravidel()


def test_zadne_pravidlo_neutralne_2026_10_06(html_bez_pravidel):
    html = html_bez_pravidel
    for stare in ("nebyly detekovány významné signály", "Pokračujte v pravidelných kontrolách",
                  "Žádné významné signály k diskusi"):
        assert stare not in html, stare
    neutralni = f'color:{rh.NEUTRALNI_TEXT_D73};font-size:13px">Žádné pravidlo se nespustilo.</div>'
    assert neutralni in html
    souhrn = f'color:{rh.NEUTRALNI_TEXT_D73};font-size:12px">Žádné pravidlo se nespustilo.</div>'
    assert souhrn in html
    assert '#4CAF50;font-size:13px">&#10003;' not in html
    assert '#4CAF50;font-size:12px">&#10003;' not in html


def test_zadne_pravidlo_zdroj_bez_zelene_2026_10_06():
    src = inspect.getsource(rh)
    assert "Na základě dat za toto období nebyly detekovány" not in src
    assert "&#10003; Žádné významné signály k diskusi." not in src


def test_zadne_pravidlo_en_bez_cestiny_2026_10_06():
    html = _render_bez_pravidel("en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "No rule was triggered." in html
    assert "no significant signals" not in html.lower()
