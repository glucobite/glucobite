"""UX01 (audit 2026-09-23, vlna V3-E) — známé závady verzí v dohledu.

NÁLEZ
-----
Matice v ``app/versions.py`` měla jen tři verdikty a ⚠️ se jmenovalo
„starší, ale funguje". Widget 1.19.0–1.21.0 má v poznámce doslova
„Pozadí padá na Out Of Memory ⇒ data se přestanou sbírat" — a na obrazovce
svítilo „starší, ale funguje". APK 1.3.0–1.3.2 (a starší) byly dokonce ✅,
přestože mají tytéž závady alarmové cesty, které popisuje řádek 1.3.3 a které
opravila až 1.4.0 (AUD-03 odhlášení = noc bez alarmů, AUD-04 smazaný trezor,
AUD-02 cizí prahy po přepnutí účtu).

ROZHODNUTÍ (V3.md, UX01 — „bez otázky")
---------------------------------------
* nový verdikt „známá závada" pro widget 1.19.0–1.21.0 a APK s popsanou
  závadou alarmové/účetní cesty,
* štítek ``older_ok`` → „starší vydání — viz omezení" (⛔ ne „funguje").
"""
from __future__ import annotations

import pytest

import app.versions as v
from app.versions import (
    APP_COMPATIBILITY,
    CURRENT_APP_VERSION,
    WIDGET_COMPATIBILITY,
    app_update_verdict,
    app_version_verdict,
    widget_version_verdict,
)

_ZNAME_ZAVADY_WIDGET = ("1.19.0", "1.20.0", "1.20.1", "1.20.2", "1.21.0")
# ⭐ AUD-03/04/02 opravila až APK 1.4.0 (CHANGELOG-APK `## [1.4.0+9]`) ⇒
# všechna vydání pod ní je nesou.
_ZNAME_ZAVADY_APK = ("1.0.0", "1.0.1", "1.1.0", "1.2.0", "1.3.0", "1.3.1", "1.3.2", "1.3.3")


def _known_issue() -> str:
    # ⭐ getattr: dnes konstanta neexistuje ⇒ test spadne na assertu, ne na importu.
    value = getattr(v, "VERDICT_KNOWN_ISSUE", None)
    assert value is not None, "versions.py nemá verdikt „známá závada“"
    return value


def test_widget_1_21_0_label_neslibuje_ze_funguje():
    """⭐ dnes spadne: 1.21.0 (Out Of Memory, sběr stojí) ⇒ „starší, ale funguje"."""
    result = widget_version_verdict("1.21.0", None)
    assert "funguje" not in result["label"]


@pytest.mark.parametrize("verze", _ZNAME_ZAVADY_WIDGET)
def test_widget_se_zastavenym_sberem_ma_verdikt_znama_zavada(verze):
    result = widget_version_verdict(verze, None)
    assert result["verdict"] == _known_issue()
    assert "závada" in result["label"]
    assert "✅" not in result["icon"]
    # ⭐ Poznámka dál říká KONKRÉTNĚ, co nepojede.
    assert "Out Of Memory" in result["note"]


@pytest.mark.parametrize("verze", _ZNAME_ZAVADY_APK)
def test_apk_pred_1_4_0_ma_verdikt_znama_zavada(verze):
    result = app_version_verdict(f"{verze}+1")
    assert result["verdict"] == _known_issue()
    assert "závada" in result["label"]
    # Poznámka musí závadu POPSAT (co konkrétně) — ne jen verdikt.
    note = result["note"]
    assert "AUD-03" in note and "AUD-04" in note and "AUD-02" in note
    assert "alarm" in note.lower()


def test_starsi_vydani_uz_neslibuje_ze_funguje():
    """⭐ dnes spadne: štítek ``older_ok`` je „starší, ale funguje"."""
    icon, label, _css = v._VERDICT_STYLE[v.VERDICT_OLDER_OK]
    assert "funguje" not in label
    assert label == "starší vydání — viz omezení"


def test_zadny_stitek_verdiktu_neslibuje_funguje():
    for verdict, (_icon, label, _css) in v._VERDICT_STYLE.items():
        assert "funguje" not in label, verdict


def test_znama_zavada_se_kresli_jako_patient_flag_s_existujici_tridou():
    """Vykreslení je obecné (``macros.version_verdict`` bere icon/label/css
    z verdiktu). ⛔ Třída musí být ``flag-*`` (ne ``state-*``, to by barvilo
    platformu) a musí mít styl v ``styles.css``."""
    from pathlib import Path

    icon, label, css = v._VERDICT_STYLE[_known_issue()]
    assert css.startswith("flag-")
    styles = (Path(v.__file__).parent / "static" / "styles.css").read_text(encoding="utf-8")
    assert f".patient-flag.{css}" in styles
    assert icon and label


def test_zadny_radek_s_popsanou_zastavkou_sberu_nebo_alarmu_neni_zeleny():
    """Žádný řádek, jehož poznámka popisuje zastavený sběr / alarmy bez
    varování, nesmí být ✅ ani „jen starší"."""
    signaly = ("Out Of Memory", "AUD-03")
    # 🪤 B5 (29. 9. 2026): každá tabulka se porovnává JEN se SVÝM seznamem.
    # Dřív se oba seznamy sčítaly ⇒ APK 1.19.0 (automatický prostřik) spadla
    # jako „widget 1.19.0 se závadou Out Of Memory" — čísla verzí APK a widgetu
    # jsou nezávislé řady a kolidují (APK 1.20.0, 1.21.0 by dopadly stejně).
    for table, dotcene in (
        (APP_COMPATIBILITY, _ZNAME_ZAVADY_APK),
        (WIDGET_COMPATIBILITY, _ZNAME_ZAVADY_WIDGET),
    ):
        for verze, entry in table.items():
            note = entry["note"]
            # „…opravila až 1.22.0 / 1.4.0" v NOVĚJŠÍCH řádcích popisuje opravu,
            # ⛔ ne závadu — rozhoduje, jestli je řádek v seznamu dotčených.
            if verze in dotcene:
                assert any(s in note for s in signaly), verze
                assert entry["verdict"] == _known_issue(), verze


def test_znama_zavada_u_starsi_apk_vyhlasi_potrebuje_novou():
    """⭐ Poplach „starší, potřebuje novou" nesmí kvůli novému verdiktu zmlknout
    — a u 1.3.2 (dnes ✅ ⇒ „starší, ale stačí") se má nově rozsvítit."""
    result = app_update_verdict("1.3.2+7", CURRENT_APP_VERSION)
    assert result["needs_update"] is True
    assert result["verdict"] == v.VERDICT_NEEDS_UPDATE


def test_brana_g4c_umi_konstantu_noveho_verdiktu_precist():
    """``scripts/check-kompatibilita-apk.py`` čte matici přes ``ast`` a
    konstanty ``VERDICT_*`` bere jen jako jednoduché přiřazení. Nový verdikt
    musí být takhle zapsaný, jinak by brána skončila ❔ NEVÍME (exit 2)."""
    import ast
    from pathlib import Path

    strom = ast.parse(Path(v.__file__).read_text(encoding="utf-8"))
    konstanty = {
        n.targets[0].id: n.value.value
        for n in strom.body
        if isinstance(n, ast.Assign)
        and len(n.targets) == 1
        and isinstance(n.targets[0], ast.Name)
        and isinstance(n.value, ast.Constant)
    }
    assert konstanty.get("VERDICT_KNOWN_ISSUE") == _known_issue()
