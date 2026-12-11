"""⭐ B8-DIAG (vlna B8, nález 4 / SO29-NEW-02) — odjmenování serverových
diagnostických řádků při odvolání souhlasu ``analytics_diagnostics``.

Dnes (do 1. 10. 2026):
  (a) ``unlink_server_rows_for_user`` nuloval jen ``user_id`` ⇒ ID uživatele
      zůstalo čitelné v ``idempotency_key`` (``srv:<otisk>:<kbelík>:u<ID>``)
      — VŽDY, u každého odjmenovaného řádku;
  (b) odvolat → znovu udělit → stejná chyba ve stejném 5min kbelíku →
      odvolat podruhé ⇒ kolize na parciálním unikátním indexu
      ``uq_app_error_log_system_idem`` ⇒ CELÝ UPDATE spadl (neodjmenovalo se
      nic) a ``DELETE /api/v1/app-errors`` vracel 500 + rollback i smazání
      mobilních řádků.

Po opravě: klíč odjmenovaného řádku = ``anon:<id řádku>`` (jedinečný, bez ID
uživatele), route ``DELETE /app-errors`` má odjmenování ve vlastním SAVEPOINTu.

Kontrolní SQL majitele 1. 10.: ``i_id_v_klici = 0``,
``ii_jmenovka_bez_souhlasu = 0`` ⇒ jednorázový úklidový skript (O-B8-4 A) se
NEDĚLÁ (T6 z plánu odpadá).

⚠️ Potřebuje skutečnou PostgreSQL (parciální index) — sandbox:
``GB_PGDATA=/tmp/pg_b8 bash scripts/dev-sandbox-postgres.sh tests/<tento soubor>``.
Vychází z ``test_ov4_unlink_pg.py`` (příloha OVERENI-AUDIT-2026-10-01.md),
ale přes fixtury conftestu (``db``, ``client``, ``test_user``).
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text

import routers.app_errors as app_errors_router
import utils.logging_telemetry as tel
from models.app_error_log import AppErrorLog
from repositories.app_error_log_repo import AppErrorLogRepository
from services.diagnostics_purge import purge_diagnostics_for_user

pytestmark = pytest.mark.db

T = datetime(2026, 10, 1, 10, 2, 0, tzinfo=timezone.utc)


def _item(uid: int, *, code: str = "E_TEST", endpoint: str = "/api/v1/test") -> dict:
    return {
        "key": (tel.SOURCE_SERVER_EXCEPTION, "error", "exception", code, 500,
                endpoint, "routers.test"),
        "user_id": uid, "count": 1, "first_at": T, "detail": None,
        "http_method": "GET",
    }


async def _flush_se_souhlasem(db, uid: int, **kw) -> str:
    """Serverová chyba uživatele SE souhlasem → řádek s jmenovkou. Vrací klíč."""
    rows = tel.build_rows([_item(uid, **kw)], now=T, consented_users={uid})
    assert rows[0]["user_id"] == uid
    await AppErrorLogRepository(db).upsert_system_rows(rows)
    await db.commit()
    return rows[0]["idempotency_key"]


async def _mobilni_radek(db, uid: int, klic: str = "mob-1") -> None:
    db.add(AppErrorLog(
        user_id=uid, occurred_at=T, source="http", severity="error",
        error_kind="DioException", app_version="1.21.0", platform="android",
        fingerprint="m" * 32, idempotency_key=klic,
    ))
    await db.commit()


async def _radky(db) -> list[tuple]:
    res = await db.execute(
        select(AppErrorLog.id, AppErrorLog.user_id, AppErrorLog.idempotency_key,
               AppErrorLog.occurrence_count, AppErrorLog.source,
               AppErrorLog.fingerprint)
        .order_by(AppErrorLog.id)
    )
    return [tuple(r) for r in res.all()]


async def test_t1_po_odvolani_klic_bez_id_uzivatele(db, test_user):
    """⭐ DNES SPADNE: klíč zůstane ``…:u<ID>``. Po opravě ``anon:<id řádku>``
    (⛔ ne ``anon:<user_id>``)."""
    uid = test_user.id
    klic = await _flush_se_souhlasem(db, uid)
    assert klic.endswith(f":u{uid}")  # předpoklad: jmenovka je v klíči

    await purge_diagnostics_for_user(db, uid)
    await db.commit()

    radky = await _radky(db)
    assert len(radky) == 1
    rid, ruid, rklic, _cnt, _src, _fp = radky[0]
    assert ruid is None
    assert rklic == f"anon:{rid}"
    assert f":u{uid}" not in rklic
    assert len(rklic) <= 64


async def test_t2_druhe_odvolani_ve_stejnem_kbeliku_odjmenuje_vse(db, test_user):
    """⭐ DNES SPADNE: zůstane řádek s ``user_id = uid`` (kolize zrušila celý
    UPDATE). Po opravě: žádný řádek s jmenovkou, oba anonymní existují,
    součet ``occurrence_count`` = 2."""
    uid = test_user.id
    await _flush_se_souhlasem(db, uid)
    await purge_diagnostics_for_user(db, uid)
    await db.commit()
    # znovu udělit → stejná chyba ve stejném kbelíku → odvolat podruhé
    await _flush_se_souhlasem(db, uid)
    await purge_diagnostics_for_user(db, uid)
    await db.commit()

    radky = await _radky(db)
    assert [r for r in radky if r[1] == uid] == []
    assert len(radky) == 2
    for rid, ruid, rklic, _c, _s, _f in radky:
        assert ruid is None and rklic == f"anon:{rid}"
    assert sum(r[3] for r in radky) == 2
    # dohled seskupuje podle fingerprintu — ten zůstal stejný
    assert len({r[5] for r in radky}) == 1


async def test_t3_delete_app_errors_po_kolizi_vraci_204(
    db, client, test_user, auth_headers,
):
    """⭐ DNES SPADNE (500 / UniqueViolation): odvolání → znovu udělení →
    stejná chyba ve stejném kbelíku → ``DELETE /api/v1/app-errors``.
    Po opravě 204, mobilní řádky smazané, serverové odjmenované."""
    uid = test_user.id
    await _flush_se_souhlasem(db, uid)
    await purge_diagnostics_for_user(db, uid)
    await db.commit()
    await _flush_se_souhlasem(db, uid)
    await _mobilni_radek(db, uid)

    resp = await client.delete("/api/v1/app-errors", headers=auth_headers)
    assert resp.status_code == 204, resp.text

    radky = await _radky(db)
    assert [r for r in radky if r[4] == "http"] == [], "mobilní řádky nezmizely"
    assert [r for r in radky if r[1] == uid] == []
    serverove = [r for r in radky if r[4] in tel.SERVER_SOURCES]
    assert len(serverove) == 2
    assert all(r[2] == f"anon:{r[0]}" for r in serverove)


class _SpionLogu:
    def __init__(self):
        self.varovani: list[tuple[str, dict]] = []

    def warning(self, udalost, **kw):
        self.varovani.append((udalost, kw))

    def error(self, *a, **k):
        return None

    def info(self, *a, **k):
        return None


async def test_t4_selhani_odjmenovani_v_route_nevrati_vymaz_ani_500(
    db, client, test_user, auth_headers, monkeypatch,
):
    """⭐ DNES SPADNE (500 + rollback mobilních řádků): odjmenování v route
    selže SKUTEČNOU chybou PostgreSQL (otrávená transakce). Po opravě:
    savepoint ⇒ 204, mobilní řádky smazané, varování
    ``diagnostics.purge_failed step=unlink_route`` v logu (⛔ ne potichu)."""
    uid = test_user.id
    await _mobilni_radek(db, uid)

    async def _unlink_spadne(self, user_id):
        # skutečná chyba DB uvnitř transakce (bez savepointu by otrávila
        # celou transakci a COMMIT by selhal)
        await self.db.execute(text("SELECT 1/0"))
        return 0

    spion = _SpionLogu()
    monkeypatch.setattr(app_errors_router, "logger", spion)
    monkeypatch.setattr(
        AppErrorLogRepository, "unlink_server_rows_for_user", _unlink_spadne,
    )

    resp = await client.delete("/api/v1/app-errors", headers=auth_headers)
    assert resp.status_code == 204, resp.text

    radky = await _radky(db)
    assert [r for r in radky if r[4] == "http"] == [], "výmaz mobilních řádků se vrátil"
    varovani = [kw for ev, kw in spion.varovani if ev == "diagnostics.purge_failed"]
    assert varovani and varovani[0]["step"] == "unlink_route"
    assert varovani[0]["user_id"] == uid
    assert varovani[0]["error"]  # typ chyby, ⛔ ne text s daty


async def test_t5_dva_fingerprinty_odjmenovane_oba(db, test_user):
    uid = test_user.id
    await _flush_se_souhlasem(db, uid, code="E_A", endpoint="/api/v1/a")
    await _flush_se_souhlasem(db, uid, code="E_B", endpoint="/api/v1/b")
    pred = await _radky(db)
    assert len({r[5] for r in pred}) == 2

    n = await AppErrorLogRepository(db).unlink_server_rows_for_user(uid)
    await db.commit()
    assert n == 2
    radky = await _radky(db)
    assert all(r[1] is None and r[2] == f"anon:{r[0]}" for r in radky)


async def test_kontrola_mobilni_radky_se_neodjmenovavaji_a_druhe_volani_je_noop(
    db, test_user,
):
    """Pozitivní kontrola: ``unlink`` se mobilních řádků nedotkne (ty maže
    ``delete_for_user``) a je idempotentní."""
    uid = test_user.id
    await _flush_se_souhlasem(db, uid)
    await _mobilni_radek(db, uid)
    repo = AppErrorLogRepository(db)
    assert await repo.unlink_server_rows_for_user(uid) == 1
    assert await repo.unlink_server_rows_for_user(uid) == 0
    await db.commit()
    radky = await _radky(db)
    mob = [r for r in radky if r[4] == "http"]
    assert mob and mob[0][1] == uid and mob[0][2] == "mob-1"


async def test_kontrola_anonymni_chyba_po_odjmenovani_se_dal_slevaji(db, test_user):
    """Pozitivní kontrola: po odjmenování (klíč ``anon:``) se nová anonymní
    chyba téhož kbelíku (bez souhlasu) zapíše a opakovaný flush ji SLÉVÁ
    (``occurrence_count`` se sčítá na klíči ``srv:…`` bez ``:u``)."""
    uid = test_user.id
    await _flush_se_souhlasem(db, uid)
    await purge_diagnostics_for_user(db, uid)
    await db.commit()

    repo = AppErrorLogRepository(db)
    for _ in range(2):
        rows = tel.build_rows([_item(uid)], now=T, consented_users=set())
        assert rows[0]["user_id"] is None
        assert not rows[0]["idempotency_key"].endswith(f":u{uid}")
        await repo.upsert_system_rows(rows)
        await db.commit()

    radky = await _radky(db)
    assert len(radky) == 2
    srv = [r for r in radky if r[2].startswith("srv:")]
    anon = [r for r in radky if r[2].startswith("anon:")]
    assert len(srv) == 1 and srv[0][3] == 2
    assert len(anon) == 1 and anon[0][3] == 1


def test_kontrola_klic_se_vejde_do_sloupce():
    """``anon:`` + PK (int4/int8) ≤ 25 znaků < 64 (délka sloupce)."""
    from repositories.app_error_log_repo import ANON_KEY_PREFIX

    assert ANON_KEY_PREFIX == "anon:" and not ANON_KEY_PREFIX.startswith("srv:")
    assert len(f"{ANON_KEY_PREFIX}{2**63 - 1}") <= 25
    assert AppErrorLog.__table__.c.idempotency_key.type.length == 64
