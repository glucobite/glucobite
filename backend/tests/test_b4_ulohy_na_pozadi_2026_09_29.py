"""B4 (29. 9. 2026): brána G5 zamrzla — úloha na pozadí přežila svůj test.

Co se stalo (docs/audit-realizace-2026-09-25/vlny/zaznamy/B4-BRANA-VISENI.md)
---------------------------------------------------------------------------
Celá sada v JEDNOM procesu: `test_sync.py::test_sync_push_all_entities`
(sync push jídla) naplánoval na pozadí `invalidate_after_meal_change` ⇒ K1
pracovník `_recalc_isf` ⇒ `calculate_isf_from_corrections` ve VLASTNÍ session.
Test skončil, pytest-asyncio smyčku jen zavřel (úlohy ⛔ nezruší) ⇒ úloha
zamrzla uprostřed transakce a její spojení zůstalo „idle in transaction"
s AccessShare zámkem na `user_profiles`. O ~200 souborů dál
`test_v2c_opravy_2026_09_26.py::test_l4_chyba_cteni_priority_neshodi_prepocet`
dělá `ALTER TABLE user_profiles …` (ACCESS EXCLUSIVE) ⇒ čekal navždy.

Oprava: autouse fixtura `tests/conftest.py::_ulohy_na_pozadi_nepreziji_test`
(po každém testu zruší úlohy jeho smyčky). Tady se to hlídá:

* B4-1 + B4-2 (POŘADÍ V SOUBORU JE ZÁMĚR): první test schválně nechá běžet
  úlohu, která drží transakci se zámkem na `user_profiles`; druhý pak na
  `user_profiles` dělá DDL s `lock_timeout` ⇒ bez fixtury ⛔ spadne na
  LockNotAvailable (místo aby visel 300 s), s fixturou projde.
* B4-3: K1 pracovník během čekání na obsazený zámek ⛔ nedrží spojení ani
  transakci (jinak by blokoval DDL/migrace a vyčerpával pool i v provozu).
  B4-3 od 31. 10. hlídá jen transakce, které přibudou během čekání (cizí
  zbytek = varování, K-R5B-1).
* B4-4: `shutdown_background_tasks` je omezený i ve fázi úklidu zrušených.
"""
import asyncio
import warnings
from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from services import isf_service
from services import recalc_invalidation as ri

#: RUN5-B4-3: spojení v otevřené transakci v testovací DB (kromě vlastního).
_SQL_V_TRANSAKCI = (
    "SELECT pid, coalesce(application_name, ''), "
    "round(extract(epoch FROM now() - state_change)::numeric, 1), "
    "left(regexp_replace(coalesce(query, ''), '\\s+', ' ', 'g'), 120) "
    "FROM pg_stat_activity "
    "WHERE datname = current_database() AND pid <> pg_backend_pid() "
    "AND state LIKE 'idle in transaction%'"
)

# Stav sdílený mezi B4-1 a B4-2 (pořadí v souboru = pořadí běhu).
_STAV: dict = {}


async def _v_transakci(db) -> list:
    """Spojení „idle in transaction" TEĎ (kromě vlastního).

    🪤 K-R5B-1 (3. 11. 2026): PostgreSQL drží obsah ``pg_stat_activity`` po
    PRVNÍM čtení v transakci až do jejího konce (snímek stavu backendů).
    Fixture ``db`` je jedna dlouhá transakce ⇒ druhé čtení v témže testu
    vrátilo TENTÝŽ snímek jako první a srovnání „před / během čekání" (B4-3,
    K-R5B-2) ⛔ nemohlo nic najít. ``pg_stat_clear_snapshot()`` snímek zahodí.
    """
    await db.execute(text("SELECT pg_stat_clear_snapshot()"))
    return (await db.execute(text(_SQL_V_TRANSAKCI))).all()


def _zamky_user_profiles_sql() -> str:
    return (
        "SELECT count(*) FROM pg_locks l "
        "WHERE l.relation = 'user_profiles'::regclass "
        "AND l.pid <> pg_backend_pid() AND l.granted"
    )


@pytest.mark.asyncio
async def test_b4_1_uloha_na_pozadi_drzi_transakci_se_zamkem(db, fresh_engine_pool):
    """Úloha na pozadí (`fire_and_forget`, vlastní session aplikačního
    enginu — přesně jako přepočty) přečte `user_profiles` a pak „pracuje"
    dál ⇒ drží transakci se zámkem. Test ji ⛔ schválně nedočká."""
    import database
    from utils.tasks import fire_and_forget

    drzi = asyncio.Event()

    async def _prepocet_ktery_nedobehne():
        async with database.AsyncSessionLocal() as s:
            await s.execute(text("SELECT count(*) FROM user_profiles"))
            drzi.set()
            await asyncio.Event().wait()  # „dlouhý přepočet" — nikdy nedoběhne

    asyncio.create_task(fire_and_forget(_prepocet_ktery_nedobehne(), "b4_test"))
    await asyncio.wait_for(drzi.wait(), 10)
    zamku = (await db.execute(text(_zamky_user_profiles_sql()))).scalar()
    assert zamku >= 1, "předpoklad: úloha drží zámek na user_profiles"
    _STAV["b4_1_probehl"] = True


@pytest.mark.asyncio
async def test_b4_2_ddl_po_testu_s_ulohou_na_pozadi_neceka(db):
    """⭐ Po B4-1 už ⛔ nikdo nedrží zámek na `user_profiles` a DDL projde.
    `lock_timeout` ⇒ při regresi test SPADNE za 3 s (⛔ nevisí jako brána)."""
    zamku = (await db.execute(text(_zamky_user_profiles_sql()))).scalar()
    assert zamku == 0, (
        "úloha na pozadí z předchozího testu pořád drží zámek na user_profiles "
        "— conftest ji po testu nezrušil (B4)"
    )
    await db.execute(text("SET LOCAL lock_timeout = '3s'"))
    # DDL je v PostgreSQL transakční ⇒ fixture `db` ho na konci vrátí.
    await db.execute(text(
        "ALTER TABLE user_profiles RENAME COLUMN data_source_preferences "
        "TO dsp_b4_docasne"))
    await db.execute(text(
        "ALTER TABLE user_profiles RENAME COLUMN dsp_b4_docasne "
        "TO data_source_preferences"))
    nevisi = (await db.execute(text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND pid <> pg_backend_pid() "
        "AND state LIKE 'idle in transaction%'"))).scalar()
    assert nevisi == 0, "žádné spojení nesmí zůstat viset v rozdělané transakci"
    # Ochrana proti tichému přeskočení: B4-2 má smysl jen po B4-1.
    assert _STAV.get("b4_1_probehl"), "B4-2 musí běžet po B4-1 (pořadí v souboru)"


@pytest.mark.asyncio
@pytest.mark.parametrize("krok_s", [
    0.05,
    # ⭐ RUN5-P6 (RUN8 A12, 5. 11. 2026): „pomalý stroj" — krok čekání delší
    # než dřívější pevné okno 0,4 s (tak se test choval při zátěži celé sady).
    pytest.param(0.5, id="pomaly_stroj_2026_11_05"),
])
async def test_b4_3_k1_pracovnik_pri_cekani_na_zamek_nedrzi_spojeni(
    db, fresh_engine_pool, monkeypatch, krok_s
):
    """⭐ Zámek ISF drží jiný běh ⇒ K1 pracovník čeká (`ZAMEK_KROK_S`). Během
    každého čekání nesmí mít z poolu půjčené ŽÁDNÉ spojení (⇒ ani otevřenou
    transakci) — jinak by v provozu až 600 s blokoval DDL / migrace a bral
    místo v poolu. Po uvolnění zámku přepočet proběhne (právě jednou)."""
    import database
    from utils.db_locks import LOCK_CLASS_ISF_RECALC

    uid = 924_401
    volano = []
    pujcenych_pri_cekani = []
    # ⭐ RUN5-P6 (RUN8 A12, 5. 11. 2026): ⛔ pevné okno 0,4 s. Test čeká na
    # STAV (pracovník je aspoň podruhé v čekání) a transakce měří PŘÍMO v té
    # chvíli — dřív se měřilo „někdy po 0,4 s", při zátěži celé sady třeba
    # zrovna uprostřed pokusu o zámek nebo ještě před druhým čekáním.
    druhe_cekani = asyncio.Event()
    transakce_pri_cekani: list = []
    pred_pid: set = set()

    async def _calc(db=None, user_id=None, from_time=None, to_time=None):
        volano.append(user_id)
        return 0

    class _AsyncioSeSondou:
        """`asyncio` pro modul `recalc_invalidation` — `sleep` si zapíše,
        kolik spojení aplikačního enginu je právě půjčených."""

        def __getattr__(self, jmeno):
            return getattr(asyncio, jmeno)

        async def sleep(self, s):
            pujcenych_pri_cekani.append(database.engine.pool.checkedout())
            if len(pujcenych_pri_cekani) == 2:
                # pracovník právě čeká (mezi pokusy) ⇒ teď se změří transakce;
                # hlavní korutina mezitím jen čeká na událost (⛔ `db` nesdílí)
                transakce_pri_cekani.extend(
                    tuple(r) for r in await _v_transakci(db) if r[0] not in pred_pid)
                druhe_cekani.set()
            await asyncio.sleep(s)

    monkeypatch.setattr(isf_service, "calculate_isf_from_corrections", _calc)
    monkeypatch.setattr(ri, "ZAMEK_KROK_S", krok_s, raising=False)
    monkeypatch.setattr(ri, "asyncio", _AsyncioSeSondou())

    # Zámek drží „jiný běh" — spojení testovacího enginu (⛔ ne z poolu aplikace).
    await db.execute(text(
        "SELECT pg_advisory_lock(CAST(:c AS INTEGER), CAST(:u AS INTEGER))"),
        {"c": LOCK_CLASS_ISF_RECALC, "u": uid})
    try:
        # RUN5-B4-3 (A3 run5): cizí „idle in transaction" z dřívějšího testu
        # ⛔ není pracovník K1 ⇒ zapamatovat (varování s diagnostikou), hlídat
        # jen spojení, která v transakci PŘIBUDOU během čekání pracovníka.
        pred = await _v_transakci(db)
        pred_pid.update(r[0] for r in pred)
        if pred:
            warnings.warn(
                f"B4-3: cizí 'idle in transaction' už PŘED startem pracovníka "
                f"(ne K1; pid, aplikace, s od změny, dotaz): {[tuple(r) for r in pred]}",
                RuntimeWarning, stacklevel=1)
        task = asyncio.create_task(ri._recalc_isf(uid))
        try:
            await asyncio.wait_for(druhe_cekani.wait(), timeout=max(10.0, 20 * krok_s))
        except asyncio.TimeoutError:
            raise AssertionError(
                f"pracovník má na zámek čekat (čekání: {len(pujcenych_pri_cekani)}, "
                f"úloha skončila: {task.done()})") from None
        assert volano == [], "dokud zámek drží jiný běh, nepočítá se"
        assert len(pujcenych_pri_cekani) >= 2, "pracovník má na zámek čekat"
        assert set(pujcenych_pri_cekani) == {0}, (
            f"během čekání na zámek drží pracovník spojení: {pujcenych_pri_cekani}"
        )
        nove = transakce_pri_cekani
        assert nove == [], f"čekající pracovník nesmí držet otevřenou transakci: {nove}"
    finally:
        await db.execute(text(
            "SELECT pg_advisory_unlock(CAST(:c AS INTEGER), CAST(:u AS INTEGER))"),
            {"c": LOCK_CLASS_ISF_RECALC, "u": uid})
    assert await asyncio.wait_for(task, 10) == "done"
    assert volano == [uid]


@pytest.mark.asyncio
async def test_b4_4_shutdown_background_tasks_je_omezeny_i_pri_uklidu(monkeypatch):
    """⭐ Úloha, která zrušení spolkne a visí dál, ⛔ nesmí zaseknout vypínání
    (dřív `gather` bez limitu)."""
    from utils import tasks as ut

    pust = asyncio.Event()

    async def _tvrdohlava():
        while not pust.is_set():
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                continue  # schválně spolkne zrušení

    t = asyncio.create_task(ut.fire_and_forget(_tvrdohlava(), "b4_tvrdohlava"))
    await asyncio.sleep(0)
    zacatek = datetime.now(timezone.utc)
    zruseno = await asyncio.wait_for(
        ut.shutdown_background_tasks(timeout=0.1, cancel_timeout=0.2), 5)
    trvalo = (datetime.now(timezone.utc) - zacatek).total_seconds()
    assert zruseno == 1
    assert trvalo < 2, f"vypínání má být omezené, trvalo {trvalo:.1f} s"
    pust.set()
    t.cancel()
    await asyncio.wait({t}, timeout=1)


# ── K-R5B-1 (3. 11. 2026) ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_b4_5_sonda_vidi_transakci_vzniklou_po_prvnim_cteni_2026_11_03(db):
    """🪤 Sonda B4-3 musí vidět transakci, která vznikla AŽ po prvním čtení
    ``pg_stat_activity`` v téže transakci (dřív ⛔ neviděla — snímek)."""
    import database

    # První čtení BEZ zahození snímku (tak četl B4-3 do 3. 11.) ⇒ snímek je.
    pred = {r[0] for r in (await db.execute(text(_SQL_V_TRANSAKCI))).all()}
    async with database.engine.connect() as conn:
        tx = await conn.begin()
        await conn.execute(text("SELECT 1"))
        try:
            nove = [r for r in await _v_transakci(db) if r[0] not in pred]
            assert len(nove) == 1, (
                "sonda nevidí nově otevřenou transakci (snímek pg_stat_activity)")
        finally:
            await tx.rollback()
    await database.engine.dispose()


@pytest.mark.asyncio
async def test_b4_6_uloha_zalozena_pri_zruseni_drzi_transakci_2026_11_03(
    db, fresh_engine_pool
):
    """Úloha, která při ZRUŠENÍ (``except CancelledError``) založí další úlohu
    s vlastní session (např. ``fire_and_forget`` z obsluhy chyby). Druhá vlna
    v první vlně rušení conftestu nebyla ⇒ dřív přežila test (K-R5B-1)."""
    import database
    from utils.tasks import fire_and_forget

    drzi = asyncio.Event()
    rozjeto = asyncio.Event()

    async def _druha_vlna():
        async with database.AsyncSessionLocal() as s:
            await s.execute(text("SELECT count(*) FROM user_profiles"))
            drzi.set()
            await asyncio.Event().wait()

    async def _prvni_vlna():
        try:
            rozjeto.set()
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            asyncio.create_task(fire_and_forget(_druha_vlna(), "b4_6_druha"))
            # úklid „počká na zápis" ⇒ druhá vlna už drží transakci
            await asyncio.wait_for(drzi.wait(), 10)
            raise

    asyncio.create_task(fire_and_forget(_prvni_vlna(), "b4_6_prvni"))
    await asyncio.wait_for(rozjeto.wait(), 10)
    _STAV["b4_6_probehl"] = True


@pytest.mark.asyncio
async def test_b4_7_po_b4_6_nezustala_transakce_2026_11_03(db):
    """⭐ Po B4-6 nesmí v DB zůstat „idle in transaction" ani zámek na
    ``user_profiles`` (conftest ruší i úlohy založené během rušení)."""
    assert _STAV.get("b4_6_probehl"), "B4-7 musí běžet po B4-6 (pořadí v souboru)"
    zamku = (await db.execute(text(_zamky_user_profiles_sql()))).scalar()
    visi = await _v_transakci(db)
    assert zamku == 0 and visi == [], (
        f"úloha založená při zrušení přežila test: zámků {zamku}, {visi}")
