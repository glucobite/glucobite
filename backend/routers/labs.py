"""Karta pacienta / Labs (Fáze B foundation) — strukturované lab hodnoty +
archiv nahraných dokumentů od doktora.

Endpointy (vše pod /api/v1, prefix /labs; VŠE user-scoped přes get_current_user):

  GET    /labs/catalog                 → kanonický katalog markerů (jednotky + ref.
                                          rozmezí) pro UI formulář (žádné PHI)
  GET    /labs/results?test_code=       → seznam lab hodnot (volitelně filtr markeru)
  POST   /labs/results                  → zadat lab hodnotu
  PATCH  /labs/results/{id}             → upravit
  DELETE /labs/results/{id}             → smazat
  POST   /labs/documents                → nahrát dokument (multipart → ŠIFROVANĚ na disk)
  GET    /labs/documents                → seznam dokumentů (metadata)
  GET    /labs/documents/{id}/download  → stáhnout (dešifruje a vrátí)
  DELETE /labs/documents/{id}           → smazat (řádek + šifrovaný soubor)

Zásady:
  * Multi-user / tenant izolace: KAŽDÝ dotaz filtruje na current_user.id; každý
    {id} endpoint ověří vlastnictví (id + user_id), jinak 404. Žádné hardcoded ID.
  * **Hodnoty = plaintext sloupce** (dotazovatelné pro pozdější korelace) —
    chráněné disk-šifrováním. **Dokumenty = ŠIFROVANÉ bloby** na disku
    (storage_service, Fernet D-02) — stejně jako fotky jídel.
  * **Consent-gate NON-ENFORCING**: `require_consent('labs_docs_processing')` na
    všech datových cestách. Dokud `settings.consent_enforced` == False (default),
    NEBLOKUJE — jen připraveno (D-01). Katalog gate nemá (není to PHI).
  * **Audit** (D-04): sensitive read/write se logují jako `labs.read` / `labs.write`.
"""
from __future__ import annotations

import asyncio
import unicodedata
from datetime import date, datetime, timezone
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel, Field

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from middleware.rate_limit import _client_ip
from models.consent_purpose import ConsentPurpose
from models.lab_result import LabResult
from models.medical_document import MedicalDocument
from routers.auth import get_current_user
from services import storage_service
from services.audit_service import AuditService
from utils.consent_gate import require_consent
from utils.file_magic import detect_content_type
from utils.lab_catalog import LAB_CATALOG, is_known_code
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/labs", tags=["labs"])

# Consent dependency (NON-ENFORCING dokud consent_enforced=False) — jeden objekt
# sdílený všemi datovými routami.
_LABS_CONSENT = Depends(require_consent(ConsentPurpose.LABS_DOCS_PROCESSING.value))

# Upload dokumentů: bounded read (chrání paměť) + allowlist typů.
_MAX_DOCUMENT_BYTES = 15 * 1024 * 1024  # 15 MB
_ALLOWED_DOC_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg", "image/jpg", "image/png", "image/webp",
    "image/heic", "image/heif", "image/tiff",
}
_ALLOWED_DOC_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff",
}
_DOC_KINDS = {"lab_report", "discharge", "imaging", "other"}

_EXTENSION_CONTENT_TYPES = {
    ".pdf": {"application/pdf"},
    ".jpg": {"image/jpeg"}, ".jpeg": {"image/jpeg"},
    ".png": {"image/png"},
    ".webp": {"image/webp"},
    ".heic": {"image/heic", "image/heif"},
    ".heif": {"image/heic", "image/heif"},
    ".tif": {"image/tiff"}, ".tiff": {"image/tiff"},
}
_DECLARED_CONTENT_TYPE_ALIASES = {
    "image/jpg": "image/jpeg",
}


def _detect_document_content_type(raw: bytes) -> Optional[str]:
    """Small allowlisted magic-byte detector for labs documents (GB-039).

    2026-09-23: samotná detekce vytažena do ``utils.file_magic`` (sdílí ji
    fotka položky katalogu v ``routers/meals``). Tady zůstává jen obálka.
    """
    return detect_content_type(raw)


# --------------------------------------------------------------------------- IO
class LabMarkerOut(BaseModel):
    code: str
    label: str
    unit: str
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    category: str
    decimals: int


class LabResultCreate(FiniteFloatModel):
    test_code: str = Field(..., min_length=1, max_length=50)
    value: float
    unit: str = Field(..., min_length=1, max_length=30)
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    taken_at: AwareDatetime  # tz-aware (house rule)
    source: Literal["manual", "doc"] = "manual"
    note: Optional[str] = Field(None, max_length=500)


class LabResultUpdate(FiniteFloatModel):
    test_code: Optional[str] = Field(None, min_length=1, max_length=50)
    value: Optional[float] = None
    unit: Optional[str] = Field(None, min_length=1, max_length=30)
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    taken_at: Optional[AwareDatetime] = None
    source: Optional[Literal["manual", "doc"]] = None
    note: Optional[str] = Field(None, max_length=500)


class LabResultResponse(BaseModel):
    id: int
    test_code: str
    value: float
    unit: str
    ref_low: Optional[float] = None
    ref_high: Optional[float] = None
    taken_at: datetime
    source: str
    note: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class DocumentResponse(BaseModel):
    id: int
    kind: str
    original_name: str
    content_type: Optional[str] = None
    size_bytes: Optional[int] = None
    taken_at: Optional[date] = None
    linked_lab_id: Optional[int] = None
    uploaded_at: datetime


# ------------------------------------------------------------------- helpers
def _client_context(request: Request) -> tuple[Optional[str], Optional[str]]:
    """Kontext pro audit: důvěryhodná klientská IP (X-Real-IP od nginx) + oříznutý
    User-Agent (audit sloupec je String(500))."""
    ip = _client_ip(request)
    ua = request.headers.get("user-agent")
    return ip, (ua[:500] if ua else None)


async def _audit(
    db: AsyncSession,
    request: Request,
    user_id: int,
    action: str,
    *,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    meta: Optional[dict] = None,
) -> None:
    """Zaloguj sensitive labs read/write (D-04). Caller je zodpovědný za commit
    (write cesty commitují svou mutaci; read cesty commitují jen tenhle audit)."""
    ip, ua = _client_context(request)
    await AuditService(db).log(
        action=action,
        user_id=user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        new_value=meta,
        ip_address=ip,
        user_agent=ua,
    )


async def _get_owned_result(db: AsyncSession, result_id: int, user_id: int) -> LabResult:
    """Načti lab hodnotu ve vlastnictví usera, jinak 404 (tenant izolace)."""
    res = await db.execute(
        select(LabResult).where(
            LabResult.id == result_id, LabResult.user_id == user_id
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lab_result_not_found")
    return row


async def _get_owned_document(db: AsyncSession, doc_id: int, user_id: int) -> MedicalDocument:
    """Načti dokument ve vlastnictví usera, jinak 404 (tenant izolace)."""
    res = await db.execute(
        select(MedicalDocument).where(
            MedicalDocument.id == doc_id, MedicalDocument.user_id == user_id
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="document_not_found")
    return row


def _sanitize_header_filename(name: Optional[str]) -> str:
    """Bezpečný filename do Content-Disposition (bez uvozovek/řídicích znaků)."""
    if not name:
        return "document"
    cleaned = "".join(c for c in name if c.isprintable() and c not in '"\\')
    cleaned = cleaned.replace("\r", "").replace("\n", "").strip()
    return cleaned or "document"


def _content_disposition_attachment(name: Optional[str]) -> str:
    """HR01 (audit 2026-09-23): Content-Disposition bezpečný pro latin-1 hlavičku.

    Starlette kóduje hlavičky latin-1 ⇒ „lékařská_zpráva.pdf" / „文档.pdf" dřív
    shodily download na ``UnicodeEncodeError`` (500). Podle RFC 6266 / 5987:
    ``filename="<ASCII náhrada>"`` pro staré klienty + ``filename*=UTF-8''<%XX>``
    s původním názvem. Čištění řídicích znaků / uvozovek zůstává.
    """
    safe_name = _sanitize_header_filename(name)
    ascii_name = (
        unicodedata.normalize("NFKD", safe_name)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    ascii_name = "".join(
        c if c.isprintable() and c not in '"\\;' else "_" for c in ascii_name
    ).strip()
    # Z názvu nezbylo nic čitelného (např. „文档.pdf" → „.pdf") ⇒ „document.pdf".
    stem, dot, ext = ascii_name.rpartition(".")
    if not ascii_name or (dot and not stem.strip("._ ")) or not ascii_name.strip("._ "):
        ascii_name = f"document.{ext}" if dot and ext else "document"
    encoded = quote(safe_name, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


# --------------------------------------------------------------- CATALOG (ref data)
@router.get(
    "/catalog",
    response_model=list[LabMarkerOut],
    summary="Katalog lab markerů",
    description=(
        "Kanonická sada markerů (kód, název, výchozí jednotka + referenční "
        "rozmezí, kategorie) pro formulář zadávání. Referenční rozmezí jsou "
        "VÝCHOZÍ — uživatel je u hodnoty může přepsat dle své laboratoře. "
        "Statická reference (žádné PHI) → bez consent-gate a auditu."
    ),
)
async def get_catalog(
    current_user=Depends(get_current_user),
) -> list[LabMarkerOut]:
    return [LabMarkerOut(**m) for m in LAB_CATALOG]


# ------------------------------------------------------------------- lab results
@router.get(
    "/results",
    response_model=list[LabResultResponse],
    dependencies=[_LABS_CONSENT],
    summary="Seznam lab hodnot",
    description="Lab hodnoty current usera (nejnovější první), volitelně filtr `test_code`.",
)
async def list_results(
    request: Request,
    test_code: Optional[str] = Query(None, max_length=50),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LabResultResponse]:
    stmt = select(LabResult).where(LabResult.user_id == current_user.id)
    if test_code:
        stmt = stmt.where(LabResult.test_code == test_code)
    stmt = stmt.order_by(LabResult.taken_at.desc(), LabResult.id.desc())
    res = await db.execute(stmt)
    rows = res.scalars().all()

    await _audit(
        db, request, current_user.id, "labs.read",
        entity_type="lab_result",
        meta={"count": len(rows), "test_code": test_code},
    )
    await db.commit()  # persist audit row (get_db necommituje)
    return [LabResultResponse.model_validate(r, from_attributes=True) for r in rows]


@router.post(
    "/results",
    response_model=LabResultResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_LABS_CONSENT],
    summary="Zadat lab hodnotu",
)
async def create_result(
    body: LabResultCreate,
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LabResultResponse:
    if not is_known_code(body.test_code):
        # NEblokujeme (test_code je rozšiřitelný) — jen upozorníme v logu.
        logger.info("labs.unknown_test_code", user_id=current_user.id, test_code=body.test_code)

    row = LabResult(
        user_id=current_user.id,
        test_code=body.test_code,
        value=body.value,
        unit=body.unit,
        ref_low=body.ref_low,
        ref_high=body.ref_high,
        taken_at=body.taken_at,
        source=body.source,
        note=body.note,
    )
    db.add(row)
    await db.flush()  # získat id pro audit
    await _audit(
        db, request, current_user.id, "labs.write",
        entity_type="lab_result", entity_id=row.id,
        meta={"op": "create", "test_code": row.test_code},
    )
    await db.commit()
    await db.refresh(row)
    logger.info("labs.result_created", user_id=current_user.id, result_id=row.id, test_code=row.test_code)
    return LabResultResponse.model_validate(row, from_attributes=True)


@router.patch(
    "/results/{result_id}",
    response_model=LabResultResponse,
    dependencies=[_LABS_CONSENT],
    summary="Upravit lab hodnotu",
)
async def update_result(
    result_id: int,
    body: LabResultUpdate,
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LabResultResponse:
    row = await _get_owned_result(db, result_id, current_user.id)
    update_data = body.model_dump(exclude_unset=True)
    for field_name, value in update_data.items():
        setattr(row, field_name, value)
    row.updated_at = datetime.now(timezone.utc)

    await _audit(
        db, request, current_user.id, "labs.write",
        entity_type="lab_result", entity_id=row.id,
        meta={"op": "update", "fields": list(update_data.keys())},
    )
    await db.commit()
    await db.refresh(row)
    logger.info("labs.result_updated", user_id=current_user.id, result_id=row.id)
    return LabResultResponse.model_validate(row, from_attributes=True)


@router.delete(
    "/results/{result_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[_LABS_CONSENT],
    summary="Smazat lab hodnotu",
)
async def delete_result(
    result_id: int,
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await _get_owned_result(db, result_id, current_user.id)
    await db.delete(row)
    await _audit(
        db, request, current_user.id, "labs.write",
        entity_type="lab_result", entity_id=result_id,
        meta={"op": "delete"},
    )
    await db.commit()
    logger.info("labs.result_deleted", user_id=current_user.id, result_id=result_id)


# --------------------------------------------------------------------- documents
@router.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_LABS_CONSENT],
    summary="Nahrát dokument (PDF/foto)",
    description=(
        "multipart/form-data: `file` (PDF/obrázek, max 15 MB) + volitelně `kind` "
        "(lab_report|discharge|imaging|other), `taken_at` (YYYY-MM-DD), "
        "`linked_lab_id`. Soubor se uloží ŠIFROVANĚ na disk (Fernet) — v DB je jen "
        "metadata + file_ref."
    ),
    responses={
        413: {"description": "Soubor je příliš velký (max 15 MB)"},
        415: {"description": "Nepodporovaný typ souboru"},
    },
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    kind: str = Form("other"),
    taken_at: Optional[date] = Form(None),
    linked_lab_id: Optional[int] = Form(None),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    if kind not in _DOC_KINDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"invalid_kind:{kind}",
        )

    # Typ souboru — allowlist podle content-type NEBO přípony (klienti občas
    # posílají octet-stream). Jinak 415.
    original_name = file.filename or "document"
    ext = ("." + original_name.rsplit(".", 1)[-1].lower()) if "." in original_name else ""
    ctype = (file.content_type or "").lower()
    if ctype not in _ALLOWED_DOC_CONTENT_TYPES and ext not in _ALLOWED_DOC_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="unsupported_file_type",
        )

    # Volitelné spojení s lab hodnotou — musí patřit uživateli (jinak 404).
    if linked_lab_id is not None:
        await _get_owned_result(db, linked_lab_id, current_user.id)

    # Bounded read — max 15 MB + 1 B; víc = 413 (klient nevyčerpá paměť serveru).
    raw = await file.read(_MAX_DOCUMENT_BYTES + 1)
    if len(raw) > _MAX_DOCUMENT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="file_too_large",
        )
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="empty_file",
        )

    detected_type = _detect_document_content_type(raw)
    if detected_type is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="invalid_file_content",
        )
    expected_for_ext = _EXTENSION_CONTENT_TYPES.get(ext)
    if expected_for_ext is not None and detected_type not in expected_for_ext:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="file_type_mismatch",
        )
    normalized_declared = _DECLARED_CONTENT_TYPE_ALIASES.get(ctype, ctype)
    if (
        normalized_declared
        and normalized_declared != "application/octet-stream"
        and normalized_declared != detected_type
        and not ({normalized_declared, detected_type} <= {"image/heic", "image/heif"})
    ):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="file_type_mismatch",
        )

    # Zašifruj + ulož na disk (Fernet, CPU/IO) mimo event loop.
    file_ref = await asyncio.to_thread(
        storage_service.save_medical_document, current_user.id, raw
    )

    row = MedicalDocument(
        user_id=current_user.id,
        kind=kind,
        file_ref=file_ref,
        original_name=original_name[:255],
        content_type=detected_type,
        size_bytes=len(raw),
        taken_at=taken_at,
        linked_lab_id=linked_lab_id,
    )
    db.add(row)
    try:
        await db.flush()  # id pro audit
        await _audit(
            db, request, current_user.id, "labs.write",
            entity_type="medical_document", entity_id=row.id,
            meta={"op": "upload", "kind": kind, "bytes": len(raw)},
        )
        await db.commit()
    except Exception:
        # DB zápis selhal → ukliď osiřelý zašifrovaný soubor, ať nezůstane blob.
        await db.rollback()
        await asyncio.to_thread(
            storage_service.delete_medical_document, current_user.id, file_ref
        )
        raise
    await db.refresh(row)
    logger.info("labs.document_uploaded", user_id=current_user.id, document_id=row.id, kind=kind)
    return DocumentResponse.model_validate(row, from_attributes=True)


@router.get(
    "/documents",
    response_model=list[DocumentResponse],
    dependencies=[_LABS_CONSENT],
    summary="Seznam dokumentů",
    description="Metadata dokumentů current usera (nejnovější první). Bez obsahu souboru.",
)
async def list_documents(
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentResponse]:
    res = await db.execute(
        select(MedicalDocument)
        .where(MedicalDocument.user_id == current_user.id)
        .order_by(MedicalDocument.uploaded_at.desc(), MedicalDocument.id.desc())
    )
    rows = res.scalars().all()
    await _audit(
        db, request, current_user.id, "labs.read",
        entity_type="medical_document", meta={"count": len(rows)},
    )
    await db.commit()
    return [DocumentResponse.model_validate(r, from_attributes=True) for r in rows]


@router.get(
    "/documents/{document_id}/download",
    dependencies=[_LABS_CONSENT],
    summary="Stáhnout dokument",
    description="Dešifruje a vrátí obsah dokumentu (user-scoped). 404 když nepatří userovi.",
    responses={200: {"description": "Obsah dokumentu (dešifrovaný)"}},
)
async def download_document(
    document_id: int,
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await _get_owned_document(db, document_id, current_user.id)
    try:
        data = await asyncio.to_thread(
            storage_service.read_medical_document_bytes, current_user.id, row.file_ref
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="document_file_missing"
        )

    await _audit(
        db, request, current_user.id, "labs.read",
        entity_type="medical_document", entity_id=row.id,
        meta={"op": "download"},
    )
    await db.commit()

    # Historical rows may contain a client-supplied content type. Re-detect it
    # and fall back to octet-stream instead of trusting stored metadata.
    media_type = _detect_document_content_type(data) or "application/octet-stream"
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": _content_disposition_attachment(row.original_name),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[_LABS_CONSENT],
    summary="Smazat dokument",
)
async def delete_document(
    document_id: int,
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await _get_owned_document(db, document_id, current_user.id)
    file_ref = row.file_ref
    # HR08 (audit 2026-09-23): NEJDŘÍV šifrovaný soubor, AŽ POTOM řádek.
    # Dřív se commitnul smazaný řádek a teprve pak mazal blob; když mazání
    # souboru selhalo (PermissionError, disk), klient dostal 500, retry 404
    # a osiřelý zdravotní dokument zůstal na disku (a dostal se i do exportu
    # dat) až do smazání účtu. Teď: chyba souboru ⇒ 503 a řádek ZŮSTANE,
    # uživatel může mazání zopakovat. Chybějící soubor (FileNotFoundError)
    # storage toleruje ⇒ retry po částečném úspěchu projde (204).
    try:
        await asyncio.to_thread(
            storage_service.delete_medical_document, current_user.id, file_ref
        )
    except Exception as exc:  # jakákoli chyba úložiště = přechodná; řádek zůstává
        logger.error(
            "labs.document_delete_file_failed",
            user_id=current_user.id,
            document_id=document_id,
            error_type=type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="document_delete_failed_retry",
        )
    await db.delete(row)
    await _audit(
        db, request, current_user.id, "labs.write",
        entity_type="medical_document", entity_id=document_id,
        meta={"op": "delete"},
    )
    await db.commit()
    logger.info("labs.document_deleted", user_id=current_user.id, document_id=document_id)
