"""🔬 Dlaždice „Celá backendová sada" má TŘI stavy a zelená je jen prokazatelná.

⭐⭐ PROČ (23. 9. 2026): sada byla 19.–21. 9. červená a nikdo to nevěděl.
Potvrzenku `data/test_gate_status.json` psal skript od 22. 9. a ⛔ nikdo ji
nečetl. *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*

🪤 Past z 22. 9.: brána hlásila „✅ sesbíráno 0 testů" a byla zelená. Týž
výstup by přišel, kdyby se sada nesesbírala. ⇒ ``zelena: true`` s ``proslo``
pod dolní mezí je ❔, ⛔ ne ✅. *Naměřená 0 je VÝSLEDEK; chybějící údaj je
NEZNALOST.*
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from app.policy import TEST_GATE_MIN_PASSED, TEST_GATE_STALE_AFTER_HOURS
from app.test_gate_status import read_test_gate_status

TED = datetime(2026, 9, 23, 6, 0, tzinfo=timezone.utc)


def _potvrzenka(tmp_path: Path, *, pred_hodinami: float = 2.5, **prepis) -> Path:
    """Tvar 1:1 podle `docker/run-full-gate.sh` (klíče i `date --iso-8601=seconds`)."""
    kdy = (TED - timedelta(hours=pred_hodinami)).astimezone(timezone(timedelta(hours=2)))
    data = {
        "kdo": "docker/run-full-gate.sh",
        "kdy": kdy.isoformat(timespec="seconds"),
        "commit": "958c0eaf0123456789abcdef0123456789abcdef",
        "rezim": "plna",
        "zelena": True,
        "navratovy_kod": 0,
        "proslo": 2987,
        "padlo": 0,
        "chyb": 0,
        "preskoceno": 43,
        "sesbirano": 3030,
        "trvalo_s": 731,
        "cervene": [],
    }
    data.update(prepis)
    p = tmp_path / "test_gate_status.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


# ── ✅ zelená jen PROKAZATELNĚ ─────────────────────────────────────────────────


def test_cerstva_zelena_s_poctem_je_ok(tmp_path):
    r = read_test_gate_status(_potvrzenka(tmp_path), now=TED)
    assert r["state"] == "ok"
    assert r["reason"] == "fresh"
    assert r["proslo"] == 2987
    assert "2987 prošlo" in r["reason_label"]
    assert "958c0eaf" in r["reason_label"]


def test_prah_je_26_hodin_a_dolni_mez_100():
    """⛔ „Míň ❔" ⛔ NENÍ cíl. Práh 26 h = denní cyklus + 2 h; mez 100 = totéž
    číslo, které má `docker/run-full-gate.sh` u sběru."""
    assert TEST_GATE_STALE_AFTER_HOURS == 26.0
    assert TEST_GATE_MIN_PASSED == 100
    skript = (Path(__file__).parents[2] / "docker" / "run-full-gate.sh").read_text(encoding="utf-8")
    assert '"$POCET_SEBRANYCH" -lt 100' in skript


# ── 🪤 dolní mez počtů ────────────────────────────────────────────────────────


@pytest.mark.parametrize("proslo", [0, 1, 99])
def test_zelena_s_nulou_nebo_hrstkou_je_NEVIME(tmp_path, proslo):
    r = read_test_gate_status(_potvrzenka(tmp_path, proslo=proslo), now=TED)
    assert r["state"] == "unknown", "zelená bez prokazatelného počtu ⛔ nesmí být ✅"
    assert r["reason"] == "too_few"
    assert str(proslo) in r["reason_label"]
    assert "22. 9. 2026" in r["reason_label"]


def test_zelena_bez_pole_proslo_je_NEVIME(tmp_path):
    p = _potvrzenka(tmp_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    del data["proslo"]
    p.write_text(json.dumps(data), encoding="utf-8")
    r = read_test_gate_status(p, now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "too_few"


def test_bool_se_nepocita_jako_jeden_test(tmp_path):
    r = read_test_gate_status(_potvrzenka(tmp_path, proslo=True), now=TED)
    assert r["proslo"] is None
    assert r["state"] == "unknown"


# ── 🔴 červená ────────────────────────────────────────────────────────────────


def test_cervena_sada_je_error_a_vypise_jmena(tmp_path):
    r = read_test_gate_status(
        _potvrzenka(
            tmp_path,
            zelena=False,
            navratovy_kod=1,
            proslo=2980,
            padlo=6,
            chyb=1,
            cervene=["FAILED tests/test_rollup.py::test_dnes", "ERROR tests/test_export.py::test_id"],
        ),
        now=TED,
    )
    assert r["state"] == "error"
    assert r["reason"] == "red"
    assert "6 padlo" in r["reason_label"]
    assert r["cervene"] == ["FAILED tests/test_rollup.py::test_dnes", "ERROR tests/test_export.py::test_id"]
    assert "Nenasazovat" in r["reason_label"]


def test_cervena_s_nulou_proslych_je_porad_cervena(tmp_path):
    """Dolní mez platí pro ZELENOU. Červená s málo prošlými je pořád červená —
    to je výsledek, ⛔ ne neznalost."""
    r = read_test_gate_status(_potvrzenka(tmp_path, zelena=False, proslo=0, padlo=3), now=TED)
    assert r["state"] == "error"


# ── ❔ nevíme — a ⛔ nikdy zelená ──────────────────────────────────────────────


def test_chybejici_soubor_je_NEVIME(tmp_path):
    r = read_test_gate_status(tmp_path / "neni.json", now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "not_mounted"
    assert "redeploy.sh" in r["reason_label"]


def test_prazdny_soubor_je_NEVIME_ne_rozbity_json(tmp_path):
    """redeploy.sh zakládá potvrzenky PRÁZDNÉ, aby se daly mountnout."""
    p = tmp_path / "test_gate_status.json"
    p.write_text("", encoding="utf-8")
    r = read_test_gate_status(p, now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "empty"
    assert "cron 3:30" in r["reason_label"]


def test_rozbity_json_je_NEVIME(tmp_path):
    p = tmp_path / "test_gate_status.json"
    p.write_text("{nic", encoding="utf-8")
    r = read_test_gate_status(p, now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "unparseable"


@pytest.mark.parametrize("hodin", [26.01, 30, 72, 24 * 7])
def test_stara_zelena_je_NEVIME_ne_zelena(tmp_path, hodin):
    """⭐ I „soubor je starší než 26 h" = ❔ nevíme, ⛔ ne zelená."""
    r = read_test_gate_status(_potvrzenka(tmp_path, pred_hodinami=hodin), now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "stale"
    assert r["zelena"] is True, "co víme o POSLEDNÍM běhu, se nezahazuje"
    assert "26 h" in r["reason_label"]


def test_stara_cervena_je_taky_NEVIME(tmp_path):
    """Včerejší červená se dnes mohla opravit — stáří se testuje první."""
    r = read_test_gate_status(_potvrzenka(tmp_path, pred_hodinami=40, zelena=False), now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "stale"


def test_tesne_pod_prahem_je_jeste_ok(tmp_path):
    r = read_test_gate_status(_potvrzenka(tmp_path, pred_hodinami=25.9), now=TED)
    assert r["state"] == "ok"


def test_jen_sber_neni_plny_beh(tmp_path):
    r = read_test_gate_status(_potvrzenka(tmp_path, rezim="sber"), now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "not_full"


def test_budoucnost_je_NEVIME(tmp_path):
    r = read_test_gate_status(_potvrzenka(tmp_path, pred_hodinami=-5), now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "clock_skew"


# ── deník selhání povyšuje ❔ na 🔴 jen s důkazem ──────────────────────────────


def test_stara_potvrzenka_s_denikem_je_SELHALO_ne_nevime(tmp_path):
    denik = tmp_path / "test_gate_failures.json"
    denik.write_text(
        '{"failed_at":"2026-09-23T01:31:00Z","consecutive":3,'
        '"last_error":"docker není v PATH","script":"nightly-full-gate.sh"}\n',
        encoding="utf-8",
    )
    r = read_test_gate_status(_potvrzenka(tmp_path, pred_hodinami=50), failures_path=denik, now=TED)
    assert r["state"] == "error"
    assert r["reason"] == "failing"
    assert r["failures_count"] == 3
    assert "3×" in r["reason_label"]
    assert "docker není v PATH" in r["reason_label"]


def test_chybejici_potvrzenka_s_denikem_je_taky_SELHALO(tmp_path):
    denik = tmp_path / "test_gate_failures.json"
    denik.write_text('{"failed_at":"x","consecutive":1,"last_error":"chybí skript"}', encoding="utf-8")
    r = read_test_gate_status(tmp_path / "neni.json", failures_path=denik, now=TED)
    assert r["state"] == "error"
    assert r["reason"] == "failing"


@pytest.mark.parametrize("obsah", ['{"ok_at":"x","consecutive":0,"last_error":""}', "", "{rozbité"])
def test_denik_bez_dukazu_necha_NEVIME(tmp_path, obsah):
    """``consecutive`` 0 / chybí / rozbitý = ⛔ žádný důkaz ⇒ ❔ zůstává."""
    denik = tmp_path / "test_gate_failures.json"
    denik.write_text(obsah, encoding="utf-8")
    r = read_test_gate_status(_potvrzenka(tmp_path, pred_hodinami=50), failures_path=denik, now=TED)
    assert r["state"] == "unknown"
    assert r["reason"] == "stale"


def test_cerstva_potvrzenka_denik_nepotrebuje(tmp_path):
    """Deník se čte jen u ❔ — čerstvý výsledek je silnější než starý deník."""
    denik = tmp_path / "test_gate_failures.json"
    denik.write_text('{"failed_at":"x","consecutive":9,"last_error":"staré"}', encoding="utf-8")
    r = read_test_gate_status(_potvrzenka(tmp_path), failures_path=denik, now=TED)
    assert r["state"] == "ok"


# ── zapojení: konfigurace, mount, šablona ─────────────────────────────────────


def test_config_ma_obe_cesty():
    """G-2 (19. 11. 2026): veřejná půlka původního ``test_config_ma_obe_cesty_a_redeploy_je_mountuje``;
    kontrola mountu v soukromém deploy/redeploy.sh je v test_nocni_sada_tri_stavy_soukrome_2026_11_19.py."""
    from app.config import DashboardSettings

    s = DashboardSettings()
    assert s.test_gate_status_path == "/data/test_gate_status.json"
    assert s.test_gate_failures_path == "/data/test_gate_failures.json"


def test_sablona_system_kartu_kresli_a_ma_jeden_odznak():
    sablona = (Path(__file__).parents[1] / "app" / "templates" / "system.html").read_text(encoding="utf-8")
    assert "sources.test_gate" in sablona
    assert "Celá backendová sada" in sablona
    # ⛔ Jeden odznak na kartu: jen řádek se stářím nese `state`, ostatní `none`.
    karta = sablona.split("aria-label=\"Noční běh celé testovací sady\"")[1].split("</section>")[0]
    assert karta.count("tg.state or 'unknown'") == 1


def test_petice_potvrzenek_zustala_netknuta():
    """⚠️ Dlaždice je ZÁMĚRNĚ mimo `snapshot` i mimo webhooky: karta ano,
    poplach v noci ne — to je rozhodnutí majitele, ⛔ ne vedlejší účinek."""
    alerting = (Path(__file__).parents[1] / "app" / "alerting.py").read_text(encoding="utf-8")
    assert 'for component in ("backup", "backup_nas", "server_backup", "cert", "cleanup")' in alerting
    assert "test_gate" not in alerting
