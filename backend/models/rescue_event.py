"""
Rescue Events — záznamy léčby hypoglykémie.

DOMÉNA JE V GRAMECH (změna 2026-08-05, migrace 0071)
----------------------------------------------------
Dřív tu stálo „pseudojednotky — NIKDY sacharidy v gramech". To pravidlo padlo,
a to vědomě:

* zbytek appky gramy dávno umí (``meals.carbs_grams`` od migrace 0021, ICR
  větev dávkovače, sekce ``nutrition`` v reportu, ``meal_carbs_snapshot``
  pro Model B) — rescue bylo POSLEDNÍ místo, kde chyběly,
* z pseudojednotky se nedá spočítat kompenzace hypoglykémie, protože mapovací
  tabulka jednotka→gramy nikde neexistovala,
* a hlavně: pseudojednotka zahazuje **rychlost nástupu**. Kostka cukru je
  sacharóza (tělo ji musí rozštěpit), hroznový cukr je glukóza (vstřebá se
  přímo) — v hypoglykémii je to zásadní rozdíl, ne kosmetika.

Takže: **výpočty stojí na ``carbs_grams``**, ``unit_type`` zůstává jako
POPISEK toho, co uživatel snědl. Detail domény, konverzní faktory a jejich
zdůvodnění: ``services/rescue_carbs.py``.

ZPĚTNÁ KOMPATIBILITA: staré řádky (``kostky`` / ``lzicky``) se NEPŘEPISUJÍ.
Migrace 0071 k nim jen dopočte ``carbs_grams`` a označí je
``carbs_source='estimated'`` — report i model tak poznají, že to je odhad,
ne měřená hodnota.

SNAPSHOT, NE ODKAZ: gramáž a typ cukru se ukládají PŘÍMO do řádku (vzor
``insulin_doses.meal_carbs_snapshot``, migrace 0056). Když uživatel později
opraví katalogovou položku, historie se nezmění. Proto je tu jen
``rescue_item_key`` (String) a **žádný FK** na ``user_rescue_items``.

⚠️ DO VÝPOČTU DÁVKY TO NEVSTUPUJE. Bolus kalkulačka je klinické jádro
projektu; rescue gramy do COB/IOB nepřičítáme (rozbor v
``services/rescue_carbs.py``, sekce „NÁVRH, KTERÝ ZÁMĚRNĚ NEIMPLEMENTUJI").

Párování s hypo_event probíhá automaticky při uložení (okno ±3h).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.change_seq import ChangeSeqMixin, change_seq_index_name


class RescueEvent(ChangeSeqMixin, Base):
    __tablename__ = "rescue_events"
    # M3-003 Vlna C (migrace 0061): index pro keyset paginaci v2 change-feedu
    # (order by updated_at, id).
    # ⚠️ ZŮSTÁVÁ i po migraci 0071: časový kurzor se pořád ČTE — starší klient
    # může poslat v1 (časovou) pozici a ta se jednorázově přepočítává dotazem
    # právě přes (updated_at, id) — viz repositories/change_feed_keyset.py::
    # convert_time_position.
    __table_args__ = (
        Index("ix_rescue_events_user_updated", "user_id", "updated_at", "id"),
        # Migrace 0071: rescue_events dojely do sekvenčního kurzoru (0070 je
        # vynechala). Index musí mít PŘESNĚ tvar keyset dotazu ve feedu.
        Index(
            change_seq_index_name("rescue_events"),
            "user_id", "change_txid", "change_seq",
        ),
        # M20 (V4-F1, migrace 0091): klíč události je unikátní JEN v rámci
        # uživatele. NULL (stará APK klíč neposílá) se v PostgreSQL neporovnává
        # ⇒ řádků bez klíče může být libovolně mnoho (chování jako dřív).
        Index(
            "uq_rescue_events_user_idempotency_key",
            "user_id", "idempotency_key",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # POPISEK jednotky, ne výpočetní veličina. Legacy: "kostky" | "lzicky".
    # Nově: `unit_label` použité katalogové položky ("tableta", "kostka",
    # "100 ml"). Delší popisek se v routeru OŘÍZNE, ne odmítne — záznam léčby
    # hypoglykémie se nesmí ztratit kvůli délce textu.
    unit_type: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )
    # POČET KUSŮ (legacy: pseudojednotky 0.5, 1, 1.5, 2, 3).
    amount: Mapped[Optional[float]] = mapped_column(
        Numeric(4, 1), nullable=True
    )

    # ── gramová doména (migrace 0071) ────────────────────────────────────────
    # Skutečné GRAMY sacharidů. Od teď jediná veličina, na které smí stát
    # jakýkoliv výpočet (report, model). Numeric(5,1) → do 9999,9 g; desetina
    # gramu bohatě stačí (obaly uvádějí celé gramy).
    carbs_grams: Mapped[Optional[float]] = mapped_column(
        Numeric(5, 1), nullable=True
    )
    # JAK gramáž vznikla — 'declared' | 'catalog' | 'estimated'.
    # Bez tohohle pole je gram bez kontextu: dopočet ze staré kostky a údaj
    # opsaný z obalu vypadají v datech stejně, ale stejně důvěryhodné nejsou.
    # Konstanty + `is_estimate()` v services/rescue_carbs.py.
    carbs_source: Mapped[Optional[str]] = mapped_column(
        String(12), nullable=True
    )
    # Typ sacharidu = RYCHLOST NÁSTUPU: 'glucose' | 'sucrose' | 'mixed' | 'other'.
    carb_type: Mapped[Optional[str]] = mapped_column(
        String(12), nullable=True
    )
    # Která katalogová položka to byla (SNAPSHOT klíče, ne FK — viz docstring).
    rescue_item_key: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )

    note: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True
    )
    # M20 (V4-F1, migrace 0091): identita události od klienta. Když se ztratí
    # odpověď na POST a mobil ho zopakuje, server podle klíče vrátí PŮVODNÍ
    # záznam místo druhé léčby (2× 15 g ⇒ v reportu 30 g). NULL = klient klíč
    # neposlal (stará APK) ⇒ chování jako dřív.
    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )
    hypo_event_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True  # párování s detect_hypo_events — logické ID (index), ne FK
    )
    # M3-003 Vlna C (migrace 0061): sync polia pro v2 change-feed.
    # is_deleted = SOFT delete (dřív byl DELETE hard → smazání na zařízení A se
    # nikdy nepropsalo na zařízení B, řádek tam zůstal navěky).
    # updated_at = change-time kurzor; MUSÍ se hýbat i při soft delete, jinak
    # tombstone feedem nikdy neprojde.
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False, default=False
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
