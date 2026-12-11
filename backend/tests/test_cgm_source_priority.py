"""Priorita CGM zdroje — arbitráž „která hodnota je ta aktuální" (2026-08-25).

🔁 ZMĚNA 25. 9. 2026 — ROZHODNUTÍ MAJITELE K2-1 / K3-1 / DK2
Do 25. 9. tu byla třída ``TestAlarmIgnoresPreference`` („hypoglykémie
z NEpreferovaného zdroje alarm VYVOLÁ" — pravidlo #2). Majitel pravidlo #2
vědomě zrušil:

    K2-1: *„dal bych to tak, že si člověk prostě vybere senzor a ten má
    prioritu, druhý tam je ‚jen do počtu'"*
    DK2:  *„pokud mám data ze dvou CGM → beru ten s prioritou na všechno
    včetně alarmů"* · K3-1 *„ANO"*

⇒ Alarmy jedou přes :func:`select_for_alarm` (třída
:class:`TestAlarmFollowsPriority`). ``worst_case_per_source`` zůstává jako
STATISTIKA (třída :class:`TestWorstCaseStatistics`) — její testy platí dál,
jen už netvrdí nic o alarmu. Změnu eviduje záznam balíku V1-G1.
"""
from datetime import datetime, timedelta, timezone

import pytest

from services import cgm_source_priority as csp


class FakeReading:
    """Minimální náhrada ORM řádku (modul stojí na Protocolu, ne na ORM)."""

    def __init__(self, value, minutes_ago=0, source="libre_api", now=None):
        base = now or datetime(2026, 8, 25, 12, 0, tzinfo=timezone.utc)
        self.value = value
        self.timestamp = base - timedelta(minutes=minutes_ago)
        self.source = source


NOW = datetime(2026, 8, 25, 12, 0, tzinfo=timezone.utc)


def libre(value, minutes_ago=0):
    return FakeReading(value, minutes_ago, "libre_api", NOW)


def dexcom(value, minutes_ago=0):
    return FakeReading(value, minutes_ago, "dexcom_share", NOW)


# ═══════════════════════════════════════════════════════════════════════════
#  Registr — žádné natvrdo „libre vs dexcom"
# ═══════════════════════════════════════════════════════════════════════════

class TestRegistry:
    def test_source_ids_come_from_guard_registry(self):
        ids = csp.known_source_ids()
        assert "libre_linkup" in ids
        assert "dexcom_share" in ids

    def test_new_source_appears_without_touching_this_module(self):
        """Přidání zdroje do `cgm_ingest_guard` ho zpřístupní i prioritě."""
        from services import cgm_ingest_guard as guard

        new = guard.CgmSourceGuard(
            id="test_nightscout",
            label="Nightscout",
            source_values=("nightscout_bridge",),
        )
        guard.register_guard(new, replace=True)
        try:
            assert "test_nightscout" in csp.known_source_ids()
            assert csp.source_id_for_reading("nightscout_bridge") == "test_nightscout"
            pref = csp.parse_preference({"cgm": {"mode": "prefer", "preferred": "test_nightscout"}})
            assert pref.preferred == "test_nightscout"
        finally:
            guard._REGISTRY.pop("test_nightscout", None)

    def test_manual_and_unknown_sources_are_not_candidates(self):
        rows = [FakeReading(5.0, 0, "manual", NOW), FakeReading(6.0, 0, "??", NOW)]
        assert csp.latest_per_source(rows) == []


# ═══════════════════════════════════════════════════════════════════════════
#  Preference — čtení / validace
# ═══════════════════════════════════════════════════════════════════════════

class TestParsePreference:
    @pytest.mark.parametrize("raw", [
        None, {}, {"cgm": None}, {"cgm": "nonsense"}, {"steps": "garmin"},
        {"cgm": {"mode": "wat"}}, {"cgm": {"mode": "prefer"}},           # prefer bez zdroje
        {"cgm": {"mode": "prefer", "preferred": "neexistuje"}},
    ])
    def test_garbage_falls_back_to_todays_behaviour(self, raw):
        pref = csp.parse_preference(raw)
        assert pref.is_latest
        assert pref.mode == csp.MODE_LATEST

    def test_valid_prefer(self):
        pref = csp.parse_preference({"cgm": {"mode": "prefer", "preferred": "dexcom_share"}})
        assert not pref.is_latest
        assert pref.preferred == "dexcom_share"

    def test_wearable_keys_are_ignored(self):
        """Plochý wearable klíč ve stejné mapě nesmí CGM preferenci rozbít."""
        pref = csp.parse_preference(
            {"steps": "garmin", "hr": "oura",
             "cgm": {"mode": "prefer", "preferred": "libre_linkup"}}
        )
        assert pref.preferred == "libre_linkup"

    def test_normalize_payload_rejects_garbage(self):
        assert csp.normalize_preference_payload({"mode": "prefer"}) is None
        assert csp.normalize_preference_payload({"mode": "x"}) is None
        assert csp.normalize_preference_payload("nope") is None
        assert csp.normalize_preference_payload({"mode": "latest"}) == {"mode": "latest"}
        assert csp.normalize_preference_payload(
            {"mode": "prefer", "preferred": "dexcom_share"}
        ) == {"mode": "prefer", "preferred": "dexcom_share"}


# ═══════════════════════════════════════════════════════════════════════════
#  Výběr hodnoty
# ═══════════════════════════════════════════════════════════════════════════

class TestSelectCurrent:
    def test_default_is_identical_to_todays_behaviour(self):
        """Bez nastavení = nejnovější vyhrává. Přesně jako dosud."""
        rows = [libre(9.0, 0), dexcom(5.0, 3)]
        sel = csp.select_current(rows, now=NOW)
        assert sel.chosen.source_id == "libre_linkup"
        assert sel.value == 9.0
        assert not sel.fell_back

    def test_default_when_preference_is_none(self):
        rows = [dexcom(5.0, 0), libre(9.0, 4)]
        assert csp.select_current(rows, None, now=NOW).chosen.source_id == "dexcom_share"

    def test_preferred_wins_even_with_older_value(self):
        """Jádro zadání: Libre je čerstvější, ale vyhrát má preferovaný Dexcom."""
        rows = [libre(9.0, 0), dexcom(5.0, 4)]
        pref = csp.CgmSourcePreference(mode=csp.MODE_PREFER, preferred="dexcom_share")
        sel = csp.select_current(rows, pref, now=NOW)
        assert sel.chosen.source_id == "dexcom_share"
        assert sel.value == 5.0
        assert not sel.fell_back

    def test_falls_back_when_preferred_goes_stale(self):
        """Preferovaný zdroj vypadl → NEZŮSTAT bez hodnoty, vzít ten druhý."""
        rows = [libre(9.0, 1), dexcom(5.0, 40)]
        pref = csp.CgmSourcePreference(mode=csp.MODE_PREFER, preferred="dexcom_share")
        sel = csp.select_current(rows, pref, now=NOW)
        assert sel.chosen.source_id == "libre_linkup"
        assert sel.fell_back is True
        assert sel.fell_back_from == "dexcom_share"

    def test_falls_back_when_preferred_never_reported(self):
        rows = [libre(9.0, 1)]
        pref = csp.CgmSourcePreference(mode=csp.MODE_PREFER, preferred="dexcom_share")
        sel = csp.select_current(rows, pref, now=NOW)
        assert sel.chosen.source_id == "libre_linkup"
        assert sel.fell_back is True

    def test_preferred_at_the_freshness_edge_still_wins(self):
        rows = [libre(9.0, 0), dexcom(5.0, 15)]
        pref = csp.CgmSourcePreference(mode=csp.MODE_PREFER, preferred="dexcom_share")
        assert csp.select_current(rows, pref, now=NOW).chosen.source_id == "dexcom_share"

    def test_no_data(self):
        sel = csp.select_current([], now=NOW)
        assert sel.chosen is None and sel.value is None

    def test_naive_timestamps_do_not_explode(self):
        r = libre(5.0, 0)
        r.timestamp = r.timestamp.replace(tzinfo=None)
        assert csp.select_current([r], now=NOW).value == 5.0

    def test_per_source_is_reported_even_when_not_chosen(self):
        rows = [libre(9.0, 0), dexcom(5.0, 3)]
        sel = csp.select_current(rows, now=NOW)
        assert {s.source_id for s in sel.per_source} == {"libre_linkup", "dexcom_share"}


# ═══════════════════════════════════════════════════════════════════════════
#  🚨 ALARMY — jedou podle PRIORITNÍHO senzoru (K2-1 / K3-1 / DK2, 25. 9. 2026)
# ═══════════════════════════════════════════════════════════════════════════

PREFER_DEXCOM = csp.CgmSourcePreference(mode=csp.MODE_PREFER, preferred="dexcom_share")


class TestAlarmFollowsPriority:
    def test_priority_dexcom_fresh_hides_libre_hypo(self):
        """K3-1 modelová situace: prioritní Dexcom 5,5 · Libre 3,2 ⇒ alarm vidí 5,5.
        ⚠️ Vědomý důsledek DK2 (alarm GlucoBite nepřijde, hlídá appka senzoru)."""
        rows = [libre(3.2, 0), dexcom(5.5, 1)]
        chosen = csp.select_for_alarm(rows, PREFER_DEXCOM, now=NOW)
        assert chosen.value == 5.5
        assert chosen.source_id == "dexcom_share"

    def test_priority_silent_over_15_min_falls_to_other(self):
        """K3-1: prioritní Dexcom mlčí 20 min ⇒ alarmy jedou podle Libre."""
        rows = [libre(3.2, 0), dexcom(5.5, 20)]
        chosen = csp.select_for_alarm(rows, PREFER_DEXCOM, now=NOW)
        assert chosen.value == 3.2
        assert chosen.source_id == "libre_linkup"

    def test_single_sensor_wins_regardless_of_priority(self):
        """DK2: data jen z jednoho CGM ⇒ ten jeden."""
        assert csp.select_for_alarm([libre(3.2, 2)], PREFER_DEXCOM, now=NOW).value == 3.2

    def test_alarm_and_display_agree(self):
        """K2-1: „stejný výběr senzoru jako obrazovka"."""
        rows = [libre(3.2, 0), dexcom(5.0, 1)]
        assert (csp.select_for_alarm(rows, PREFER_DEXCOM, now=NOW).value
                == csp.select_current(rows, PREFER_DEXCOM, now=NOW).value)

    def test_stale_selection_is_unknown_not_a_value(self):
        """DK11: nic čerstvého (≤ 15 min) ⇒ „nevím" (None), ne stará hodnota."""
        assert csp.select_for_alarm([libre(3.0, 90)], now=NOW) is None
        assert csp.select_for_alarm([dexcom(3.0, 16)], PREFER_DEXCOM, now=NOW) is None

    def test_freshness_threshold_is_the_same_15_min(self):
        assert csp.ALARM_FRESHNESS == csp.PREFERRED_STALE_AFTER == timedelta(minutes=15)


# ═══════════════════════════════════════════════════════════════════════════
#  📊 worst_case_per_source — zůstává pro STATISTIKU (🔁 K2-1: ne vstup alarmu)
# ═══════════════════════════════════════════════════════════════════════════

class TestWorstCaseStatistics:
    def test_lowest_value_across_sources(self):
        rows = [libre(3.2, 0), dexcom(5.0, 1)]
        worst = csp.worst_case_per_source(rows, now=NOW)
        assert worst.value == 3.2
        assert worst.source_id == "libre_linkup"

    def test_lowest_value_even_when_older(self):
        rows = [libre(3.2, 6), dexcom(5.0, 0)]
        assert csp.worst_case_per_source(rows, now=NOW).value == 3.2

    def test_function_signature_has_no_preference(self):
        """Statistika „nejhorší napříč senzory" preferenci z definice nepotřebuje."""
        import inspect

        params = set(inspect.signature(csp.worst_case_per_source).parameters)
        assert params == {"readings", "now"}

    def test_stale_source_does_not_hold_a_low_value_forever(self):
        rows = [libre(3.0, 90), dexcom(6.0, 1)]
        assert csp.worst_case_per_source(rows, now=NOW).value == 6.0

    def test_returns_none_without_fresh_data(self):
        assert csp.worst_case_per_source([libre(5.0, 120)], now=NOW) is None


# ═══════════════════════════════════════════════════════════════════════════
#  Rozpor mezi zdroji
# ═══════════════════════════════════════════════════════════════════════════

class TestDiscrepancy:
    def _detect(self, rows):
        return csp.detect_discrepancy(csp.latest_per_source(rows), now=NOW)

    def test_ordinary_difference_does_not_warn(self):
        """Dva CGM se běžně liší o desetiny až ~1 mmol/L. To NENÍ rozpor."""
        for delta in (0.2, 0.6, 1.0, 1.4):
            assert self._detect([libre(7.0, 0), dexcom(7.0 + delta, 1)]) is None, delta

    def test_task_example_libre_3_2_vs_dexcom_5_0_warns(self):
        d = self._detect([libre(3.2, 0), dexcom(5.0, 1)])
        assert d is not None
        assert d.lower.source_id == "libre_linkup"
        assert d.higher.source_id == "dexcom_share"
        assert d.delta == 1.8

    def test_relative_threshold_at_high_values(self):
        # 12,0 vs 13,5 = 1,5 mmol/L. Nad podlahou 1,7 by to neprošlo tak jako tak,
        # ale hlavně: relativně je to 12,5 % → v mezích obou přístrojů.
        assert self._detect([libre(12.0, 0), dexcom(13.5, 1)]) is None
        # 16,0 vs 18,2 = 2,2 mmol/L > podlaha 1,7, ale jen 13,75 % → relativní
        # část prahu (0,15 × 16,0 = 2,4) to drží pod hlášením.
        assert self._detect([libre(16.0, 0), dexcom(18.2, 1)]) is None
        # 12,0 vs 15,0 = 3,0 mmol/L (25 %) → rozpor.
        assert self._detect([libre(12.0, 0), dexcom(15.0, 1)]) is not None

    def test_far_apart_in_time_is_not_a_discrepancy(self):
        """Rozdíl se dá vysvětlit tím, že se glykémie mezitím pohnula."""
        assert self._detect([libre(3.2, 0), dexcom(5.0, 12)]) is None

    def test_stale_source_is_not_a_discrepancy(self):
        assert self._detect([libre(3.2, 0), dexcom(9.0, 40)]) is None

    def test_single_source_never_warns(self):
        assert self._detect([libre(3.2, 0), libre(9.0, 1)]) is None

    def test_selection_carries_the_discrepancy(self):
        sel = csp.select_current([libre(3.2, 0), dexcom(5.0, 1)], now=NOW)
        assert sel.discrepancy is not None
        payload = sel.discrepancy.to_json()
        assert payload["delta_mmol"] == 1.8
        assert payload["lower"]["value"] == 3.2

    def test_threshold_is_deliberately_looser_than_model_abstention(self):
        """Model se zdrží při 1,0; uživateli hlásíme až od 1,7 (jiná cena chyby)."""
        from services.cgm_data_contract import CgmDataContract  # noqa: F401

        assert csp.DISCREPANCY_FLOOR_MMOL > 1.0
