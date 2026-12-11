"""Zásady ochrany osobních údajů ze SERVERU (majitel 17. 11. 2026:
*„zásady ochrany dat dej na server a ne do appky“*).

    GET /api/v1/app/privacy?lang=cs|en|sk

CO SE ZAMYKÁ
------------
1. Tvar odpovědi PŘESNĚ podle kontraktu pro mobil (klíče + typy).
2. Všechny 3 jazyky mají stejný počet oddílů, stejnou verzi a datum.
3. ⛔ Zakázaná slova („zdravotnický prostředek“, „nebezpečí“ …), ⛔ zastaralá
   tvrzení („vývoj vlastního modelu“, „šifrování … se teprve připravuje“),
   ⛔ e-mail natvrdo v textech.
4. Neznámý / chybějící jazyk ⇒ cs; ``cs-CZ`` / ``SK`` se normalizuje.
5. Funguje BEZ přihlášení.
6. Správce z ``DONATION_CONTROLLER_NAME`` / ``_EMAIL``; prázdné ⇒ ``null``.
7. Vadné texty ⇒ fallback cs, vadné i cs ⇒ 503 + důvod (⛔ 500).
8. Česky vykání (⛔ tykání).
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from config import settings
from routers import app_privacy
from services import privacy_policy as pp

SLOZKA = Path(__file__).resolve().parents[1] / "contracts" / "privacy" / "texts"
KLICE = {"version", "lang", "updated", "title", "sections",
         "controller_name", "controller_email"}


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(app_privacy.router, prefix="/api/v1")
    return app


def _get(path: str) -> httpx.Response:
    async def _go():
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get(path)
    return asyncio.run(_go())


def _vse_textem(data: dict) -> str:
    casti = [data["title"]]
    for o in data["sections"]:
        casti += [o["heading"], o["body"]]
    return "\n".join(casti)


@pytest.fixture
def bez_spravce(monkeypatch):
    monkeypatch.setattr(settings, "donation_controller_name", "")
    monkeypatch.setattr(settings, "donation_controller_email", "")


# ── 1. kontrakt ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("lang", ["cs", "en", "sk"])
def test_tvar_odpovedi_podle_kontraktu(lang, bez_spravce):
    r = _get(f"/api/v1/app/privacy?lang={lang}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == KLICE
    assert body["lang"] == lang
    assert body["version"] == "1.0.1"  # V-5 (19. 11.): oddíl Šifrování zpřesněn
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", body["updated"])
    assert isinstance(body["title"], str) and body["title"].strip()
    assert isinstance(body["sections"], list) and body["sections"]
    for o in body["sections"]:
        assert set(o) == {"heading", "body"}
        assert o["heading"].strip() and o["body"].strip()
    assert body["controller_name"] is None
    assert body["controller_email"] is None


# ── 2. jazyky souhlasí ───────────────────────────────────────────────────────

def test_tri_jazyky_stejny_pocet_oddilu_verze_a_datum():
    data = {k: json.loads((SLOZKA / f"{k}.json").read_text(encoding="utf-8"))
            for k in ("cs", "en", "sk")}
    pocty = {k: len(v["sections"]) for k, v in data.items()}
    assert len(set(pocty.values())) == 1, pocty
    assert len({v["version"] for v in data.values()}) == 1
    assert len({v["updated"] for v in data.values()}) == 1


def test_soubory_lf_a_utf8():
    for k in ("cs", "en", "sk"):
        raw = (SLOZKA / f"{k}.json").read_bytes()
        assert b"\r\n" not in raw, k
        raw.decode("utf-8")


# ── 3. zakázaná slova a zastaralá tvrzení ────────────────────────────────────

ZAKAZANE = [
    r"zdravotnick\w* prostřed", r"zdravotnick\w* prostred", r"nebezpečí", r"nebezpeci",
    r"medical device", r"danger",
    r"zdravotníck\w* pomôck", r"nebezpečenstv",
    # zastaralá tvrzení starého textu v appce
    r"vlastního modelu", r"teprve připravuje", r"is still being prepared",
    r"ešte len pripravuje",
]


@pytest.mark.parametrize("lang", ["cs", "en", "sk"])
def test_zadna_zakazana_slova_ani_zastarala_tvrzeni(lang):
    text = _vse_textem(pp.zasady(lang)).lower()
    for vzor in ZAKAZANE:
        assert not re.search(vzor, text), vzor


@pytest.mark.parametrize("lang", ["cs", "en", "sk"])
def test_zadny_email_ani_adresa_natvrdo(lang):
    text = _vse_textem(pp.zasady(lang))
    assert "@" not in text
    assert not re.search(r"https?://", text)


def test_cesky_vykani_bez_tykani():
    text = _vse_textem(pp.zasady("cs")).lower()
    tykani = r"\b(tvoje|tvůj|tvých|tvá|tvé|máš|můžeš|chceš|musíš|jsi|tebe|tobě)\b"
    assert not re.search(tykani, text), re.findall(tykani, text)
    assert "vaše" in text or "vaše data" in text


def test_obsah_odpovida_kodu():
    """Klíčová tvrzení, která musí v zásadách být (ověřená proti kódu)."""
    text = _vse_textem(pp.zasady("cs"))
    for nutne in ("Moje data a účet", "Darovat data pro výzkum", "end-to-end",
                  "pseudonymizovan", "fotky jídel", "zdravotní dokumenty",
                  "SQLCipher", "Hlášení pádů"):
        assert nutne in text, nutne



# V-5 (KONTROLA vydání 1.56.0, 19. 11. 2026): u technických záznamů je
# šifrovaný jen VOLNÝ TEXT (models/app_error_log.py — druh chyby, endpoint,
# obrazovka, verze a čas jsou typované sloupce v DB čitelně). Zásady nesmí
# slibovat šifrování celých záznamů.
SIFROVANI_VOLNY_TEXT = {
    "cs": ("Šifrování", "volný text technických záznamů", "technické záznamy událostí a chyb"),
    "en": ("Encryption", "free text of the app's technical records", "technical records of app events and errors"),
    "sk": ("Šifrovanie", "voľný text technických záznamov", "technické záznamy udalostí a chýb"),
}


@pytest.mark.parametrize("lang", ["cs", "en", "sk"])
def test_v5_sifrovani_jen_volny_text_technickych_zaznamu(lang):
    nadpis, nutne, zakazane = SIFROVANI_VOLNY_TEXT[lang]
    data = pp.zasady(lang)
    oddil = next(o for o in data["sections"] if o["heading"] == nadpis)
    assert nutne in oddil["body"]
    assert zakazane not in oddil["body"]
    assert data["version"] == "1.0.1"
    assert data["updated"] == "2026-11-19"

# ── 4. fallback jazyka ───────────────────────────────────────────────────────

@pytest.mark.parametrize("dotaz, ocekavany", [
    ("", "cs"), ("?lang=de", "cs"), ("?lang=cs-CZ", "cs"), ("?lang=SK", "sk"),
    ("?lang=en_US", "en"), ("?lang=", "cs"),
])
def test_fallback_a_normalizace_jazyka(dotaz, ocekavany):
    r = _get(f"/api/v1/app/privacy{dotaz}")
    assert r.status_code == 200
    assert r.json()["lang"] == ocekavany


def test_chybejici_soubor_jazyka_spadne_na_cs(tmp_path):
    (tmp_path / "cs.json").write_bytes((SLOZKA / "cs.json").read_bytes())
    out = pp.zasady("en", slozka=tmp_path)
    assert out["lang"] == "cs"


def test_vadny_soubor_jazyka_spadne_na_cs(tmp_path):
    (tmp_path / "cs.json").write_bytes((SLOZKA / "cs.json").read_bytes())
    (tmp_path / "en.json").write_bytes(b'{"version": "1", "sections": []}')
    assert pp.zasady("en", slozka=tmp_path)["lang"] == "cs"


def test_vadne_i_cs_je_503_s_duvodem(monkeypatch, tmp_path):
    (tmp_path / "cs.json").write_bytes(b"{nic")
    monkeypatch.setattr(pp, "SLOZKA_TEXTU", tmp_path)
    r = _get("/api/v1/app/privacy?lang=cs")
    assert r.status_code == 503
    assert r.json()["reason"] == pp.R_PRIVACY_UNAVAILABLE


# ── 5. bez přihlášení ────────────────────────────────────────────────────────

def test_endpoint_nema_zadnou_zavislost_na_prihlaseni():
    route = next(r for r in app_privacy.router.routes if r.path == "/app/privacy")
    jmena = {getattr(d.call, "__name__", "") for d in route.dependant.dependencies}
    assert not any("user" in j or "auth" in j or "consent" in j for j in jmena), jmena


@pytest.mark.db
@pytest.mark.asyncio
async def test_v_cele_aplikaci_bez_tokenu_200(client):
    r = await client.get("/api/v1/app/privacy?lang=en")
    assert r.status_code == 200, r.text
    assert r.json()["lang"] == "en"


# ── 6. správce z konfigurace ─────────────────────────────────────────────────

def test_spravce_z_konfigurace(monkeypatch):
    monkeypatch.setattr(settings, "donation_controller_name", "  Provozovatel Test  ")
    monkeypatch.setattr(settings, "donation_controller_email", "spravce@example.org")
    body = _get("/api/v1/app/privacy?lang=sk").json()
    assert body["controller_name"] == "Provozovatel Test"
    assert body["controller_email"] == "spravce@example.org"


def test_spravce_jen_mezery_je_null(monkeypatch):
    monkeypatch.setattr(settings, "donation_controller_name", "   ")
    monkeypatch.setattr(settings, "donation_controller_email", "")
    body = _get("/api/v1/app/privacy").json()
    assert body["controller_name"] is None
    assert body["controller_email"] is None
