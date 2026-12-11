"""RUN5-NAL + nálezy RUN4-TZ — backendové opravy (31. 10. 2026).

🗣️ Majitel 31. 10. 2026 doslova: *„oprav N3 a N2 a N6 jednoznacne to stejne
oprav vsecko z RUN5-NAL … oprav i TZ-N1 … T2-N2 … respektive oprav VSECHNO“*.
⇒ Schválená změna VSTUPU dávky jen pro TZ-N1 (dny průměru TDD) a TZ-N2
(záložní pásmo úseku ISF). ⛔ Nic jiného v kalkulačce.

Co hlídáme (každý test „dnes spadne → po opravě projde"):
  * TZ-N1 — průměr TDD (`_get_tdd_stats`) dělí dny v pásmu PACIENTA. Pacient
    v New Yorku: ranní dávka 7:00 a bazál 20:00 místního času = JEDEN den
    (v Praze by bazál padl do dalšího dne ⇒ víc „dnů" a nižší průměr).
    Pražský pacient / bez pásma ⇒ bit po bitu stejně jako dřív.
  * TZ-N2 — selže-li čtení pásma profilu, úsek ISF se vybere v `settings.tz`.
  * TZ-N3 — denní doba / víkend v historii jídla z místního času pacienta.
  * TZ-N4 — arbitráž zdrojů CGM ve Statistikách dělí dny v pásmu pacienta.
  * N6  — jméno pacienta v reportu z profilu (s diakritikou), ne z e-mailu.
  * N10 — české texty karty dávky / korekce s desetinnou čárkou.
  * N19 — Health Connect den bez jediné hodnoty ⛔ není „den s daty".

Bez DB:  python -m pytest tests/test_run5_nal_tz_backend_2026_10_31.py -q -m "not db"
"""
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

import services.bolus_calculator_service as bcs
from config import settings
from utils.i18n import translator
from utils.insulin_types import avg_tdd_from_daily, daily_tdd_local

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PRAHA = ZoneInfo("Europe/Prague")
NEW_YORK = ZoneInfo("America/New_York")


def _utc(y, m, d, hh, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


def _ny(y, m, d, hh, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=NEW_YORK)


class _ZmrazenyCas(datetime):
    """``datetime`` se zmrazeným ``now`` (jen pro modul kalkulačky)."""

    okamzik: datetime = _utc(2026, 11, 3, 12, 0)

    @classmethod
    def now(cls, tz=None):  # noqa: D102
        return cls.okamzik.astimezone(tz) if tz else cls.okamzik


@pytest.fixture
def zmrazit(monkeypatch):
    def _nastav(okamzik: datetime):
        _ZmrazenyCas.okamzik = okamzik
        monkeypatch.setattr(bcs, "datetime", _ZmrazenyCas)
    return _nastav


async def _profil(db, uid: int, pasmo, **kw):
    from models.user_profile import UserProfile

    db.add(UserProfile(user_id=uid, timezone=pasmo, **kw))
    await db.flush()


async def _davka(db, uid, ts, jednotek, typ="rapid"):
    from models.insulin_dose import InsulinDose

    d = InsulinDose(
        user_id=uid, amount=jednotek, insulin_type=typ,
        insulin_name="Tresiba" if typ == "long" else "NovoRapid",
        timestamp=ts.astimezone(timezone.utc), source="manual",
        idempotency_key=str(uuid.uuid4()),
    )
    db.add(d)
    await db.flush()
    return d


async def _den_jany(db, uid, y, m, d):
    """Modelový den Jany v New Yorku: 7:00 rychlý 10 U, 20:00 bazál 20 U."""
    await _davka(db, uid, _ny(y, m, d, 7), 10.0)
    await _davka(db, uid, _ny(y, m, d, 20), 20.0, typ="long")


# ═════════════════════════════════════════════════════════════════════════════
# TZ-N1 — průměr TDD po dnech pacienta
# ═════════════════════════════════════════════════════════════════════════════

def test_tdd_zona_z_davek_bez_vyrazu_je_vychozi_praha_2026_10_31():
    """Atrapy dávek (golden FakeDb) výraz nemají ⇒ výchozí pásmo = Praha
    ⇒ golden testy počítají přesně jako dřív."""
    atrapy = [SimpleNamespace(insulin_type="rapid", amount=5.0,
                              timestamp=_utc(2026, 10, 30, 12))]
    assert bcs._zona_pacienta_z_davek(atrapy) == PRAHA
    assert bcs._zona_pacienta_z_davek([]) == PRAHA
    ny = [SimpleNamespace(tz_pacienta="America/New_York")]
    assert bcs._zona_pacienta_z_davek(ny) == NEW_YORK
    nesmysl = [SimpleNamespace(tz_pacienta="Mars/Olympus")]
    assert bcs._zona_pacienta_z_davek(nesmysl) == PRAHA


@pytest.mark.db
async def test_tdd_jana_v_new_yorku_dva_dny_ne_tri_2026_10_31(db, test_user):
    """Dnes spadne: po pražských dnech 3 dny (10 / 30 / 20 U, průměr 20,0),
    po dnech Jany 2 dny po 30 U ⇒ průměr 30,0."""
    dnes_ny = datetime.now(NEW_YORK).date()
    d1 = dnes_ny - timedelta(days=5)
    d2 = dnes_ny - timedelta(days=4)
    await _profil(db, test_user.id, "America/New_York")
    await _den_jany(db, test_user.id, d1.year, d1.month, d1.day)
    await _den_jany(db, test_user.id, d2.year, d2.month, d2.day)
    assert await bcs._get_tdd_stats(db, test_user.id) == (30.0, 2)


@pytest.mark.db
async def test_tdd_prazsky_pacient_beze_zmeny_2026_10_31(db, test_user):
    """U majitele (profil Praha i bez profilu) PŘESNĚ dosavadní výpočet
    (`daily_tdd_local` bez zóny = Praha)."""
    from models.insulin_dose import InsulinDose

    dnes_ny = datetime.now(NEW_YORK).date()
    d1 = dnes_ny - timedelta(days=5)
    d2 = dnes_ny - timedelta(days=4)
    await _den_jany(db, test_user.id, d1.year, d1.month, d1.day)
    await _den_jany(db, test_user.id, d2.year, d2.month, d2.day)
    davky = (await db.execute(select(InsulinDose).where(
        InsulinDose.user_id == test_user.id))).scalars().all()
    dosavadni = daily_tdd_local(davky)  # = dřívější kód (natvrdo Praha)
    ocekavam = (avg_tdd_from_daily(dosavadni), len(dosavadni))
    assert ocekavam == (20.0, 3)
    assert await bcs._get_tdd_stats(db, test_user.id) == ocekavam  # bez profilu
    await _profil(db, test_user.id, "Europe/Prague")
    assert await bcs._get_tdd_stats(db, test_user.id) == ocekavam


@pytest.mark.db
async def test_tdd_new_york_kolem_konce_letniho_casu_zmrazeny_cas_2026_10_31(
    db, test_user, zmrazit,
):
    """1. 11. 2026 končí v New Yorku letní čas (den má 25 h). Zmrazené
    „teď" 3. 11. 12:00 UTC. Bazál 20:00 místního času patří ke SVÉMU dni:
    31. 10. (EDT), 1. 11. (EST), 2. 11. ⇒ 3 dny po 30 U. Po pražských dnech
    (Praha už je na zimním čase) 4 dny: 10 / 30 / 30 / 20 ⇒ 22,5."""
    zmrazit(_utc(2026, 11, 3, 12, 0))
    await _profil(db, test_user.id, "America/New_York")
    for d in (31, 1, 2):
        await _den_jany(db, test_user.id, 2026, 10 if d == 31 else 11, d)
    assert await bcs._get_tdd_stats(db, test_user.id) == (30.0, 3)


@pytest.mark.db
async def test_tdd_davky_uz_nactene_v_session_maji_pasmo_2026_10_31(db, test_user):
    """Dávky, které session už má (IOB je načte dřív), dostanou pásmo taky
    (`populate_existing`) ⇒ ⛔ tichý návrat k Praze."""
    from models.insulin_dose import InsulinDose

    dnes_ny = datetime.now(NEW_YORK).date()
    d1 = dnes_ny - timedelta(days=3)
    await _profil(db, test_user.id, "America/New_York")
    await _den_jany(db, test_user.id, d1.year, d1.month, d1.day)
    nactene = (await db.execute(select(InsulinDose).where(
        InsulinDose.user_id == test_user.id))).scalars().all()
    assert len(nactene) == 2
    assert await bcs._get_tdd_stats(db, test_user.id) == (30.0, 1)


# ═════════════════════════════════════════════════════════════════════════════
# TZ-N2 — záložní pásmo úseku ISF
# ═════════════════════════════════════════════════════════════════════════════

class _FakeDbSavepoint:
    def begin_nested(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


async def _blok_pri_chybe_profilu(monkeypatch, okamzik):
    from services import isf_service

    async def _boom(db, user_id, ts):
        raise RuntimeError("profil nejde přečíst")

    async def _odhad(db, user_id, k_okamziku=None):
        return None

    monkeypatch.setattr(isf_service, "blok_dne_pacienta", _boom)
    monkeypatch.setattr(isf_service, "odhad_isf", _odhad)
    blok, _ted, _tyden = await bcs._nacti_vypocteny_isf(
        _FakeDbSavepoint(), 1, okamzik)
    return blok


async def test_isf_zalozni_pasmo_je_settings_tz_2026_10_31(monkeypatch):
    """Dnes spadne: při chybě čtení profilu se blok vybíral natvrdo v Praze.
    31. 10. 2026 11:00 UTC = 7:00 v New Yorku (ráno), 12:00 v Praze (odpoledne)."""
    okamzik = _utc(2026, 10, 31, 11, 0)
    monkeypatch.setattr(settings, "tz", "America/New_York")
    assert await _blok_pri_chybe_profilu(monkeypatch, okamzik) == "rano"


async def test_isf_zalozni_pasmo_vychozi_praha_beze_zmeny_2026_10_31(monkeypatch):
    """Výchozí `settings.tz` = Praha ⇒ u majitele stejný blok jako dřív."""
    okamzik = _utc(2026, 10, 31, 11, 0)
    monkeypatch.setattr(settings, "tz", "Europe/Prague")
    assert await _blok_pri_chybe_profilu(monkeypatch, okamzik) == "odpoledne"


def test_isf_zalozni_pasmo_bez_natvrdo_prahy_2026_10_31():
    zdroj = (BACKEND_ROOT / "services" / "bolus_calculator_service.py").read_text(
        encoding="utf-8")
    assert 'ZoneInfo("Europe/Prague")' not in zdroj


# ═════════════════════════════════════════════════════════════════════════════
# TZ-N3 — denní doba v historii jídla
# ═════════════════════════════════════════════════════════════════════════════

async def _protokol_jidla(db, uid, meal, ts):
    import services.meal_protocol_service as mps
    from models.meal_event import MealEvent
    from models.meal_protocol import MealProtocol

    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me.id)
        .order_by(MealProtocol.id.desc())
        .execution_options(populate_existing=True)
    )).scalars().first()


@pytest.mark.db
async def test_historie_jidla_vecere_v_new_yorku_2026_10_31(db, test_user, test_meal):
    """Dnes spadne: pátek 30. 10. 20:30 v New Yorku = sobota 00:30 UTC ⇒
    podle UTC „night" + „weekend"; správně „evening" + „workday"."""
    await _profil(db, test_user.id, "America/New_York")
    p = await _protokol_jidla(db, test_user.id, test_meal, _ny(2026, 10, 30, 20, 30))
    assert (p.time_of_day, p.day_type) == ("evening", "workday")


@pytest.mark.db
async def test_historie_jidla_obed_v_praze_2026_10_31(db, test_user, test_meal):
    """Dnes spadne i u pražského pacienta: oběd 12:30 SEČ = 11:30 UTC ⇒
    podle UTC „morning"; správně „afternoon". Bez profilu = Praha."""
    p = await _protokol_jidla(db, test_user.id, test_meal, _utc(2026, 10, 28, 11, 30))
    assert p.time_of_day == "afternoon"


# ═════════════════════════════════════════════════════════════════════════════
# TZ-N4 — arbitráž zdrojů CGM ve Statistikách
# ═════════════════════════════════════════════════════════════════════════════

def test_arbitraz_zdroju_prebira_pasmo_2026_10_31(monkeypatch):
    import routers.export_report as er
    import routers.statistics as st

    zachyceno = []

    def _spy(rows, tz, period_days):
        zachyceno.append(tz)
        return "libre3", []

    monkeypatch.setattr(er, "_resolve_cgm_sources", _spy)
    rows = [SimpleNamespace(source="libre3", timestamp=_utc(2026, 10, 30, 1)),
            SimpleNamespace(source="dexcom_g7", timestamp=_utc(2026, 10, 30, 2))]
    st._jeden_zdroj_v_kazdem_okamziku(rows, 14, tz=NEW_YORK)
    st._jeden_zdroj_v_kazdem_okamziku(rows, 14)
    assert zachyceno == [NEW_YORK, PRAHA]


@pytest.mark.db
async def test_statistiky_arbitraz_v_pasmu_pacienta_2026_10_31(db, test_user, monkeypatch):
    """Dnes spadne: dva senzory ⇒ arbitráž dostala natvrdo Prahu."""
    import routers.export_report as er
    import routers.statistics as st
    from models.glucose_reading import GlucoseReading

    zachyceno = []

    def _spy(rows, tz, period_days):
        zachyceno.append(tz)
        return "libre3", []

    monkeypatch.setattr(er, "_resolve_cgm_sources", _spy)
    await _profil(db, test_user.id, "America/New_York")
    now = datetime.now(timezone.utc)
    for i, src in enumerate(("libre3", "dexcom_g7")):
        db.add(GlucoseReading(
            user_id=test_user.id, value=6.0, source=src,
            timestamp=now - timedelta(hours=2, minutes=i),
            idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()
    await st._cgm_radky_pro_statistiky(db, test_user.id, now - timedelta(days=1), now, 1)
    assert zachyceno == [NEW_YORK]


# ═════════════════════════════════════════════════════════════════════════════
# N6 — jméno pacienta v reportu
# ═════════════════════════════════════════════════════════════════════════════

def test_jmeno_reportu_z_profilu_s_diakritikou_2026_10_31():
    from routers.export_report import _jmeno_pacienta_reportu

    p = SimpleNamespace(first_name=" Žofie ", last_name="Řeháková")  # smyšlené jméno s diakritikou
    assert _jmeno_pacienta_reportu(p, "navod.novy85@example.test") == "Žofie Řeháková"
    assert _jmeno_pacienta_reportu(
        SimpleNamespace(first_name="Jana", last_name=None), "x@y.test") == "Jana"


def test_jmeno_reportu_bez_jmena_dosavadni_chovani_2026_10_31():
    from routers.export_report import _jmeno_pacienta_reportu

    prazdny = SimpleNamespace(first_name="  ", last_name="")
    assert _jmeno_pacienta_reportu(prazdny, "navod.novy@example.test") == "Navod Novy"
    assert _jmeno_pacienta_reportu(None, "navod.novy@example.test") == "Navod Novy"
    assert _jmeno_pacienta_reportu(None, None) == "Pacient"


def test_jmeno_reportu_se_v_html_escapuje_2026_10_31():
    """Jméno teď píše člověk ⇒ do HTML jen escapované."""
    zdroj = (BACKEND_ROOT / "routers" / "report_html.py").read_text(encoding="utf-8")
    assert "{data.patient_name}" not in zdroj
    assert zdroj.count("{_esc(data.patient_name)}") == 3
    core = (BACKEND_ROOT / "routers" / "export_report.py").read_text(encoding="utf-8")
    assert 'patient_name = current_user.email.split("@")' not in core


# ═════════════════════════════════════════════════════════════════════════════
# N10 — desetinná čárka v českých textech karty dávky
# ═════════════════════════════════════════════════════════════════════════════

def test_korekce_pod_cilem_desetinna_carka_2026_10_31():
    """Dnes spadne: „Glykémie 6.2 není nad korekčním cílem 7.0"."""
    cs = translator("cs")
    t = cs("korekce.nula.pod_cilem", cgm=6.2, cil=7.0)
    assert "6,2" in t and "7,0" in t
    assert "6.2" not in t and "7.0" not in t
    assert "1,5 U" in cs("korekce.nula.iob_pokryva", iob=1.5)
    # ⭐ 31. 10. 2026: i bolus.* s čárkou (majitel „ano oboje ano“).
    assert "max 3,0 U" in cs("bolus.relative_cap", cap=3.0, label="x")


def test_anglictina_a_cela_cisla_beze_zmeny_2026_10_31():
    en = translator("en")
    assert "6.2" in en("korekce.nula.pod_cilem", cgm=6.2, cil=7.0)
    cs = translator("cs")
    # celé číslo (int) i text zůstávají, jak přišly
    # int s formátem `:.1f` ⇒ taky čárka; text zůstává, jak přišel
    assert "(2,0 U)" in cs("korekce.nula.iob_pokryva", iob=2)
    assert "v 12.30" in cs("korekce.upozorneni.N1", cas="12.30")


# ═════════════════════════════════════════════════════════════════════════════
# N19 — Health Connect den bez jediné hodnoty
# ═════════════════════════════════════════════════════════════════════════════

def test_hc_metriky_odpovidaji_schematu_2026_10_31():
    """Nová metrika ve schématu ⇒ musí přibýt i do HC_DAILY_METRIKY."""
    from models.health_connect_daily import HC_DAILY_METRIKY
    from schemas.health_connect import HealthConnectDailyCreate

    pole = set(HealthConnectDailyCreate.model_fields) - {"date", "data_sources", "source"}
    assert set(HC_DAILY_METRIKY) == pole


@pytest.mark.db
async def test_hc_prazdny_den_se_neulozi_2026_10_31(db, client, test_user, auth_headers):
    """Dnes spadne: samé `null` (telefon bez oprávnění) ⇒ řádek v DB."""
    from models.health_connect_daily import HealthConnectDaily

    den = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
    r = await client.post("/api/v1/health-connect/daily", headers=auth_headers,
                          json={"date": den, "data_sources": "[]"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "empty"
    radky = (await db.execute(select(HealthConnectDaily).where(
        HealthConnectDaily.user_id == test_user.id))).scalars().all()
    assert radky == []
    r = await client.post("/api/v1/health-connect/daily", headers=auth_headers,
                          json={"date": den, "steps": 0})
    assert r.json()["status"] == "saved"  # 0 kroků JE hodnota (⛔ = chybějící)


@pytest.mark.db
async def test_hc_prazdny_radek_neni_den_s_daty_2026_10_31(db, test_user):
    """Dnes spadne: starý prázdný řádek (uložený dřív) se počítal jako
    „Health Connect — 1 den s daty"."""
    from models.health_connect_daily import HealthConnectDaily
    from services import wearable_source_registry as wsr

    now = datetime.now(timezone.utc)
    d_prazdny = (now - timedelta(days=3)).astimezone(PRAHA).date()
    d_plny = (now - timedelta(days=2)).astimezone(PRAHA).date()
    db.add(HealthConnectDaily(user_id=test_user.id, date=d_prazdny))
    await db.flush()
    od, do = now - timedelta(days=7), now
    assert await wsr._days_health_connect(db, test_user.id, od, do, "Europe/Prague") == 0
    assert await wsr._volume_health_connect(
        db, test_user.id, od.date(), do.date(), "Europe/Prague") == {}
    db.add(HealthConnectDaily(user_id=test_user.id, date=d_plny, steps=1200))
    await db.flush()
    assert await wsr._days_health_connect(db, test_user.id, od, do, "Europe/Prague") == 1
    assert await wsr._volume_health_connect(
        db, test_user.id, od.date(), do.date(), "Europe/Prague") == {d_plny: 1}
