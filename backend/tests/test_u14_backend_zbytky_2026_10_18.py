"""U14 — zbytky ze Zkušebny, backend (18. 10. 2026).

Zprávy `docs/zkusebna/U11-A-ZPRAVA-2026-10-17.md` (F4–F10) a
`U11-B-ZPRAVA-2026-10-17.md` (B3, B17); rozhodnutí majitele E1–E7 v BACKLOG „🧹 U14".

* **B3** — vlastní omezovač hledání OFF (`off_stav == "limit"`) hlásí aditivně
  `source_unavailable` + `reason: "off_rate_limited"`.
* **F4** — adresa odkazu na zprávu z konfigurace (`PUBLIC_BASE_URL`), default
  = přesně dosavadní chování (`http://` → `https://`).
* **F6** — Chart.js reportu v gitu s pinnutým SHA-256.
* **F7** — `/suggest`: text „nemám ani gramy… doplňte u jídla" jen, když gramy
  nemá ani katalog. ⛔ Čísla beze změny (důkaz níž).
* **F10** — `cgm-stats`: kumulativní `tbr1`/`tar1` zdokumentované + přídavná
  NEkumulativní pole; staré hodnoty beze změny.
* **E6 A** — `GET /api/v1/app/kontakt` → `{"email": str | null}`.

„Dnes padá" (HEAD 11bd9467): B3, F4 (konfigurace), F6, F7 (text), F10 (nová pole),
E6 (endpoint neexistuje). Pojistky (projdou i dnes): F4 default, F7 čísla,
F10 staré hodnoty.

Bez DB — jde pustit i lokálně:
    cd backend && .venv/Scripts/python.exe -m pytest --noconftest -q -p no:cacheprovider \\
        tests/test_u14_backend_zbytky_2026_10_18.py
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402

import services.meal_protocol_service as mps  # noqa: E402
from config import Settings, settings  # noqa: E402
from routers import foods as foods_router  # noqa: E402
from services import bolus_calculator_service as bcs  # noqa: E402
from services import food_lookup_service as fls  # noqa: E402
from services import glucose_stats as gs  # noqa: E402
from utils.i18n import translator  # noqa: E402

from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _proto,
    _server_iob,
    bez_vypocteneho_isf,  # noqa: F401 — autouse z golden sady
)

_BACKEND = Path(__file__).resolve().parent.parent
_REPO = _BACKEND.parent
_TR = translator("cs")


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — bez reálné DB (stejně jako golden sada)."""
    yield


# ═════════════════════════════════════════════════════════════════════════════
# B3 — omezovač hledání OFF hlásí důvod
# ═════════════════════════════════════════════════════════════════════════════

async def test_b3_omezovac_s_vysledky_z_katalogu_hlasi_duvod_2026_10_18(monkeypatch):
    """Omezovač + něco z katalogu ⇒ výsledky zůstanou, přibudou klíče (neúplné)."""
    polozka = {"name": "Rohlík", "carbs_per_100g": 55.0}

    async def _detail(db, q, limit=20):
        return {"results": [dict(polozka)], "total": 1, "sources": ["cache"]}, "limit"

    async def _usda(*a, **k):
        return []

    monkeypatch.setattr(foods_router, "search_foods_detail", _detail)
    monkeypatch.setattr(foods_router, "lookup_usda", _usda)
    monkeypatch.setattr(foods_router, "zaznamenej_hledani", lambda *a, **k: None)
    out = await foods_router.search_food(q="rohlík", limit=20, db=None)
    assert out["results"] == [polozka] and out["total"] == 1
    assert out["source_unavailable"] is True
    assert out["reason"] == fls.OFF_RATE_LIMITED == "off_rate_limited"


async def test_b3_off_nevolano_tvar_beze_zmeny_2026_10_18(monkeypatch):
    """Pojistka: katalog stačil (OFF se nevolal) ⇒ ⛔ žádný nový klíč."""
    async def _detail(db, q, limit=20):
        return {"results": [{"name": "x"}] * 3, "total": 3, "sources": ["cache"]}, "nevolano"

    monkeypatch.setattr(foods_router, "search_foods_detail", _detail)
    monkeypatch.setattr(foods_router, "zaznamenej_hledani", lambda *a, **k: None)
    out = await foods_router.search_food(q="rohlík", limit=3, db=None)
    assert set(out) == {"results", "total", "sources"}


# ═════════════════════════════════════════════════════════════════════════════
# F4 — adresa odkazu na zprávu z konfigurace
# ═════════════════════════════════════════════════════════════════════════════

def _pozadavek(base_url: str):
    return SimpleNamespace(base_url=base_url)


def test_f4_default_presne_jako_dosud_2026_10_18(monkeypatch):
    """Pojistka produkce: bez PUBLIC_BASE_URL ⇒ http → https (vymyšlená doména, F0 A 3. 11. 2026)."""
    from routers.export_report import _verejna_adresa_reportu

    monkeypatch.setattr(settings, "public_base_url", "")
    assert Settings.model_fields["public_base_url"].default == ""
    assert _verejna_adresa_reportu(_pozadavek("http://server.example.test/")) == "https://server.example.test"
    assert _verejna_adresa_reportu(_pozadavek("https://server.example.test/")) == "https://server.example.test"
    # ⭐ VV-S2 (28. 10. 2026, vědomá změna): bez požadavku i bez
    # PUBLIC_BASE_URL ⛔ žádná výchozí adresa majitele ⇒ relativní odkaz.
    assert _verejna_adresa_reportu(None) == ""


def test_f4_nastavena_http_adresa_zustane_http_2026_10_18(monkeypatch):
    """Zkušebna / self-host bez TLS: http zůstane http (dřív vždy https ⇒ mrtvý odkaz)."""
    from routers.export_report import _verejna_adresa_reportu

    monkeypatch.setattr(settings, "public_base_url", " http://10.0.2.2:8000/ ")
    assert _verejna_adresa_reportu(_pozadavek("http://jiny-host/")) == "http://10.0.2.2:8000"
    assert _verejna_adresa_reportu(None) == "http://10.0.2.2:8000"


def test_f4_generate_report_bere_adresu_z_helperu_2026_10_18():
    """Strážní test zdrojáku: ⛔ natvrdo `replace("http://", "https://")` mimo helper."""
    src = (_BACKEND / "routers" / "export_report.py").read_text(encoding="utf-8")
    assert 'base = base.replace("http://", "https://")' not in src
    assert src.count('return base.replace("http://", "https://")') == 1   # jen v helperu
    assert "base = _verejna_adresa_reportu(request)" in src


# ═════════════════════════════════════════════════════════════════════════════
# F6 — Chart.js v gitu, pinnuté SHA-256
# ═════════════════════════════════════════════════════════════════════════════

#: Ověřeno 18. 10. 2026: velikost i sha384 sedí s deploy logem backendu 1.12.2
#: (10. 9. 2026) a `chart.umd.js` i se SRI v `admin-dashboard/.../base.html`.
_VENDOR_SHA256 = {
    "chart.umd.js": "321e3a3fa98da4aaa957d10be57cbb514de0989eed8f9d726b5d05902cd01904",
    "chartjs-plugin-annotation.min.js": "f010c3c42842c98381f34ffa5613a99abeea2391080f20cfcf1b1678f3c555fa",
}


def test_f6_vendor_soubory_jsou_v_repu_s_pinnutym_hashem_2026_10_18():
    from routers.report_html import _CHART_LIBS, _VENDOR_DIR, missing_vendor_assets

    assert {f for f, _ in _CHART_LIBS} == set(_VENDOR_SHA256)
    for fname, sha in _VENDOR_SHA256.items():
        data = (_VENDOR_DIR / fname).read_bytes()
        assert hashlib.sha256(data).hexdigest() == sha, fname
        assert b"\r\n" not in data, f"{fname}: CRLF ⇒ jiný hash (.gitattributes eol=lf)"
    assert missing_vendor_assets() == []


def test_f6_gitignore_uz_vendor_js_neignoruje_2026_10_18():
    radky = [r.strip() for r in (_REPO / ".gitignore").read_text(encoding="utf-8").splitlines()]
    aktivni = [r for r in radky if r and not r.startswith("#")]
    assert "backend/static/vendor/*.js" not in aktivni


def test_f6_skript_overuje_stejne_hashe_2026_10_18():
    """Skript na serveru jen ověří; hashe se s testem nesmí rozejít."""
    skript = (_BACKEND / "scripts" / "vendor_report_assets.sh").read_text(encoding="utf-8")
    for fname, sha in _VENDOR_SHA256.items():
        assert re.search(rf"{re.escape(fname)}\) echo \"{sha}\"", skript), fname
    assert "nestahuji" in skript and "ABORT" in skript


# ═════════════════════════════════════════════════════════════════════════════
# F7 — text „nemám gramy" jen, když gramy nemá ani katalog
# ═════════════════════════════════════════════════════════════════════════════

def _g7_db():
    return FakeDb([
        FakeResult(scalar=0),                       # mixed insulin
        FakeResult(scalars_all=[_proto(6.0)] * 2),  # jen 2 protokoly (bucket)
        FakeResult(scalars_all=[_proto(6.0)] * 2),  # fallback přes buckety
        FakeResult(scalar=7),                       # celkový počet výskytů
    ])


async def _g7(catalog_carbs):
    db = _g7_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        catalog_portion_unit="g", catalog_portion_value=300.0,
        catalog_carbs_grams=catalog_carbs,
    )
    assert db.remaining == 0
    return r


async def test_f7_katalog_ma_gramy_text_netvrdi_ze_chybi_2026_10_18(monkeypatch):
    """Dřív: „nemám ani gramy sacharidů… Doplňte u jídla sacharidy" i s gramy v katalogu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    r = await _g7(159.0)
    assert r["message"] == _TR("bolus.insufficient_history.carbs_not_sent", total=7)
    assert "nemám ani gramy" not in r["message"]
    assert "v katalogu" in r["message"]


async def test_f7_cisla_beze_zmeny_s_katalogem_i_bez_2026_10_18(monkeypatch):
    """⛔ Matematika: s katalogovými gramy i bez nich STEJNÁ odpověď kromě textu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    s_katalogem = await _g7(159.0)
    bez_katalogu = await _g7(None)
    assert bez_katalogu["message"] == _TR("bolus.insufficient_history", total=7)
    for r in (s_katalogem, bez_katalogu):
        r.pop("message")
        r.pop("suggestion_id", None)
    assert s_katalogem == bez_katalogu
    assert s_katalogem["suggested_dose"] is None
    assert s_katalogem["breakdown"]["guardrails_applied"] == ["G7_insufficient_data"]
    assert s_katalogem["missing_inputs"] == ["carbs", "meal_history"]


async def test_f7_midi_vetev_cislo_shodne_s_golden_2026_10_18(monkeypatch):
    """Pojistka: 5 protokolů, bez gramů v požadavku, katalog 159 g ⇒ 7.0 U jako golden."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),
        FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
        FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        catalog_carbs_grams=159.0,
    )
    assert r["suggested_dose"] == 7.0 and r["primary_source"] == "midi"
    assert r["message"] is None
    assert db.remaining == 0


def test_f7_vyber_textu_a_preklady_2026_10_18():
    assert bcs._text_bez_sacharidu("bolus.insufficient_history", None) == "bolus.insufficient_history"
    assert bcs._text_bez_sacharidu("bolus.insufficient_history", 0) == "bolus.insufficient_history"
    assert bcs._text_bez_sacharidu("bolus.insufficient_history", float("nan")) == "bolus.insufficient_history"
    assert bcs._text_bez_sacharidu("bolus.no_dose.needs_carbs", 40.0) == "bolus.no_dose.needs_carbs.carbs_not_sent"
    for key in ("bolus.insufficient_history.carbs_not_sent", "bolus.no_dose.needs_carbs.carbs_not_sent"):
        for locale in ("cs", "en"):
            text = translator(locale)(key, total=3)
            assert text and not text.startswith("bolus.") and "3" in text, (locale, key)


# ═════════════════════════════════════════════════════════════════════════════
# F10 — cgm-stats: kumulativní pásma + přídavná nekumulativní
# ═════════════════════════════════════════════════════════════════════════════

_HODNOTY = [2.5, 2.8, 3.5, 3.6, 3.7, 5.0, 5.5, 6.0, 6.5, 7.0, 8.0, 9.0,
            10.5, 11.0, 12.0, 14.5, 15.0, 6.2, 6.4, 5.8]


async def _cgm_stats(monkeypatch, tir_high=10.0):
    from routers import statistics as st

    now = datetime.now(timezone.utc)
    rows = [SimpleNamespace(value=v, timestamp=now - timedelta(minutes=5 * (len(_HODNOTY) - i)))
            for i, v in enumerate(_HODNOTY)]

    async def _cile(db, user_id):
        return 3.9, tir_high

    async def _radky(db, user_id, since, now_, days):
        return rows, None

    monkeypatch.setattr(st, "_resolve_user_targets", _cile)
    monkeypatch.setattr(st, "_cgm_radky_pro_statistiky", _radky)
    out = await st.get_cgm_stats(days=1, current_user=SimpleNamespace(id=1), db=None)
    since = now - timedelta(days=1)
    vahy = gs.vahy_casem([r.timestamp for r in rows], okno=(since, now))
    b = gs.glucose_band_percentages(_HODNOTY, tir_low=3.9, tir_high=tir_high, vahy=vahy)
    return out, b


async def test_f10_stare_hodnoty_beze_zmeny_2026_10_18(monkeypatch):
    """Pojistka: zobrazovaná pole = zaokrouhlená pásma z `gs` jako dosud."""
    out, b = await _cgm_stats(monkeypatch)
    assert out.tbr1_percent == round(b["tbr1"], 1)
    assert out.tbr2_percent == round(b["tbr2"], 1)
    assert out.tar1_percent == round(b["tar1"], 1)
    assert out.tar2_percent == round(b["tar2"], 1)
    assert out.tir_percent == round(b["tir"], 1)
    # kumulativní: < 3,9 obsahuje < 3,0
    assert out.tbr1_percent >= out.tbr2_percent > 0
    assert out.tar1_percent >= out.tar2_percent > 0


async def test_f10_pridavna_nekumulativni_pasma_2026_10_18(monkeypatch):
    out, b = await _cgm_stats(monkeypatch)
    assert out.tbr_3_0_3_9_percent == round(b["tbr1"] - b["tbr2"], 1)
    assert out.tar_nad_cilem_do_13_9_percent == round(b["tar1"] - b["tar2"], 1)
    # rozklad celku: < 3,0 | 3,0–3,9 | TIR | nad cílem do 13,9 | > 13,9 ≈ 100 %
    soucet = (b["tbr2"] + (b["tbr1"] - b["tbr2"]) + b["tir"]
              + (b["tar1"] - b["tar2"]) + b["tar2"])
    assert soucet == pytest.approx(100.0, abs=1e-6)


async def test_f10_horni_mez_nad_13_9_bez_pasma_nad_cilem_2026_10_18(monkeypatch):
    """Horní mez pacienta > 13,9 ⇒ pásma do sebe nezapadají ⇒ None (DK11), ⛔ ne 0."""
    out, _b = await _cgm_stats(monkeypatch, tir_high=14.5)
    assert out.tar_nad_cilem_do_13_9_percent is None
    assert out.tbr_3_0_3_9_percent is not None


def test_f10_pole_jsou_pridavna_2026_10_18():
    from routers.statistics import CGMStatsResponse

    pole = CGMStatsResponse.model_fields
    for k in ("tbr_3_0_3_9_percent", "tar_nad_cilem_do_13_9_percent"):
        assert k in pole and not pole[k].is_required()


# ═════════════════════════════════════════════════════════════════════════════
# E6 A — kontakt z konfigurace serveru
# ═════════════════════════════════════════════════════════════════════════════

async def test_e6_kontakt_z_konfigurace_2026_10_18(monkeypatch):
    from routers import app_kontakt

    monkeypatch.setattr(settings, "support_contact_email", "  podpora@example.test ")
    out = await app_kontakt.app_kontakt(_user=SimpleNamespace(id=1))
    assert out.model_dump() == {"email": "podpora@example.test", "reason": None, "message": None}


async def test_e6_prazdny_kontakt_je_null_2026_10_18(monkeypatch):
    """DK11: nenastavený kontakt ⇒ null (appka řekne proč), ⛔ ne vymyšlená adresa."""
    from routers import app_kontakt

    monkeypatch.setattr(settings, "support_contact_email", "   ")
    out = await app_kontakt.app_kontakt(_user=SimpleNamespace(id=1))
    # ⭐ VV-S1 (28. 10. 2026): aditivně i důvod (DK11).
    assert out.model_dump() == {
        "email": None,
        "reason": "not_configured",
        "message": "Správce serveru nenastavil kontakt.",
    }


def test_e6_default_zachova_produkci_a_endpoint_chce_prihlaseni_2026_10_18():
    """⭐ VV-S1 (28. 10. 2026, vědomá změna): default PRÁZDNÝ (⛔ adresa majitele
    v kódu; majitel ji nastavil v `.env` na serveru); route za `get_current_user`."""
    from fastapi.routing import APIRoute

    from routers import app_kontakt
    from routers.auth import get_current_user

    default = Settings.model_fields["support_contact_email"].default
    assert default == ""
    routy = [r for r in app_kontakt.router.routes if isinstance(r, APIRoute)]
    assert [(r.path, sorted(r.methods)) for r in routy] == [("/app/kontakt", ["GET"])]
    assert get_current_user in [d.call for d in routy[0].dependant.dependencies]
    main_src = (_BACKEND / "main.py").read_text(encoding="utf-8")
    assert 'app.include_router(app_kontakt_router, prefix="/api/v1")' in main_src


# ═════════════════════════════════════════════════════════════════════════════
# F9 — potvrzení soukromí dohledu z konfigurace (defaulty = dosavadní hodnoty)
# ═════════════════════════════════════════════════════════════════════════════

def test_f9_default_presne_jako_dosud_2026_10_18(monkeypatch):
    """Pojistka produkce: s hodnotami majitele v `.env` (2 / 29. 9. / O14 A) stejná
    pole jako dřív natvrdo. ⭐ VV-S4 (29. 10. 2026): výchozí v kódu je 0 (bez
    potvrzení, viz test níž) ⇒ hodnoty majitele se nastavují jako z `.env`."""
    from services import admin_dashboard_service as ads

    monkeypatch.setattr(settings, "privacy_review_confirmed_for", 2)
    monkeypatch.setattr(settings, "privacy_review_confirmed_on", "2026-09-29")
    monkeypatch.setattr(settings, "privacy_review_confirmed_ref",
                        "docs/tester1/PLAN-VLN.md — Rozhodnutí majitele 29. 9. 2026, O14 A")
    f = ads.privacy_review_fields(2)
    assert f["review"] == "not_required" and f["review_limit"] == 2
    assert f["review_confirmed_for"] == 2
    assert f["review_confirmed_on"] == "2026-09-29"
    assert "PLAN-VLN.md" in f["review_confirmed_ref"] and "O14" in f["review_confirmed_ref"]
    assert ads.privacy_review_state(3) == "required"


def test_f9_cisty_self_host_vypne_potvrzeni_2026_10_18(monkeypatch):
    """Dřív natvrdo ⇒ cizí server „potvrzení majitele z 29. 9." zdědil. Teď
    `PRIVACY_REVIEW_CONFIRMED_FOR=0` ⇒ původní hranice 1 a pole null (DK11).
    ⭐ VV-S4 (29. 10. 2026): a tohle je i VÝCHOZÍ hodnota v kódu."""
    from services import admin_dashboard_service as ads

    assert Settings.model_fields["privacy_review_confirmed_for"].default == 0
    monkeypatch.setattr(settings, "privacy_review_confirmed_for", 0)
    f = ads.privacy_review_fields(2)
    assert f["review"] == "required" and f["review_limit"] == 1
    assert f["review_confirmed_for"] is None
    assert f["review_confirmed_on"] is None and f["review_confirmed_ref"] is None
    assert ads.privacy_review_state(1) == "not_required"
    assert ads.privacy_review_state(2) == "required"


def test_f9_jine_potvrzeni_z_konfigurace_2026_10_18(monkeypatch):
    from services import admin_dashboard_service as ads

    monkeypatch.setattr(settings, "privacy_review_confirmed_for", 3)
    monkeypatch.setattr(settings, "privacy_review_confirmed_on", "2026-11-01")
    monkeypatch.setattr(settings, "privacy_review_confirmed_ref", "docs/x.md")
    f = ads.privacy_review_fields(3)
    assert f["review"] == "not_required" and f["review_limit"] == 3
    assert (f["review_confirmed_for"], f["review_confirmed_on"], f["review_confirmed_ref"]) == (
        3, "2026-11-01", "docs/x.md")


# ═════════════════════════════════════════════════════════════════════════════
# E1 A — text nemoci vyká (význam beze změny)
# ═════════════════════════════════════════════════════════════════════════════

def test_e1_text_nemoci_vyka_2026_10_18():
    from services.sick_day_service import SICK_DAY_TEXT_SABLONA, sestav_text_nemoci

    _, text = sestav_text_nemoci("alert", temp_dev=0.6, hrv_drop_pct=0.0, rhr_rise_pct=0.0)
    assert "nevysazujte" in text and "Měřte častěji" in text
    assert "nevysazuj " not in text and "Měř častěji" not in text
    assert "11,1 mmol/l" in SICK_DAY_TEXT_SABLONA and "dávk" not in text.lower()
