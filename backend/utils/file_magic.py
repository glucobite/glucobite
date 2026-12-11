"""Detekce typu souboru podle MAGIC BYTES (ne podle přípony).

⛔ Příponě ani ``Content-Type`` od klienta se nevěří — obojí si útočník
nastaví, jak chce. Jediný důkaz o obsahu je obsah sám. Tenhle modul je
malý allowlistovaný detektor (žádná závislost na ``python-magic``/libmagic).

Původně žil jako ``routers/labs._detect_document_content_type`` (GB-039);
2026-09-23 vytažen sem, aby fotka položky katalogu (``routers/meals``)
používala TENTÝŽ detektor — ⭐ jeden mechanismus, ne dva.
"""
from __future__ import annotations

from typing import Optional

#: Typy, které smí být FOTKA jídla (katalog i meal event). HEIC/TIFF sem
#: ⛔ nepatří: Pillow je bez pluginu nedekóduje, takže by stejně skončily 415 —
#: a mobil (``image_picker``) posílá JPEG/PNG/WebP.
IMAGE_PHOTO_CONTENT_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


def detect_content_type(raw: bytes) -> Optional[str]:
    """Vrátí MIME typ podle magic bytes, nebo ``None`` pro neznámý obsah."""
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if len(raw) >= 12 and raw[4:8] == b"ftyp":
        brand = raw[8:12]
        if brand in {b"heic", b"heix", b"hevc", b"hevx"}:
            return "image/heic"
        if brand in {b"mif1", b"msf1", b"heif"}:
            return "image/heif"
    return None


def is_photo_image(raw: bytes) -> bool:
    """True, když obsah začíná magic bytes JPEG/PNG/WebP (allowlist fotky)."""
    return detect_content_type(raw) in IMAGE_PHOTO_CONTENT_TYPES
