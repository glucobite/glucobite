"""⭐ B31 (2. 10. 2026) — nálezy z kontroly B28 v reportu pro lékaře.

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
kap. B31 (schváleno kolo 35) + rozhodnutí majitele ``NOC-OTAZKY-2026-10-01.md``
(B32–B36). ⛔ Report nic nepočítá pro dávku — výpočet dávky, IOB, ISF ani
alarmy se tu nemění.

* **B31.3 (M-154)** trend metrik mezi reporty: snapshot ukládá i
  ``tir_std_pct`` a meze cíle; barvou se hodnotí JEN mezinárodní TIR, TIR za
  cílem pacienta bez barvy, šipka šedá a jen mezi snapshoty se stejným cílem
  („— (jiny cil)"), staré snapshoty bez mezí „—", bez ``tir_std_pct``
  „nelze hodnotit" (⛔ nikdy zeleně).
* **B31.1 (M-151, M-152)** krevní tlak: trend „rising/falling" se dřív
  vypsal syrově anglicky šedě (šablona znala jen improving/worsening);
  tabulka ukazovala PRVNÍCH 20 měření; dotazy TK, HbA1c a hmotnosti neměly
  horní mez ``period_to``. Práh trendu ``> 5 mmHg`` (B33).
* **B31.4 (M-155)** zastaralé texty (Bolus Override, Garmin a fáze spánku,
  „kostky/lžičky/pseudojednotky", „> 10 let", „šedé sloupce") + období
  v dialogu appky ze serveru (``GET /export/period``).

„DNES SPADNE → PO OPRAVĚ PROJDE" (ověřeno úvahou proti kódu před B31 —
funkce ``blood_pressure_summary``, ``health_period_selects``,
``export_period_payload`` ani klíče ``tir_std_pct``/``sources`` neexistovaly):
padají všechny testy kromě ``test_snapshot_payload_bez_advanced_bez_novych_klicu``
(stráž DK11 — chybějící ≠ 0, prochází i předtím).

Bez DB:
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \
        tests/test_report_b31_2026_10_02.py
"""
from __future__ import annotations

import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

from sqlalchemy.sql import operators  # noqa: E402

from locales import cs, en  # noqa: E402
from routers import export_report as er  # noqa: E402
import routers.report_html as rh  # noqa: E402
from utils.i18n import localize_report_html  # noqa: E402

UTC = timezone.utc
_BACKEND = Path(__file__).resolve().parents[1]


# ── helpery ──────────────────────────────────────────────────────────────────
def _bez_diakritiky(text: str) -> str:
    """⭐ FIND-3415/3420/3425 (24. 11. 2026): záporná kontrola hlídá staré znění
    v OBOU tvarech (ASCII i s diakritikou, i jako HTML entity). Po převodu
    1.56.3 měly seznamy smíšené tvary („prenasi pouze skutečně podane dávky")
    ⇒ nehlídaly starý ani nový text."""
    import html as _h
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", _h.unescape(text))
                   if not unicodedata.combining(c))


def _fake_cgm(tir=62.0):
    return SimpleNamespace(
        tir_percent=tir, titr_percent=41.0, tbr1_percent=2.1, tbr2_percent=0.4,
        tar1_percent=24.3, tar2_percent=5.0, gmi_percent=6.9, cv_percent=34.5,
        avg_glucose=8.12, gri=32.4, sensor_active_percent=96.0, total_readings=4000)


def _snap(d: date, metrics: dict, period_days: int = 30):
    return SimpleNamespace(generated_at=d, metrics=metrics, period_days=period_days)


def _render(locale: str = "cs", **adv_extra) -> str:
    """Plný render ``_build_html`` bez DB (vzor test_report_en_p3b_2026_09_28)."""
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 70.0}
    adv.update(adv_extra)
    data = er.ReportDataResponse(
        period_days=30, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=70.0, tbr1_percent=3.0, tar1_percent=27.0,
            below_target_percent=3.0, total_readings=4000, avg_glucose=8.5,
            sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _bp_rows(n: int, start: datetime, sys_first: int, sys_second: int):
    """n měření po dni; první polovina systola `sys_first`, druhá `sys_second`."""
    rows = []
    for i in range(n):
        rows.append(SimpleNamespace(
            timestamp=start + timedelta(days=i),
            systolic=sys_first if i < n // 2 else sys_second,
            diastolic=78, pulse=70))
    return rows


# ═════════════════════════════════════════════════════════════════════════════
# B31.3 — trend metrik mezi reporty
# ═════════════════════════════════════════════════════════════════════════════

def test_snapshot_payload_uklada_tir_std_a_meze_2026_10_02():
    adv = {"tir_std_pct": 85.0, "user_profile": {"target_low": 3.8, "target_high": 7.8}}
    m = er.snapshot_metrics_payload(_fake_cgm(62.0), SimpleNamespace(avg_tdd=40.0), adv)
    assert m["tir_pct"] == 62.0
    assert m["tir_std_pct"] == 85.0
    assert (m["target_low"], m["target_high"]) == (3.8, 7.8)


def test_snapshot_payload_bez_advanced_bez_novych_klicu_2026_10_02():
    """DK11: chybějící údaj se NEUKLÁDÁ jako 0 (stráž, prochází i před B31)."""
    m = er.snapshot_metrics_payload(_fake_cgm(), SimpleNamespace(avg_tdd=40.0), {})
    assert "tir_std_pct" not in m and "target_low" not in m and "target_high" not in m


def test_snapshot_tir_mezinarodni_2026_10_02():
    """Model runbooku: cíl 3,8–7,8, TIR za cílem 62 %, mezinárodní 85 %.
    Dnes: 62 % ČERVENĚ. Nově: 62 % bez barvy + mezinárodní 85 % zeleně."""
    lim = {"target_low": 3.8, "target_high": 7.8}
    snaps = [
        _snap(date(2026, 9, 1), {"tir_pct": 60.0, "tir_std_pct": 83.0, **lim}),
        _snap(date(2026, 10, 1), {"tir_pct": 62.0, "tir_std_pct": 85.0, **lim}),
    ]
    html = rh._build_snapshot_trend_section(snaps)
    assert '<td style="color:#2E7D32;font-weight:600">85,0' in html  # BE-4 Z7: čárka
    assert '<td style="color:#333">62,0' in html
    assert '#C62828;font-weight:600">62,0' not in html
    assert "TIR mezinárodní 3,9-10,0 %" in html
    assert "TIR za cílem pacienta %" in html
    assert "3,8–7,8" in html


def test_snapshot_sipka_jen_stejny_cil_2026_10_02():
    lim = {"target_low": 3.8, "target_high": 7.8}
    same = rh._build_snapshot_trend_section([
        _snap(date(2026, 9, 1), {"tir_pct": 56.0, "tir_std_pct": 80.0, **lim}),
        _snap(date(2026, 10, 1), {"tir_pct": 62.0, "tir_std_pct": 85.0, **lim}),
    ])
    # TIR za cílem: šedá šipka s deltou (bez hodnocení)
    assert 'color:#666;font-size:9px;font-weight:600">&#8593;+6,0' in same
    # 🟡 D7-2 (6. 10. 2026, S5-56): i u mezinárodního TIR šipka jen směr
    # (dřív zelená „zlepšení"); barva HODNOTY ≥ 70 % zůstává (L4-01).
    assert 'color:#666;font-size:9px;font-weight:600">&#8593;+5,0' in same
    assert 'color:#2E7D32;font-size:9px;font-weight:600">&#8593;+5.0' not in same
    assert "jiný cíl" not in same

    other = rh._build_snapshot_trend_section([
        _snap(date(2026, 9, 1), {"tir_pct": 70.0, "tir_std_pct": 80.0,
                                 "target_low": 3.9, "target_high": 10.0}),
        _snap(date(2026, 10, 1), {"tir_pct": 62.0, "tir_std_pct": 85.0, **lim}),
    ])
    assert "— (jiný cíl)" in other
    assert "-8,0" not in other   # ⛔ žádná delta přes změnu cíle

    old = rh._build_snapshot_trend_section([
        _snap(date(2026, 9, 1), {"tir_pct": 70.0}),            # starý snapshot
        _snap(date(2026, 10, 1), {"tir_pct": 62.0, "tir_std_pct": 85.0, **lim}),
    ])
    assert "-8,0" not in old and "jiný cíl" not in old
    assert '62,0 <span style="color:#888;font-size:9px">—</span>' in old


def test_snapshot_stary_bez_tir_std_nelze_hodnotit_2026_10_02():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 9, 1), {"tir_pct": 75.0}),
        _snap(date(2026, 10, 1), {"tir_pct": 78.0}),
    ])
    assert html.count("nelze hodnotit") == 2
    assert "#2E7D32;font-weight:600" not in html   # ⛔ nikdy „splňuje"


def test_snapshot_sekce_anglicky_bez_cestiny_2026_10_02():
    lim = {"target_low": 3.8, "target_high": 7.8}
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 9, 1), {"tir_pct": 70.0}),
        _snap(date(2026, 9, 15), {"tir_pct": 60.0, "tir_std_pct": 80.0,
                                  "target_low": 3.9, "target_high": 10.0}),
        _snap(date(2026, 10, 1), {"tir_pct": 62.0, "tir_std_pct": 85.0, **lim}),
    ])
    out = localize_report_html(html, "en")
    for cz in ("nelze hodnotit", "jiný cíl", "TIR za cílem", "mezinárodní", "Barvou"):
        assert cz not in out, cz
    assert "not assessable" in out and "different target" in out


# ═════════════════════════════════════════════════════════════════════════════
# B31.1 — krevní tlak
# ═════════════════════════════════════════════════════════════════════════════

def test_tk_trend_popis_2026_10_02():
    """Model: 30 měření, systola 125 → 135. Dnes „rising" šedě anglicky,
    nově „↗ Stoupa (+10 mmHg)" s definicí prahu „> 5 mmHg"."""
    bp = er.blood_pressure_summary(_bp_rows(30, datetime(2026, 9, 1, 8, tzinfo=UTC), 125, 135))
    assert bp["trend"] == "rising" and bp["trend_delta_systolic"] == 10.0
    html = _render(blood_pressure=bp)
    assert "&#8599; Stoupá (+10 mmHg)" in html
    assert "rozdíl průměru první a druhé poloviny měření &gt; 5 mmHg" in html
    assert ">&#8599; rising<" not in html and " rising</div>" not in html
    assert _bez_diakritiky("Zlepšující") not in _bez_diakritiky(html) and _bez_diakritiky("Zhoršující") not in _bez_diakritiky(html)
    en_html = _render("en", blood_pressure=bp)
    assert "&#8599; Rising (+10 mmHg)" in en_html or "Rising (+10 mmHg)" in en_html


def test_tk_trend_prah_vetsi_nez_5_2026_10_02():
    """B33: práh `> 5` — přesně 5 mmHg je ještě „stabilní"."""
    bp = er.blood_pressure_summary(_bp_rows(10, datetime(2026, 9, 1, tzinfo=UTC), 125, 130))
    assert bp["trend"] == "stable" and bp["trend_delta_systolic"] == 5.0
    bp2 = er.blood_pressure_summary(_bp_rows(10, datetime(2026, 9, 1, tzinfo=UTC), 135, 125))
    assert bp2["trend"] == "falling"


def test_tk_malo_mereni_trend_nelze_urcit_2026_10_02():
    bp = er.blood_pressure_summary(_bp_rows(3, datetime(2026, 9, 1, tzinfo=UTC), 125, 140))
    html = _render(blood_pressure=bp)
    assert "nelze určit (méně než 4 měření)" in html
    assert "&#8594; Stabilní" not in html


def test_tk_tabulka_poslednich_20_2026_10_02():
    start = datetime(2026, 9, 1, 8, tzinfo=UTC)
    bp = er.blood_pressure_summary(_bp_rows(30, start, 125, 135))
    # readings zůstávají vzestupně (graf TK)
    assert bp["readings"][0]["date"].startswith("2026-09-01")
    html = _render(blood_pressure=bp)
    assert "Posledních 20 z 30 měření, od nejnovějšího." in html
    newest = (start + timedelta(days=29)).isoformat()[:16].replace("T", " ")
    oldest = start.isoformat()[:16].replace("T", " ")
    tenth = (start + timedelta(days=9)).isoformat()[:16].replace("T", " ")
    eleventh = (start + timedelta(days=10)).isoformat()[:16].replace("T", " ")
    assert f">{newest}<" in html
    assert f">{eleventh}<" in html
    assert f">{oldest}<" not in html and f">{tenth}<" not in html
    # nejnovější je v tabulce PRVNÍ
    assert html.index(f">{newest}<") < html.index(f">{eleventh}<")
    en_html = _render("en", blood_pressure=bp)
    assert "Last 20 of 30 readings, newest first." in en_html


def test_tk_hba1c_hmotnost_bez_mereni_po_konci_obdobi_2026_10_02():
    """Polootevřené okno [od, do): každý ze tří dotazů má i horní mez `<`."""
    pf = datetime(2026, 9, 1, tzinfo=UTC)
    pt = datetime(2026, 10, 1, tzinfo=UTC)
    sels = er.health_period_selects(7, pf, pt)
    for key, col in (("blood_pressure", "timestamp"), ("hba1c", "measured_at"),
                     ("weight", "measured_at")):
        clauses = list(sels[key].whereclause.clauses)
        ops = {(getattr(c.left, "name", None), c.operator) for c in clauses
               if hasattr(c, "operator")}
        assert (col, operators.ge) in ops, key
        assert (col, operators.lt) in ops, key
        upper = [c for c in clauses if getattr(c, "operator", None) is operators.lt]
        assert upper[0].right.value == pt, key


# ═════════════════════════════════════════════════════════════════════════════
# B31.4 — zastaralé texty, zdroj spánku, období v dialogu
# ═════════════════════════════════════════════════════════════════════════════

_STARE_CZ = (
    "NovoPen 6 NFC přenáší pouze skutečně podané dávky",
    "koreluje s horší glykemickou kontrolou",
    "Ref: Tidepool (2021)",
    "Data o doporučené dávce nejsou dostupná",
    "nepřenáší fázová data",
    "Sync Garmin přes Health Connect",
    "kostky/l",
    "nahrazující bolus override rate",
    "DM1 trvající &gt;10 let",
    "Šedé sloupce",
)
_STARE_EN = (
    "Tidepool", "correlates with worse glycaemic control",
    "does not transfer sleep stage data", "Sync Garmin via Health Connect",
    "cubes/teaspoons", "replacing the bolus override rate",
)


def test_stare_texty_nejsou_v_reportu_cs_ani_en_2026_10_02():
    cs_html = _render("cs")
    en_html = _render("en")
    for t in _STARE_CZ:
        assert _bez_diakritiky(t) not in _bez_diakritiky(cs_html), t
    for t in _STARE_EN:
        assert t not in en_html, t
    # nový záložní blok: jen nadpis + věta
    assert "V tomto období nejsou návrhy dávky z kalkulačky GlucoBite." in cs_html
    assert "There are no dose suggestions from the GlucoBite calculator" in en_html


def test_stare_texty_nejsou_ve_zdroji_ani_katalogu_2026_10_02():
    src = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    # FIND-3415/3420/3425: jen ŘETĚZCE šablony (komentáře staré znění záměrně
    # citují), oba tvary (ASCII i s diakritikou).
    import io
    import tokenize
    _druhy = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
    src = " ".join(tok.string for tok in tokenize.generate_tokens(io.StringIO(src).readline)
                   if tok.type in _druhy)
    for t in ("NovoPen 6 NFC přenáší pouze", "Tidepool (2021)", "Sync Garmin přes Health Connect",
              "kostky/l\\u017ei\\u010dky/pseudojednotky", "kostky/lžičky/pseudojednotky",
              "DM1 trvající &gt;10 let", "Šedé sloupce", "nahrazující bolus override rate"):
        assert _bez_diakritiky(t) not in _bez_diakritiky(src), t
    cat = " ".join(list(cs.REPORT_TEXTS.values()) + list(en.REPORT_TEXTS.values()))
    for t in ("Tidepool", "Sync Garmin", "kostky/lžičky", "cubes/teaspoons",
              "nahrazující bolus override", "Šedé sloupce", "Grey bars"):
        assert _bez_diakritiky(t) not in _bez_diakritiky(cat), t


def test_spanek_faze_zdroj_vsechny_pouzite_2026_10_02(monkeypatch):
    nights = {
        date(2026, 9, 20): {"duration": 25000, "deep": 4000, "rem": 5000, "light": 14000, "source": "oura"},
        date(2026, 9, 21): {"duration": 26000, "deep": 4100, "rem": 5200, "light": 15000, "source": "garmin"},
        date(2026, 9, 22): {"duration": 24000, "deep": None, "rem": None, "light": None, "source": "health_connect"},
    }

    async def _fake(user_id, db, f, t, prefs=None):
        return nights

    monkeypatch.setattr(er, "_resolved_sleep_by_date", _fake)
    res = asyncio.run(er.calc_sleep_phases(1, None, datetime(2026, 9, 19, tzinfo=UTC),
                                           date(2026, 9, 23)))
    assert res["nights_with_phases"] == 2
    assert res["sources"] == ["garmin", "oura"]   # jen zdroje nocí s fázemi
    assert "Health Connect" not in res["source_labels"]
    html = _render(sleep_phases=res)
    assert "Fáze spánku: 2 nocí (potřeba &#8805; 3). Zdroj: " in html
    assert "Garmin" in html.split("Fáze spánku: 2 nocí")[1][:200]
    en_html = _render("en", sleep_phases=res)
    assert "Sleep stages: 2 nights (required &#8805; 3). Source: " in en_html


def test_spanek_bez_faz_vypise_zdroj_noci_2026_10_02(monkeypatch):
    async def _fake(user_id, db, f, t, prefs=None):
        return {date(2026, 9, 22): {"duration": 24000, "deep": None, "rem": None,
                                    "light": None, "source": "health_connect"}}

    monkeypatch.setattr(er, "_resolved_sleep_by_date", _fake)
    res = asyncio.run(er.calc_sleep_phases(1, None, datetime(2026, 9, 19, tzinfo=UTC),
                                           date(2026, 9, 23)))
    assert res["nights_with_phases"] == 0 and res["sources"] == ["health_connect"]


def test_obdobi_reportu_pro_dialog_ze_zony_profilu_2026_10_02():
    tz = ZoneInfo("Europe/Prague")
    today_local = datetime(2026, 10, 2, tzinfo=tz)
    period_from = er.prague_period_start(today_local, 14)
    p = er.export_period_payload(tz, today_local, period_from, 14)
    assert p == {"days": 14, "timezone": "Europe/Prague",
                 "date_from": "2026-09-18", "date_to": "2026-10-01"}
    # přes změnu času (25. 10. 2026) kalendářně
    today2 = datetime(2026, 10, 27, tzinfo=tz)
    p2 = er.export_period_payload(tz, today2, er.prague_period_start(today2, 14), 14)
    assert (p2["date_from"], p2["date_to"]) == ("2026-10-13", "2026-10-26")


def test_endpoint_obdobi_existuje_2026_10_02():
    paths = {getattr(r, "path", "") for r in er.router.routes}
    assert "/export/period" in paths
