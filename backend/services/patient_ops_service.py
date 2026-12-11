"""PER-PACIENTSKÝ PROVOZNÍ DOHLED — „fungovaly mu v noci alarmy?"

════════════════════════════════════════════════════════════════════════════
PROČ TENHLE MODUL EXISTUJE
════════════════════════════════════════════════════════════════════════════

Dohled do 8/2026 uměl odpovědět jen na otázku **„funguje pipeline pro
platformu?"**:

    pipeline_state = "ok" if fresh > 0 else ...     # services/admin_dashboard_service

Devět mrtvých telefonů z deseti tím propadne — stačí, aby data tekla od
jednoho člověka, a karta svítí zeleně. U vlastní appky to nevadí, protože
výpadku si majitel všimne sám. **U cizího pacienta si ho nevšimne nikdo.**
A mluvíme o nočních hypoglykemických alarmech.

Tenhle modul odpovídá na jinou otázku: **„funguje to TOMUHLE člověku?"**

════════════════════════════════════════════════════════════════════════════
DVA NEZÁVISLÉ ZDROJE PRAVDY (a proč oba)
════════════════════════════════════════════════════════════════════════════

1. **Tep z telefonu** (``device_monitor_heartbeats``) — mobil ví, jestli běží
   služba, jestli má oprávnění a jestli je nasazená pojistka mrtvého muže.
   ⚠️ Ale mlčící telefon o sobě z definice nic neřekne.
2. **Data na serveru** (``glucose_readings``) — server vidí, kdy naposledy
   něco přiteklo a **jak velká byla v noci díra**, i když telefon mlčí.

Proto se stav skládá z OBOU. **Nepřítomnost tepu je informace**, ne chybějící
údaj: ``heartbeat_stale`` je plnohodnotný poplach, ne prázdné políčko.

════════════════════════════════════════════════════════════════════════════
POZITIVNÍ DETEKCE
════════════════════════════════════════════════════════════════════════════

Pravidlo projektu (``docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md``):
zdravé je jen to, co se **prokazatelně ohlásilo jako zdravé**. Proto:

* ``None`` (telefon to neumí zjistit) se NIKDY nepočítá jako „v pořádku" —
  zobrazí se jako „nevím" a u kritických oprávnění zvedne stav na ``degraded``;
* žádné pole nemá „bezpečný default" ``True``.

════════════════════════════════════════════════════════════════════════════
ŽIVÝ POPLACH vs. RANNÍ POHLED (⛔ anti-spam)
════════════════════════════════════════════════════════════════════════════

Poplach, který chodí každou noc, se za týden ignoruje — a pak proteče ten
skutečný. Rozdělení je proto záměrné:

* **V NOCI, ŽIVĚ** → ``critical`` (a tedy notifikace majiteli): teče díra
  ≥ 3 h *právě teď*. To je stav, se kterým se ještě dá něco dělat.
* **RÁNO, ZPĚTNĚ** → ``degraded`` (jen na obrazovce, žádná notifikace):
  „dnes v noci byla díra 4 h". Událost už skončila, budit kvůli ní nemá smysl,
  ale majitel to musí VIDĚT — přesně to je ta „jedna obrazovka ráno".

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
Ven jde POUZE: časová razítka, délky děr v sekundách, počty a boolean
příznaky. **Ani jedna glykémie.** Z ``glucose_readings`` se čte výhradně
sloupec ``timestamp`` — hodnota ``value`` se v tomhle modulu ani jednou
nedotkne (test to hlídá).
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import hashlib
import hmac
import logging
from typing import Iterable, Optional, Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from utils.time_utils import safe_zoneinfo


PRAGUE = ZoneInfo("Europe/Prague")

#: ⚠️ Jediný logger v tomhle modulu — a smí říct JEN jednu věc: „pacient má
#: v profilu nesmyslnou zónu, počítám Prahu". Nikdy hodnotu glykémie, nikdy
#: e-mail (loguje se pseudonym `P-xxxxxx`). Zbytek modulu logger nedrží
#: (viz komentář u verze widgetu) a tak to má zůstat.
_log = logging.getLogger(__name__)

#: 🗣️ ROZHODNUTÍ MAJITELE 23. 9. 2026: noční okno dohledu se počítá v zóně
#: PACIENTA (navazuje na 22. 9.: „časové pásmo pacienta na VŠE"). ⭐ Tři stavy,
#: které jdou ven v ``night_window.tz_source``:
#:   * ``"patient"``          — zóna z ``user_profiles.timezone`` (validní IANA),
#:   * ``"fallback_prague"``  — profil zónu nemá (NULL/prázdná) NEBO má nesmysl
#:                              → ⭐ Praha jako DOLOŽENÝ fallback (⛔ ne ticho);
#:                              nesmysl se navíc zaloguje (WARNING),
#:   * ``None``               — volající zónu neřešil (přímé volání
#:                              ``evaluate_patient`` bez ``tz_source``; testy).
#: ⭐⭐ FAIL-SAFE: pacient bez zóny ⇒ bit-identické chování jako před 23. 9.
#: (``PRAGUE``). Mechanismus je TENTÝŽ jako v reportu (``utils.time_utils.
#: safe_zoneinfo`` z ``export_report._local_today_report``) — ⛔ žádný nový.
TZ_SOURCE_PATIENT = "patient"
TZ_SOURCE_FALLBACK = "fallback_prague"

CONTRACT_VERSION = "patient-ops-v1"

#: Stavy jednoho pacienta. Pořadí = závažnost (pro `worst_state`).
STATE_ORDER = ("ok", "not_started", "unknown", "degraded", "critical")

#: ⭐ KDO JE PACIENT — a proč to není heuristika.
#:
#: Pacient je účet, u kterého **očekáváme, že bude používat mobilní aplikaci**.
#: U servisního účtu (dohled, integrace) to nečekáme, takže jeho ticho není
#: nález, ale očekávaný stav — a nesmí kvůli němu být celá platforma
#: „Zhoršené". ⛔ Poplach, který je špatně hned první den, se do třetího dne
#: naučí uživatel ignorovat, a pak mu proteče ten skutečný.
#:
#: Vylučovat automaticky NEJDE:
#:   * ``created_via='seed'`` má i majitel (id 1) — je to pacient;
#:   * ``is_admin`` mít MUSÍ, aby směl vydávat zvací kódy do studie
#:     (``routers/auth.create_study_invite`` → ``require_admin``).
#: Proto dva EXPLICITNÍ, dohledatelné zdroje pravdy:
#:   1. ``users.created_via='service'`` — kanonický DB příznak; takhle se má
#:      založit každý další servisní účet (nepotřebuje redeploy ani .env);
#:   2. ``PATIENT_OPS_SERVICE_ACCOUNTS`` — seznam e-mailů v konfiguraci; sem
#:      patří účty, které už existují a přeznačit se jim ``created_via`` nechce.
#: Cokoli jiného je PACIENT (fail-safe: přehlédnutý pacient je horší než řádek
#: navíc). Kolik účtů se vyloučilo, jde v odpovědi ven jako
#: ``service_accounts_excluded`` — aby to šlo na obrazovce zkontrolovat a
#: nešlo „tiše zmizet".
SERVICE_CREATED_VIA = frozenset({"service", "service_account", "dashboard"})

#: Kolik minut trvá jeden CGM interval. Používá se JEN pro odhad pokrytí noci
#: (kolik bodů se čekalo vs. kolik dorazilo) — ne pro rozhodování o poplachu.
_CGM_INTERVAL_SECONDS = 300


# ═══════════════════════════════════════════════════════════════════════════
# ČISTÉ FUNKCE (bez DB) — všechno níž je testovatelné bez PostgreSQL.
# ═══════════════════════════════════════════════════════════════════════════


def pseudonym(user_id: int, salt: str = "") -> str:
    """Stabilní štítek pacienta pro dohled — ``P-3f9a7c``.

    ⚠️ Tohle NENÍ bezpečnostní opatření (s hrstkou uživatelů je prostor
    vstupů triviálně malý). Je to **hygiena zobrazení**: v dohledu nemá co
    dělat e-mail, jméno ani interní ID. Mapování štítek → člověk si majitel
    drží mimo dashboard (viz ``docs/DOHLED-PACIENTA-2026-08-31.md``).
    """
    key = (salt or getattr(settings, "admin_dashboard_service_key", "") or "glucobite-patient-ops")
    digest = hmac.new(key.encode("utf-8"), str(int(user_id)).encode("ascii"), hashlib.sha256)
    return "P-" + digest.hexdigest()[:6]


def service_account_emails(raw: Optional[str] = None) -> frozenset[str]:
    """Seznam e-mailů servisních účtů z konfigurace → normalizovaná množina.

    Normalizace (malá písmena, ořezané mezery) je tu schválně: v ``.env`` se
    dřív nebo později objeví ``Admin@Dashboard.cz `` a tichý nefunkční filtr
    by byl horší než žádný.
    """
    source = getattr(settings, "patient_ops_service_accounts", "") if raw is None else raw
    if not source:
        return frozenset()
    return frozenset(
        item.strip().lower() for item in str(source).split(",") if item.strip()
    )


def is_service_account(
    *,
    email: Optional[str],
    created_via: Optional[str],
    service_emails: Optional[Iterable[str]] = None,
) -> bool:
    """Je tenhle účet SERVISNÍ (a tedy se v dohledu nevypisuje jako pacient)?

    ⛔ Fail-safe směr: při jakékoli nejistotě vrací ``False`` (= pacient,
    zobrazí se). Přehlédnutý pacient je horší než řádek navíc.
    """
    if (created_via or "").strip().lower() in SERVICE_CREATED_VIA:
        return True
    listed = service_account_emails() if service_emails is None else {
        str(item).strip().lower() for item in service_emails
    }
    return bool(email) and email.strip().lower() in listed


def split_service_accounts(
    rows: Iterable[tuple], *, service_emails: Optional[Iterable[str]] = None
) -> tuple[list[int], int]:
    """``[(id, email, created_via), …]`` → ``(id pacientů, počet servisních)``.

    Čistá funkce schválně: rozhodnutí „kdo je pacient" je to jediné, co se na
    téhle stránce nesmí rozejít s realitou, a jako čistou funkci se dá
    otestovat bez databáze. DB vrstva pod tím jen dodává řádky.
    """
    known = service_account_emails() if service_emails is None else service_emails
    patients: list[int] = []
    excluded = 0
    for uid, email, created_via in rows:
        if is_service_account(email=email, created_via=created_via, service_emails=known):
            excluded += 1
        else:
            patients.append(uid)
    return patients, excluded


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _appka_umi_hc_pole(app_version: "str | None") -> bool:
    """Umí ta verze appky vůbec poslat ``hc_permissions_granted``?

    ⭐ Pole přibylo v APK **1.12.0** (22. 9. 2026, migrace 0085 + varianta C).
    Starší appka ho neposlá — a to ⛔ **není nevědomost o oprávnění**,
    je to očekávané ticho.

    ⛔⛔ **FAIL-SAFE JE ZDE `False`, ⛔ ne `True`.** Když verzi ⛔ nejde
    přečíst (chybí, je to nesmysl, starší formát), ⛔ **nemlčíme o tom
    tak, že bychom tvrdili ❔**. Tvrzení „nevíme, jestli má oprávnění"
    předpokládá, že appka umí odpovědět — a to právě ⛔ nevíme.
    ⭐ Raději žádný nález než nález postavený na domněnce.

    🪤 Proč ⛔ prosté ``>=`` na řetězci: ``"1.9.0" >= "1.12.0"`` je
    v Pythonu **True** (porovnává se znak po znaku, ``9`` > ``1``).
    Tohle je klasická past a stála by nás právě tu kohortu, kterou
    ochraňujeme.
    """
    if not app_version:
        return False
    cast = str(app_version).split("+", 1)[0].strip()
    try:
        cisla = tuple(int(x) for x in cast.split("."))
    except (TypeError, ValueError):
        return False
    if not cisla:
        return False
    # doplnit na tri slozky, aby "1.12" != "1.12.0" nerozhodovalo delkou
    cisla = (cisla + (0, 0, 0))[:3]
    return cisla >= (1, 12, 0)


def _age_seconds(now: datetime, value: Optional[datetime]) -> Optional[float]:
    stamp = _as_utc(value)
    if stamp is None:
        return None
    return max(0.0, (now - stamp).total_seconds())


def night_window(
    now: datetime,
    *,
    tz: ZoneInfo = PRAGUE,
    start_hour: int = 22,
    end_hour: int = 8,
) -> tuple[datetime, datetime]:
    """Poslední noc v LOKÁLNÍM čase, vrácená v UTC.

    * Je-li teď ráno *před* koncem noci, okno končí TEĎ (noc ještě běží — jinak
      bychom počítali díru do budoucnosti a vyrobili poplach z ničeho).
    * Jinak je to celá poslední noc ``[včera start_hour, dnes end_hour]``.

    ⚠️ Lokální čas, ne UTC: v létě je Praha UTC+2, takže „22:00" v UTC by v
    dohledu znamenalo půlnoc — a hlídali bychom jinou noc, než ve které
    pacient spal.
    """
    local_now = now.astimezone(tz)
    end_today = datetime.combine(local_now.date(), time(hour=end_hour), tzinfo=tz)
    if local_now < end_today:
        # Noc právě probíhá (nebo ještě neskončila).
        start = datetime.combine(
            local_now.date() - timedelta(days=1), time(hour=start_hour), tzinfo=tz
        )
        end = min(local_now, end_today)
    else:
        start = datetime.combine(
            local_now.date() - timedelta(days=1), time(hour=start_hour), tzinfo=tz
        )
        end = end_today
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def is_night(now: datetime, *, tz: ZoneInfo = PRAGUE, start_hour: int = 22, end_hour: int = 8) -> bool:
    """Je TEĎ noc? (lokálně, přes půlnoc)"""
    hour = now.astimezone(tz).hour
    if start_hour <= end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def resolve_patient_zone(
    raw: Optional[str], *, label: str = "", purpose: str = "noční okno"
) -> tuple[ZoneInfo, str]:
    """Zóna JEDNOHO pacienta z ``user_profiles.timezone`` — čistá funkce.

    ⭐ Tři stavy, ⛔ nikdy výjimka:
      * validní IANA název  → ``(ZoneInfo(název), TZ_SOURCE_PATIENT)``,
      * ``None`` / prázdný   → ``(PRAGUE, TZ_SOURCE_FALLBACK)`` potichu — to je
                               dnešní stav většiny profilů, ⛔ ne provozní událost,
      * nesmysl             → ``(PRAGUE, TZ_SOURCE_FALLBACK)`` + WARNING do logu
                               (pseudonym + ořezaná hodnota; ⛔ žádný e-mail).

    Mechanismus je TENTÝŽ jako u reportu: ``utils.time_utils.safe_zoneinfo``
    (22. 9. „zóna pacienta na vše"). ``safe_zoneinfo`` nevalidní název tiše
    zamění za default — nevalidita se proto pozná tak, že klíč vrácené zóny
    ⛔ neodpovídá zadanému názvu (u validního názvu je ``ZoneInfo(x).key == x``).

    ``purpose`` = co se v té zóně počítá (jen do textu WARNINGu). Od 23. 9.
    tudy jde i denní agregace Garminu (``services/garmin_service``) a její
    retence (``cleanup_tasks``) — ⭐ tentýž mechanismus, ⛔ žádný druhý.
    """
    name = str(raw).strip() if raw is not None else ""
    if not name:
        return PRAGUE, TZ_SOURCE_FALLBACK
    tz = safe_zoneinfo(name, default=PRAGUE)
    if tz.key != name:
        _log.warning(
            "patient_ops: pacient %s má v profilu neznámou časovou zónu %r — "
            "%s se počítá v Europe/Prague (fallback)",
            label or "?", name[:48], purpose,
        )
        return PRAGUE, TZ_SOURCE_FALLBACK
    return tz, TZ_SOURCE_PATIENT


async def resolve_patient_zones(
    db: AsyncSession,
    users: Sequence[int],
    *,
    salt: str = "",
    purpose: str = "noční okno",
) -> dict[int, tuple[ZoneInfo, str]]:
    """Zóny všech pacientů jedním dotazem (``user_profiles.timezone``).

    ⭐⭐ FAIL-SAFE: když dotaz selže (chybí tabulka, výpadek), vrátí Prahu
    pro VŠECHNY jako doložený fallback — dohled ⛔ nesmí spadnout kvůli
    zóně. Pacient bez řádku v ``user_profiles`` = bez zóny = Praha.
    """
    zones: dict[int, tuple[ZoneInfo, str]] = {
        uid: (PRAGUE, TZ_SOURCE_FALLBACK) for uid in users
    }
    if not users:
        return zones
    try:
        from models.user_profile import UserProfile

        rows = (
            await db.execute(
                select(UserProfile.user_id, UserProfile.timezone)
                .where(UserProfile.user_id.in_(list(users)))
            )
        ).all()
    except Exception:  # noqa: BLE001
        _log.warning(
            "patient_ops: zóny pacientů se nepodařilo načíst — %s "
            "se počítá v Europe/Prague (fallback) pro všechny",
            purpose,
        )
        return zones
    for uid, raw in rows:
        if uid in zones:
            zones[uid] = resolve_patient_zone(
                raw, label=pseudonym(uid, salt), purpose=purpose
            )
    return zones


def _union_night_window(
    now: datetime, zones: Iterable[ZoneInfo], th: "Thresholds"
) -> tuple[datetime, datetime]:
    """Sjednocení nočních oken přes všechny zóny (pro JEDEN dotaz do DB).

    Pro samotnou Prahu je výsledek totožný s ``night_window(now)`` (tedy s
    dotazem před 23. 9.). Prázdná množina zón → Praha.
    """
    starts: list[datetime] = []
    ends: list[datetime] = []
    for tz in zones:
        start, end = night_window(
            now, tz=tz, start_hour=th.night_start_hour, end_hour=th.night_end_hour
        )
        starts.append(start)
        ends.append(end)
    if not starts:
        return night_window(now, start_hour=th.night_start_hour, end_hour=th.night_end_hour)
    return min(starts), max(ends)


def max_gap_seconds(
    timestamps: Sequence[datetime], start: datetime, end: datetime
) -> Optional[float]:
    """Největší díra v datech uvnitř ``[start, end]`` — VČETNĚ okrajů.

    Okraje jsou tu podstatné: kdyby se počítaly jen rozestupy mezi body,
    noc bez jediného měření by měla „největší díru = None" a vypadala by
    zdravěji než noc s jedním výpadkem. Prázdné okno proto vrací celou
    délku okna.

    ``None`` jen tehdy, když je okno degenerované (``end <= start``).
    """
    if end <= start:
        return None
    inside = sorted(
        stamp
        for stamp in (_as_utc(t) for t in timestamps)
        if stamp is not None and start <= stamp <= end
    )
    if not inside:
        return (end - start).total_seconds()
    largest = (inside[0] - start).total_seconds()          # díra od začátku okna
    for previous, current in zip(inside, inside[1:]):
        largest = max(largest, (current - previous).total_seconds())
    return max(largest, (end - inside[-1]).total_seconds())  # díra do konce okna


def _worst(states: Iterable[str]) -> str:
    best = "ok"
    for state in states:
        if STATE_ORDER.index(state) > STATE_ORDER.index(best):
            best = state
    return best


class Thresholds:
    """Prahy na jednom místě. Načtou se z configu, ale dají se podstrčit
    v testech — proto obyčejná třída a ne modulové konstanty."""

    __slots__ = (
        "cgm_gap_warn_sec",
        "cgm_gap_night_crit_sec",
        "cgm_gap_day_crit_sec",
        "heartbeat_warn_sec",
        "heartbeat_crit_sec",
        "night_start_hour",
        "night_end_hour",
        "watchdog_recent_sec",
    )

    def __init__(
        self,
        *,
        cgm_gap_warn_sec: int = 1800,
        cgm_gap_night_crit_sec: int = 10800,
        cgm_gap_day_crit_sec: int = 21600,
        heartbeat_warn_sec: int = 5400,
        heartbeat_crit_sec: int = 10800,
        night_start_hour: int = 22,
        night_end_hour: int = 8,
        watchdog_recent_sec: int = 86400,
    ) -> None:
        self.cgm_gap_warn_sec = cgm_gap_warn_sec
        self.cgm_gap_night_crit_sec = cgm_gap_night_crit_sec
        self.cgm_gap_day_crit_sec = cgm_gap_day_crit_sec
        self.heartbeat_warn_sec = heartbeat_warn_sec
        self.heartbeat_crit_sec = heartbeat_crit_sec
        self.night_start_hour = night_start_hour
        self.night_end_hour = night_end_hour
        self.watchdog_recent_sec = watchdog_recent_sec

    @classmethod
    def from_settings(cls) -> "Thresholds":
        get = lambda name, default: int(getattr(settings, name, default))  # noqa: E731
        return cls(
            cgm_gap_warn_sec=get("patient_ops_cgm_gap_warn_sec", 1800),
            cgm_gap_night_crit_sec=get("patient_ops_cgm_gap_night_crit_sec", 10800),
            cgm_gap_day_crit_sec=get("patient_ops_cgm_gap_day_crit_sec", 21600),
            heartbeat_warn_sec=get("patient_ops_heartbeat_warn_sec", 5400),
            heartbeat_crit_sec=get("patient_ops_heartbeat_crit_sec", 10800),
            night_start_hour=get("patient_ops_night_start_hour", 22),
            night_end_hour=get("patient_ops_night_end_hour", 8),
        )


def evaluate_patient(
    *,
    now: datetime,
    label: str,
    cgm_last_at: Optional[datetime],
    night_timestamps: Sequence[datetime],
    heartbeat: Optional[dict],
    thresholds: Optional[Thresholds] = None,
    tz: ZoneInfo = PRAGUE,
    widget_version: Optional[str] = None,
    widget_version_at: Optional[datetime] = None,
    has_garmin: Optional[bool] = None,
    tz_source: Optional[str] = None,
    hc_expected: Optional[bool] = None,
) -> dict:
    """Sestav stav JEDNOHO pacienta. Čistá funkce — žádná DB, žádný čas „teď".

    🩺 ``hc_expected`` (B7, 2026-09-30, schváleno majitelem): očekává se
    u pacienta Health Connect? Rozhoduje JEDINÁ funkce
    ``patient_sources_service.health_connect_expected`` (záměr
    ``user_data_sources`` = používat, nebo data z Health Connectu za
    posledních 30 dní). ⭐ Nálezy ``hc_permissions_missing`` /
    ``hc_permissions_unknown`` (a stav, který zvedají) vznikají ⛔ JEN při
    ``True``. ``False`` / ``None`` (nevíme — bez souhlasu, selhaná sonda,
    přímé volání bez parametru) ⇒ ⛔ žádný nález ani stav; oprávnění je dál
    vidět v bloku ``permissions`` jako informace. Health Connect je volitelný
    (jako Oura a Garmin) a ⛔ nenese glykémii — alarmová cesta beze změny.

    🌍 ``tz`` (2026-09-23, rozhodnutí majitele): zóna PACIENTA, ve které se
    počítá noční okno i „je teď noc" (``is_night`` → noční/denní práh díry).
    Default ``PRAGUE`` = chování před 23. 9. beze změny. ``tz_source`` je jen
    doložení, odkud zóna je (``TZ_SOURCE_PATIENT`` / ``TZ_SOURCE_FALLBACK`` /
    ``None`` = neřešeno) — jde ven v ``night_window``, ⛔ nevstupuje do
    ``state`` ani ``reasons``. 🔴 Alarmová cesta glykémie se tu nedotýká —
    tohle jen tlumí DOHLEDOVÁ hlášení „něco nechodí".

    ⌚ ``has_garmin`` (2026-09-09, rozbor wearables D-12): má pacient AKTIVNÍ
    spárované hodinky (``device_tokens garmin_ciq, revoked_at IS NULL`` —
    pravidlo z ``wearable_source_registry``)? ⭐ Tři hodnoty:
      * ``True``  → řádek „⌚ Garmin widget" se hodnotí jako dosud,
      * ``False`` → ⚪ pacient hodinky nemá → dohled řádek **nekreslí**
                    (⛔ trvalé ❔ „hodinky se neozvaly" nad člověkem bez hodinek
                    je trénink ignorovat ❔),
      * ``None``  → nevíme (starší backend / selhaný dotaz) → jako dosud.
    ⛔ Nevstupuje do ``state`` ani ``reasons`` — je to inventář, ne provoz.

    ``heartbeat`` je prostý dict s klíči podle ``DeviceMonitorHeartbeat``
    (nebo ``None``, když telefon ještě nikdy nehlásil).

    ⌚ ``widget_version`` / ``widget_version_at`` jsou ZÁMĚRNĚ samostatné
    parametry, ⛔ ne položky ``heartbeat``. Verze widgetu **nepochází z tepu
    telefonu** — telefon ji nezná. Hodinky ji hlásí samy do
    ``/garmin-ciq/batch`` a leží v ``device_tokens`` (migrace 0080).
    ⇒ Kdyby se to propašovalo do ``heartbeat``, tvrdil by tvar dat něco,
    co není pravda, a příští čtenář by hledal, kde to telefon bere.

    ⭐ Obojí má default ``None``, aby existující volání i testy fungovaly beze
    změny — a ``None`` tu znamená ⭐ **poctivé „nevíme"**, ⛔ ne „nemá widget".
    """
    th = thresholds or Thresholds()
    reasons: list[str] = []
    states: list[str] = ["ok"]

    night_start, night_end = night_window(
        now, tz=tz, start_hour=th.night_start_hour, end_hour=th.night_end_hour
    )
    night_gap = max_gap_seconds(night_timestamps, night_start, night_end)
    night_span = (night_end - night_start).total_seconds()
    expected = max(1, int(night_span // _CGM_INTERVAL_SECONDS))
    covered = sum(
        1
        for stamp in (_as_utc(t) for t in night_timestamps)
        if stamp is not None and night_start <= stamp <= night_end
    )
    # ⚠️ ZÁMĚRNĚ int, ne float. V celém výstupu tohohle modulu nesmí být jediné
    # desetinné číslo — glykémie je float, takže „žádný float" je invariant,
    # který se dá OTESTOVAT (test_patient_payload_has_no_floats). Desetinné
    # místo u procenta pokrytí by tu pojistku zahodilo kvůli kosmetice.
    coverage_pct = int(round(min(100.0, 100.0 * covered / expected)))

    cgm_age = _age_seconds(now, cgm_last_at)
    night_now = is_night(now, tz=tz, start_hour=th.night_start_hour, end_hour=th.night_end_hour)
    live_crit = th.cgm_gap_night_crit_sec if night_now else th.cgm_gap_day_crit_sec

    monitoring_on = None if heartbeat is None else heartbeat.get("monitoring_enabled")

    # ── 1) Vůbec někdy začal? ───────────────────────────────────────────────
    if heartbeat is None and cgm_last_at is None:
        return {
            "label": label,
            "state": "not_started",
            "reasons": ["never_reported"],
            "cgm": {
                "last_at": None,
                "age_seconds": None,
                "source": None,
                "night_max_gap_seconds": None,
                "night_coverage_pct": None,
                "night_readings": 0,
            },
            "night_window": {
                "start": night_start.isoformat().replace("+00:00", "Z"),
                "end": night_end.isoformat().replace("+00:00", "Z"),
                "tz": tz.key,
                "tz_source": tz_source,
            },
            "heartbeat": {"last_at": None, "age_seconds": None, "supported": False},
            "permissions": {},
            "watchdog": {},
            # ⚠️ 2026-09-07: ⌚ verze widgetu tu ZÁMĚRNĚ NENÍ `None` natvrdo.
            #
            # 🪤 Tenhle blok „nikdy nezačal" se plní, když ⛔ nedorazil tep
            # telefonu ANI jediná glykémie. Jenže **hodinky mluví se serverem
            # samy** (vlastní token, `/garmin-ciq/batch`) — ⛔ nejdou přes
            # telefon. ⇒ Stav „telefon mlčí, ale hodinky se hlásí" je reálný
            # a je to zrovna ten, kdy chceš vidět, co na zápěstí běží.
            #
            # ⭐ A hlavně: `app` musí mít v OBOU větvích **stejné klíče**.
            # Chybějící klíč a `None` vypadají v Jinja stejně (obojí falsy),
            # ale `Undefined` se chová jinak — a přesně tím se už jednou
            # porušilo pravidlo tří stavů.
            "app": {
                "version": None,
                "os": None,
                "os_sdk": None,
                "widget_version": widget_version,
                "widget_version_at": _iso(widget_version_at),
                "has_garmin": has_garmin,
            },
        }

    # ── 2) CGM: teče to TEĎ? ────────────────────────────────────────────────
    if cgm_age is None:
        # Telefon o sobě dal vědět, ale server od něj nikdy neviděl měření.
        reasons.append("cgm_never_arrived")
        states.append("critical" if monitoring_on else "degraded")
    elif cgm_age >= live_crit:
        reasons.append("cgm_gap_night_now" if night_now else "cgm_gap_now")
        states.append("critical")
    elif cgm_age >= th.cgm_gap_warn_sec:
        # Sprcha, přendání senzoru, jízda výtahem — VIDĚT ano, budit ne.
        reasons.append("cgm_gap_short")
        states.append("degraded")

    # ── 3) CGM: jak vypadala NOC (retrospektiva pro ranní pohled) ───────────
    if night_gap is not None and night_gap >= th.cgm_gap_night_crit_sec:
        reasons.append("cgm_gap_last_night")
        # ⛔ ZÁMĚRNĚ jen `degraded`: událost už skončila, notifikace by přišla
        # ráno „bylo zle" a po týdnu by se ignorovala. Živý poplach řeší bod 2.
        states.append("degraded")

    # ── 4) Tep telefonu ─────────────────────────────────────────────────────
    hb_age = None
    if heartbeat is None:
        reasons.append("heartbeat_never")
        states.append("degraded")  # nejspíš starší APK — vidět, ale nebudit
    else:
        hb_age = _age_seconds(now, heartbeat.get("received_at"))
        if hb_age is None or hb_age >= th.heartbeat_crit_sec:
            reasons.append("heartbeat_stale")
            states.append("critical")
        elif hb_age >= th.heartbeat_warn_sec:
            reasons.append("heartbeat_late")
            states.append("degraded")

        # ── 5) Co telefon říká o sobě ───────────────────────────────────────
        if monitoring_on is False:
            reasons.append("monitoring_disabled")
            states.append("critical")
        elif monitoring_on is None:
            # ⚠️ „Nevím" musí mít i DŮVOD, ne jen stav. Bez řádku v `reasons`
            # by karta pacienta zůstala prázdná a prázdná karta se čte jako
            # „nic k řešení" — tedy jako tvrzení, které nemáme čím podložit.
            reasons.append("monitoring_unknown")
            states.append("unknown")

        if heartbeat.get("perm_notifications") is False:
            # Bez tohohle alarm fyzicky nezazvoní, i kdyby všechno ostatní šlo.
            reasons.append("notifications_denied")
            states.append("critical")
        if heartbeat.get("backend_token_fault_code"):
            reasons.append("backend_token_fault")
            states.append("critical")
        if heartbeat.get("alarm_low_enabled") is False:
            reasons.append("low_alarm_off")
            states.append("critical")

        if heartbeat.get("perm_exact_alarms") is False:
            reasons.append("exact_alarms_denied")
            states.append("degraded")
        if heartbeat.get("perm_battery_unrestricted") is False:
            reasons.append("battery_optimized")
            states.append("degraded")
        if heartbeat.get("dnd_bypass_active") is False:
            # „Nerušit" umí hypo alarm umlčet — pak se to jen TVÁŘÍ, že funguje.
            reasons.append("dnd_may_silence")
            states.append("degraded")
        elif heartbeat.get("dnd_bypass_active") is None:
            # ❔ 2026-09-21 (C2): „nevím" musí mít DŮVOD, stejně jako
            # `monitoring_unknown` výš. Bez řádku v `reasons` se ❔ u Nerušit
            # ztratilo — karta ho kreslila, nálezy ani zpráva ne. ⛔ Jen
            # `unknown`, ⛔ NE `degraded`/`critical`: „nevíme" není porucha.
            reasons.append("dnd_unknown")
            states.append("unknown")
        # 🩺 2026-09-21 (C1): oprávnění k Health Connectu. ⭐ Tři stavy.
        # `False` = PROKAZATELNĚ chybí ⇒ data z Health Connectu nechodí a
        # nebudou. ⛔ Jen `degraded`: Health Connect ⛔ nenese glykémii
        # (viz dohled `policy.py`, zdroje glykémie), takže hypo alarm to
        # ⛔ neohrožuje — VIDĚT ano, budit ne.
        # ❔ `None` = nevíme ⇒ ZÁMĚRNĚ ⛔ žádný nález ani stav, jen ❔ v bloku
        # `permissions` níž. ⛔ Liší se to od `dnd_unknown`/`monitoring_unknown`
        # z jednoho důvodu: ty dva sedí NA CESTĚ hypo alarmu, tohle ne — a
        # do vydání APK, které pole posílá, by `hc_permissions_unknown`
        # přepnulo CELOU kohortu z „ok" na „unknown" kvůli oprávnění, které
        # alarm neohrožuje. Poplach, který je špatně hned první den, se do
        # třetího dne naučí člověk ignorovat. ⛔ `None` NENÍ `False`.
        #
        # 🩺 B7 (30. 9. 2026, schváleno majitelem): Health Connect je
        # ⛔ VOLITELNÝ. Tester, který ho nikdy nepoužíval, svítil „Vidět,
        # neřešit hned" jen kvůli `hc_permissions_missing`. ⇒ Oba nálezy
        # níž vznikají ⛔ JEN když se HC u pacienta OČEKÁVÁ (`hc_expected is
        # True` — záměr „používat" nebo data z HC za posledních 30 dní;
        # definice v `patient_sources_service.health_connect_expected`).
        # Jinak ⛔ žádný nález ani stav — jen informace v `permissions` níž.
        if hc_expected is not True:
            pass
        elif heartbeat.get("hc_permissions_granted") is False:
            reasons.append("hc_permissions_missing")
            states.append("degraded")
        elif heartbeat.get("hc_permissions_granted") is None and _appka_umi_hc_pole(
            heartbeat.get("app_version")
        ):
            # 🪤🪤 22. 9. 2026 — TADY BYLA CHYBA, KTEROU CHYTILA BRÁNA.
            # Původně tu stálo jen `elif _appka_umi_hc_pole(…)`. ⛔ Jenže `elif`
            # chytá všechno, co ⛔ **není `False`** — tedy i **`True`**.
            # ⇒ Telefon, který oprávnění **má**, dostával ❔ „nevíme".
            # ⭐⭐ *U třístavového pole se `elif` chová jako „všechno ostatní" —
            #   a „všechno ostatní" zahrnuje i tu dobrou třetinu.*
            # ⇒ `is None` se musí napsat **jmenovitě**.
            # 🪤 A proč to 18 jednotkových testů nechytilo: měřily
            #   `_appka_umi_hc_pole` **samotný**, ⛔ ne větev, která ho volá.
            #   ⭐⭐ *Test pomocníka netestuje větev, která ho volá.*
            #
            # ❔ ZAPNUTO — ale ⛔ NE paušálně.
            # ⭐⭐ *Každé tvrzení o NEPŘÍTOMNOSTI potřebuje napřed důkaz,
            #   že se dívalo na něco neprázdného.*
            # Když telefon běží na APK **starším než 1.12.0**, pole
            # `hc_permissions_granted` ⛔ neumí poslat — jeho chybění tedy
            # ⛔ **není nevědomost o oprávnění**, je to *očekávané ticho*.
            # Hlásit u něj ❔ by bylo totéž jako hlásit, že auto bez tachometru
            # „neví, jak rychle jede".
            # ⇒ ❔ se hlásí **jen u appky, která to pole poslat UMÍ** a přesto
            #   ho neposlala — to už je skutečná nevědomost.
            # ⛔ Pořád jen `unknown`, ⛔ NE `degraded`: Health Connect
            #   ⛔ nenese glykémii, hypo alarm to ⛔ neohrožuje.
            reasons.append("hc_permissions_unknown")
            states.append("unknown")
        if heartbeat.get("fgs_running") is False:
            reasons.append("fgs_not_running")
            states.append("degraded")

        fired = _age_seconds(now, heartbeat.get("watchdog_last_fired_at"))
        if fired is not None and fired <= th.watchdog_recent_sec:
            reasons.append("watchdog_fired_recently")
            states.append("degraded")
        if heartbeat.get("watchdog_armed_for") is None and monitoring_on:
            # Pojistka mrtvého muže není nasazená → poslední záchranná síť chybí.
            reasons.append("watchdog_not_armed")
            states.append("degraded")

    return {
        "label": label,
        "state": _worst(states),
        "reasons": reasons,
        "cgm": {
            "last_at": _iso(cgm_last_at),
            "age_seconds": None if cgm_age is None else int(cgm_age),
            "source": None if heartbeat is None else heartbeat.get("last_reading_source"),
            "night_max_gap_seconds": None if night_gap is None else int(night_gap),
            "night_coverage_pct": coverage_pct,
            "night_readings": covered,
        },
        "night_window": {
            "start": night_start.isoformat().replace("+00:00", "Z"),
            "end": night_end.isoformat().replace("+00:00", "Z"),
            "tz": tz.key,
            "tz_source": tz_source,
        },
        "heartbeat": _heartbeat_block(heartbeat, hb_age),
        "permissions": {} if heartbeat is None else {
            "notifications": heartbeat.get("perm_notifications"),
            "battery_unrestricted": heartbeat.get("perm_battery_unrestricted"),
            "exact_alarms": heartbeat.get("perm_exact_alarms"),
            "dnd_policy": heartbeat.get("perm_dnd_policy"),
            "dnd_bypass_active": heartbeat.get("dnd_bypass_active"),
            # 🩺 2026-09-21 (C1): True / False / None (❔ nevíme). Vnořený
            # klíč — dohled hlídá allow-listem jen PRVNÍ úroveň pacienta.
            "hc_permissions_granted": heartbeat.get("hc_permissions_granted"),
            "alarm_low_enabled": heartbeat.get("alarm_low_enabled"),
            "alarm_signal_loss_enabled": heartbeat.get("alarm_signal_loss_enabled"),
        },
        "watchdog": {} if heartbeat is None else {
            "armed_for": _iso(heartbeat.get("watchdog_armed_for")),
            "last_fired_at": _iso(heartbeat.get("watchdog_last_fired_at")),
            "fired_count": heartbeat.get("watchdog_fired_count"),
        },
        # ⚠️ Nová pole patří ZÁMĚRNĚ SEM, dovnitř `app` — ⛔ ne jako nový klíč
        # pacienta. Dohled má fail-closed allow-list (`api_client._PATIENT_KEYS`)
        # a neznámý klíč na první úrovni shodí CELÝ řez do „nevíme".
        "app": {
            "version": None if heartbeat is None else heartbeat.get("app_version"),
            "os": None if heartbeat is None else heartbeat.get("os_name"),
            "os_sdk": None if heartbeat is None else heartbeat.get("os_sdk"),
            # ⌚ Verze Garmin widgetu. ⛔ NEPOCHÁZÍ z tepu telefonu — telefon ji
            # nezná. Hodinky ji hlásí samy do `/garmin-ciq/batch` a leží
            # v `device_tokens` (migrace 0080).
            "widget_version": widget_version,
            # ⭐ Stáří té informace. ⛔ Bez něj by „1.17.0" znamenalo totéž,
            # ať se hodinky ozvaly před pěti minutami nebo v červnu.
            "widget_version_at": _iso(widget_version_at),
            # ⌚ ⚪ Má vůbec spárované hodinky? (D-12) `False` ⇒ dohled řádek
            # widgetu nekreslí; `None` ⇒ nevíme ⇒ jako dřív. ⛔ Jen bool/None.
            "has_garmin": has_garmin,
        },
    }


def _heartbeat_block(heartbeat: Optional[dict], hb_age: Optional[float]) -> dict:
    if heartbeat is None:
        return {"last_at": None, "age_seconds": None, "supported": False}
    return {
        "supported": True,
        "last_at": _iso(heartbeat.get("received_at")),
        "age_seconds": None if hb_age is None else int(hb_age),
        "monitoring_enabled": heartbeat.get("monitoring_enabled"),
        "fgs_running": heartbeat.get("fgs_running"),
        "last_cycle_fgs_at": _iso(heartbeat.get("last_cycle_fgs_at")),
        "last_cycle_wm_at": _iso(heartbeat.get("last_cycle_wm_at")),
        "last_cycle_fg_at": _iso(heartbeat.get("last_cycle_fg_at")),
        "last_push_success_at": _iso(heartbeat.get("last_push_success_at")),
        "consecutive_failures": heartbeat.get("consecutive_failures"),
        "last_error_code": heartbeat.get("last_error_code"),
        "last_error_at": _iso(heartbeat.get("last_error_at")),
        "backend_token_fault_code": heartbeat.get("backend_token_fault_code"),
        "cgm_source": heartbeat.get("cgm_source"),
        "cgm_source_connected": heartbeat.get("cgm_source_connected"),
    }


def _iso(value: Optional[datetime]) -> Optional[str]:
    stamp = _as_utc(value)
    return None if stamp is None else stamp.isoformat().replace("+00:00", "Z")


def worst_state(patients: Iterable[dict]) -> str:
    return _worst(patient.get("state", "unknown") for patient in patients)


# ═══════════════════════════════════════════════════════════════════════════
# DB VRSTVA — tenká. Všechno rozhodování je výš v čistých funkcích.
# ═══════════════════════════════════════════════════════════════════════════

#: Strop uživatelů v jedné odpovědi. Dohled má být rychlý; při větší studii se
#: bude stránkovat, ne zvedat strop.
MAX_USERS = 50

#: Rezerva nad stropem na servisní účty (dohled, integrace) — ty se z výsledku
#: vyhazují až v Pythonu, takže bez rezervy by každý z nich sebral místo
#: jednomu pacientovi.
_SERVICE_SLOT_BUFFER = 10

#: Strop CGM řádků na uživatele pro výpočet noční díry. Noc = max 10 h × 12
#: bodů/h = 120 bodů; 3000 je řádový polštář, ne očekávaná hodnota.
_MAX_NIGHT_ROWS = 3000


async def collect_patient_ops(db: AsyncSession, *, now: Optional[datetime] = None) -> dict:
    """Načti stav VŠECH sledovaných pacientů. Read-only (jen SELECT).

    ⛔ Ze zdravotních tabulek se čte JEDINÝ sloupec: ``glucose_readings.timestamp``.
    Hodnota glykémie se ani nenačítá — nemůže tedy uniknout ani omylem
    v ladicím výpisu.
    👁️ 2026-09-23: blok ``sources`` (``patient_sources_service``) navíc čte
    ⛔ JEN ČASY posledních záznamů z tabulek Oury / Garminu / Health Connectu
    (kotva „z kdy data jsou") — a ⚖️ jen se souhlasem ``third_party_integrations``.
    """
    from models.device_monitor_heartbeat import DeviceMonitorHeartbeat
    from models.device_token import DeviceToken
    from models.glucose_reading import GlucoseReading
    from models.user import User

    stamp = now or datetime.now(timezone.utc)
    th = Thresholds.from_settings()
    salt = getattr(settings, "patient_ops_pseudonym_salt", "") or ""

    # ⚠️ E-mail se načítá VÝHRADNĚ kvůli porovnání se seznamem servisních účtů
    # a do odpovědi nejde ani omylem (v payloadu je jen štítek `P-xxxxxx`;
    # dashboard by e-mail-like štítek stejně fail-closed odmítl).
    # ⚠️ Strop se zvedá o rezervu na servisní účty: kdyby se limitovalo na
    # MAX_USERS PŘED filtrem, každý servisní účet by sebral místo jednomu
    # PACIENTOVI a ten by z dohledu tiše zmizel. Po filtru se pak ořízne na
    # MAX_USERS (dashboard víc než 50 řádků fail-closed odmítne).
    accounts = (
        await db.execute(
            select(User.id, User.email, User.created_via)
            .where(User.is_active.is_(True))
            .order_by(User.id)
            .limit(MAX_USERS + _SERVICE_SLOT_BUFFER)
        )
    ).all()
    users, service_excluded = split_service_accounts(accounts)
    users = users[:MAX_USERS]
    if not users:
        return {
            "contract": CONTRACT_VERSION,
            "patients": [],
            "worst_state": "ok",
            "counts": {},
            "service_accounts_excluded": service_excluded,
        }

    # ⭐ SECOPS09 (2026-09-25): „teče CGM?“ = jen SKUTEČNÉ měření senzoru.
    # Filtry jako ``repositories/glucose_reading_repo.list_recent_for_arbitration``
    # (bez smazaných, bez kalibrací, bez ručních zadání, nic z budoucnosti).
    # Bez nich ruční glukometr před 2 min (nebo bod s ujetými hodinami
    # telefonu) schoval 4 h mrtvý senzor v noci ⇒ dohled zelený.
    senzor_jen = (
        GlucoseReading.user_id.in_(users),
        GlucoseReading.is_deleted.is_(False),
        GlucoseReading.is_calibration.is_(False),
        GlucoseReading.source != "manual",
        GlucoseReading.timestamp <= stamp,
    )
    last_rows = (
        await db.execute(
            select(GlucoseReading.user_id, func.max(GlucoseReading.timestamp))
            .where(*senzor_jen)
            .group_by(GlucoseReading.user_id)
        )
    ).all()
    last_by_user = {uid: ts for uid, ts in last_rows}

    # 🌍 2026-09-23: zóna PACIENTA (rozhodnutí majitele). Bez zóny / nesmysl →
    # Praha, doloženě. Selhání celého dotazu → Praha pro všechny (⛔ nepadat).
    tz_by_user = await resolve_patient_zones(db, users, salt=salt)

    # ⚠️ Dotaz do DB se dělá JEDNOU pro všechny pacienty, takže bere SJEDNOCENÍ
    # nočních oken všech zón (nejdřívější začátek, nejpozdější konec).
    # Přesné okno KAŽDÉHO pacienta si pak spočítá `evaluate_patient` v jeho
    # zóně a body mimo něj zahodí (`max_gap_seconds` i pokrytí filtrují
    # na `[start, end]`). Když mají všichni Prahu, je sjednocení == pražské
    # okno ⇒ tentýž dotaz jako před 23. 9.
    night_start, night_end = _union_night_window(
        stamp, {tz for tz, _src in tz_by_user.values()} or {PRAGUE}, th
    )

    night_rows = (
        await db.execute(
            select(GlucoseReading.user_id, GlucoseReading.timestamp)
            .where(
                *senzor_jen,  # SECOPS09: noční díru taky ⛔ nezalepí prst
                GlucoseReading.timestamp >= night_start,
                GlucoseReading.timestamp <= night_end,
            )
            .limit(_MAX_NIGHT_ROWS * len(users))
        )
    ).all()
    night_by_user: dict[int, list[datetime]] = {}
    for uid, ts in night_rows:
        night_by_user.setdefault(uid, []).append(ts)

    # Nejčerstvější tep na uživatele (uživatel může mít víc instalací).
    hb_rows = (
        await db.execute(
            select(DeviceMonitorHeartbeat)
            .where(DeviceMonitorHeartbeat.user_id.in_(users))
            .order_by(
                DeviceMonitorHeartbeat.user_id,
                DeviceMonitorHeartbeat.received_at.desc(),
            )
        )
    ).scalars().all()
    hb_by_user: dict[int, dict] = {}
    for row in hb_rows:
        if row.user_id in hb_by_user:
            continue
        hb_by_user[row.user_id] = {
            column.name: getattr(row, column.name)
            for column in row.__table__.columns
            # ⛔ user_id ani device_id se ven NEPOSÍLAJÍ (identifikátory).
            if column.name not in {"id", "user_id", "device_id"}
        }

    # ⌚ Verze widgetu na uživatele (migrace 0080). ⛔ NEPOCHÁZÍ z tepu telefonu.
    #
    # Bere se NEJČERSTVĚJŠÍ hlášení mezi platnými tokeny uživatele. Proč ne
    # „poslední token": člověk může mít dvoje hodinky, a odvolaný token je
    # historie, ⛔ ne stav. `widget_version_at DESC NULLS LAST` ⇒ token, který
    # verzi nikdy nehlásil (widget < 1.17.0), nepřebije ten, který ji hlásí.
    #
    # ⚠️ Když to selže, dohled má ukázat „nevíme" — ⛔ ne spadnout. Verze
    # widgetu je inventář; ⛔ nesmí shodit stránku, na které se hlídají alarmy.
    widget_by_user: dict[int, tuple[Optional[str], Optional[datetime]]] = {}
    try:
        widget_rows = (
            await db.execute(
                select(
                    DeviceToken.user_id,
                    DeviceToken.widget_version,
                    DeviceToken.widget_version_at,
                )
                .where(
                    DeviceToken.user_id.in_(users),
                    DeviceToken.revoked_at.is_(None),
                    DeviceToken.widget_version.is_not(None),
                )
                .order_by(
                    DeviceToken.user_id,
                    DeviceToken.widget_version_at.desc().nullslast(),
                )
            )
        ).all()
        for uid, version, seen_at in widget_rows:
            if uid not in widget_by_user:
                widget_by_user[uid] = (version, seen_at)
    except Exception:  # noqa: BLE001
        # ⛔ Záměrně bez logu: `_log` tohohle modulu smí hlásit JEN fallback zóny.
        # Ztráta verze widgetu je ⭐ „nevíme" v dohledu, ⛔ ne provozní událost.
        widget_by_user = {}

    # ⌚ ⚪ Kdo má AKTIVNÍ spárované hodinky (D-12, 2026-09-09). ⭐ Pravidlo
    # bydlí v `wearable_source_registry` (⛔ tady žádný vlastní WHERE) — je to
    # totéž „má Garmin", které řídí coverage, freshness i report. Selhání →
    # `None` pro všechny = „nevíme" ⇒ dohled kreslí řádek widgetu jako dřív.
    garmin_owners: Optional[set[int]] = None
    try:
        from services import wearable_source_registry as _wsr
        garmin_owners = (await _wsr.platform_connected_users(db, users)).get("garmin")
    except Exception:  # noqa: BLE001
        garmin_owners = None

    from services import patient_sources_service as _pss

    patients = []
    for uid in users:
        patient_tz, patient_tz_source = tz_by_user.get(uid, (PRAGUE, TZ_SOURCE_FALLBACK))
        # 👁️ 2026-09-23: „OČEKÁVANÉ ZDROJE" per pacient (Oura / Garmin / Dexcom /
        # Libre / Health Connect — tři stavy + kotva na DATUM DAT). ⭐ Je to
        # INVENTÁŘ: ⛔ sám nevstupuje do `state` ani `reasons`, ⛔ nesahá na
        # alarmovou cestu. ⚖️ Bez souhlasu `third_party_integrations` backend
        # ⛔ nepošle ani kotvy (`items: None`). Selhání celého bloku = ❔
        # `unknown`, ⛔ ne pád stránky, na které se hlídají alarmy. ⚠️ Nový klíč
        # PRVNÍ úrovně — dohled má fail-closed allow-list
        # (`api_client._PATIENT_KEYS`), který `sources` zná od téhož dne.
        # 🩺 B7 (30. 9. 2026): blok se počítá PŘED `evaluate_patient`, protože
        # z něj (⛔ bez dalšího dotazu do DB) plyne, jestli se u pacienta
        # očekává Health Connect ⇒ jestli chybějící oprávnění je nález.
        try:
            sources = await _pss.collect_for_user(
                db, uid, now=stamp, heartbeat=hb_by_user.get(uid),
            )
        except Exception:  # noqa: BLE001
            sources = {"consent": "unknown", "items": None, "not_expected": []}
        patient = evaluate_patient(
            now=stamp,
            label=pseudonym(uid, salt),
            cgm_last_at=last_by_user.get(uid),
            night_timestamps=night_by_user.get(uid, []),
            heartbeat=hb_by_user.get(uid),
            thresholds=th,
            tz=patient_tz,
            tz_source=patient_tz_source,
            widget_version=widget_by_user.get(uid, (None, None))[0],
            widget_version_at=widget_by_user.get(uid, (None, None))[1],
            has_garmin=None if garmin_owners is None else (uid in garmin_owners),
            hc_expected=_pss.health_connect_expected_from_sources(sources, now=stamp),
        )
        patient["sources"] = sources
        patients.append(patient)
    # Nejhorší nahoře — majitel ráno kouká na první řádek.
    patients.sort(key=lambda p: (-STATE_ORDER.index(p["state"]), p["label"]))

    counts: dict[str, int] = {}
    for patient in patients:
        counts[patient["state"]] = counts.get(patient["state"], 0) + 1

    return {
        "contract": CONTRACT_VERSION,
        "patients": patients,
        # ⛔ Servisní účty do `worst_state` ani do `counts` NEVSTUPUJÍ — jinak by
        # dohled hlásil zhoršenou platformu kvůli účtu, který appku z principu
        # nikdy nespustí.
        "worst_state": worst_state(patients),
        "counts": counts,
        "service_accounts_excluded": service_excluded,
        "thresholds": {
            "cgm_gap_warn_seconds": th.cgm_gap_warn_sec,
            "cgm_gap_night_critical_seconds": th.cgm_gap_night_crit_sec,
            "cgm_gap_day_critical_seconds": th.cgm_gap_day_crit_sec,
            "heartbeat_warn_seconds": th.heartbeat_warn_sec,
            "heartbeat_critical_seconds": th.heartbeat_crit_sec,
            "night_hours_local": [th.night_start_hour, th.night_end_hour],
        },
    }


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
