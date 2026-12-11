"""
Pytest fixtures for GlucoBite backend tests.

CRITICAL rules (see CONTRIBUTING.md):
- NEVER create users via /auth/register — always directly via DB
- All DB fixtures use rollback (not truncate) for isolation
- Tests run against a real PostgreSQL test DB (not SQLite — PG-specific constraints)
- Set TEST_DATABASE_URL env var to override DB (default: localhost glucobite_test);
  the DB NAME must be `glucobite_test` (the suite drops all tables) — otherwise
  the session stops before connecting (N4 / SO-NEW-06)
"""
import os
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# ── env overrides BEFORE any app imports ─────────────────────────────────────
_TEST_DB = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test",
)

# ── 🔴🔴 SADA SMÍ MAZAT JEN DATABÁZI `glucobite_test` (N4 / SO-NEW-06) ────────
# `setup_schema` níž (session, autouse) dělá nad DB z `TEST_DATABASE_URL`
# `pg_terminate_backend` všech spojení, `drop_all`, `create_all` a na konci
# znovu `drop_all`. Do 28. 9. 2026 se jméno DB nekontrolovalo ⇒ ruční
# `pytest` s omylem nastavenou (třeba zkopírovanou produkční) adresou by
# ⛔ SMAZAL OSTROU DATABÁZI. Brána (`docker/_brana-spolecne.sh`, TESTDB=
# glucobite_test) i CI to nedovolí — jen přímé spuštění.
# ⇒ Stejné pravidlo jako benchmark (OPS07, `scripts/bench_report_90d.py::
#   _proc_neni_testovaci_db`): rozhoduje JEN jméno DB v cestě URL, parametry
#   za `?` se odmítají celé (šlo by jimi DB přesměrovat).
# ⭐ Kontrola je PŘED `DATABASE_URL`, před importem app i před vytvořením
#    engine ⇒ nic se nepřipojí.
# ⛔ Žádný „únikový“ přepínač přes proměnnou prostředí — obešel by se stejnou
#    chybou, jakou má chytit. Sandbox (`scripts/dev-sandbox-postgres.sh`) si
#    proto `glucobite_test` zakládá sám.
# 🔁 Kopie logiky z bench_report_90d (⛔ bez importu scripts/ — conftest musí
#    zůstat soběstačný); shodu hlídá `tests/test_conftest_jen_test_db_2026_09_28.py`.
from urllib.parse import urlsplit  # noqa: E402

POVOLENE_TEST_DB = frozenset({"glucobite_test"})


def _proc_neni_testovaci_db(db_url: str) -> "str | None":
    """``None`` = URL míří na povolenou TESTOVACÍ DB; jinak důvod odmítnutí.

    ⛔ Důvod nikdy nenese celou URL (mohlo by v ní být heslo).
    """
    try:
        u = urlsplit(db_url)
    except ValueError:
        return "URL nejde přečíst"
    if not u.scheme.startswith("postgresql"):
        return f"čekám postgresql://…, dostal jsem {u.scheme or '(nic)'}://"
    if u.query or u.fragment:
        return "URL nesmí mít parametry za ? (mohly by přesměrovat DB)"
    jmeno = u.path.lstrip("/")
    if jmeno not in POVOLENE_TEST_DB:
        return (f"databáze {jmeno or '(prázdné jméno)'!r} není testovací "
                f"(povoleno jen: {', '.join(sorted(POVOLENE_TEST_DB))})")
    return None


_duvod_odmitnuti_db = _proc_neni_testovaci_db(_TEST_DB)
# ℹ️ pytest 8.1 výjimku z importu conftestu zabalí („ImportError while loading
#    conftest … Exit: ⛔ …“) a skončí kódem 4 ⛔ ne 2 — důležité je jen ≠ 0
#    a že se nic nepřipojilo ani nesmazalo.
if _duvod_odmitnuti_db is not None:
    pytest.exit(
        f"⛔ tests/conftest.py odmítá TEST_DATABASE_URL: {_duvod_odmitnuti_db}. "
        "Sada databázi MAŽE (drop_all) — smí jen na DB 'glucobite_test'. "
        "Oprav TEST_DATABASE_URL (v sandboxu: bash scripts/dev-sandbox-postgres.sh).",
        returncode=2,
    )

os.environ["DATABASE_URL"] = _TEST_DB
# ⛔ NATVRDO, ne `setdefault` (2026-09-21, backlog „conftest podepisuje testovací
# tokeny produkčním JWT_SECRET_KEY“). Uvnitř produkčního kontejneru (K2 brána)
# je JWT_SECRET_KEY v prostředí → `setdefault` ho nechal a testovací tokeny se
# podepisovaly PRODUKČNÍM tajemstvím. Neškodilo to (tokeny šly jen proti
# testovací app), ale sada nebyla hermetická — stejný důvod jako u ENVIRONMENT
# níže. Ověřuje `tests/test_conftest_hermeticky_jwt_2026_09_21.py`.
TEST_JWT_SECRET_KEY = "test-secret-key-glucobite-min32chars!!"
os.environ["JWT_SECRET_KEY"] = TEST_JWT_SECRET_KEY

# ── 🔴🔴 ODCHOZÍ POŠTA JE V TESTECH ODSTŘIŽENÁ ──────────────────────────────
# DOLOŽENO 21. 9. 2026 v 13:12: K2 brána (`docker/run-k2-gate.sh`) běží
# UVNITŘ produkčního kontejneru, kde je skutečné `.env`. `test_consent_
# acceptance.py` volá `/api/v1/crash-report` a nový odesílač (backend 1.23.0,
# `aiosmtplib`) si vzal SKUTEČNÉ `SMTP_*` z prostředí a poslal majiteli
# 4 e-maily s textem „Error: boom".
#
# ⭐⭐ Starý kód (`smtplib.SMTP("localhost", 25)`) tiše selhával, takže to
# ⛔ nikdo nepoznal. Oprava odesílání tím zároveň OTEVŘELA cestu, kterou
# testy uměly zneužít.
# ⭐ *Když rozsvítíš cestu, podívej se, KDO všechno po ní teď chodí.*
#
# ⛔ NATVRDO, ⛔ ne `setdefault` — ze stejného důvodu jako JWT výš.
for _promenna in ("SMTP_USER", "SMTP_PASSWORD", "SMTP_HOST", "CRASH_REPORT_EMAIL_TO"):
    os.environ[_promenna] = ""
# ── 🔴 DAROVÁNÍ DAT: v testech VÝCHOZÍ konfigurace, ⛔ ne serverová ─────────
# DOLOŽENO 12. 11. 2026: majitel 11. 11. zapnul darování v serverovém `.env`
# (`DONATION_ENABLED`, adresa schránky, příjemce). G5 běží UVNITŘ produkčního
# kontejneru ⇒ 7 testů „výchozí stav = vypnuto“ (F9 / F9S / RUN9) četlo
# skutečné hodnoty serveru a padlo; hůř — ostatní testy darování by mohly
# sahat na skutečnou schránku. ⇒ VŠECHNY `DONATION_*` z prostředí pryč
# (⛔ ne prázdný řetězec — `donation_enabled` je bool), platí výchozí hodnoty
# z `config.py`; testy, které chtějí zapnuto, si to nastaví samy (monkeypatch).
for _promenna in [k for k in os.environ if k.upper().startswith("DONATION_")]:
    del os.environ[_promenna]
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
# ⛔ NATVRDO, ne `setdefault` (2026-09-03). K2 brána se pouští UVNITŘ
# produkčního kontejneru (`docker/run-k2-gate.sh`), kde je v prostředí
# `ENVIRONMENT=production` — `setdefault` proto nic nenastavil a sada běžela
# v jiném režimu na serveru než na notebooku. Konkrétní následek: rate limiter
# se nevypnul (`middleware/rate_limit.py` se řídí právě touhle proměnnou),
# testy si samy vyčerpaly limit loginu a 12 z nich skončilo na 429 — což
# vypadalo jako závada backendu. ⭐ Testy musí být hermetické vůči prostředí.
os.environ["ENVIRONMENT"] = "test"
# 🗑️ 2026-09-17: zde byly INFLUXDB_URL="" a HA_URL="" — bránily testům
# zavolat skutečný Home Assistant / InfluxDB. Integrace smazány, viz
# docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md.
# D-02 at-rest šifrování je FAIL-CLOSED: bez klíče vyhodí `encrypt_json`
# FieldCryptoError. Bez tohohle řádku padal report snapshot (M320) i cache
# HTML reportu úplně všude, kde se testuje celá cesta reportu — a protože
# `_save_report_snapshot` chybu polkne do `degraded_sections` a udělá
# `db.rollback()`, projevilo se to až o pár řádků dál jako naprosto
# nesouvisející `sqlalchemy.exc.MissingGreenlet`. Hodina hledání pokaždé.
# ⛔ Testovací klíč, nikde jinde ho nepoužívat (generovaný Fernet klíč, který
# nikdy nešifroval nic skutečného).
os.environ.setdefault(
    "DATA_ENCRYPTION_KEY", "dGVzdC1vbmx5LWtleS1nbHVjb2JpdGUtMzJieXRlcyE=")
# Táž past u přihlašovacích údajů (Garmin/Dexcom). `tests/test_garmin.py` si
# klíč nastavuje SÁM — jenže až na svém řádku 19, tedy dávno POTÉ, co conftest
# naimportoval `main` → `config.settings` (singleton, čte env při vzniku).
# `settings.cred_encryption_key` proto zůstal prázdný a všech 7 garmin testů
# padalo na 500 „Garmin encryption key not configured". ⛔ Nebyla to chyba
# aplikace, byl to pořádek importů — a sedm natrvalo červených testů.
os.environ.setdefault(
    "CREDENTIALS_ENCRYPTION_KEY",
    "dGVzdC1vbmx5LWNyZWQta2V5LWdsdWNvYml0ZS0zMmI=")

# ── 🔴🔴 SOUBOROVÉ ÚLOŽIŠTĚ JE V TESTECH DOČASNÉ (SECOPS08, 2026-09-25) ─────
# Brána (`docker/run-k2-gate.sh`, `run-full-gate.sh`) běží UVNITŘ produkčního
# kontejneru. Výchozí `settings.upload_dir` je `/app/data/uploads` = bind-mount
# OSTRÝCH dat. Testy „smaž účet" (`hard_delete` → `_delete_user_files`) dělají
# `rmtree(<upload_dir>/<id>)` nad uživatelem z PRÁZDNÉ testovací DB (id 1, 2…)
# ⇒ ⛔ mohly smazat skutečné fotky a lékařské dokumenty člověka se stejným id.
# ⛔ NATVRDO, ⛔ ne `setdefault` — stejný důvod jako SMTP/JWT výš: v kontejneru
# může `UPLOAD_DIR` přijít z ostrého prostředí. Musí to být PŘED importem app
# (`config.settings` je singleton, čte env při vzniku).
# Hlídá `tests/test_upload_dir_izolace_2026_09_25.py`; brána navíc v kopii
# ověřuje, že tenhle blok existuje (`docker/_brana-spolecne.sh`).
import atexit  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

# V6-Z (PREDAT V5-15): uploads leží v PRIVÁTNÍM dočasném „datovém“ adresáři.
# Deník odvolání (`erasure_ledger.cesta_deniku()` = rodič `upload_dir`) tak
# testy nepřipisují do sdíleného `/tmp/erasure_ledger.jsonl`, ale do adresáře,
# který se na konci běhu smaže celý. ⛔ Řádek `os.environ["UPLOAD_DIR"] = …`
# níž zůstává doslovně (hlídá ho brána).
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="gb-test-data-")
TEST_UPLOAD_DIR = os.path.join(_TEST_DATA_DIR, "uploads")
os.makedirs(TEST_UPLOAD_DIR, exist_ok=True)
os.environ["UPLOAD_DIR"] = TEST_UPLOAD_DIR
atexit.register(shutil.rmtree, _TEST_DATA_DIR, ignore_errors=True)

# ── app imports (after env) ───────────────────────────────────────────────────
import database  # noqa: E402  (kvůli `fresh_engine_pool` — potřebujeme MODUL, ne kopii `engine`)
from database import get_db  # noqa: E402
from main import app  # noqa: E402
from models.base import Base  # noqa: E402
from models.meal import Meal  # noqa: E402
from models.meal_category import MealCategory  # noqa: E402
from models.user import User  # noqa: E402
from utils.security import hash_password  # noqa: E402
from config import settings as _settings  # noqa: E402

# ⛔ Tvrdý stop (SECOPS08 / KONTRA X2): kdyby cokoli výš cestu přebilo, sada
# se ⛔ vůbec nerozjede — lepší červená brána než smazané fotky.
assert not _settings.upload_dir.startswith("/app/data"), (
    f"SECOPS08: testy nesmí používat ostré UPLOAD_DIR ({_settings.upload_dir!r})"
)

# ── test engine ───────────────────────────────────────────────────────────────
# NullPool: žádné sdílení DB spojení mezi testy. pytest-asyncio dává každému testu
# vlastní event-loop; s výchozím poolem se recyklované asyncpg spojení naváže na
# starou smyčku → "got Future attached to a different loop". NullPool = čerstvé
# spojení na aktuální smyčce pro každý test/fixture (kanonický fix pro async testy).
_test_engine = create_async_engine(_TEST_DB, echo=False, poolclass=NullPool)
_TestSessionLocal = async_sessionmaker(_test_engine, expire_on_commit=False)


# ── schema lifecycle (session-scoped) ────────────────────────────────────────
@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_schema():
    """Create all tables once per test session; drop all on teardown."""
    async with _test_engine.begin() as conn:
        # Odpoj stray backendy z PŘEDCHOZÍHO (přerušeného) běhu — Ctrl+C v teardownu
        # může nechat idle-in-transaction spojení držící zámky → setup drop_all by
        # uvázl hned u 1. testu. Terminace = self-heal i po killnutém pytestu.
        await conn.exec_driver_sql(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    # Teardown: některé endpointy spouští fire_and_forget úlohy, které mohou nechat
    # idle-in-transaction spojení k test DB → DROP TABLE by se zablokoval (proces
    # visí po doběhnutí testů). Nejdřív odpojíme CIZÍ backendy (jen TEST DB, náš
    # spoj vyjmut přes pg_backend_pid), pak bezpečně dropneme.
    async with _test_engine.begin() as conn:
        await conn.exec_driver_sql(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
        await conn.run_sync(Base.metadata.drop_all)
    await _test_engine.dispose()


# ── rate limiter: hermeticky vypnutý pro celou sadu ──────────────────────────
@pytest.fixture(autouse=True)
def _rate_limit_isolated(request, monkeypatch):
    """⛔ ŽÁDNÝ TEST NESMÍ SPADNOUT KVŮLI JINÉMU TESTU (429).

    PROČ TOHLE VZNIKLO (K2 brána, 2026-09-03)
    -----------------------------------------
    Brána běžela na serveru a 12 testů ``test_sync_change_feed_v2_*`` skončilo
    na ``AssertionError: Login failed: {"error":"Too many requests …"}``.
    Nebyla to závada aplikace ani únik dat — sada se přes fixtury
    ``auth_headers``/``headers_b`` přihlašuje dvakrát na test, a limit loginu
    je 5 pokusů / minutu / IP. Testy si tedy **samy vyčerpaly rate limit** a
    tvářilo se to jako rozbitý backend. ⚠️ Přesně ten druh červené brány,
    kterou lidi začnou ignorovat.

    ``middleware.rate_limit`` se sice sám vypíná v ``ENVIRONMENT=test``, ale
    ta proměnná se v ``conftest`` nastavuje přes ``setdefault`` — na serveru
    (a v kontejneru) je v prostředí ``ENVIRONMENT=production``, takže se
    NEPOUŽIJE a limiter je ZAPNUTÝ. Spoléhat na ambientní proměnnou tedy
    znamená, že sada běží jinak na notebooku a jinak na serveru.

    ⛔ Limit se NEVYPÍNÁ v produkčním kódu — je to bezpečnostní prvek
    (brute-force login, párovací kód hodinek). Vypíná se JEN tady, v testech,
    a navíc dostane každý test **vlastní prázdný kbelík** (``monkeypatch``
    ho po testu vrátí zpátky), takže se pokusy nesčítají ani napříč soubory.

    ⭐ Test, který limiter SÁM TESTUJE, si ho vyžádá markerem::

        @pytest.mark.rate_limit_on
        def test_delete_is_rate_limited(...): ...

    Marker je nutný proto, že takový test dřív fungoval jen náhodou — když
    zrovna běžel v prostředí bez ``ENVIRONMENT=test``. Teď platí obojí
    deterministicky.
    """
    from middleware import rate_limit

    monkeypatch.setattr(
        rate_limit, "_ENABLED", "rate_limit_on" in request.keywords
    )
    # Vlastní kbelík na test → žádné sčítání pokusů mezi testy ani mezi běhy.
    monkeypatch.setattr(rate_limit, "_buckets", {})
    # ⭐ U7-1 (15. 10. 2026): totéž pro vlastní omezovač skenu OFF (12/min) —
    # celá sada běží v JEDNOM procesu (G5) a skeny z různých souborů by se
    # jinak sčítaly a 13. sken by dostal „limit" místo falešného OFF.
    from services import food_lookup_service

    monkeypatch.setattr(food_lookup_service, "_off_product_times", [])
    yield


# ── 🪤 pool aplikačního enginu vs. event loop na test ────────────────────────
@pytest_asyncio.fixture
async def fresh_engine_pool() -> AsyncGenerator[None, None]:
    """Zahodí spojení odložená v poolu **aplikačního** ``database.engine``.

    🪤 PROČ TOHLE EXISTUJE (a proč se to projevuje jen v sadě, ⛔ ne u testu
    samotného)

    Většina testů sahá na DB přes fixture ``db`` / ``client``, tedy přes
    ``_test_engine`` a dependency override. Ale **část kódu si session otevírá
    sama** a jde přímo na modulový ``database.engine``:

      * ``cleanup_tasks.*`` (schválně — musí vidět COMMITNUTÁ data),
      * ``GET /api/health/live`` (``main.liveness`` dělá ``engine.connect()``).

    ``database.engine`` má **pool**. pytest-asyncio v režimu ``auto`` ale dává
    každému testu **vlastní event loop** ⇒ spojení, které si v poolu odložil
    test A, si vypůjčí test B v jiné smyčce, a asyncpg zahlásí
    ``Task/Future/Lock … is bound to a different event loop``.
    Konkrétní následky v téhle sadě: ``test_cleanup.py`` (2 testy)
    a ``test_sync_meta_2026_07.py::test_api_health_liveness_still_works``
    (``/api/health/live`` vrátilo **503**). ⭐ Obojí **jen ve skupině** — samotné
    soubory procházely, což je přesně ten druh červené, co se svede na „to je
    prostě flaky".

    ⛔ NENÍ to obcházení chyby v aplikaci: v provozu žije backend v JEDNÉ
    smyčce po celou dobu běhu procesu, takže tenhle stav nemůže nastat.
    ⚠️ ``dispose()`` jen zavře odložená spojení — nová si engine vyrobí sám.
    """
    await database.engine.dispose()
    yield
    await database.engine.dispose()


# ── 🔴🔴 ÚLOHY NA POZADÍ NESMÍ PŘEŽÍT TEST (B4, 29. 9. 2026) ──────────────────
# DOLOŽENO 29. 9. 2026: brána G5 (backend 1.33.0, celá sada v JEDNOM procesu)
# ZAMRZLA na `test_v2c_opravy_2026_09_26.py::test_l4_chyba_cteni_priority_
# neshodi_prepocet` — jeho `ALTER TABLE user_profiles …` (ACCESS EXCLUSIVE)
# čekal navždy na spojení „idle in transaction", které drželo AccessShare na
# `user_profiles`. To spojení patřilo úloze na pozadí z ÚPLNĚ JINÉHO testu
# (`test_sync.py::test_sync_push_all_entities`: sync push jídla ⇒
# `fire_and_forget(invalidate_after_meal_change)` ⇒ K1 pracovník `_recalc_isf`
# ⇒ `isf_service.calculate_isf_from_corrections` uprostřed transakce).
#
# 🪤 PROČ: pytest-asyncio 0.23.5 dává každému testu vlastní smyčku a na konci
# ji jen ZAVŘE (`loop.close()`) — nedoběhnuté úlohy ⛔ nezruší. Úloha zamrzne
# uprostřed `async with AsyncSessionLocal()` ⇒ její transakce na serveru
# zůstane otevřená až do konce celé sady (`utils.tasks._background_tasks` ji
# navíc drží silnou referencí ⇒ ⛔ ani GC spojení nezavře). Po dávkách to
# ⛔ nebylo vidět — záleží, který test předtím v TÉMŽ procesu úlohu založil.
# ⭐ V provozu smyčka žije po celou dobu procesu (a při vypínání je
#    `shutdown_background_tasks`) ⇒ tohle je čistě artefakt testů — ale
#    v testech je to past na KAŽDÉ DDL / `drop_all` a únik spojení.
#
# ⇒ Po KAŽDÉM testu, který má smyčku (`event_loop`), se zbylé úlohy té smyčky
#   ZRUŠÍ (⛔ nečeká se, až doběhnou — po konci testu už nesmí nic zapisovat)
#   a počká se (omezeně) na jejich úklid (rollback + vrácení spojení), pak se
#   zavřou spojení odložená v poolu aplikačního enginu a vyčistí fronty
#   přepočtů (C21 IOB, K1 ISF/jídla) — stejně jako to dělají souborové
#   fixtury `_cisty_mutex` (C21) a `_bez_prepoctu_na_pozadi` (N1), jen pro
#   CELOU sadu. Hlídá `tests/test_b4_ulohy_na_pozadi_2026_09_29.py`.
# ⛔ Neřeší se to delším timeoutem ani skipem — test by jen visel déle.
import asyncio  # noqa: E402
import warnings  # noqa: E402

#: Jak dlouho (s) nejvýš čekat, než se zrušené úlohy uklidí (rollback/close).
ULOHY_NA_POZADI_UKLID_S = 5.0


def _popis_ulohy(t: "asyncio.Task") -> str:
    """Jméno úlohy pro hlášení — u `fire_and_forget` její `name`."""
    try:
        fr = t.get_coro().cr_frame
        jmeno = fr.f_locals.get("name") if fr is not None else None
    except Exception:  # noqa: BLE001 — jen popisek
        jmeno = None
    return str(jmeno or t.get_name())


async def _zrus_ulohy_na_pozadi(limit_s: float = ULOHY_NA_POZADI_UKLID_S) -> list:
    """Zruší všechny nedoběhnuté úlohy AKTUÁLNÍ smyčky (kromě sebe), počká
    nejvýš ``limit_s`` na jejich úklid a zavře spojení v poolu aplikačního
    enginu. Vrací popisy úloh, které se ani po zrušení neukončily.

    ⭐ K-R5B-1 (3. 11. 2026): rušení jde ve VLNÁCH. Zrušená úloha může při
    úklidu (``except`` / ``finally``, ``fire_and_forget`` z obsluhy chyby)
    založit NOVOU úlohu, která si otevře vlastní session — ta v první vlně
    nebyla, ⛔ nikdo ji nezrušil a po zavření smyčky zůstala „idle in
    transaction" (spojení půjčené z poolu ``dispose()`` nezavře). Opakuje se,
    dokud něco přibývá (nejvýš ``_VLN_RUSENI`` vln, celkem ``limit_s``)."""
    ja = asyncio.current_task()
    smycka = asyncio.get_running_loop()
    konec = smycka.time() + limit_s
    videne: set = set()
    bezi: set = set()
    for _vlna in range(_VLN_RUSENI):
        nove = [t for t in asyncio.all_tasks()
                if t is not ja and not t.done() and t not in videne]
        if not nove:
            break
        videne.update(nove)
        for t in nove:
            t.cancel()
        zbyva = max(0.0, konec - smycka.time())
        cekat = [t for t in videne if not t.done()]
        _hotove, bezi = await asyncio.wait(cekat, timeout=zbyva) if cekat else (set(), set())
        if bezi and smycka.time() >= konec:
            break
    visi = sorted(_popis_ulohy(t) for t in bezi if not t.done())
    # ⭐ RUN8 A18 / K6-6 (5. 11. 2026): půjčená spojení změřit PŘED
    # `dispose()` — ten pool vymění za nový ⇒ `checkedout()` po něm je vždy 0
    # a diagnostika K-R5B-1 by nikdy nic nenahlásila (falešný klid).
    global _PUJCENA_PRED_DISPOSE
    _PUJCENA_PRED_DISPOSE = _pujcena_spojeni_aplikace()
    await database.engine.dispose()
    return visi


#: RUN8 A18 / K6-6: počet půjčených spojení změřený v posledním úklidu
#: PŘED `engine.dispose()` (viz `_zrus_ulohy_na_pozadi`).
_PUJCENA_PRED_DISPOSE = 0


def pujcena_pred_dispose() -> int:
    """Kolik spojení aplikace bylo půjčených těsně před `dispose()`."""
    return _PUJCENA_PRED_DISPOSE


#: K-R5B-1: kolik vln rušení nejvýš (úloha zakládající úlohu při zrušení…).
_VLN_RUSENI = 5


def _pujcena_spojeni_aplikace() -> int:
    """Kolik spojení aplikačního enginu je po úklidu pořád PŮJČENÝCH z poolu
    (⇒ ``dispose()`` je nezavřel; na serveru visí jako „idle in transaction")."""
    try:
        return int(database.engine.pool.checkedout())
    except Exception:  # noqa: BLE001 — jen diagnostika
        return 0


def _vycisti_fronty_prepoctu() -> None:
    """In-memory fronty přepočtů (C21 IOB, K1 ISF/jídla) do výchozího stavu."""
    from services import recalc_invalidation as ri

    for jmeno in ("_running_recalculations", "_pending_recalculations",
                  "_pending_isf", "_isf_worker", "_pending_meals", "_meals_worker"):
        stav = getattr(ri, jmeno, None)
        if stav is not None:
            stav.clear()


@pytest.fixture(autouse=True)
def _ulohy_na_pozadi_nepreziji_test(request):
    """Po testu zruší úlohy na pozadí jeho smyčky (viz blok výš).

    Sync fixtura ⇒ čistě synchronním testům smyčku ⛔ nevnucuje. Smyčku
    (`event_loop`) si vyžádá JEN když ji test stejně má — a vyžádá si ji tady,
    aby se tahle fixtura ukončila PŘED zavřením smyčky a PO úklidu `db` /
    `client` (ty se zakládají později ⇒ končí dřív)."""
    if "event_loop" not in request.fixturenames:
        yield
        return
    loop = request.getfixturevalue("event_loop")
    yield
    if loop.is_closed() or loop.is_running():
        return
    visi = loop.run_until_complete(_zrus_ulohy_na_pozadi())
    _vycisti_fronty_prepoctu()
    if visi:
        warnings.warn(
            f"B4: úlohy na pozadí se ani po zrušení do "
            f"{ULOHY_NA_POZADI_UKLID_S} s neukončily: {visi}",
            RuntimeWarning, stacklevel=1,
        )
    # ⭐ K-R5B-1 (3. 11. 2026): diagnostika — kterému testu po úklidu zůstalo
    # půjčené spojení aplikace (= kandidát na cizí „idle in transaction").
    # ⭐ RUN8 A18 / K6-6: číslo z měření PŘED `dispose()` (po něm vždy 0).
    pujcena = pujcena_pred_dispose()
    if pujcena:
        warnings.warn(
            f"K-R5B-1: po úklidu testu {request.node.nodeid} zůstalo "
            f"{pujcena} půjčených spojení aplikačního enginu",
            RuntimeWarning, stacklevel=1,
        )


# ── function-scoped DB with rollback ─────────────────────────────────────────
@pytest_asyncio.fixture
async def db(setup_schema) -> AsyncGenerator[AsyncSession, None]:
    """
    Each test gets a session nested in a SAVEPOINT.
    On teardown the savepoint is rolled back — no data leaks between tests.
    """
    conn = await _test_engine.connect()
    trans = await conn.begin()
    session = AsyncSession(bind=conn, expire_on_commit=False)
    # Nested transaction so each test can commit without committing to DB
    await conn.begin_nested()
    yield session
    await session.close()
    await trans.rollback()
    await conn.close()


# ── FastAPI test client ───────────────────────────────────────────────────────
@pytest_asyncio.fixture
async def client(db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient wired to the test DB via dependency override."""

    async def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://test"
    ) as ac:
        yield ac
    app.dependency_overrides.clear()


# ── test user ─────────────────────────────────────────────────────────────────
@pytest_asyncio.fixture
async def test_user(db: AsyncSession) -> User:
    """Admin test user — created directly in DB, NEVER via /auth/register."""
    user = User(
        email="test@glucobite.local",
        username="testuser",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
        is_admin=True,
    )
    db.add(user)
    await db.flush()
    # ⭐ B7 (2. 10. 2026): testovací uživatel = jako KAŽDÝ stávající uživatel po
    # migraci 0101 — má v `user_iob_settings` dnešní parametry aktivního
    # inzulinu (source='migrace'). Bez řádků by dostal šablonu v1 (Loop, A7) a
    # DB testy počítané s dnešním modelem IOB by měřily něco jiného.
    from models.iob_parametry import UserIobSetting
    from services.iob_parametry import MIGRACE_POZNAMKA, PARAMETRY_PRED_B7

    for _subtyp, _p in PARAMETRY_PRED_B7.items():
        db.add(UserIobSetting(
            user_id=user.id, insulin_subtype=_subtyp,
            dia_min=_p["dia"], peak_min=_p["peak"],
            source="migrace", note=MIGRACE_POZNAMKA,
        ))
    await db.flush()
    return user


# ── auth headers ─────────────────────────────────────────────────────────────
@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient, test_user: User) -> dict:
    """Login and return Bearer Authorization headers."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "test@glucobite.local", "password": "TestPassword123!"},
    )
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ── test category ─────────────────────────────────────────────────────────────
@pytest_asyncio.fixture
async def test_category(db: AsyncSession, test_user: User) -> MealCategory:
    cat = MealCategory(
        user_id=test_user.id,
        name="Testovací",
        name_normalized="testovaci",
        color="#c2410c",
        icon="🧪",
        sort_order=99,
        is_active=True,
    )
    db.add(cat)
    await db.flush()
    return cat


# ── committed session (cleanup tests) ────────────────────────────────────────
@pytest_asyncio.fixture
async def committed_db(setup_schema) -> AsyncGenerator[AsyncSession, None]:
    """
    Session that does real commits (NOT savepoint-based).
    Used ONLY for cleanup tests where the cleanup function opens its own
    DB connection and therefore cannot see savepoint-level data.
    Cleans up all data created during the test on teardown.
    """
    async with _TestSessionLocal() as session:
        yield session
        # Roll back any uncommitted changes; committed rows stay until next fixture
        await session.rollback()


# ── test meal ─────────────────────────────────────────────────────────────────
@pytest_asyncio.fixture
async def test_meal(
    db: AsyncSession, test_user: User, test_category: MealCategory
) -> Meal:
    meal = Meal(
        user_id=test_user.id,
        category_id=test_category.id,
        category_snapshot=test_category.name,
        key="test_pizza",
        name="Testovací Pizza",
        name_normalized="testovaci pizza",
        default_portion_unit="porce",
        default_portion_value=1.0,
        is_favorite=False,
        is_active=True,
    )
    db.add(meal)
    await db.flush()
    return meal
