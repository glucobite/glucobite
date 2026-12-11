"""``user_data_sources`` — ZÁMĚR uživatele u wearable zdrojů (migrace 0081).

PROČ TAHLE TABULKA VZNIKLA
--------------------------
Do 9/2026 se otázka „má uživatel Ouru / Garmin / Health Connect?" ⛔ nikde
neptala — **hádala se z faktu**: existuje ``oura_tokens`` řádek → má Ouru;
existuje ``garmin_connections`` / spárované hodinky → má Garmin. Fakt
„připojeno" se vydával za odpověď na otázku „chce to používat". To přestalo
stačit ze tří důvodů:

  (a) ⭐ **Health Connect nemá žádnou tabulku faktu.** Není tam token ani
      párování — data buď přitečou z telefonu, nebo ne. O uživateli, který
      Health Connect nikdy nezapnul, tedy nevíme NIC, a dohled ani model
      neodliší „nemá" od „má, ale rozbilo se to".
  (b) Neexistoval způsob, jak říct **„mám hodinky, ale teď je nechci
      hlídat"** — hodinky jsou v servisu, leží na nabíječce, jsou půjčené.
      Dohled by celou tu dobu hlásil výpadek a model by se učil z díry, která
      není nemoc, ale dovolená.
  (c) **„Nepoužívám"** u někoho, kdo token kdysi měl, ⛔ nešlo vyjádřit
      vůbec — odpojení data nemaže (a mazat je nesmí, jsou to jeho zdravotní
      data). Fakt „token existuje" tak zůstane pravdivý navždy, i když
      uživatel prsten před rokem prodal.

Tahle tabulka je odpověď na tu **druhou** otázku: ne „je to připojené", ale
„co s tím uživatel CHCE". Jeden řádek na (uživatel, zdroj), přepisovaný.

PRAVIDLO ČTENÍ (celé pohromadě v docstringu migrace 0081)
---------------------------------------------------------
``watch = (intent není 'dont_use' ani 'pause')``
⭐ ŽÁDNÝ ŘÁDEK = dnešní chování (rozhoduje fakt „připojeno"). Prázdná tabulka
je proto správný počáteční stav a nasazení ⛔ nikomu nic nezmění.

⛔ PROČ TO NENÍ V ``user_app_settings.settings`` (JSONB)
------------------------------------------------------
Mobil ten blob posílá **celý** (``PUT /app-settings``), takže cokoli, co by do
něj server nebo novější APK přidaly, **starší APK při příštím pushi
přepíše** tím, co zná — a záměr uživatele tiše zmizí. 🪤 Přesně takhle už
jednou vznikl reset prahů alarmů na defaulty (M3-003: app-settings byl
write-only a mobil je přepsal). Dvě pravdy o jedné věci = past; tahle
tabulka má proto vlastní řádky a vlastní endpoint, do blobu se nemíchá.

⛔ PROČ TO NENÍ V ``user_profiles.data_source_preferences``
----------------------------------------------------------
To pole je **pořadí** zdrojů („když mám HR z Garminu i z Oury, věř dřív
Garminu") — viz ``services/wearable_source_priority``. Tohle je
**vlastnictví/záměr** („Ouru vůbec nemám"). Jsou to dvě různé sémantiky a
každý další čtenář JSONB by musel hádat, který klíč znamená co. Míchat je do
jednoho sloupce je past pro každého, kdo přijde po nás.

⭐ PROČ ``set_by``
-----------------
Pro studii i pro model je rozdíl mezi:
  * ``'wizard'`` — uživatel to vědomě zaškrtl při zakládání účtu (spolehlivé,
    ale mohlo zastarat — od té doby si mohl hodinky koupit i prodat),
  * ``'user'``   — změnil to ručně později v nastavení (nejspolehlivější —
    aktuální projev vůle),
  * ``'system'`` — doplnil to server/appka odvozením (nejméně spolehlivé;
    pokud se to někdy zavede, musí to být viditelně označené jako odhad).
Bez toho sloupce by se zpětně nedalo říct, JAK spolehlivá ta informace je —
a u dat, ze kterých se má jednou učit model, je „odkud to víme" stejně
důležité jako „co víme".

⛔ CO V TABULCE NIKDY NESMÍ BÝT
-------------------------------
Žádná zdravotní data, žádné tokeny, žádné identifikátory zařízení (sériová
čísla, MAC, device_id). Je to **volba**, ne měření a ne přihlašovací údaj.
Fakt „připojeno" žije dál tam, kde žil (``oura_tokens``,
``garmin_connections``, …) — tahle tabulka na něj ⛔ neodkazuje.

⚠️ ``source_key`` SE ⛔ NEVALIDUJE V DB
--------------------------------------
Žádný ``ENUM``, žádný ``CHECK`` na seznam zdrojů. Platné klíče jsou
``services/wearable_source_registry.source_keys()`` a validuje se **v kódu
(v routeru)**. Důvod: přidání nového wearable (Whoop, Fitbit, …) je dnes
jeden řádek v registru a ⛔ nesmí vyžadovat migraci DB — jinak by se registr
a schéma rozjely přesně tak, jako se rozjel ``OWNED_TABLES`` od modelů
(2026-08-28, 11 tabulek). Je to vědomé rozhodnutí a má svou cenu: do sloupce
se teoreticky dá zapsat nesmysl. ⭐ Proto validace proti registru v routeru
NENÍ volitelná — je to jediná brána. Naproti tomu ``intent`` a ``set_by``
mají ``CHECK`` v DB: jejich hodnoty jsou uzavřená množina, která se s novým
wearable nemění.
"""
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base

#: Uzavřené množiny pro DB CHECK. ⚠️ Držet v souladu s migrací 0081 — změna
#: hodnoty = nová migrace (na rozdíl od ``source_key``, viz docstring).
INTENT_VALUES: tuple[str, ...] = ("use", "dont_use", "pause")
SET_BY_VALUES: tuple[str, ...] = ("user", "wizard", "system")


class UserDataSource(Base):
    __tablename__ = "user_data_sources"
    __table_args__ = (
        # Jeden řádek na (uživatel, zdroj) → upsert cíl.
        UniqueConstraint(
            "user_id", "source_key", name="uq_user_data_sources_user_source"
        ),
        CheckConstraint(
            "intent IN ('use', 'dont_use', 'pause')",
            name="ck_user_data_sources_intent",
        ),
        CheckConstraint(
            "set_by IN ('user', 'wizard', 'system')",
            name="ck_user_data_sources_set_by",
        ),
        # „Co všechno uživatel chce/nechce?" = jeden sken přes user_id.
        Index("ix_user_data_sources_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    #: Klíč z ``wearable_source_registry`` ('oura' | 'garmin' | 'health_connect' …).
    #: ⛔ V DB se NEvaliduje — viz docstring; brána je router.
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)

    #: 'use' | 'dont_use' | 'pause'. ``watch = intent not in ('dont_use', 'pause')``.
    intent: Mapped[str] = mapped_column(String(16), nullable=False)

    #: 'user' | 'wizard' | 'system' — JAK spolehlivý ten záměr je (viz docstring).
    set_by: Mapped[str] = mapped_column(String(16), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: ⚠️ ``onupdate`` je jen ORM-side; kdo píše přes ``UPDATE`` mimo ORM, musí
    #: ``updated_at`` nastavit sám (jinak zůstane stáří záměru lhát).
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
