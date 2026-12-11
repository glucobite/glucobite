"""#192 / OPS vlna 0 — startup kontrola vendorovaného Chart.js.

PROČ TENHLE TEST EXISTUJE
-------------------------
`backend/static/vendor/*.js` dřív **nebyly v gitu** (⭐ od U14 / F6, 18. 10.
2026 v gitu jsou, s pinnutým SHA-256 — `test_u14_backend_zbytky_2026_10_18.py`).
Stahoval je `backend/scripts/vendor_report_assets.sh` na serveru PŘED
`docker compose build`. Když chybí, **nic se nerozbije** — report se vykreslí
úplně stejně, jen zase přes cizí CDN (`_chart_lib_script_tags`).

Právě proto je to nebezpečné: tichá supply-chain regrese v medicínském
dokumentu. Po čistém klonu k ní dojde automaticky a nikdo se to nedozví.

Testujeme tedy POZITIVNÍ DETEKCI — že stav („je vendorováno?") jde zjistit,
a že poplach přežije redakci logu.

Historie chyb, kterým to předchází (2026-08-25):
  1. Runbook OPS vlny 0 uváděl `chart.umd.min.js@4.4.1`, kód čeká
     `chart.umd.js@4.4.0` → soubor by se nenašel a fallback na CDN by
     proběhl TIŠE.
  2. Poplach `libre.ingest_stale` přišel o celý kontext, protože klíče
     nebyly na allowlistu → v detailu zbylo `dropped_keys=5`. Stejná past
     hrozí tady; navíc `redact_log_context` zahazuje list i pro povolený klíč.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from routers.report_html import (
    _CHART_LIBS,
    _chart_lib_script_tags,
    missing_vendor_assets,
)
from utils.log_redaction import LOG_CONTEXT_ALLOWLIST, redact_log_context


def test_vsechny_knihovny_maji_pinnutou_verzi_a_shodne_jmeno_se_skriptem():
    """Jména a verze v kódu MUSÍ ladit s vendor_report_assets.sh.

    Rozejití = tichý fallback na CDN. Skript je zdroj pravdy pro stahování,
    `_CHART_LIBS` pro servírování; když se rozejdou, nikdo si nevšimne.
    """
    skript = (
        Path(__file__).resolve().parent.parent / "scripts" / "vendor_report_assets.sh"
    ).read_text(encoding="utf-8")

    assert _CHART_LIBS, "seznam knihoven nesmí být prázdný"
    for fname, url in _CHART_LIBS:
        assert "@" in url, f"{fname}: verze musí být pinnutá, ne 'latest'"
        assert f'"{fname}|{url}"' in skript, (
            f"{fname} ({url}) není ve vendor_report_assets.sh se STEJNÝM jménem "
            f"i URL — report by tiše spadl na CDN"
        )


def test_missing_vendor_assets_hlasi_chybejici(tmp_path, monkeypatch):
    """Prázdný vendor adresář → hlásí VŠECHNY knihovny jako chybějící."""
    monkeypatch.setattr("routers.report_html._VENDOR_DIR", tmp_path)
    assert missing_vendor_assets() == [f for f, _ in _CHART_LIBS]


def test_missing_vendor_assets_mlci_kdyz_je_vse_stazene(tmp_path, monkeypatch):
    """Kompletní vendor adresář → prázdný seznam (= vše same-origin)."""
    for fname, _ in _CHART_LIBS:
        (tmp_path / fname).write_text("// stub", encoding="utf-8")
    monkeypatch.setattr("routers.report_html._VENDOR_DIR", tmp_path)
    assert missing_vendor_assets() == []


def test_script_tagy_odpovidaji_stavu_vendorovani(tmp_path, monkeypatch):
    """Když je vendorováno, v HTML nesmí zůstat ANI JEDEN odkaz na CDN."""
    monkeypatch.setattr("routers.report_html._VENDOR_DIR", tmp_path)
    assert "cdn.jsdelivr.net" in _chart_lib_script_tags()

    for fname, _ in _CHART_LIBS:
        (tmp_path / fname).write_text("// stub", encoding="utf-8")
    tagy = _chart_lib_script_tags()
    assert "cdn.jsdelivr.net" not in tagy
    for fname, _ in _CHART_LIBS:
        assert f'/report/_assets/{fname}' in tagy


@pytest.mark.parametrize("klic", ["missing", "missing_count", "hint"])
def test_klice_poplachu_jsou_na_allowlistu(klic):
    """Bez allowlistu by z poplachu zbylo jen `dropped_keys` — viz ingest_stale."""
    assert klic in LOG_CONTEXT_ALLOWLIST


def test_poplach_prezije_redakci_logu():
    """Kontext poplachu musí dorazit do telemetrie čitelný, ne zahozený.

    ⚠️ `redact_log_context` vrací DVOJICI ``(řetězec, počet_zahozených)``,
    ne slovník. První verze tohohle testu volala `.get()` a spadla; sesterský
    test kvůli tomu dokonce PROŠEL omylem (``"missing" not in tuple`` platí
    vždycky). Proto se tu rozbaluje explicitně.
    """
    kontext, zahozeno = redact_log_context(
        {
            "event": "report.vendor_assets_missing",
            "missing": "chart.umd.js,chartjs-plugin-annotation.min.js",
            "missing_count": 2,
            "hint": "spust backend/scripts/vendor_report_assets.sh a rebuildni image",
        }
    )
    assert kontext is not None
    assert "chart.umd.js" in kontext
    assert "missing_count=2" in kontext
    assert "vendor_report_assets.sh" in kontext
    assert zahozeno == 0, f"nic se nesmělo zahodit, ale zahozeno={zahozeno}"


def test_list_v_kontextu_se_zahodi_proto_posilame_string():
    """Pojistka proti regresi: kdyby někdo `missing` změnil zpět na list,
    poplach by přišel o obsah — i když je klíč na allowlistu."""
    kontext, zahozeno = redact_log_context(
        {"event": "x", "missing": ["chart.umd.js"]}
    )
    assert "chart.umd.js" not in (kontext or ""), (
        "redact_log_context zahazuje list — `missing` se MUSÍ předávat jako string"
    )
    assert zahozeno == 1
