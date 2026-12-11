"""Kontrola souhlasu pro PRAVIDELNÉ ÚLOHY — ⭐ fail-open a nahlas.

🔴 AUD-07/2, dodělávka (15. 9. 2026).

## Proč to ⛔ nejde přes `require_consent`

``utils/consent_gate.require_consent`` je **FastAPI dependency** — spustí se,
když přijde HTTP požadavek. ⛔ Úlohy v ``tasks/`` žádný požadavek nemají.
⭐⭐ *Zámek na dveřích nezavře okno.*

## ⭐⭐ A proč to ⛔ NENÍ fail-closed

Pro uživatele, který má **jen Dexcom**, je serverový sběr JEDINÝM zdrojem
nočních alarmů. Kdyby úloha při chybějícím řádku souhlasu přestala sbírat,
znamenal by **chybějící ŘÁDEK V DATABÁZI** noc bez alarmů — a nikdo by si
toho nemusel všimnout.

⇒ Rozhodnutí majitele (15. 9. 2026): **sbírat dál, ⛔ ale nahlas to hlásit.**

Je to táž doktrína jako všude jinde v projektu:
  ✅ víme OK · ⚠️ víme problém · ❔ **NEVÍME** · ⚪ nenastaveno
a ⭐ *chybějící údaj ⛔ nikdy nesmí vypadat jako v pořádku.*

## ⚠️ Co to ⛔ NEŘEŠÍ

⛔ Tohle **není** vynucení souhlasu. Kdo souhlas **výslovně odvolá**, tomu
se integrace odpojí (``services/integrations_disconnect.py``) a úloha ho
nevybere, protože ``is_active`` je ``False``. Tenhle modul řeší **jiný,
tišší** případ: řádek souhlasu **chybí úplně** — po obnově staré zálohy,
po ručním zásahu v DB, po nepovedené migraci.

⚠️ Právně je to slabší varianta a je to **vědomý kompromis** ve prospěch
bezpečnosti. Zapsáno v ``docs/BACKLOG.md`` jako otázka na právníka.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.consent_purpose import ConsentPurpose
from utils.logging import get_logger

logger = get_logger(__name__)

#: ⭐ Stav pro dohled. ⛔ Ne bool — *„nevíme" a „ne" jsou různé odpovědi.*
STAV_OK = "granted"
STAV_ODVOLAN = "revoked"
STAV_CHYBI = "missing"
#: ❔ 22. 9. 2026 — ČTVRTÝ stav: **nešlo se zeptat** (databáze neodpověděla).
#:
#: 🪤 Do dneška se vracel ``STAV_CHYBI`` a komentář o dva řádky níž přitom
#: říkal pravý opak (*„⛔ NETVRDÍME, že souhlas chybí"*). Pro samotné úlohy
#: to ⛔ nic neměnilo — obě hodnoty končí stejně (sbírej dál, zapiš nahlas) —
#: ⭐ ale ta nepravda se dala **přečíst z logu** a od dneška i **spočítat**:
#: ``services/reconsent_potreba`` na tomhle stavu staví ⭐ počet účtů, které
#: sbírají bez souhlasu. ⇒ Kdyby ⭐ „nezeptali jsme se" spadlo do ⛔ „nemá
#: souhlas", vyrobil by výpadek databáze ⛔ **poplach o porušení souhlasů**.
#:
#: ⭐⭐ *Přesně to je důvod, proč jsou ty stavy tři (teď čtyři) a ⛔ ne bool:
#: „nevíme" ⛔ nesmí splynout ani s „ano", ani s „ne".*
STAV_NEVIME = "nevime"


async def stav_souhlasu_integraci(db: AsyncSession, user_id: int) -> str:
    """Vrátí ``granted`` / ``revoked`` / ``missing`` — ⛔ nikdy nevyhazuje.

    ⚠️ Čte se přímo, ⛔ ne přes ``ConsentService.has_consent`` — ta vrací
    ``bool`` a slila by tím ⛔ **„odvolal" a „nikdy nebyl"** do jedné
    odpovědi. Právě ten rozdíl je tu k něčemu: odvolání už řeší odpojení,
    ⭐ zatímco chybějící řádek je **tichá porucha**, o které nikdo neví.
    """
    try:
        from models.user_consent import UserConsent

        radek = (
            await db.execute(
                select(UserConsent.status).where(
                    UserConsent.user_id == user_id,
                    UserConsent.purpose
                    == ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value,
                )
            )
        ).scalar_one_or_none()
    except Exception as e:  # noqa: BLE001
        # ❔ Nejde se zeptat ⇒ ⛔ NETVRDÍME, že souhlas chybí. Sběr běží dál
        # a stav je „nevíme" — ⭐ stejně jako všude jinde v projektu.
        # ⭐ 22. 9. 2026: ⛔ a od dneška to i **vrací** — do dneška tu stálo
        # ``STAV_CHYBI``, tedy pravý opak toho, co tenhle komentář slibuje.
        logger.warning(
            "consent.task_check_failed",
            user_id=user_id,
            chyba=type(e).__name__,
        )
        return STAV_NEVIME

    if radek is None:
        return STAV_CHYBI
    return STAV_OK if radek == "granted" else STAV_ODVOLAN


#: ⭐ Společná první věta — ⛔ platí pro všechny stavy stejně.
_PROC_SE_NIC_NEVYPLO = (
    # ⚠️ „záměrně", ⛔ ne „zámerně" — překlep z původní verze (15. 9.).
    "Sběr POKRAČUJE záměrně: zastavit ho by u uživatele jen s Dexcomem "
    "znamenalo noc bez našich doplňkových alarmů. "
)
_POZNAMKA_OBECNA = _PROC_SE_NIC_NEVYPLO + (
    "Souhlas third_party_integrations není doložený — je třeba to dořešit."
)
#: ⭐ Stav → co se o něm smí tvrdit. ⛔ Jedna věta pro čtyři různé situace
#: je táž chyba, kterou 10. 9. 2026 dostaly poplachy o zálohách v dohledu.
_POZNAMKA: dict[str, str] = {
    STAV_ODVOLAN: _PROC_SE_NIC_NEVYPLO + (
        "Uživatel souhlas ODVOLAL a integrace přesto zůstaly aktivní — "
        "je třeba ho požádat o obnovení souhlasu."
    ),
    STAV_CHYBI: _PROC_SE_NIC_NEVYPLO + (
        "Řádek souhlasu CHYBÍ ÚPLNĚ (obnova staré zálohy, ruční zásah "
        "v databázi, nepovedená migrace) — je třeba požádat o obnovení."
    ),
    # ❔ ⛔ Tady se ⛔ NETVRDÍ, že souhlas chybí — netvrdí se vůbec nic o něm.
    STAV_NEVIME: (
        "Stav souhlasu se NEPODAŘILO ZJISTIT (databáze neodpověděla). "
        "Sběr běží dál a o souhlasu se tím ⛔ netvrdí NIC — ⭐ tohle je "
        "porucha POZOROVATELE, ⛔ ne doložené porušení souhlasu."
    ),
}


async def zkontroluj_a_nahlas(
    db: AsyncSession,
    user_id: int,
    uloha: str,
) -> bool:
    """⭐ VŽDY vrací ``True`` (= sbírej), ⛔ ale stav zapíše.

    🪤 Ta návratová hodnota vypadá zbytečně — ⭐ schválně tam je. Až
    padne rozhodnutí sbírat přestat, mění se **jedno místo** a volající
    kód je na to už připravený. ⛔ Kdyby funkce vracela ``None``, musel
    by se ten den přepisovat každý volající.

    ⚠️ ⛔ NIKDY z téhle funkce neudělej fail-closed bez rozhodnutí
    majitele — u člověka jen s Dexcomem je to noc bez alarmů.
    """
    stav = await stav_souhlasu_integraci(db, user_id)
    if stav == STAV_OK:
        return True

    # ⭐ Hlasitě, ⛔ ne debug. Tenhle řádek je jediné, co o tom stavu řekne.
    logger.warning(
        "consent.task_missing_consent",
        user_id=user_id,
        uloha=uloha,
        stav=stav,
        # ⭐ Věta je v logu celá schválně — kdo ji uvidí v dohledu, ⛔ nemusí
        # znát tenhle soubor, aby pochopil, co se děje a proč se nic nevyplo.
        # ⚠️ 22. 9. 2026: věta se řídí STAVEM. Do dneška tu byla jedna pro
        # všechny a u ❔ „nešlo se zeptat" tvrdila, že souhlas chybí — ⛔ což
        # je jiná (a horší) zpráva, než jakou umíme doložit.
        poznamka=_POZNAMKA.get(stav, _POZNAMKA_OBECNA),
        zaznamenano_v=datetime.now(timezone.utc).isoformat(),
    )
    return True
