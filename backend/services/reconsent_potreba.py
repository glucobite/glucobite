"""⚖️ OBNOVENÍ SOUHLASU pro **odvolaný** nebo **chybějící** souhlas (22. 9. 2026).

🔴 Co tu do dneška chybělo
--------------------------
Re-consent se spouštěl ⛔ **jen** při bumpu verze u UŽ UDĚLENÉHO souhlasu
(``consent_service.get_status`` → ``row.status == STATUS_GRANTED and
granted_v < active_v``). ⇒ ⛔ **Kdo souhlas odvolal nebo ho nikdy neměl, se
dotazu nikdy nedočkal** — a přitom serverový sběr u něj běžel dál (fail-open,
``utils/consent_pro_ulohy``).

🗣️ Rozhodnutí majitele 16. 9. 2026 — ⭐ **„OBNOVENÍ SOUHLASU"**, ⛔ ne
fail-closed: sbírat dál (i týden), ⭐ ale **při příštím otevření appky se
zeptat** a ⭐ **současně to hlásit do dohledu**.

⭐⭐ A TOHLE JE TA PODMÍNKA, NA KTERÉ TO CELÉ STOJÍ
---------------------------------------------------
⛔ Příznak ⛔ **NESMÍ** znamenat pouhé *„nemá udělený souhlas"*. Kdyby ano,
rozsvítil by se každému, kdo si prostě žádnou integraci nikdy nepřipojil —
⇒ dialog by chodil lidem, kterým se ⛔ **nic nesbírá**.

⭐ Znamená proto ⭐ **POZITIVNĚ ZJIŠTĚNÝ STAV**:

    ⭐ „server pro tohohle člověka NĚCO SBÍRÁ (má aspoň jednu AKTIVNÍ
       integraci) a ⛔ nemá k tomu doložený souhlas."

⇒ To je stav, který se ⭐ **dá napravit** (člověk souhlas obnoví) a který
⛔ **nenastane** u nikoho, komu se nic nesbírá.
⭐⭐ *Varovat před stavem, který nenastane, je výcvik varování přehlížet.*
(Táž úvaha jako u ``ConsentService.revoke``, která se ptá jen tehdy, když je
opravdu co vypnout.)

❔ ČTVRTÝ STAV — a ⛔ není to formalita
--------------------------------------
``stav_souhlasu_integraci`` umí od 22. 9. říct i ❔ ``nevime`` (databáze
neodpověděla). ⛔ Kdyby ❔ splynulo s ⛔ „nemá souhlas", vyrobil by **výpadek
databáze** poplach ⛔ *„účty sbírají bez souhlasu"* — tedy obvinění z
porušení souhlasů, které by ve skutečnosti bylo jen o tom, že se dohled
nemohl zeptat. ⭐ Ze všech falešných poplachů zrovna tenhle je nejhorší:
posílá člověka řešit právní problém, který neexistuje.

⚠️ ⛔ NIC TU NEBLOKUJE
---------------------
Celý modul je ⭐ **informace**, ⛔ ne zámek. ⛔ Nevyhazuje výjimky, ⛔ nemění
``is_active``, ⛔ nesahá na sběr. Když se cokoli nepovede, odpověď je
❔ ``None`` — ⛔ nikdy ⛔ ``False`` a ⛔ nikdy nula.
⭐ Alarmová cesta glykémie tím zůstává mimo dosah — ⛔ tenhle soubor ⛔ nemá
jak cokoli vypnout. (Pravidlo zamčené v
``tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py``.)
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.consent_purpose import ConsentPurpose
from services.integrations_disconnect import INTEGRACE
from utils.consent_pro_ulohy import (
    STAV_CHYBI,
    STAV_NEVIME,
    STAV_ODVOLAN,
    STAV_OK,
    stav_souhlasu_integraci,
)
from utils.logging import get_logger

logger = get_logger(__name__)

#: ⭐ Důvody, jak je uvidí **provozovatel** v dohledu. ⛔ Uživateli se
#: ⛔ neukazují — ten má vidět, CO MÁ UDĚLAT, ⛔ ne co se pokazilo.
#: 🗣️ Majitel 16. 9. 2026: *„určitě tam nepsat něco jako, že se nám možná
#: rozbila databáze… Prostě napsat, že je potřeba souhlas obnovit."*
DUVOD_ODVOLAN = "odvolan_ale_sbira"
DUVOD_CHYBI = "chybi_ale_sbira"
DUVOD_NEVIME_SOUHLAS = "stav_souhlasu_nezjisten"
DUVOD_NEVIME_INTEGRACE = "stav_integraci_nezjisten"


@dataclass(frozen=True)
class Verdikt:
    """Odpověď na otázku *„má se tenhle člověk požádat o obnovení souhlasu?"*.

    ⭐ ``potreba`` je ⛔ **tri-state**, ⛔ ne bool:
      * ``True``  — ✅ ano, sbírá se mu bez doloženého souhlasu,
      * ``False`` — ✅ ne (souhlas platí, ⭐ nebo se mu ⛔ nic nesbírá),
      * ``None``  — ❔ **nevíme** (nešlo to zjistit).

    🪤 ``None`` se ⛔ NESMÍ nikde zplošťovat na ``False`` přes ``bool(...)``
    ani přes ``if verdikt.potreba:`` bez rozlišení — přesně tím by ❔ zmizelo.
    """

    potreba: bool | None
    #: ``granted`` / ``revoked`` / ``missing`` / ``nevime``
    stav_souhlasu: str
    #: ⭐ Pro dohled a log. ``None``, když ⛔ není co hlásit.
    duvod: str | None = None


def _sbira_se(pocty: dict[str, int]) -> bool | None:
    """Má člověk aspoň jednu AKTIVNÍ integraci? ❔ ``None`` = nevíme.

    ⚠️ ``pocet_aktivnich_integraci`` vrací ⛔ ``-1`` tam, kde se to nepodařilo
    zjistit. ⭐ Pořadí vyhodnocení je proto ⛔ záměrné:

      1. ⭐ **Jakákoli jistá jednička ⇒ ``True``.** Když víme o jedné aktivní
         integraci, je jedno, že o Oura nevíme — sbírá se, a to stačí.
      2. ⛔ Teprve pak ❔ ``-1`` ⇒ ``None``.
      3. ⭐ Samé nuly ⇒ ``False`` (⛔ a jen tady).

    🪤 Obrácené pořadí by při jednom nečitelném zdroji zahodilo i prokázaný
    sběr ⇒ ❔ místo ✅, tedy slabší tvrzení, než jaké umíme doložit.
    """
    if any(pocet > 0 for pocet in pocty.values()):
        return True
    if any(pocet < 0 for pocet in pocty.values()):
        return None
    # ⚠️ Chybějící klíč (model se nenačetl) je taky ❔, ⛔ ne nula.
    if len(pocty) < len(INTEGRACE):
        return None
    return False


async def potreba_obnovit(db: AsyncSession, user_id: int) -> Verdikt:
    """⭐ Hlavní otázka modulu. ⛔ Nikdy nevyhazuje, ⛔ nikdy nic nemění.

    ⚠️ Volá se z ``ConsentService.get_status`` (tedy z ``GET /consents``,
    které appka čte při každém otevření) ⇒ ⛔ musí být levné: ⭐ dotaz na
    integrace se pouští ⛔ **až když** je souhlas neudělený, ⛔ ne pokaždé.
    ⇒ U člověka s platným souhlasem (⭐ běžný stav) je to ⛔ **nula dotazů
    navíc** proti stavu před 22. 9.
    """
    try:
        stav = await stav_souhlasu_integraci(db, user_id)
    except Exception as e:  # noqa: BLE001 — ⛔ tahle cesta ⛔ nesmí spadnout
        logger.warning(
            "reconsent.stav_nezjisten", user_id=user_id, chyba=type(e).__name__
        )
        return Verdikt(None, STAV_NEVIME, DUVOD_NEVIME_SOUHLAS)

    if stav == STAV_OK:
        return Verdikt(False, stav)
    if stav == STAV_NEVIME:
        # ❔ ⛔ NETVRDÍME nic — ⛔ ani „potřebuje", ⛔ ani „nepotřebuje".
        return Verdikt(None, stav, DUVOD_NEVIME_SOUHLAS)

    try:
        from services.integrations_disconnect import pocet_aktivnich_integraci

        pocty = await pocet_aktivnich_integraci(db, user_id)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "reconsent.integrace_nezjisteny",
            user_id=user_id,
            chyba=type(e).__name__,
        )
        return Verdikt(None, stav, DUVOD_NEVIME_INTEGRACE)

    sbira = _sbira_se(pocty)
    if sbira is None:
        return Verdikt(None, stav, DUVOD_NEVIME_INTEGRACE)
    if not sbira:
        # ⭐ Nic se nesbírá ⇒ ⛔ není co obnovovat a ⛔ není proč otravovat.
        return Verdikt(False, stav)
    return Verdikt(
        True,
        stav,
        DUVOD_ODVOLAN if stav == STAV_ODVOLAN else DUVOD_CHYBI,
    )


async def prehled_pro_dohled(
    db: AsyncSession, active_ids: list[int] | None
) -> dict:
    """📊 ⭐ Kolik AKTIVNÍCH účtů sbírá bez doloženého souhlasu — **pro dohled**.

    ⛔ Ven jdou ⭐ **jen počty** — ⛔ ani jeden identifikátor osoby (sítem
    ``api_client._assert_aggregate_anonymous`` by stejně neprošel).

    ⛔ PROČ TO ⛔ NENÍ ``potreba_obnovit`` V CYKLU: ⭐ tohle je **5 dotazů
    bez ohledu na počet účtů** (1× souhlasy + 1× na každou integraci),
    kdežto cyklus by jich pustil ``5 × N``. ⚠️ Výsledek musí být ⛔ **týž** —
    hlídá to test ``test_obnoveni_souhlasu_2026_09_22.py``.

    ⭐ TVAR ODPOVĚDI (⛔ všechno ❔ ``None``-able, ⛔ nikdy uklidňující nula):
      * ``sbira_bez_souhlasu`` — ✅ kolik účtů **prokazatelně** sbírá bez
        doloženého souhlasu (⇒ na tohle číslo se rozsvítí poplach),
      * ``odvolano`` / ``chybi`` — ⭐ rozpad téhož čísla podle důvodu,
      * ``nevime``  — ❔ u kolika účtů se to ⛔ nepodařilo zjistit.

    ⭐⭐ ``nevime`` je ⛔ **samostatné číslo**, ⛔ ne přičtené k poplachu:
    ⭐ *„nezeptali jsme se" ⛔ není „porušili jsme souhlas".* Vidět ale musí
    být — proto má vlastní řádek na obrazovce.

    ⚠️ Jakákoli chyba ⇒ ❔ ``None`` **napříč**, ⛔ ne částečný výsledek:
    🪤 částečný součet vypadá jako úplný a ⛔ nikdo ho nerozezná.
    """
    prazdno = {
        "sbira_bez_souhlasu": None,
        "odvolano": None,
        "chybi": None,
        "nevime": None,
    }
    if active_ids is None:
        # ❔ Seznam účtů se nepodařilo zjistit ⇒ ⛔ NEZELENAT.
        return prazdno
    if not active_ids:
        # ⭐ Žádný aktivní účet = ⛔ opravdu nikdo (⛔ ne „nevíme").
        return {"sbira_bez_souhlasu": 0, "odvolano": 0, "chybi": 0, "nevime": 0}

    try:
        from models.user_consent import UserConsent

        radky = (
            await db.execute(
                select(UserConsent.user_id, UserConsent.status).where(
                    UserConsent.user_id.in_(active_ids),
                    UserConsent.purpose
                    == ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value,
                )
            )
        ).all()
        stav_podle_uctu: dict[int, str] = {}
        for uid, status in radky:
            stav_podle_uctu[uid] = (
                STAV_OK if status == "granted" else STAV_ODVOLAN
            )

        # ⭐ Kdo má aspoň jednu AKTIVNÍ integraci. ⛔ Jeden dotaz na model,
        # ⛔ ne na uživatele. ⚠️ Seznam zdrojů se bere z ``INTEGRACE`` —
        # ⛔ jediného místa, kde ten výčet smí být.
        sbirajici: set[int] = set()
        nectene_integrace = False
        for integrace in INTEGRACE:
            try:
                model = getattr(
                    __import__(integrace.modul, fromlist=[integrace.trida]),
                    integrace.trida,
                )
                ids = (
                    await db.execute(
                        select(model.user_id).where(
                            model.user_id.in_(active_ids),
                            model.is_active.is_(True),
                        )
                    )
                ).scalars().all()
                sbirajici.update(int(uid) for uid in ids)
            except Exception:  # noqa: BLE001
                # ❔ Jeden nečitelný zdroj ⛔ nezahazuje celý výsledek —
                # ⭐ jen se z něj ⛔ nesmí stát jistota. Kdo je prokazatelně
                # ve ``sbirajici``, tam patří; u ostatních je odpověď ❔.
                nectene_integrace = True

        odvolano = chybi = nevime = 0
        for uid in active_ids:
            stav = stav_podle_uctu.get(uid, STAV_CHYBI)
            if stav == STAV_OK:
                continue
            if uid in sbirajici:
                if stav == STAV_ODVOLAN:
                    odvolano += 1
                else:
                    chybi += 1
            elif nectene_integrace:
                # ❔ ⛔ Netvrdíme „nesbírá" o účtu, u kterého jsme část
                # zdrojů ⛔ nepřečetli.
                nevime += 1
        return {
            "sbira_bez_souhlasu": odvolano + chybi,
            "odvolano": odvolano,
            "chybi": chybi,
            "nevime": nevime,
        }
    except Exception:  # noqa: BLE001 — ❔ nevíme ⇒ ⛔ nezelenat
        logger.warning("reconsent.prehled_selhal")
        return prazdno
