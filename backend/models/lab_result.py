"""lab_results — strukturované krevní/lab hodnoty (karta pacienta, Fáze B).

Jedna hodnota jednoho markeru (``test_code``) v čase. Zadává se ručně (``source``
= 'manual') nebo v budoucnu předvyplní z nahraného dokumentu (``source`` = 'doc').

Zásady (viz docs/DESIGN-karta-pacienta-a-consent.md, B1):
  * **Hodnoty jsou BĚŽNÉ sloupce (plaintext v DB), NE app-vrstvě šifrované.**
    Musí zůstat dotazovatelné pro pozdější korelace (GMI vs. měřený HbA1c, lab
    marker × CGM metriky). Chrání je disk/volume šifrování Postgresu (D-02
    disk-vrstva), stejně jako glukózu/inzulín/cíle v profilu. App-vrstvě
    (Fernet) se šifrují jen NEdotazované bloby — tj. nahrané *dokumenty*
    (models/medical_document.py), ne tyhle hodnoty.
  * Multi-user od začátku: ``user_id`` FK ondelete CASCADE + index; veškeré
    čtení/zápis scope-ované na current_usera v routeru (tenant izolace). Žádné
    hardcoded ID.
  * ``test_code`` je volný String (enum-LIKE) — kanonická sada + jednotky +
    referenční rozmezí žijí v ``utils/lab_catalog.py`` (rozšiřitelné bez migrace).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class LabResult(Base):
    __tablename__ = "lab_results"
    __table_args__ = (
        Index("ix_lab_results_user_id", "user_id"),
        # per-marker time-series čtení + budoucí korelace (WHERE user_id, test_code
        # ORDER BY taken_at).
        Index("ix_lab_results_user_code_taken", "user_id", "test_code", "taken_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Kanonický kód markeru (hba1c, ldl, hdl, total_chol, triglycerides,
    # creatinine, egfr, alt, ast, tsh, ft4, c_peptide, vit_d, …). Katalog s
    # jednotkami + ref. rozmezím v utils/lab_catalog.py. String kvůli
    # rozšiřitelnosti (nové markery bez migrace).
    test_code: Mapped[str] = mapped_column(String(50), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(30), nullable=False)
    # Referenční rozmezí laboratoře (nullable — ne každý marker/lab ho uvádí).
    ref_low: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ref_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Kdy byl odběr proveden (tz-aware — house rule: nikdy naivní DateTime).
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Původ hodnoty: 'manual' (ručně zadáno) | 'doc' (z nahraného dokumentu).
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="manual"
    )
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
