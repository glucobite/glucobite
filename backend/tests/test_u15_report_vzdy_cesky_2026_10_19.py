"""⚖️ U15 / B3 B (majitel 19. 10. 2026 „B3 - B", O-P4-3): report pro lékaře je
do odborné revize anglických textů VŽDY ČESKY.

Dnes (HEAD b8f8d1da): ``/report/{token}``, ``/status`` a ``/pdf`` volily jazyk
profil > ``Accept-Language`` prohlížeče > cs ⇒ lékař s anglickým prohlížečem
(pacient bez jazyka v profilu) nebo pacient s telefonem v jiném jazyce než cs
(appka pak do profilu posílá ``en``) dostal nerevidovaný EN text.

Po opravě: ``REPORT_EN_POVOLENO = False`` (jeden řádek) ⇒ vždy ``cs``.
Pojistka: přepnutí na ``True`` vrátí dosavadní pořadí. ``MEDICAL_TEXT_VERSION``
beze změny.
"""
from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace

import pytest
from starlette.requests import Request


def _rh():
    try:
        from routers import report_html
    except SyntaxError:  # pragma: no cover — jen starý interpret
        pytest.skip("routers.report_html vyžaduje Python 3.12")
    return report_html


def _request(jazyk: bytes = b"en-US,en;q=0.9") -> Request:
    return Request({
        "type": "http", "http_version": "1.1", "method": "GET",
        "scheme": "https", "server": ("gluco.test", 443), "root_path": "",
        "path": "/report/tok/pdf", "query_string": b"",
        "client": ("203.0.113.9", 51234),
        "headers": [(b"accept", b"text/html"), (b"host", b"gluco.test"),
                    (b"accept-language", jazyk)],
    })


class _Res:
    def __init__(self, profil):
        self._p = profil

    def scalar_one_or_none(self):
        return self._p


class _Db:
    """Profil pacienta: ``locale`` dle parametru (None = nevyplněno)."""

    def __init__(self, locale=None):
        self.profil = SimpleNamespace(locale=locale)

    async def execute(self, *_a, **_k):
        return _Res(self.profil)


_RT = SimpleNamespace(id=1, user_id=7, period_days=14)


def test_anglicky_prohlizec_dostane_cesky_report_2026_10_19():
    """⭐ DNES SPADNE: vracelo ``en`` (profil prázdný ⇒ prohlížeč)."""
    rh = _rh()
    assert rh.REPORT_EN_POVOLENO is False
    loc = asyncio.run(rh._resolve_report_locale(_RT, _request(), _Db(None)))
    assert loc == "cs"


def test_profil_en_dostane_cesky_report_2026_10_19():
    """⭐ DNES SPADNE: profil ``en`` (telefon ve SK/EN) ⇒ ``en``."""
    rh = _rh()
    loc = asyncio.run(rh._resolve_report_locale(_RT, _request(b"cs"), _Db("en")))
    assert loc == "cs"


def test_chybove_stranky_pred_overenim_cesky_2026_10_19():
    rh = _rh()
    assert rh._jazyk_pred_overenim(_request()) == "cs"


def test_pdf_stranka_je_cesky_2026_10_19(monkeypatch):
    """⭐ DNES SPADNE: ``lang="en"`` + ``Content-Language: en``."""
    rh = _rh()

    async def _platny(token, db, locale=None):
        return _RT

    monkeypatch.setattr(rh, "_validate_token", _platny)
    resp = asyncio.run(rh.get_pdf_report("tok", _request(), db=_Db(None)))
    assert resp.status_code == 200
    assert resp.headers["content-language"] == "cs"
    assert '<html lang="cs">' in resp.body.decode()


def test_vsechny_tri_endpointy_jdou_pres_prepinac_2026_10_19():
    rh = _rh()
    import inspect

    for fn in (rh.get_html_report_status, rh.get_html_report, rh.get_pdf_report):
        zdroj = inspect.getsource(fn)
        assert "_jazyk_pred_overenim(request)" in zdroj, fn.__name__
        assert "await _resolve_report_locale(rt, request, db)" in zdroj, fn.__name__
        assert not re.search(r"locale = resolve_locale\(request=request\)", zdroj), fn.__name__


def test_prepinac_true_vrati_dosavadni_poradi_2026_10_19(monkeypatch):
    """Pojistka: po revizi stačí jeden řádek a EN zase funguje."""
    rh = _rh()
    monkeypatch.setattr(rh, "REPORT_EN_POVOLENO", True)
    assert asyncio.run(rh._resolve_report_locale(_RT, _request(), _Db(None))) == "en"
    assert asyncio.run(rh._resolve_report_locale(_RT, _request(), _Db("cs"))) == "cs"
    assert rh._jazyk_pred_overenim(_request()) == "en"


def test_medical_text_version_beze_zmeny_2026_10_19():
    from locales import cs, en

    # U15 (přepínač jazyka) verzi textů nemění; ⭐ V3-4 (24. 11. 2026) ji zvedla
    # změna textů zprávy (diakritika 1.56.3 + V3-2): v1 → v2.
    assert cs.MEDICAL_TEXT_VERSION == en.MEDICAL_TEXT_VERSION == "2026-11-p05.v2"
