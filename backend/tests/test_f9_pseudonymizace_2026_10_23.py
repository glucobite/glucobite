"""F9 (23. 10. 2026) — pseudonymizace: posun kalendáře, čas dne, letní čas, ``event_uid``.

⭐ Dnes spadne (``services/donation`` neexistuje) → po implementaci projde.
Bez DB (čisté funkce).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from services.donation.identita import (
    Tajemstvi,
    dukaz_odvolani,
    event_uid,
    vygeneruj_odvolaci_kod,
    vygeneruj_posun,
)
from services.donation.model import D_GLUKOZA, DenniZaznam, ExportniModel, Udalost
from services.donation.pseudonym import (
    offset_min,
    pcas,
    posun_den,
    pseudonymizuj,
)

PRAHA = ZoneInfo("Europe/Prague")
ZONY = [(None, "Europe/Prague")]
POSUN = -7 * 300  # 2100 dní zpět


def _tajemstvi(posun: int = POSUN) -> Tajemstvi:
    return Tajemstvi(b"k" * 32, posun, "AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-GGGG-HHHH")


def test_posun_je_nasobek_7_a_1_az_10_let_zpet_2026_10_23():
    for _ in range(2000):
        p = vygeneruj_posun()
        assert p % 7 == 0
        assert -7 * 520 <= p <= -7 * 52


def test_cas_dne_a_den_v_tydnu_zustavaji_2026_10_23():
    t = datetime(2026, 7, 14, 5, 12, 33, tzinfo=timezone.utc)  # 07:12:33 v Praze (léto)
    c = pcas(t, POSUN, ZONY)
    puvodni_mistni = t.astimezone(PRAHA)
    posunuty = datetime.fromisoformat(c.iso)
    assert posunuty.strftime("%H:%M:%S") == puvodni_mistni.strftime("%H:%M:%S")
    assert posunuty.weekday() == puvodni_mistni.weekday()
    assert (puvodni_mistni.date() - posunuty.date()).days == -POSUN
    assert c.offset == 120
    assert c.ms == int((t + timedelta(days=POSUN)).timestamp() * 1000)


def test_dst_offset_skutecny_v_okamziku_udalosti_2026_10_23():
    """Přechod 25. 10. 2026 03:00 → 02:00 (+120 → +60)."""
    pred = datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc)   # 02:30 CEST
    po = datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc)     # 02:30 CET
    assert offset_min(PRAHA, pred) == 120
    assert offset_min(PRAHA, po) == 60
    c1, c2 = pcas(pred, POSUN, ZONY), pcas(po, POSUN, ZONY)
    assert (c1.offset, c2.offset) == (120, 60)
    # ⭐ Rozestup přes přechod času je přesný (v UTC), ⛔ ne místní rozdíl 0 h.
    assert c2.ms - c1.ms == 3600 * 1000
    # Místní čas dne obou zůstává 02:30 (H4).
    assert c1.iso[11:16] == "02:30" and c2.iso[11:16] == "02:30"


def test_denni_zaznam_posouva_jen_datum_2026_10_23():
    assert posun_den(date(2026, 3, 1), -7) == "2026-02-22"


def test_event_uid_stabilni_a_ruzny_podle_klice_2026_10_23():
    k = b"x" * 32
    a = event_uid(k, "glucose_readings", 42)
    assert a == event_uid(k, "glucose_readings", 42)  # další balíček = stejné UID
    assert re.fullmatch(r"[0-9a-f]{32}", a)
    assert a != event_uid(k, "glucose_readings", 43)
    assert a != event_uid(k, "insulin_doses", 42)
    assert a != event_uid(b"y" * 32, "glucose_readings", 42)  # nový dárce = jiné UID


def test_odvolaci_kod_format_a_dukaz_2026_10_23():
    kod = vygeneruj_odvolaci_kod()
    assert re.fullmatch(r"[A-Z2-7]{4}(-[A-Z2-7]{4}){7}", kod)
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", dukaz_odvolani(kod))
    assert dukaz_odvolani(kod) != dukaz_odvolani(vygeneruj_odvolaci_kod())


def test_pseudonymizace_je_cista_a_stabilni_2026_10_23():
    t = datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)
    m = ExportniModel(kategorie={"glucose": True}, zony=ZONY)
    m.udalosti.append(Udalost(D_GLUKOZA, "glucose_readings", 1, t, {"value": 6.4}))
    m.denni.append(DenniZaznam("garmin", "garmin_daily_data", 9, date(2026, 1, 5), {"steps": 1}))
    a, b = pseudonymizuj(m, _tajemstvi()), pseudonymizuj(m, _tajemstvi())
    assert a.udalosti[0].uid == b.udalosti[0].uid
    assert a.udalosti[0].cas == b.udalosti[0].cas
    assert m.udalosti[0].t_utc == t  # ⛔ vstup se nemění
    assert a.denni[0].den == (date(2026, 1, 5) + timedelta(days=POSUN)).isoformat()
