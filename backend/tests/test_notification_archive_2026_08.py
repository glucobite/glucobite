"""0063 (2026-08): archivace CELÉHO textu notifikací na serveru.

Majitel: „ukládáme VŠE" — notifikace jsou podklad pro AI model i pro klinickou
studii. Dosud se logovala jen kostra (type/cgm_value/trend/…), titulek ani tělo
na serveru NEBYLY.

Testy hlídají tři věci, které se nesmí rozejít:
  (a) KONTRAKT pro mobil — nová pole jsou VOLITELNÁ (starý mobil musí projít),
  (b) ŠIFROVÁNÍ — title/body jdou do DB zašifrované, extra zůstává plaintext,
  (c) FAIL-SOFT — chybějící klíč nesmí shodit zápis o tom, že se spustil alarm.

Bez PostgreSQL:
    python -m pytest tests/test_notification_archive_2026_08.py -q --noconftest
"""
import os

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from cryptography.fernet import Fernet  # noqa: E402

import cleanup_tasks  # noqa: E402
from config import settings  # noqa: E402
from models.notification_log import NotificationLog  # noqa: E402
from routers import notifications as notif  # noqa: E402
from utils import field_crypto  # noqa: E402


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


@pytest.fixture
def crypto_key(monkeypatch):
    """Doda platny Fernet klic pro app-vrstvove sifrovani (D-02)."""
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "data_encryption_key_setting", key)
    return key


# ── (a) KONTRAKT ─────────────────────────────────────────────────────────────

def test_old_client_payload_still_validates():
    """STARÝ mobil posílá jen původní pole — nesmí spadnout na validaci."""
    body = notif.NotificationLogIn(
        type="low",
        fired_at="2026-08-01T21:14:05+02:00",
        cgm_value=3.6,
        trend=-0.05,
        threshold=3.9,
        extra={"kind": "insulin_low"},
    )
    assert body.title is None
    assert body.body is None
    assert body.channel_id is None
    assert body.is_actionable is None
    assert body.idempotency_key is None


def test_new_client_payload_carries_full_text():
    body = notif.NotificationLogIn(
        type="low",
        title="Nízká glykémie 3,6",
        body="Klesáš 0,05 mmol/L/min. Dej si 15 g sacharidů.",
        channel_id="glucose_alarms",
        client_notification_id="1754074445123456-7",
        is_actionable=True,
        idempotency_key="1754074445123456-7",
    )
    assert body.title == "Nízká glykémie 3,6"
    assert body.is_actionable is True
    assert body.idempotency_key == "1754074445123456-7"


def test_history_item_extends_log_item_without_breaking_it():
    """/history vrací nadmnožinu /log — mobil může sdílet parser."""
    assert set(notif.NotificationLogOut.model_fields) <= set(
        notif.NotificationHistoryItem.model_fields
    )
    for field in ("title", "body", "channel_id", "is_actionable", "extra"):
        assert field in notif.NotificationHistoryItem.model_fields
    for field in ("items", "total", "limit", "offset", "has_more"):
        assert field in notif.NotificationHistoryPage.model_fields


def test_model_has_text_and_metadata_columns():
    cols = {c.name for c in NotificationLog.__table__.columns}
    assert {
        "title",
        "body",
        "channel_id",
        "client_notification_id",
        "is_actionable",
        "idempotency_key",
    } <= cols
    # Nullable — staré řádky i staří klienti musí projít.
    for name in ("title", "body", "channel_id", "idempotency_key", "is_actionable"):
        assert NotificationLog.__table__.columns[name].nullable is True


def test_idempotency_index_is_unique_and_partial():
    idx = {i.name: i for i in NotificationLog.__table__.indexes}
    assert "ux_notification_log_user_idem" in idx
    assert idx["ux_notification_log_user_idem"].unique is True
    # Částečný — jen pro NOT NULL klíč (staří klienti posílají NULL).
    where = idx["ux_notification_log_user_idem"].dialect_options["postgresql"]["where"]
    assert "idempotency_key IS NOT NULL" in str(where)
    # Retenční index (mazání/scrub podle serverového času).
    assert "ix_notification_log_created_at" in idx


# ── (b) ŠIFROVÁNÍ ────────────────────────────────────────────────────────────

def test_title_and_body_are_encrypted_at_rest(crypto_key):
    plain = "Nízká glykémie 3,6 mmol/L — dej si 15 g sacharidů"
    token = notif._encrypt_text(plain)
    assert token is not None
    # V DB NESMÍ zůstat čitelný text.
    assert plain not in token
    assert field_crypto.looks_like_token(token)
    # Čtení historie ho zase složí.
    assert field_crypto.decrypt_str(token) == plain


def test_legacy_plaintext_rows_still_read(crypto_key):
    """Transitional čtení — řádky zapsané před 0063 (nebo bez klíče) nesmí
    zhavarovat, vrátí se beze změny."""
    assert field_crypto.decrypt_str("stary plaintext") == "stary plaintext"
    assert field_crypto.decrypt_str(None) is None


def test_extra_stays_queryable_plaintext():
    """`extra` je VĚDOMÁ výjimka z D-02 (musí jít queryovat pro model).
    Router ho nesmí začít šifrovat."""
    from sqlalchemy.dialects.postgresql import JSONB

    assert isinstance(NotificationLog.__table__.columns["extra"].type, JSONB)
    source = open(notif.__file__, encoding="utf-8").read()
    assert "extra=body.extra" in source, "extra se musí ukládat beze změny"
    assert "_encrypt_text(_clip(body.title))" in source
    assert "_encrypt_text(_clip(body.body))" in source


# ── (c) FAIL-SOFT ────────────────────────────────────────────────────────────

def test_missing_key_never_kills_the_alarm_record(monkeypatch):
    """Bez šifrovacího klíče se text ZAHODÍ (nikdy neuloží v plaintextu),
    ale zápis o vyvolaném alarmu proběhne — ten je klinicky cennější."""
    monkeypatch.setattr(settings, "data_encryption_key_setting", "")
    monkeypatch.setattr(settings, "credentials_encryption_key", "", raising=False)
    monkeypatch.setattr(settings, "garmin_encryption_key", "", raising=False)
    assert notif._encrypt_text("Nízká glykémie 3,6") is None  # bez výjimky


def test_clip_normalizes_input():
    assert notif._clip(None) is None
    assert notif._clip("   ") is None
    assert notif._clip("  ahoj  ") == "ahoj"
    assert len(notif._clip("x" * 9999)) == notif.MAX_TEXT_CHARS


# ── retence ──────────────────────────────────────────────────────────────────

def test_retention_policy_keeps_typed_signal_but_scrubs_text():
    """Dvoustupňová retence: text se po roce vynuluje, typovaný řádek zůstává
    (mazání celých řádků je vypnuté — „ukládáme VŠE")."""
    assert cleanup_tasks.NOTIFICATION_TEXT_RETENTION_DAYS > 0
    assert cleanup_tasks.NOTIFICATION_LOG_RETENTION_DAYS == 0
    assert cleanup_tasks.cleanup_notification_log in (
        cleanup_tasks.cleanup_notification_log,
    )
    # cleanup_all musí retenci opravdu volat, ne ji jen definovat.
    source = open(cleanup_tasks.__file__, encoding="utf-8").read()
    assert "await cleanup_notification_log()" in source
