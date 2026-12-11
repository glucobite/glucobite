"""dataset_artifacts — registr persistovaných de-id datasetových kopií (K7).

Kdykoli se de-id dataset ZAPÍŠE na disk (``scripts/export_deid_dataset --apply``),
zaeviduje se sem řádek: cesta k souboru + seznam ``subject_ids`` (PSEUDONYMY),
které v něm jsou. Umožňuje SLA výmaz: když uživatel odvolá ``model_training``,
``purge_artifacts_for_subject`` najde všechny artefakty s jeho pseudonymem, smaže
soubory na disku a označí řádek ``deleted_at`` — persistovaná kopie s odvolanými
daty nepřežije.

Registr sám je de-identifikovaný (jen pseudonymy, žádné user_id / PII).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class DatasetArtifact(Base):
    __tablename__ = "dataset_artifacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Stabilní ID exportu (uuid) — dohledatelnost v auditu.
    artifact_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # Absolutní / relativní cesta k zapsanému JSON souboru.
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    # Pseudonymy subjektů obsažených v tomto artefaktu (pro cílený výmaz).
    subject_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Kdy byl artefakt smazán (SLA výmaz po odvolání souhlasu). NULL = živý.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
