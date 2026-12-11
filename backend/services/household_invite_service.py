"""⭐ VV-R1 B (28. 10. 2026) — pozvánky „člen domácnosti" a první účet = správce.

Majitel 28. 10. 2026 doslova: *„ohledne registrace a domacnosti -> prosim B -> jednoznacne“*.
Zadání 27. 10. 2026: *„mela by tam byt normalne registrace nebo nejaka rozumna tvorba
uzivatelu a podobne... aby si kazdy mohl pridat sam sebe a pka i pripadne dalsi cleny
"domacnosti"“*.

Varianta B:
  * první účet na PRÁZDNÉM serveru (tabulka ``users`` bez řádku) = správce, bez kódu
    (:func:`server_je_prazdny_pod_zamkem` — souběh dvou prvních registrací hlídá
    transakční zámek PostgreSQL),
  * správce vydá jednorázovou pozvánku (7 dní, lze zrušit), pozvaný si založí
    vlastní účet; cizí člověk bez pozvánky se nezaregistruje.

Kód se ukládá jen jako otisk (``utils.security.hash_token`` — SHA-256 + pepper,
jako reset hesla); plaintext se vrátí správci JEDNOU. ⛔ Kód se nikde neloguje.
Návrh: ``docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md``.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from models.household_invite import HouseholdInvite
from models.user import User
from utils.security import hash_token

#: Platnost pozvánky (zadání majitele: 7 dní).
PLATNOST_DNI = 7
#: Strop aktivních (nepoužitých, nezrušených, neprošlých) pozvánek na správce.
MAX_AKTIVNICH_NA_SPRAVCE = 20
#: Abeceda kódu bez zaměnitelných znaků (0/O, 1/I/L) — 31 znaků.
ABECEDA = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
DELKA_KODU = 16  # ⇒ 16 × log2(31) ≈ 79 bitů náhody
#: Klíč transakčního zámku „první účet" (libovolná stálá 64bit hodnota).
ZAMEK_PRVNI_UCET = 0x6C75_6B61_7331_0001

STAV_AKTIVNI = "active"
STAV_POUZITA = "used"
STAV_PROSLA = "expired"
STAV_ZRUSENA = "revoked"


def normalizuj_kod(kod: str) -> str:
    """Velká písmena, bez mezer a pomlček (uživatel kód opisuje z telefonu)."""
    return "".join(ch for ch in (kod or "").upper() if ch.isalnum())


def otisk_kodu(kod: str) -> str:
    return hash_token(normalizuj_kod(kod))


def vygeneruj_kod() -> str:
    """``XXXX-XXXX-XXXX-XXXX`` z :data:`ABECEDA` (kryptograficky náhodně)."""
    znaky = "".join(secrets.choice(ABECEDA) for _ in range(DELKA_KODU))
    return "-".join(znaky[i:i + 4] for i in range(0, DELKA_KODU, 4))


def odkaz_pozvanky(kod: str, public_base_url: str = "") -> str:
    """Deep link pro appku (⏳ mobil). Server jen když je ``PUBLIC_BASE_URL``."""
    odkaz = f"glucobite://register?invite_code={quote(kod)}"
    base = (public_base_url or "").strip().rstrip("/")
    if base:
        odkaz += f"&server={quote(base, safe='')}"
    return odkaz


def _ted() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def stav_pozvanky(row: HouseholdInvite, ted: Optional[datetime] = None) -> str:
    ted = ted or _ted()
    # ⭐ R2-5 (29. 10. 2026): po smazání účtu člena je ``used_by_user_id``
    # vynulované, ``used_at`` zůstává ⇒ pozvánka je dál „použitá" (⛔ nesmí
    # znovu ožít a založit další účet).
    if row.used_by_user_id is not None or row.used_at is not None:
        return STAV_POUZITA
    if row.revoked_at is not None:
        return STAV_ZRUSENA
    if _aware(row.expires_at) <= ted:
        return STAV_PROSLA
    return STAV_AKTIVNI


async def pocet_aktivnich(db: AsyncSession, spravce_id: int) -> int:
    ted = _ted()
    return int((await db.execute(
        select(func.count()).select_from(HouseholdInvite).where(
            HouseholdInvite.created_by == spravce_id,
            HouseholdInvite.used_by_user_id.is_(None),
            HouseholdInvite.used_at.is_(None),  # ⭐ R2-5
            HouseholdInvite.revoked_at.is_(None),
            HouseholdInvite.expires_at > ted,
        )
    )).scalar_one())


async def vytvor_pozvanku(
    db: AsyncSession, *, spravce_id: int, note: Optional[str] = None
) -> tuple[HouseholdInvite, str]:
    """Vrací (řádek, PLAINTEXT kód). ⛔ Necommituje (commit dělá volající)."""
    kod = vygeneruj_kod()
    row = HouseholdInvite(
        code_hash=otisk_kodu(kod),
        note=(note or "").strip() or None,
        created_by=spravce_id,
        expires_at=_ted() + timedelta(days=PLATNOST_DNI),
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row, kod


async def seznam(db: AsyncSession) -> list[HouseholdInvite]:
    """Všechny pozvánky domácnosti (server = jedna domácnost; vidí je každý správce)."""
    return list((await db.execute(
        select(HouseholdInvite).order_by(HouseholdInvite.created_at.desc(),
                                         HouseholdInvite.id.desc())
    )).scalars().all())


async def najdi_pouzitelnou(db: AsyncSession, kod: str) -> Optional[HouseholdInvite]:
    """POUŽITELNÁ pozvánka pro kód, zamčená ``FOR UPDATE`` (jeden kód = jeden účet
    i při souběhu), jinak ``None``. Použitelná = existuje, nepoužitá, nezrušená,
    neprošlá a její autor dál existuje, je aktivní a je správce."""
    if not normalizuj_kod(kod):
        return None
    row = (await db.execute(
        select(HouseholdInvite)
        .where(HouseholdInvite.code_hash == otisk_kodu(kod))
        .with_for_update()
    )).scalar_one_or_none()
    if row is None or stav_pozvanky(row) != STAV_AKTIVNI:
        return None
    if row.created_by is None:
        return None
    autor = await db.get(User, row.created_by)
    if autor is None or not autor.is_active or not autor.is_admin:
        return None
    return row


async def spotrebuj(db: AsyncSession, row: HouseholdInvite, user_id: int) -> None:
    """Jednorázová spotřeba — v TÉŽE transakci jako vytvoření účtu (commit volající)."""
    row.used_by_user_id = user_id
    row.used_at = _ted()
    await db.flush()


async def server_je_prazdny_pod_zamkem(db: AsyncSession) -> bool:
    """Je tabulka ``users`` úplně prázdná? (⭐ první účet = správce)

    Rychlá kontrola bez zámku (běžný server ⇒ hned ``False``, nic se nezamyká);
    při prázdné tabulce se vezme transakční zámek PostgreSQL a zkontroluje znovu
    — dvě souběžné „první" registrace tak nevytvoří dva správce (druhá čeká na
    commit první a pak už prázdnou tabulku nevidí). Zámek se uvolní commitem.
    """
    if await _nejaky_uzivatel(db):
        return False
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": ZAMEK_PRVNI_UCET})
    return not await _nejaky_uzivatel(db)


async def _nejaky_uzivatel(db: AsyncSession) -> bool:
    return (await db.execute(select(User.id).limit(1))).first() is not None


async def anonymizuj_po_vymazu_uctu(db: AsyncSession, uid: int) -> dict[str, int]:
    """⭐ R2-5 (29. 10. 2026): pozvánky domácnosti při smazání účtu ``uid``.

    Tabulka nemá ``user_id`` (⛔ v ``OWNED_TABLES``), ale nese volné reference
    na účet a volnou poznámku správce (často jméno pozvaného) ⇒ bez tohohle by
    po výmazu účtu zůstala. Řádky se ⛔ NEMAŽOU — seznam pozvánek správce dál
    pravdivě ukáže „použitá" / „zrušená" (DK11, nic nezmizí potichu):

    * použil-li ji ``uid`` (člen): ``used_by_user_id`` a ``note`` → NULL,
      ``used_at`` zůstává (pozvánka je dál použitá, ⛔ znovu nepoužitelná);
    * vydal-li ji ``uid`` (správce): dosud aktivní se ZRUŠÍ (``revoked_at``),
      u všech jeho ``created_by`` a ``note`` → NULL;
    * zrušil-li ji ``uid``: ``revoked_by`` → NULL.

    ⛔ Necommituje — běží v transakci ``hard_delete`` (atomicky s výmazem).
    Vrací počty dotčených řádků (pro log, ⛔ obsah).
    """
    ted = _ted()
    hi = HouseholdInvite
    pouzite = await db.execute(
        update(hi).where(hi.used_by_user_id == uid)
        .values(used_by_user_id=None, note=None, used_at=func.coalesce(hi.used_at, ted))
        .execution_options(synchronize_session=False)
    )
    zrusene_aktivni = await db.execute(
        update(hi).where(
            hi.created_by == uid,
            hi.used_by_user_id.is_(None),
            hi.used_at.is_(None),
            hi.revoked_at.is_(None),
        )
        .values(revoked_at=ted)
        .execution_options(synchronize_session=False)
    )
    vydane = await db.execute(
        update(hi).where(hi.created_by == uid)
        .values(created_by=None, note=None)
        .execution_options(synchronize_session=False)
    )
    zrusil = await db.execute(
        update(hi).where(hi.revoked_by == uid)
        .values(revoked_by=None)
        .execution_options(synchronize_session=False)
    )
    return {
        "pouzite_clenem": int(pouzite.rowcount or 0),
        "zrusene_aktivni": int(zrusene_aktivni.rowcount or 0),
        "vydane_spravcem": int(vydane.rowcount or 0),
        "zrusene_spravcem": int(zrusil.rowcount or 0),
    }
