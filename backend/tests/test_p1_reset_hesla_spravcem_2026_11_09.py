"""P1 (RUN9, 9. 11. 2026) — obnova zapomenutého hesla správcem na serveru bez SMTP.

Modelová situace: vlastní server bez e-mailu, uživatel zapomněl heslo. „Zapomenuté heslo“
v appce nic nepošle (SMTP není) ⇒ dřív žádná cesta zpět. Teď správce na serveru spustí
``deploy/glucobite.py reset-heslo <email>`` (obal nad ``scripts/reset_heslo.py``), dostane
JEDNORÁZOVÝ kód s krátkou platností jen do terminálu a pošle uživateli odkaz; heslo si
uživatel nastaví sám přes existující ``POST /api/v1/auth/reset-password`` (síla hesla,
odhlášení všech zařízení).

Hlídá: kód v DB jen jako otisk, krátká platnost, starší kódy zneplatněné, audit bez kódu,
celý průchod přes existující endpoint (staré sezení zrušeno, nové heslo platí), neexistující
/ deaktivovaný účet ⇒ STOP bez kódu, prošlý kód ⇒ 400, výpis nese odkazy.
dnes spadne (modul neexistuje) → po opravě projde.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models.audit_log import AuditLog
from models.password_reset_token import PasswordResetToken
from models.refresh_token import RefreshToken
from models.user import User
from scripts import reset_heslo as rh
from utils.security import hash_password, hash_token, verify_password

NOVE_HESLO = "Zkusebna-Nove-Heslo-2026!"


async def _tokeny(db, user_id):
    return (await db.execute(
        select(PasswordResetToken).where(PasswordResetToken.user_id == user_id)
    )).scalars().all()


@pytest.mark.asyncio
async def test_vyda_kod_jen_jako_otisk_s_kratkou_platnosti_2026_11_09(db, test_user):
    ted = datetime.now(timezone.utc)
    v = await rh.vydej_kod(db, test_user.email, ted=ted)
    assert v.user_id == test_user.id and len(v.kod) >= 64
    assert v.plati_do == ted + timedelta(minutes=60)  # R3 (majitel 10. 11. 2026): výchozí 60 min
    tokeny = await _tokeny(db, test_user.id)
    assert len(tokeny) == 1
    assert tokeny[0].token == hash_token(v.kod) and tokeny[0].token != v.kod
    assert tokeny[0].used is False


@pytest.mark.asyncio
async def test_starsi_kody_zneplatni_a_audit_bez_kodu_2026_11_09(db, test_user):
    prvni = await rh.vydej_kod(db, test_user.email)
    druhy = await rh.vydej_kod(db, test_user.email.upper(), platnost_minut=15)  # velikost písmen nevadí
    assert druhy.zneplatneno_predchozich == 1
    stav = {t.token: t.used for t in await _tokeny(db, test_user.id)}
    assert stav[hash_token(prvni.kod)] is True
    assert stav[hash_token(druhy.kod)] is False
    audit = (await db.execute(
        select(AuditLog).where(AuditLog.action == rh.AKCE_AUDITU, AuditLog.user_id == test_user.id)
    )).scalars().all()
    assert len(audit) == 2
    for a in audit:
        assert prvni.kod not in repr(a.new_value) and druhy.kod not in repr(a.new_value)
        assert test_user.email not in repr(a.new_value)
    assert sorted(a.new_value["platnost_minut"] for a in audit) == [15, 60]


@pytest.mark.asyncio
async def test_cely_pruchod_pres_existujici_endpoint_2026_11_09(client, db, test_user):
    db.add(RefreshToken(user_id=test_user.id, token=hash_token("stare-sezeni-zkusebna"),
                        expires_at=datetime.now(timezone.utc) + timedelta(days=7)))
    await db.flush()
    v = await rh.vydej_kod(db, test_user.email)

    resp = await client.post("/api/v1/auth/reset-password", json={"token": v.kod, "new_password": NOVE_HESLO})
    assert resp.status_code == 200, resp.text
    await db.refresh(test_user)
    assert verify_password(NOVE_HESLO, test_user.hashed_password)
    rt = (await db.execute(select(RefreshToken).where(RefreshToken.user_id == test_user.id))).scalars().all()
    assert rt and all(t.is_revoked for t in rt), "staré sezení musí po změně hesla skončit"
    # jednorázový: podruhé neplatí
    znovu = await client.post("/api/v1/auth/reset-password", json={"token": v.kod, "new_password": NOVE_HESLO + "x"})
    assert znovu.status_code == 400


@pytest.mark.asyncio
async def test_prosly_kod_neplati_2026_11_09(client, db, test_user):
    v = await rh.vydej_kod(db, test_user.email, platnost_minut=5,
                           ted=datetime.now(timezone.utc) - timedelta(minutes=10))
    resp = await client.post("/api/v1/auth/reset-password", json={"token": v.kod, "new_password": NOVE_HESLO})
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_neexistujici_a_deaktivovany_ucet_bez_kodu_2026_11_09(db, test_user):
    with pytest.raises(rh.ResetHeslaChyba) as e:
        await rh.vydej_kod(db, "nikdo-takovy@example.org")
    assert e.value.kod == 2
    neaktivni = User(email="neaktivni@example.org", username="neaktivni-zkusebna",
                     hashed_password=hash_password("Zkusebna-Heslo-123!"), is_active=False)
    db.add(neaktivni)
    await db.flush()
    with pytest.raises(rh.ResetHeslaChyba) as e:
        await rh.vydej_kod(db, "neaktivni@example.org")
    assert e.value.kod == 3
    assert await _tokeny(db, neaktivni.id) == []


def test_r3_vychozi_platnost_60_minut_rozsah_beze_zmeny_2026_11_10():
    """R3 (majitel 10. 11. 2026 doslova „R3 - platnost 60 minut“): výchozí 60, rozsah 5–120 zůstává."""
    assert rh.PLATNOST_VYCHOZI_MIN == 60
    assert (rh.PLATNOST_MIN_MIN, rh.PLATNOST_MAX_MIN) == (5, 120)


@pytest.mark.parametrize("minuty", [0, 4, 121, 1440])
def test_platnost_mimo_rozsah_stop_2026_11_09(minuty):
    with pytest.raises(rh.ResetHeslaChyba) as e:
        rh.over_platnost(minuty)
    assert e.value.kod == 2
    assert rh.main(["x@example.org", "--platnost-minut", str(minuty)]) == 2


def test_vypis_pro_spravce_nese_odkazy_2026_11_09():
    v = rh.VydanyKod(user_id=1, email="u@example.org", kod="KOD-ZKUSEBNA",
                     plati_do=datetime(2026, 11, 9, 21, 30, tzinfo=timezone.utc), zneplatneno_predchozich=1)
    t = rh.text_pro_spravce(v, "https://server.example.org/")
    assert "https://server.example.org/reset-password?token=KOD-ZKUSEBNA" in t
    assert "glucobite://reset-password?token=KOD-ZKUSEBNA" in t
    assert "2026-11-09 21:30 UTC" in t and "JEDNOU" in t
    bez = rh.text_pro_spravce(v, "")
    assert "https://" not in bez and "glucobite://reset-password?token=KOD-ZKUSEBNA" in bez


@pytest.mark.asyncio
async def test_prikaz_vypise_kod_jen_do_terminalu_2026_11_09(committed_db, capsys, monkeypatch):
    """Integrace: skutečný vstup příkazu (vlastní spojení do DB, jako `docker compose exec`)."""
    from sqlalchemy import delete

    zachyceno = []

    class _Log:
        def info(self, udalost, **kw):
            zachyceno.append((udalost, kw))

        def __getattr__(self, _):
            return lambda *a, **kw: None

    monkeypatch.setattr("utils.logging.get_logger", lambda *_a, **_k: _Log())
    u = User(email="spravce-test-p1@example.org", username="p1-zkusebna",
             hashed_password=hash_password("Zkusebna-Heslo-123!"), is_active=True)
    committed_db.add(u)
    await committed_db.flush()
    uid = u.id
    await committed_db.commit()
    try:
        assert await rh._main_async("spravce-test-p1@example.org", 20) == 0
        out = capsys.readouterr().out
        token = (await committed_db.execute(
            select(PasswordResetToken).where(PasswordResetToken.user_id == uid))).scalars().one()
        kod = out.split("glucobite://reset-password?token=")[1].split()[0]
        assert hash_token(kod) == token.token
        assert "Plati do:" in out
        # log: jen kdo a na jak dlouho, ⛔ kód ani celý e-mail
        vydano = [kw for ud, kw in zachyceno if ud == "password_reset.admin_code_issued"]
        assert len(vydano) == 1 and vydano[0]["user_id"] == uid
        assert kod not in repr(zachyceno) and "spravce-test-p1@" not in repr(zachyceno)
        assert await rh._main_async("nikdo-p1@example.org", 20) == 2
        assert "STOP:" in capsys.readouterr().out
    finally:
        await committed_db.rollback()
        await committed_db.execute(delete(AuditLog).where(AuditLog.user_id == uid))
        await committed_db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == uid))
        await committed_db.execute(delete(User).where(User.id == uid))
        await committed_db.commit()
