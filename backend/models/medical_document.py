"""medical_documents — archiv celých zpráv/dokumentů od doktora (karta pacienta).

Nahraný PDF/foto (lab report, propouštěcí zpráva, snímek…) uložený jako
**ŠIFROVANÝ blob na disku** (Fernet, D-02 app-vrstva — stejně jako fotky jídel;
viz services/storage_service.save_medical_document). V DB je jen metadata +
``file_ref`` (relativní cesta k šifrovanému souboru). Samotný obsah souboru je
citlivý a NEdotazovaný → patří do app-vrstvého šifrování (na rozdíl od
strukturovaných lab hodnot, které zůstávají plaintext kvůli korelacím).

Zásady:
  * Multi-user: ``user_id`` FK ondelete CASCADE + index; čtení/zápis scope-ované
    na current_usera (tenant izolace). ``file_ref`` je server-generovaný (uuid) —
    klientskému názvu se nevěří (path-traversal), ``original_name`` se drží jen
    pro zobrazení.
  * ``linked_lab_id`` volitelně spojí dokument s konkrétní lab hodnotou
    (ondelete SET NULL — smazání hodnoty dokument nezahodí).
"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class MedicalDocument(Base):
    __tablename__ = "medical_documents"
    __table_args__ = (
        Index("ix_medical_documents_user_id", "user_id"),
        Index("ix_medical_documents_linked_lab_id", "linked_lab_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # 'lab_report' | 'discharge' | 'imaging' | 'other'
    kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default="other")
    # Relativní cesta k ŠIFROVANÉMU souboru pod upload_dir (server-generovaný uuid).
    file_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    # Původní název od klienta — jen pro zobrazení (NEpoužívá se pro cestu).
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # MIME typ + velikost originálu — pro korektní download (Content-Type) a UI.
    content_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Datum dokumentu (nullable — nemusí být známé).
    taken_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Volitelné spojení s konkrétní lab hodnotou (SET NULL při smazání hodnoty).
    linked_lab_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("lab_results.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
