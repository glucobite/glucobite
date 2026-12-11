"""Katalog „Čím léčím hypoglykémii" — uživatelské položky (2026-08-05).

CO TO JE: seznam toho, čím uživatel léčí hypoglykémii — název, kolik GRAMŮ
sacharidů má jeden kus, jaký je to typ cukru (glukóza/sacharóza/…) a která
položka je výchozí. Z toho pak záznam léčby vznikne dvěma klepnutími: výchozí
položka je předvybraná, uživatel zadá jen počet kusů a gramy se dopočítají.

PROČ NA SERVERU A NE JEN LOKÁLNĚ
--------------------------------
Stejný důvod jako u ``user_pen_configs`` (M3-003 Vlna D): mobilní úložiště se
**nepřenáší na nový telefon**. Kdyby katalog žil jen v telefonu, uživatel by po
výměně přišel o gramáže, které si pracně opsal z obalů — a tím i o schopnost
zaznamenat léčbu dvěma klepnutími zrovna ve chvíli hypoglykémie. Proto je
zdroj pravdy tady.

⚠️ HISTORIE SE Z KATALOGU NEPOČÍTÁ ZPĚTNĚ. ``rescue_events`` si při uložení
udělá SNAPSHOT (gramy, typ cukru, popisek jednotky) — stejný vzor jako
``insulin_doses.meal_carbs_snapshot`` (migrace 0056). Když uživatel později
opraví gramáž položky nebo ji smaže, staré záznamy se NEZMĚNÍ. To je záměr:
report i model musí popisovat, co se reálně stalo, ne dnešní nastavení.
Proto v ``rescue_events`` je jen ``rescue_item_key`` (String) a **žádný FK**.

⚠️ ŽÁDNÝ VLIV NA DÁVKOVÁNÍ. Server z těchhle sloupců nic klinicky nepočítá —
bolus kalkulačka je klinické jádro projektu a rescue do ní
nevstupuje (viz ``services/rescue_carbs.py``).

GRAMÁŽ SMÍ BÝT PRÁZDNÁ
----------------------
``grams_per_unit`` je nullable **schválně**. Předvyplněné návrhy, u kterých
nemáme doložitelnou gramáž (glukózové tablety, bonbony, džus), ji nechávají
prázdnou = povinný vstup uživatele. Vymyslet číslo, na kterém stojí léčba
hypoglykémie, se nesmí. ``grams_verified`` říká, jestli uživatel hodnotu
skutečně potvrdil (opsal z obalu) — dokud je ``False``, appka i report ji
prezentují jako ODHAD.

Multi-user od začátku: ``user_id`` FK ondelete CASCADE, unique
(user_id, item_key), veškeré čtení/zápis scopované na current_usera v routeru.
``is_deleted`` = soft delete (tombstone) — smazaná položka se nesmí vrátit při
obnově na novém telefonu.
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


class UserRescueItem(Base):
    __tablename__ = "user_rescue_items"
    __table_args__ = (
        UniqueConstraint("user_id", "item_key", name="uq_user_rescue_items_user_key"),
        Index("ix_user_rescue_items_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Stabilní identita řádku pro idempotentní upsert (vzor `pen_id`
    # v user_pen_configs). U předvyplněných návrhů = klíč z
    # `services.rescue_carbs.DEFAULT_RESCUE_ITEMS`, u vlastních položek si ho
    # generuje mobil. NENÍ to text k zobrazení.
    item_key: Mapped[str] = mapped_column(String(64), nullable=False)
    # Co uživatel vidí („Glukózové tablety", „Kostka cukru").
    name: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    # Popisek jednoho kusu do věty „3 tablety" / „2 kostky" / „100 ml".
    unit_label: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="ks"
    )
    # GRAMY sacharidů na jeden kus. NULL = uživatel musí doplnit (viz docstring).
    grams_per_unit: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # 'glucose' | 'sucrose' | 'mixed' | 'other' — nese RYCHLOST NÁSTUPU.
    carb_type: Mapped[str] = mapped_column(
        String(12), nullable=False, server_default="other"
    )
    # Potvrdil uživatel gramáž z obalu? False = i vyplněná hodnota je jen návrh
    # a záznam z ní dostane carbs_source='catalog' (= odhad).
    grams_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    # Výchozí položka = ta předvybraná při záznamu léčby (dvě klepnutí).
    # Unikátnost „jen jedna výchozí" hlídá router, ne DB — částečný unique index
    # by při přepínání výchozí položky vyžadoval pořadí UPDATE, a to je zbytečně
    # křehké pro nastavení, které nikam klinicky nevstupuje.
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    # Pořadí v seznamu (uživatel si nahoru dá to, co bere nejčastěji).
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # Krátká poznámka („Gramáž opište z obalu"). Zobrazovací, do výpočtu nejde.
    note: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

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
