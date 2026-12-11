"""E2 (2026-08-26): trvalé úložiště CSRF `state` pro OAuth2 přesměrování.

Nahrazuje dict v paměti procesu (``routers/oura.py::_pending_states``), který
se při restartu backendu uprostřed přihlašování vyprázdnil → callback z Oury
selhal hláškou „odkaz je neplatný nebo vypršel" a uživatel nevěděl proč.
Stejný problém nastával při víc workerech i bez restartu (``/login-url``
obsloužil jiný proces než ``/callback``).

⛔ BEZPEČNOSTNÍ INVARIANTY — nesmí se ztratit při žádné úpravě:

1. **Nepodvrhnutelnost.** `state` je 32 bajtů z ``secrets.token_urlsafe`` (~256
   bitů entropie). Přijmout jde JEN hodnota, kterou jsme sami vydali — v DB
   pro ni musí existovat řádek.
2. **Jednorázovost.** Konzumace je ``DELETE ... RETURNING`` v jednom příkazu,
   takže je atomická i při dvou souběžných callbacích: druhý nedostane řádek.
3. **Expirace.** ``expires_at`` se kontroluje AŽ PO smazání řádku → prošlý
   `state` nejde uplatnit ani na druhý pokus a rovnou zmizí.
4. **V DB jen hash.** Ukládá se SHA-256 hex, ne plaintext: `state` prochází
   Ourou, URL řádkem prohlížeče a přístupovými logy, takže z obsahu databáze
   nesmí jít rozdělaný flow unést.
5. **Oddělení integrací.** ``provider`` je součástí podmínky — `state` vydaný
   pro Ouru nejde uplatnit u jiné (budoucí) integrace.
6. **Fail-closed při ověřování.** Cokoli neznámého, prázdného, prošlého nebo
   z jiného providera → ``None`` (= callback odmítnut). Neexistuje větev,
   která by při chybě „raději pustila dál".

Fail-safe naopak platí jen pro DOSTUPNOST při ZAKLÁDÁNÍ (viz volající
``routers/oura.py``): když DB vrstva selže (typicky ještě neproběhlá migrace
0074), spadne se na původní in-memory mapu. To je přesně dosavadní chování —
tedy nikdy ne slabší než dnes.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from models.oauth_state import OAuthState
from utils.logging import get_logger

logger = get_logger(__name__)

# Kolik má `state` platit. 10 minut = dost na projití souhlasové stránky Oury,
# málo na to, aby zapomenutá záložka zůstala použitelná.
DEFAULT_TTL = timedelta(minutes=10)

# Kratší hodnota nemůže z ``secrets.token_urlsafe(32)`` vzniknout; chrání před
# tím, aby se do SQL vůbec dostal prázdný / triviální vstup z query stringu.
_MIN_STATE_LEN = 32


def hash_state(state: str) -> str:
    """SHA-256 hex `state`. Bez soli — vstup je 256bitové náhodné číslo,
    takže slovníkový/duhový útok nedává smysl a deterministický hash je
    potřeba pro indexovaný lookup."""
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


async def create_state(
    db: AsyncSession, user_id: int, provider: str,
    ttl: timedelta = DEFAULT_TTL,
) -> str:
    """Vydej nový `state` a ulož jeho hash. Vrací PLAINTEXT pro redirect URL.

    Při té příležitosti uklidí prošlé řádky (levné, jde po indexu
    ``ix_oauth_states_expires_at``) — tabulka tak nemá jak růst.
    Výjimku NEPOLYKÁ: volající se musí vědomě rozhodnout, co s ní (viz
    in-memory fallback v ``routers/oura.py``).
    """
    now = datetime.now(timezone.utc)
    await db.execute(delete(OAuthState).where(OAuthState.expires_at < now))

    state = secrets.token_urlsafe(32)
    db.add(OAuthState(
        state_hash=hash_state(state),
        provider=provider,
        user_id=user_id,
        expires_at=now + ttl,
    ))
    await db.commit()
    return state


async def consume_state(
    db: AsyncSession, state: str, provider: str,
) -> int | None:
    """Ověř + JEDNORÁZOVĚ spotřebuj `state`. Vrací ``user_id``, nebo ``None``.

    ``None`` = neznámý, prázdný, cizí (jiný provider) nebo prošlý `state`
    → volající MUSÍ callback odmítnout. Řádek je smazaný v obou případech.
    """
    if not state or len(state) < _MIN_STATE_LEN:
        return None

    row = (await db.execute(
        delete(OAuthState)
        .where(
            OAuthState.state_hash == hash_state(state),
            OAuthState.provider == provider,
        )
        .returning(OAuthState.user_id, OAuthState.expires_at)
    )).first()
    await db.commit()

    if row is None:
        return None

    user_id, expires_at = row
    if expires_at is None:
        return None
    if expires_at.tzinfo is None:  # pojistka pro naivní hodnotu z DB
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        logger.warning("oauth.state_expired", provider=provider)
        return None
    return user_id
