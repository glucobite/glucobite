"""Migrace 0078 + denní rollup — ⭐ AGREGACE JE ROZHODNUTÍ, NE DETAIL.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
27. 8. 2026 se zjistilo, že ``garmin_daily_data.resting_heart_rate`` se plnil
jako ``MIN(heart_rate)``. Denní minimum tepu není klidový tep — a protože
widget v2 dodává ~5× hustší data, minimum systematicky klesalo. **V reportu
pro lékařku tím vznikl sestupný trend, který na pacientovi neexistoval**
(nález B2). Nespadlo přitom nic; číslo prostě lhalo.

Migrace 0078 přidává dalších sedm sloupců plněných agregací. Tenhle soubor
hlídá, aby se u nich tatáž chyba neopakovala:

* kumulativní čítač (kalorie, patra, aktivní minuty, vzdálenost) → **MAX**,
  ⛔ nikdy průměr,
* intenzivní veličina (respirace) → **AVG** + **MIN**, ⛔ nikdy součet,
* SpO₂ → AVG **i MIN i POČET MĚŘENÍ** (průměr z pár nočních vzorků je bez
  ``n`` nečitelný),
* ⛔ ``MIN(heart_rate)`` se nesmí vrátit.

Testuje se ZDROJOVÝ KÓD a definice migrace, ne živá DB — chyba tohohle typu
je v SQL a v pojmenování sloupce, ne v datech. Běh nad reálným PostgreSQL je
v ``test_wearable_daily_rollup_db_2026_08.py``.

Bez PostgreSQL:
    python -m pytest tests/test_garmin_daily_metrics_0078_2026_08.py -q
"""
import inspect
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from models.garmin_daily_data import GarminDailyData  # noqa: E402
from services import garmin_service as gs  # noqa: E402


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují PostgreSQL."""
    yield


_BACKEND = Path(__file__).resolve().parents[1]
_MIGRATION = _BACKEND / "migrations" / "versions" / "0078_wearable_daily_metrics.py"
_ROLLUP_SRC = inspect.getsource(gs.GarminService.aggregate_realtime_to_daily)
#: Samotné SQL rollupu, BEZ docstringu a BEZ komentářů. ⚠️ Ty ZÁMĚRNĚ citují
#: starou chybu („resting_heart_rate UŽ NENÍ MIN(heart_rate)"), takže hledat
#: zakázané konstrukce v celém zdrojáku by hlásilo poplach na dokumentaci
#: opravy — a kdo by ten test „opravil", smazal by tu dokumentaci.
_ROLLUP_CODE = "\n".join(
    line for line in _ROLLUP_SRC[_ROLLUP_SRC.index("sql = sa_text("):].splitlines()
    if not line.lstrip().startswith("#")
)

#: Metriky, které widget v2 posílá a ``garmin_daily_data`` pro ně do 0078
#: neměla sloupec. Přesně tyhle se sbíraly nadarmo.
NEW_COLUMNS = (
    "avg_respiration_rate",
    "min_respiration_rate",
    "min_spo2",
    "spo2_measurements",
    "floors_climbed",
    "active_minutes",
    "distance_meters",
)


# ═══════════════════════════════════════════════════════════════════════════
#  MIGRACE
# ═══════════════════════════════════════════════════════════════════════════
def test_migration_is_head_and_chains_to_0077():
    src = _MIGRATION.read_text(encoding="utf-8")
    assert 'revision = "0078"' in src
    assert 'down_revision = "0077"' in src


def test_migration_is_safe_on_a_table_with_data():
    """Sloupce musí být NULLABLE a BEZ server_default.

    ⚠️ ``ADD COLUMN ... NOT NULL DEFAULT`` by na tabulce s daty znamenal
    přepis všech řádků a dlouhý zámek. Nullable bez defaultu je v PostgreSQL
    zápis do katalogu — okamžitý.
    """
    src = _MIGRATION.read_text(encoding="utf-8")
    assert "nullable=True" in src
    assert "server_default=" not in src, "server_default = rewrite tabulky"
    assert "nullable=False" not in src, "NOT NULL na tabulce s daty neprojde"
    assert "op.add_column" in src


def test_migration_has_a_downgrade_that_undoes_everything():
    src = _MIGRATION.read_text(encoding="utf-8")
    down = src[src.index("def downgrade")]  # zbytek souboru
    down = src[src.index("def downgrade"):]
    for col in NEW_COLUMNS:
        assert col in src
    assert "drop_column" in down
    assert "drop_index" in down


def test_migration_documents_why_each_aggregation(  # ⭐ nález B2
):
    """U KAŽDÉHO sloupce musí být napsané, JAK vzniká.

    Sloupec, ze kterého agregace není poznat, umožňuje přesně tu lež, kterou
    byl ``MIN(HR)`` jako klidový tep.
    """
    src = _MIGRATION.read_text(encoding="utf-8")
    for col in NEW_COLUMNS:
        # každý sloupec má v migraci komentář (propíše se do COMMENT ON COLUMN)
        block = src[src.index(f'"{col}"'):src.index(f'"{col}"') + 900]
        assert re.search(r"MAXIMUM|MINIMUM|PRUMER|POCET", block), (
            f"{col} nemá v migraci popsanou agregaci"
        )


# ═══════════════════════════════════════════════════════════════════════════
#  MODEL
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("col", NEW_COLUMNS)
def test_model_has_the_new_column(col):
    assert col in GarminDailyData.__table__.c


def test_column_names_reveal_their_aggregation():
    """⭐ Jméno sloupce má říkat, jak vzniklo. `avg_`/`min_`/`_measurements`
    není kosmetika — je to obrana proti nálezu B2."""
    assert "avg_respiration_rate" in GarminDailyData.__table__.c
    assert "min_respiration_rate" in GarminDailyData.__table__.c
    assert "min_spo2" in GarminDailyData.__table__.c


# ═══════════════════════════════════════════════════════════════════════════
#  ROLLUP SQL — SPRÁVNÁ AGREGACE PRO SPRÁVNOU METRIKU
# ═══════════════════════════════════════════════════════════════════════════
def test_min_heart_rate_never_returns_as_resting_hr():
    """⛔ NÁLEZ B2. Kdo tenhle dopočet vrátí, vrátí i chybu."""
    assert "MIN(heart_rate)" not in _ROLLUP_CODE
    assert "MIN(hr" not in _ROLLUP_CODE
    assert "metric = 'resting_heart_rate'" in _ROLLUP_CODE
    # ⭐ A zároveň: komentář o té chybě tam ZŮSTAT MÁ (je to jediná paměť
    # projektu na to, proč se to nesmí vrátit).
    assert "MIN(heart_rate)" in _ROLLUP_SRC


@pytest.mark.parametrize("metric", ["calories", "floors", "active_minutes",
                                    "distance"])
def test_cumulative_counters_use_max(metric):
    """Kumulativní denní čítač se agreguje MAXIMEM, ⛔ ne průměrem."""
    assert f"MAX(value) FILTER (WHERE metric = '{metric}')" in _ROLLUP_SRC
    assert f"AVG(value) FILTER (WHERE metric = '{metric}')" not in _ROLLUP_SRC


def test_respiration_uses_average_and_minimum_but_never_max():
    """Respirace je rychlost, ne čítač → průměr. Maximum by měřilo chování
    (mluvení, pohyb), ne stav."""
    assert "AVG(value) FILTER (WHERE metric = 'respiration')" in _ROLLUP_SRC
    assert "MIN(value) FILTER (WHERE metric = 'respiration')" in _ROLLUP_SRC
    assert "MAX(value) FILTER (WHERE metric = 'respiration')" not in _ROLLUP_SRC


def test_spo2_stores_average_minimum_and_measurement_count():
    """⭐ Bez počtu měření je průměr SpO₂ nečitelný — Venu Sq 2 měří jen
    občas, hlavně ve spánku."""
    assert "AVG(value) FILTER (WHERE metric = 'spo2')" in _ROLLUP_SRC
    assert "MIN(value) FILTER (WHERE metric = 'spo2')" in _ROLLUP_SRC
    assert "COUNT(*) FILTER (WHERE metric = 'spo2')" in _ROLLUP_SRC
    # ⚠️ Den bez měření musí dát NULL, ne nulu — nula by přes COALESCE
    # přepsala starší údaj.
    assert "NULLIF(COUNT(*) FILTER (WHERE metric = 'spo2'), 0)" in _ROLLUP_SRC
    assert "MAX(value) FILTER (WHERE metric = 'spo2')" not in _ROLLUP_SRC, \
        "maximum SpO2 je bezcenné (strop 100 %)"


def test_history_is_protected_by_coalesce():
    """⚠️ Reagregace dne, ke kterému zdroj mlčí, NESMÍ smazat historii.
    Dny do 27. 8. 2026 mají v `resting_heart_rate` starou hodnotu MIN(HR) —
    chráníme je, jen o tom zlomu musí čtenář vědět."""
    for col in ("resting_heart_rate", "steps", "avg_spo2", "calories",
                "floors_climbed", "avg_respiration_rate"):
        assert f"{col} = COALESCE(EXCLUDED.{col}, garmin_daily_data.{col})" \
            in _ROLLUP_SRC


def test_ciq_only_days_are_not_lost():
    """⭐ Den, ve kterém přišla JEN respirace nebo JEN SpO₂, nemá v
    `garmin_realtime_readings` žádný řádek (ta tabulka pro ně sloupec nemá).
    S LEFT JOINem by z výsledku vypadl — proto FULL OUTER JOIN."""
    assert "FULL OUTER JOIN" in _ROLLUP_SRC
    assert "COALESCE(r.d, c.d)" in _ROLLUP_SRC


def test_incremental_watermark_looks_at_both_ingest_tables():
    """⚠️ Dávka jen s respirací by watermark opřený o jednu tabulku
    neposunula → den by se nikdy nepřepočítal. Tichá ztráta."""
    assert "UNION ALL" in _ROLLUP_SRC
    assert "garmin_ciq_samples" in _ROLLUP_SRC
    both = inspect.getsource(gs.GarminService._max_ingest_created_at)
    assert "garmin_realtime_readings" in both and "garmin_ciq_samples" in both


def test_new_index_backs_the_incremental_scan():
    """Bez indexu (user_id, created_at) by dotaz „co přibylo" skenoval
    celou historii vzorků uživatele."""
    src = _MIGRATION.read_text(encoding="utf-8")
    assert "ix_garmin_ciq_samples_user_created" in src
    assert '"user_id", "created_at"' in src


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ POZITIVNÍ DETEKCE — co server přijímá, musí mít kam dojít
# ═══════════════════════════════════════════════════════════════════════════
def test_every_accepted_metric_has_a_daily_home_or_is_mirrored():
    """⛔ Metrika, kterou server přijme a nikam neuloží, je tichá ztráta —
    přesně tohle se dělo s respirací, SpO₂, kaloriemi a patry.

    Buď se metrika zrcadlí do ``garmin_realtime_readings`` (a odtud jde do
    denní tabulky), nebo pro ni rollup musí mít FILTER v CIQ větvi.
    """
    from routers.garmin_ciq import BATCH_METRICS, _MIRROR_COLUMNS

    homeless = [
        metric for metric in BATCH_METRICS
        if metric not in _MIRROR_COLUMNS
        and f"metric = '{metric}'" not in _ROLLUP_SRC
    ]
    assert not homeless, (
        f"server přijímá metriky, které nikdo nečte: {homeless}. "
        "Buď je zpracuj v rollupu, nebo je vyhoď z BATCH_METRICS."
    )


def test_metrics_the_watch_does_not_send_are_documented_not_faked():
    """``active_minutes`` a ``distance`` widget dnes NEPOSÍLÁ. Sloupce jsou
    připravené, ⛔ ale nesmí se dopočítávat z něčeho jiného — prázdná
    hodnota je poctivá, dopočet je nová lež (nález B2)."""
    src = _MIGRATION.read_text(encoding="utf-8")
    assert "NEPOSILA" in src or "NEPOSÍLÁ" in src
    # v rollupu se berou VÝHRADNĚ ze stejnojmenné metriky, ne z kroků
    assert "MAX(value) FILTER (WHERE metric = 'active_minutes')" in _ROLLUP_SRC
    assert "steps" not in _ROLLUP_SRC.split("AS active_minutes")[0][-300:]


# ═══════════════════════════════════════════════════════════════════════════
#  MODEL PIPELINE — hustá data, ⛔ bez dvojího započtení
# ═══════════════════════════════════════════════════════════════════════════
def test_model_context_reads_raw_ciq_samples():
    from services import model_b_context as mbc

    assert "model_b_garmin_ciq_samples.csv" in mbc.REALTIME_CONTEXT_FILES
    assert "respiration_last_brpm" in mbc.CONTEXT_FEATURE_NAMES
    assert "spo2_min_12h_pct" in mbc.CONTEXT_FEATURE_NAMES


def test_model_context_never_double_counts_mirrored_metrics():
    """⛔ heart_rate/stress/body_battery/steps jsou v OBOU exportech
    (server je zrcadlí). Načíst je z obou = jeden fyzický vzorek dvakrát."""
    from routers.garmin_ciq import _MIRROR_COLUMNS
    from services import model_b_context as mbc

    assert set(mbc.CIQ_MIRRORED_METRICS) == set(_MIRROR_COLUMNS)
    assert not (mbc.CIQ_MIRRORED_METRICS & mbc.CIQ_EXCLUSIVE_METRICS)


def test_model_context_contract_version_bumped():
    """Nové featury = jiný kontrakt. Bez bumpu by se staré a nové běhy
    porovnávaly, jako by byly stejné."""
    from services import model_b_context as mbc

    assert mbc.CONTEXT_CONTRACT_VERSION != \
        "model-b-context-v2-physical-time-reconstruction"
