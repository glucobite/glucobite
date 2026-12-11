"""⭐ U2-F1 bod F1-4 (7. 10. 2026) — čekací stránka generování reportu VYKÁ.

Rozhodnutí majitele 7. 10. 2026 „c": stránka „Report se právě generuje"
(``rh._report_busy_response``, HTTP 503) a texty fází jobu
(``services.report_jobs.PHASES``) jsou o reportu pro lékaře ⇒ 2. os. mn. č.
stejně jako report (R2-d, T-35). Dřív:

* „Zrovna se dokončuje jiný report — tvůj přijde hned po něm."
* „Stránka se sama obnoví, nemusíš nic dělat. …"
* fáze ``data``: „Načítám a počítám tvá data"

Teď „váš přijde", „nemusíte nic dělat", „vaše data". Význam, HTTP kód,
Retry-After, JSON pole i EN texty beze změny. Předstránka (202), chybové
stránky a JSON zpráva ``/status`` už vykaly — tady jen pojistka.

⛔ Texty appky a kalkulačky (``bolus.*``, mobile/) beze změny — tykají dál.
Mobil ``phase_cs`` nečte (grep mobile/lib 7. 10. 2026).
Čekací stránka NENÍ v cache reportu (vrací se mimo ``_build_html``,
``Cache-Control: no-store``) ⇒ verze cache se nemění.
"""
from __future__ import annotations

import inspect
import re
from types import SimpleNamespace

import pytest

import routers.report_html as rh
from services import report_jobs
from tests.test_r1_sanity_renderu_2026_10_06 import _fold, _txt
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

#: 2. os. j. č. (tykání) po _fold — zájmena + slovesa, která se na těchto
#: stránkách mohou objevit
_TYKANI = re.compile(
    r"\b(tvuj|tvoje|tvoji|tva|tve|tvou|tvych|tvym|tveho|tvem|tvymi|"
    r"jsi|mas|nemusis|musis|muzes|chces|vis|uvidis|dostanes|pockej|zkus|"
    r"nacti|obnov|zavri|klikni|dej|nech|te|tobe|ti)\b", re.I)

_HTML = SimpleNamespace(headers={"accept": "text/html"})
_JSON = SimpleNamespace(headers={"accept": "application/json"})


def _stav(same_report: bool = True) -> dict:
    return {
        "running": True, "period_days": 90,
        "started_at": "2026-10-07T19:00:00+00:00", "started_hhmm": "21:00",
        "elapsed_s": 12, "typical_s": 45, "eta_s": 33, "percent": 27,
        "phase": "data", "phase_cs": report_jobs.PHASES[1][1],
        "phase_en": report_jobs.PHASES[1][2], "queued": 1,
        "same_report": same_report,
    }


def _busy(locale: str, status: dict | None) -> str:
    return rh._report_busy_response(_HTML, locale, status).body.decode("utf-8")


def _tykani(markup: str) -> list[str]:
    """Nálezy tykání ve viditelném textu i v surovém HTML (titulek, skript)."""
    return sorted(set(_TYKANI.findall(_fold(_txt(markup))))
                  | set(_TYKANI.findall(_fold(markup))))


# --- čekací stránka 503 ---

@pytest.mark.parametrize("same_report", [True, False], ids=["svuj", "cizi"])
def test_f1_4_cekaci_stranka_cz_vyka_2026_10_07(same_report):
    """Dnes spadne: „tvůj přijde hned po něm", „nemusíš nic dělat", „tvá data"."""
    body = _busy("cs", _stav(same_report))
    assert _tykani(body) == [], _tykani(body)
    assert "nemusíte nic dělat" in body
    if not same_report:
        assert "váš přijde hned po něm" in body
    else:
        assert "Načítám a počítám vaše data" in body


def test_f1_4_cekaci_stranka_zavod_cz_vyka_2026_10_07():
    """Pojistka (dnes projde): degradovaná hláška bez stavu netyká."""
    body = _busy("cs", None)
    assert _tykani(body) == []
    assert "Stránka se sama obnoví." in body


def test_f1_4_faze_jobu_cz_vyka_en_beze_zmeny_2026_10_07():
    """Dnes spadne (fáze „data" = „Načítám a počítám tvá data")."""
    cs = [c for _k, c, _e, _f in report_jobs.PHASES]
    en = [e for _k, _c, e, _f in report_jobs.PHASES]
    for t in cs:
        assert _TYKANI.findall(_fold(t)) == [], t
    assert dict((k, c) for k, c, _e, _f in report_jobs.PHASES)["data"] == \
        "Načítám a počítám vaše data"
    # EN beze změny (doslovně) a bez češtiny
    assert en == ["Queued", "Loading and computing data", "Building the AGP profile",
                  "Adding report history", "Rendering the report", "Storing and sending"]
    assert all(_czech_hits(e) == [] for e in en)
    # klíče, pořadí a podlahy % beze změny
    assert [(k, f) for k, _c, _e, f in report_jobs.PHASES] == [
        ("queued", 0), ("data", 5), ("agp", 70), ("history", 80),
        ("render", 85), ("store", 95)]


@pytest.mark.parametrize("same_report", [True, False], ids=["svuj", "cizi"])
def test_f1_4_cekaci_stranka_en_beze_zmeny_2026_10_07(same_report):
    """Pojistka (dnes projde): EN texty doslovně stejné, bez češtiny."""
    body = _busy("en", _stav(same_report))
    assert "This page refreshes itself. The report is computed only once, " \
           "extra tabs do not start a second run." in body
    if not same_report:
        assert "Another report is finishing first — yours starts right after." in body
    else:
        assert "Loading and computing data" in body
    assert _czech_hits(_txt(body)) == [], _czech_hits(_txt(body))


def test_f1_4_chovani_cekaci_stranky_beze_zmeny_2026_10_07():
    """Pojistka (dnes projde): kód 503, Retry-After, no-store, JSON pole."""
    resp = rh._report_busy_response(_HTML, "cs", _stav())
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "30"
    assert resp.headers["Cache-Control"] == "no-store"
    j = rh._report_busy_response(_JSON, "cs", _stav())
    assert j.status_code == 503 and b'"percent"' in j.body
    # JSON detail beze změny (neosobní)
    assert "Report se právě generuje. Stránka se sama obnoví." in j.body.decode("utf-8")


def test_f1_4_cekaci_stranka_neni_v_cache_reportu_2026_10_07():
    """Pojistka: texty čekací stránky nejsou v těle reportu (``_build_html``)
    ⇒ změna nemění artefakt v cache ani verzi cache."""
    src = inspect.getsource(rh._build_html)
    for t in ("přijde hned po něm", "nemusíte nic dělat", "Report se právě generuje"):
        assert t not in src, t


# --- předstránka 202, chybové stránky, /status — už vykaly (pojistka) ---

@pytest.mark.parametrize("status", [None, {"phase": "data", "same_report": True,
                                           "elapsed_s": 4},
                                    {"same_report": False}],
                         ids=["bez-stavu", "svuj", "cizi"])
def test_f1_4_predstranka_cz_vyka_2026_10_07(status):
    body = rh._report_pending_response(_HTML, "cs", status).body.decode("utf-8")
    assert _tykani(body) == [], _tykani(body)
    assert "nemusíte nic dělat" in body


@pytest.mark.parametrize("kind", ["not_found", "failed", "timeout"])
def test_f1_4_chybove_stranky_cz_vykaji_2026_10_07(kind):
    body = rh._report_error_response("cs", kind, 404).body.decode("utf-8")
    assert _tykani(body) == [], _tykani(body)


def test_f1_4_vety_fazi_predstranky_cz_vykaji_2026_10_07():
    texty = list(rh._PREPARE_PHASE_TEXT_CS.values()) + [rh._PREPARE_PHASE_FALLBACK_CS]
    for t in texty:
        assert _TYKANI.findall(_fold(t)) == [], t
