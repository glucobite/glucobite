"""K9 (F9, 23. 10. 2026) — historie parametrů profilu (``user_profile_history``, migrace 0104).

⭐ Dnes spadne (tabulka ani zachytávač neexistují) → po implementaci projde.
Bez DB: zachytávač nad ORM session (bez enginu), intervaly, migrace 0104 staticky.
S DB (``@pytest.mark.db``, pustí koordinátor): PUT /profile 10 → 12, registrace,
odpověď beze změny, chyba háku neshodí uložení, backfill migrace.
"""
from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, make_transient_to_detached

import models  # noqa: F401 — registrace háku
from models import user_profile_history as H
from models.user_app_settings import UserAppSettings
from models.user_profile import UserProfile
from services.profile_history import intervaly_z_radku

BACKEND = Path(__file__).resolve().parents[1]


def _perzistentni(obj, session: Session):
    make_transient_to_detached(obj)
    session.add(obj)
    return obj


def _historie(session: Session) -> list:
    return [o for o in session.new if isinstance(o, H.UserProfileHistory)]


def test_hak_je_registrovany_2026_10_23():
    from sqlalchemy import event

    assert event.contains(Session, "before_flush", H._zachyt)


def test_zmena_icr_zapise_radek_a_hodnotu_nemeni_2026_10_23():
    s = Session()
    p = _perzistentni(UserProfile(id=1, user_id=5, icr=10.0, timezone="Europe/Prague"), s)
    s.info["profile_history_source"] = "api_profile"
    p.icr = 12.0
    H._zachyt(s, None, None)
    radky = _historie(s)
    assert [(r.field, r.old_value, r.new_value, r.change_kind, r.source) for r in radky] == [
        ("icr", 10.0, 12.0, "zmena", "api_profile")]
    assert radky[0].valid_from == radky[0].changed_at
    assert radky[0].user_id == 5 and radky[0].changed_by_user_id == 5
    assert p.icr == 12.0  # ⛔ hák hodnotu nemění


def test_zmena_jen_zony_nepise_icr_a_stejna_hodnota_nic_2026_10_23():
    s = Session()
    p = _perzistentni(UserProfile(id=1, user_id=5, icr=10.0, timezone="Europe/Prague"), s)
    p.timezone = "Europe/London"
    p.icr = 10.0  # stejná hodnota ⇒ žádný řádek
    H._zachyt(s, None, None)
    assert [r.field for r in _historie(s)] == ["timezone"]


def test_osobni_udaje_se_nepisou_2026_10_23():
    s = Session()
    p = _perzistentni(UserProfile(id=1, user_id=5, first_name="Jan"), s)
    p.first_name = "Petr"
    p.address = "Brno"
    H._zachyt(s, None, None)
    assert _historie(s) == []


def test_zalozeni_profilu_zapise_server_default_2026_10_23():
    s = Session()
    s.add(UserProfile(user_id=9, icr=11.0))
    H._zachyt(s, None, None)
    r = {x.field: x for x in _historie(s)}
    assert r["target_low"].new_value == 3.9 and r["target_low"].change_kind == "zalozeni"
    assert r["target_high"].new_value == 10.0
    assert r["post_meal_threshold"].new_value == 10.0
    assert r["carbs_max_g"].new_value == 500
    assert r["icr"].new_value == 11.0
    assert "isf_manual" not in r  # None bez defaultu ⇒ ⛔ vymýšlet
    assert r["icr"].source == "jine"


def test_app_settings_diff_top_level_klicu_2026_10_23():
    # ⭐ 25. 10. 2026 (K-F9-2): klíče přepsány na sledované (allowlist) —
    # podstata (diff po top-level klíčích) beze změny; UX klíče hlídá
    # test_f9s_schranka_2026_10_25.py (⛔ do historie).
    s = Session()
    a = _perzistentni(UserAppSettings(id=1, user_id=5, settings={
        "glucose_unit": "mmol", "alarm_hypo_threshold": 3.9}), s)
    a.settings = {"glucose_unit": "mgdl", "alarm_hypo_threshold": 3.9,
                  "notif_low_threshold": 4.0}
    H._zachyt(s, None, None)
    zm = sorted((r.field, r.old_value, r.new_value) for r in _historie(s))
    assert zm == [("glucose_unit", "mmol", "mgdl"), ("notif_low_threshold", None, 4.0)]
    assert all(r.entity == "user_app_settings" for r in _historie(s))


def test_chyba_haku_neshodi_ulozeni_2026_10_23(monkeypatch):
    s = Session()
    p = _perzistentni(UserProfile(id=1, user_id=5, icr=10.0), s)
    p.icr = 12.0

    def _boom(*_a, **_k):
        raise RuntimeError("diff selhal")

    monkeypatch.setattr(H, "_rozdil_profilu", _boom)
    H._zachyt(s, None, None)  # ⛔ nesmí vyhodit
    assert _historie(s) == [] and p.icr == 12.0


def test_intervaly_z_radku_poctive_2026_10_23():
    t0 = datetime(2026, 10, 1, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=10)
    R = H.UserProfileHistory
    radky = [
        R(entity="user_profiles", field="icr", new_value=10.0, change_kind="stav_pri_zavedeni",
          changed_at=t0, valid_from=None, known_valid_since=t0 - timedelta(days=5),
          reason=H.DUVOD_PRED_0104),
        R(entity="user_profiles", field="isf_manual", new_value=None,
          change_kind="stav_pri_zavedeni", changed_at=t0, valid_from=None,
          known_valid_since=t0 - timedelta(days=5), reason=H.DUVOD_PRED_0104),
        R(entity="user_profiles", field="icr", new_value=12.0, change_kind="zmena",
          changed_at=t1, valid_from=t1),
    ]
    iv = intervaly_z_radku(radky)
    assert len(iv) == 2
    assert iv[0].start is None and iv[0].reason == H.DUVOD_PRED_0104
    assert iv[0].hodnoty == {"icr": 10.0, "isf_manual": None}
    assert iv[1].start == t1 and iv[1].hodnoty["icr"] == 12.0 and iv[1].reason is None
    assert "target_low" in iv[0].nezname


def test_migrace_0104_a_0105_retez_a_jedina_hlava_2026_10_23():
    verze = BACKEND / "migrations" / "versions"

    def _nacti(nazev):
        spec = importlib.util.spec_from_file_location(nazev, verze / nazev)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    m4, m5 = _nacti("0104_historie_parametru.py"), _nacti("0105_darovani_dat.py")
    assert (m4.revision, m4.down_revision) == ("0104", "0103")
    assert (m5.revision, m5.down_revision) == ("0105", "0104")
    assert m4.SLEDOVANA_POLE_PROFILU == H.SLEDOVANA_POLE_PROFILU  # kopie v migraci sedí
    for rev in ("0103", "0104"):
        dedici = [p.name for p in verze.glob("*.py")
                  if f'down_revision = "{rev}"' in p.read_text(encoding="utf-8")]
        assert len(dedici) == 1, (rev, dedici)
    zdroj5 = (verze / "0105_darovani_dat.py").read_text(encoding="utf-8")
    dg = zdroj5.split("def downgrade", 1)[1]
    assert dg.index('"donation_packages"') < dg.index('"donation_settings"') < dg.index(
        '"donation_identity"')
    zdroj4 = (verze / "0104_historie_parametru.py").read_text(encoding="utf-8")
    assert "historie_pred_0104_nezaznamenana" in zdroj4
    assert "import models" not in zdroj4 and "from models" not in zdroj4


def test_model_a_migrace_maji_stejne_sloupce_2026_10_23():
    from models.donation import DonationIdentity, DonationPackage, DonationSettings

    zdroj = {n: (BACKEND / "migrations" / "versions" / n).read_text(encoding="utf-8")
             for n in ("0104_historie_parametru.py", "0105_darovani_dat.py",
                       "0106_darovani_schranka.py")}
    # ⭐ 25. 10. 2026 (F9-S): sloupce donation_packages z 0106 (sent_at, send_error).
    zdroj["0105_darovani_dat.py"] += zdroj["0106_darovani_schranka.py"]
    for model, soubor in ((H.UserProfileHistory, "0104_historie_parametru.py"),
                          (DonationIdentity, "0105_darovani_dat.py"),
                          (DonationSettings, "0105_darovani_dat.py"),
                          (DonationPackage, "0105_darovani_dat.py")):
        for c in model.__table__.c:
            assert f'"{c.name}"' in zdroj[soubor], f"{model.__tablename__}.{c.name} chybí v migraci"


# ───────────────────────────────────────────── s DB (koordinátor) ──

@pytest.mark.db
@pytest.mark.asyncio
async def test_put_profile_zapise_historii_icr_2026_10_23(client, auth_headers, db, test_user):
    from sqlalchemy import select

    r1 = await client.put("/api/v1/profile", json={"icr": 10}, headers=auth_headers)
    assert r1.status_code == 200
    r2 = await client.put("/api/v1/profile", json={"icr": 12}, headers=auth_headers)
    assert r2.status_code == 200 and r2.json()["icr"] == 12
    rows = (await db.execute(select(H.UserProfileHistory).where(
        H.UserProfileHistory.user_id == test_user.id, H.UserProfileHistory.field == "icr")
        .order_by(H.UserProfileHistory.id))).scalars().all()
    assert [(r.change_kind, r.old_value, r.new_value, r.source) for r in rows][-1] == (
        "zmena", 10, 12, "api_profile")
    r3 = await client.put("/api/v1/profile", json={"timezone": "Europe/Prague"},
                          headers=auth_headers)
    assert r3.status_code == 200
    pocet = len((await db.execute(select(H.UserProfileHistory).where(
        H.UserProfileHistory.user_id == test_user.id,
        H.UserProfileHistory.field == "icr"))).scalars().all())
    assert pocet == len(rows)  # změna zóny ⛔ nepíše icr


@pytest.mark.db
@pytest.mark.asyncio
async def test_chyba_haku_neshodi_put_profile_2026_10_23(client, auth_headers, monkeypatch):
    def _boom(*_a, **_k):
        raise RuntimeError("x")

    monkeypatch.setattr(H, "_rozdil_profilu", _boom)
    r = await client.put("/api/v1/profile", json={"icr": 9.5}, headers=auth_headers)
    assert r.status_code == 200 and r.json()["icr"] == 9.5


@pytest.mark.db
@pytest.mark.asyncio
async def test_odpoved_put_profile_beze_zmeny_tvaru_2026_10_23(client, auth_headers):
    r = await client.put("/api/v1/profile", json={"icr": 10}, headers=auth_headers)
    from routers.profile import ProfileResponse

    assert set(r.json()) == set(ProfileResponse.model_fields)  # žádné pole navíc


@pytest.mark.db
@pytest.mark.asyncio
async def test_backfill_0104_poctive_valid_from_2026_10_23(db, test_user):
    """Backfill SQL migrace nad dvěma profily: nezměněný ⇒ valid_from=created_at,
    změněný ⇒ NULL + důvod + known_valid_since."""
    from sqlalchemy import select, text

    spec = importlib.util.spec_from_file_location(
        "m0104", BACKEND / "migrations" / "versions" / "0104_historie_parametru.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    await db.execute(text(
        "INSERT INTO user_profiles (user_id, icr, created_at, updated_at) "
        "VALUES (:u, 10, :t, :t2)"), {"u": test_user.id, "t": t0, "t2": t0 + timedelta(days=3)})
    await db.execute(text("DELETE FROM user_profile_history WHERE user_id = :u"),
                     {"u": test_user.id})

    conn = await db.connection()

    def _run(sync_conn):
        # Tabulka už existuje (create_all) ⇒ upgrade() jen backfilluje přes `op.get_bind()`.
        m.op = type("op", (), {"get_bind": staticmethod(lambda: sync_conn)})
        m.upgrade()

    await conn.run_sync(_run)
    r = (await db.execute(select(H.UserProfileHistory).where(
        H.UserProfileHistory.user_id == test_user.id,
        H.UserProfileHistory.field == "icr"))).scalar_one()
    assert r.change_kind == "stav_pri_zavedeni" and r.valid_from is None
    assert r.reason == "historie_pred_0104_nezaznamenana"
    assert r.known_valid_since == t0 + timedelta(days=3)
