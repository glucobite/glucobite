"""Odpojení všech 3rd-party integrací — důsledek odvolání souhlasu.

🔴 AUD-07/2 (14. 9. 2026). Do téhle chvíle bylo odvolání souhlasu
``third_party_integrations`` **prázdné gesto**: ``ConsentService.revoke``
zapsal ``status='revoked'`` a tím to skončilo. ``DexcomConnection.is_active``
zůstal ``True``, takže ``tasks/dexcom_sync.py:75`` uživatele vybral dál
a data tekla nepřetržitě dál.

⚠️ Proč to nešlo vyřešit zámkem na routeru: ``require_consent`` je FastAPI
dependency — běží **jen na HTTP požadavku**. Sběr ale dělají **pravidelné
úlohy**, které žádný požadavek nemají. ⇒ ⭐⭐ *Zámek na dveřích nezavře okno.*
Jediné, co ty úlohy zastaví, je ``is_active = False``.

## 🔴 A tohle je ta nebezpečná část

Pro uživatele, který má **jen Dexcom**, je serverová cesta JEDINÝM zdrojem
nočních alarmů — mobilní kód si to sám píše (``background_cgm_service.dart``:
*„pro uživatele bez Libre creds je `GET /glucose/readings/` JEDINÝM zdrojem
nočních alarmů"*).

⇒ **Odpojení integrací mu vypne hypo alarmy.** To je při odvolání souhlasu
správný výsledek — ⛔ ale ⭐ **nikdy se to nesmí stát potichu**. Proto to
odsud ⛔ nejde zavolat bez výslovného potvrzení; viz ``ConsentService.revoke``
a ``routers/consents.py``.

⭐⭐ PRAVIDLO: *Bezpečnostní cestu zavírá jen výslovné rozhodnutí člověka,
⛔ nikdy tichý zámek.* (Obdoba pravidla ``services/safety_gates.py``:
„bezpečnostní funkce … NIKDY nejsou za zámkem"; dřív ``entitlements``, D11.)

## 🔴 Dodělávka 15. 9. 2026 — Garmin a Oura tu CHYBĚLY

Majitel se zeptal *„proč je v té hlášce jen Dexcom?"* a tím našel díru:
odsud se odpojoval **jen Dexcom a Libre**, zatímco účel
``third_party_integrations`` zamyká **čtyři** zdroje.

* ``GarminConnection`` ⭐ **má** ``is_active`` a ``garmin_service.py:953``
  si podle něj bere uživatele k synchronizaci ⇒ ⛔ sbíral dál.
* ``OuraToken`` ``is_active`` ⛔ **neměl vůbec** ⇒ ⛔ sbíral dál.
  (Dopsán migrací **0083**; branou je ``oura_auth_service.get_valid_token``.)

⇒ Dialog v appce sliboval *„zastaví se sběr z: Dexcom"* a **splnil to** —
⛔ ale zamlčel, že Garmin a Oura pokračují.
⭐⭐ PRAVIDLO: *Co slíbím, že vypnu, musím umět i vyjmenovat — a co neumím
vyjmenovat, ⛔ nesmím slíbit.*

🛡️ Proti opakování: [`INTEGRACE`] je **jeden jmenovitý seznam**, ze kterého
čte odpojování i počítání. Test
``test_odpojeni_kryje_vsechny_zamykane_zdroje_2026_09_15.py`` navíc drží
rovnici *„co je za zámkem ⇒ musí být i tady"*.
⚠️ Nový 3rd-party zdroj ⇒ **dopsat sem**, jinak test zčervená.
"""
from __future__ import annotations

from typing import NamedTuple

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from utils.logging import get_logger

logger = get_logger(__name__)


class Integrace(NamedTuple):
    """Jeden 3rd-party zdroj, který odvolání souhlasu musí umět vypnout.

    ``lidsky_nazev`` je tu ZÁMĚRNĚ: ⭐ větu pro uživatele staví **server**,
    který jako jediný ví, co se opravdu vypne. 🪤 Když si jména překládal
    mobil, měl tam ``klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'`` —
    takže by **Garmin ukázal jako „FreeStyle Libre"**.
    ⭐⭐ *Jméno věci patří tam, kde je ta věc známá.*
    """

    klic: str
    modul: str
    trida: str
    lidsky_nazev: str


#: ⭐ JEDINÝ seznam. ⛔ Nikde jinde tenhle výčet nepsat.
INTEGRACE: tuple[Integrace, ...] = (
    Integrace("dexcom", "models.dexcom_connection", "DexcomConnection", "Dexcom"),
    Integrace("libre", "models.libre_connection", "LibreConnection", "FreeStyle Libre"),
    Integrace("garmin", "models.garmin_connection", "GarminConnection", "Garmin Connect"),
    Integrace("oura", "models.oura_token", "OuraToken", "Oura Ring"),
)

#: Klíč → čitelný název (pro odpověď 409, ať to appka nemusí hádat).
NAZVY: dict[str, str] = {i.klic: i.lidsky_nazev for i in INTEGRACE}


def _nacti_model(integrace: Integrace):
    """Import modelu až za běhu.

    ⚠️ ZÁMĚRNĚ uvnitř funkce: ``consent_service`` se importuje při startu
    a kruhový import přes modely by appku shodil.
    """
    return getattr(
        __import__(integrace.modul, fromlist=[integrace.trida]),
        integrace.trida,
    )


async def _deaktivuj(
    db: AsyncSession,
    model,
    user_id: int,
    nazev: str,
) -> int:
    """Nastaví ``is_active = False`` pro všechna propojení uživatele.

    ⭐ Vrací počet dotčených řádků, ⛔ ne bool — ať jde do auditu a logu
    doložit, **kolik** se toho odpojilo. Nula je platná odpověď („nic tam
    nebylo"), ⛔ ne chyba.

    🔒 ZÁMĚRNĚ jen ``is_active = False``, ⛔ **bez mazání creds**. Odvolání
    souhlasu má sběr **zastavit**; smazání údajů je jiná operace
    (``DELETE /dexcom/disconnect``, resp. výmaz účtu) a člověk si po
    opětovném udělení souhlasu nemá znovu opisovat hesla.
    ⚠️ Kdyby se rozhodlo, že creds mají jít pryč taky, patří to do
    ``purge_*`` větve vedle ``purge_diagnostics_for_user``, ⛔ ne sem.
    """
    try:
        vysledek = await db.execute(
            update(model)
            .where(model.user_id == user_id, model.is_active.is_(True))
            .values(is_active=False)
        )
        pocet = int(vysledek.rowcount or 0)
        if pocet:
            logger.info(
                "consent.integration_disconnected",
                user_id=user_id,
                integrace=nazev,
                pocet=pocet,
            )
        return pocet
    except Exception as e:  # noqa: BLE001
        # Fail-safe: odvolání souhlasu ⛔ NESMÍ spadnout kvůli jedné
        # integraci. Zbytek se odpojit musí — a to, že tahle nevyšla,
        # se zapíše, ⛔ nezamlčí.
        logger.warning(
            "consent.integration_disconnect_failed",
            user_id=user_id,
            integrace=nazev,
            chyba=type(e).__name__,
        )
        return 0


async def disconnect_all_integrations(
    db: AsyncSession,
    user_id: int,
) -> dict[str, int]:
    """Zastaví sběr ze VŠECH 3rd-party zdrojů uživatele.

    ⛔ Necommituje — volající (``ConsentService.revoke``) commituje
    společně s odvolaným souhlasem, ať je to **jedna transakce**.
    🪤 Jinak by mohl nastat stav „souhlas odvolán, sběr běží dál",
    což je přesně ta chyba, kterou tohle opravuje.
    """
    vysledek: dict[str, int] = {}

    for integrace in INTEGRACE:
        try:
            model = _nacti_model(integrace)
        except ImportError:
            # ⚠️ Chybějící model ⛔ NENÍ „nic k odpojení" — je to ❔ NEVÍME.
            # ⭐ Klíč se proto do výsledku ⛔ nedá vůbec, ať se nula nedá
            # přečíst jako „bylo tam nula a je tam nula".
            logger.warning(
                "consent.integration_model_missing", integrace=integrace.klic
            )
            continue
        vysledek[integrace.klic] = await _deaktivuj(
            db, model, user_id, integrace.klic
        )

    logger.info(
        "consent.integrations_disconnected",
        user_id=user_id,
        vysledek=vysledek,
    )
    return vysledek


async def pocet_aktivnich_integraci(
    db: AsyncSession,
    user_id: int,
) -> dict[str, int]:
    """Kolik integrací je AKTIVNÍCH — podklad pro varování PŘED odvoláním.

    ⭐ Kvůli tomuhle to existuje: appka musí umět říct **konkrétně**
    *„tímhle si vypneš sběr z Dexcomu, a to je tvůj jediný zdroj nočních
    alarmů"*, ⛔ ne obecné „opravdu chcete?".
    """
    vysledek: dict[str, int] = {}
    for integrace in INTEGRACE:
        try:
            model = _nacti_model(integrace)
            radky = await db.execute(
                select(model.id).where(
                    model.user_id == user_id, model.is_active.is_(True)
                )
            )
            vysledek[integrace.klic] = len(radky.scalars().all())
        except Exception:  # noqa: BLE001
            # ❔ NEVÍME ⇒ ⛔ netvrdíme nulu. Nula by se dala přečíst jako
            # „nic se nevypne" a varování by se neukázalo.
            vysledek[integrace.klic] = -1
    return vysledek


def popis_dopadu(aktivni: dict[str, int]) -> dict[str, list[str]]:
    """Z počtů udělá **hotové jmenné seznamy** pro větu v appce.

    ⭐ Proč to dělá server: jméno zdroje zná ten, kdo zná i ten zdroj.
    🪤 Když si to překládal mobil, měl tam
    ``klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'`` — takže by **Garmin
    ukázal jako „FreeStyle Libre"**. ⭐⭐ *Neznámý klíč se musí poznat jako
    neznámý, ⛔ ne spadnout do posledního `else`.*

    Vrací dva seznamy, ⛔ nikdy je nemíchá:
      * ``zastavi_se`` — ✅ víme, že tohle se vypne (počet > 0),
      * ``nejiste``    — ❔ NEVÍME (počet ``-1``); ⛔ netvrdíme ani „vypne",
        ani „nevypne", a appka to takhle i řekne.
    Počet ``0`` ⛔ nepatří nikam: ⭐ varovat před stavem, který nenastane,
    je výcvik varování přehlížet.
    """
    zastavi_se: list[str] = []
    nejiste: list[str] = []
    for integrace in INTEGRACE:
        pocet = aktivni.get(integrace.klic)
        if pocet is None:
            # Klíč ve výsledku vůbec není (model chybí) ⇒ ❔ NEVÍME.
            nejiste.append(integrace.lidsky_nazev)
        elif pocet > 0:
            zastavi_se.append(integrace.lidsky_nazev)
        elif pocet < 0:
            nejiste.append(integrace.lidsky_nazev)
    # 🪤 Klíč, který server pošle, ale tenhle seznam nezná, by jinak zmizel
    # beze stopy. ⭐ Radši ho ukaž tak, jak přišel, než ho zamlčet.
    for klic, pocet in aktivni.items():
        if klic not in NAZVY and (pocet is None or pocet != 0):
            nejiste.append(klic)
    return {"zastavi_se": zastavi_se, "nejiste": nejiste}
