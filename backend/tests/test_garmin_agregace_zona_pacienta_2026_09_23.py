"""🗣️ ROZHODNUTÍ MAJITELE 22. 9. 2026: „zóna pacienta na VŠE" — denní agregace Garminu.

`services/garmin_service.aggregate_realtime_to_daily` měla 5× natvrdo
`timezone('Europe/Prague', …)` v SQL a sesterský cleanup
(`cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL`) šestou. Denní součty (kroky,
stres, body battery, respirace, SpO₂…) se tak lámaly podle pražské půlnoci,
i když pacient bydlel jinde.

Od 23. 9. se den láme v zóně PACIENTA (`user_profiles.timezone`) — ⭐ TÝMŽ
mechanismem jako noční okno dohledu a report
(`patient_ops_service.resolve_patient_zones` → `utils.time_utils.safe_zoneinfo`).
⭐⭐ FAIL-SAFE: profil bez zóny / s nesmyslem ⇒ Praha ⇒ SQL i parametry
bit-identické s dosavadním chováním.

Ke každému testu je napsáno, CO by se rozbilo, kdyby zmizel.

⛔ Žádná DB — falešná session zaznamená SQL a parametry. Skutečné lámání dne
nad PostgreSQL (včetně DST) je v sesterském souboru
``test_garmin_agregace_zona_pacienta_db_2026_09_23.py``.

Spuštění bez DB:
    python -m pytest tests/test_garmin_agregace_zona_pacienta_2026_09_23.py -q --noconftest
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

import cleanup_tasks  # noqa: E402
from services import garmin_service as gs  # noqa: E402
from services.patient_ops_service import (  # noqa: E402
    TZ_SOURCE_FALLBACK,
    TZ_SOURCE_PATIENT,
)

PRAGUE = "Europe/Prague"
NEW_YORK = "America/New_York"

#: Původní literál, který v SQL byl do 22. 9. 2026 — dnes se sem smí dostat
#: JEN přes parametr `:tz`.
OLD_LITERAL = "timezone('Europe/Prague', timestamp)"


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


# ── falešná session ──────────────────────────────────────────────────────────

class _Result:
    def __init__(self, value=None, rows=(), rowcount=0):
        self._value = value
        self._rows = list(rows)
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._value

    def one(self):
        return self._value

    def all(self):
        return self._rows


class _FakeDb:
    """Zaznamená každé SQL + parametry. `profiles` = {user_id: timezone}
    (uživatel, který v mapě není, nemá řádek v `user_profiles`).
    `profile_query_fails=True` = dotaz na profily spadne (výpadek)."""

    def __init__(self, profiles=None, *, profile_query_fails=False,
                 changed=(None, None), watermark=None,
                 cleanup_users=(), delete_rowcount=1):
        self.profiles = dict(profiles or {})
        self.profile_query_fails = profile_query_fails
        self.changed = changed
        self.watermark = watermark
        self.cleanup_users = list(cleanup_users)
        self.delete_rowcount = delete_rowcount
        self.statements: list[tuple[str, dict]] = []
        self.committed = False

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.statements.append((sql, dict(params or {})))
        if "user_profiles" in sql and "timezone" in sql:
            if self.profile_query_fails:
                raise RuntimeError("DB výpadek (simulace)")
            return _Result(rows=[(uid, tz) for uid, tz in self.profiles.items()])
        if "garmin_ciq_agg_state" in sql and "INSERT" in sql:
            return _Result(rowcount=1)
        if "aggregated_through" in sql and "SELECT" in sql:
            return _Result(self.watermark)
        if "SELECT MIN(d), MAX(d)" in sql:
            return _Result(self.changed)
        if "SELECT MAX(c) FROM" in sql:
            return _Result(datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc))
        if "INSERT INTO garmin_daily_data" in sql:
            return _Result(rowcount=2)
        if "SELECT DISTINCT user_id FROM garmin_realtime_readings" in sql:
            return _Result(rows=[(u,) for u in self.cleanup_users])
        if "DELETE FROM garmin_realtime_readings" in sql:
            return _Result(rowcount=self.delete_rowcount)
        return _Result()

    async def commit(self):
        self.committed = True

    # --- pro cleanup (`async with AsyncSessionLocal() as db`) ---
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _service(db):
    return gs.GarminService(db, Fernet.generate_key().decode())


def _run(coro):
    return asyncio.run(coro)


def _insert_stmt(db):
    return next((s, p) for s, p in db.statements if "INSERT INTO garmin_daily_data" in s)


# ── 1) pacient v jiné zóně ⇒ den se láme podle něj ──────────────────────────

def test_pacient_v_new_yorku_lame_den_podle_new_yorku():
    """Kdyby zmizel: pacient v New Yorku by měl kroky sečtené podle pražské
    půlnoci = jeho 18:00 — večerní procházka by mu spadla do zítřka."""
    db = _FakeDb(profiles={7: NEW_YORK})
    out = _run(_service(db).aggregate_realtime_to_daily(7))
    sql, params = _insert_stmt(db)
    assert params["tz"] == NEW_YORK
    assert out["tz"] == NEW_YORK and out["tz_source"] == TZ_SOURCE_PATIENT
    assert OLD_LITERAL not in sql, "zbyl natvrdo pražský literál"
    assert "Europe/Prague" not in sql


def test_vsech_pet_mist_v_sql_pouziva_zonu_pacienta():
    """Kdyby zmizel: jedno z pěti míst (změněné dny ×2, okno BETWEEN, GROUP BY
    zrcadlené tabulky, GROUP BY ciq_samples) by mohlo zůstat v Praze a
    agregace by mlčky míchala dva různé dny v jedné tabulce."""
    db = _FakeDb(
        profiles={7: NEW_YORK},
        watermark=datetime(2026, 9, 20, tzinfo=timezone.utc),
        changed=(date(2026, 9, 21), date(2026, 9, 22)),
    )
    _run(_service(db).aggregate_realtime_to_daily(7))
    joined = "\n".join(s for s, _ in db.statements)
    # 5 míst ve zdrojáku = 6 výskytů ve vykonaném SQL (okno BETWEEN se
    # vkládá do OBOU poddotazů).
    assert joined.count(gs.AGG_LOCAL_DAY_SQL) == 6, joined
    assert OLD_LITERAL not in joined
    # každý dotaz, který den láme, dostal i parametr :tz
    for s, p in db.statements:
        if gs.AGG_LOCAL_DAY_SQL in s:
            assert p.get("tz") == NEW_YORK, (s, p)


# ── 2) bez zóny ⇒ bit-identické s dneškem ───────────────────────────────────

def test_bez_zony_v_profilu_je_praha_jako_dolozeny_fallback():
    """Kdyby zmizel: dnešní (pražský) uživatel s NULL zónou by mohl dostat
    UTC nebo zónu serveru a všechny jeho denní součty by se posunuly."""
    db = _FakeDb(profiles={7: None})
    out = _run(_service(db).aggregate_realtime_to_daily(7))
    _, params = _insert_stmt(db)
    assert params["tz"] == PRAGUE
    assert out["tz"] == PRAGUE and out["tz_source"] == TZ_SOURCE_FALLBACK


def test_bez_radku_v_user_profiles_je_praha():
    """Kdyby zmizel: účet bez profilu (servisní, čerstvě založený) by mohl
    agregaci položit na KeyError místo Prahy."""
    db = _FakeDb(profiles={})
    out = _run(_service(db).aggregate_realtime_to_daily(7))
    _, params = _insert_stmt(db)
    assert params["tz"] == PRAGUE and out["tz_source"] == TZ_SOURCE_FALLBACK


def test_sql_s_prahou_je_bit_identicke_s_puvodnim_literalem():
    """Kdyby zmizel: „fail-safe Praha" by mohl být jiný výraz než dřív
    (např. AT TIME ZONE s jiným typem) a čísla by se tiše změnila.
    Dosazení parametru do nového SQL musí dát PŘESNĚ původní literál —
    `timezone(CAST('Europe/Prague' AS text), ts)` ≡ `timezone('Europe/Prague', ts)`
    (CAST textového literálu na text je v PostgreSQL identita)."""
    db = _FakeDb(profiles={7: None})
    _run(_service(db).aggregate_realtime_to_daily(7))
    sql, params = _insert_stmt(db)
    dosazeno = sql.replace(
        gs.AGG_LOCAL_DAY_SQL,
        f"(timezone('{params['tz']}', timestamp))::date",
    )
    assert dosazeno.count(f"({OLD_LITERAL})::date") == 2
    assert ":tz" not in dosazeno


def test_nesmyslna_zona_je_praha_a_rekne_se_to_do_logu(caplog):
    """Kdyby zmizel: nesmysl v profilu (`Mars/Olympus`) by buď shodil agregaci
    (ZoneInfo výjimka), nebo by se tiše počítal v Praze bez stopy v logu."""
    db = _FakeDb(profiles={7: "Mars/Olympus"})
    with caplog.at_level(logging.WARNING, logger="services.patient_ops_service"):
        out = _run(_service(db).aggregate_realtime_to_daily(7))
    _, params = _insert_stmt(db)
    assert params["tz"] == PRAGUE and out["tz_source"] == TZ_SOURCE_FALLBACK
    zaznam = [r for r in caplog.records if "Mars/Olympus" in r.getMessage()]
    assert zaznam, "fallback na Prahu se musí doložit do logu"
    assert "denní agregace Garminu" in zaznam[0].getMessage()
    assert "Europe/Prague" in zaznam[0].getMessage()


def test_vypadek_dotazu_na_profil_neshodi_agregaci():
    """Kdyby zmizel: chyba při čtení `user_profiles` by položila celý 6h
    scheduler wearables — kvůli ZÓNĚ, ne kvůli datům."""
    db = _FakeDb(profiles={7: NEW_YORK}, profile_query_fails=True)
    out = _run(_service(db).aggregate_realtime_to_daily(7))
    _, params = _insert_stmt(db)
    assert params["tz"] == PRAGUE and out["tz_source"] == TZ_SOURCE_FALLBACK


# ── 3) DST: předává se IANA zóna, ne pevný offset ───────────────────────────

def test_predava_se_iana_nazev_ne_pevny_offset():
    """Kdyby zmizel: někdo by mohl místo IANA názvu poslat offset
    (`+02:00`) spočítaný teď — a v zimě by se den lámal o hodinu vedle.
    `timezone('Europe/Prague', ts)` v PostgreSQL DST řeší samo; `timezone('+02:00', ts)` ne."""
    for zona in (PRAGUE, NEW_YORK, "Asia/Tokyo"):
        db = _FakeDb(profiles={7: zona})
        _run(_service(db).aggregate_realtime_to_daily(7))
        _, params = _insert_stmt(db)
        assert params["tz"] == zona
        assert ZoneInfo(params["tz"]).key == zona
        assert not params["tz"].startswith(("+", "-"))


def test_dst_zimni_a_letni_pulnoc_stejne_zony_daji_ruzne_utc_okamziky():
    """Kdyby zmizel: dokumentační pojistka, že ZoneInfo (co se předává) je
    DST-safe — pražská půlnoc 15. 1. je 23:00 UTC, 15. 7. je 22:00 UTC.
    Přesně to PostgreSQL udělá s `timezone('Europe/Prague', ts)`; s pevným
    offsetem by obě půlnoci padly na stejnou UTC hodinu."""
    tz = ZoneInfo(PRAGUE)
    zima = datetime(2026, 1, 15, 0, 0, tzinfo=tz).astimezone(timezone.utc)
    leto = datetime(2026, 7, 15, 0, 0, tzinfo=tz).astimezone(timezone.utc)
    assert zima.hour == 23 and leto.hour == 22


# ── 4) sesterský cleanup — svázaná dvojice ──────────────────────────────────

def test_cleanup_lame_den_znak_po_znaku_stejne_jako_agregace():
    """Kdyby zmizel: cleanup a agregace by mohly lámat den každý jinak —
    cleanup by pak smazal syrová data dne, který rollup ještě nespočítal
    (BACKLOG: „svázaná dvojice")."""
    ocekavany = gs.AGG_LOCAL_DAY_SQL.replace("timestamp", "r.timestamp")
    assert ocekavany in cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL
    assert "Europe/Prague" not in cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL
    assert ":uid" in cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL, "cleanup jede per uživatel"
    # a pořád platí fail-safe rollup-guard z AUD8-028
    assert "EXISTS" in cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL


def test_cleanup_pouzije_zonu_kazdeho_pacienta_a_prahu_pro_ostatni(monkeypatch):
    """Kdyby zmizel: cleanup by mohl mazat všem podle jedné zóny, i když
    agregace každému lámala den podle jeho vlastní."""
    db = _FakeDb(profiles={1: None, 2: NEW_YORK, 3: "Mars/Olympus"},
                 cleanup_users=[1, 2, 3, 4], delete_rowcount=5)
    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: db)
    count = _run(cleanup_tasks.cleanup_garmin_realtime_readings(days=30))
    assert count == 20  # 4 uživatelé × 5 řádků
    deletes = [p for s, p in db.statements if "DELETE FROM garmin_realtime_readings" in s]
    assert {p["uid"]: p["tz"] for p in deletes} == {
        1: PRAGUE,      # NULL v profilu
        2: NEW_YORK,    # zóna pacienta
        3: PRAGUE,      # nesmysl → doložený fallback
        4: PRAGUE,      # bez řádku v user_profiles
    }
    assert all(p["cutoff"].tzinfo is not None for p in deletes)
    assert db.committed


def test_cleanup_bez_kandidatu_nic_nemaze_a_nespadne(monkeypatch):
    """Kdyby zmizel: prázdný seznam uživatelů by mohl skončit na prázdném
    IN () v dotazu na profily."""
    db = _FakeDb(profiles={}, cleanup_users=[])
    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: db)
    assert _run(cleanup_tasks.cleanup_garmin_realtime_readings(days=30)) == 0
    assert not any("DELETE" in s for s, _ in db.statements)


def test_cleanup_vypnuty_kdyz_dny_nula(monkeypatch):
    """Beze změny proti AUD8-028: days=0 = vypnuto, do DB se nesahá."""
    db = _FakeDb()
    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: db)
    assert _run(cleanup_tasks.cleanup_garmin_realtime_readings(days=0)) == 0
    assert db.statements == []


# ── 5) strukturální stráž nad zdrojáky ──────────────────────────────────────

def test_v_garmin_service_ani_cleanup_uz_neni_prazsky_literal_v_sql():
    """Kdyby zmizel: někdo by při příští úpravě SQL literál vrátil."""
    import inspect

    src_gs = inspect.getsource(gs.GarminService.aggregate_realtime_to_daily)
    assert OLD_LITERAL not in src_gs
    assert "AGG_LOCAL_DAY_SQL" in src_gs
    src_cl = inspect.getsource(cleanup_tasks)
    assert OLD_LITERAL.replace("timestamp", "r.timestamp") not in src_cl


def test_agregace_bere_zonu_tymz_mechanismem_jako_dohled_a_report():
    """⛔ Žádný druhý mechanismus (BACKLOG 22. 9.: „dva seznamy téhož se
    vždycky rozejdou")."""
    import inspect

    src = inspect.getsource(gs.GarminService._resolve_agg_zone)
    assert "resolve_patient_zones" in src
    assert "ZoneInfo(" not in src and "pytz" not in src
