"""Local-filesystem storage pro fotky jídel (F5, 2026-07).

Ukládá fotky pod ``settings.upload_dir`` ve schématu:

    {upload_dir}/{user_id}/{event_id}.webp

Fotka se při uložení zmenší (max 1024 px delší strana, poměr stran zachován)
a převede na WebP (Pillow) → menší soubory, konzistentní formát a zahození EXIF
metadat (např. GPS — privacy). Klientský název souboru se NIKDY nepoužije
(bezpečnost path traversalu) — cesta je odvozená jen z ``user_id`` + ``event_id``
(obojí int ověřený na serveru, ownership meal eventu se kontroluje v routeru).

Multi-user: cesty jsou vždy user-scoped (adresář per ``user_id``). Persistence:
``upload_dir`` (default /app/data/uploads) leží v /app/data, které
docker-compose bind-mountuje na host (``../data:/app/data``) → fotky přežijí
rebuild containeru.

Funkce jsou SYNCHRONNÍ (Pillow je CPU-bound) — z async endpointu je volej přes
``asyncio.to_thread(...)``, ať neblokují event loop.
"""
from __future__ import annotations

import io
import os
import uuid

from config import settings
from utils.field_crypto import decrypt_bytes, encrypt_bytes
from utils.logging import get_logger

logger = get_logger(__name__)

MAX_DIMENSION = 1024  # delší strana po resize (px)
WEBP_QUALITY = 82  # rozumný kompromis kvalita/velikost

# Podadresář pro nahrané zdravotní dokumenty (karta pacienta) — oddělený od
# fotek jídel (ty leží přímo v {upload_dir}/{user_id}/). Soubory jsou ŠIFROVANÉ.
MEDICAL_DOCS_SUBDIR = "medical_docs"


class InvalidPhotoError(ValueError):
    """FOOD03 (audit 2026-09-23): vstup NENÍ platný obrázek (nejde dekódovat /
    zmenšit / převést na WebP) ⇒ router odpoví 415 a mobil nahrávání vzdá.

    Všechno ostatní (chybějící šifrovací klíč, plný / nezapisovatelný disk,
    chybějící Pillow…) je PŘECHODNÁ chyba serveru ⇒ router 503 a mobil to
    zkusí znovu. Dřív router bral každou výjimku jako 415 ⇒ fotka se z fronty
    v telefonu potichu zahodila kvůli chybě na straně serveru (DK11).
    """


def _user_dir(user_id: int) -> str:
    """Adresář fotek daného uživatele (int() zabrání path traversalu)."""
    return os.path.join(settings.upload_dir, str(int(user_id)))


def get_meal_photo_path(user_id: int, event_id: int) -> str:
    """Absolutní cesta k WebP fotce daného meal eventu (nemusí existovat).

    Odvozeno JEN z ID — klientskému názvu souboru se nevěří.
    """
    return os.path.join(_user_dir(user_id), f"{int(event_id)}.webp")


def _encode_photo_webp_encrypted(raw_bytes: bytes) -> bytes:
    """Dekóduje obrázek, zmenší (max 1024 px), převede na WebP a ZAŠIFRUJE.

    Sdílené jádro pro fotku meal eventu i položky katalogu (2026-09-23) —
    ⭐ jeden mechanismus, ne dva. Vyhodí :class:`InvalidPhotoError`, když vstup
    není platný obrázek (router → 415); chyba šifrování propadne jako jiná
    výjimka (router → 503). SYNCHRONNÍ (Pillow CPU-bound).
    """
    # Pillow importujeme líně: modul storage_service se importuje při startu
    # (router ho táhne), ale PIL je potřeba až tady → když by Pillow chyběl,
    # nespadne celá app, jen samotné ukládání fotky.
    from PIL import Image

    # FOOD03: jen dekódování / resize / WebP = „neplatný obrázek" (415).
    # Šifrování a zápis na disk jsou MIMO tento blok ⇒ jejich chyba = 503.
    try:
        # Dekódování + resize + konverze. convert("RGB") kvůli WebP (sjednotí
        # paletové/RGBA vstupy) a zahodí EXIF (privacy).
        img = Image.open(io.BytesIO(raw_bytes))
        img = img.convert("RGB")
        img.thumbnail((MAX_DIMENSION, MAX_DIMENSION))  # in-place, zachová poměr stran

        # WebP renderujeme do paměti, ať můžeme obsah PŘED zápisem na disk
        # zašifrovat (D-02 at-rest). Cesta/UUID se nemění — mění se jen obsah.
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=WEBP_QUALITY, method=4)
        webp_bytes = buf.getvalue()
    except MemoryError:
        raise  # přechodný stav serveru, ne vada obrázku
    except Exception as exc:  # Pillow hází různé typy výjimek
        raise InvalidPhotoError(f"{type(exc).__name__}: {exc}"[:200]) from exc

    # D-02: Fernet šifrování obsahu souboru (fail-fast, když chybí klíč →
    # upload skončí chybou, radši než uložit plaintext v domnění, že je šifrovaný).
    return encrypt_bytes(webp_bytes)


def save_meal_photo(user_id: int, event_id: int, raw_bytes: bytes) -> str:
    """Zmenší + převede na WebP a uloží fotku. Vrací RELATIVNÍ cestu
    ``{user_id}/{event_id}.webp`` (ta se ukládá do meal_events.photo_path).

    SYNCHRONNÍ (Pillow CPU-bound) → volat přes ``asyncio.to_thread``.
    Vyhodí :class:`InvalidPhotoError`, když vstup není platný obrázek
    (router → 415); ``OSError`` zápisu / chyba šifrování = 503 (FOOD03).
    """
    stored_bytes = _encode_photo_webp_encrypted(raw_bytes)

    user_dir = _user_dir(user_id)
    os.makedirs(user_dir, exist_ok=True)
    abs_path = get_meal_photo_path(user_id, event_id)
    with open(abs_path, "wb") as fh:
        fh.write(stored_bytes)

    rel_path = os.path.join(str(int(user_id)), f"{int(event_id)}.webp")
    logger.info(
        "meal_photo.saved",
        user_id=user_id,
        event_id=event_id,
        bytes_in=len(raw_bytes),
    )
    return rel_path


# ─────────────────────────────────────────────────────────────────────────────
# Fotka POLOŽKY KATALOGU (``meals``, migrace 0087, 2026-09-23)
#
# Přání majitele: katalog se synchronizuje CELÝ, i s fotkami. Stejný vzor jako
# fotka meal eventu (resize → WebP → Fernet), jen jiný podadresář, aby se
# ``{meal_id}.webp`` nepletlo s ``{event_id}.webp`` (jiné namespace ID):
#
#     {upload_dir}/{user_id}/meals/{meal_id}.webp
#
# Cesta je odvozená JEN z ``user_id`` + ``meal_id`` (obojí int ověřený na
# serveru; vlastnictví jídla kontroluje ``MealService.get_or_404`` v routeru).
# ─────────────────────────────────────────────────────────────────────────────
CATALOG_PHOTOS_SUBDIR = "meals"


def _catalog_photos_dir(user_id: int) -> str:
    """Adresář fotek katalogu daného uživatele (int() = anti traversal)."""
    return os.path.join(_user_dir(user_id), CATALOG_PHOTOS_SUBDIR)


def get_catalog_photo_path(user_id: int, meal_id: int) -> str:
    """Absolutní cesta k WebP fotce položky katalogu (nemusí existovat)."""
    return os.path.join(_catalog_photos_dir(user_id), f"{int(meal_id)}.webp")


def save_catalog_photo(user_id: int, meal_id: int, raw_bytes: bytes) -> str:
    """Zmenší + převede na WebP, zašifruje a uloží fotku položky katalogu.
    Vrací RELATIVNÍ cestu ``{user_id}/meals/{meal_id}.webp`` (→ meals.photo_path).

    SYNCHRONNÍ (Pillow CPU-bound) → volat přes ``asyncio.to_thread``.
    Vyhodí výjimku, když vstup není platný obrázek (router → 415).
    """
    stored_bytes = _encode_photo_webp_encrypted(raw_bytes)

    photo_dir = _catalog_photos_dir(user_id)
    os.makedirs(photo_dir, exist_ok=True)
    abs_path = get_catalog_photo_path(user_id, meal_id)
    with open(abs_path, "wb") as fh:
        fh.write(stored_bytes)

    rel_path = os.path.join(
        str(int(user_id)), CATALOG_PHOTOS_SUBDIR, f"{int(meal_id)}.webp"
    )
    logger.info(
        "catalog_photo.saved",
        user_id=user_id,
        meal_id=meal_id,
        bytes_in=len(raw_bytes),
    )
    return rel_path


def read_catalog_photo_bytes(user_id: int, meal_id: int) -> bytes:
    """Načte fotku položky katalogu z disku a DEŠIFRUJE → plaintext WebP.
    ``FileNotFoundError`` propaguje volajícímu (router → 404). SYNCHRONNÍ →
    volat přes ``asyncio.to_thread``."""
    abs_path = get_catalog_photo_path(user_id, meal_id)
    with open(abs_path, "rb") as fh:
        return decrypt_bytes(fh.read())


def delete_catalog_photo(user_id: int, meal_id: int) -> bool:
    """Smaže fotku položky katalogu, pokud existuje. Vrací True když se něco
    smazalo, False když soubor neexistoval."""
    abs_path = get_catalog_photo_path(user_id, meal_id)
    try:
        os.remove(abs_path)
        logger.info("catalog_photo.deleted", user_id=user_id, meal_id=meal_id)
        return True
    except FileNotFoundError:
        return False


def read_meal_photo_bytes(user_id: int, event_id: int) -> bytes:
    """Načte fotku z disku a (přechodně) DEŠIFRUJE → plaintext WebP bytes pro
    servírování mobilu. Legacy (nešifrované) soubory projdou beze změny
    (``decrypt_bytes`` fallback). ``FileNotFoundError`` propaguje volajícímu
    (router → 404). SYNCHRONNÍ (I/O + Fernet) → volat přes ``asyncio.to_thread``."""
    abs_path = get_meal_photo_path(user_id, event_id)
    with open(abs_path, "rb") as fh:
        return decrypt_bytes(fh.read())


def delete_meal_photo(user_id: int, event_id: int) -> bool:
    """Smaže fotku daného meal eventu, pokud existuje. Vrací True když se
    něco smazalo, False když soubor neexistoval."""
    abs_path = get_meal_photo_path(user_id, event_id)
    try:
        os.remove(abs_path)
        logger.info("meal_photo.deleted", user_id=user_id, event_id=event_id)
        return True
    except FileNotFoundError:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Zdravotní dokumenty (karta pacienta, Fáze B) — ŠIFROVANÉ bloby
#
# Na rozdíl od fotek jídel se dokument NEpřevádí (PDF musí zůstat PDF) — uloží se
# přesně tak, jak přišel, jen zašifrovaný Fernetem (D-02 app-vrstva, stejný klíč
# jako fotky). Název souboru je server-generovaný uuid (klientskému názvu se
# nevěří — path traversal). ``file_ref`` = relativní cesta uložená v DB.
# ─────────────────────────────────────────────────────────────────────────────
def _medical_docs_dir(user_id: int) -> str:
    """Adresář zdravotních dokumentů daného uživatele (int() = anti traversal)."""
    return os.path.join(_user_dir(user_id), MEDICAL_DOCS_SUBDIR)


def _doc_abs_path_from_ref(user_id: int, file_ref: str) -> str:
    """Absolutní cesta k dokumentu z ``file_ref`` s ochranou proti path traversalu.

    Použije se JEN basename z ``file_ref`` (server-generovaný uuid) spojený s
    adresářem dokumentů daného uživatele → výsledek nikdy neopustí user dir,
    i kdyby ``file_ref`` obsahoval `..` nebo absolutní cestu.
    """
    base = _medical_docs_dir(user_id)
    fname = os.path.basename(file_ref)  # zahodí případné adresářové části
    abs_path = os.path.normpath(os.path.join(base, fname))
    # obranný pás: výsledek musí zůstat uvnitř base
    if os.path.commonpath([abs_path, base]) != os.path.normpath(base):
        raise ValueError("path_traversal_detected")
    return abs_path


def save_medical_document(user_id: int, raw_bytes: bytes) -> str:
    """Zašifruje (Fernet) a uloží dokument. Vrací RELATIVNÍ ``file_ref``
    ``{user_id}/medical_docs/{uuid}.enc`` (ukládá se do medical_documents.file_ref).

    SYNCHRONNÍ (Fernet CPU/IO) → volat přes ``asyncio.to_thread``. Fail-fast při
    chybějícím šifrovacím klíči (radši selhat než uložit citlivý dokument v plain).
    """
    # D-02: obsah šifrujeme PŘED zápisem na disk (fail-fast bez klíče).
    stored_bytes = encrypt_bytes(raw_bytes)

    doc_dir = _medical_docs_dir(user_id)
    os.makedirs(doc_dir, exist_ok=True)
    fname = f"{uuid.uuid4().hex}.enc"
    abs_path = os.path.join(doc_dir, fname)
    with open(abs_path, "wb") as fh:
        fh.write(stored_bytes)

    rel_path = os.path.join(str(int(user_id)), MEDICAL_DOCS_SUBDIR, fname)
    logger.info(
        "medical_document.saved", user_id=user_id, bytes_in=len(raw_bytes)
    )
    return rel_path


def read_medical_document_bytes(user_id: int, file_ref: str) -> bytes:
    """Načte dokument z disku a DEŠIFRUJE → plaintext bytes pro download.
    Legacy (nešifrované) soubory projdou beze změny (``decrypt_bytes`` fallback).
    ``FileNotFoundError`` propaguje volajícímu (router → 404). SYNCHRONNÍ →
    volat přes ``asyncio.to_thread``."""
    abs_path = _doc_abs_path_from_ref(user_id, file_ref)
    with open(abs_path, "rb") as fh:
        return decrypt_bytes(fh.read())


def delete_medical_document(user_id: int, file_ref: str) -> bool:
    """Smaže soubor dokumentu, pokud existuje. Vrací True když se něco smazalo."""
    try:
        os.remove(_doc_abs_path_from_ref(user_id, file_ref))
        logger.info("medical_document.deleted", user_id=user_id)
        return True
    except FileNotFoundError:
        return False
