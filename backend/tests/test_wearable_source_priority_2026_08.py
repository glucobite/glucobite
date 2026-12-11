"""Priorita zdrojů wearables — ⭐ JEDNO PRAVIDLO PRO VŠECHNY ČTENÁŘE.

Co se tu hlídá a PROČ:

1. ⛔ **Kroky se nikdy nesčítají.** Garmin i telefon je hlásí oba; součet by
   pacientovi vyrobil dvojnásobnou aktivitu a v korelaci „kroky × glykémie"
   nesmyslný vztah. Test to ověřuje na dni, kdy mají hodnotu OBA zdroje.
2. ⭐ **Volba uživatele posune zdroj na první místo, ale nesmaže zálohu.**
   „Chci Ouru" nesmí znamenat díru ve dnech, kdy prstýnek nebyl nabitý.
3. ⭐ **Každá hodnota nese zdroj.** Bez toho nejde vysvětlit skok v řadě při
   výměně zařízení — a model by se učil na řadě slepené ze dvou veličin.
4. ⛔ **Jen jedna definice.** ``export_report.resolved_daily`` i
   ``_resolved_sleep_by_date`` musí rozhodovat TOUTÉŽ funkcí; do 2026-08-27
   měla každá vlastní pořadí (vzor nálezu AUD8-004).
5. ⭐ **Spánek a HRV zůstávají na Ouře.** Connect IQ je nevystavuje —
   ověřeno, a kdyby se do registru omylem dostal Garmin, report by tvrdil,
   že má spánek z hodinek.

⚠️ Tenhle soubor je ZÁMĚRNĚ bez databáze — testuje ROZHODOVÁNÍ, ne SQL.
Databázová část je v ``test_wearable_daily_rollup_db_2026_08.py``,
statické kontroly migrace a rollup SQL v
``test_garmin_daily_metrics_0078_2026_08.py``.

Bez PostgreSQL:
    python -m pytest tests/test_wearable_source_priority_2026_08.py -q
"""
import os
from datetime import date

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from services import wearable_source_priority as wp  # noqa: E402


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují PostgreSQL."""
    yield


# ── falešná session: vrací předpřipravené řádky v pořadí dotazů ───────────
class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeDB:
    """Vrací řádky podle pořadí volání ``execute``.

    Resolver se ptá zdrojů v pořadí priority, takže pořadí odpovědí je
    zároveň kontrolou, že se ptal ve správném pořadí.
    """

    def __init__(self, *batches):
        self._batches = list(batches)
        self.calls = 0

    async def execute(self, _stmt):
        self.calls += 1
        return _FakeResult(self._batches.pop(0) if self._batches else [])


D1 = date(2026, 8, 20)
D2 = date(2026, 8, 21)
D3 = date(2026, 8, 22)


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐⛔ DVOJÍ ZAPOČTENÍ KROKŮ
# ═══════════════════════════════════════════════════════════════════════════
async def test_steps_never_summed_when_both_sources_report_same_day():
    """Garmin i Health Connect mají kroky za týž den → vyhraje JEDEN."""
    db = _FakeDB(
        [(D1, 8000), (D2, 9000)],           # garmin
        [(D1, 7500), (D2, 8800), (D3, 6000)],  # health_connect
    )
    out = await wp.resolve_daily(db, 1, "steps", D1, D3)

    assert out[D1].value == 8000, "sečteno nebo vyhrál špatný zdroj"
    assert out[D1].source == "garmin"
    assert out[D2].value == 9000
    # Den, který má JEN telefon, se nesmí ztratit — jinak by se „Garmin
    # first" změnilo na „Garmin only".
    assert out[D3].value == 6000
    assert out[D3].source == "health_connect"
    # ⛔ Žádná hodnota nesmí být součtem.
    assert all(p.value not in (15500, 17800) for p in out.values())


async def test_steps_registry_has_no_additive_path():
    """Strukturální pojistka: kroky mají dva zdroje a resolver je jediná
    cesta, jak z nich udělat jedno číslo. Kdyby někdo přidal třetí zdroj,
    tenhle test ho přinutí přečíst si komentář o dvojím započtení."""
    sources = wp.sources_for("steps")
    assert [s.source for s in sources] == ["garmin", "health_connect"]


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ PROVENIENCE
# ═══════════════════════════════════════════════════════════════════════════
async def test_every_value_carries_its_source():
    db = _FakeDB([(D1, 55.0)], [(D1, 48)], [])
    out = await wp.resolve_daily(db, 1, "resting_hr", D1, D1)
    assert out[D1].source == "oura"
    assert out[D1].to_json()["source_label"] == "Oura Ring"


async def test_source_breakdown_and_primary():
    db = _FakeDB([(D1, 60.0)], [(D2, 58), (D3, 57)], [])
    out = await wp.resolve_daily(db, 1, "resting_hr", D1, D3)
    assert wp.source_breakdown(out) == {"oura": 1, "garmin": 2}
    assert wp.primary_source(out) == "garmin"


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ UŽIVATELSKÁ VOLBA ZDROJE
# ═══════════════════════════════════════════════════════════════════════════
def test_user_preference_moves_source_first_but_keeps_fallback():
    order = wp.priority_for("resting_hr", user_prefs={"hr": "garmin_ciq"})
    assert order[0] == "garmin"
    # ⭐ Ostatní zůstávají — volba nesmí vyrobit díru v datech.
    assert set(order) == {"garmin", "oura", "health_connect"}


def test_unknown_preference_is_ignored_not_fatal():
    """⚠️ Špatně uložená preference NESMÍ shodit report ani změnit cestu."""
    for bad in (None, {}, {"hr": "auto"}, {"hr": 42}, {"hr": "fitbit"},
                {"cgm": {"mode": "prefer"}}, "nesmysl", 7):
        assert wp.priority_for("resting_hr", user_prefs=bad) == \
            wp.default_priority("resting_hr")


def test_parse_preferences_skips_nested_cgm_block():
    """`cgm` je vnořený dict s vlastní logikou — sem nepatří."""
    parsed = wp.parse_preferences(
        {"steps": "garmin_ciq", "cgm": {"mode": "prefer", "preferred": "dexcom_share"}}
    )
    assert parsed == {"steps": "garmin"}


async def test_preference_does_not_drop_days_the_chosen_source_lacks():
    db = _FakeDB(
        [(D2, 7000)],                      # garmin (preferovaný) — jen 1 den
        [(D1, 5000), (D2, 6000), (D3, 5500)],  # health_connect
    )
    out = await wp.resolve_daily(db, 1, "steps", D1, D3,
                                 user_prefs={"steps": "garmin_ciq"})
    assert out[D2].source == "garmin"
    assert out[D1].source == "health_connect"
    assert out[D3].source == "health_connect"


# ═══════════════════════════════════════════════════════════════════════════
#  ⛔ SPÁNEK A HRV UMÍ JEN OURA (Connect IQ je nevystavuje)
# ═══════════════════════════════════════════════════════════════════════════
def test_hrv_has_exactly_one_source():
    assert [s.source for s in wp.sources_for("hrv")] == ["oura"]


def test_sleep_priority_starts_with_oura():
    assert wp.default_priority("sleep_duration")[0] == "oura"


async def test_sleep_phases_come_from_the_same_source_as_duration():
    """⛔ Poskládat délku z Oury a hluboký spánek z Garminu by dalo součet
    fází, který nesedí na délku."""
    db = _FakeDB(
        [(D1, 25200, 5400, 4800, 15000)],   # oura: má délku
        [(D1, 21600, 1000, 1000, 19600)],   # garmin
        [],
    )
    out = await wp.resolve_daily_sleep(db, 1, D1, D1)
    assert out[D1]["source"] == "oura"
    assert out[D1]["duration"] == 25200
    assert out[D1]["deep"] == 5400  # ⛔ ne 1000 z Garminu


async def test_sleep_skips_source_with_zero_duration():
    db = _FakeDB(
        [(D1, 0, 0, 0, 0)],                 # oura: nula = neměřeno
        [(D1, 21600, 5000, 4000, 12600)],   # garmin
        [],
    )
    out = await wp.resolve_daily_sleep(db, 1, D1, D1)
    assert out[D1]["source"] == "garmin"


# ═══════════════════════════════════════════════════════════════════════════
#  ⛔ JEDNA DEFINICE — report nesmí mít vlastní pravidlo
# ═══════════════════════════════════════════════════════════════════════════
def test_report_delegates_to_the_shared_service():
    """``export_report`` už nesmí mít vlastní registr ani vlastní pořadí."""
    from routers import export_report as er

    assert er._WEAR_METRIC_TO_PREFKEY is wp.PREF_KEY_MAP
    assert er._WEAR_SOURCE_KEY_MAP is wp.SOURCE_KEY_MAP
    legacy = er._wearable_source_registry()
    for metric, sources in wp.metric_registry().items():
        assert [s[0] for s in legacy[metric]] == [s.source for s in sources]


def test_alerts_do_not_import_the_report_router():
    """Alerty si resolver tahaly lazy importem z routeru reportu (kruh).
    ⛔ Ta závislost se nesmí vrátit."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "services" / "proactive_alerts_service.py"
    text = src.read_text(encoding="utf-8")
    assert "from routers.export_report import resolved_daily" not in text
    assert "wearable_source_priority" in text


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ NOVÉ METRIKY MAJÍ DOMOV A POPSANOU AGREGACI
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize(
    "metric",
    ["respiration_avg", "respiration_min", "spo2_avg", "spo2_min",
     "spo2_measurements", "calories", "floors", "active_minutes", "distance"],
)
def test_new_metrics_are_registered_and_documented(metric):
    assert wp.sources_for(metric), f"{metric} nemá zdroj"
    # ⭐ Číslo, u kterého není poznat, jak vzniklo, umí lhát (nález B2).
    assert wp.METRIC_AGGREGATION.get(metric)


def test_every_registered_metric_has_an_aggregation_note():
    missing = [m for m in wp.known_metrics() if m not in wp.METRIC_AGGREGATION]
    assert not missing, f"metriky bez popisu agregace: {missing}"


def test_cumulative_counters_treat_zero_as_a_real_value():
    """Nevylezl žádné patro ≠ patra se neměřila."""
    assert "floors" in wp._ZERO_IS_REAL
    assert "active_minutes" in wp._ZERO_IS_REAL
    # U spánku a HRV je nula naopak „nic" — 0 s spánku není měření.
    assert "sleep_duration" not in wp._ZERO_IS_REAL
    assert "hrv" not in wp._ZERO_IS_REAL


async def test_zero_floors_is_kept_but_zero_sleep_is_not():
    db = _FakeDB([(D1, 0)])
    out = await wp.resolve_daily(db, 1, "floors", D1, D1)
    assert out[D1].value == 0

    db2 = _FakeDB([(D1, 0)], [(D1, 0)], [(D1, 0)])
    out2 = await wp.resolve_daily(db2, 1, "sleep_duration", D1, D1)
    assert out2 == {}
