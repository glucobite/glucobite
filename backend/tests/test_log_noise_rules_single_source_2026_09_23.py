"""⭐ „Tohle není chyba" žije na JEDNOM místě (2026-09-23).

PROČ EXISTUJE
-------------
Do 23. 9. 2026 měl seznam jmenovitých výjimek ze sběru chyb DVA opisy:

  * ``backend/utils/logging_telemetry.py`` — ``_NOISE_FILTER_RULES`` (filtr
    telemetrie: logger + začátek zprávy),
  * ``scripts/health-check.ps1`` — natvrdo ``grep -v 'error reading bcrypt
    version'`` v počítání traceback/critical z docker logu.

Dva opisy téhož se vždycky rozejdou. Při sjednocení (23. 9.) byly oba seznamy
VĚCNĚ shodné (jedno pravidlo: passlib × bcrypt), lišily se jen délkou
podřetězce — health-check měl kratší ``error reading bcrypt version``, backend
celé ``(trapped) error reading bcrypt version``. Sjednoceno na DELŠÍ tvar
(= průnik: vylučuje se jen to, co vylučovala OBĚ měřidla; nic se nepřestalo
hlásit).

Od teď je zdroj jediný: ``backend/utils/log_noise_rules.json``. Backend ho
načte při importu, health-check při startu; oba mají FAIL-SAFE „soubor chybí
⇒ vylučuje se NIC a řekne se to".

CO TAHLE SADA HLÍDÁ
-------------------
  A  Backend čte pravidla Z TOHO SOUBORU (paměťový seznam == JSON)
  B  Pravidlo passlib × bcrypt tam JE (nic se sjednocením nepřestalo filtrovat)
  C  health-check.ps1 NEMÁ vlastní opis (žádný text výjimky v kódu, jen
     odkaz na JSON) a zůstává čisté ASCII
  D  Fail-safe: chybějící / rozbitý / nebezpečný JSON ⇒ ŽÁDNÁ pravidla + důvod
  E  Tvar, který health-check z JSON skládá (``grep -vF -e '<prefix>'``),
     opravdu vyloučí passlib a NEvyloučí skutečný traceback (běží jen tam,
     kde je ``bash`` + ``grep``)

Testy NEVYŽADUJÍ PostgreSQL.

    cd backend && python -m pytest \
        tests/test_log_noise_rules_single_source_2026_09_23.py -q
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import utils.logging_telemetry as tel

_KOREN = Path(__file__).resolve().parents[2]
_JSON = _KOREN / "backend" / "utils" / "log_noise_rules.json"
# G-2 (19. 11. 2026): oddíl C (test_c_health_check_* a _ps1_kod) -> test_log_noise_rules_single_source_soukrome_2026_11_19.py
# (čtou soukromý scripts/health-check.ps1, veřejný export je nenese).

# Pravidlo, které existovalo v OBOU opisech před sjednocením. ⛔ Kdyby zmizelo,
# telemetrie i health-check by zase začaly hlásit 33× za 4 dny neškodný start.
_PASSLIB = (
    "passlib_bcrypt_version",
    "passlib.handlers.bcrypt",
    "(trapped) error reading bcrypt version",
)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


def _json_rules() -> list[dict]:
    assert _JSON.exists(), f"⛔ Chybí {_JSON.relative_to(_KOREN)} — jediný zdroj výjimek"
    doc = json.loads(_JSON.read_text(encoding="utf-8"))
    return doc["rules"]


# ═══════════════════════════════════════════════════════════════════════════
# A — BACKEND ČTE Z JSON
# ═══════════════════════════════════════════════════════════════════════════

def test_a_backend_rules_equal_the_json_file():
    """Paměťový seznam je PŘESNĚ to, co je v souboru — ani víc, ani míň."""
    expected = tuple((r["id"], r["logger"], r["message_prefix"]) for r in _json_rules())
    assert tel._NOISE_RULES_ERROR is None, f"⛔ backend seznam nenačetl: {tel._NOISE_RULES_ERROR}"
    assert tel._NOISE_FILTER_RULES == expected


def test_a_pipeline_status_reports_the_source():
    """Dohled musí vidět, KOLIK pravidel žije — „noise_filtered: 0" jinak
    nerozliší „jev zmizel" od „filtr se nenačetl"."""
    status = tel.pipeline_status()
    assert status["noise_rules_loaded"] == len(_json_rules())
    assert status["noise_rules_error"] is None


# ═══════════════════════════════════════════════════════════════════════════
# B — NIC SE SJEDNOCENÍM NEPŘESTALO FILTROVAT
# ═══════════════════════════════════════════════════════════════════════════

def test_b_passlib_rule_survived_the_merge():
    assert _PASSLIB in tel._NOISE_FILTER_RULES


def test_b_every_json_rule_is_named_specific_and_justified():
    """Tři tvrdá pravidla ze záhlaví `logging_telemetry.py`, teď nad JSONem."""
    ids = set()
    for r in _json_rules():
        assert set(r) >= {"id", "logger", "message_prefix", "reason"}, r
        assert r["id"] not in ids
        ids.add(r["id"])
        assert " " not in r["logger"]
        assert len(r["message_prefix"]) >= 10, f"příliš obecný filtr: {r['message_prefix']!r}"
        assert len(r["reason"].strip()) >= 40, f"pravidlo {r['id']} nemá zdůvodnění"
        # Vzor jde na server do bash v jednoduchých uvozovkách a přes ssh
        # v CP1250 — apostrof / nový řádek / diakritika by rozbily měřidlo.
        assert "'" not in r["message_prefix"] and "\n" not in r["message_prefix"]
        assert all(ord(z) < 128 for z in r["message_prefix"])


# ═══════════════════════════════════════════════════════════════════════════
# C — HEALTH-CHECK NEMÁ VLASTNÍ OPIS
# ═══════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════
# D — FAIL-SAFE LOADERU V BACKENDU
# ═══════════════════════════════════════════════════════════════════════════

def test_d_missing_file_means_no_rules_and_a_reason(tmp_path):
    rules, err = tel._load_noise_rules(str(tmp_path / "neexistuje.json"))
    assert rules == ()
    assert err and "FileNotFoundError" in err


def test_d_broken_json_means_no_rules_and_a_reason(tmp_path):
    p = tmp_path / "rozbity.json"
    p.write_text("{'rules': [", encoding="utf-8")
    rules, err = tel._load_noise_rules(str(p))
    assert rules == ()
    assert err


@pytest.mark.parametrize(
    "rule, duvod",
    [
        ({"id": "ok_rule", "logger": "x.y", "message_prefix": "short"}, "obecný"),
        ({"id": "Bad Id", "logger": "x.y", "message_prefix": "dost dlouhý text"}, "id"),
        ({"id": "ok_rule", "logger": "x y", "message_prefix": "dost dlouhý text"}, "logger"),
        ({"id": "ok_rule", "logger": "x.y", "message_prefix": "it's got an apostrophe"}, "apostrof"),
    ],
)
def test_d_one_bad_rule_disables_the_whole_list(tmp_path, rule, duvod):
    """⛔ Vadný soubor = ŽÁDNÁ pravidla, ne „ta dobrá" — poloviční seznam by
    v backendu polykal jinak než v health-checku."""
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"rules": [dict(_rule(_PASSLIB)), rule]}), encoding="utf-8")
    rules, err = tel._load_noise_rules(str(p))
    assert rules == (), f"prošlo i s vadným pravidlem ({duvod})"
    assert err


def test_d_the_filter_itself_still_works_with_loaded_rules():
    """Regrese: pravidlo z JSON opravdu zabere (a jen na přesný logger)."""
    tel.collector.reset()
    tel.telemetry_processor(None, "warning", {
        "logger": "passlib.handlers.bcrypt",
        "event": "(trapped) error reading bcrypt version — detail",
        "exception": "Traceback (most recent call last):\nAttributeError: __about__",
    })
    assert tel.collector.pending() == 0
    assert tel.collector.status()["noise_filter_rules"] == {"passlib_bcrypt_version": 1}
    tel.telemetry_processor(None, "warning", {
        "logger": "services.auth",
        "event": "(trapped) error reading bcrypt version",
        "error_class": "AttributeError",
    })
    assert tel.collector.pending() == 1
    tel.collector.reset()


def _rule(t: tuple) -> dict:
    return {"id": t[0], "logger": t[1], "message_prefix": t[2]}


# ═══════════════════════════════════════════════════════════════════════════
# E — TVAR, KTERÝ SKLÁDÁ HEALTH-CHECK, FUNGUJE V GREPU
# ═══════════════════════════════════════════════════════════════════════════

_LOG = (
    "glucobite  | WARNI [passlib.handlers.bcrypt] (trapped) error reading bcrypt version "
    "Traceback (most recent call last): AttributeError: module 'bcrypt' has no attribute '__about__'\n"
    "glucobite  | ERROR [routers.export_report] report.section_degraded Traceback (most recent call last):\n"
    "glucobite  | INFO  [main] startup complete\n"
    "glucobite  | CRITICAL [tasks.cgm] poller dead\n"
)


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("grep") is None,
                    reason="bash/grep není k dispozici (Windows bez WSL/Git Bash)")
def test_e_grep_built_from_json_excludes_passlib_and_keeps_real_errors(tmp_path):
    """Stejná trubka jako v health-check.ps1 (`grep -iE 'traceback|critical'`
    + `grep -vF -e '<prefix>'`), jen nad ukázkovým logem místo `docker compose logs`."""
    log = tmp_path / "log.txt"
    log.write_text(_LOG, encoding="utf-8")
    vyloucit = "".join(f" -e '{r['message_prefix']}'" for r in _json_rules())
    chyby = subprocess.run(
        ["bash", "-c", f"cat '{log}' | grep -iE 'traceback|critical' | grep -vF{vyloucit} | wc -l ; true"],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    assert chyby == "2", f"čekáno 2 skutečné chyby (traceback + critical), grep dal {chyby!r}"
    zname = subprocess.run(
        ["bash", "-c", f"cat '{log}' | grep -iE 'traceback|critical' | grep -cF -e '{_PASSLIB[2]}'"],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    assert zname == "1"
    # Fail-safe tvar: prázdná značka ⇒ bez `-v` ⇒ passlib se počítá taky (= hlásí se víc).
    vse = subprocess.run(
        ["bash", "-c", f"cat '{log}' | grep -iE 'traceback|critical' | wc -l ; true"],
        capture_output=True, text=True, check=False,
    ).stdout.strip()
    assert vse == "3"
