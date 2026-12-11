"""⭐ Export pro lékaře: „zahrnout / vynechat" zdroje, které pacient nepoužívá (2026-09-09).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Mobil (APK 1.2.0+4, ``export_unused_sources_dialog.dart``) se před
``POST /export/generate`` ptá ``GET /export/unused-sources-with-data?days=N``
a při „Vynechat" pošle ``{"exclude_sources": [...]}``. Server je druhý konec
téhož kontraktu — a tenhle soubor hlídá, že se do něj trefuje do písmene a že
vynechání je ve zprávě NAPSANÉ, ne zamlčené.

🔴 NEJDŮLEŽITĚJŠÍ, CO SE TU HLÍDÁ
  * bez těla i s ``exclude_sources=[]`` je report STRUKTURNĚ TOTOŽNÝ s dnešním
    (starší APK tělo neposílá ⇒ nic se mu nemění) — test bezpečného nasazení,
  * vynechaný zdroj ⛔ není v datech, ⛔ ve skóre, ⛔ v kvalitě dat —
    a přitom 🔴 JE ve zprávě napsaný (tvrdí se PŘÍTOMNOST věty),
  * neznámý klíč ⇒ 422 (⛔ ne tiché ignorování),
  * volba se ⛔ neukládá — druhý export bez těla zdroj zase zahrne.

⭐ Pravidla psaní (poučení z tohohle projektu):
  * assert na stav = ``==`` přesná hodnota, ⛔ nikdy ``!=`` („něco jiného než"
    projde i pro ``error`` a test je zelený nad rozbitým chováním),
  * ``is True`` / ``is False`` / ``is None``, ⛔ ne truthiness,
  * test tvrdí ✅ jen o tom, co OPRAVDU měří — co neměří, o tom mlčí.

⛔ Nic tady nesahá na IOB, bolus, COB ani alarmy glykémie — vynechání skrývá
jen tabulky wearables z registru (``WearableSourceSpec.data_models``).

ROZDĚLENÍ
---------
  * Skupina 1: BEZ databáze (čisté funkce registru, klíč cache, schéma těla).
  * Skupina 2: ``@pytest.mark.db`` — skutečné endpointy přes ``AsyncClient``,
    skutečné jádro reportu a skutečný HTML render (``report_html``).

    cd backend && python -m pytest tests/test_export_report_unused_sources_2026_09_09.py -q
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from models.garmin_daily_data import GarminDailyData  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402
from models.glucose_reading import GlucoseReading  # noqa: E402
from models.report_token import ReportToken  # noqa: E402
from models.user_data_source import UserDataSource  # noqa: E402
from routers import export_report as er  # noqa: E402
from routers import report_html as rh  # noqa: E402
from schemas.export import ExportGenerateBody, UnusedSourceWithData  # noqa: E402
from services import wearable_source_registry as wsr  # noqa: E402

UNUSED_URL = "/api/v1/export/unused-sources-with-data"
GENERATE_URL = "/api/v1/export/generate"

#: Věta, kterou musí lékařka ve zprávě najít (přesně — ⛔ ne jen „něco o Garminu").
_NOTE_3_DAYS = ("Na přání pacienta byl z této zprávy vynechán zdroj: "
                "Hodinky Garmin (3 dny s daty v období).")


# ═══════════════════════════════════════════════════════════════════════════
# 1) BEZ DB — čisté funkce
# ═══════════════════════════════════════════════════════════════════════════

def _own(key: str, intent=None, connected=None) -> wsr.SourceOwnership:
    return wsr.SourceOwnership(key=key, label=wsr.label_for(key), connected=connected,
                               intent=intent, watch=wsr.watch_from_intent(intent))


def _ownership(garmin_intent=None, garmin_connected=None) -> dict:
    return {
        "oura": _own("oura", connected=False),
        "garmin": _own("garmin", intent=garmin_intent, connected=garmin_connected),
        "health_connect": _own("health_connect"),
    }


def test_device_label_je_lidske_jmeno_s_velkym_pismenem():
    """Stejné jméno v dialogu mobilu (``label``) i ve větě ve zprávě."""
    assert wsr.device_label("garmin") == "Hodinky Garmin"
    assert wsr.device_label("oura") == "Prsten Oura"
    assert wsr.device_label("health_connect") == "Health Connect (telefon)"
    assert wsr.device_label("neznamy") == "neznamy"  # nikdy výjimka


def test_data_models_for_vraci_jen_mereni_ne_tokeny():
    """⛔ Skrývat se smí JEN měření — fakt „připojeno" musí lékařka vidět dál."""
    from models.device_token import DeviceToken
    from models.oura_token import OuraToken
    models = wsr.data_models_for(["garmin", "oura", "health_connect", "nope"])
    assert GarminRealtimeReading in models
    assert GarminDailyData in models
    assert DeviceToken not in models
    assert OuraToken not in models
    assert wsr.data_models_for([]) == ()
    assert wsr.data_models_for(["nope"]) == ()
    # každý zdroj registru umí něco vynechat (jinak by dialog sliboval, co server neumí)
    for key in wsr.source_keys():
        assert len(wsr.spec_for(key).data_models) > 0, key


def test_excluded_note_presne_zneni_jednotne_a_mnozne_cislo():
    one = wsr.excluded_note([{"key": "garmin", "excluded_by_patient": True, "days": 12}])
    assert one == ("Na přání pacienta byl z této zprávy vynechán zdroj: "
                   "Hodinky Garmin (12 dní s daty v období).")
    two = wsr.excluded_note([
        {"key": "garmin", "excluded_by_patient": True, "days": 1},
        {"key": "oura", "excluded_by_patient": True, "days": 3},
    ])
    assert two == ("Na přání pacienta byly z této zprávy vynechány zdroje: "
                   "Hodinky Garmin (1 den s daty v období), "
                   "Prsten Oura (3 dny s daty v období).")
    assert wsr.excluded_note([{"key": "garmin", "excluded_by_patient": False, "days": 5}]) == ""
    assert wsr.excluded_note([]) == ""


def test_overview_bez_excluded_je_presne_totez_co_pred_zmenou():
    """🔴 BEZPEČNÉ NASAZENÍ: ``excluded=None`` i ``{}`` = původní chování;
    nové klíče jsou jen aditivní (``excluded_by_patient`` False, poznámka "")."""
    base = wsr.build_overview(_ownership(garmin_intent="dont_use"), {"garmin": 5})
    same = wsr.build_overview(_ownership(garmin_intent="dont_use"), {"garmin": 5}, excluded={})
    assert base == same
    g = {s["key"]: s for s in base["sources"]}["garmin"]
    assert g["state"] == "used"           # dont_use + data = used (záměr majitele)
    assert g["excluded_by_patient"] is False
    assert base["excluded_by_patient"] == []
    assert base["excluded_note"] == ""
    assert base["summary"] == "Pacient používá: hodinky Garmin (5 dní s daty)."


def test_overview_excluded_da_not_used_s_dny_a_vetou_v_summary():
    """Vynechaný zdroj: ⚪ ``not_used`` (⇒ nevstupuje nikam), ale ``days`` =
    kolik dat MĚL (zvenku, spočítáno před skrytím) a věta v ``summary``."""
    ov = wsr.build_overview(_ownership(garmin_intent="dont_use", garmin_connected=True),
                            {"garmin": 0}, excluded={"garmin": 3})
    g = {s["key"]: s for s in ov["sources"]}["garmin"]
    assert g["state"] == "not_used"
    assert g["excluded_by_patient"] is True
    assert g["days"] == 3
    assert g["reconnect_hint"] is None
    assert g["connected"] is True          # fakt zůstává vidět
    assert ov["used"] == []
    assert ov["not_used"] == ["oura", "garmin", "health_connect"]
    assert ov["any_wearable"] is False
    assert ov["excluded_by_patient"] == ["garmin"]
    assert ov["excluded_note"] == _NOTE_3_DAYS
    assert ov["summary"].endswith(" " + _NOTE_3_DAYS)


def test_overview_excluded_nevstupuje_do_kvality_dat():
    ov = wsr.build_overview(_ownership(garmin_intent="dont_use"), {"garmin": 0},
                            excluded={"garmin": 3})
    q = wsr.build_data_quality(ov, {"garmin": {"quality_pct": 80.0}})
    assert q["overall_pct"] is None
    assert q["sources"] == []


def test_absence_for_vynechany_zdroj_je_ctvrty_druh_ne_nesbira():
    ov = wsr.build_overview(_ownership(garmin_intent="dont_use"), {"garmin": 0},
                            excluded={"garmin": 3})
    ab = wsr.absence_for(("garmin",), ov)
    assert ab["kind"] == wsr.ABSENCE_EXCLUDED_BY_PATIENT
    assert ab["text"] == "Na přání pacienta vynecháno z této zprávy"
    assert ab["devices"] == ["hodinky Garmin"]
    assert ab["hint"] == ""
    # bez vynechání: dont_use bez dat = „nesbírá" (beze změny)
    ab0 = wsr.absence_for(("garmin",), wsr.build_overview(
        _ownership(garmin_intent="dont_use"), {"garmin": 0}))
    assert ab0["kind"] == wsr.ABSENCE_NOT_COLLECTED


def test_normalize_excluded_sources_poradi_registru_bez_duplicit_a_bez_smeti():
    assert er._normalize_excluded_sources(None) == ()
    assert er._normalize_excluded_sources([]) == ()
    assert er._normalize_excluded_sources(["garmin", "garmin"]) == ("garmin",)
    assert er._normalize_excluded_sources(["health_connect", "oura"]) == ("oura", "health_connect")
    assert er._normalize_excluded_sources(["nope", None, 3, "GARMIN"]) == ()


def test_cache_key_vynechani_je_soucasti_identity_a_bez_nej_je_klic_beze_zmeny():
    base = dict(user_id=1, period_days=14, locale="cs", data_revision="rev",
                window_key="2026-09-09")
    k0 = rh._report_cache_key(**base)
    assert rh._report_cache_key(**base, excluded=None) == k0
    assert rh._report_cache_key(**base, excluded=[]) == k0
    kx = rh._report_cache_key(**base, excluded=["garmin"])
    assert kx != k0
    assert rh._report_cache_key(**base, excluded=["garmin"]) == kx      # deterministický
    assert rh._report_cache_key(**base, excluded=["oura", "garmin"]) \
        == rh._report_cache_key(**base, excluded=["garmin", "oura"])   # pořadí nehraje roli
    assert rh._report_cache_key(**base, excluded=["oura"]) != kx


def test_schema_tela_prazdne_a_nezname_pole_neshodi_generovani():
    assert ExportGenerateBody().exclude_sources == []
    assert ExportGenerateBody(exclude_sources=["garmin"]).exclude_sources == ["garmin"]
    # neznámé POLE se ignoruje (cesta k reportu nesmí spadnout na formátu)…
    assert ExportGenerateBody(exclude_sources=[], budouci_pole=1).exclude_sources == []
    # …ale položka schématu odpovědi má PŘESNĚ pole z kontraktu mobilu
    assert set(UnusedSourceWithData.model_fields) == {"key", "label", "intent", "days_with_data"}


# ═══════════════════════════════════════════════════════════════════════════
# 2) SKUTEČNÁ DB
# ═══════════════════════════════════════════════════════════════════════════



def _local_midnight_utc(days_back: int) -> datetime:
    """UTC instant lokální (Prague) půlnoci před ``days_back`` dny — stejný
    wall-clock krok jako jádro reportu."""
    today = datetime.now(er.REPORT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return (today - timedelta(days=days_back)).astimezone(timezone.utc)


async def _seed_cgm(db, user_id: int) -> None:
    """2 kompletní dny 5min CGM (> 10 čtení ⇒ jádro počítá celý advanced blok)."""
    for day_back in (2, 3):
        start = _local_midnight_utc(day_back)
        for i in range(288):
            db.add(GlucoseReading(
                user_id=user_id, value=6.5 + (0.8 if i % 7 == 0 else 0.0),
                timestamp=start + timedelta(minutes=5 * i), source="libre_api",
                is_calibration=False, is_deleted=False,
                idempotency_key=f"xs-cgm-{day_back}-{i}"))


async def _seed_garmin(db, user_id: int, days_back=(2, 3, 4)) -> None:
    """Garmin na daných lokálních dnech: 12 minutových vzorků/den + denní řádek."""
    for d in days_back:
        start = _local_midnight_utc(d)
        for h in range(8, 20):
            db.add(GarminRealtimeReading(
                user_id=user_id, timestamp=start + timedelta(hours=h),
                stress=30 + h, steps=100 * h, heart_rate=70, body_battery=80 - h))
        db.add(GarminDailyData(
            user_id=user_id, date=start.astimezone(er.REPORT_TZ).date(),
            steps=5000, avg_stress=30, body_battery_high=90, body_battery_low=40))


@pytest_asyncio.fixture
async def seeded(db, test_user):
    """CGM + Garmin (3 dny v 14denním okně) + záměr ``garmin = dont_use``."""
    await _seed_cgm(db, test_user.id)
    await _seed_garmin(db, test_user.id)
    await wsr.set_source_intent(db, test_user.id, "garmin", "dont_use", "user")
    await db.flush()
    return test_user


def _strip_volatile(payload: dict) -> dict:
    """Jediné DOKUMENTOVANÉ rozdíly dvou buildů = okamžik volání."""
    payload = json.loads(json.dumps(payload, default=str))
    payload.pop("generated_at", None)
    payload["quality"].pop("generated_at", None)
    return payload


async def _tokens_of(db, user_id: int) -> list[ReportToken]:
    return list((await db.execute(
        select(ReportToken).where(ReportToken.user_id == user_id).order_by(ReportToken.id)
    )).scalars().all())


# ── 2a) GET /export/unused-sources-with-data ───────────────────────────────

@pytest.mark.db
async def test_get_dont_use_s_daty_je_v_seznamu_presne_dle_kontraktu(client, auth_headers, seeded):
    r = await client.get(f"{UNUSED_URL}?days=14", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"sources": [{
        "key": "garmin",
        "label": "Hodinky Garmin",
        "intent": "dont_use",
        "days_with_data": 3,
    }]}


@pytest.mark.db
async def test_get_pause_se_chova_jako_dont_use_a_nese_svuj_intent(client, auth_headers, db, seeded):
    await wsr.set_source_intent(db, seeded.id, "garmin", "pause", "user")
    await db.flush()
    r = await client.get(f"{UNUSED_URL}?days=14", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert [(s["key"], s["intent"], s["days_with_data"]) for s in r.json()["sources"]] \
        == [("garmin", "pause", 3)]


@pytest.mark.db
async def test_get_zdroj_s_use_nebo_bez_zameru_neni_nikdy_v_seznamu(client, auth_headers, db, seeded):
    await wsr.set_source_intent(db, seeded.id, "garmin", "use", "user")
    await db.flush()
    r = await client.get(f"{UNUSED_URL}?days=14", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"sources": []}
    # bez řádku vůbec (nevyjádřil se) ⇒ taky nic
    await db.execute(UserDataSource.__table__.delete().where(UserDataSource.user_id == seeded.id))
    await db.flush()
    r = await client.get(f"{UNUSED_URL}?days=14", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"sources": []}


@pytest.mark.db
async def test_get_dont_use_bez_dat_v_obdobi_neni_v_seznamu_a_days_je_presne_okno(
        client, auth_headers, db, test_user):
    """Data 20 dní zpět: v 14denním okně ⛔ nic; v 30denním PŘESNĚ 1 den."""
    await _seed_cgm(db, test_user.id)
    await _seed_garmin(db, test_user.id, days_back=(20,))
    await wsr.set_source_intent(db, test_user.id, "garmin", "dont_use", "user")
    await db.flush()
    r14 = await client.get(f"{UNUSED_URL}?days=14", headers=auth_headers)
    assert r14.status_code == 200, r14.text
    assert r14.json() == {"sources": []}
    r30 = await client.get(f"{UNUSED_URL}?days=30", headers=auth_headers)
    assert r30.status_code == 200, r30.text
    assert r30.json() == {"sources": [{
        "key": "garmin", "label": "Hodinky Garmin", "intent": "dont_use", "days_with_data": 1}]}


@pytest.mark.db
async def test_get_bez_prihlaseni_je_401(client):
    r = await client.get(f"{UNUSED_URL}?days=14")
    assert r.status_code == 401


@pytest.mark.db
async def test_pripravny_dotaz_pocita_stejne_okno_jako_report(db, seeded):
    """``_export_period_bounds`` (přípravný dotaz + počet dnů pro větu) musí dát
    TOTÉŽ okno jako jádro reportu — jinak by dialog sliboval jiné dny než zpráva."""
    _tz, _today, p_from, p_to = await er._export_period_bounds(db, seeded.id, 14)
    data = await er.build_report_data(seeded, 14, db)
    assert p_from.isoformat() == data.period_from
    assert p_to.isoformat() == data.period_to


# ── 2b) POST /export/generate — tělo, validace, token ─────────────────────

@pytest.mark.db
async def test_generate_bez_tela_a_s_prazdnym_seznamem_zalozi_token_bez_vynechani(
        client, auth_headers, db, seeded):
    r0 = await client.post(f"{GENERATE_URL}?days=30", headers=auth_headers)
    assert r0.status_code == 200, r0.text
    r1 = await client.post(f"{GENERATE_URL}?days=30", headers=auth_headers,
                           json={"exclude_sources": []})
    assert r1.status_code == 200, r1.text
    for body in (r0.json(), r1.json()):
        # 2026-09-19 přibylo `id` (test_seznam_vydanych_odkazu_2026_09_19 ho
        # vyžaduje — bez něj appka nemá jak odkaz zneplatnit).
        assert set(body) == {"report_url", "pdf_url", "expires_at", "token", "id"}
        assert body["report_url"].endswith(f"/report/{body['token']}")
    tokens = await _tokens_of(db, seeded.id)
    assert len(tokens) == 2
    assert [t.excluded_sources for t in tokens] == [None, None]
    assert [t.period_days for t in tokens] == [30, 30]   # days = QUERY parametr


@pytest.mark.db
async def test_generate_s_exclude_sources_ulozi_klice_jen_na_token(client, auth_headers, db, seeded):
    r = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers,
                          json={"exclude_sources": ["garmin", "garmin"]})
    assert r.status_code == 200, r.text
    tokens = await _tokens_of(db, seeded.id)
    assert len(tokens) == 1
    assert tokens[0].excluded_sources == ["garmin"]
    assert tokens[0].period_days == 14
    # ⛔ preference se NEZMĚNILA (jediná trvalá pravda je user_data_sources)
    row = (await db.execute(select(UserDataSource).where(
        UserDataSource.user_id == seeded.id, UserDataSource.source_key == "garmin"
    ))).scalar_one()
    assert row.intent == "dont_use"
    assert row.set_by == "user"


@pytest.mark.db
async def test_generate_neznamy_klic_je_422_a_token_se_nezalozi(client, auth_headers, db, seeded):
    r = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers,
                          json={"exclude_sources": ["garmin", "fitbit"]})
    assert r.status_code == 422, r.text
    assert "fitbit" in r.text
    assert await _tokens_of(db, seeded.id) == []


@pytest.mark.db
async def test_generate_spatny_tvar_tela_je_422(client, auth_headers, db, seeded):
    r = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers,
                          json={"exclude_sources": "garmin"})
    assert r.status_code == 422, r.text
    assert await _tokens_of(db, seeded.id) == []


# ── 2c) Obsah reportu ──────────────────────────────────────────────────────

@pytest.mark.db
async def test_bez_tela_i_s_prazdnym_seznamem_je_report_strukturne_totozny(db, seeded):
    """🔴 Test bezpečného nasazení: ``excluded_sources`` None / [] / samé
    neznámé ⇒ TOTÉŽ, co dnešní volání bez parametru (jen okamžik se liší)."""
    today = _strip_volatile(json.loads((await er.build_report_data(seeded, 14, db)).model_dump_json()))
    for variant in (None, [], ["nope"]):
        got = _strip_volatile(json.loads((await er.build_report_data(
            seeded, 14, db, excluded_sources=variant)).model_dump_json()))
        assert got == today, f"variant={variant!r}"
    # …a v tom dnešním reportu je Garmin (dont_use + data) POUŽITÝ — záměr majitele
    g = {s["key"]: s for s in today["advanced"]["wearable_sources"]["sources"]}["garmin"]
    assert g["state"] == "used"
    assert g["days"] == 3
    assert today["advanced"]["wearable_sources"]["excluded_note"] == ""
    assert _NOTE_3_DAYS not in today["advanced"]["wearable_sources"]["summary"]


@pytest.mark.db
async def test_vynechany_zdroj_neni_v_datech_ani_ve_skore_ani_v_kvalite_a_je_napsany(db, seeded):
    base = await er.build_report_data(seeded, 14, db)
    excl = await er.build_report_data(seeded, 14, db, excluded_sources=["garmin"])
    ab, ax = base.advanced, excl.advanced

    # ── kontrola, že test má co měřit: bez vynechání Garmin v reportu JE ──
    assert base.quality.has_garmin_data is True
    assert ab["data_sources_used"]["stress"]["available"] is True
    assert ab["data_sources_used"]["body_battery"]["available"] is True
    assert ab["data_sources_used"]["steps"]["available"] is True
    assert [s["key"] for s in ab["wearable_data_quality"]["sources"]] == ["garmin"]
    assert len(ab["bb_timeline"]) == 36
    # 🟡 B25.2 (3. 10. 2026; změna existujícího testu k potvrzení): stres ×
    # glykémie PO DNECH (n = dny se stresem i ≥ 70 % CGM: 2 dny), dřív 24
    # párování bodů ±7,5 min. Dřív: `== 24`.
    assert ab["stress_cgm"]["n"] == 2
    assert [w["has_wearable"] for w in ab["wellness_scores"]] == [True, True]
    assert ab["exercise_tar"]["available"] is True

    # ── 🔴 vynechání JE napsané (přítomnost věty, přesné znění) ───────────
    ws = ax["wearable_sources"]
    assert ws["excluded_note"] == _NOTE_3_DAYS
    assert _NOTE_3_DAYS in ws["summary"]
    assert ws["excluded_by_patient"] == ["garmin"]
    g = {s["key"]: s for s in ws["sources"]}["garmin"]
    assert g["excluded_by_patient"] is True
    assert g["state"] == "not_used"
    assert g["days"] == 3                       # kolik dat lékařka NEVIDÍ
    assert g["reconnect_hint"] is None          # nic není rozbité

    # ── ⛔ není v datech ─────────────────────────────────────────────────
    assert ax["bb_timeline"] == []
    assert ax["stress_cgm"]["n"] == 0
    assert ax["stress_cgm"]["pairs"] == []
    assert ax["activity_cgm"]["pairs"] == []
    assert ax["exercise_tar"]["available"] is False
    assert ax["data_sources_used"]["stress"]["available"] is None   # řádek se vynechá
    assert ax["data_sources_used"]["body_battery"]["available"] is None
    assert ax["data_sources_used"]["steps"]["available"] is None
    assert ax["data_sources_used"]["stress"]["days"] == 0
    assert ws["used"] == []

    # ── ⛔ není ve skóre ─────────────────────────────────────────────────
    assert [w["has_wearable"] for w in ax["wellness_scores"]] == [False, False]
    # (Wellness skóre GBite je jen CGM + Oura — Garmin do něj nevstupuje ani dnes;
    #  tvrdíme jen, že se vynecháním NEZMĚNILO: stejná sestava, stejné číslo)
    assert ax["gbite_wellness"]["computed_from"]["included"] == ab["gbite_wellness"]["computed_from"]["included"]
    assert ax["gbite_wellness"]["score"] == ab["gbite_wellness"]["score"]

    # ── ⛔ není v kvalitě dat ────────────────────────────────────────────
    assert ax["wearable_data_quality"]["sources"] == []
    assert ax["wearable_data_quality"]["overall_pct"] is None
    assert excl.quality.has_garmin_data is False
    # faktor „Garmin data" vypadl z Kompletnosti — jako u pacienta bez hodinek
    assert base.quality.completeness_pct == 20.0   # 1 z 5 faktorů (jen Garmin)
    assert excl.quality.completeness_pct == 0.0    # 0 ze 4 (bez faktoru Garmin)

    # ── CGM jádro se vynecháním NEMĚNÍ (⛔ žádný klinický výpočet se nedotkl) ──
    assert excl.cgm.model_dump() == base.cgm.model_dump()
    assert excl.insulin.model_dump() == base.insulin.model_dump()
    assert excl.quality.degraded_sections == []


@pytest.mark.db
async def test_vynechani_nesmaze_data_a_neprezije_build(db, seeded):
    """Skrytí platí jen po dobu buildu: po něm tatáž session vidí Garmin
    znovu a řádky v DB jsou nedotčené."""
    await er.build_report_data(seeded, 14, db, excluded_sources=["garmin"])
    n = (await db.execute(select(func.count(GarminRealtimeReading.id))
                          .where(GarminRealtimeReading.user_id == seeded.id))).scalar()
    assert n == 36
    again = await er.build_report_data(seeded, 14, db)
    assert {s["key"]: s for s in again.advanced["wearable_sources"]["sources"]}["garmin"]["state"] == "used"
    assert er._excluded_wearables_var.get() == {}


@pytest.mark.db
async def test_volba_se_neulozi_druhy_export_bez_tela_zdroj_zase_zahrne(
        client, auth_headers, db, seeded):
    """⚠️ Server volbu NEUKLÁDÁ: platí jen pro ten jeden token/zprávu."""
    r1 = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers,
                           json={"exclude_sources": ["garmin"]})
    assert r1.status_code == 200, r1.text
    r2 = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers)
    assert r2.status_code == 200, r2.text
    t1, t2 = await _tokens_of(db, seeded.id)
    assert t1.excluded_sources == ["garmin"]
    assert t2.excluded_sources is None

    d1 = await er.get_report_data_internal(seeded.id, 14, db, locale="cs",
                                           excluded_sources=t1.excluded_sources)
    d2 = await er.get_report_data_internal(seeded.id, 14, db, locale="cs",
                                           excluded_sources=t2.excluded_sources)
    assert d1.advanced["wearable_sources"]["excluded_note"] == _NOTE_3_DAYS
    assert d2.advanced["wearable_sources"]["excluded_note"] == ""
    assert {s["key"]: s for s in d2.advanced["wearable_sources"]["sources"]}["garmin"]["state"] == "used"
    # přípravný dotaz se ptá dál (záměr dont_use trvá, data trvají)
    r = await client.get(f"{UNUSED_URL}?days=14", headers=auth_headers)
    assert r.json()["sources"][0]["days_with_data"] == 3


# ── 2d) HTML pro lékařku — věta je v tom, co se skutečně otevře ───────────

@pytest.mark.db
async def test_html_report_z_tokenu_s_vynechanim_obsahuje_vetu_a_bez_nej_ne(
        client, auth_headers, db, seeded):
    rx = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers,
                           json={"exclude_sources": ["garmin"]})
    r0 = await client.post(f"{GENERATE_URL}?days=14", headers=auth_headers)
    assert rx.status_code == 200 and r0.status_code == 200
    tx, t0 = await _tokens_of(db, seeded.id)
    assert tx.excluded_sources == ["garmin"]
    assert t0.excluded_sources is None

    html_x = await rh._build_report_artifact(tx, "cs", db)
    html_0 = await rh._build_report_artifact(t0, "cs", db)
    assert _NOTE_3_DAYS in html_x
    assert "na přání pacienta vynecháno z této zprávy" in html_x
    assert _NOTE_3_DAYS not in html_0
    assert "na přání pacienta vynecháno z této zprávy" not in html_0
    assert "používá &#8212; 3 dní s daty" in html_0
    assert "používá &#8212; 3 dní s daty" not in html_x
    # dva různé dokumenty ⇒ dva různé klíče cache (nikdy si nepodstrčí artefakt)
    rev = await rh._report_data_revision(seeded.id, db)
    win = await rh._report_window_key(seeded.id, db)
    kx = rh._report_cache_key(seeded.id, 14, "cs", rev, win, excluded=tx.excluded_sources)
    k0 = rh._report_cache_key(seeded.id, 14, "cs", rev, win, excluded=t0.excluded_sources)
    assert kx != k0


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
