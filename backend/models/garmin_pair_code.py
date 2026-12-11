"""garmin_pair_codes — krátkodobé párovací kódy pro Garmin hodinky.

DVĚ CESTY V JEDNÉ TABULCE
-------------------------
**A) STARÁ (appka → hodinky), nález M146, migrace 0075 — ZASTARALÁ.**
Appka si vydá kód (``/pair-code``), uživatel ho opíše do *App Settings*
widgetu v Garmin Connect Mobile a hodinky si ho vymění za device token
(``/pair``). Řádek vzniká rovnou s ``user_id``.

⛔ **Proč je zastaralá:** *sideloadovaná* Connect IQ aplikace se v Garmin
Connect Mobile vůbec neobjeví, takže **App Settings nejsou dostupné** a kód
není kam zadat. Dokud widget není publikovaný v Connect IQ Store, tahle cesta
fyzicky nejde použít. Zůstává jen kvůli už rozdaným widgetům.

**B) NOVÁ (hodinky → appka), migrace 0077 — jako párování televize.**
Hodinky si samy vyžádají kód (``/pair-init``, bez autentizace) a zobrazí ho
na displeji → uživatel ho opíše **v mobilní appce**, která nejdřív **jen
přečte**, o jaké hodinky jde (``/pair-lookup``, uživatelský JWT, ⛔ nic
nezapisuje), ukáže to uživateli a teprve po jeho potvrzení párování dokončí
(``/pair-confirm``) → hodinky si ho doptáváním vyzvednou jako device token
(``/pair-poll``). Řádek vzniká **bez ``user_id``** (v tu chvíli se ještě neví,
komu bude patřit) a ``user_id`` + ``claimed_at`` se doplní až confirmem.

⛔ **Dva kroky místo jednoho jsou bezpečnostní požadavek, ne rozmar.**
Dřívější ``/pair-claim`` vracel model hodinek a zároveň řádek rovnou svázal
s účtem — dialog „Spárovat tyhle hodinky?" se tím pádem ukazoval až po
svázání a „Zrušit" v něm neodvolalo nic (hodinky si token přes ``/pair-poll``
vyzvedly stejně). Kdo by to chtěl sloučit zpátky, ruší jedinou obranu proti
podstrčenému kódu.

BEZPEČNOSTNÍ VLASTNOSTI — stejná disciplína jako ``oauth_states`` (0074)
a ``study_invites`` (0060). Žádnou z nich nesmí budoucí úprava ztratit:

1. **V DB jen SHA-256 hash.** Kód je krátký a projde rukama, chatem, displejem
   i nastavením Garmin Connectu. Z obsahu databáze nesmí jít spárovat cizí
   hodinky.
2. **Jednorázovost.** Konzumace je ``DELETE ... RETURNING`` v jednom příkazu →
   atomická i při dvou souběžných pokusech (druhý nedostane řádek).
3. **Expirace.** Stará cesta 10 minut, nová **5 minut** (kód visí na displeji
   hodinek, kratší okno = menší riziko). Kontroluje se AŽ PO smazání řádku,
   takže prošlý kód nejde uplatnit „na druhý pokus" a rovnou zmizí.
4. **FK ``user_id`` s ON DELETE CASCADE** — smazání účtu (GDPR) uklidí
   i rozdělané párování.
5. ⛔ **Bez rate limitu jsou tyhle endpointy k ničemu** — prostor kódu je
   „jen" ~8,5·10¹¹ a bez omezení se dá projít hrubou silou. Limit je proto
   součástí endpointů, ne volitelný doplněk.
6. ⛔ **``device_id`` MUSÍ sedět při vyzvednutí tokenu** (``/pair-poll``).
   Kdyby se neověřoval, cizí zařízení by si mohlo vyzvednout token ke kódu,
   který právě potvrdil někdo úplně jiný.

⚠️ ÚTOK PODSTRČENÝM KÓDEM (nová cesta) — obrana je v APPCE, ne tady
-------------------------------------------------------------------
Útočník si nechá vygenerovat kód na SVÝCH hodinkách a podstrčí ho oběti
(„zadej si tohle do appky, ať to funguje"). Oběť kód potvrdí a útočníkovy
hodinky získají device token k jejím datům. Je to stejné riziko jako
u párování televizí a řeší se stejně:

* appka před potvrzením **ukáže model hodinek** (``device_model``, který se
  vrací z read-only ``/pair-lookup``) a vyžádá **explicitní potvrzení**
  uživatele — teprve pak zavolá ``/pair-confirm``,
* platnost kódu je krátká (5 minut), takže podstrčení musí být „živé",
* token jde kdykoli odvolat v seznamu zařízení (``device_tokens``, nález B1).

Řádek žije nejvýš 10 minut a neobsahuje žádná zdravotní data — jen ``user_id``,
ID instalace hodinek a hash náhodného čísla.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminPairCode(Base):
    __tablename__ = "garmin_pair_codes"
    __table_args__ = (
        # Lookup při párování + pojistka proti dvojímu vydání téhož kódu.
        Index("ix_garmin_pair_codes_code_hash", "code_hash", unique=True),
        # Úklid prošlých řádků (běží při vydání dalšího kódu).
        Index("ix_garmin_pair_codes_expires_at", "expires_at"),
        # 0077: rušení starého nepotvrzeného kódu téhož zařízení při
        # ``/pair-init`` (aby na displeji nevisel kód, který server nezná).
        Index("ix_garmin_pair_codes_device_id", "device_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    #: SHA-256 hex NORMALIZOVANÉHO kódu (velká písmena, bez oddělovačů).
    #: NIKDY plaintext.
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    #: ⚠️ 0077: **NULLABLE**. U nové (otočené) cesty kód vzniká dřív, než se ví,
    #: komu patří — vyplní se až při ``/pair-confirm``. U staré cesty je vyplněný
    #: hned. ``user_id IS NULL`` tedy znamená „nepotvrzený kód z hodinek".
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    #: 0077: ID instalace hodinek, které o kód požádaly.
    #: ⛔ NENÍ to sériové číslo zařízení (kontrakt v2, sekce 2) — hodinky si ho
    #: generují samy při prvním spuštění.
    #: NOT NULL se ``server_default``: stará cesta ho nezná a vkládá zástupnou
    #: konstantu :data:`services.garmin_pair_service.LEGACY_DEVICE_ID`.
    device_id: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="legacy-app"
    )
    #: 0077: model hodinek („venusq2"). Appka ho ukáže uživateli PŘED
    #: potvrzením kódu — je to jediná obrana proti podstrčenému kódu.
    device_model: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    #: 0077: kdy uživatel kód potvrdil v appce. ``NULL`` = ještě nepotvrzeno,
    #: hodinky na ``/pair-poll`` dostanou ``202 pending``.
    #: ⛔ Zároveň je to zámek jednorázovosti potvrzení: ``UPDATE ... WHERE
    #: claimed_at IS NULL`` je atomický i při souběhu.
    claimed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Volitelný štítek pro diagnostiku (dnes se nepoužívá; ``device_model``
    #: ho pro nové párování nahradil).
    note: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
