"""B5 (2026-08): retence `glucose_readings` — a proč ŽÁDNÁ není.

Rozhodnutí: glykémie se nemažou (zdravotní dokumentace + trénovací dataset
modelu + roční pohledy reportu). `cleanup_tasks` je jen MĚŘÍ a hlásí růst.

Tyhle testy jsou pojistka proti tomu, aby se to někdy „mimochodem" změnilo:
  * v `cleanup_tasks` nesmí vzniknout žádná DELETE cesta na `glucose_readings`,
  * `dry_run=False` musí skončit výjimkou, ne mazáním,
  * SQL konstanty auditu musí být čistě čtecí,
  * GDPR cesta (smazaný účet) musí `glucose_readings` pořád pokrývat — to je
    jediné legitimní místo, kde glykémie fyzicky mizí.

Bez PostgreSQL:
    python -m pytest tests/test_glucose_retention_2026_08.py -q --noconftest
"""
import inspect
import os
import re

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

import cleanup_tasks  # noqa: E402
from models.glucose_reading import GlucoseReading  # noqa: E402
from services import data_subject_service as dss  # noqa: E402


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


# ── 1) Retence je VYPNUTÁ a nemá jak vzniknout omylem ────────────────────────

def test_retence_glykemii_je_vypnuta():
    assert cleanup_tasks.GLUCOSE_READINGS_RETENTION_DAYS == 0


def test_cleanup_tasks_nema_delete_na_glucose_readings():
    """Nejcitlivější mazání v projektu — nesmí existovat ani jako mrtvý kód."""
    # Komentáře pryč — v `cleanup_tasks` se o mazání glykémií hodně PÍŠE
    # (zdůvodnění, proč se nedělá), ale nesmí se v něm mazat.
    src = "\n".join(
        line for line in inspect.getsource(cleanup_tasks).splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "delete(GlucoseReading)" not in src
    assert not re.search(r"(?i)delete\s+from\s+glucose_readings", src)
    # Model se sem ani neimportuje → ORM delete nemá z čeho vzniknout.
    assert not re.search(r"(?m)^from models\.glucose_reading import", src)


def test_dry_run_false_konci_vyjimkou_ne_mazanim():
    import asyncio

    with pytest.raises(RuntimeError) as err:
        asyncio.run(cleanup_tasks.audit_glucose_readings_growth(dry_run=False))
    # Zpráva musí říct PROČ, ne jen „nelze".
    assert "GLUCOSE_READINGS_RETENTION_DAYS" in str(err.value)


def test_audit_ma_dry_run_default_true():
    sig = inspect.signature(cleanup_tasks.audit_glucose_readings_growth)
    assert sig.parameters["dry_run"].default is True
    # Keyword-only → nedá se omylem předat pozičně jako False.
    assert sig.parameters["dry_run"].kind is inspect.Parameter.KEYWORD_ONLY


# ── 2) SQL auditu je čistě čtecí ─────────────────────────────────────────────

# Hledá se PŘÍKAZ, ne podřetězec — jinak by `is_deleted` vypadalo jako DELETE.
_WRITE_STATEMENTS = (
    r"delete\s+from", r"\bupdate\s+\w", r"insert\s+into",
    r"\btruncate\b", r"\bdrop\s+\w", r"\balter\s+\w",
)


@pytest.mark.parametrize("name", [
    "GLUCOSE_GROWTH_COUNTS_SQL",
    "GLUCOSE_GROWTH_SIZE_SQL",
    "GLUCOSE_RETENTION_PREVIEW_SQL",
])
def test_sql_konstanty_jsou_read_only(name):
    sql = getattr(cleanup_tasks, name).lower()
    assert sql.strip().startswith("select")
    for pattern in _WRITE_STATEMENTS:
        assert not re.search(pattern, sql), (
            f"{name} obsahuje zapisovy prikaz ({pattern})")


def test_nahled_retence_jen_pocita():
    """`would_delete_if_retention` je náhled, ne akce — SQL musí být COUNT."""
    sql = cleanup_tasks.GLUCOSE_RETENTION_PREVIEW_SQL.lower()
    assert "count(*)" in sql
    assert ":days" in sql  # parametrizované, ne string interpolace


def test_horizonty_nahledu_davaji_smysl():
    days = cleanup_tasks.GLUCOSE_RETENTION_PREVIEW_DAYS
    assert len(days) >= 2
    assert list(days) == sorted(days)
    # Nejkratší náhled aspoň rok — kratší okno by v reportu rozbilo roční pohledy.
    assert min(days) >= 365


def test_prahy_varovani_jsou_nastavene():
    assert cleanup_tasks.GLUCOSE_GROWTH_WARN_ROWS > 1_000_000
    assert cleanup_tasks.GLUCOSE_GROWTH_WARN_BYTES > 1024 ** 3


# ── 3) Zapojení do úklidu ────────────────────────────────────────────────────

def test_audit_bezi_v_cleanup_all_a_neshodi_ho():
    src = inspect.getsource(cleanup_tasks.cleanup_all)
    assert "audit_glucose_readings_growth()" in src
    # Diagnostika nesmí shodit úklid, který skutečně něco dělá.
    assert "try:" in src and "except Exception" in src


def test_audit_loguje_ze_nic_nesmazal():
    """Pozitivní detekce: v logu musí být vidět stav, ne jen absence chyby."""
    src = inspect.getsource(cleanup_tasks.audit_glucose_readings_growth)
    assert "cleanup.glucose_growth" in src
    assert "deleted=0" in src
    assert "would_delete_if_retention" in src


# ── 4) GDPR cesta (smazaný účet) je JEDINÉ místo, kde glykémie mizí ──────────

def test_gdpr_hard_delete_pokryva_glucose_readings():
    entry = next(t for t in dss.OWNED_TABLES if t.key == "glucose_readings")
    assert entry.model is GlucoseReading
    assert entry.include_in_hard_delete is True
    assert entry.include_in_export is True  # portabilita: pacient si je odnese


def test_gdpr_delete_je_scopovany_na_uzivatele():
    """Nikdy globální DELETE — vždy `WHERE user_id = ...` přes registr."""
    src = inspect.getsource(dss.DataSubjectService.hard_delete)
    assert "_condition(entry, uid)" in src


# ── 5) Soft-delete zůstává soft (tombstony v2 change-feedu) ──────────────────

def test_soft_delete_sloupec_existuje():
    assert hasattr(GlucoseReading, "is_deleted")
    assert "glucose_readings" in __import__(
        "models.change_seq", fromlist=["x"]).CHANGE_SEQ_TABLES
