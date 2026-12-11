"""Fotka položky katalogu se synchronizuje na server (23. 9. 2026, migrace 0087).

🗣️ Přání majitele: *„když už si někdo dělá nějaký katalog, tak ať se
synchronizuje CELÝ kompletně, všechna data o každé položce včetně fotek."*

Do teď fotky u položek katalogu (``meals``) žily ⛔ jen v telefonu → po
odhlášení / přeinstalaci nenávratně pryč. Fotky ZAPSANÝCH jídel
(``meal_events``) se přitom nahrávaly i stahovaly. ⭐ Endpointy
``/api/v1/meals/{id}/photo`` jsou TENTÝŽ vzor (ne druhý mechanismus).

CO SE HLÍDÁ
  A. ⭐ Upload (multipart) → ``photo_path`` nastaven, soubor na disku je
     ŠIFROVANÝ (⛔ ne plaintext WebP), ``MealRead`` (list i detail) fotku hlásí.
  B. ⭐ Download vrátí ``image/webp`` s platnou WebP hlavičkou (dešifrováno).
  C. ⚖️ IZOLACE UŽIVATELŮ: uživatel B ⛔ nedosáhne na fotku uživatele A —
     GET/POST/DELETE na cizí ``meal_id`` = **404** (⛔ ne 403 — žádné orákulum
     existence, viz tests/test_multiuser_isolation.py). Vlastník ji vidí dál.
  D. 🔒 Špatný typ souboru se odmítne (415): text s příponou ``.jpg``, PDF,
     prázdný soubor. ⛔ Příponě ani Content-Type se nevěří — rozhodují magic
     bytes + Pillow decode. Po odmítnutí ⛔ žádný soubor na disku,
     ``photo_path`` zůstává NULL, jídlo samotné existuje dál.
  E. DELETE fotky: soubor pryč, ``photo_path`` NULL, jídlo ZŮSTÁVÁ
     (fotka je bonus, položka je data). Idempotentní (druhý DELETE = 204).
  F. Feature flag ``enable_photo_upload=false`` ⇒ 503 fail-closed (stejně
     jako u meal_events).

    cd backend && pytest tests/test_fotka_katalogu_sync_2026_09_23.py -v
"""
import io
import os
from pathlib import Path

import pytest
import pytest_asyncio

from config import settings
from models.meal import Meal
from models.user import User
from services import storage_service
from utils.security import hash_password

_PW = "FotkaKatalog123!"


# ── pomocné ──────────────────────────────────────────────────────────────────
def _png_bytes(size: int = 64) -> bytes:
    """Malý platný PNG (Pillow) — vstup „jako z mobilu"."""
    from PIL import Image

    img = Image.new("RGB", (size, size), color=(200, 90, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _is_webp(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, f"login {email} failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _files(name: str, data: bytes, ctype: str) -> dict:
    return {"file": (name, data, ctype)}


# ── fixtures ─────────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def _upload_dir(tmp_path, monkeypatch):
    """Fotky do dočasného adresáře (⛔ ne /app/data/uploads) + flag zapnutý."""
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"), raising=False)
    monkeypatch.setattr(settings, "enable_photo_upload", True, raising=False)
    return tmp_path / "uploads"


@pytest_asyncio.fixture
async def user_a(db) -> User:
    u = User(
        email="fotka_a@glucobite.local", username="fotka_user_a",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def user_b(db) -> User:
    u = User(
        email="fotka_b@glucobite.local", username="fotka_user_b",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def meal_a(db, user_a) -> Meal:
    m = Meal(
        user_id=user_a.id, key="svickova", name="Svíčková",
        name_normalized="svickova", default_portion_unit="porce",
        default_portion_value=1.0, is_favorite=False, is_active=True,
    )
    db.add(m)
    await db.flush()
    return m


# ═════════════════════════════════════════════════════════════════════════════
# A + B — upload a download
# ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_upload_nastavi_photo_path_a_soubor_je_sifrovany(
    client, user_a, meal_a, _upload_dir
):
    ha = await _login(client, user_a.email)
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("svickova.png", _png_bytes(), "image/png"),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == meal_a.id
    assert body["photo_path"] == f"{user_a.id}/meals/{meal_a.id}.webp"

    # Soubor leží tam, kde má, a NENÍ plaintext WebP (D-02 at-rest).
    abs_path = storage_service.get_catalog_photo_path(user_a.id, meal_a.id)
    assert os.path.exists(abs_path)
    on_disk = Path(abs_path).read_bytes()  # ASYNC101: bez open() v async testu
    assert not _is_webp(on_disk), "⛔ fotka na disku je plaintext — D-02 porušeno"

    # Katalog (list) i detail fotku hlásí → mobil ví, že má co stáhnout.
    lst = await client.get("/api/v1/meals/", headers=ha, params={"page_size": 100})
    assert lst.status_code == 200
    # 🪤 Tentýž hádaný tvar jako o kus níž — viz komentář u testu izolace.
    # ⭐ Skutečnost: {"items": [...], "total": N}. Čte se jmenovitě.
    telo_a = lst.json()
    assert isinstance(telo_a, dict) and "items" in telo_a, (
        f"⛔ Seznam jídel má jiný tvar, než test předpokládá: {telo_a!r:.300}"
    )
    items = telo_a["items"]
    mine = [i for i in items if i["id"] == meal_a.id]
    assert mine and mine[0]["photo_path"] == body["photo_path"]
    det = await client.get(f"/api/v1/meals/{meal_a.id}", headers=ha)
    assert det.status_code == 200 and det.json()["photo_path"] == body["photo_path"]


@pytest.mark.asyncio
async def test_download_vrati_desifrovany_webp(client, user_a, meal_a):
    ha = await _login(client, user_a.email)
    up = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("x.png", _png_bytes(), "image/png"),
    )
    assert up.status_code == 200, up.text

    r = await client.get(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/webp")
    assert _is_webp(r.content), "download musí vrátit PLAINTEXT WebP (dešifrováno)"


@pytest.mark.asyncio
async def test_download_bez_fotky_je_404(client, user_a, meal_a):
    ha = await _login(client, user_a.email)
    r = await client.get(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 404


# ═════════════════════════════════════════════════════════════════════════════
# C — ⚖️ izolace uživatelů (fotka jídla je osobní údaj)
# ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_uzivatel_b_nedosahne_na_fotku_uzivatele_a(
    client, user_a, user_b, meal_a
):
    ha = await _login(client, user_a.email)
    hb = await _login(client, user_b.email)

    # A si nahraje fotku.
    up = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("a.png", _png_bytes(), "image/png"),
    )
    assert up.status_code == 200, up.text

    # B: GET cizí fotky → 404 (⛔ ne 200, ⛔ ne 403).
    r = await client.get(f"/api/v1/meals/{meal_a.id}/photo", headers=hb)
    assert r.status_code == 404, f"B VIDÍ fotku A: {r.status_code}"
    assert not _is_webp(r.content)

    # B: POST na cizí jídlo → 404 a A-ova fotka zůstává nedotčená.
    before = storage_service.read_catalog_photo_bytes(user_a.id, meal_a.id)
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=hb,
        files=_files("b.png", _png_bytes(size=16), "image/png"),
    )
    assert r.status_code == 404, f"B PŘEPSAL fotku A: {r.status_code}"
    after = storage_service.read_catalog_photo_bytes(user_a.id, meal_a.id)
    assert before == after, "⛔ B přepsal obsah fotky uživatele A"

    # B: DELETE cizí fotky → 404 a soubor A dál existuje.
    r = await client.delete(f"/api/v1/meals/{meal_a.id}/photo", headers=hb)
    assert r.status_code == 404, f"B SMAZAL fotku A: {r.status_code}"
    assert os.path.exists(storage_service.get_catalog_photo_path(user_a.id, meal_a.id))

    # B v seznamu katalogu cizí jídlo (a jeho photo_path) vůbec nevidí.
    lst = await client.get("/api/v1/meals/", headers=hb, params={"page_size": 100})
    assert lst.status_code == 200, lst.text
    telo = lst.json()

    # 🪤🪤 23. 9. 2026 — TADY SE HÁDAL TVAR ODPOVĚDI A SADA BYLA ČERVENÁ.
    #
    # Stálo tu:
    #     items = telo.get("results") or telo.get("items") or telo
    #
    # ⇒ Když `results` ani `items` nebyly, spadl fallback na `telo` (dict),
    #   iterace přes dict dala KLÍČE (řetězce) a `i["id"]` skončilo na
    #   `TypeError: string indices must be integers`.
    #
    # ⭐⭐ *Parser, který jsem nevyzkoušel na tvaru, jaký opravdu přijde,
    #     je domněnka — ⛔ ne měřidlo.*
    #
    # Skutečný tvar (`routers/meals.py` + `tests/test_meals.py:165-169`):
    #     {"items": [...], "total": N}
    # ⇒ Čte se JMENOVITĚ a chybějící klíč je HLASITÁ chyba, ⛔ ne fallback
    #   na něco, co se tváří, že to projde.
    assert isinstance(telo, dict) and "items" in telo, (
        f"⛔ Seznam jídel má jiný tvar, než tenhle test předpokládá. "
        f"Čekalo se `{{'items': [...], 'total': N}}`, přišlo: {telo!r:.300}"
    )
    items = telo["items"]
    assert isinstance(items, list), f"⛔ `items` není seznam: {type(items)}"

    assert all(i["id"] != meal_a.id for i in items), (
        "🔴🔴 ÚNIK: uživatel B vidí ve svém katalogu jídlo uživatele A."
    )

    # Vlastník fotku dál vidí.
    r = await client.get(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 200 and _is_webp(r.content)


@pytest.mark.asyncio
async def test_bez_prihlaseni_401(client, user_a, meal_a):
    r = await client.get(f"/api/v1/meals/{meal_a.id}/photo")
    assert r.status_code == 401
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        files=_files("x.png", _png_bytes(), "image/png"),
    )
    assert r.status_code == 401


# ═════════════════════════════════════════════════════════════════════════════
# D — 🔒 špatný typ souboru se odmítne (přípona nerozhoduje)
# ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize(
    "name, data, ctype",
    [
        ("fotka.jpg", b"tohle neni obrazek, jen text s priponou jpg" * 10, "image/jpeg"),
        ("dokument.pdf", b"%PDF-1.4\n%fake\n" + b"x" * 100, "application/pdf"),
        ("skript.png", b"<?php echo 'x'; ?>", "image/png"),
        # Správný PNG magic, ale zbytek nesmysl → Pillow decode selže.
        ("rozbity.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png"),
    ],
    ids=["text-jako-jpg", "pdf", "php-jako-png", "png-magic-rozbity-zbytek"],
)
@pytest.mark.asyncio
async def test_spatny_typ_souboru_se_odmitne_415(
    client, user_a, meal_a, name, data, ctype
):
    ha = await _login(client, user_a.email)
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files(name, data, ctype),
    )
    assert r.status_code == 415, r.text
    # ⛔ Nic na disku, photo_path zůstává NULL, jídlo existuje dál.
    assert not os.path.exists(storage_service.get_catalog_photo_path(user_a.id, meal_a.id))
    det = await client.get(f"/api/v1/meals/{meal_a.id}", headers=ha)
    assert det.status_code == 200
    assert det.json()["photo_path"] is None


@pytest.mark.asyncio
async def test_prazdny_soubor_415(client, user_a, meal_a):
    ha = await _login(client, user_a.email)
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("prazdny.png", b"", "image/png"),
    )
    assert r.status_code == 415


@pytest.mark.asyncio
async def test_prilis_velky_soubor_413(client, user_a, meal_a):
    ha = await _login(client, user_a.email)
    # Platný PNG magic + 10 MB + 1 B balastu → bounded read → 413.
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (10 * 1024 * 1024)
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("velky.png", big, "image/png"),
    )
    assert r.status_code == 413


# ═════════════════════════════════════════════════════════════════════════════
# E — DELETE fotky: položka zůstává
# ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_delete_fotky_necha_jidlo_a_je_idempotentni(client, user_a, meal_a):
    ha = await _login(client, user_a.email)
    up = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("x.png", _png_bytes(), "image/png"),
    )
    assert up.status_code == 200
    abs_path = storage_service.get_catalog_photo_path(user_a.id, meal_a.id)
    assert os.path.exists(abs_path)

    r = await client.delete(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 204
    assert not os.path.exists(abs_path)

    det = await client.get(f"/api/v1/meals/{meal_a.id}", headers=ha)
    assert det.status_code == 200, "⛔ smazání FOTKY smazalo JÍDLO"
    assert det.json()["photo_path"] is None
    assert det.json()["name"] == "Svíčková"

    # Druhý DELETE = také 204 (nic k mazání, ale ne chyba).
    r = await client.delete(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 204


# ═════════════════════════════════════════════════════════════════════════════
# F — feature flag fail-closed
# ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_vypnuty_flag_503(client, user_a, meal_a, monkeypatch):
    monkeypatch.setattr(settings, "enable_photo_upload", False, raising=False)
    ha = await _login(client, user_a.email)
    r = await client.post(
        f"/api/v1/meals/{meal_a.id}/photo",
        headers=ha,
        files=_files("x.png", _png_bytes(), "image/png"),
    )
    assert r.status_code == 503
    r = await client.get(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 503
    r = await client.delete(f"/api/v1/meals/{meal_a.id}/photo", headers=ha)
    assert r.status_code == 503
