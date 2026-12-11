"""M3-003 Vlna D: serverová ZÁLOHA konfigurace inzulínových per (vč. stavu náplně).

PROČ: kanonický `PenConfig` žije v mobilu ve `FlutterSecureStorage` (klíč
`pen_configs`). Secure storage se **nepřenáší na nový telefon** (Keystore je
per-zařízení + `data_extraction_rules.xml` vylučuje sharedpref z backupu), takže
při výměně telefonu se nevratně ztratí informace „zbývá 120 U, jehla 3. vpich,
náplň vyměněna 25. 7.". Tahle tabulka je záloha/obnovovací bod — NE nový zdroj
pravdy.

⚠️ ZDROJ PRAVDY: **mobil**. Server drží jen poslední nahlášený stav.
Server tyhle sloupce NEPOUŽÍVÁ k žádnému klinickému výpočtu (IOB, bolus, TDD).

⚠️ SUBTYP — dvě tabulky, ŽÁDNÁ kolize:
  • `insulin_pen_subtypes` (M236b, klíč `user_id` + `insulin_name`) zůstává
    JEDINÝM zdrojem pravdy pro **serverový IOB** výpočet.
  • `user_pen_configs.insulin_subtype` (klíč `user_id` + `pen_id` = SÉRIOVÉ ČÍSLO)
    je jen mirror pro obnovu zařízení. Serverový kód ho NESMÍ číst pro IOB.
  Klíče se nepřekrývají (jméno vs. sériové číslo), proto obojí může koexistovat.

Multi-user od začátku: `user_id` FK ondelete CASCADE, unique (user_id, pen_id),
veškeré čtení/zápis scopované na current_usera v routeru (žádné hardcoded ID).
`is_deleted` = soft delete (tombstone) pro budoucí change-feed; GET vrací jen
nesmazané.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class UserPenConfig(Base):
    __tablename__ = "user_pen_configs"
    __table_args__ = (
        UniqueConstraint("user_id", "pen_id", name="uq_user_pen_configs_user_pen"),
        Index("ix_user_pen_configs_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Sériové číslo pera z NFC skenu (v mobilu `PenConfig.penId`). Identita řádku.
    pen_id: Mapped[str] = mapped_column(String(100), nullable=False)
    # Uživatelský název („Ranní bazál").
    name: Mapped[str] = mapped_column(String(100), nullable=False, server_default="")
    # 'rapid' | 'long'
    insulin_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="rapid"
    )
    # 'blue' | 'grey' | 'none' — volba uživatele, žádná konvence.
    color: Mapped[str] = mapped_column(String(20), nullable=False, server_default="none")
    # Mirror mobilního subtypu (fiasp/novorapid/…). NEČTE se pro IOB — viz docstring.
    insulin_subtype: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # ── I11: stav náplně ─────────────────────────────────────────────────────
    cartridge_full_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cartridge_remaining_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    low_threshold_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cartridge_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    tracking_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )

    # ── I15: stav jehly ──────────────────────────────────────────────────────
    needle_tracking_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    needle_injection_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    needle_changed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    needle_max_injections: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ── B6: krok pera (0,5 / 1,0 U) ──────────────────────────────────────────
    # ⭐ Medicínský audit 2026-10 (migrace 0099): fyzická vlastnost pera, ne
    # klinický parametr. Jen ZÁLOHA nastavení z mobilu (obnova na novém
    # telefonu). ⛔ Server ho NEČTE pro výpočet ani pro „Na pero" — krok posílá
    # mobil v `/suggest` (`pen_step_u`, NOC-OTAZKY B18). NULL = nenahlášeno.
    dose_step_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # ── metadata ─────────────────────────────────────────────────────────────
    # Soft delete (tombstone) — pero smazané v mobilu se jen označí, ať se
    # nevrátí při obnově a ať na to může navázat budoucí change-feed.
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
