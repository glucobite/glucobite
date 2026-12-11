"""⚖️ Je pro tohohle člověka tenhle účel ZASTAVENÝ po lhůtě? — varianta C3.

═══════════════════════════════════════════════════════════════════════════
⭐ CO TENHLE MODUL DĚLÁ (a co ⛔ nedělá)
═══════════════════════════════════════════════════════════════════════════

Odpovídá na **jednu** otázku: *„uplynula tomuhle uživateli lhůta na potvrzení
nového znění a smí se mu kvůli tomu tenhle účel zastavit?"*

⛔ **Nerozhoduje**, co se zastavit smí — to je jmenný seznam
``services/reconsent_policy.py``. Tenhle modul se ho jen **ptá**.
⛔ **Nic nezastavuje sám** — jen vrací verdikt. Zastavení dělá ten, kdo se
ptá (``ConsentService.has_consent``, ``consent_data_gate``).

═══════════════════════════════════════════════════════════════════════════
🔴🔴 TŘI ZÁMKY NAD SEBOU — a každý má svůj důvod
═══════════════════════════════════════════════════════════════════════════

1. ⏸️ ``settings.reconsent_zastavit_po_lhute`` musí být ``True``.
   ⭐ Default ``False`` ⇒ **nasazení tohohle kódu chování ⛔ nezmění.**
   ⚠️ A ⭐ **hned na prvním řádku, PŘED jakýmkoli dotykem databáze** —
   ``has_consent`` je na horké cestě (telemetrie, ingest) a ⛔ nesmí kvůli
   vypnuté funkci zpomalit ani o jeden dotaz.

2. ⏱️ ``settings.reconsent_lhuta_dnu`` musí být číslo.
   ❔ ``None`` = *lhůta není stanovená* ⇒ ⛔ **nedá se říct „po lhůtě"**.
   ⭐⭐ *Nevím ⛔ není nula a ⛔ není „ano".*

3. 📋 Účel musí být v ``ZASTAVITELNE_PO_LHUTE``.
   🔴 Tím jsou ``care_analytics`` a ``third_party_integrations`` vyloučené
   **jmenovitě** — jejich zastavení by ⛔ umlčelo noční hypo alarmy.

═══════════════════════════════════════════════════════════════════════════
⭐ FAIL-OPEN, ⛔ NE FAIL-CLOSED — a je to schválně
═══════════════════════════════════════════════════════════════════════════

Když se cokoli nepovede zjistit (rozbitá DB, chybějící katalog, výjimka),
vrací se ⭐ **„NENÍ zastavený"**.

🪤 Zní to jako díra, ⛔ ale opak je horší: fail-closed by znamenal, že
**porucha databáze zastaví lidem zpracování** — tedy že technický výpadek
vyrobí právní účinek, který ⛔ nikdo nezamýšlel. ⇒ *Trestat se má odmítnutí,
⛔ ne porucha serveru* — táž úvaha, kvůli které se netrestá mlčení.

⚠️ Pozor na rozdíl oproti ``utils/diagnostics_consent`` (ten je fail-closed):
tam se rozhoduje *„smím data sbírat?"* a nevím ⇒ nesbírat. Tady se
rozhoduje *„mám ODEBRAT něco, co člověk už jednou povolil?"* a nevím ⇒
⛔ neodebírat. ⭐ Obě pravidla míří stejným směrem: **ve prospěch uživatele.**

═══════════════════════════════════════════════════════════════════════════
⏱️ ODKDY BĚŽÍ LHŮTA
═══════════════════════════════════════════════════════════════════════════

Od ``consent_versions.created_at`` **aktivní verze s nejvyšším číslem** pro
daný účel — tedy od chvíle, kdy nové znění vzniklo v databázi (seed).
⭐ Stejný zdroj, jaký používá dohled (``_reconsent_stav``), ⛔ aby si dvě
místa neodpovídala jinak. ⭐⭐ *Dva seznamy téhož se vždycky rozejdou.*

⚠️ Práh je **ostře větší** (``dnu > lhuta``), stejně jako v dohledu:
desátý den ještě ⛔ není „po lhůtě".
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.consent_version import ConsentVersion
from models.user_consent import UserConsent
from services import reconsent_policy
from utils.logging import get_logger

logger = get_logger(__name__)

#: ⭐ Stav ``granted`` — ⛔ nepsat natvrdo jinde.
_GRANTED = "granted"


@dataclass(frozen=True)
class StavZastaveni:
    """Verdikt o JEDNOM účelu pro JEDNOHO člověka. ⭐ Vždycky nese důvod."""

    zastaveno: bool
    #: Proč — lidsky, ⛔ ne kód. ``None`` když ⛔ není zastaveno.
    duvod: str | None = None
    #: ❔ ``None`` když se to nepočítalo. ⛔ Ne 0 — nula je výsledek.
    dnu_po_lhute: int | None = None


#: ⭐ Verdikt „nic se nezastavuje", ⛔ bez důvodu. Sdílená instance —
#: vrací se z drtivé většiny volání (vypnutý přepínač).
NEZASTAVENO = StavZastaveni(False)


def _vypnuto() -> bool:
    """⏸️ Je celá varianta C vypnutá? ⭐ Bez jediného dotazu do DB."""
    return not settings.reconsent_zastavit_po_lhute


async def je_zastaveny(
    db: AsyncSession, user_id: int, purpose: str
) -> StavZastaveni:
    """⭐ Hlavní otázka. ⛔ Fail-open: cokoli nejasného ⇒ ⛔ nezastaveno."""
    if _vypnuto():
        return NEZASTAVENO
    if not reconsent_policy.smi_se_zastavit(purpose):
        # 🔴 Sem patří `care_analytics` a `third_party_integrations`.
        # ⛔ Jejich zastavení by umlčelo alarmy — viz `reconsent_policy`.
        return NEZASTAVENO
    lhuta = settings.reconsent_lhuta_dnu
    if lhuta is None:
        # ❔ Lhůta není stanovená ⇒ ⛔ nelze říct „po lhůtě".
        return NEZASTAVENO

    try:
        vsechny = await _zastavene_bez_kontroly_prepinace(db, user_id, (purpose,))
    except Exception:  # noqa: BLE001 — ⭐ fail-open, viz docstring modulu
        logger.warning(
            "reconsent.zastaveni_nelze_zjistit",
            purpose=purpose,
            dusledek="nezastavuji",
        )
        return NEZASTAVENO
    return vsechny.get(purpose, NEZASTAVENO)


async def zastavene_ucely(
    db: AsyncSession, user_id: int
) -> dict[str, StavZastaveni]:
    """Všechny zastavené účely uživatele — ⭐ jedním dotazem, pro appku.

    ⛔ Vrací ⛔ JEN ty zastavené. Prázdný slovník = ⭐ nic se nezastavuje
    (⛔ ne „nevíme" — to by byla výjimka, a ta se tady polyká do prázdna).
    """
    if _vypnuto() or settings.reconsent_lhuta_dnu is None:
        return {}
    try:
        return await _zastavene_bez_kontroly_prepinace(
            db, user_id, tuple(reconsent_policy.ZASTAVITELNE_PO_LHUTE)
        )
    except Exception:  # noqa: BLE001 — ⭐ fail-open
        logger.warning("reconsent.prehled_zastavenych_selhal", dusledek="prazdno")
        return {}


@dataclass(frozen=True)
class LhutaPrehled:
    """⏱️ Co se má člověku říct o lhůtě — ⭐ a jen když je to PRAVDA.

    ═══════════════════════════════════════════════════════════════════════
    🔴🔴 NEJDŮLEŽITĚJŠÍ PRAVIDLO TÉHLE TŘÍDY
    ═══════════════════════════════════════════════════════════════════════

    ⛔ **Nesmíme hrozit něčím, co neuděláme.** Dokud je
    ``reconsent_zastavit_po_lhute`` vypnuté, se po lhůtě ⛔ **nestane nic**
    ⇒ věta *„za 6 dní vám zastavíme…"* by byla **lež**, jen obráceným
    směrem než ta o seznamu odkazů. ⭐⭐ *Věta, kterou kód neumí splnit, je
    lež — i když je to hrozba.*

    ⇒ Při vypnutém přepínači je tenhle přehled ⭐ **inertní**:
    ``zapnuto=False``, ⛔ žádná čísla, ⛔ žádné seznamy. Appka pak ukáže
    prosté *„je tu nové znění, potvrďte ho"* — přesně jako dosud.

    ⭐ A naopak: když se ZAPNE, appka se to dozví **ze serveru** a ⛔ nemusí
    (a ⛔ nesmí) mít lhůtu natvrdo. *Číslo, které někde žije podruhé, se
    dřív nebo později rozejde.*
    """

    #: Je varianta C vůbec zapnutá? ⛔ Když ne, zbytek je prázdný.
    zapnuto: bool
    #: ❔ ``None`` = lhůta není stanovená (⛔ ne 0).
    lhuta_dnu: int | None = None
    #: Účely, které se po lhůtě zastaví — ⭐ jmenovitě, ze seznamu.
    zastavitelne: tuple[str, ...] = ()
    #: Účely, které se ⛔ NIKDY nezastaví (alarmová cesta).
    nikdy: tuple[str, ...] = ()
    #: Účel → kolik dní **zbývá**. ⭐ `0` = dnes je poslední den.
    #: ⛔ Účel, který ⛔ nečeká na potvrzení, tu ⛔ není vůbec.
    zbyva_dnu: dict[str, int] | None = None


#: ⭐ Inertní přehled — vrací se vždy, když je varianta C vypnutá.
LHUTA_NEAKTIVNI = LhutaPrehled(zapnuto=False)


async def lhuta_prehled(db: AsyncSession, user_id: int) -> LhutaPrehled:
    """⏱️ Kolik komu zbývá — ⭐ pro dialog a pro notifikace.

    ⛔ Fail-open: cokoli nejasného ⇒ ``LHUTA_NEAKTIVNI``. ⭐ Raději
    ⛔ nestrašit, než strašit nad rozbitým dotazem.
    """
    if _vypnuto():
        return LHUTA_NEAKTIVNI
    lhuta = settings.reconsent_lhuta_dnu
    if lhuta is None:
        # ❔ Lhůta není stanovená ⇒ ⛔ není o čem mluvit.
        return LHUTA_NEAKTIVNI
    try:
        zbyva = await _zbyva_dnu(db, user_id)
    except Exception:  # noqa: BLE001 — ⭐ fail-open, viz docstring
        logger.warning("reconsent.lhuta_nelze_spocitat", dusledek="mlcim")
        return LHUTA_NEAKTIVNI
    return LhutaPrehled(
        zapnuto=True,
        lhuta_dnu=lhuta,
        zastavitelne=tuple(sorted(reconsent_policy.ZASTAVITELNE_PO_LHUTE)),
        nikdy=tuple(sorted(reconsent_policy.NIKDY_NEZASTAVOVAT)),
        zbyva_dnu=zbyva,
    )


async def _zbyva_dnu(db: AsyncSession, user_id: int) -> dict[str, int]:
    """Účel → kolik dní zbývá do zastavení. ⭐ Nikdy záporné — `0` je dno.

    ⚠️ Počítá se ze **stejného zdroje** jako zastavení samo
    (``consent_versions.created_at`` aktivní verze) a **stejným prahem**
    (ostře větší). ⭐⭐ *Měř tam, kam budeš zapisovat* — jinak by odpočet
    říkal „zbývá 1 den" ve chvíli, kdy už je zastaveno.
    """
    lhuta = settings.reconsent_lhuta_dnu
    if lhuta is None:
        return {}
    zastavitelne = tuple(reconsent_policy.ZASTAVITELNE_PO_LHUTE)

    verze_rows = (
        await db.execute(
            select(
                ConsentVersion.purpose,
                ConsentVersion.version,
                ConsentVersion.created_at,
            ).where(
                ConsentVersion.is_active.is_(True),
                ConsentVersion.purpose.in_(zastavitelne),
            )
        )
    ).all()
    nejvyssi: dict[str, tuple[int, datetime | None]] = {}
    for p, v, kdy in verze_rows:
        iv = int(v)
        if p not in nejvyssi or iv > nejvyssi[p][0]:
            nejvyssi[p] = (iv, kdy)
    if not nejvyssi:
        return {}

    souhlasy = (
        await db.execute(
            select(
                UserConsent.purpose,
                UserConsent.status,
                UserConsent.consent_version,
            )
            .where(
                UserConsent.user_id == user_id,
                UserConsent.purpose.in_(tuple(nejvyssi)),
            )
            .order_by(UserConsent.id.asc())
        )
    ).all()
    posledni: dict[str, tuple[str, int | None]] = {}
    for p, st, v in souhlasy:
        posledni[p] = (st, v)

    ted = datetime.now(timezone.utc)
    out: dict[str, int] = {}
    for purpose, (aktivni_v, vznikla) in nejvyssi.items():
        zaznam = posledni.get(purpose)
        if zaznam is None:
            continue  # ⛔ Souhlas nikdy nebyl ⇒ ⛔ není co odpočítávat.
        stav, granted_v = zaznam
        if stav != _GRANTED:
            continue  # ⛔ Odvolaný souhlas ⛔ nečeká na potvrzení.
        if granted_v is not None and granted_v >= aktivni_v:
            continue  # ⭐ Potvrzeno na aktuální znění.
        if vznikla is None:
            continue  # ❔ Nevíme, odkdy lhůta běží ⇒ ⛔ neodpočítáváme.
        vznikla_utc = vznikla if vznikla.tzinfo else vznikla.replace(
            tzinfo=timezone.utc
        )
        dnu = int((ted - vznikla_utc).total_seconds() // 86400)
        out[purpose] = max(0, lhuta - dnu)
    return out


async def _zastavene_bez_kontroly_prepinace(
    db: AsyncSession, user_id: int, ucely: tuple[str, ...]
) -> dict[str, StavZastaveni]:
    """⭐ Jádro výpočtu. ⚠️ ⛔ Nekontroluje přepínač — to dělají volající výš.

    🪤 Schválně oddělené: kdyby kontrola přepínače byla tady, dala by se
    omylem obejít novým volajícím. ⇒ Vstupní body jsou ⭐ jen dva a oba
    se ptají ``_vypnuto()`` jako **první řádek**.
    """
    lhuta = settings.reconsent_lhuta_dnu
    if lhuta is None:  # pragma: no cover — volající to ověřil
        return {}
    zastavitelne = tuple(u for u in ucely if reconsent_policy.smi_se_zastavit(u))
    if not zastavitelne:
        return {}

    # ⭐ Aktivní verze + KDY vznikla — stejný zdroj jako dohled.
    verze_rows = (
        await db.execute(
            select(
                ConsentVersion.purpose,
                func.max(ConsentVersion.version),
            )
            .where(
                ConsentVersion.is_active.is_(True),
                ConsentVersion.purpose.in_(zastavitelne),
            )
            .group_by(ConsentVersion.purpose)
        )
    ).all()
    nejvyssi = {p: int(v) for p, v in verze_rows if v is not None}
    if not nejvyssi:
        return {}

    vznik_rows = (
        await db.execute(
            select(
                ConsentVersion.purpose,
                ConsentVersion.version,
                ConsentVersion.created_at,
            ).where(
                ConsentVersion.is_active.is_(True),
                ConsentVersion.purpose.in_(tuple(nejvyssi)),
            )
        )
    ).all()
    vznikla_kdy: dict[str, datetime] = {}
    for p, v, kdy in vznik_rows:
        if nejvyssi.get(p) == int(v) and kdy is not None:
            vznikla_kdy[p] = kdy

    souhlasy = (
        await db.execute(
            select(
                UserConsent.purpose,
                UserConsent.status,
                UserConsent.consent_version,
            )
            .where(
                UserConsent.user_id == user_id,
                UserConsent.purpose.in_(tuple(nejvyssi)),
            )
            # 🪤 (user_id, purpose) ⛔ NENÍ unikátní — `ConsentRepository.get`
            # bere poslední řádek podle `id`. ⭐ Tady musí platit totéž,
            # jinak by se dvě místa rozešla nad týmiž daty.
            .order_by(UserConsent.id.asc())
        )
    ).all()
    posledni: dict[str, tuple[str, int | None]] = {}
    for p, st, v in souhlasy:
        posledni[p] = (st, v)

    ted = datetime.now(timezone.utc)
    out: dict[str, StavZastaveni] = {}
    for purpose, aktivni_v in nejvyssi.items():
        zaznam = posledni.get(purpose)
        if zaznam is None:
            # ⛔ Souhlas nikdy nebyl ⇒ ⛔ NENÍ co „zastavovat". Chybějící
            # souhlas řeší běžná brána, ⛔ ne lhůta.
            continue
        stav, granted_v = zaznam
        if stav != _GRANTED:
            continue  # ⛔ Odvolaný souhlas ⛔ není „po lhůtě".
        if granted_v is not None and granted_v >= aktivni_v:
            continue  # ⭐ Potvrzeno na aktuální znění.
        vznikla = vznikla_kdy.get(purpose)
        if vznikla is None:
            # ❔ Nevíme, odkdy lhůta běží ⇒ ⛔ nezastavovat.
            continue
        vznikla_utc = vznikla if vznikla.tzinfo else vznikla.replace(
            tzinfo=timezone.utc
        )
        dnu = int((ted - vznikla_utc).total_seconds() // 86400)
        if dnu <= lhuta:
            continue  # ⚠️ Ostře větší, stejně jako dohled.
        out[purpose] = StavZastaveni(
            zastaveno=True,
            duvod=(
                f"Nové znění souhlasu čeká na potvrzení už {dnu} dní "
                f"(lhůta je {lhuta})."
            ),
            dnu_po_lhute=dnu - lhuta,
        )
    return out


# EOF buffer for OneDrive integrity.
# ..............................................
