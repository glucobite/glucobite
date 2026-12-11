"""Registr user-owned tabulek + tombstone při smazání účtu (2026-08-28).

DVA NÁLEZY, KTERÉ TENHLE SOUBOR ZAVÍRÁ
--------------------------------------
1. ``OWNED_TABLES`` v ``services/data_subject_service`` byl POZADU ZA MODELY —
   chybělo 11 tabulek (``garmin_ciq_samples``, ``garmin_activities``,
   ``device_tokens``, ``garmin_pair_codes``, ``sensor_sessions``,
   ``app_error_log``, ``libre_connections``, ``user_pen_configs``,
   ``oauth_states``, ``garmin_ciq_agg_state``, ``model_a_shadow_predictions``).
   Mazání to nerozbíjelo (FK ``ON DELETE CASCADE`` to uklidilo), ale **export
   podle čl. 20 GDPR uživateli tichounce zamlčel skutečná zdravotní data**.

   Doplnit registr jednou nestačí — za měsíc přibude model a rozejde se to
   znovu. Proto test jede přes **metadata SQLAlchemy**: každá tabulka se
   sloupcem ``user_id`` MUSÍ být v registru. Nový model bez řádku v registru
   shodí tenhle test, ne až audit za půl roku.

   ⚠️ Modely se musí naimportovat VŠECHNY (pkgutil smyčka) — ``models/__init__``
   je neúplný, takže spolehnout se na něj by dělalo falešně zelený test.

2. ``hard_delete`` NEZAPISOVAL tombstone do ``training_suppressions``. Odvolání
   souhlasu s trénováním ho zapisuje (``ConsentService.revoke``), ale SMAZÁNÍ
   ÚČTU — projev vůle ještě silnější — ne. Důsledek: smažu účet → obnovím
   jakoukoli zálohu → uživatel je zpátky VČETNĚ uděleného souhlasu a nic ho
   nedrží mimo de-identifikovaný dataset.
"""
from __future__ import annotations

import importlib
import pkgutil

import pytest
from sqlalchemy import select

import models
from models.base import Base
from models.training_suppression import TrainingSuppression
from models.user import User
from services.data_subject_service import OWNED_TABLES
from utils.pseudonym import pseudonymous_subject_id
from utils.security import hash_password


def _import_all_models() -> None:
    """models/__init__ je NEúplný → naimportuj každý modul, ať je metadata plná."""
    for mod in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"models.{mod.name}")


# ── 1) úplnost registru ──────────────────────────────────────────────────────

def test_every_table_with_user_id_is_in_the_registry():
    _import_all_models()
    registered = {t.model.__tablename__ for t in OWNED_TABLES}
    with_user_id = {
        name for name, table in Base.metadata.tables.items() if "user_id" in table.c
    }
    missing = sorted(with_user_id - registered)
    assert not missing, (
        "Tyto tabulky mají sloupec user_id, ale NEJSOU v OWNED_TABLES → "
        "uživatel je nedostane v exportu podle čl. 20 GDPR (a hard-delete je "
        "jen náhodou uklidí DB kaskáda). Přidej řádek do registru v "
        f"services/data_subject_service.py: {missing}"
    )


def test_registry_only_references_real_tables():
    _import_all_models()
    unknown = sorted(
        t.key for t in OWNED_TABLES if t.model.__tablename__ not in Base.metadata.tables
    )
    assert not unknown, f"Registr odkazuje na neexistující tabulky: {unknown}"


def test_registry_keys_match_table_names_and_are_unique():
    keys = [t.key for t in OWNED_TABLES]
    assert len(keys) == len(set(keys)), "duplicitní klíč v OWNED_TABLES"
    mismatched = [t.key for t in OWNED_TABLES if t.key != t.model.__tablename__]
    assert not mismatched, f"klíč se liší od názvu tabulky: {mismatched}"


def test_scope_via_meals_only_for_tables_without_user_id():
    """``via_meals`` je výjimka pro ``meal_aliases`` — nikde jinde se nesmí
    použít místo přímého ``user_id`` scope (jinak by šlo o slabší izolaci)."""
    from services.data_subject_service import SCOPE_VIA_MEALS

    _import_all_models()
    for entry in OWNED_TABLES:
        if entry.scope != SCOPE_VIA_MEALS:
            continue
        table = Base.metadata.tables[entry.model.__tablename__]
        assert "user_id" not in table.c, (
            f"{entry.key} má vlastní user_id — scope musí být SCOPE_USER_ID"
        )


def test_newly_added_health_tables_are_exported_not_just_deleted():
    """Regrese na konkrétní nález: zdravotní data MUSÍ jít i do exportu,
    nejen do mazání. (Tajemství typu tokenů se exportovat NEmají — ta jsou
    ve výjimce záměrně.)"""
    by_key = {t.key: t for t in OWNED_TABLES}
    for key in (
        "garmin_ciq_samples",
        "garmin_activities",
        "sensor_sessions",
        "app_error_log",
        "user_pen_configs",
        "model_a_shadow_predictions",
        "libre_connections",
    ):
        assert key in by_key, f"{key} chybí v OWNED_TABLES"
        assert by_key[key].include_in_export, f"{key} se neexportuje"
        assert by_key[key].include_in_hard_delete, f"{key} se nemaže"

    for key in ("device_tokens", "garmin_pair_codes", "oauth_states"):
        assert key in by_key, f"{key} chybí v OWNED_TABLES"
        assert by_key[key].include_in_hard_delete, f"{key} se nemaže"
        assert not by_key[key].include_in_export, (
            f"{key} je krátkodobé tajemství / identifikátor zařízení — do "
            "exportu nepatří"
        )


# ── 2) tombstone při hard-delete ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_hard_delete_writes_training_suppression_tombstone(db):
    """Smazání účtu zapíše tombstone → obnova zálohy uživatele NEVZKŘÍSÍ
    do de-identifikovaného datasetu."""
    from services.data_subject_service import DataSubjectService

    user = User(
        email="tombstone@glucobite.local",
        username="tombstone",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )
    db.add(user)
    await db.flush()
    uid = user.id
    subject_id = pseudonymous_subject_id(uid)

    before = (
        await db.execute(
            select(TrainingSuppression).where(TrainingSuppression.subject_id == subject_id)
        )
    ).scalar_one_or_none()
    assert before is None, "předpoklad testu: tombstone ještě neexistuje"

    result = await DataSubjectService(db).hard_delete(user)

    row = (
        await db.execute(
            select(TrainingSuppression).where(TrainingSuppression.subject_id == subject_id)
        )
    ).scalar_one_or_none()
    assert row is not None, (
        "hard_delete NEZAPSAL tombstone → obnova zálohy vrátí uživatele "
        "i s uděleným souhlasem zpět do de-id datasetu"
    )
    assert row.superseded is False
    assert row.reason == "account_deleted"
    assert result.get("training_suppressed") is True

    # a uživatel je fakt pryč
    assert (
        await db.execute(select(User).where(User.id == uid))
    ).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_deleted_subject_is_excluded_from_deid_dataset(db):
    """Druhá brána: ``active_suppressed_subject_ids`` vidí smazaný subjekt."""
    from services.data_subject_service import DataSubjectService
    from services.training_suppression import active_suppressed_subject_ids

    user = User(
        email="tombstone2@glucobite.local",
        username="tombstone2",
        hashed_password=hash_password("TestPassword123!"),
        is_active=True,
    )
    db.add(user)
    await db.flush()
    subject_id = pseudonymous_subject_id(user.id)

    await DataSubjectService(db).hard_delete(user)

    assert subject_id in await active_suppressed_subject_ids(db)
