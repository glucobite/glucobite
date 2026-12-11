"""K-F9S-2 (28. 10. 2026) — ``httpx``/``httpcore`` nesmí logovat URL schránky.

⭐ Dnes spadne: ``httpx`` na INFO loguje ``HTTP Request: PUT http://…/v1/drop/<klíč>``
(celá adresa přijímací schránky + odvozený klíč objektu) → po opravě
(``utils.logging.ztlum_http_knihovny``, volané z ``setup_logging`` i při importu
``services/donation_schranka.py``) v logu není adresa ani klíč.
Bez DB, bez sítě (``httpx.MockTransport``).
"""
from __future__ import annotations

import logging
from pathlib import Path

import httpx
import pytest

from config import settings
from services import donation_schranka as S
from utils import logging as L

URL = "http://127.0.0.1:8787"
KLIC = "c0ffee" + "a" * 26
TOKEN = "f" * 64
BACKEND = Path(__file__).resolve().parents[1]


def test_httpx_a_httpcore_jsou_ztlumene_na_warning_2026_10_28():
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING, name


def test_setup_logging_vola_ztlumeni_2026_10_28():
    src = (BACKEND / "utils" / "logging.py").read_text(encoding="utf-8")
    telo = src.split("def setup_logging", 1)[1].split("\ndef ", 1)[0]
    assert "ztlum_http_knihovny()" in telo


def test_ztlumeni_je_idempotentni_2026_10_28():
    L.ztlum_http_knihovny()
    L.ztlum_http_knihovny()
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING


@pytest.mark.asyncio
async def test_odeslani_a_smazani_v_logu_bez_url_a_klice_2026_10_28(monkeypatch, caplog):
    def _h(req: httpx.Request) -> httpx.Response:
        if req.method == "PUT":
            return httpx.Response(201, json={"key": "d/" + KLIC})
        return httpx.Response(204)

    monkeypatch.setattr(settings, "donation_dropbox_url", URL)
    monkeypatch.setattr(S, "_transport", httpx.MockTransport(_h))
    caplog.set_level(logging.INFO)

    await S._nahraj("/v1/drop/" + KLIC, b"age-encryption.org/v1\n", {"x-gb-delete-hash": "b" * 64})
    assert await S._smaz_ve_schrance(KLIC, TOKEN) == "deleted"

    text = caplog.text
    assert "127.0.0.1:8787" not in text
    assert KLIC not in text
    assert TOKEN not in text
    assert not any(r.name.startswith(("httpx", "httpcore")) and r.levelno < logging.WARNING
                   for r in caplog.records)
