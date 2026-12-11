"""Párovací kódy pro Garmin hodinky (kontrakt widget v2, sekce 1, 2 a 2b).

DVĚ CESTY, DVA SMĚRY
--------------------
**A) STARÁ „appka → hodinky" (M146, kontrakt v2 sekce 1+2) — ZASTARALÁ.**
:func:`create_code` + :func:`consume_code`. Appka vydá kód, uživatel ho zadá
v *App Settings* widgetu v Garmin Connect Mobile, hodinky ho vymění za token.

⛔ **Proč zastaralá:** *sideloadovaná* Connect IQ aplikace se v Garmin Connect
Mobile neobjeví → **žádné App Settings** → kód není kam zadat. Dokud widget
není v Connect IQ Store, tahle cesta se fyzicky nedá použít. Zůstává jen kvůli
už rozdaným widgetům.

**B) NOVÁ „hodinky → appka" (kontrakt v2 sekce 2b, migrace 0077).**
:func:`create_init_code` → :func:`lookup_code` → :func:`confirm_code` →
:func:`consume_claimed_code`. Hodinky si vyžádají kód a zobrazí ho na displeji,
uživatel ho opíše v mobilní appce, appka mu **nejdřív ukáže, s čím ho spáruje**
(lookup), po jeho potvrzení párování dokončí (confirm) a hodinky si pak
doptáváním vyzvednou device token. Stejný model jako párování televize.

⭐⛔ **PROČ JSOU LOOKUP A CONFIRM DVA KROKY** (2026-08-27, druhá vlna)
--------------------------------------------------------------------
Původní ``/pair-claim`` dělal obojí najednou: vrátil ``device_model``
**a zároveň** kód rovnou svázal s účtem. Appka přitom model potřebuje k tomu,
aby se uživatele zeptala „Spárovat hodinky Venu Sq 2?" — takže se musela ptát
**až potom, co server párování dokončil**. Tlačítko „Zrušit" v tom dialogu
tím pádem neodvolávalo nic: hodinky si token přes :func:`consume_claimed_code`
vyzvedly tak jako tak a jediná obrana proti podstrčenému kódu (viz níž) byla
čistě kosmetická.

Rozdělení to napravuje: :func:`lookup_code` je **striktně read-only** (žádný
``user_id``, žádné ``claimed_at``, žádný zápis), takže „Zrušit" v dialogu
znamená, že se v DB opravdu nic nestalo. Svázat účet umí až
:func:`confirm_code`.

⛔ **Kdo by to chtěl někdy „zjednodušit" zpátky na jedno volání: tím se ruší
jediná obrana, kterou uživatel proti podstrčenému kódu má.** Ne.

Modul je psaný podle stejného vzoru jako ``services/oauth_state_service.py``
(migrace 0074) — v DB jen hash, konzumace přes ``DELETE ... RETURNING``,
expirace se kontroluje až po smazání řádku.

⛔ BEZPEČNOSTNÍ INVARIANTY — nesmí se ztratit při žádné úpravě
--------------------------------------------------------------
1. **V DB jen SHA-256 hash.** Kód projde rukama, displejem hodinek i
   nastavením Garmin Connectu.
2. **Jednorázovost** — ``DELETE ... RETURNING`` je atomický i při souběhu;
   u potvrzení totéž dělá ``UPDATE ... WHERE claimed_at IS NULL``.
3. **Expirace** (stará cesta 10 min, nová 5 min), ověřovaná AŽ PO změně řádku
   → prošlý kód nejde uplatnit ani na druhý pokus.
4. **Jedna chybová hláška pro všechny důvody.** :func:`consume_code`,
   :func:`lookup_code` i :func:`claim_code` vrací neúspěch pro „neexistuje",
   „už použitý"/„už potvrzený" i „prošlý" — volající NESMÍ tyhle případy
   v odpovědi rozlišit, jinak by šlo hádáním zjišťovat, který kód existuje.
5. ⛔ **Rate limit je součást bezpečnosti, ne doplněk.** Prostor je
   ~8,5·10¹¹ kombinací; bez omezení pokusů se osmiznakový kód dá projít.
   Vynucuje se v ``routers/garmin_ciq.py`` přes ``middleware.rate_limit``
   (``garmin_pair_rate_limit``, ``garmin_pair_init_rate_limit``,
   ``garmin_pair_lookup_rate_limit``, ``garmin_pair_confirm_rate_limit``,
   ``garmin_pair_user_limit``, ``garmin_pair_poll_rate_limit``).
   ⚠️ ``/pair-lookup`` musí být stejně přísný jako ``/pair-confirm``: nemá
   vedlejší efekt, takže se na něm dá hádat „zadarmo".
6. ⛔ **``device_id`` musí sedět při vyzvednutí tokenu.**
   :func:`consume_claimed_code` bere ``device_id`` a bez shody nevydá nic —
   jinak by cizí zařízení mohlo vyzvednout token ke kódu, který právě potvrdil
   někdo jiný.
7. ⛔ **Svázat účet jde jen po lookupu.** :func:`lookup_code` vrací
   ``pairing_id`` (HMAC nad hashem kódu) a :func:`confirm_code` ho vyžaduje.
   Bez serverového tajemství se nedá spočítat, takže „přeskočím dialog
   a rovnou potvrdím" není implementační zkratka, ale 400.
8. ⛔⛔ **CESTY SE NESMÍ KŘÍŽIT** (2026-08-27, třetí vlna). Funkce staré cesty
   sahají VÝHRADNĚ na řádky staré cesty a funkce nové cesty výhradně na řádky
   nové cesty; rozlišuje se podle :data:`LEGACY_DEVICE_ID`. Bez toho vznikaly
   tři různé vady najednou:

   * :func:`consume_code` (stará, bez autentizace) mazala řádek jen podle
     ``code_hash``. Na řádku z ``/pair-init`` je ``user_id NULL`` → ``int(None)``
     → **HTTP 500 a řádek už byl pryč**. Tedy zároveň zápis do
     ``app_error_log``, rozbitý invariant „jedna hláška" (500 vs 400 je
     orákulum „tenhle kód existuje") a možnost shazovat cizí rozdělané
     párování bez přihlášení.
   * Větev ``pending`` v :func:`consume_claimed_code` porovnávala ``device_id``,
     které si volající posílá sám. U staré cesty je to ale KONSTANTA, takže
     kontrola „patří to tobě?" degenerovala na „napiš ``legacy-app``" —
     a hádání kódu se přesunulo z ``/pair`` (5 / 15 min) na ``/pair-poll``
     (90 / 5 min), tedy 54× levněji.
   * :func:`lookup_code` / :func:`claim_code` viděly i nepotvrzené řádky staré
     cesty, takže cizí kód z ``/pair-code`` šlo přepsat na svůj účet — a cizí
     hodinky by se pak přes ``/pair`` spárovaly k útočníkovu účtu.

   ⚠️ Proto je ``LEGACY_DEVICE_ID`` **rezervovaná hodnota**: ``/pair-init`` ji
   odmítne, takže „řádek staré cesty" a „řádek nové cesty" jdou od sebe vždy
   spolehlivě odlišit.

⚠️ ÚTOK PODSTRČENÝM KÓDEM (jen nová cesta)
-------------------------------------------
Útočník si nechá vygenerovat kód na SVÝCH hodinkách a podstrčí ho oběti
(„zadej si tohle do appky") → po potvrzení mají jeho hodinky token k jejím
datům. Server to sám o sobě nepozná — obrana je v appce a je povinná:

* :func:`lookup_code` vrací ``device_model`` **a nic přitom nemění**; appka ho
  **musí uživateli ukázat a vyžádat explicitní potvrzení** ještě před tím, než
  zavolá :func:`confirm_code`. Dokud confirm nepřijde, párování neexistuje —
  „Zrušit" v dialogu je tím pádem skutečné zrušení, ne kosmetika,
* platnost 5 minut nutí útočníka k „živému" podstrčení,
* token jde kdykoli odvolat (``device_tokens``, nález B1).

Je to stejný model jako u párování televizí — a stejně jako tam se to nedá
vyřešit čistě na serveru.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.garmin_pair_code import GarminPairCode
from utils.logging import get_logger

logger = get_logger(__name__)

# ── Abeceda ────────────────────────────────────────────────────────────────
#: Bez znaků, které si lidé pletou při přepisu z displeje telefonu do Garmin
#: Connectu: ``0``/``O`` a ``1``/``I``/``L`` — vypadlé jsou VŠECHNY z obou
#: dvojic, ne jen jeden zástupce. Zbývá 23 písmen + 8 číslic = 31 znaků,
#: tedy 31⁸ ≈ 8,5·10¹¹ kombinací (kontrakt počítá s ~10¹²).
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
#: Zobrazovací oddělovač uprostřed („K7M4-P2XQ"). Jen kosmetika pro přepis —
#: při ověřování se odstraňuje, takže uživatel ho zadat nemusí.
CODE_GROUP = 4

#: STARÁ cesta. Dost na to, aby uživatel přešel od telefonu k hodinkám; málo
#: na to, aby zapomenutý kód na displeji zůstal použitelný.
DEFAULT_TTL = timedelta(minutes=10)

#: NOVÁ (otočená) cesta — **5 minut**, tedy kratší než u staré.
#: Kód tu visí na **displeji hodinek**, kde ho vidí každý, kdo je poblíž,
#: a uživatel ho jen přepíše do appky, kterou má v ruce. Kratší okno zároveň
#: zmenšuje prostor pro „útok podstrčeným kódem" (viz docstring modulu).
INIT_TTL = timedelta(minutes=5)

#: Zástupné ``device_id`` pro STAROU cestu — appka v ní zařízení nezná
#: (kód se zadává až v Garmin Connectu). Sloupec je NOT NULL, protože u nové
#: cesty je ``device_id`` bezpečnostně nosné; stará cesta ho nikde nečte.
#:
#: ⛔⛔ **REZERVOVANÁ HODNOTA — je to JEDINÝ rozlišovač obou cest** (invariant 8
#: v docstringu modulu). Řádky staré cesty ji mají vždycky: ``create_code`` ji
#: vkládá a migrace 0077 ji dala jako ``server_default`` i všem řádkům, které
#: v tabulce už byly. :func:`create_init_code` ji naopak **odmítá**, aby si
#: řádek nové cesty nemohl nasadit masku té staré — jinak by ho stará,
#: neautentizovaná cesta „legitimně" našla.
#:
#: ⚠️ Kdyby se cesty jednou měly rozlišovat čistěji (vlastní sloupec ``origin``,
#: nebo rovnou dvě tabulky), je to **změna schématu** — dokud k ní nedojde,
#: platí tahle konstanta a musí se používat na VŠECH místech, kde se filtruje.
#: Skutečná ID instalace hodinek mají tvar ``ciq-…``, takže ke kolizi
#: s legitimním zařízením nedojde.
LEGACY_DEVICE_ID = "legacy-app"


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Naivní čas z DB ber jako UTC.

    SQLAlchemy vrací z PostgreSQL ``TIMESTAMPTZ`` aware hodnotu, ze SQLite
    (testy) naivní. Do porovnání s ``datetime.now(timezone.utc)`` se naivní
    hodnota nesmí dostat — spadlo by to na ``TypeError``.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@dataclass(frozen=True)
class ClaimOutcome:
    """Výsledek potvrzení kódu v appce (:func:`confirm_code`).

    ⚠️ Proč to není prosté ``Optional[str]``: ``device_model`` je legitimně
    ``None``, když ho hodinky neposlaly (starší build widgetu). Kdyby se
    neúspěch signalizoval taky ``None``, splynulo by „nepovedlo se"
    s „povedlo se, ale model neznáme" — a router by v tom druhém případě
    vracel 400 místo 200. Proto explicitní ``ok``.
    """

    ok: bool
    device_model: Optional[str] = None


#: Jediná instance neúspěchu — ať se v routeru porovnává ``.ok``, ne obsah.
CLAIM_FAILED = ClaimOutcome(ok=False)


@dataclass(frozen=True)
class LookupOutcome:
    """Výsledek NÁHLEDU kódu v appce (:func:`lookup_code`).

    ⛔ Co tu ZÁMĚRNĚ NENÍ a nesmí přibýt: ``device_id`` (ID instalace cizích
    hodinek), cokoli o vlastníkovi rozdělaného párování, ID řádku, čas vydání.
    Volající je uživatel, který zná jen osm znaků opsaných z displeje — a nesmí
    se z odpovědi dozvědět nic nad rámec toho, **s čím se chystá spárovat**.

    ``ok`` je oddělené od obsahu ze stejného důvodu jako u :class:`ClaimOutcome`:
    ``device_model`` je legitimně ``None``, když ho hodinky neposlaly.
    """

    ok: bool
    device_model: Optional[str] = None
    #: ZBÝVAJÍCÍ platnost, ne celé TTL. Appka podle ní pozná, jestli má cenu
    #: dialog vůbec otevírat, a může ukázat odpočet.
    expires_in_seconds: int = 0
    #: Neprůhledná spojka lookup → confirm, viz :func:`pairing_id_for`.
    pairing_id: Optional[str] = None


#: Jediná instance neúspěchu náhledu.
LOOKUP_FAILED = LookupOutcome(ok=False)

#: Doménový oddělovač pro odvození ``pairing_id``. ⚠️ Klíč je sdílený
#: s podepisováním JWT, takže KAŽDÉ jiné použití téhož klíče musí mít vlastní
#: prefix — jinak by se dva různé podpisy daly zaměnit.
_PAIRING_ID_CONTEXT = b"glucobite:garmin-pair-lookup:v1:"

#: Délka hex výstupu. 32 hex znaků = 128 bitů; na neuhodnutelnost bohatě stačí
#: a v JSON to není zbytečně dlouhé.
PAIRING_ID_LENGTH = 32


def pairing_id_for(code: str) -> str:
    """Neprůhledná spojka mezi ``/pair-lookup`` a ``/pair-confirm``.

    ``HMAC-SHA256(jwt_secret, kontext || hash_kódu)``, zkrácený na
    :data:`PAIRING_ID_LENGTH` hex znaků.

    ⭐ **K ČEMU TO JE.** Confirm ho vyžaduje, takže bez předchozího lookupu se
    párování dokončit nedá — a to je celý smysl rozdělení na dva kroky.
    Zároveň to zavírá **záměnu kódu mezi lookupem a confirmem**: kdyby appka
    ukázala model od kódu ``A`` a potvrdila kód ``B``, ``pairing_id`` od ``A``
    k ``B`` nesedne a server odmítne. Uživatel tak nikdy nemůže schválit něco
    jiného, než co dostane.

    ⚠️ Proč HMAC a ne náhodný token v DB: lookup **nesmí nic zapsat** (to je
    ta oprava), takže si server nemá kam poznamenat, že proběhl. Odvození
    z hashe kódu je bezstavové a přitom neuhodnutelné — bez ``jwt_secret_key``
    se spočítat nedá.

    ⚠️ Není to samostatný přístupový údaj: confirm k němu pořád potřebuje
    i samotný kód. Životnost je stejná jako u kódu (nejvýš 5 minut), protože
    po jeho vypršení už není co potvrzovat.
    """
    digest = hmac.new(
        (settings.jwt_secret_key or "").encode("utf-8"),
        _PAIRING_ID_CONTEXT + hash_code(code).encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return digest[:PAIRING_ID_LENGTH]


def verify_pairing_id(code: str, pairing_id: Optional[str]) -> bool:
    """Sedí ``pairing_id`` k tomuhle kódu? (``compare_digest`` = bez časové stopy.)"""
    expected = pairing_id_for(code)
    return hmac.compare_digest(expected, (pairing_id or "").strip())


@dataclass(frozen=True)
class PollOutcome:
    """Výsledek doptávání hodinek (:func:`consume_claimed_code`).

    ``status`` je jedno ze tří:

    * ``"ready"`` — kód byl potvrzen, řádek je právě SMAZANÝ (jednorázově)
      a ``user_id``/``device_model`` jsou vyplněné → vydej device token,
    * ``"pending"`` — kód existuje, sedí k tomuhle zařízení, ale uživatel ho
      ještě nepotvrdil → ``202``,
    * ``"invalid"`` — cokoli jiného (neexistuje / prošlý / už vyzvednutý /
      **patří jinému zařízení**) → ``400 invalid_code``.

    ⛔ ``"invalid"`` musí ven jít jako JEDNA hláška bez rozlišení důvodu.
    """

    status: str
    user_id: Optional[int] = None
    device_model: Optional[str] = None


def format_code(raw: str) -> str:
    """``K7M4P2XQ`` → ``K7M4-P2XQ`` (jen pro zobrazení)."""
    if len(raw) <= CODE_GROUP:
        return raw
    return f"{raw[:CODE_GROUP]}-{raw[CODE_GROUP:]}"


def normalize_code(code: str) -> str:
    """Uveď kód na tvar, ze kterého se počítá hash.

    Odpouští oddělovače, mezery i malá písmena — uživatel ho opisuje ručně
    a Garmin Connect umí přidat mezeru. Znaky mimo abecedu se **nezahazují**
    (jinak by ``K7M4XX`` a ``K7M4-XX`` po očištění splynuly s něčím jiným);
    zůstanou a hash prostě nesedne.
    """
    return "".join(
        ch for ch in (code or "").strip().upper() if ch not in "- _\t"
    )


def hash_code(code: str) -> str:
    """SHA-256 hex normalizovaného kódu.

    Bez soli a bez pepře **záměrně**: hash musí být deterministický kvůli
    indexovanému lookupu. Předobraz je sice krátký (31⁸), ale řádek žije
    10 minut a je jednorázový — útočník s kopií DB nemá co uhádnout dřív,
    než kód vyprší. Trvalá tajemství (refresh token, reset hesla) mají
    v ``utils/security.hash_token`` pepper; tenhle případ ho nepotřebuje.
    """
    return hashlib.sha256(normalize_code(code).encode("utf-8")).hexdigest()


def generate_code() -> str:
    """Nový kód (bez oddělovače). ``secrets.choice`` = kryptograficky náhodné."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


async def create_code(
    db: AsyncSession, user_id: int, *, ttl: timedelta = DEFAULT_TTL,
) -> tuple[str, int]:
    """⚠️ STARÁ CESTA. Vydej kód. Vrací ``(kód s oddělovačem, platnost v s)``.

    ⛔ **Zastaralé:** kód se zadává v App Settings widgetu v Garmin Connect
    Mobile, které u *sideloadované* aplikace neexistují. Nová cesta je
    :func:`create_init_code`. Tahle zůstává kvůli už rozdaným widgetům.

    Plaintext existuje jen v téhle návratové hodnotě — v DB je jen hash.
    Při té příležitosti se uklidí prošlé řádky (jde po indexu
    ``ix_garmin_pair_codes_expires_at``), takže tabulka nemá jak růst.
    Úklid je záměrně **bez podmínky na ``user_id``**, takže sbírá i nepotvrzené
    řádky z nové cesty (ty mají ``user_id IS NULL``).

    Starší **nepoužité** kódy téhož uživatele se ruší: na displeji má smysl
    jen ten poslední a víc platných kódů zbytečně rozšiřuje útočnou plochu.
    ⚠️ 0077: ruší se jen **nepotvrzené** (``claimed_at IS NULL``). Kdyby se
    mazaly i potvrzené, sáhla by stará cesta na párování z té nové, které
    v tu chvíli čeká, až si ho hodinky vyzvednou.
    """
    now = datetime.now(timezone.utc)
    await db.execute(delete(GarminPairCode).where(GarminPairCode.expires_at < now))
    await db.execute(
        delete(GarminPairCode).where(
            GarminPairCode.user_id == user_id,
            GarminPairCode.claimed_at.is_(None),
        )
    )

    raw = generate_code()
    db.add(
        GarminPairCode(
            code_hash=hash_code(raw),
            user_id=user_id,
            # Stará cesta zařízení nezná — kód se zadává až v Garmin Connectu.
            device_id=LEGACY_DEVICE_ID,
            expires_at=now + ttl,
        )
    )
    await db.commit()
    return format_code(raw), int(ttl.total_seconds())


# ═══════════════════════════════════════════════════════════════════════════
#  NOVÁ (OTOČENÁ) CESTA: hodinky → kód na displeji → appka → token
# ═══════════════════════════════════════════════════════════════════════════

#: Kolik pokusů má :func:`create_init_code` na vygenerování kódu, který
#: neskončí na unikátním indexu. Dva stačí: pravděpodobnost jedné kolize je
#: mizivá, dvou po sobě nepředstavitelná — a víc pokusů by při skutečné závadě
#: (třeba rozbitém generátoru) jen prodlužovalo dobu do chybové hlášky.
_INIT_CODE_ATTEMPTS = 2


async def create_init_code(
    db: AsyncSession,
    *,
    device_id: str,
    device_model: Optional[str] = None,
    ttl: timedelta = INIT_TTL,
) -> tuple[str, int]:
    """Krok 1 — hodinky (BEZ autentizace) si vyžádají kód pro displej.

    Vrací ``(kód s oddělovačem, platnost v sekundách)``. Řádek vzniká
    s ``user_id = NULL``: v tuhle chvíli se ještě neví, komu bude patřit.
    V DB je jen hash, plaintext existuje pouze v návratové hodnotě.

    ⚠️ **Starý nepotvrzený kód téhož zařízení se ruší.** Bez toho by hodinkám
    na displeji mohl viset kód, který server po restartu vydávání už nezná,
    a uživatel by ho marně opisoval. Ruší se **jen nepotvrzené** — potvrzený,
    ale ještě nevyzvednutý řádek si zaslouží dožít (hodinky si pro něj možná
    zrovna jdou; sám vyprší do pěti minut).

    ⛔⛔ **ÚKLID SE NIKDY NESMÍ DOTKNOUT ŘÁDKŮ STARÉ CESTY** (2026-08-27, třetí
    vlna). ``device_id`` je libovolný text od NEAUTENTIZOVANÉHO volajícího
    a všechny řádky staré cesty mají tutéž hodnotu
    (:data:`LEGACY_DEVICE_ID`) — jedno volání s ní by tedy smazalo
    **nepotvrzené kódy všech uživatelů** ze staré cesty a rozpočet 6 / 10 min
    by stačil na trvalé znefunkčnění. Brání se to dvakrát: rezervovaná hodnota
    se odmítne rovnou (níž) a ``DELETE`` ji má i tak vyloučenou.

    ⭐ **ROZHODNUTÍ: úklid ZŮSTÁVÁ** (jen zúžený na novou cestu). Zvažovalo se
    ho zrušit úplně, protože hodinky si starý kód ve ``Storage`` přepíšou samy
    a řádek vyprší do 5 minut. Zůstává proto, že drží invariant **„na jedno
    zařízení nejvýš jeden platný kód"**: bez něj by po šesti voláních
    (rozpočet limitu) platilo šest kódů, z nichž pět už není na displeji vidět
    — a kdo některý z nich zahlédl dřív, mohl by ho uplatnit i po tom, co si
    uživatel nechal zobrazit nový. Zbytkové riziko (kdo zná cizí ``device_id``,
    umí shodit jeho rozdělané párování) je **přijaté**: ID instalace je
    ~155bitová náhoda, ``/pair-lookup`` ho záměrně nevrací a dopad je jen
    „zkus to znovu", ne ztráta přístupu.

    Prošlé řádky se uklízí při každém vydání (index
    ``ix_garmin_pair_codes_expires_at``), a to **napříč oběma cestami** —
    podmínka je jen na ``expires_at``, takže sbírá i řádky s ``user_id IS
    NULL`` z téhle cesty i řádky staré cesty. To je v pořádku: prošlý řádek
    už nikomu k ničemu není.

    ⛔ Endpoint nad tímhle běží bez autentizace → **rate limit je povinný**
    (``garmin_pair_init_rate_limit``), jinak si kdokoli může nechat generovat
    řádky donekonečna a zaplnit tabulku.

    ⚠️ Kolize na unikátním ``ix_garmin_pair_codes_code_hash`` je při 31⁸
    prakticky nemožná, ale kdyby nastala, znamenala by ``500`` místo párování.
    Jeden pokus navíc to promění v neviditelné škytnutí, viz
    :data:`_INIT_CODE_ATTEMPTS`.
    """
    normalized_device = (device_id or "").strip()[:64]
    if not normalized_device:
        # Volající (router) to ošetřuje Pydantic validací; tady jen pojistka,
        # aby se do NOT NULL sloupce nedostal prázdný řetězec.
        raise ValueError("device_id je povinné")
    if normalized_device == LEGACY_DEVICE_ID:
        # ⛔ Rezervovaná hodnota staré cesty — viz LEGACY_DEVICE_ID. Router to
        # ošetřuje Pydantic validací (422); tady je pojistka pro přímé volání.
        raise ValueError("device_id je rezervované")

    for attempt in range(_INIT_CODE_ATTEMPTS):
        try:
            return await _insert_init_code(
                db,
                device_id=normalized_device,
                device_model=device_model,
                ttl=ttl,
            )
        except IntegrityError:
            # Rollback zahodí i úklidové DELETE z téhle transakce — proto se
            # celý blok (úklid i vložení) opakuje, ne jen INSERT.
            await db.rollback()
            logger.warning("garmin_pair.init_code_collision", attempt=attempt + 1)
            if attempt + 1 >= _INIT_CODE_ATTEMPTS:
                raise
    # Nedosažitelné (smyčka buď vrátí, nebo vyhodí) — jen pro typovou kontrolu.
    raise RuntimeError("nepodařilo se vydat párovací kód")


async def _insert_init_code(
    db: AsyncSession,
    *,
    device_id: str,
    device_model: Optional[str],
    ttl: timedelta,
) -> tuple[str, int]:
    """Jeden pokus o vydání kódu nové cesty: úklid + vložení + commit.

    Oddělené od :func:`create_init_code` kvůli opakování při kolizi hashe —
    ``ROLLBACK`` vrátí i úklid, takže se musí zopakovat obojí.
    """
    now = datetime.now(timezone.utc)

    # Úklid prošlých řádků — VŠECH, i nepotvrzených s user_id = NULL.
    #
    # ⚠️ ``synchronize_session=False``: ORM by jinak zkusil podmínku
    # vyhodnotit i v Pythonu proti objektům, které má session načtené, a na
    # porovnání ``expires_at`` by spadl na „can't compare offset-naive and
    # offset-aware datetimes". PostgreSQL vrací z ``TIMESTAMPTZ`` aware
    # hodnoty, SQLite (testy) naivní. Synchronizaci tu stejně nepotřebujeme —
    # hned pod tím se vkládá nový řádek a smazané objekty už nikdo nečte.
    await db.execute(
        delete(GarminPairCode).where(GarminPairCode.expires_at < now),
        execution_options={"synchronize_session": False},
    )
    # Zneplatnění předchozího NEPOTVRZENÉHO kódu téhož zařízení.
    # ⛔ ``device_id != LEGACY_DEVICE_ID`` je BEZPEČNOSTNÍ podmínka, ne
    # optimalizace: bez ní je tohle neautentizovaný DELETE do cizích řádků
    # (viz docstring create_init_code). Zůstává i po tom, co se rezervovaná
    # hodnota odmítá na vstupu — dvě nezávislé pojistky.
    await db.execute(
        delete(GarminPairCode).where(
            GarminPairCode.device_id == device_id,
            GarminPairCode.device_id != LEGACY_DEVICE_ID,
            GarminPairCode.claimed_at.is_(None),
        ),
        execution_options={"synchronize_session": False},
    )

    raw = generate_code()
    db.add(
        GarminPairCode(
            code_hash=hash_code(raw),
            user_id=None,
            device_id=device_id,
            device_model=(device_model or None),
            claimed_at=None,
            expires_at=now + ttl,
        )
    )
    await db.commit()
    return format_code(raw), int(ttl.total_seconds())


async def lookup_code(db: AsyncSession, code: str) -> LookupOutcome:
    """Krok 2a — appka se JEN ZEPTÁ, s čím se uživatel chystá spárovat.

    ⛔⛔ **TAHLE FUNKCE NESMÍ NIKDY NIC ZAPSAT.** Žádné ``user_id``, žádné
    ``claimed_at``, ani úklid prošlých řádků. Je to celý důvod její existence:
    dokud uživatel v dialogu neřekne „Ano", nesmí na serveru vzniknout
    párování, které by si hodinky mohly přes ``/pair-poll`` vyzvednout.
    Kdyby se sem někdy připsal ``DELETE`` „ať se to uklidí", vznikne
    z read-only endpointu nástroj, kterým jde cizí rozdělané párování shodit.

    Vrací :class:`LookupOutcome`. Neúspěch = „neexistuje NEBO prošlý NEBO už
    potvrzený" a volající to **nesmí** rozlišit (jedna hláška
    ``invalid_code``) — jinak by šlo hádáním zjišťovat, který kód existuje.

    ⚠️ Vyhledává se výhradně mezi **nepotvrzenými** řádky NOVÉ cesty. Už
    potvrzený kód (čeká, až si ho hodinky vyzvednou) tedy z lookupu vypadne
    jako neplatný — a je to správně: není co potvrzovat podruhé a cizí
    rozdělané párování se nesmí dát „prohlížet".

    ⛔ Řádky STARÉ cesty jsou vyloučené (invariant 8). Jinak by šlo cizí kód
    z ``/pair-code`` potvrdit na svůj účet — a hodinky, které ho pak uplatní
    přes ``/pair``, by se spárovaly k útočníkovu účtu a posílaly mu data.

    ⚠️ ``expires_in_seconds`` je ZBÝVAJÍCÍ čas, ne celé TTL. Mezi lookupem
    a confirmem může kód vypršet (okno je 5 minut) — appka podle toho pozná,
    jestli má cenu dialog vůbec otevírat.
    """
    normalized = normalize_code(code)
    if len(normalized) != CODE_LENGTH:
        # Zjevný nesmysl — do SQL nemá cenu chodit.
        return LOOKUP_FAILED

    # ⚠️ Jen SELECT. Session sem přichází bez rozdělané změny (endpoint před
    # tímhle nic nemění), takže ani autoflush nemá co zapsat.
    row = (
        await db.execute(
            select(
                GarminPairCode.expires_at,
                GarminPairCode.device_model,
            ).where(
                GarminPairCode.code_hash == hash_code(normalized),
                GarminPairCode.claimed_at.is_(None),
                # ⛔ Jen řádky NOVÉ cesty — viz docstring a invariant 8.
                GarminPairCode.device_id != LEGACY_DEVICE_ID,
            )
        )
    ).first()
    if row is None:
        return LOOKUP_FAILED

    expires_at = _as_utc(row[0])
    if expires_at is None:
        return LOOKUP_FAILED
    remaining = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    if remaining <= 0:
        # Prošlý kód se tu ZÁMĚRNĚ NEMAŽE (viz varování v úvodu funkce);
        # uklidí ho nejbližší ``create_init_code`` / ``create_code``.
        return LOOKUP_FAILED

    return LookupOutcome(
        ok=True,
        # Prázdný string → None, ať appka neukazuje nic říkající "".
        device_model=row[1] or None,
        expires_in_seconds=remaining,
        pairing_id=pairing_id_for(normalized),
    )


async def confirm_code(
    db: AsyncSession, *, code: str, pairing_id: Optional[str], user_id: int
) -> ClaimOutcome:
    """Krok 2b — teprve TADY se kód sváže s účtem.

    ⛔ **Jediná cesta, kterou smí router párování dokončit.** Vyžaduje
    ``pairing_id`` z předchozího :func:`lookup_code`, takže:

    * párování nejde dokončit bez toho, aby appka model hodinek nejdřív
      dostala (a tedy měla co uživateli ukázat),
    * nedá se potvrdit **jiný kód**, než jaký byl v dialogu (viz
      :func:`pairing_id_for`).

    Neshoda ``pairing_id`` končí :data:`CLAIM_FAILED`, tedy **stejnou hláškou**
    jako neplatný kód. Rozlišovat „špatný kód" od „chybějícího lookupu" by
    z endpointu udělalo orákulum.
    """
    if not verify_pairing_id(code, pairing_id):
        logger.info("garmin_pair.confirm_without_lookup")
        return CLAIM_FAILED
    return await claim_code(db, code, user_id)


async def claim_code(
    db: AsyncSession, code: str, user_id: int
) -> ClaimOutcome:
    """Svázání kódu s účtem — ⚠️ **interní primitivum, ne endpoint**.

    ⛔ Router tohle NESMÍ volat přímo; má na to :func:`confirm_code`, které
    před svázáním ověří ``pairing_id`` z lookupu. Kdyby se tahle funkce
    vystavila znovu jako samostatný endpoint, byla by zpátky přesně ta vada,
    kvůli které vzniklo rozdělení na dva kroky (appka by se uživatele musela
    ptát až potom, co server párování dokončil).

    Vrací :class:`ClaimOutcome`. Při úspěchu ``ok=True`` a ``device_model``
    (ten může být ``None``, když ho hodinky neposlaly — proto ``ok``, viz
    docstring :class:`ClaimOutcome`). Při neúspěchu :data:`CLAIM_FAILED`.

    ⛔ Neúspěch znamená „neexistuje NEBO už potvrzený NEBO prošlý NEBO je to
    řádek staré cesty" a volající **nesmí** tyhle případy v odpovědi rozlišit
    (jedna hláška ``invalid_code``).

    Atomicita: ``UPDATE ... WHERE claimed_at IS NULL`` je jeden příkaz, takže
    dva souběžné pokusy nemůžou potvrdit tentýž kód dvakrát (druhý nenajde
    řádek). Expirace se ověřuje AŽ POTOM, ve stejném duchu jako
    :func:`consume_code` — a prošlý řádek se rovnou maže, aby nešel „zkusit
    znovu".
    """
    normalized = normalize_code(code)
    if len(normalized) != CODE_LENGTH:
        # Zjevný nesmysl (prázdno, useknutý kód, nalepený text) — do SQL
        # nemá cenu chodit. Odpověď volajícího je stejná jako u neplatného.
        return CLAIM_FAILED

    now = datetime.now(timezone.utc)
    row = (
        await db.execute(
            update(GarminPairCode)
            .where(
                GarminPairCode.code_hash == hash_code(normalized),
                GarminPairCode.claimed_at.is_(None),
                # ⛔ Jen řádky NOVÉ cesty (invariant 8). Kdyby šel potvrdit
                # kód staré cesty, přepsal by se na něm ``user_id`` — a cizí
                # hodinky by se přes ``/pair`` spárovaly k útočníkovu účtu.
                GarminPairCode.device_id != LEGACY_DEVICE_ID,
            )
            .values(user_id=user_id, claimed_at=now)
            .returning(
                GarminPairCode.id,
                GarminPairCode.expires_at,
                GarminPairCode.device_model,
            )
        )
    ).first()
    await db.commit()

    if row is None:
        # Neexistuje, nebo už ho někdo potvrdil.
        return CLAIM_FAILED

    row_id, expires_at, device_model = row
    expires_at = _as_utc(expires_at)
    if expires_at is None or expires_at <= datetime.now(timezone.utc):
        # Prošlý kód jsme právě omylem „potvrdili" — okamžitě ho zahodíme,
        # ať z něj nejde vyzvednout token.
        await db.execute(delete(GarminPairCode).where(GarminPairCode.id == row_id))
        await db.commit()
        logger.info("garmin_pair.claim_expired")
        return CLAIM_FAILED

    # Prázdný string → None, ať appka neukazuje uživateli nic říkající "".
    return ClaimOutcome(ok=True, device_model=device_model or None)


async def consume_claimed_code(
    db: AsyncSession, *, code: str, device_id: str
) -> PollOutcome:
    """Krok 3 — hodinky se doptávají a JEDNORÁZOVĚ si vyzvednou párování.

    Vrací :class:`PollOutcome` (``ready`` / ``pending`` / ``invalid``).

    ⛔ ``device_id`` MUSÍ sedět. Kdyby se neověřoval, stačilo by útočníkovi
    znát kód (například ho vidět přes rameno na displeji) a vyzvedl by si
    token k účtu, který ho právě potvrdil, na SVOJE zařízení. Proto je
    ``device_id`` v podmínce i u větve ``pending`` — cizí zařízení se nesmí
    dozvědět ani to, že takový kód existuje.

    ⛔⛔ **ŘÁDKY STARÉ CESTY JSOU VYLOUČENÉ** (2026-08-27, třetí vlna).
    Kontrola „patří ten kód tomuhle zařízení?" stojí na tom, že ``device_id``
    je náhodné ID instalace. U staré cesty je to ale KONSTANTA
    (:data:`LEGACY_DEVICE_ID`) a ``device_id`` si volající posílá sám — kdo
    napsal ``legacy-app``, dostal na existující kód ``202`` a na neexistující
    ``400``. Z ``/pair-poll`` se tím stalo orákulum na kódy staré cesty,
    a to **54× levnější** než ten určený k hádání: 90 / 5 min
    (25 920 pokusů/den/IP) proti 5 / 15 min u ``/pair`` (480/den/IP).

    Atomicita a jednorázovost: ``DELETE ... RETURNING`` v jednom příkazu.
    Dvoje souběžné doptání → token dostane právě jedno.
    """
    normalized = normalize_code(code)
    normalized_device = (device_id or "").strip()[:64]
    if len(normalized) != CODE_LENGTH or not normalized_device:
        return PollOutcome(status="invalid")
    if normalized_device == LEGACY_DEVICE_ID:
        # Rezervovaná hodnota staré cesty — žádné skutečné hodinky ji nemají
        # a řádek nové cesty s ní nevznikne (``create_init_code`` ji odmítá).
        # Zkratka ušetří dva dotazy a hlavně je to čitelné: tudy se na starou
        # cestu opravdu nedá dostat.
        return PollOutcome(status="invalid")

    code_hash = hash_code(normalized)

    # 1) Potvrzený řádek pro TOHLE zařízení → smaž a vydej.
    row = (
        await db.execute(
            delete(GarminPairCode)
            .where(
                GarminPairCode.code_hash == code_hash,
                GarminPairCode.device_id == normalized_device,
                GarminPairCode.claimed_at.is_not(None),
            )
            .returning(
                GarminPairCode.user_id,
                GarminPairCode.expires_at,
                GarminPairCode.device_model,
            )
        )
    ).first()
    await db.commit()

    if row is not None:
        user_id, expires_at, device_model = row
        expires_at = _as_utc(expires_at)
        # Expirace se kontroluje AŽ PO smazání — prošlý kód tím pádem zmizí
        # a nejde uplatnit „na druhý pokus".
        if expires_at is None or expires_at <= datetime.now(timezone.utc):
            logger.info("garmin_pair.poll_expired")
            return PollOutcome(status="invalid")
        if user_id is None:
            # Nemělo by nastat (claim vždy vyplní user_id), ale kdyby ano,
            # token není komu vydat.
            logger.warning("garmin_pair.claimed_without_user")
            return PollOutcome(status="invalid")
        return PollOutcome(
            status="ready",
            user_id=int(user_id),
            device_model=device_model or None,
        )

    # 2) Existuje, sedí k zařízení, ale ještě není potvrzený → čekej.
    # ⛔ ``device_id != LEGACY_DEVICE_ID`` je tu ZÁMĚRNĚ ZNOVU, i když to
    # rezervovaná hodnota odchytila výš: tahle větev je to orákulum a podmínka
    # musí být vidět přímo u ní. Kdyby někdo tu zkratku nahoře odstranil,
    # nesmí se díra otevřít.
    pending = (
        await db.execute(
            select(GarminPairCode.expires_at).where(
                GarminPairCode.code_hash == code_hash,
                GarminPairCode.device_id == normalized_device,
                GarminPairCode.device_id != LEGACY_DEVICE_ID,
                GarminPairCode.claimed_at.is_(None),
            )
        )
    ).first()
    if pending is not None:
        expires_at = _as_utc(pending[0])
        if expires_at is not None and expires_at > datetime.now(timezone.utc):
            return PollOutcome(status="pending")

    # 3) Cokoli jiného — jedna hláška, žádné rozlišení důvodu.
    return PollOutcome(status="invalid")


async def consume_code(db: AsyncSession, code: str) -> Optional[int]:
    """⚠️ STARÁ CESTA. Ověř + JEDNORÁZOVĚ spotřebuj kód. Vrací ``user_id``.

    Pár k :func:`create_code` (viz tam, proč je cesta zastaralá). Nová cesta
    má :func:`consume_claimed_code`.

    ⛔ ``None`` znamená „neexistuje NEBO je použitý NEBO prošlý NEBO je to
    řádek nové cesty" a volající **nesmí** tyhle případy v odpovědi rozlišit
    (kontrakt: jedna hláška ``invalid_code`` pro všechny).

    ⛔⛔ **MAŽE JEN ŘÁDKY STARÉ CESTY** (2026-08-27, třetí vlna). Původně tu
    byla podmínka jen na ``code_hash``, takže tenhle NEAUTENTIZOVANÝ endpoint
    sahal i na řádky z ``/pair-init``. Ty mají ``user_id NULL`` → ``int(None)``
    → **HTTP 500, a řádek už byl v tu chvíli smazaný**. Trojí následek:
    zápis do ``app_error_log`` (a tím i do dohledového dashboardu), rozbitý
    invariant „jedna hláška" (500 vs 400 prozrazuje, že kód existoval)
    a možnost opakovaně shazovat cizí rozdělané párování bez přihlášení —
    stačilo vidět kód na displeji.
    """
    normalized = normalize_code(code)
    if len(normalized) != CODE_LENGTH:
        # Zjevný nesmysl (prázdno, useknutý kód, nalepený text) — do SQL
        # nemá cenu chodit. Odpověď volajícího je stejná jako u neplatného.
        return None

    row = (
        await db.execute(
            delete(GarminPairCode)
            .where(
                GarminPairCode.code_hash == hash_code(normalized),
                # ⛔ Obojí je BEZPEČNOSTNÍ podmínka, ne optimalizace:
                #  * ``device_id`` = rozlišovač cest (invariant 8),
                #  * ``user_id IS NOT NULL`` = přesně ten předpoklad, na kterém
                #    stojí ``int(user_id)`` na konci funkce.
                GarminPairCode.device_id == LEGACY_DEVICE_ID,
                GarminPairCode.user_id.is_not(None),
            )
            .returning(GarminPairCode.user_id, GarminPairCode.expires_at)
        )
    ).first()
    await db.commit()

    if row is None:
        return None

    user_id, expires_at = row
    if user_id is None:
        # Nedosažitelné (``user_id IS NOT NULL`` je v podmínce DELETE), ale
        # ⛔ 500 z tohohle endpointu je samo o sobě únik informace — obranná
        # kontrola je levnější než spoléhat na to, že podmínku nikdo neubere.
        logger.warning("garmin_pair.legacy_code_without_user")
        return None
    if expires_at is None:
        return None
    if expires_at.tzinfo is None:  # pojistka pro naivní hodnotu z DB
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        logger.info("garmin_pair.code_expired")
        return None
    return int(user_id)


def mask_email(email: Optional[str]) -> str:
    """``jan.novak@example.com`` → ``j***@example.com``.

    Slouží k tomu, aby uživatel na hodinkách viděl, že se spároval se SPRÁVNÝM
    účtem. ⛔ **Nikdy nesmí vrátit celý e-mail** — odpověď ``/pair`` chodí bez
    autentizace (drží ji jen znalost kódu) a e-mail je osobní údaj.

    Doména se ukazuje celá (tak to kontrakt vyžaduje — bez ní by hint nešlo
    odlišit u dvou účtů se stejným prvním písmenem).
    """
    value = (email or "").strip()
    if "@" not in value:
        return "***"
    local, _, domain = value.partition("@")
    if not local or not domain:
        return "***"
    return f"{local[0]}***@{domain}"
