"""⭐ B20.2 (3. 10. 2026, runbook B20.2, M-107): JEDNA definice noci.

Noc = 00:00–05:59 (mezinárodní konsenzus), pozdní večer 22:00–23:59 zvlášť
(`services.denni_okna`). Epizody VŽDY z `services.cgm_epizody` (B20.1);
epizoda přes půlnoc patří do okna, kde ZAČALA, s „(přes půlnoc)".

Každý test „dnes spadne → po opravě projde" — modelové situace z runbooku:

  | hypo        | dnes                              | nově                                 |
  |-------------|-----------------------------------|--------------------------------------|
  | 23:20–23:50 | tabulka „noční 0", karta „noc 1×" | Pozdní večer 1, Noc 0 — všude stejně |
  | 00:10–00:40 | tabulka 1, karta 1                | Noc 1                                |
  | 23:50–00:30 | podle místa 0 nebo 1              | Pozdní večer 1 „(přes půlnoc)", Noc 0|

Bez DB (čisté funkce + `_build_html`). Časy jsou pražské letní (UTC+2).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from routers import export_report as er
import routers.report_html as rh
from services import activity_glucose_service as ags
from services import denni_okna
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc


def _lokalne(h: int, m: int, den: int = 15) -> datetime:
    """Pražský letní čas (CEST = UTC+2) jako UTC instant; den 15. 7. 2026."""
    return datetime(2026, 7, den, h, m, tzinfo=UTC) - timedelta(hours=2)


def _rada(od: datetime, do: datetime, nizko_od: datetime, nizko_do: datetime,
          nizko: float = 3.5, jinak: float = 6.0) -> list:
    """Dexcom po 5 min v [od, do]; hodnota ``nizko`` v [nizko_od, nizko_do]."""
    out = []
    t = od
    while t <= do:
        v = nizko if nizko_od <= t <= nizko_do else jinak
        out.append(SimpleNamespace(timestamp=t, value=v))
        t += timedelta(minutes=5)
    return out


def _model(h1, m1, h2, m2):
    """Řada 21:00 (15. 7.) → 03:00 (16. 7.) s hypem [h1:m1, h2:m2] 15. 7. lokálně."""
    return _rada(_lokalne(21, 0), _lokalne(3, 0, den=16),
                 _lokalne(h1, m1), _lokalne(h2, m2))


# ═════════════════════════════════════════════════════════════════════════════
# Jedna konstanta
# ═════════════════════════════════════════════════════════════════════════════

def test_noc_je_00_az_05_59_vsude_2026_10_03():
    """Dnes spadne: modul `denni_okna` neexistuje, semafor má „Noc 22–06",
    TAR epizoda ve 23:00 je „noční", aktivita má noc 23:00–06:00."""
    assert denni_okna.NOC == (0, 6)
    assert denni_okna.POZDNI_VECER == (22, 24)
    assert [h for h in range(24) if denni_okna.je_noc(h)] == [0, 1, 2, 3, 4, 5]
    assert [h for h in range(24) if denni_okna.je_pozdni_vecer(h)] == [22, 23]
    # bloky dne z jedné tabulky: pokrývají 24 h bez překryvu, „noc" = NOC
    pokryti = [denni_okna.blok_dne(h) for h in range(24)]
    assert pokryti.count("noc") == 6 and pokryti.count("pozdni_vecer") == 2
    assert pokryti.count("rano") == 6 and pokryti.count("odpoledne") == 6
    assert pokryti.count("vecer") == 4
    # semafory reportu čtou tutéž tabulku
    bloky = er._calc_hypo_risk_blocks([], days=14)
    assert [(b["label"], b["hours"]) for b in bloky] == [
        ("Noc", "00–06"), ("Ráno", "06–12"), ("Odpoledne", "12–18"),
        ("Večer", "18–22"), ("Pozdní večer", "22–24")]
    assert [b["label"] for b in er._calc_tar_risk_blocks([])] == [b["label"] for b in bloky]
    # bazál v noci (B21.3) čte tutéž konstantu
    assert er.NOC_KONEC_HODINA == denni_okna.NOC[1]
    # pozdní hypo po aktivitě: 23:30 už NENÍ noc, 00:30 je
    assert ags._is_nocturnal(datetime(2026, 7, 15, 23, 30)) is False
    assert ags._is_nocturnal(datetime(2026, 7, 16, 0, 30)) is True
    # TAR epizoda 23:00–23:40 lokálně = pozdní večer, ne noc
    rows = _rada(_lokalne(22, 0), _lokalne(23, 59), _lokalne(23, 0), _lokalne(23, 40),
                 nizko=12.0)
    tar = er._detect_tar_episodes(rows, tir_high=10.0)
    assert len(tar) == 1
    assert tar[0]["nocturnal"] is False and tar[0]["pozdni_vecer"] is True


# ═════════════════════════════════════════════════════════════════════════════
# Modelové situace — epizoda podle začátku, všude stejně
# ═════════════════════════════════════════════════════════════════════════════

def _okna(rows):
    ev = er.detect_hypo_events(rows)
    noc = er._calc_night_safety(rows, [], denni_okna.NOC, ev)
    vecer = er._calc_night_safety(rows, [], denni_okna.POZDNI_VECER, ev)
    return ev, noc, vecer


def test_hypo_23_20_je_pozdni_vecer_ne_noc_2026_10_03():
    """Dnes spadne: karta „Noc 22–06" počítala hypo 23:20 jako noční (1×)."""
    rows = _model(23, 20, 23, 50)
    ev, noc, vecer = _okna(rows)
    assert len(ev) == 1
    assert ev[0]["nocturnal"] is False and ev[0]["pozdni_vecer"] is True
    assert ev[0]["pres_pulnoc"] is False
    assert noc["hypo_clusters"] == 0
    assert vecer["hypo_clusters"] == 1
    # semafor bloků: Pozdni vecer 1, Noc 0 (dřív Noc 22–06: 1)
    bl = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}
    assert bl["Pozdní večer"]["hypo_count"] == 1 and bl["Noc"]["hypo_count"] == 0
    assert rh._hypo_okno_label(ev[0]) == "L1 Pozdní večer"


def test_hypo_00_10_je_noc_2026_10_03():
    # řada 21:00–03:00, hypo 00:10–00:40 (16. 7.)
    rows = _rada(_lokalne(21, 0), _lokalne(3, 0, den=16),
                 _lokalne(0, 10, den=16), _lokalne(0, 40, den=16))
    ev, noc, vecer = _okna(rows)
    assert len(ev) == 1 and ev[0]["nocturnal"] is True
    assert noc["hypo_clusters"] == 1 and vecer["hypo_clusters"] == 0
    bl = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}
    assert bl["Noc"]["hypo_count"] == 1 and bl["Pozdní večer"]["hypo_count"] == 0
    assert rh._hypo_okno_label(ev[0]) == "L1 Noc"


def test_epizoda_pres_pulnoc_podle_zacatku_2026_10_03():
    """Dnes spadne: 23:50–00:30 — tabulka 0 (začátek 23 h), karta 22–06 1×,
    žádná poznámka „přes půlnoc". Nově Pozdní večer 1 „(přes půlnoc)", Noc 0."""
    rows = _rada(_lokalne(21, 0), _lokalne(3, 0, den=16),
                 _lokalne(23, 50), _lokalne(0, 30, den=16))
    ev, noc, vecer = _okna(rows)
    assert len(ev) == 1
    assert ev[0]["pozdni_vecer"] is True and ev[0]["nocturnal"] is False
    assert ev[0]["pres_pulnoc"] is True
    assert vecer["hypo_clusters"] == 1 and vecer["hypo_pres_pulnoc"] == 1
    assert noc["hypo_clusters"] == 0
    # nejnižší čtení noci 00:00–00:30 je pořád vidět (min z čtení okna)
    assert noc["min_cgm"] == 3.5
    assert rh._hypo_okno_label(ev[0]) == "L1 Pozdní večer (přes půlnoc)"
    assert denni_okna.okno_epizody(datetime(2026, 7, 15, 23, 50),
                                   datetime(2026, 7, 16, 0, 30)) == {
        "okno": "pozdni_vecer", "pres_pulnoc": True}


def test_nocni_bezpecnost_epizody_z_jedine_definice_2026_10_03():
    """Stráž: noční karta počítá TYTÉŽ epizody jako tabulka hyp (B20.1 —
    šumové 4,0 uprostřed hypa epizodu nerozdělí). Dřív vlastní „shluky"
    22–06 se slučováním do 30 min; teď jedna definice ⇒ počet = tabulka."""
    rows = _rada(_lokalne(0, 0, den=16), _lokalne(4, 0, den=16),
                 _lokalne(1, 0, den=16), _lokalne(1, 40, den=16))
    for r in rows:
        if r.timestamp == _lokalne(1, 20, den=16):
            r.value = 4.0
    ev, noc, _v = _okna(rows)
    assert noc["hypo_clusters"] == len(ev) == 1


# ═════════════════════════════════════════════════════════════════════════════
# Report — karta se dvěma pojmenovanými okny + denní karta podle epizody
# ═════════════════════════════════════════════════════════════════════════════

def _data(adv_extra):
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 70.0}
    adv.update(adv_extra)
    return er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=70.0, tbr1_percent=4.0, tbr2_percent=0.5, tar1_percent=26.0,
            tar2_percent=3.0, below_target_percent=4.0, total_readings=4032,
            avg_glucose=7.5, sensor_active_percent=95.0, gmi_percent=6.6),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=14, valid_days=14, days_with_data=14),
        advanced=adv,
    )


def _render(data, locale="cs") -> str:
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _adv_pres_pulnoc():
    rows = _rada(_lokalne(21, 0), _lokalne(3, 0, den=16),
                 _lokalne(23, 50), _lokalne(0, 30, den=16))
    ev, noc, vecer = _okna(rows)
    nb = er._calc_block_stats(rows, *denni_okna.NOC)
    nb.update(noc)
    vb = er._calc_block_stats(rows, *denni_okna.POZDNI_VECER)
    vb.update(vecer)
    db_ = er._calc_block_stats(rows, *denni_okna.DEN_BEZ_POZDNIHO_VECERA)
    return {"night_stats": nb, "late_evening_stats": vb, "day_stats": db_,
            "hypo_events": ev, "hypo_count": len(ev),
            "hypo_nocturnal": sum(1 for e in ev if e["nocturnal"]),
            "hypo_level2": 0}


def test_karta_ukazuje_dve_pojmenovana_okna_2026_10_03():
    """Dnes spadne: karta „Noc (22:00–06:00)" jako jedno okno."""
    h = _render(_data(_adv_pres_pulnoc()))
    assert "Noc (22:00&#8211;06:00)" not in h
    assert "Noční blok 22:00&#8211;06:00" not in h
    assert "&#127750; Pozdní večer 22:00&#8211;23:59</div>" in h
    assert "&#127769; Noc 00:00&#8211;05:59 (mezinárodní definice)</div>" in h
    assert "Den (06:00&#8211;21:59)</div>" in h
    # 🟡 D8-2 (6. 10. 2026, S5-91 / T-15): za „…podle mezinarodniho konsenzu"
    # stojí citace L4-02; věta jinak beze změny.
    assert "podle mezinárodního konsenzu. Pozdní večer" not in h
    assert re.search(r"Noc = 00:00&#8211;05:59 podle mezinárodního konsenzu"
                     r"<sup class=\"cit\"[^>]*>\[\d+\]</sup>\. Pozdní večer "
                     r"ukazujeme zvlášť, protože sem padají hypa po večeři a večerní dávce\.", h)
    # tabulka epizod: pozdní večer 1× (1× přes půlnoc), noc 0×
    i = h.index("<th>Časové okno</th>")
    tab = h[i:h.index("</table>", i)]
    vecer_radek = tab[tab.index("Pozdní večer 22:00"):tab.index("Noc 00:00")]
    noc_radek = tab[tab.index("Noc 00:00"):]
    assert ">1&#215;</b> (1&#215; přes půlnoc)" in vecer_radek
    assert ">0&#215;</b>" in noc_radek
    # tabulka hyp: štítek okna podle začátku
    assert "L1 Pozdní večer (přes půlnoc)" in h
    assert "Pozdní večer: <b>1</b>" in h


def test_karta_anglicky_bez_cestiny_2026_10_03():
    h = _render(_data(_adv_pres_pulnoc()), locale="en")
    assert "Late evening 22:00&#8211;23:59" in h
    assert "Night 00:00&#8211;05:59 (international definition)" in h
    # 🟡 D8-2 (6. 10. 2026, S5-91): citace L4-02 mezi „consensus" a tečkou.
    assert "according to the international consensus. Late" not in h
    assert re.search(r"Night = 00:00&#8211;05:59 according to the international consensus"
                     r"<sup class=\"cit\"[^>]*>\[\d+\]</sup>\. Late evening", h)
    assert "across midnight" in h
    assert _czech_hits(h) == []


def test_starsi_cache_bez_pozdniho_vecera_je_bez_dat_ne_nula_2026_10_03():
    """DK11: data reportu bez `late_evening_stats` (cache před B20.2) ⇒
    „bez dat", ne „0,0 %"."""
    adv = _adv_pres_pulnoc()
    adv.pop("late_evening_stats")
    h = _render(_data(adv))
    i = h.index("&#127750; Pozdní večer 22:00&#8211;23:59</div>")
    assert "&#8212; bez dat</div>" in h[i:i + 200]


def test_denni_karta_hypo_podle_epizody_2026_10_03():
    """Dnes spadne: jedno čtení 3,5 mezi 6,0 dalo kartě „⚠ hypo" (any < 3,9),
    i když tabulka hyp (epizody) hypo neměla."""
    jedno = [6.0, 6.0, 3.5, 6.0, 6.0]
    k = er._denni_karta_hypo([], jedno)
    assert k == {"has_hypo": False, "has_severe_hypo": False,
                 "low_without_episode": True}
    # epizoda úrovně 1 ⇒ hypo, ne závažné (jedno čtení 2,9 úroveň nemění)
    k2 = er._denni_karta_hypo([{"level": 1}], [3.5, 2.9, 3.6])
    assert k2 == {"has_hypo": True, "has_severe_hypo": False,
                  "low_without_episode": False}
    assert er._denni_karta_hypo([{"level": 2}], [2.8])["has_severe_hypo"] is True
    assert er._denni_karta_hypo([], [6.0])["low_without_episode"] is False
    # renderer zná nový stav
    h = _render(_data({}))
    assert "d.low_without_episode?" in h
    assert "krátce pod 3,9 (bez epizody)" in h
