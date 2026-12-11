"""device_tokens — evidence vydaných dlouhodobých DEVICE tokenů (nález B1).

PROČ TAHLE TABULKA VZNIKLA
--------------------------
``routers/auth.py::create_device_token`` vydával 365denní JWT **bez ``jti``
a bez jediného záznamu v DB**. Důsledek: token nešlo odvolat — ani smazáním
zařízení, ani změnou hesla (ta revokuje jen ``refresh_tokens``, tam device
token nikdy nebyl). Jediná páka byla rotace ``JWT_SECRET_KEY``, což odhlásí
VŠECHNY uživatele a všechna zařízení naráz (a 25. 8. 2026 se to reálně stalo —
widget hlásil „špatný token").

Publikovat aplikaci do Connect IQ Store s neodvolatelným přihlašovacím údajem
nejde. Tahle tabulka je ta chybějící evidence: jeden řádek na vydaný token,
identifikovaný jeho ``jti``.

CO SE V TABULCE **NENÍ** A PROČ
-------------------------------
* **NENÍ tu token ani jeho hash.** Není potřeba: JWT se ověřuje podpisem
  (``JWT_SECRET_KEY``), z DB se čte jen „je tenhle ``jti`` pořád platný?".
  Tabulka tak není tajemství a její únik nikomu nedá přístup k účtu.
* **NENÍ tu sériové číslo hodinek.** ``device_id`` si generují hodinky samy při
  prvním spuštění (`Application.Storage`) — je to náhodný identifikátor
  instalace, ne zařízení (viz API kontrakt widgetu v2, sekce 2).
* **Nejsou tu žádná zdravotní data.**

⛔ ZPĚTNÁ KOMPATIBILITA — FAIL-OPEN NA CHYBĚJÍCÍ ``jti``
--------------------------------------------------------
Tokeny vydané PŘED touhle změnou ``jti`` claim nemají a v tabulce pro ně
neexistuje řádek. Ověřování je proto **fail-open právě a pouze pro tokeny
bez ``jti``** (viz ``services/device_token_service.assert_not_revoked``):
starý token dál funguje, nový (s ``jti``) se odvolat dá. Kdyby ověření bylo
fail-closed, majitelovy hodinky by přestaly fungovat v okamžiku nasazení.

📌 Až všechny hodinky poběží na tokenu s ``jti``, dá se fail-open zavřít
   jedním příznakem — viz ``DEVICE_TOKEN_REQUIRE_JTI`` v tom samém modulu.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class DeviceToken(Base):
    __tablename__ = "device_tokens"
    __table_args__ = (
        # Lookup při KAŽDÉM požadavku z hodinek → unikátní index je povinný
        # (a zároveň pojistka proti dvojímu zápisu téhož `jti`).
        Index("ix_device_tokens_jti", "jti", unique=True),
        # Výpis „moje zařízení" v mobilní appce.
        Index("ix_device_tokens_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    #: ``jti`` claim vydaného JWT (``secrets.token_urlsafe(16)`` → 22 znaků).
    #: Není to tajemství — samotný `jti` k ničemu nepustí, JWT drží podpis.
    jti: Mapped[str] = mapped_column(String(64), nullable=False)

    #: Komu token patří. CASCADE: GDPR hard-delete účtu uklidí i tokeny.
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    #: Náhodné ID instalace, které si vygenerovaly hodinky (NE sériové číslo).
    device_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: Model zařízení pro srozumitelný výpis („venusq2"). Jen popisek.
    device_model: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: „garmin_ciq" — pro budoucí jiné typy zařízení.
    device_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="garmin_ciq"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Kdy token naposledy něco udělal. Aktualizuje se ZÁMĚRNĚ jen zhruba
    #: (viz `device_token_service.LAST_SEEN_MIN_INTERVAL`) — hodinky se ozývají
    #: každých 5 minut a zápis při každém požadavku by byl jen zbytečné IO.
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: NULL = platný. Vyplněné = odvolaný, ověření ho odmítne (401).
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: Kdy vyprší podpis JWT (informativní pro výpis „platí do"). Vynucuje se
    #: ``exp`` claimem v tokenu, ne tímhle sloupcem.
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    #: ⌚ Verze Garmin widgetu tak, jak ji POSLALY hodinky (migrace ``0080``).
    #: NULL = ještě se neozvaly, nebo mají verzi starší než 1.17.0 (dřív se
    #: verze neposílala vůbec).
    #:
    #: ⚠️ Tvar (``x.y.z``) vynucuje ``device_token_service.record_widget_version``,
    #: ⛔ **ne schéma** — ``String(32)`` by uložil cokoli, a tahle hodnota se
    #: vykresluje v dohledu. ⛔ Do zobrazovaného pole nesmí téct volný text
    #: z cizího zařízení.
    widget_version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    #: ⭐ SERVEROVÝ čas posledního hlášení verze. ⛔ Bez něj by nešlo odlišit
    #: „hodinky mají 1.17.0" od „poslední, co řekly, bylo 1.17.0 — v červnu".
    #: Serverový schválně: hodinám na zařízení se nevěří (jdou přestavit).
    #:
    #: ⭐⭐ Je to totéž pravidlo, které widget 1.17.0 opravoval sám u sebe:
    #: hodnota bez stáří vypadá sebevědoměji než hodnota, o jejímž stáří víme.
    widget_version_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
