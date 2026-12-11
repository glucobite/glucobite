"""⭐ D2-2 (3. 10. 2026, K-D1-2) — „Dávka na dávku": minimum a bez barev.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D1-A-D2-2026-10-03.md``
oddíl „### D2-2":

* konstanta ``export_report.STACKING_MIN_ZNAMYCH_DAVEK = 20`` (pragmatické
  minimum majitele 3. 10., ne konsenzus), renderer ji importuje;
* ``doses_with_iob < 20`` nebo klíč chybí ⇒ karta „malo dat: {n} davek se
  znamym aktivnim inzulinem (potreba ≥ 20)", ⛔ procento, barva, insight,
  pravidlo;
* ``≥ 20`` ⇒ procento bez barvy (#333); insight a pravidlo od > 20 % VŽDY
  s větou „{k} z {n} … (u {m} …)";
* definice, výpočet ``stacking_pct`` a pole v datech beze změny; insight
  o hypu po stackingu zůstává.

Modely: 60 / 2 známé / 1 stacking ⇒ „malo dat"; 60 / 30 / 12 ⇒ 40 % bez
barvy + věta v insightu i pravidle; hranice 19 / 20.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
T0 = datetime(2026, 9, 20, 8, 0, tzinfo=UTC)

_INSIGHT = "<strong>Stacking inzulinu:</strong>"
_PRAVIDLO = "Časté korekce při vysokém IOB"


class _Vysledek:
    def __init__(self, v):
        self._v = v

    def scalar(self):
        return self._v


class _FakeDb:
    def __init__(self, iob_hodnoty: list):
        self._it = iter(iob_hodnoty)

    async def execute(self, *args, **kwargs):
        return _Vysledek(next(self._it))


def _stats(zname: int, stacking: int, celkem: int = 60) -> dict:
    """``celkem`` dávek; IOB známý u ``zname`` (z toho ``stacking`` nad prahem)."""
    davky = [SimpleNamespace(timestamp=T0 + timedelta(hours=3 * i), amount=2.0)
             for i in range(celkem)]
    iob = [3.0] * stacking + [0.5] * (zname - stacking) + [None] * (celkem - zname)
    return asyncio.run(er._calc_stacking_stats(1, _FakeDb(iob), davky))


def _render(stats: dict, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 80.0, "stacking_stats": stats},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _karta(html: str) -> str:
    i = html.index("bolusů se stackingem")
    return html[i - 400:i + 300]


# ─── konstanta / jeden zdroj ─────────────────────────────────────────────────

def test_konstanta_a_jeden_zdroj_2026_10_03(monkeypatch):
    assert er.STACKING_MIN_ZNAMYCH_DAVEK == 20
    assert rh.stacking_dost_dat_d22({"doses_with_iob": 20}) is True
    assert rh.stacking_dost_dat_d22({"doses_with_iob": 19}) is False
    assert rh.stacking_dost_dat_d22({"has_data": True}) is False  # DK11
    monkeypatch.setattr(er, "STACKING_MIN_ZNAMYCH_DAVEK", 5)
    assert rh.stacking_dost_dat_d22({"doses_with_iob": 6}) is True
    # výpočet `stacking_pct` beze změny (jen zobrazení)
    assert "STACKING_MIN_ZNAMYCH_DAVEK" not in inspect.getsource(er._calc_stacking_stats)


# ─── modely ──────────────────────────────────────────────────────────────────

def test_model_2_zname_malo_dat_2026_10_03():
    st = _stats(zname=2, stacking=1)
    assert st["stacking_pct"] == 50.0 and st["has_data"] is True  # data beze změny
    html = _render(st)
    karta = _karta(html)
    # 🟡 D3-3 (4. 10. 2026; změna existujícího testu): „málo dat" nově
    # i s „u {m} dávek neznámý" (zadání D3-3; dřív „(potreba &#8805; 20)").
    # 🟡 D4-5 b (5. 10. 2026; změna existujícího testu): tvar u čísla na
    # začátku „2 davky" (dřív „2 davek"); „u 58 davek" (2. pád) beze změny.
    assert ("málo dat: 2 dávky se známým aktivním inzulinem "
            "(u 58 dávek neznámý; potřeba &#8805; 20)") in karta
    assert "50%" not in karta
    assert "#C62828" not in karta and "#E65100" not in karta and "#2E7D32" not in karta
    assert _INSIGHT not in html and _PRAVIDLO not in html


def test_model_30_znamych_bez_barvy_s_vetou_2026_10_03():
    st = _stats(zname=30, stacking=12)
    assert st["stacking_pct"] == 40.0
    html = _render(st)
    assert 'color:#333">40%</div>' in html
    assert 'color:#C62828">40%</div>' not in html
    veta = "12 z 30 dávek se známým aktivním inzulinem (u 30 dávek neznámý)"
    i = html.index(_INSIGHT)
    assert veta in html[i:i + 600]
    j = html.index(_PRAVIDLO)
    assert veta in html[j:j + 300]
    assert "málo dat" not in _karta(html)


def test_hranice_19_a_20_2026_10_03():
    h19 = _render(_stats(zname=19, stacking=10))
    assert "málo dat: 19 dávek" in _karta(h19)
    assert _INSIGHT not in h19 and _PRAVIDLO not in h19
    h20 = _render(_stats(zname=20, stacking=10))
    assert "málo dat" not in _karta(h20)
    assert 'color:#333">50%</div>' in h20
    assert _INSIGHT in h20 and _PRAVIDLO in h20


def test_starsi_payload_bez_klice_malo_dat_2026_10_03():
    st = {"has_data": True, "stacking_pct": 40.0, "total_stacking_events": 12,
          "stacking_events": [], "threshold_used": 1.5}
    html = _render(st)
    assert "málo dat: počet dávek se známým aktivním inzulinem chybí v datech" in _karta(html)
    assert "40%" not in _karta(html)
    assert _INSIGHT not in html and _PRAVIDLO not in html


def test_anglicky_report_d2_2_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    for st in (_stats(zname=2, stacking=1), _stats(zname=30, stacking=12),
               {"has_data": True, "stacking_pct": 40.0, "total_stacking_events": 1,
                "stacking_events": [], "threshold_used": 1.5}):
        html = _render(st, locale="en")
        assert _czech_hits(html) == []
        assert "málo dat" not in html
    html = _render(_stats(zname=2, stacking=1), locale="en")
    # 🟡 D3-3: + „unknown for 58 doses" (dřív „(needed &#8805; 20)").
    assert ("too little data: 2 doses with known active insulin "
            "(unknown for 58 doses; needed &#8805; 20)") in html
