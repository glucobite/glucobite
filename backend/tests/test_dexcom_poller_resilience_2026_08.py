"""Serverový Dexcom poller nesmí umřít na JEDNOM vadném čtení (2026-08-30).

## Proč tenhle soubor vznikl

Hlášení z provozu: „nechodí notifikace, a jak apku zapnu, hodnoty se stáhnou
a notifikace dorazí se zpožděním" — u uživatele, který má JEDINÝ CGM zdroj
(Dexcom, Libre vypnuté).

Pro takového uživatele nemá telefon LLU creds, takže background smyčka
(``mobile/lib/core/services/background_cgm_service._bgSyncCGM``) CGM data
NETAHÁ ze senzoru, ale ze SERVERU (``GET /glucose/readings/``). Serverový
poller je tedy JEDINÝ dodavatel dat pro noční alarmy, když je appka zavřená.

Od 2026-08-28 má ``GlucoseReadingItem`` schémový validátor „razítko nesmí být
víc než 15 min v budoucnu" (``schemas/glucose.MAX_FUTURE_GLUCOSE_SKEW``).
``_readings_to_items`` ale konstruovalo schéma MIMO ``try`` — jedno čtení
s vadným razítkem tedy vyhodilo ``ValidationError`` z celé funkce,
``tasks/dexcom_sync._sync_user`` ji spolkl jako ``dexcom.tick.error`` a
**zahodil CELÝ tik i se všemi validními hodnotami**. A protože Share vrací tatáž
data i příště, opakovalo by se to donekonečna → server by přestal dostávat
Dexcom data → alarmy na pozadí by v noci mlčely. Libre poller tuhle pojistku
má od začátku (``libre_link_up_poller``), Dexcom ne.

Testy jsou čistě funkční (žádná DB) — ``_readings_to_items`` je staticmethod.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from services.dexcom_share_service import DexcomShareService


class _FakeReading:
    """Minimální náhrada pydexcom ``GlucoseReading``."""

    def __init__(self, dt: datetime, mmol: float, mgdl: float | None = None,
                 trend_direction: str = "Flat"):
        self.datetime = dt
        self.mmol_l = mmol
        # ⭐ 27. 10. 2026 (jedna konstanta 18,0): hodnota se počítá z mg/dL ⇒
        # falešné čtení musí mít mg/dL KONZISTENTNÍ s mmol (dřív pevných 100
        # vedle libovolného mmol). Bez mmol ⇒ bez mg/dL („bez hodnoty").
        if mgdl is None and mmol is not None:
            mgdl = mmol * 18.0
        self.value = mgdl
        self.trend_direction = trend_direction


def _utc(minutes_from_now: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes_from_now)


def test_future_reading_is_dropped_not_fatal():
    """Jedno razítko z budoucna → zahodí se JEN ono, tik pokračuje."""
    raw = [
        _FakeReading(_utc(-10), 5.4),
        _FakeReading(_utc(+120), 6.1),   # rozbité hodiny přijímače
        _FakeReading(_utc(-5), 5.6),
    ]

    items, extras = DexcomShareService._readings_to_items(raw)

    assert len(items) == 2, "validní čtení musí projít, i když jedno je vadné"
    assert [round(i.value, 2) for i in items] == [5.4, 5.6]
    assert len(extras) == len(items), "metadata musí zůstat zarovnaná k položkám"


def test_all_readings_in_future_yields_empty_not_exception():
    """Systematický posun (celý Share vrací budoucnost) = prázdný výsledek.

    Prázdno je pro volajícího normální stav (``sync_from_db`` na něj umí
    reagovat), ZATÍMCO výjimka zabije tik i všechny další uživatele v pořadí.
    """
    raw = [_FakeReading(_utc(+60), 5.0), _FakeReading(_utc(+65), 5.2)]

    items, extras = DexcomShareService._readings_to_items(raw)

    assert items == []
    assert extras == []


def test_small_clock_skew_still_accepted():
    """Drobný předstih (pár minut) je běžný — NESMÍ se zahazovat."""
    raw = [_FakeReading(_utc(+2), 7.3)]

    items, _ = DexcomShareService._readings_to_items(raw)

    assert len(items) == 1, "2 min napřed je normální provoz, ne chyba"


def test_out_of_range_and_missing_fields_still_skipped():
    """Původní chování (rozsah, chybějící pole) zůstalo beze změny."""
    raw = [
        _FakeReading(_utc(-1), 0.2),      # pod rozsahem schématu
        _FakeReading(_utc(-2), 99.0),     # nad rozsahem schématu
        _FakeReading(None, 5.5),          # bez razítka
        _FakeReading(_utc(-3), None),     # bez hodnoty
        _FakeReading(_utc(-4), 5.9),      # jediný validní
    ]

    items, extras = DexcomShareService._readings_to_items(raw)

    assert len(items) == 1
    assert round(items[0].value, 2) == 5.9
    assert len(extras) == 1


def test_idempotency_key_unchanged():
    """Klíč musí zůstat ``dexcom_<epoch_s>`` — mobil i server na něm dedupují."""
    ts = _utc(-7)
    items, _ = DexcomShareService._readings_to_items([_FakeReading(ts, 6.0)])

    assert items[0].idempotency_key == f"dexcom_{int(ts.timestamp())}"
    assert items[0].source == "dexcom_share"
