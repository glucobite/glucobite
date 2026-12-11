"""Serverová telemetrie chyb (app_error_log ze SERVERU, 0068) — regresní sada.

PROČ EXISTUJE
-------------
Telemetrie sbírala jen chyby z mobilu. Serverové chyby (včetně roky tichého
``report.section_degraded · nutrition · AttributeError``) končily v docker logu.
Teď se sbírají taky — a tím se otevřel nový, HORŠÍ kanál na únik PHI: serverovým
logem prolétá úplně všechno, co kdo do logu napsal (``bg=3.2``, jméno jídla
v hlášce, dávka ve ``ValueError``).

Tahle sada je gate:

  A  ŽÁDNÉ PHI — „nepřátelský" log plný glykémií/dávek/jídel/e-mailů projde tak,
     že v uloženém řádku po nich není stopa (a technický obsah přežije)
  B  VAZBA NA OSOBU JEN SE SOUHLASEM — bez souhlasu má řádek user_id NULL
     (default celé cesty; podmíněné přiřazení je sekce H)
  C  Co se chytá a co ne — error vždy, warning jen s příznakem chyby
  D  Slučování / idempotence — zacyklená chyba = jeden řádek s počtem
  E  FAIL-SAFE — zápis telemetrie NIKDY neshodí request ani scheduler
  F  Zdroj se nedá zfalšovat klientem (filtr „mobil vs. server" je důvěryhodný)
  G  Pozitivní detekce — dohled pozná mrtvý sběrač od klidného provozu
  H  PODMÍNĚNÉ ``user_id`` (2026-08) — se souhlasem jmenovka ANO, bez souhlasu
     NE, při nejistotě NE, a odvolání jmenovku sundá, aniž by chybu smazalo

Testy NEVYŽADUJÍ PostgreSQL (DB vrstva je mockovaná).

    cd backend && python -m pytest tests/test_server_error_telemetry_2026_08.py -q
"""
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.app_error_service import SOURCES, compute_fingerprint
from utils.log_redaction import LOG_CONTEXT_ALLOWLIST, redact_log_context
import utils.logging_telemetry as tel

_BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


@pytest.fixture(autouse=True)
def clean_collector():
    tel.collector.reset()
    yield
    tel.collector.reset()


def _capture_log(level: str, event_dict: dict, logger_name: str = "routers.demo"):
    """Projde přesně tou cestou, kterou v provozu jede structlog processor."""
    payload = {"logger": logger_name, **event_dict}
    return tel.telemetry_processor(None, level, payload)


def _rows():
    return tel.build_rows(tel.collector.drain())


# ═══════════════════════════════════════════════════════════════════════════
# A — ŽÁDNÉ PHI
# ═══════════════════════════════════════════════════════════════════════════

# Řetězce, které NESMÍ přežít cestu do DB. Každý je reálný tvar toho, co se
# v backendu do logu opravdu dostane.
#: Smyšlený JWT — jedna konstanta pro jehlu i pro `path` níž (tentýž řetězec).
_JWT_JEHLA = "eyJhbGciOiJIUzI1NiJ9.x.y"
PHI_NEEDLES = [
    "3.2",                       # glykémie mmol/L
    "4,5",                       # dávka inzulínu
    "Rizoto s kuřetem",          # název jídla
    "pacient-a@example.test",
    "ABC123456789",              # sériové číslo pera
    "900101/1234",               # rodné číslo
    "776123456",                 # telefon
    _JWT_JEHLA,                  # JWT (smysleny tvar)
]


def test_a_hostile_server_log_leaks_no_phi():
    """Log nacpaný PHI → v uloženém řádku po něm není stopa.

    KLINICKÝ/PRÁVNÍ VÝZNAM: tohle je celý slib „logujeme chyby, ne pacienta".
    Kontroluje se CELÝ serializovaný řádek, ne jedno pole — aby se PHI nemohlo
    schovat do error_kind, endpointu ani do kontextu.
    """
    _capture_log(
        "error",
        {
            "event": "dose.save_failed",
            "error_type": "ValueError",
            # klinické kwargy, které do telemetrie nepatří vůbec
            "user_id": 1,
            "bg": 3.2,
            "carbs": 45,
            "dose": "4,5",
            "meal_name": "Rizoto s kuřetem",
            "note": "cítím se blbě",
            "email": "pacient-a@example.test",
            "pen_serial": "ABC123456789",
            # technické kwargy, které naopak přežít MUSÍ
            "path": f"/api/v1/insulin/doses/8123?token={_JWT_JEHLA}",
            "method": "POST",
            "status_code": 500,
            "attempt": 2,
            "error": "Dávku 4,5 j. nelze uložit — sacharidy 45 g, glykémie 3.2 mmol/L",
            "exception": (
                "Traceback (most recent call last):\n"
                '  File "/app/services/insulin_service.py", line 120, in save\n'
                "ValueError: rc 900101/1234, tel 776123456"
            ),
        },
    )
    rows = _rows()
    assert len(rows) == 1
    row = rows[0]
    # `occurred_at`, `fingerprint` a `idempotency_key` (= "srv:<otisk>:<unix
    # čas>") jsou strojově generované řady číslic — krátká jehla („45", „3.2")
    # se v nich potká náhodou a neznamenala by nic.
    scanned = {
        k: v
        for k, v in row.items()
        if k not in ("occurred_at", "fingerprint", "idempotency_key")
    }
    blob = json.dumps(scanned, default=str, ensure_ascii=False)
    blob = re.sub(r"sn#[0-9a-f]+", "sn#<hash>", blob)
    for needle in PHI_NEEDLES:
        assert needle not in blob, f"PHI uniklo do serverového řádku: {needle!r}"
    # …a přitom TECHNICKÝ obsah, kvůli kterému to celé je, zůstal.
    assert "insulin_service.py" in blob
    assert row["endpoint"] == "/api/v1/insulin/doses/{id}"
    assert row["error_kind"] == "ValueError"
    assert row["http_status"] == 500


def test_a_context_allowlist_drops_clinical_keys_but_keeps_technical():
    """Strukturální pojistka: neznámý klíč se zahodí i s hodnotou.

    Redakce hodnot je až druhá obrana — kdyby stačila, jeden nový klinický
    název proměnné (který redakční regex nezná) by stačil k úniku.
    """
    context, dropped = redact_log_context(
        {
            "section": "nutrition",
            "attempt": 3,
            "glucose_trend": "falling",     # není na allowlistu → pryč
            "meal_portions": 2.5,           # není na allowlistu → pryč
            "poznamka": "bolelo to",        # není na allowlistu → pryč
        }
    )
    assert "section=nutrition" in context
    assert "attempt=3" in context
    assert "falling" not in context
    assert "bolelo" not in context
    assert dropped == 3


def test_a_dropped_keys_are_counted_not_named():
    """Vrací se POČET zahozených klíčů, ne jejich názvy — i název (`glucose`,
    `meal_name`) je informace o pacientovi."""
    context, dropped = redact_log_context({"glucose": 3.2, "meal_name": "rizoto"})
    assert dropped == 2
    assert context is None
    _capture_log("error", {"event": "x.failed", "glucose": 3.2, "meal_name": "rizoto"})
    row = _rows()[0]
    blob = json.dumps(row, default=str, ensure_ascii=False)
    assert "glucose" not in blob and "meal_name" not in blob
    assert "dropped_keys=2" in blob  # že se něco ořezalo, přiznáme


def test_a_nested_structures_never_reach_the_row():
    """Vnořený payload do kontextu nepatří — nejde rozumně zredagovat."""
    context, dropped = redact_log_context(
        {"detail": {"bg": 3.2, "carbs": 45}, "count": 1}
    )
    assert "3.2" not in (context or "")
    assert "count=1" in context
    assert dropped == 1


def test_a_user_id_is_never_on_the_allowlist():
    """`user_id` je TYPOVANÝ SLOUPEC (podmíněný souhlasem), ne kus volného textu.

    Do textového kontextu logu — a tedy do šifrovaného `detail` — se nesmí
    dostat ani po zavedení podmíněné jmenovky (sekce H). Allowlist zůstává
    beze změny; kdyby se `user_id` (nebo cokoli jiného osobního) na něj vrátilo,
    spadne tenhle test.
    """
    for forbidden in ("user_id", "email", "username", "patient_id", "subject_id"):
        assert forbidden not in LOG_CONTEXT_ALLOWLIST


# ═══════════════════════════════════════════════════════════════════════════
# B — VAZBA NA OSOBU JEN SE SOUHLASEM
# ═══════════════════════════════════════════════════════════════════════════

def test_b_server_row_has_no_user():
    """DEFAULT je „bez jmenovky": kdo se nezeptá na souhlas (a nedostane kladnou
    odpověď), dostane řádek s ``user_id IS NULL``. Podmíněné přiřazení má
    vlastní sekci H — tenhle test hlídá, že se nikdy neděje samo od sebe."""
    _capture_log("error", {"event": "cgm.tick_failed", "user_id": 42,
                           "error_type": "TimeoutError"})
    row = _rows()[0]
    assert row["user_id"] is None
    # Ani v idempotency klíči (ten nese suffix „:u<id>" JEN u přiřazeného řádku).
    assert ":u" not in row["idempotency_key"]
    assert "42" not in json.dumps(
        {
            k: v
            for k, v in row.items()
            if k not in ("occurred_at", "fingerprint", "idempotency_key")
        },
        default=str,
    )


def test_b_user_scoped_reads_cannot_see_system_rows():
    """Uživatel serverové chyby nevidí — provozní log (a stack trace z backendu)
    patří provozovateli. Hlídá se to na SQL vrstvě, ne na slibu v dokumentaci.

    Od 2026-08 to user-scoping SÁM O SOBĚ nezaručí: serverový řádek může nést
    ``user_id`` (podmíněně souhlasem), takže musí přibýt filtr na ``source``.
    """
    source = (_BACKEND / "repositories" / "app_error_log_repo.py").read_text(
        encoding="utf-8"
    )
    assert "AppErrorLog.user_id == user_id" in source
    # list_recent: user-scoping + vyloučení serverových zdrojů
    list_recent = source.split("async def list_recent", 1)[1].split("async def", 1)[0]
    assert "AppErrorLog.source.notin_(sorted(SERVER_SOURCES))" in list_recent
    # summary: totéž o patro výš (agregace se scope na uživatele)
    service = (_BACKEND / "services" / "app_error_service.py").read_text(
        encoding="utf-8"
    )
    assert "exclude = set(SERVER_SOURCES) if user_id is not None else None" in service
    router = (_BACKEND / "routers" / "app_errors.py").read_text(encoding="utf-8")
    assert "current_user.id" in router


# ═══════════════════════════════════════════════════════════════════════════
# C — co se chytá a co ne
# ═══════════════════════════════════════════════════════════════════════════

def test_c_the_production_report_warning_is_captured():
    """Konkrétní nález majitele: `report.section_degraded` se měsíce dělo při
    KAŽDÉM reportu a v dohledu bylo prázdno."""
    _capture_log(
        "warning",
        {"event": "report.section_degraded", "section": "nutrition",
         "error_class": "AttributeError"},
        logger_name="routers.export_report",
    )
    row = _rows()[0]
    assert row["error_kind"] == "AttributeError"
    assert row["error_code"] == "report.section_degraded"
    assert row["screen"] == "routers.export_report"
    assert row["severity"] == "warning"
    assert "section=nutrition" in row["detail"]["context"]


def test_c_plain_warning_without_error_marker_is_ignored():
    """Jinak by telemetrie spolkla každé provozní varování a poruchy by se
    v šumu ztratily."""
    _capture_log("warning", {"event": "cache.miss", "count": 3})
    assert tel.collector.pending() == 0


def test_c_info_is_never_captured():
    _capture_log("info", {"event": "app.started", "error_type": "X"})
    assert tel.collector.pending() == 0


def test_c_scheduler_failures_land_as_task_source():
    """Poller dnes chybu JEN loguje — tímhle se z toho stane záznam."""
    _capture_log("error", {"event": "dexcom.tick.error", "error": "TimeoutError"},
                 logger_name="tasks.dexcom_sync")
    row = _rows()[0]
    assert row["source"] == tel.SOURCE_SERVER_TASK
    assert row["screen"] == "tasks.dexcom_sync"


def test_c_unhandled_exception_is_its_own_source():
    _capture_log("error", {"event": "unhandled_exception", "path": "/api/v1/meals",
                           "method": "GET", "status_code": 500,
                           "error_type": "KeyError"})
    row = _rows()[0]
    assert row["source"] == tel.SOURCE_SERVER_EXCEPTION
    assert row["http_method"] == "GET"


def test_c_exception_class_is_parsed_from_traceback_when_not_given():
    _capture_log("error", {
        "event": "boom",
        "exception": "Traceback (most recent call last):\nAttributeError: nope",
    })
    assert _rows()[0]["error_kind"] == "AttributeError"


def test_c_telemetrys_own_failures_do_not_feed_themselves():
    _capture_log("error", {"event": "server_error_telemetry.flush_failed",
                           "error": "OperationalError"},
                 logger_name="utils.logging_telemetry")
    assert tel.collector.pending() == 0


# ═══════════════════════════════════════════════════════════════════════════
# D — slučování / idempotence / objem
# ═══════════════════════════════════════════════════════════════════════════

def test_d_looping_error_is_one_row_with_a_count():
    """1000× táž chyba = JEDEN řádek. Bez toho by zacyklený retry (nebo report
    generovaný v cyklu) nafoukl tabulku i zálohy."""
    for _ in range(1000):
        _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})
    rows = _rows()
    assert len(rows) == 1
    assert rows[0]["occurrence_count"] == 1000


def test_d_buffer_is_bounded_and_counts_what_it_dropped():
    """Strop paměti. Zahozené se POČÍTÁ — dohled pak ví, že čísla jsou spodní
    odhad, místo aby tiše ukazoval méně."""
    collector = tel.ServerErrorCollector(max_keys=5)
    for i in range(50):
        collector.capture(source=tel.SOURCE_SERVER_LOG, severity="error",
                          error_kind=f"Error{i}")
    assert collector.pending() == 5
    assert collector.status()["dropped"] == 45


def test_d_idempotency_key_is_stable_within_a_time_bucket():
    """Dva flushe ve stejném kbelíku míří na TÝŽ řádek (upsert přičte počet)."""
    now = datetime(2026, 8, 4, 12, 3, 30, tzinfo=timezone.utc)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})
    first = tel.build_rows(tel.collector.drain(), now=now)[0]
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})
    second = tel.build_rows(tel.collector.drain(), now=now + timedelta(minutes=1))[0]
    assert first["idempotency_key"] == second["idempotency_key"]
    # …a v dalším kbelíku už na jiný (jinak by se ztratila časová osa).
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})
    third = tel.build_rows(tel.collector.drain(), now=now + timedelta(minutes=10))[0]
    assert third["idempotency_key"] != first["idempotency_key"]


def test_d_one_flush_never_produces_duplicate_keys():
    """Postgres by na duplicitní klíč v jednom INSERTu spadl s „cannot affect
    row a second time" — a shodil by celý flush."""
    _capture_log("warning", {"event": "x.failed", "error_class": "ValueError"})
    _capture_log("error", {"event": "x.failed", "error_class": "ValueError"})
    rows = _rows()
    keys = [r["idempotency_key"] for r in rows]
    assert len(keys) == len(set(keys))


def test_d_server_fingerprint_never_collides_with_mobile():
    """Serverový `AttributeError` a mobilní `AttributeError` jsou dvě různé
    věci; sloučit je do jedné skupiny by odpověď „co se rozbíjí" znehodnotilo."""
    mobile = compute_fingerprint("AttributeError", "x", None, None, None)
    server = compute_fingerprint("AttributeError", "x", None, None, None,
                                 scope="server_log:error")
    assert mobile != server
    # Zpětná kompatibilita: bez scope se otisk NESMÍ změnit (jinak by se
    # historické skupiny v DB rozpadly vejpůl).
    assert compute_fingerprint("AttributeError", "x", None, None, None, scope="") == mobile


# ═══════════════════════════════════════════════════════════════════════════
# E — FAIL-SAFE (nejdůležitější: nesmí to nic shodit)
# ═══════════════════════════════════════════════════════════════════════════

def test_e_processor_returns_event_dict_unchanged():
    """Kdyby processor event_dict poškodil, přestane fungovat logování CELÉ
    aplikace — včetně CGM a alarmové cesty."""
    payload = {"event": "x.failed", "error_type": "ValueError", "user_id": 1}
    original = dict(payload)
    out = tel.telemetry_processor(None, "error", payload)
    assert out is payload
    assert payload == original


def test_e_processor_never_raises_on_garbage():
    class Exploding:
        def __str__(self):
            raise RuntimeError("boom")

    for garbage in (
        {"event": Exploding()},
        {"event": "x", "error_type": Exploding(), "path": Exploding()},
        {},
    ):
        assert tel.telemetry_processor(None, "error", garbage) is garbage


def test_e_capture_never_raises():
    assert tel.collector.capture(source="x", severity="x", error_kind="") is False
    assert tel.collector.capture(source=None, severity=None, error_kind=None) is False


def test_e_flush_failure_does_not_propagate(monkeypatch):
    """Výpadek DB nesmí shodit scheduler ani vyhodit výjimku ven."""
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})

    class ExplodingSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, *a, **k):
            raise RuntimeError("db is down")

        async def commit(self):
            pass

        async def rollback(self):
            pass

    import database
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: ExplodingSession())
    written = asyncio.run(tel.flush_once())
    assert written == 0
    assert tel.collector.status()["last_flush_error"] == "RuntimeError"


def test_e_flush_does_not_requeue_forever(monkeypatch):
    """Po neúspěšném zápisu se položky NEVRACÍ do bufferu — jinak by při trvalém
    výpadku DB buffer jen rostl do stropu a zahazoval nové (zajímavější) chyby."""
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})

    import database

    class Exploding:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, *a, **k):
            raise RuntimeError("nope")

        async def commit(self):
            pass

        async def rollback(self):
            pass

    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: Exploding())
    asyncio.run(tel.flush_once())
    assert tel.collector.pending() == 0


def test_e_successful_flush_writes_rows_and_counts_them(monkeypatch):
    """Šťastná cesta: buffer → repo → commit, a čítač `written` sedí (dohled
    z něj odvozuje, že sběr opravdu dosedá do DB)."""
    _capture_log("error", {"event": "a.failed", "error_type": "ValueError"})
    _capture_log("error", {"event": "b.failed", "error_type": "KeyError"})
    seen = {}

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def commit(self):
            seen["committed"] = True

        async def rollback(self):
            seen["rolled_back"] = True

    class Repo:
        def __init__(self, db):
            pass

        async def upsert_system_rows(self, rows):
            seen["rows"] = rows
            return len(rows)

    import database
    import repositories.app_error_log_repo as repo_mod
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: Session())
    monkeypatch.setattr(repo_mod, "AppErrorLogRepository", Repo)

    written = asyncio.run(tel.flush_once())
    assert written == 2
    assert seen["committed"] is True
    assert "rolled_back" not in seen
    assert {r["error_kind"] for r in seen["rows"]} == {"ValueError", "KeyError"}
    assert all(r["user_id"] is None for r in seen["rows"])
    status = tel.collector.status()
    assert status["written"] == 2
    assert status["last_flush_error"] is None
    assert tel.pipeline_status()["state"] == "alive"


def test_e_capture_touches_no_database():
    """Sběr běží v request/scheduler vlákně — kdyby sahal na DB, zpomalil by
    (nebo zablokoval) i CGM a alarmovou cestu. Proto je čistě paměťový."""
    source = (_BACKEND / "utils" / "logging_telemetry.py").read_text(encoding="utf-8")
    capture_body = source.split("def capture(", 1)[1].split("\n    # ── čtení", 1)[0]
    for forbidden in ("await ", "AsyncSessionLocal", "execute(", "requests.", "httpx"):
        assert forbidden not in capture_body, f"capture() sahá na {forbidden!r}"


def test_e_scheduler_loop_is_registered_for_supervision():
    """Kdyby flush smyčka umřela, přestaly by přibývat serverové chyby a dohled
    by ukazoval prázdno = „nic se nerozbilo". Registrace v task_registry je
    pozitivní detekce téhle poruchy."""
    from tasks.task_registry import EXPECTED_TASKS, TASK_SERVER_ERROR_FLUSH

    assert TASK_SERVER_ERROR_FLUSH in EXPECTED_TASKS
    main = (_BACKEND / "main.py").read_text(encoding="utf-8")
    assert "schedule_server_error_flush" in main
    assert "final_flush" in main  # poslední minuta před restartem se neztratí


# ═══════════════════════════════════════════════════════════════════════════
# F — zdroj se nedá zfalšovat
# ═══════════════════════════════════════════════════════════════════════════

def test_f_client_cannot_claim_a_server_source():
    """Filtr „mobil vs. server" v dohledu musí být důvěryhodný. Kdyby byly
    serverové hodnoty v klientském allowlistu, mohl by přihlášený mobil vydávat
    svoje chyby za serverové."""
    from services.app_error_service import AppErrorService
    from schemas.app_error import AppErrorItem

    for server_source in tel.SERVER_SOURCES:
        assert server_source not in SOURCES
        item = AppErrorItem(
            occurred_at=datetime.now(timezone.utc),
            source=server_source,
            error_kind="Faked",
            idempotency_key="k1",
        )
        row = AppErrorService(None).build_row(item, user_id=1)
        assert row["source"] == "manual"  # bezpečný fallback, ne serverový zdroj


def test_f_server_rows_are_taggable_in_the_dashboard():
    """Dohled musí umět oddělit oba kanály — přes `source` i přes `platform`."""
    from repositories.app_error_log_repo import GROUP_COLUMNS

    assert "source" in GROUP_COLUMNS and "platform" in GROUP_COLUMNS
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})
    row = _rows()[0]
    assert row["source"] in tel.SERVER_SOURCES
    assert row["platform"] == tel.SERVER_PLATFORM
    assert row["app_version"] == tel.SERVER_APP_VERSION


# ═══════════════════════════════════════════════════════════════════════════
# G — pozitivní detekce (dohled nesmí kreslit prázdno jako zelenou)
# ═══════════════════════════════════════════════════════════════════════════

def test_g_pipeline_state_distinguishes_quiet_from_dead():
    """Nula chyb znamená „klid" JEN když se sběrač prokazatelně točí."""
    assert tel.pipeline_status()["state"] == "not_started"

    tel.collector.started_at = tel._now()
    assert tel.pipeline_status()["state"] == "starting"

    tel.collector.last_flush_at = tel._now()
    assert tel.pipeline_status()["state"] == "alive"

    tel.collector.last_flush_at = tel._now() - timedelta(hours=2)
    assert tel.pipeline_status()["state"] == "stalled"

    tel.collector.last_flush_at = tel._now()
    tel.collector.last_flush_error = "OperationalError"
    assert tel.pipeline_status()["state"] == "degraded"


def test_g_pipeline_status_never_raises():
    tel.collector.last_flush_at = "rozbité"  # nesmyslný typ
    assert isinstance(tel.pipeline_status().get("state"), str)


def test_g_status_exposes_attribution_counter():
    """„0 přiřazených při 500 chybách" může znamenat rozbité zjišťování souhlasu.
    Dohled to musí umět odlišit od „nikdo souhlas nedal"."""
    assert tel.collector.status()["attributed"] == 0


def test_g_dashboard_reads_pipeline_state_not_row_count():
    """Kontrakt dohledu: stav serverového kanálu se ODVOZUJE ze živosti sběrače.
    Kdyby se odvozoval z počtu řádků, mrtvá telemetrie by vypadala jako klid."""
    service = (_BACKEND / "services" / "admin_dashboard_service.py").read_text(
        encoding="utf-8"
    )
    assert "pipeline_status" in service
    assert 'pipeline_state == "alive"' in service


# ═══════════════════════════════════════════════════════════════════════════
# H — PODMÍNĚNÉ user_id (2026-08, ROZHODNUTÍ 1b)
# ═══════════════════════════════════════════════════════════════════════════
#
# Sběr serverových chyb NEVISÍ na souhlasu (provozní log infrastruktury —
# oprávněný zájem + čl. 32). JMENOVKA na něm visí:
#
#     souhlas `analytics_diagnostics` udělen  → řádek nese user_id
#     neudělen / odvolán / nezjistitelný     → user_id NULL
#     chyba bez uživatele (scheduler, 500 na veřejné rutě) → user_id NULL
#
# Tři vlastnosti, které se tady hlídají: (1) horká cesta zůstává paměťová,
# (2) rozhodnutí padá až ve flushi, (3) NEJISTOTA = NULL, nikdy naopak.

class _ConsentRow(tuple):
    """Řádek (user_id, status, id) tak, jak ho vrací dotaz na souhlas."""


class _FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def fetchall(self):
        return list(self._rows)


class _FlushHarness:
    """Zachytí obě session flushe: dotaz na souhlas i zápis řádků.

    ``flush_once`` sáhne na ``AsyncSessionLocal`` DVAKRÁT — nejdřív kvůli
    souhlasu (vlastní session, ať případná chyba neotráví transakci zápisu),
    pak kvůli zápisu. Tady se obojí obslouží jednou fake session; zápis stejně
    jde přes podvržený repositář.
    """

    def __init__(self, granted=(), revoked=(), raises=None):
        self.granted = list(granted)
        self.revoked = list(revoked)
        self.raises = raises
        self.consent_queries = 0
        self.rows = None
        self.committed = False

    # -- session ---------------------------------------------------------
    def session(self):
        harness = self

        class Session:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def execute(self, *a, **k):
                harness.consent_queries += 1
                if harness.raises is not None:
                    raise harness.raises
                rows = [(uid, "granted", uid) for uid in harness.granted]
                rows += [(uid, "revoked", uid) for uid in harness.revoked]
                return _FakeResult(rows)

            async def commit(self):
                harness.committed = True

            async def rollback(self):
                pass

        return Session()

    # -- repositář -------------------------------------------------------
    def repo(self):
        harness = self

        class Repo:
            def __init__(self, db):
                pass

            async def upsert_system_rows(self, rows):
                harness.rows = rows
                return len(rows)

        return Repo

    def install(self, monkeypatch):
        import database
        import repositories.app_error_log_repo as repo_mod

        monkeypatch.setattr(database, "AsyncSessionLocal", lambda: self.session())
        monkeypatch.setattr(repo_mod, "AppErrorLogRepository", self.repo())
        return self

    def flush(self):
        return asyncio.run(tel.flush_once())

    def user_ids(self):
        return sorted(
            (r["user_id"] for r in (self.rows or [])), key=lambda v: (v is None, v)
        )


def test_h_consent_granted_puts_user_id_on_the_row(monkeypatch):
    """Jádro featury: uživatel se souhlasem = v dohledu jde říct, KOMU se to stalo."""
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    _capture_log("error", {"event": "meal.save_failed", "error_type": "ValueError",
                           "user_id": 7})
    assert harness.flush() == 1
    assert harness.user_ids() == [7]
    assert harness.committed is True
    assert tel.collector.status()["attributed"] == 1


def test_h_without_consent_the_row_is_anonymous(monkeypatch):
    """Bez souhlasu se chyba zaznamená, ale BEZ jmenovky. Obojí je podstatné:
    sběr na souhlasu nevisí, jmenovka ano."""
    harness = _FlushHarness(revoked=[7]).install(monkeypatch)
    _capture_log("error", {"event": "meal.save_failed", "error_type": "ValueError",
                           "user_id": 7})
    assert harness.flush() == 1  # chyba se ZAZNAMENALA
    assert harness.user_ids() == [None]  # …jen anonymně
    assert tel.collector.status()["attributed"] == 0


def test_h_user_with_no_consent_record_at_all_is_anonymous(monkeypatch):
    """Kdo se nikdy nevyjádřil, souhlas NEMÁ (default = vypnuto). Dotaz nevrátí
    žádný řádek → NULL, ne „no když nic neřekl, tak asi ano"."""
    harness = _FlushHarness().install(monkeypatch)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    harness.flush()
    assert harness.user_ids() == [None]


def test_h_system_error_without_user_stays_anonymous(monkeypatch):
    """Tik scheduleru / 500 na veřejné rutě nemá uživatele. Nesmí se ani
    zeptat na souhlas (není koho) a nesmí si nikoho vymyslet."""
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    _capture_log("error", {"event": "dexcom.tick.error", "error": "TimeoutError"},
                 logger_name="tasks.dexcom_sync")
    harness.flush()
    assert harness.user_ids() == [None]
    assert harness.consent_queries == 0  # žádný kandidát → žádný dotaz


def test_h_consent_lookup_failure_is_fail_closed_but_keeps_the_error(monkeypatch):
    """NEJISTOTA = NULL. A hlavně: chyba se přesto uloží.

    Kdyby výpadek dotazu na souhlas zahodil celý flush, ztratili bychom právě
    ty chyby, které vznikají, když je DB v úzkých — tedy ty nejdůležitější.
    """
    harness = _FlushHarness(
        granted=[7], raises=RuntimeError("consent table is gone")
    ).install(monkeypatch)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    written = harness.flush()
    assert written == 1                      # chyba ZAZNAMENÁNA
    assert harness.user_ids() == [None]      # …bez jmenovky
    assert tel.collector.status()["last_flush_error"] is None  # flush NEselhal


def test_h_two_users_in_one_bucket_get_their_own_rows(monkeypatch):
    """Dva uživatelé, dvě různé chyby → dvě jmenovky. Idempotency klíč musí být
    různý, jinak by upsert jeden řádek přepsal druhým."""
    harness = _FlushHarness(granted=[7, 9]).install(monkeypatch)
    _capture_log("error", {"event": "a.failed", "error_type": "ValueError",
                           "user_id": 7})
    _capture_log("error", {"event": "b.failed", "error_type": "KeyError",
                           "user_id": 9})
    harness.flush()
    assert harness.user_ids() == [7, 9]
    keys = [r["idempotency_key"] for r in harness.rows]
    assert len(set(keys)) == 2
    assert all(len(k) <= 64 for k in keys)


def test_h_same_error_from_two_users_loses_the_label(monkeypatch):
    """`capture()` slévá opakování podle druhu chyby, ne podle uživatele (jinak
    by jedna chyba u 500 lidí vyžrala buffer). Sejde-li se v jedné položce víc
    uživatelů, jmenovka se ZAHODÍ — přiřadit ji tomu prvnímu by byla lež."""
    harness = _FlushHarness(granted=[7, 9]).install(monkeypatch)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 9})
    harness.flush()
    assert len(harness.rows) == 1
    assert harness.rows[0]["user_id"] is None
    assert harness.rows[0]["occurrence_count"] == 2


def test_h_anonymous_occurrence_taints_the_label(monkeypatch):
    """Táž chyba jednou s uživatelem a jednou bez něj → NULL. Řádek by jinak
    tvrdil „tohle se stalo uživateli 7", i když část výskytů byla cizí."""
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError"})
    harness.flush()
    assert harness.rows[0]["user_id"] is None


def test_h_build_rows_defaults_to_anonymous():
    """Statická pojistka: kdo zavolá build_rows bez množiny se souhlasem,
    dostane anonymní řádky. Přiřazení musí být AKTIVNÍ rozhodnutí."""
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    items = tel.collector.drain()
    assert tel.build_rows(items)[0]["user_id"] is None
    assert tel.build_rows(items, consented_users={9})[0]["user_id"] is None
    assert tel.build_rows(items, consented_users={7})[0]["user_id"] == 7


def test_h_capture_still_touches_no_database_after_the_change():
    """Regrese na to nejdůležitější: zjišťování souhlasu se NESMÍ vloudit do
    `capture()`. Ta cesta visí na alarmech a CGM — jeden `await` na DB v ní by
    zpozdil (nebo zablokoval) klinickou smyčku.

    (Sekce E má tutéž kontrolu obecně; tady je znovu s explicitním důrazem na
    souhlas, protože právě on je pokušení „zeptat se hned".)
    """
    source = (_BACKEND / "utils" / "logging_telemetry.py").read_text(encoding="utf-8")
    capture_body = source.split("def capture(", 1)[1].split("\n    # ── čtení", 1)[0]
    for forbidden in ("await ", "has_consent", "AsyncSessionLocal", "_resolve_consented"):
        assert forbidden not in capture_body, f"capture() sahá na {forbidden!r}"


def test_h_consent_is_cached_so_flush_does_not_query_per_error(monkeypatch):
    """N chyb ≠ N dotazů. Flush běží každou minutu; bez cache by rozjetý provoz
    dělal desítky dotazů na consent tabulku za tik."""
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    for event in ("a.failed", "b.failed", "c.failed"):
        _capture_log("error", {"event": event, "error_type": "ValueError",
                               "user_id": 7})
    harness.flush()
    assert harness.consent_queries == 1  # tři chyby, JEDEN dotaz
    assert harness.user_ids() == [7, 7, 7]

    _capture_log("error", {"event": "d.failed", "error_type": "ValueError",
                           "user_id": 7})
    harness.flush()
    assert harness.consent_queries == 1  # další flush už jede z cache
    assert harness.user_ids() == [7]


def test_h_expired_cache_asks_again(monkeypatch):
    """TTL musí opravdu vypršet — jinak by se odvolaný souhlas nikdy nedozvěděl
    proces, ve kterém revoke neproběhl (víc uvicorn workerů)."""
    monkeypatch.setattr(tel, "CONSENT_CACHE_TTL_SEC", 0)
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    for _ in range(2):
        _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                               "user_id": 7})
        harness.flush()
    assert harness.consent_queries == 2


def test_h_revocation_scrubs_candidates_already_in_the_buffer(monkeypatch):
    """Chyba zachycená JEŠTĚ PŘED odvoláním, ale zapsaná AŽ PO něm, nesmí
    jmenovku dostat. Buffer je paměť — odvolání ho musí umět přepsat."""
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    tel.on_consent_revoked(7)
    assert harness.flush() == 1              # chyba se ZAPSALA
    assert harness.user_ids() == [None]      # …bez jmenovky
    assert harness.consent_queries == 0      # kandidát zmizel → není se na co ptát


def test_h_revocation_drops_the_consent_cache(monkeypatch):
    """Odvolání nesmí čekat na vypršení TTL: cache se zahodí HNED, takže první
    další flush se DB zeptá znovu a dostane „revoked"."""
    harness = _FlushHarness(granted=[7]).install(monkeypatch)
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    harness.flush()
    assert harness.user_ids() == [7]
    assert harness.consent_queries == 1

    # …uživatel souhlas odvolá a AŽ POTOM se stane další chyba
    tel.on_consent_revoked(7)
    harness.granted = []
    harness.revoked = [7]
    _capture_log("error", {"event": "x.failed", "error_type": "ValueError",
                           "user_id": 7})
    harness.flush()
    assert harness.consent_queries == 2      # cache zahozena → zeptal se znovu
    assert harness.user_ids() == [None]      # a nic nepřiřadil


@pytest.mark.asyncio
async def test_h_revocation_unlinks_server_rows_without_deleting_them():
    """Odvolání souhlasu = ``UPDATE … SET user_id = NULL``, NE ``DELETE``.

    Chyba infrastruktury je provozní záznam (bezpečnost pacienta: „nevím, že
    se backend rozbil" je klinické riziko) — musí přežít. Zmizet má jmenovka.
    Kdyby to byl DELETE, uměl by si uživatel odvoláním souhlasu smazat důkaz,
    že server selhal.
    """
    from repositories.app_error_log_repo import AppErrorLogRepository

    db = _RecordingDb(rowcount=3)
    assert await AppErrorLogRepository(db).unlink_server_rows_for_user(42) == 3
    sql = _sql(db.statements[-1])
    assert sql.startswith("UPDATE app_error_log")
    assert "user_id=NULL" in sql.replace(" = ", "=")
    assert "DELETE" not in sql
    for source in sorted(tel.SERVER_SOURCES):
        assert source in sql


@pytest.mark.asyncio
async def test_h_user_delete_never_removes_server_rows():
    """Druhá polovina téhož: „smaž moji diagnostiku" (DELETE /app-errors i
    revoke) se serverových řádků NESMÍ dotknout. Bez toho filtru by odvolání
    souhlasu tiše umazalo provozní log serveru."""
    from repositories.app_error_log_repo import AppErrorLogRepository

    db = _RecordingDb(rowcount=5)
    assert await AppErrorLogRepository(db).delete_for_user(42) == 5
    sql = _sql(db.statements[-1])
    assert sql.startswith("DELETE FROM app_error_log")
    assert "NOT IN" in sql.upper()
    for source in sorted(tel.SERVER_SOURCES):
        assert source in sql


@pytest.mark.asyncio
async def test_h_revoke_path_does_both_steps(monkeypatch):
    """Napojení na EXISTUJÍCÍ cestu odvolání (services/diagnostics_purge, kterou
    volá ConsentService.revoke) — ne nová paralelní logika."""
    import services.diagnostics_purge as dp

    calls = []

    class Repo:
        def __init__(self, db):
            pass

        async def delete_for_user(self, user_id):
            calls.append(("delete", user_id))
            return 2

        async def unlink_server_rows_for_user(self, user_id):
            calls.append(("unlink", user_id))
            return 3

    class Audit:
        def __init__(self, db):
            pass

        async def log(self, **kwargs):
            calls.append(("audit", kwargs.get("new_value")))

    monkeypatch.setattr(dp, "AppErrorLogRepository", Repo)
    monkeypatch.setattr(dp, "AuditService", Audit)

    deleted = await dp.purge_diagnostics_for_user(_RecordingDb(), 42)
    assert deleted == 2
    assert ("delete", 42) in calls and ("unlink", 42) in calls
    audit = [c for c in calls if c[0] == "audit"][0][1]
    assert audit["server_rows_unlinked"] == 3


def test_h_purpose_key_matches_the_consent_gate():
    """Telemetrie a gate se musí ptát na TÝŽ účel. Kdyby se rozešly, jmenovka by
    se řídila jiným souhlasem, než jaký uživatel v mobilu vidí."""
    from models.consent_purpose import ConsentPurpose

    assert tel._diagnostics_purpose() == ConsentPurpose.ANALYTICS_DIAGNOSTICS.value
    assert tel._diagnostics_purpose() == "analytics_diagnostics"


def test_h_request_user_contextvar_is_isolated_and_optional():
    """Kandidát se bere z contextvaru requestu (nastavuje ho auth). Mimo request
    je None → systémová chyba zůstane systémovou."""
    assert tel.current_request_user() is None
    tel.bind_request_user(11)
    assert tel.current_request_user() == 11
    tel.collector.capture(source=tel.SOURCE_SERVER_LOG, severity="error",
                          error_kind="ValueError")
    assert tel.collector.drain()[0]["user_id"] == 11
    tel.bind_request_user(None)
    assert tel.current_request_user() is None


def test_h_garbage_user_id_never_becomes_a_label():
    """Do sloupce se nesmí dostat nesmysl z logu (`user_id="admin"`, 0, True).
    Coercion je poslední pojistka před typovaným sloupcem s FK."""
    for garbage in ("admin", 0, -5, True, False, None, 3.9, [1]):
        tel.collector.reset()
        tel.collector.capture(source=tel.SOURCE_SERVER_LOG, severity="error",
                              error_kind="ValueError", user_id=garbage)
        got = tel.collector.drain()[0]["user_id"]
        assert got in (None, 3), f"user_id={garbage!r} → {got!r}"


def test_h_auth_binds_the_request_user():
    """Bez tohohle napojení by kandidát chodil jen z logů, které `user_id=`
    posílají ručně — tedy z menšiny."""
    source = (_BACKEND / "services" / "auth_service.py").read_text(encoding="utf-8")
    assert "bind_request_user(user.id)" in source


class _RecordingDb:
    """Minimální session, která si zapamatuje vykonané statementy."""

    def __init__(self, rowcount: int = 0):
        self.statements = []
        self.rowcount = rowcount
        self.nested = 0

    def begin_nested(self):
        db = self

        class Nested:
            async def __aenter__(self):
                db.nested += 1
                return self

            async def __aexit__(self, *a):
                return False

        return Nested()

    async def execute(self, stmt, *a, **k):
        self.statements.append(stmt)
        return SimpleNamespace(rowcount=self.rowcount)


def _sql(stmt) -> str:
    """Statement → SQL s doslovnými hodnotami (ať jde asertovat na obsah)."""
    from sqlalchemy.dialects import postgresql

    return " ".join(
        str(
            stmt.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"literal_binds": True},
            )
        ).split()
    )


# ── Sekce I: výslovné odhlášení z telemetrie (`telemetry=False`) ────────────
#
# 2026-08-16. Kontext: `libre.fetch_failed` s přechodným síťovým timeoutem
# budil majitele notifikací do Home Assistantu. Reálná data: 2 timeouty za 48 h,
# a přitom 4458 uložených měření souvisle — Abbott byl chvíli pomalý a další
# tik to dohnal.
#
# ⚠️ Tohle NENÍ způsob, jak umlčet nepohodlnou chybu. Smí se použít JEN tam,
# kde totéž riziko hlídá POZITIVNÍ detekce (tady `libre.ingest_stale`, která
# sleduje stárnutí dat, ne absenci chybové hlášky). Proto ty testy níž hlídají
# obojí: že odhlášení funguje, a hlavně že se NEVZTAHUJE na nic jiného.


def test_i_explicit_opt_out_keeps_row_out_of_telemetry():
    """`telemetry=False` → řádek se do `app_error_log` nedostane."""
    _capture_log(
        "warning",
        {"event": "libre.fetch_failed", "error": "ReadTimeout",
         "transient": True, "telemetry": False},
        logger_name="services.libre_link_up_poller",
    )
    assert _rows() == [], "odhlášený řádek se nesmí objevit v telemetrii"


def test_i_opt_out_does_not_leak_to_other_levels():
    """Odhlášení platí i pro ERROR — je to výslovné rozhodnutí volajícího."""
    _capture_log(
        "error",
        {"event": "cokoli", "error": "Boom", "telemetry": False},
    )
    assert _rows() == []


def test_i_same_event_WITHOUT_opt_out_is_still_captured():
    """Pojistka: bez `telemetry=False` se tentýž jev sbírá dál.

    Kdyby někdo omylem odhlásil celou událost (např. konstantou v modulu),
    tenhle test spadne — to je smyslem.
    """
    _capture_log(
        "error",
        {"event": "libre.fetch_failed", "error": "_LluAuthError",
         "transient": False},
        logger_name="services.libre_link_up_poller",
    )
    rows = _rows()
    assert len(rows) == 1, "netransientní selhání Libre MUSÍ zůstat chybou"


def test_i_opt_out_must_be_exactly_false_not_falsy():
    """`telemetry=0` / `None` / chybějící klíč odhlášení NEZPŮSOBÍ.

    Odhlášení musí být vědomé. Náhodná falsy hodnota (třeba z konfigurace)
    nesmí potichu vypnout sběr chyb.
    """
    for value in (0, None, "", "false"):
        tel.collector.reset()
        _capture_log(
            "error",
            {"event": "neco.spadlo", "error": "Boom", "telemetry": value},
        )
        assert len(_rows()) == 1, f"telemetry={value!r} nesmí odhlásit sběr"
