from datetime import date, datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

PRAGUE_TZ = ZoneInfo("Europe/Prague")


def now_utc() -> datetime:
    """Current time as timezone-aware UTC. Use instead of datetime.utcnow() (deprecated)."""
    return datetime.now(timezone.utc)


def safe_zoneinfo(tz_name, default: Optional[ZoneInfo] = None) -> ZoneInfo:
    """P-04 (2026-07): IANA název → ZoneInfo s bezpečným fallbackem.

    None / prázdný / nevalidní název NIKDY nevyhodí výjimku — vrátí `default`
    (a když default není zadán, PRAGUE_TZ). Použití: user_profiles.timezone je
    nullable text z mobilu; report/statistiky/alerty se kvůli špatné hodnotě
    nesmí položit, jen spadnout na kanonickou zónu appky (Europe/Prague).
    ZoneInfo = DST-safe (žádné fixní offsety)."""
    if tz_name:
        try:
            return ZoneInfo(str(tz_name).strip())
        except Exception:
            pass  # nevalidní/neznámý IANA název → fallback níže
    return default if default is not None else PRAGUE_TZ


async def resolve_user_timezone(db, user_id: int) -> ZoneInfo:
    """P-04 (2026-07): timezone UŽIVATELE z profilu (user_profiles.timezone).

    Fallback řetěz: profil (IANA, nullable) → settings.tz (env TZ, default
    "Europe/Prague") → PRAGUE_TZ. Vrací vždy validní ZoneInfo. Pro současného
    (pražského) uživatele s NULL/`Europe/Prague` v profilu je výsledek
    identický s dosavadním natvrdo PRAGUE_TZ → chování BEZE ZMĚNY.
    Lazy importy: time_utils je nízkoúrovňový util importovaný napříč
    backendem — nesmí tahat modely/config při importu (cykly)."""
    from sqlalchemy import select

    from config import settings
    from models.user_profile import UserProfile

    row = await db.execute(
        select(UserProfile.timezone).where(UserProfile.user_id == user_id)
    )
    tz_name = row.scalar_one_or_none()
    return safe_zoneinfo(tz_name, default=safe_zoneinfo(settings.tz))


def today_prague(tz: Optional[ZoneInfo] = None) -> date:
    """TIMEZONE-FIX D5 2026-07: dnešní KALENDÁŘNÍ den v Europe/Prague.

    Sdílený helper pro date-only "dnes / posledních N dní" logiku, která
    reprezentuje UŽIVATELŮV kalendářní den (Garmin sync/backfill/cache,
    Health Connect historie, sick-day, morning-strain). Na serveru běžícím
    v UTC je `date.today()` mezi pražskou půlnocí a 01:00/02:00 ještě
    VČEREJŠÍ datum → tyto funkce by pracovaly se špatným dnem. `PRAGUE_TZ`
    je kanonická zóna appky (== settings.tz).

    P-04 (2026-07): volitelný `tz` = per-user zóna (resolve_user_timezone);
    None = Europe/Prague → všichni stávající volající BEZE ZMĚNY."""
    return datetime.now(tz if tz is not None else PRAGUE_TZ).date()


def prague_date_range_to_utc(
    start_date: date, end_date: date, tz: Optional[ZoneInfo] = None
) -> tuple[datetime, datetime]:
    """TIMEZONE-FIX D3 2026-07: pražský kalendářní rozsah → UTC hranice (aware).

    Vrací (start_utc, end_utc) pro pražský den `start_date` 00:00:00 až
    pražský den `end_date` 23:59:59. Určeno pro API okna (např. Oura HR),
    která chtějí UTC ISO, ale MUSÍ respektovat pražský DEN uživatele — ne
    UTC den. Skládat okno jako `YYYY-MM-DDT00:00:00+00:00` (UTC půlnoc)
    rozřízne v létě (CEST) pražský den 02:00–01:59 místo 00:00–23:59.
    Praha nemá DST přechod o půlnoci → lokální půlnoc vždy existuje.

    P-04 (2026-07): volitelný `tz` = per-user zóna; None = Europe/Prague
    (stávající volající beze změny). U zón s DST přechodem přes půlnoc řeší
    neexistující/dvojznačnou půlnoc ZoneInfo fold sémantika (bez výjimky)."""
    _tz = tz if tz is not None else PRAGUE_TZ
    start_utc = datetime(
        start_date.year, start_date.month, start_date.day,
        0, 0, 0, tzinfo=_tz,
    ).astimezone(timezone.utc)
    end_utc = datetime(
        end_date.year, end_date.month, end_date.day,
        23, 59, 59, tzinfo=_tz,
    ).astimezone(timezone.utc)
    return start_utc, end_utc


def ensure_utc(dt: datetime) -> datetime:
    """Raises ValueError if naive. Converts aware datetime to UTC."""
    if dt.tzinfo is None:
        raise ValueError("Datetime musí být timezone-aware")
    return dt.astimezone(timezone.utc)


def to_prague(dt: datetime, tz: Optional[ZoneInfo] = None) -> datetime:
    """Convert aware datetime to Prague timezone.

    P-04 (2026-07): volitelný `tz` = per-user zóna; None = Europe/Prague
    (stávající volající beze změny)."""
    return ensure_utc(dt).astimezone(tz if tz is not None else PRAGUE_TZ)


def format_for_ha(dt: datetime, tz: Optional[ZoneInfo] = None) -> str:
    """Format for Home Assistant state attribute: '2026-03-23 13:42:00'.

    P-04: volitelný `tz`; None = Europe/Prague (beze změny)."""
    return to_prague(dt, tz=tz).strftime("%Y-%m-%d %H:%M:%S")


def format_for_display(dt: datetime, tz: Optional[ZoneInfo] = None) -> str:
    """Format for user display: '23.03.2026 13:42'.

    P-04: volitelný `tz`; None = Europe/Prague (beze změny)."""
    return to_prague(dt, tz=tz).strftime("%d.%m.%Y %H:%M")
