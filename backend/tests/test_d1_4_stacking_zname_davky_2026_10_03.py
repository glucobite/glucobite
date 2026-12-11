"""⭐ D1-4 (3. 10. 2026, B24.6 / N3-B24-1) — „Dávka na dávku" jen ze známých dávek.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D1-DENNI-BALIK.md`` oddíl
„### D1-4", runbook B24.6:

* ``export_report._calc_stacking_stats``: jmenovatel ``stacking_pct`` =
  ``doses_with_iob`` (dávky se ZNÁMÝM aktivním inzulinem před podáním), ne
  všechny dávky; nová pole ``doses_with_iob``, ``doses_unknown_iob``;
* report (karta i insight): „{k} z {n} dávek se známým aktivním inzulinem
  (u {m} dávek neznámý)";
* definice stackingu a prahy barvy / insightu BEZE ZMĚNY.

Model: 60 dávek, IOB známý u 30, stacking 12 ⇒ dnes 20 %, nově 40 %
„12 z 30 (u 30 neznámý)".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
T0 = datetime(2026, 9, 20, 8, 0, tzinfo=UTC)


class _Vysledek:
    def __init__(self, v):
        self._v = v

    def scalar(self):
        return self._v


class _FakeDb:
    """Každé volání ``execute`` vrátí další IOB před dávkou (None = neznámý)."""

    def __init__(self, iob_hodnoty: list):
        self._it = iter(iob_hodnoty)

    async def execute(self, *args, **kwargs):
        return _Vysledek(next(self._it))


def _model() -> tuple[list, list]:
    """60 dávek; IOB známý u 30 (12 nad prahem 1,5 U), u 30 neznámý."""
    davky = [SimpleNamespace(timestamp=T0 + timedelta(hours=3 * i), amount=2.0)
             for i in range(60)]
    iob = [3.0] * 12 + [0.5] * 18 + [None] * 30
    return davky, iob


def test_model_jmenovatel_jen_zname_davky_2026_10_03():
    davky, iob = _model()
    out = asyncio.run(er._calc_stacking_stats(1, _FakeDb(iob), davky))
    assert out["total_stacking_events"] == 12
    assert out["doses_with_iob"] == 30
    assert out["doses_unknown_iob"] == 30
    assert out["stacking_pct"] == 40.0          # dřív 12 / 60 = 20 %
    assert out["threshold_used"] == 1.5         # definice beze změny


def test_vsechny_davky_bez_iob_2026_10_03():
    davky = [SimpleNamespace(timestamp=T0, amount=2.0) for _ in range(5)]
    out = asyncio.run(er._calc_stacking_stats(1, _FakeDb([None] * 5), davky))
    assert out["has_data"] is False
    assert out["doses_with_iob"] == 0 and out["doses_unknown_iob"] == 5


def test_bez_davek_pole_existuji_2026_10_03():
    out = asyncio.run(er._calc_stacking_stats(1, _FakeDb([]), []))
    assert out["doses_with_iob"] == 0 and out["doses_unknown_iob"] == 0


def test_text_jmenovatele_2026_10_03():
    st = {"total_stacking_events": 12, "doses_with_iob": 30, "doses_unknown_iob": 30}
    assert (rh.stacking_jmenovatel_text(st)
            == "12 z 30 dávek se známým aktivním inzulinem (u 30 dávek neznámý)")
    # starší payload bez pole ⇒ nic (⛔ nedomýšlet)
    assert rh.stacking_jmenovatel_text({"total_stacking_events": 3}) == ""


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


def _model_stats() -> dict:
    davky, iob = _model()
    return asyncio.run(er._calc_stacking_stats(1, _FakeDb(iob), davky))


def test_karta_a_insight_s_jmenovatelem_2026_10_03():
    html = _render(_model_stats())
    veta = "12 z 30 dávek se známým aktivním inzulinem (u 30 dávek neznámý)"
    # karta + insight (40 % > 20 % ⇒ insight se ukáže; práh beze změny)
    assert html.count(veta) >= 2
    assert "<strong>Stacking inzulinu:</strong> 40% bolusů" in html
    assert ">40%</div>" in html


def test_procento_bez_barvy_2026_10_03():  # 🟡 D4-5 c: dřív test_prahy_barvy_beze_zmeny_2026_10_03 (jen název)
    """⚠️ Prahy > 20 % oranžově / > 30 % červeně se NEMĚNÍ (❔ majitel)."""
    html = _render(_model_stats())
    # 🟡 D2-2 (3. 10. 2026; změna existujícího testu): rozhodnutí majitele
    # K-D1-2 — procento stackingu BEZ BARVY (#333); dřív 'color:#C62828">40%'.
    assert 'color:#333">40%</div>' in html
    assert 'color:#C62828">40%</div>' not in html


def test_anglicky_report_d1_4_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(_model_stats(), locale="en")
    assert "12 of 30 doses with known active insulin (unknown for 30 doses)" in html
    assert "dávek se známým" not in html and "neznámý" not in html
    assert _czech_hits(html) == []
