"""⭐⭐ JEDINÝ REGISTR ZDROJŮ WEARABLES — kdo je „MÁ", co z nich plyne a co říct, když chybí.

═══════════════════════════════════════════════════════════════════════════
PROČ TENHLE MODUL EXISTUJE (2026-09-09)
═══════════════════════════════════════════════════════════════════════════
Rozbor ``docs/ROZBOR-WEARABLES-TRI-STAVY-2026-09-09.md`` našel 47 míst, kde se
chybějící náramek tvářil jako **porucha**. Nejhorší: Wellness skóre v reportu
pro lékařku dosazovalo za neexistující prsten Oura náhradní čísla (50/50/0,6)
a kreslilo je jako **naměřené sloupce** — 26,5 bodu ze 100 z prstenu, který
pacient nemusí vlastnit. Vedle toho pět červených řádků „Není k dispozici" a
osm výzev „Noste Garmin hodinky" pro lidi, kteří Garmin nikdy neměli.

Společný kořen: projekt neměl **žádné místo**, které by řeklo „tenhle
uživatel zdroj X používá". Jediná proxy byla „někdy nám z toho něco přiteklo".

⭐⭐ PRAVIDLO ROZŠIŘITELNOSTI — ČTI, NEŽ COKOLI ZMĚNÍŠ
═══════════════════════════════════════════════════════════════════════════
⛔ **Nikde jinde v kódu nesmí vzniknout seznam ``["oura", "garmin", ...]``.**
Každý čtenář (report, dohled, coverage, freshness, joby) iteruje
``REGISTRY`` / ``all_sources()`` z tohohle modulu.

⭐ **Přidání nového wearable = přidání JEDNOHO záznamu ``WearableSourceSpec``
do ``REGISTRY`` níže** (+ jeho metriky do ``wearable_source_priority._REGISTRY``,
pokud dodává nějakou veličinu). ⛔ Ne hledání dvaceti míst po repu. Pokud při
přidávání zdroje zjistíš, že musíš sahat i jinam než do těchhle dvou
registrů, je to chyba TOHO místa — oprav ho tak, aby četlo registr, ⛔ nepřidávej
další natvrdo zadrátovaný seznam.

Každý záznam říká:
  * ``key`` / ``label``            — klíč (shodný s ``MetricSource.source``
                                     v ``wearable_source_priority``) a název pro člověka,
  * ``detect_connected``           — ⭐ JAK SE POZNÁ, ŽE HO UŽIVATEL MÁ (explicitní
                                     akce uživatele: token / spárování). ``None`` =
                                     „neumíme poznat" → rozhoduje se z dat.
  * ``count_data_days``            — kolik dnů dat od něj v období reálně přišlo,
  * ``report_absent_items``        — co v reportu **není**, když zdroj chybí (lidsky),
  * ``report_absent_note``         — věta pro lékařku (⛔ bez žargonu),
  * ``reconnect_hint``             — rada pro stav ⛔ „připojeno, ale data nechodí".
                                     ⭐ JEN pro tenhle stav — komu zdroj chybí, tomu
                                     se nic neradí. ⚠️ Věta je ČESKY a je to
                                     kompatibilní fallback pro starší APK (viz níž).
  * ``reconnect_hint_key``         — ⭐ STABILNÍ KLÍČ téže rady (2026-09-10), který
                                     jde do mobilu jako ``hint_key`` a mobil si ho
                                     PŘELOŽÍ sám z ``.arb`` (cs / en / sk). PROČ klíč
                                     a ne překlad na serveru: serverová i18n vrstva
                                     (``utils/i18n.py``) umí jen cs/en, jazyk
                                     uživatele zná jen přes ``user_profiles.locale``
                                     (mobil tam slovenštinu posílá jako ``en``) a
                                     překlady všech tří jazyků už mobil MÁ — druhá
                                     překladatelská infrastruktura by se jen
                                     rozcházela. ⛔ Věta ``reconnect_hint`` zůstává
                                     beze změny (starší APK ji čte doslova).

TŘI STAVY (ne dva) — viz rozbor kap. 1
─────────────────────────────────────
  ✅ ``used``               — používá a data v období jsou       → normální obsah
  ⛔ ``connected_no_data``  — připojil, ale za období nic nepřišlo → říct to, poradit
  ⚪ ``not_used``           — nepoužívá (nebo nevíme a nic nepřišlo, ⭐ nebo sám
                             řekl ``dont_use``/``pause`` — W-1, ``is_watched``)
                             → ⭐ mlčet, řádky vynechat, ⛔ NIKDY nekreslit červeně,
                             ⛔ NIKDY nedosazovat náhradní číslo.

⛔ HRANICE
──────────
* Jen wearables (Oura / Garmin / Health Connect / budoucí). ⛔ CGM sem NEPATŘÍ —
  CGM má vlastní ``services/cgm_source_priority.py`` a vlastní pojistky.
* Registr NEVSTUPUJE do výpočtu dávky, IOB ani alarmů glykémie. Rozhoduje, CO SE
  O ZDROJI ŘEKNE, ne jak se počítá inzulín.
* Detekce je FAIL-SAFE: výjimka v dotazu → ``None`` („nevíme") + log, ⛔ nikdy
  pád reportu. „Nevíme" se pak chová jako „rozhodni podle dat".

═══════════════════════════════════════════════════════════════════════════
⭐⭐ KVALITA DAT = INDIVIDUÁLNÍ 100 % (zadání majitele, 2026-09-09)
═══════════════════════════════════════════════════════════════════════════
Majitel: *„Musíme se řídit tím, co uživatel sbírá. Pokud sbírám Oura ring a
Garmin data, tyhle dvě dohromady dají 100 %. Pokud hodinky na noc sundávám,
tak tam bude nějaký úbytek dat a ten by se měl v hodnocení promítnout —
individuálně u každého člověka."*

⇒ Dvě ODDĚLENÉ věci, ⛔ ne jedna:
  * **Wellness skóre** = „jak na tom pacient je" — počítá se ⛔ JEN ze zdrojů,
    které pacient má (viz ``export_report._calc_gbite_wellness``).
  * **Kvalita dat** = „jak úplná ta data jsou" — per zdroj, který pacient má:
    **100 % = jeho NEJLEPŠÍ DEN v období** (``data_quality_from_volumes``).
    Kdo nosí hodinky 16 h denně, má normál 16 h, ⛔ ne 24. Celková kvalita =
    průměr přes zdroje, které má; zdroj, který nemá, do ní ⛔ NEVSTUPUJE.

⛔⛔ Za chybějící zdroj se NIKDY nedosazuje náhradní číslo.
⭐ Obě čísla jsou individuální ⇒ ⛔ NELZE je srovnávat mezi pacienty (100 %
znamená u každého něco jiného) — report to musí říct nahlas.

Sekce reportu se ⛔ NEMAŽOU: nadpis zůstane a pod ním je jeden ze DVOU textů
(``ABSENT_TEXT_NOT_COLLECTED`` = zdroj nemá · ``ABSENT_TEXT_NO_DATA`` = má,
ale za období nic neteklo). Je to rozdíl a lékařka ho má vidět.
"""
from __future__ import annotations

import logging
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date as _date, datetime, timedelta
from typing import Any, Awaitable, Callable, Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from models.device_token import DeviceToken
from models.garmin_activity import GarminActivity
from models.garmin_ciq_sample import GarminCiqSample
from models.garmin_daily_data import GarminDailyData
from models.garmin_realtime_reading import GarminRealtimeReading
from models.health_connect_daily import HealthConnectDaily, hc_den_ma_hodnotu
from models.health_connect_hr_reading import HealthConnectHRReading
from models.oura_daily_readiness import OuraDailyReadiness
from models.oura_daily_sleep import OuraDailySleep
from models.oura_heartrate import OuraHeartrate
from models.oura_token import OuraToken

logger = logging.getLogger(__name__)

# ── stavy přítomnosti zdroje v reportu ────────────────────────────────────
PRESENCE_USED = "used"
PRESENCE_CONNECTED_NO_DATA = "connected_no_data"
PRESENCE_NOT_USED = "not_used"

# ── ⭐ DVA texty pro sekci bez obsahu (zadání majitele) — ⛔ nezaměňovat ────
#: ⚪ Pacient zdroj nemá. Nadpis sekce zůstane, pod ním tahle věta.
ABSENT_TEXT_NOT_COLLECTED = "Tato data pacient nesbírá"
#: ⛔ Pacient zdroj má (připojený), ale za období nic nedorazilo.
ABSENT_TEXT_NO_DATA = "Data za toto období chybí"

# ── ⭐ ZÁMĚR uživatele ke zdroji (tabulka ``user_data_sources``, migrace 0081) ──
# PROČ: do teď se „chci, abyste to hlídali" ODVOZOVALO z faktu „je tu token".
# Jenže Health Connect žádný fakt nemá a „mám hodinky, ale jsou týden v servisu"
# se faktem vyjádřit nedá. Záměr je proto SAMOSTATNÁ informace, kterou řekne
# uživatel (nebo wizard / systém za něj) — viz ``SourceOwnership.watch``.
# ⛔ V DB záměrně NENÍ ENUM (přidání hodnoty = migrace); validuje se tady
# a router vstup kontroluje přes ``VALID_INTENTS`` / ``is_valid_source_key``.
INTENT_USE = "use"
INTENT_DONT_USE = "dont_use"
INTENT_PAUSE = "pause"
VALID_INTENTS = (INTENT_USE, INTENT_DONT_USE, INTENT_PAUSE)

#: Kdo záměr zapsal — má význam: „uživatel to řekl sám" ≠ „wizard to
#: předvyplnil" ≠ „systém to odvodil". Proto se defaulty ⛔ nedoplňují.
SET_BY_USER = "user"
SET_BY_WIZARD = "wizard"
SET_BY_SYSTEM = "system"
VALID_SET_BY = (SET_BY_USER, SET_BY_WIZARD, SET_BY_SYSTEM)

DetectFn = Callable[[Any, int], Awaitable[Optional[bool]]]
DataDaysFn = Callable[[Any, int, datetime, datetime, str], Awaitable[int]]
SinceFn = Callable[[Any, int], Awaitable[Optional[datetime]]]
#: (db, user_id, d_from, d_to, tz_name) → {lokální den: počet jednotek dat}
VolumeFn = Callable[[Any, int, _date, _date, str], Awaitable[dict]]
#: (db, user_id) → (kdy data naposledy VZNIKLA, popis kotvy „data"/„inserted")
AnchorFn = Callable[[Any, int], Awaitable[tuple[Optional[datetime], Optional[str]]]]
#: ⭐ (db, user_ids) → množina user_id z ``user_ids``, kteří zdroj MAJÍ
#: (platformní varianta ``detect_connected`` pro dohled — jedním dotazem,
#: ⛔ ne N dotazy per uživatel).
ConnectedUsersFn = Callable[[Any, Iterable[int]], Awaitable[set[int]]]


@dataclass(frozen=True)
class FreshnessSpec:
    """Jak se u zdroje pozná ⛔ „mám a NETEČE" (čerstvost pro ``/statistics/source-freshness``).

    ⭐ Prahy bydlí TADY, ⛔ ne v routeru — router jen iteruje registr.
    """
    #: realtime | daily
    kind: str
    #: očekávaná kadence dat v minutách
    interval_min: int
    #: stale = stáří > stale_factor × interval_min
    stale_factor: float
    #: kdy data naposledy VZNIKLA (⛔ ne kdy jsme řádek vložili)
    anchor: AnchorFn
    #: klíč akce pro mobil, když je zdroj stale (None = jen informativně)
    stale_hint: Optional[str] = None


@dataclass(frozen=True)
class WearableSourceSpec:
    """Jeden zdroj wearables. ⭐ Přidání zdroje = jeden takovýhle záznam."""
    key: str
    label: str
    #: Jak se zdroj jmenuje ve větě pro lékařku („prsten Oura", „hodinky Garmin").
    device_noun: str
    #: ⭐ Pozitivní detekce „uživatel to MÁ". True/False, nebo None = neumíme poznat.
    detect_connected: DetectFn
    #: Kolik dnů dat od zdroje v období reálně přišlo.
    count_data_days: DataDaysFn
    #: Lidsky: co v reportu NENÍ, když zdroj chybí.
    report_absent_items: tuple[str, ...]
    #: Věta pro lékařku, když pacient zdroj nepoužívá. ⛔ Bez žargonu.
    report_absent_note: str
    #: Rada pro stav ⛔ „připojeno, ale data nechodí". ⭐ Jen pro tenhle stav.
    reconnect_hint: str
    #: Dokumentace detekce (ukazuje se v testech a v dohledu, ne lékařce).
    detection_note: str
    # ── volitelné (2026-09-09, Vlna 0 server) — nový zdroj je doplní, když má čím ──
    #: Kdy uživatel zdroj připojil (pro stav ⛔ „připojeno, nikdy nedorazilo").
    connected_since: Optional[SinceFn] = None
    #: Denní tabulka s ``date`` pro pokrytí (``compute_wearables_coverage``).
    coverage_daily_model: Any = None
    #: ⭐ N19 (run5, 31. 10. 2026): volitelná SQL podmínka „řádek denní tabulky
    #: nese data" (callable bez argumentů). None = každý řádek je den s daty.
    coverage_daily_filter: Optional[Callable[[], Any]] = None
    #: ⭐ Objem dat per lokální den — základ „kvality dat" (100 % = nejlepší den).
    daily_volume: Optional[VolumeFn] = None
    #: Jednotka objemu pro člověka („vzorků tepu", „záznamů").
    volume_unit: str = "záznamů"
    #: Čerstvost (⛔ „mám a neteče" pro mobil). None = zdroj čerstvost neměří.
    freshness: Optional[FreshnessSpec] = None
    #: ⭐ Platformní detekce pro DOHLED (Vlna 1, 2026-09-09): kteří z daných
    #: uživatelů zdroj mají — jedním dotazem. ⚠️ MUSÍ odpovídat témuž pravidlu
    #: jako ``detect_connected`` (stejný WHERE); bez ní se dohled propadne na
    #: smyčku přes ``detect_connected`` per uživatel (pomalejší, ale pravdivé).
    #: ``None`` + ``detect_connected`` vracející ``None`` (HC) = ⛔ nevíme.
    connected_users: Optional[ConnectedUsersFn] = None
    #: ⭐ (2026-09-09, export pro lékaře) Tabulky s MĚŘENÍMI tohoto zdroje —
    #: to, co se na přání pacienta dá z jednoho exportu vynechat
    #: (``export_report`` je pro ten jeden build reportu skryje, viz
    #: ``data_models_for``). ⛔ NIKDY sem nepatří tokeny, párování ani
    #: bookkeeping synchronizace (``oura_tokens``, ``device_tokens``,
    #: ``garmin_connections``, ``garmin_ciq_agg_state``): fakt „připojeno"
    #: musí zůstat vidět i ve zprávě, ze které se data vynechala.
    #: Prázdné = zdroj neumí vynechat (report ho ukáže, jako by nebyl v seznamu).
    data_models: tuple[Any, ...] = ()
    #: ⭐ (2026-09-10, i18n rady) Stabilní klíč rady ``reconnect_hint`` pro mobil
    #: (``DataSourceOut.hint_key``). Mobil má k témuž klíči text v
    #: ``mobile/lib/l10n/app_{cs,en,sk}.arb`` (``dataSourceHint<CamelCase>``)
    #: a ⭐ preferuje ho před českou větou ``hint``; klíč, který nezná (nový
    #: wearable přidaný dřív, než ho appka umí přeložit), ⇒ ukáže větu.
    #: ⛔ Klíč se po vydání NEPŘEJMENOVÁVÁ — starší APK by o překlad přišlo
    #: (spadlo by na českou větu; nic se nerozbije, ale je to tichá regrese).
    #: Prázdné = odvodí se ``"<key>_reconnect"`` (``hint_key_for``), ⛔ nikdy "".
    reconnect_hint_key: str = ""


# ═══════════════════════════════════════════════════════════════════════════
#  Detekce „MÁ" — explicitní akce uživatele, ⛔ ne „někdy přitekla data"
# ═══════════════════════════════════════════════════════════════════════════

async def _detect_oura(db, user_id: int) -> Optional[bool]:
    """Oura = řádek v ``oura_tokens`` (uživatel prošel OAuth; disconnect ho maže)."""
    n = (await db.execute(
        select(func.count(OuraToken.id)).where(OuraToken.user_id == user_id)
    )).scalar() or 0
    return n > 0


async def _detect_garmin(db, user_id: int) -> Optional[bool]:
    """Garmin CIQ = aktivní device token (``revoked_at IS NULL``).

    ⚠️ Záměrně NE ``garmin_connections`` — server-login cesta je od 03/2026
    mrtvá (SSO), skutečná data chodí jen z widgetu přes device token.
    """
    n = (await db.execute(
        select(func.count(DeviceToken.id)).where(
            DeviceToken.user_id == user_id,
            DeviceToken.device_type == "garmin_ciq",
            DeviceToken.revoked_at.is_(None),
        )
    )).scalar() or 0
    return n > 0


async def _detect_health_connect(db, user_id: int) -> Optional[bool]:
    """⛔ Health Connect dnes NEMÁ pozitivní detekci (žádný token, žádné
    párování — jen mobil, který ručně pošle řádky). Vracíme ``None`` = „nevíme",
    a o přítomnosti rozhodnou data v období. Viz komentář u
    ``proactive_alerts_service.COVERAGE_NO_ATTENTION_SOURCES``: vrátit HC do
    pozitivní detekce lze až s hlášením udělených oprávnění z mobilu.
    """
    return None


# ── ⭐ Platformní varianta detekce (dohled, Vlna 1) — TÝŽ WHERE jako výš ──
# PROČ zvlášť: dohled se ptá „má tenhle zdroj VŮBEC NĚKDO?" pro všechny
# aktivní účty naráz (à 5 min z hlídače + každé otevření /system). Smyčka
# ``detect_connected`` per uživatel by byla N×3 dotazů; tady je to jeden
# dotaz na zdroj. ⚠️ Pravidlo je záměrně opsané 1:1 z ``_detect_*`` — kdo
# změní jedno, změní i druhé (test ``test_wearables_dohled_tri_stavy`` to hlídá
# aspoň na tvaru: obojí musí dát stejnou odpověď pro stejný stav DB).

async def _connected_users_oura(db, user_ids: Iterable[int]) -> set[int]:
    ids = list(user_ids)
    if not ids:
        return set()
    rows = (await db.execute(
        select(func.distinct(OuraToken.user_id)).where(OuraToken.user_id.in_(ids))
    )).all()
    return {int(r[0]) for r in rows if r[0] is not None}


async def _connected_users_garmin(db, user_ids: Iterable[int]) -> set[int]:
    ids = list(user_ids)
    if not ids:
        return set()
    rows = (await db.execute(
        select(func.distinct(DeviceToken.user_id)).where(
            DeviceToken.user_id.in_(ids),
            DeviceToken.device_type == "garmin_ciq",
            DeviceToken.revoked_at.is_(None),
        )
    )).all()
    return {int(r[0]) for r in rows if r[0] is not None}


# ── Od kdy je zdroj připojený (pro ⛔ „připojeno, nikdy nedorazilo") ──────

def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Naivní datetime ber jako UTC (sloupce jsou timestamptz, ale kotva se
    skládá z víc tabulek — jediné naivní datetime by shodilo odečet)."""
    if dt is None:
        return None
    from datetime import timezone as _tz
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=_tz.utc)


async def _since_oura(db, user_id: int) -> Optional[datetime]:
    return _as_utc((await db.execute(
        select(func.min(OuraToken.created_at)).where(OuraToken.user_id == user_id)
    )).scalar())


async def _since_garmin(db, user_id: int) -> Optional[datetime]:
    """Nejstarší AKTIVNÍ token (po opakovaném párování jich může být víc)."""
    return _as_utc((await db.execute(
        select(func.min(DeviceToken.created_at)).where(
            DeviceToken.user_id == user_id,
            DeviceToken.device_type == "garmin_ciq",
            DeviceToken.revoked_at.is_(None),
        )
    )).scalar())


# ═══════════════════════════════════════════════════════════════════════════
#  Dny s daty v období (per zdroj)
# ═══════════════════════════════════════════════════════════════════════════

def _local_dates(period_from: datetime, period_to: datetime, tz_name: str) -> tuple[_date, _date]:
    """[from, to) v instantech → uzavřený rozsah LOKÁLNÍCH dat pro tabulky s ``date``.

    ⚠️ R-2 c (3. 11. 2026, oprava docstringu — chování beze změny): vrací
    ``d_to`` = lokální datum ``period_to`` VČETNĚ (u reportu = DNEŠEK). Dřívější
    věta „poslední zahrnutý den je o den dřív" neplatila. Tenhle počet určuje
    STAV zdroje (čte ho i mobil přes přehled / nepoužívané zdroje) ⇒ ⛔ neměnit;
    report si uzavřené dny bere zvlášť (``build_report_data_quality`` −1 den,
    ``export_report._r19_uzavrene_dny_zdroju``, ``report_*`` pole kvality).
    ⚠️ Spánek se ukládá pod datem probuzení, takže noc „včera → dnes" má datum
    dneška; report to řeší zvlášť (viz ``_resolved_sleep_by_date``). Tady jde jen
    o hrubý počet dnů se záznamem, ne o klinickou metriku.
    """
    tz = ZoneInfo(tz_name)
    d_from = period_from.astimezone(tz).date()
    d_to = period_to.astimezone(tz).date()
    return d_from, d_to


async def _distinct_dates(db, model, user_id: int, d_from: _date, d_to: _date,
                          *extra) -> int:
    """``extra`` = další podmínky (N19: HC den jen s aspoň jednou hodnotou)."""
    return (await db.execute(
        select(func.count(func.distinct(model.date))).where(
            model.user_id == user_id, model.date >= d_from, model.date <= d_to,
            *extra,
        )
    )).scalar() or 0


async def _distinct_local_days(db, model, user_id: int, period_from: datetime,
                               period_to: datetime, tz_name: str) -> int:
    day_expr = func.date(func.timezone(tz_name, model.timestamp))
    return (await db.execute(
        select(func.count(func.distinct(day_expr))).where(
            model.user_id == user_id,
            model.timestamp >= period_from,
            model.timestamp < period_to,
        )
    )).scalar() or 0


async def _days_oura(db, user_id, period_from, period_to, tz_name) -> int:
    d_from, d_to = _local_dates(period_from, period_to, tz_name)
    sleep = await _distinct_dates(db, OuraDailySleep, user_id, d_from, d_to)
    ready = await _distinct_dates(db, OuraDailyReadiness, user_id, d_from, d_to)
    return max(sleep, ready)


async def _days_garmin(db, user_id, period_from, period_to, tz_name) -> int:
    rt = await _distinct_local_days(db, GarminRealtimeReading, user_id,
                                    period_from, period_to, tz_name)
    d_from, d_to = _local_dates(period_from, period_to, tz_name)
    daily = await _distinct_dates(db, GarminDailyData, user_id, d_from, d_to)
    return max(rt, daily)


async def _days_health_connect(db, user_id, period_from, period_to, tz_name) -> int:
    d_from, d_to = _local_dates(period_from, period_to, tz_name)
    # ⭐ N19 (run5, 31. 10. 2026; DK11): řádek se samými `null` ⛔ není den s daty.
    daily = await _distinct_dates(db, HealthConnectDaily, user_id, d_from, d_to,
                                  hc_den_ma_hodnotu())
    hr = await _distinct_local_days(db, HealthConnectHRReading, user_id,
                                    period_from, period_to, tz_name)
    return max(daily, hr)


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ Objem dat per lokální den — základ individuální „kvality dat"
# ═══════════════════════════════════════════════════════════════════════════
# PROČ „objem", ne „byl/nebyl den": majitel chce vidět, že hodinky sundané na
# noc = méně dat než jeho nejlepší den. To poznáme jen z POČTU vzorků za den
# (Garmin posílá ~1 vzorek/min, když jsou hodinky v dosahu; Oura ~1 vzorek
# tepu / 5 min; HC tep podle telefonu). Denní tabulky (1 řádek/den) by dávaly
# jen 0/1 a „16 h vs 24 h" by zmizelo.
# ⚠️ Fallback: když v období nejsou ŽÁDNÉ vzorky, ale denní řádky ano
# (starší data, účet bez scope tepu), bere se přítomnost denních řádků (0/1,
# u Oury 0–2 = spánek + readiness). Jednotka se pak liší — proto ji nese
# ``volume_unit`` a report ji vypisuje.

def _local_day_bounds(d_from: _date, d_to: _date, tz_name: str) -> tuple[datetime, datetime]:
    """Uzavřený rozsah lokálních dat → [instant_from, instant_to) v UTC."""
    tz = ZoneInfo(tz_name)
    start = datetime(d_from.year, d_from.month, d_from.day, tzinfo=tz)
    end = datetime(d_to.year, d_to.month, d_to.day, tzinfo=tz) + timedelta(days=1)
    from datetime import timezone as _tz
    return start.astimezone(_tz.utc), end.astimezone(_tz.utc)


async def _count_per_local_day(db, model, user_id: int, d_from: _date, d_to: _date,
                               tz_name: str) -> dict:
    """{lokální den: počet řádků} pro tabulku s ``timestamp``."""
    p_from, p_to = _local_day_bounds(d_from, d_to, tz_name)
    day_expr = func.date(func.timezone(tz_name, model.timestamp))
    rows = (await db.execute(
        select(day_expr, func.count()).where(
            model.user_id == user_id,
            model.timestamp >= p_from,
            model.timestamp < p_to,
        ).group_by(day_expr)
    )).all()
    out: dict = {}
    for day, n in rows:
        if day is None:
            continue
        if isinstance(day, datetime):
            day = day.date()
        out[day] = int(n or 0)
    return out


async def _presence_per_date(db, model, user_id: int, d_from: _date, d_to: _date,
                             *extra) -> dict:
    """{den: 1} pro denní tabulku s ``date`` (fallback, jednotka = „záznam").

    ``extra`` = další podmínky (N19: HC den jen s aspoň jednou hodnotou)."""
    rows = (await db.execute(
        select(func.distinct(model.date)).where(
            model.user_id == user_id, model.date >= d_from, model.date <= d_to,
            *extra,
        )
    )).all()
    out: dict = {}
    for (day,) in rows:
        if day is not None:
            out[day] = 1
    return out


def _merge_presence(*maps: Mapping) -> dict:
    out: dict = {}
    for m in maps:
        for d, n in m.items():
            out[d] = out.get(d, 0) + int(n or 0)
    return out


async def _volume_oura(db, user_id, d_from, d_to, tz_name) -> dict:
    hr = await _count_per_local_day(db, OuraHeartrate, user_id, d_from, d_to, tz_name)
    if hr:
        return hr
    return _merge_presence(
        await _presence_per_date(db, OuraDailySleep, user_id, d_from, d_to),
        await _presence_per_date(db, OuraDailyReadiness, user_id, d_from, d_to),
    )


async def _volume_garmin(db, user_id, d_from, d_to, tz_name) -> dict:
    rt = await _count_per_local_day(db, GarminRealtimeReading, user_id, d_from, d_to, tz_name)
    if rt:
        return rt
    return await _presence_per_date(db, GarminDailyData, user_id, d_from, d_to)


async def _volume_health_connect(db, user_id, d_from, d_to, tz_name) -> dict:
    hr = await _count_per_local_day(db, HealthConnectHRReading, user_id, d_from, d_to, tz_name)
    if hr:
        return hr
    return await _presence_per_date(db, HealthConnectDaily, user_id, d_from, d_to,
                                    hc_den_ma_hodnotu())  # N19


# ═══════════════════════════════════════════════════════════════════════════
#  Kotvy čerstvosti — kdy data naposledy VZNIKLA (⛔ ne kdy jsme je vložili)
# ═══════════════════════════════════════════════════════════════════════════

async def _anchor_oura(db, user_id: int) -> tuple[Optional[datetime], Optional[str]]:
    """Přesunuto z ``routers/statistics.py`` (2026-09-04, rozbor Oura Fable):
    ``greatest(max(oura_heartrate.timestamp), max(oura_daily_sleep.bedtime_end))``
    = ``data``; fallback ``max(created_at)`` = ``inserted`` (staré řádky bez
    ``bedtime_end`` — ⛔ jinak by `ever=False` = tiché „všechno OK")."""
    hr_last = (await db.execute(
        select(func.max(OuraHeartrate.timestamp)).where(OuraHeartrate.user_id == user_id)
    )).scalar()
    bed_last = (await db.execute(
        select(func.max(OuraDailySleep.bedtime_end)).where(OuraDailySleep.user_id == user_id)
    )).scalar()
    candidates = [_as_utc(t) for t in (hr_last, bed_last) if t is not None]
    if candidates:
        return max(candidates), "data"
    created_last = (await db.execute(
        select(func.max(OuraDailySleep.created_at)).where(OuraDailySleep.user_id == user_id)
    )).scalar()
    return _as_utc(created_last), ("inserted" if created_last else None)


async def _anchor_garmin(db, user_id: int) -> tuple[Optional[datetime], Optional[str]]:
    last = (await db.execute(
        select(func.max(GarminRealtimeReading.timestamp))
        .where(GarminRealtimeReading.user_id == user_id)
    )).scalar()
    return _as_utc(last), ("data" if last else None)


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐⭐ REGISTR — jediné místo. Nový wearable = nový záznam sem (a metriky do
#  wearable_source_priority._REGISTRY). ⛔ Nic jiného se měnit nemá.
# ═══════════════════════════════════════════════════════════════════════════
REGISTRY: tuple[WearableSourceSpec, ...] = (
    WearableSourceSpec(
        key="oura",
        label="Oura Ring",
        device_noun="prsten Oura",
        detect_connected=_detect_oura,
        count_data_days=_days_oura,
        report_absent_items=(
            "HRV (variabilita tepu)", "připravenost (readiness)", "skóre spánku",
            "noční teplota", "noční saturace z prstenu",
        ),
        report_absent_note=(
            "Pacient nepoužívá prsten Oura — report proto neobsahuje HRV, "
            "připravenost, skóre spánku ani noční teplotu a Wellness skóre se "
            "počítá jen ze složek, které k dispozici jsou."
        ),
        reconnect_hint=(
            "Prsten Oura je připojený, ale za sledované období nedorazila žádná "
            "data — obvykle pomůže otevřít aplikaci Oura (prsten nahrává do "
            "cloudu až po jejím otevření)."
        ),
        # ⚠️ Jiná věc než ``freshness.stale_hint="open_oura_app"`` (to je klíč
        # AKCE pro notifikaci na pozadí); tohle je klíč TEXTU rady v hubu.
        reconnect_hint_key="oura_open_app",
        detection_note="řádek v oura_tokens (UNIQUE user_id)",
        connected_since=_since_oura,
        coverage_daily_model=OuraDailySleep,
        daily_volume=_volume_oura,
        volume_unit="vzorků tepu",
        # Oura syncuje ~1×/den retrospektivně (po otevření appky) → denní
        # práh 48 h = 24 h kadence + 6 h poller + rezerva (rozbor 2026-09-04).
        freshness=FreshnessSpec(kind="daily", interval_min=1440, stale_factor=2.0,
                                anchor=_anchor_oura, stale_hint="open_oura_app"),
        connected_users=_connected_users_oura,
        # měření prstenu (⛔ ne oura_tokens — to je fakt „připojeno")
        data_models=(OuraDailySleep, OuraDailyReadiness, OuraHeartrate),
    ),
    WearableSourceSpec(
        key="garmin",
        label="Garmin",
        device_noun="hodinky Garmin",
        detect_connected=_detect_garmin,
        count_data_days=_days_garmin,
        report_absent_items=(
            "stres", "Body Battery", "korelace stres × glykémie",
            "Body Battery × riziko hypoglykémie", "dechová frekvence",
            "minimum saturace", "patra / aktivní minuty / vzdálenost",
        ),
        report_absent_note=(
            "Pacient nepoužívá hodinky Garmin — report proto neobsahuje stres, "
            "Body Battery ani jejich vztah ke glykémii; kroky a spánek jsou "
            "v reportu jen tehdy, když je dodává jiný zdroj."
        ),
        reconnect_hint=(
            "Hodinky Garmin jsou spárované, ale za sledované období nedorazila "
            "žádná data — zkontrolujte, že na hodinkách běží widget GlucoBite a "
            "telefon má připojení."
        ),
        reconnect_hint_key="garmin_check_widget",
        detection_note="device_tokens: device_type='garmin_ciq' AND revoked_at IS NULL",
        connected_since=_since_garmin,
        coverage_daily_model=GarminDailyData,
        daily_volume=_volume_garmin,
        volume_unit="minutových vzorků",
        # CIQ = push per minutu, když jsou hodinky v dosahu; běžné mezery
        # (nabíječka, mimo dosah) → 90 min (30 × 3), ať to falešně nealarmuje.
        freshness=FreshnessSpec(kind="realtime", interval_min=30, stale_factor=3,
                                anchor=_anchor_garmin, stale_hint=None),
        connected_users=_connected_users_garmin,
        # měření hodinek: minutové vzorky, denní rollup, aktivity, surové CIQ
        # vzorky (⛔ ne device_tokens / garmin_connections / garmin_ciq_agg_state)
        data_models=(GarminRealtimeReading, GarminDailyData, GarminActivity,
                     GarminCiqSample),
    ),
    WearableSourceSpec(
        key="health_connect",
        label="Health Connect",
        device_noun="Health Connect (telefon)",
        detect_connected=_detect_health_connect,
        count_data_days=_days_health_connect,
        report_absent_items=("kroky a spánek z telefonu", "tep z telefonu"),
        report_absent_note=(
            "Pacient nepoužívá Health Connect (data z telefonu) — kroky, spánek "
            "a tep jsou v reportu jen tehdy, když je dodává jiný zdroj."
        ),
        reconnect_hint=(
            "Health Connect je zapnutý, ale za sledované období nedorazila žádná "
            "data — v aplikaci GlucoBite otevřete „Přehled dat“ a potáhněte dolů."
        ),
        reconnect_hint_key="health_connect_pull_refresh",
        detection_note="⛔ bez pozitivní detekce (None) — rozhoduje se z dat",
        connected_since=None,
        coverage_daily_model=HealthConnectDaily,
        coverage_daily_filter=hc_den_ma_hodnotu,  # N19: samé `null` ≠ den s daty
        daily_volume=_volume_health_connect,
        volume_unit="vzorků tepu z telefonu",
        # ⛔ HC čerstvost neměříme: do serveru se HC data dostanou jen ručním
        # potažením obrazovky (viz proactive_alerts_service.COVERAGE_NO_ATTENTION_SOURCES).
        freshness=None,
        data_models=(HealthConnectDaily, HealthConnectHRReading),
    ),
    # ⭐ Nový wearable? Přidej WearableSourceSpec SEM. Příklad:
    # WearableSourceSpec(
    #     key="whoop", label="WHOOP", device_noun="náramek WHOOP",
    #     detect_connected=_detect_whoop,        # např. řádek ve whoop_tokens
    #     count_data_days=_days_whoop,           # distinct dny ve whoop_daily
    #     report_absent_items=("zátěž (strain)", "regenerace"),
    #     report_absent_note="Pacient nepoužívá náramek WHOOP — …",
    #     reconnect_hint="Náramek WHOOP je připojený, ale …",
    #     reconnect_hint_key="whoop_open_app",  # + text do mobile/lib/l10n/app_{cs,en,sk}.arb
    #     detection_note="řádek ve whoop_tokens",
    #     connected_since=_since_whoop,          # min(whoop_tokens.created_at)
    #     coverage_daily_model=WhoopDaily,       # denní tabulka s `date`
    #     daily_volume=_volume_whoop,            # {den: počet vzorků}
    #     volume_unit="vzorků",
    #     freshness=FreshnessSpec("daily", 1440, 2.0, _anchor_whoop, None),
    #     connected_users=_connected_users_whoop,  # dohled: kdo ho má (1 dotaz)
    #     data_models=(WhoopDaily, WhoopSample),   # měření (⛔ ne whoop_tokens)
    # ),
    # …a jeho metriky do services/wearable_source_priority._REGISTRY.
)

_BY_KEY: dict[str, WearableSourceSpec] = {s.key: s for s in REGISTRY}


def all_sources() -> tuple[WearableSourceSpec, ...]:
    """Všechny zdroje ve stabilním pořadí registru."""
    return REGISTRY


def source_keys() -> tuple[str, ...]:
    return tuple(s.key for s in REGISTRY)


def spec_for(key: str) -> Optional[WearableSourceSpec]:
    return _BY_KEY.get(key)


def is_valid_source_key(key: str) -> bool:
    """⭐ Je ``key`` klíč zdroje z REGISTRU? Router tím validuje vstup
    (``user_data_sources.source_key`` je VARCHAR bez ENUMu — záměrně, ať
    přidání wearable zůstane „jeden záznam v registru", ne migrace).
    Jde přes ``_BY_KEY``, ⛔ žádný druhý seznam klíčů."""
    return isinstance(key, str) and key in _BY_KEY


def label_for(key: str) -> str:
    spec = _BY_KEY.get(key)
    return spec.label if spec else key


def device_label(key: str) -> str:
    """⭐ Název zdroje tak, jak ho čte PACIENT i LÉKAŘKA („Hodinky Garmin",
    „Prsten Oura", „Health Connect (telefon)") — ``device_noun`` s velkým
    písmenem na začátku. Jedno místo pro dialog v mobilu (``label`` v
    ``/export/unused-sources-with-data``) i pro větu ve zprávě
    (``excluded_note``): co pacient v dialogu vynechal, to lékařka pod týmž
    jménem najde ve zprávě. Neznámý klíč → klíč (nikdy výjimka)."""
    spec = _BY_KEY.get(key)
    if spec is None:
        return key
    noun = spec.device_noun or spec.label or key
    return noun[:1].upper() + noun[1:]


def hint_key_for(spec: WearableSourceSpec) -> str:
    """⭐ JEDINÉ místo, odkud router bere ``hint_key`` (2026-09-10).

    Vrací ``spec.reconnect_hint_key``; když ho záznam nemá (nový wearable,
    stub v testu), odvodí ``"<key>_reconnect"``. ⛔ NIKDY prázdný řetězec:
    mobil rozlišuje „klíč nepřišel" (starší server ⇒ ukáže větu ``hint``)
    od „klíč přišel, ale neznám ho" (⇒ taky ukáže větu) — prázdný klíč by
    byl třetí, nesmyslný stav. Odvozený klíč mobil nezná ⇒ spadne na větu,
    což je přesně ten srozumitelný fallback, ⛔ ne prázdné místo.
    """
    key = (spec.reconnect_hint_key or "").strip()
    if key:
        return key
    return f"{spec.key}_reconnect"


def data_models_for(keys: Iterable[str]) -> tuple:
    """⭐ Tabulky s měřeními daných zdrojů (``WearableSourceSpec.data_models``),
    sloučené a bez duplicit — pro ``export_report``, který je pro JEDEN build
    reportu skryje, když pacient zdroj z exportu vynechal. Neznámý klíč se
    tiše přeskočí (validace patří routeru, tady jde o fail-safe)."""
    out: list = []
    for key in keys:
        spec = _BY_KEY.get(key)
        if spec is None:
            continue
        for model in spec.data_models:
            if model not in out:
                out.append(model)
    return tuple(out)


def _dny(n: int) -> str:
    """Česky správný tvar „N den / dny / dní" pro věty ve zprávě."""
    n = int(n)
    if n == 1:
        return "1 den"
    if 2 <= n <= 4:
        return f"{n} dny"
    return f"{n} dní"


def excluded_note(sources: Iterable[Mapping[str, Any]]) -> str:
    """🔴 Věta pro lékařku, když pacient zdroj z TÉHLE zprávy vynechal.

    Vstup = ``overview["sources"]``; vrací "" když nikdo nic nevynechal.
    ⭐ PROČ MUSÍ EXISTOVAT: report čte lékařka. Tiše vynechaná data jsou
    horší než ta funkce vůbec — rozhodovala by nad neúplným obrazem a
    nevěděla by o tom. Doktrína tří stavů (víme OK / víme problém / NEVÍME)
    má tady poctivý ČTVRTÝ případ: „chybí to, protože si to pacient přál"
    — a ten se ⛔ nesmí tvářit jako prázdné místo ani jako „nesbírá".
    Ve zprávě se vypisuje přes ``summary`` (sekce „Zdroje dat v tomto
    reportu"), takže šablona nepotřebuje vlastní větev.
    """
    excl = [s for s in sources if s.get("excluded_by_patient") is True]
    if not excl:
        return ""
    items = ", ".join(
        f'{device_label(s["key"])} ({_dny(s.get("days", 0))} s daty v období)'
        for s in excl)
    if len(excl) == 1:
        return f"Na přání pacienta byl z této zprávy vynechán zdroj: {items}."
    return f"Na přání pacienta byly z této zprávy vynechány zdroje: {items}."


def metrics_for(key: str) -> tuple[str, ...]:
    """Které metriky (podle ``wearable_source_priority``) zdroj dodává.

    ⭐ Odvozeno inverzí registru priorit — ⛔ žádný druhý seznam k udržování.
    Lazy import: modul priorit importuje odsud ``SOURCE_LABELS``.
    """
    from services import wearable_source_priority as _prio
    return tuple(
        metric for metric, sources in _prio.metric_registry().items()
        if any(s.source == key for s in sources)
    )


# ═══════════════════════════════════════════════════════════════════════════
#  Vlastnictví (fakt „připojeno") per uživatel
# ═══════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class SourceOwnership:
    """Co o zdroji víme per uživatel — ⭐ DVĚ RŮZNÉ VĚCI, ⛔ nezaměňovat:

    * ``connected`` = **FAKT** („je tu token / je spárováno"). Zjišťuje ho
      server SÁM z DB (``WearableSourceSpec.detect_connected``).
    * ``watch``     = **ZÁMĚR** („chci, abyste to hlídali"). Řekl ho UŽIVATEL
      (``user_data_sources``, migrace 0081); server ho neodvozuje.

    🪤 Do 2026-09-09 se záměr ODVOZOVAL z faktu — a to je přesně ta chyba:
    Health Connect žádný fakt nemá (``connected=None`` navždy) a „mám hodinky,
    ale jsou týden v servisu" se faktem vyjádřit nedá (token tam pořád je,
    dohled křičí „data nechodí"). Proto jsou to od teď dvě pole a kdo chce
    záměr, sáhne si po ``watch`` — ⛔ ``is_configured()`` se NEMĚNÍ.
    """
    key: str
    label: str
    #: True = má (explicitní akce), False = nemá, None = neumíme poznat.
    connected: Optional[bool]
    #: Kdy připojil (jen když ``connected`` a zdroj to umí říct). Pro stav
    #: ⛔ „připojeno, ale nikdy nic nedorazilo" — bez data by šel jen uhodnout.
    since: Optional[datetime] = None
    #: ⭐ ZÁMĚR uživatele (``INTENT_*``) tak, jak je v ``user_data_sources``.
    #: ``None`` = uživatel se nevyjádřil (řádek neexistuje) — ⛔ NENÍ totéž co
    #: ``INTENT_USE``; „nic neřekl" a „řekl use" se liší a ``set_by`` má význam.
    intent: Optional[str] = None
    #: ⭐ POČÍTANÉ z ``intent`` (⛔ ne zadávané) — JEDINÉ pravidlo čtení v celém
    #: projektu, ⛔ nikde ho neopisuj jinak::
    #:
    #:     watch = intent not in (INTENT_DONT_USE, INTENT_PAUSE)
    #:
    #: ⭐ Bez řádku v user_data_sources ⇒ intent=None ⇒ watch=True ⇒ ⭐ PŘESNĚ
    #:    dnešní chování. Nasazení téhle změny nesmí nikomu nic změnit — a nezmění.
    #: ⛔ ``watch`` NIKDY nevstupuje do IOB, bolusu ani alarmů glykémie — je to
    #: popisná/dohledová vrstva („o tomhle zdroji mluv / mlč").
    watch: bool = True


def watch_from_intent(intent: Optional[str]) -> bool:
    """⭐ Jediné místo, kde se ze záměru dělá ``watch`` (viz ``SourceOwnership.watch``).

    ``None`` (nevyjádřil se) i ``INTENT_USE`` ⇒ True; ``dont_use`` / ``pause``
    ⇒ False. Neznámá hodnota (nikdy by v DB být neměla, viz ``set_source_intent``)
    ⇒ True = ⭐ fail-open na dnešní chování, ⛔ ne tiché umlčení zdroje.
    """
    return intent not in (INTENT_DONT_USE, INTENT_PAUSE)


def is_watched(own: Optional["SourceOwnership"]) -> bool:
    """⭐ JEDINÉ místo, kde se čtenáři ptají „mám tenhle zdroj HLÍDAT?" (W-1, 2026-09-09).

    Čtenáři = ``/statistics/source-freshness``, ``compute_wearables_coverage``
    (proaktivní upozornění „📡 data chybí") a ``build_overview`` (report pro
    lékařku). ⛔ Do 2026-09-09 ``watch`` nikdo NEČETL — appka slíbila „řekni,
    že hodinky nepoužíváš, a přestaneme tě s nimi otravovat", ale uživatel s
    Garmin tokenem a záměrem ``dont_use`` dál dostával „Garmin: data
    nepřicházejí" a v reportu měl „Připojeno, ale bez dat". ⭐ Varování nad
    stavem, který uživatele nezajímá, ⛔ NENÍ neškodné — je to trénink
    ignorovat varování. Proto teď ``watch=False`` ⇒ zdroj se pro tyhle
    čtenáře chová jako ⚪ „uživatel ho nemá" (řádek se nevrací, nealarmuje,
    v reportu ``not_used`` bez rady).

    🔴 PODMÍNKA BEZPEČNÉHO NASAZENÍ: ``SourceOwnership.watch`` je ``bool`` s
    defaultem ``True`` a ``watch_from_intent(None)`` je ``True`` ⇒ uživatel
    BEZ řádku v ``user_data_sources`` (dnes všichni) dostane přesně dnešní
    chování. Změna se projeví až tím, že uživatel sám zapíše ``dont_use`` /
    ``pause`` přes ``PUT /data-sources``. Hlídá test
    ``test_bez_zaznamu_vsichni_tri_ctenari_vrati_presne_totez_co_pred_zmenou``.

    ⭐ ``pause`` vs ``dont_use``: pro TYHLE TŘI čtenáře je to TOTÉŽ (obojí =
    nehlídat, ``watch=False``). Rozdíl mezi „prodal jsem ho" a „je týden v
    servisu" se projevuje JEN v UI mobilu (``derive_state`` → ``not_used`` /
    ``paused`` a jiný text). ⛔ Nerozdělovat to tady — dohled ani report nemají
    křičet „výpadek" ani na dovolenou, ani na prodaný prsten.

    ⚠️ ``own`` smí být ``None`` (zdroj v ownership chybí — nový zdroj v
    registru, který volající ještě neposkládal; stub v testu). To je „nevíme"
    ⇒ ``True`` = dnešní chování. ⛔ Záměrně NE truthiness (``not own.watch``
    na ``None`` = AttributeError; a ``watch=0``/``""`` z rozbitého objektu by
    tiše umlčelo zdroj) — porovnává se ``is False`` přesně jako v testech A4.
    ⛔ NIKDY nevstupuje do IOB, bolusu, COB ani alarmů glykémie.
    """
    if own is None:
        return True
    return own.watch is not False


def is_configured(connected: Optional[bool], ever: bool) -> bool:
    """⭐ JEDNO pravidlo „má uživatel tenhle zdroj?" pro coverage, freshness
    i ``/wearables/daily``:

    * ``True``  → má (explicitní akce: token / spárování) — i bez dat,
    * ``False`` → nemá (odpojil / nikdy nepřipojil) — ⛔ i když data v DB
                  zůstala (odpojení data nemaže, viz rozbor V2),
    * ``None``  → neumíme poznat (Health Connect) → rozhodují data (``ever``).
    """
    if connected is None:
        return bool(ever)
    return bool(connected)


async def user_source_intents(db, user_id: int) -> dict[str, str]:
    """⭐ ZÁMĚR uživatele per zdroj: ``{source_key: intent}`` z ``user_data_sources``.

    Vrací ⛔ JEN klíče, pro které řádek EXISTUJE — defaulty se nedoplňují.
    „Nic neřekl" a „řekl ``use``" jsou různé věci (a ``set_by`` má význam);
    kdo chce z toho ``watch``, použije ``watch_from_intent`` — ⛔ ne vlastní
    pravidlo.

    🔴 FAIL-SAFE — klíčové pro bezpečné nasazení: backend s novým kódem a
    ještě NEDOBĚHLOU migrací 0081 (tabulka neexistuje, nebo ještě není ani
    modul modelu) musí fungovat úplně stejně jako dnes. Proto:
      * lazy import modelu (tenhle modul se importuje z mnoha míst, ⛔ cyklus;
        stejně jako ``metrics_for``) — a chybějící modul je jen „nevíme",
      * dotaz běží ve vlastním SAVEPOINTu (``begin_nested``): v Postgresu
        chyba příkazu (``UndefinedTable``) zneplatní CELOU transakci a ⛔ všechny
        další detekce v ``user_wearable_sources`` by pak padly na
        ``InFailedSQLTransactionError`` → ``connected=None`` pro všechny →
        ``is_configured`` by se propadlo na data = ZMĚNA chování. Savepoint
        vrátí jen tenhle jeden dotaz (týž vzor: ``diagnostics_purge``,
        ``admin_dashboard_service._probe``),
      * jakákoli výjimka → ``logger.exception`` + ``{}``, ⛔ nikdy ven — tenhle
        modul obsluhuje report a dohled a popisná informace je nesmí shodit
        (stejná zásada jako ``user_wearable_sources``).
    """
    try:
        from models.user_data_source import UserDataSource  # lazy — viz docstring
        # Falešné DB v testech ``begin_nested`` nemají → bez savepointu (nullcontext).
        nested = db.begin_nested() if hasattr(db, "begin_nested") else nullcontext()
        async with nested:
            rows = (await db.execute(
                select(UserDataSource.source_key, UserDataSource.intent)
                .where(UserDataSource.user_id == user_id)
            )).all()
        out: dict[str, str] = {}
        for key, intent in rows:
            if key is None or intent is None:
                continue
            out[str(key)] = str(intent)
        return out
    except Exception:  # noqa: BLE001 — popisná vrstva, nesmí shodit volajícího
        logger.exception("wearable_source_registry: záměry zdrojů user=%s selhaly "
                         "(chybí migrace 0081?) — beru „nevyjádřil se“", user_id)
        return {}


async def set_source_intent(db, user_id: int, source_key: str, intent: str,
                            set_by: str) -> None:
    """⭐ Zapíše ZÁMĚR uživatele ke zdroji — UPSERT na ``(user_id, source_key)``.

    ⛔ NECOMMITUJE — commit patří volajícímu (routeru), ať je zápis atomický
    s tím, co router dělá kolem (audit, odpověď). Tady jen ``execute``.

    Validace (⛔ v DB záměrně žádný ENUM, hlídá se tady):
      * ``source_key`` musí být klíč z REGISTRU (``is_valid_source_key``),
      * ``intent`` ∈ ``VALID_INTENTS``, ``set_by`` ∈ ``VALID_SET_BY``,
      * nesmysl → ``ValueError`` (router z toho udělá 4xx). ⛔ Neukládat „něco"
        — neznámá hodnota v DB by se pak četla jako ``watch=True`` (fail-open)
        a uživatel by si myslel, že zdroj vypnul.

    Při konfliktu se přepíše ``intent`` + ``set_by`` a ``updated_at = now()``;
    ``created_at`` zůstává (kdy se uživatel vyjádřil poprvé).
    Konvence upsertu shodná s ``isf_service`` / ``meal_auc_service``.
    ⚠️ Tady se NEschovávají chyby DB (chybí tabulka → výjimka ven): zápis, který
    se tiše ztratí, je horší než 500 — uživatel by věřil, že je to uložené.
    """
    if not is_valid_source_key(source_key):
        raise ValueError(f"neznámý zdroj wearables: {source_key!r} "
                         f"(platné: {', '.join(source_keys())})")
    if intent not in VALID_INTENTS:
        raise ValueError(f"neplatný záměr: {intent!r} (platné: {', '.join(VALID_INTENTS)})")
    if set_by not in VALID_SET_BY:
        raise ValueError(f"neplatný původ záměru: {set_by!r} "
                         f"(platné: {', '.join(VALID_SET_BY)})")

    from models.user_data_source import UserDataSource  # lazy — ⛔ cyklus importů

    stmt = pg_insert(UserDataSource).values(
        user_id=user_id,
        source_key=source_key,
        intent=intent,
        set_by=set_by,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "source_key"],
        set_={
            "intent": stmt.excluded.intent,
            "set_by": stmt.excluded.set_by,
            "updated_at": func.now(),
        },
    )
    await db.execute(stmt)


async def user_wearable_sources(db, user_id: int) -> dict[str, SourceOwnership]:
    """⭐ Jediná čtecí funkce „které wearables tenhle uživatel MÁ" (+ co k nim CHCE).

    FAIL-SAFE: selhání detekce jednoho zdroje → ``connected=None`` + log,
    ⛔ nikdy výjimka ven (report/dohled nesmí spadnout kvůli popisné informaci).

    ⭐ 2026-09-09: navíc doplňuje ZÁMĚR (``intent`` / ``watch``) z
    ``user_data_sources``. ⛔ ``connected`` a ``since`` se tím NEMĚNÍ — přidává
    se informace, nepřepisuje existující (``is_configured`` zůstává beze změny).
    ⭐ W-1 (tentýž den, oprava auditu): čtenáři ``watch`` OPRAVDU čtou — přes
    ``is_watched(own)`` (freshness, coverage, report overview); ⛔ nikdo
    z nich nesmí ``watch`` obcházet vlastním pravidlem.
    """
    # Jeden dotaz pro všechny zdroje; bez řádku = „nevyjádřil se" (None → watch=True).
    intents = await user_source_intents(db, user_id)
    out: dict[str, SourceOwnership] = {}
    for spec in REGISTRY:
        try:
            connected = await spec.detect_connected(db, user_id)
        except Exception:  # noqa: BLE001 — popisná vrstva, nesmí shodit volajícího
            logger.exception("wearable_source_registry: detekce %s selhala", spec.key)
            connected = None
        since: Optional[datetime] = None
        if connected and spec.connected_since is not None:
            try:
                since = await spec.connected_since(db, user_id)
            except Exception:  # noqa: BLE001
                logger.exception("wearable_source_registry: since %s selhalo", spec.key)
        intent = intents.get(spec.key)
        out[spec.key] = SourceOwnership(key=spec.key, label=spec.label,
                                        connected=connected, since=since,
                                        intent=intent,
                                        watch=watch_from_intent(intent))
    return out


async def platform_connected_users(db, user_ids: Iterable[int], *,
                                   isolate: Optional[Callable[[], Any]] = None,
                                   ) -> dict[str, Optional[set[int]]]:
    """⭐ DOHLED (Vlna 1, 2026-09-09): kteří z ``user_ids`` mají který zdroj.

    Vrací ``{key: množina user_id}`` nebo ``{key: None}`` = ⛔ „nevíme"
    (zdroj bez pozitivní detekce — dnes Health Connect — nebo selhaný dotaz).
    ``isolate`` = továrna na async context manager (SAVEPOINT) kolem KAŽDÉHO
    zdroje zvlášť — viz komentář v těle; bez něj se dotazy nijak neizolují.

    ⭐ Proč to dohled potřebuje: platformní sonda „🚰 Tok dat ze zdrojů" dosud
    uměla jen ``max(timestamp)`` přes celou tabulku (rozbor V4) — zdroj, který
    NIKDO nemá, ale z něhož kdysi něco přiteklo (test, bývalý účet), byl
    ⏳ stale NAVŽDY a barvil celou stránku Systém žlutě. Tohle je ten chybějící
    vstup „má to vůbec někdo?".

    ⛔ Vrací se MNOŽINA, ne počet: ``get_ingest_health`` potřebuje průnik
    „má zdroj" × „poslal data v okně", jinak by čerstvost počítala i účty,
    které zdroj mezitím odpojily (odpojení data nemaže, rozbor V2).

    FAIL-SAFE per zdroj: výjimka → ``None`` + log, ⛔ nikdy pád dohledu.
    Bez ``connected_users`` ve specu se použije ``detect_connected`` per
    uživatel (pomalé, ale správné) — ⭐ nový wearable tak funguje v dohledu
    i bez rychlé varianty.
    """
    ids = [int(u) for u in user_ids]
    out: dict[str, Optional[set[int]]] = {}
    for spec in REGISTRY:
        try:
            if isolate is not None:
                # ⚠️ Postgres: chyba SQL zruší CELOU transakci → další dotazy
                # padají na `InFailedSQLTransactionError`. Dohled si proto
                # každý zdroj obalí SAVEPOINTem (`admin_dashboard_service._probe`);
                # výjimka musí z `async with` VYLÉTNOUT, aby se savepoint vrátil
                # — chytá se až tady venku.
                async with isolate():
                    out[spec.key] = await _platform_connected_one(spec, db, ids)
            else:
                out[spec.key] = await _platform_connected_one(spec, db, ids)
        except Exception:  # noqa: BLE001 — popisná vrstva, nesmí shodit dohled
            logger.exception("wearable_source_registry: platformní detekce %s selhala",
                             spec.key)
            out[spec.key] = None
    return out


async def _platform_connected_one(spec: WearableSourceSpec, db,
                                  ids: list[int]) -> Optional[set[int]]:
    """Jeden zdroj: rychlá varianta, nebo smyčka přes ``detect_connected``."""
    if spec.connected_users is not None:
        return set(await spec.connected_users(db, ids))
    if not ids:
        # ⛔ Bez uživatelů nemáme koho se zeptat → „nevíme", ⛔ ne
        # „nikdo nemá" (to by byla falešná jistota z nuly vzorků).
        return None
    found: set[int] = set()
    for uid in ids:
        verdict = await spec.detect_connected(db, uid)
        if verdict is None:
            return None
        if verdict:
            found.add(uid)
    return found


def classify_presence(connected: Optional[bool], data_days: int) -> str:
    """Tři stavy z (fakt připojení, dny dat v období).

    * data v období → ``used`` — jsou to skutečná měření, do reportu patří i
      kdyby uživatel zdroj mezitím odpojil,
    * připojeno & 0 dnů → ``connected_no_data`` (⛔ prokázaná porucha),
    * jinak → ``not_used`` (⚪ mlčet). Sem spadá i ``connected=None`` bez dat —
      o zdroji, který neumíme detekovat a nic neposlal, ⛔ netvrdíme nic.
    """
    if data_days > 0:
        return PRESENCE_USED
    if connected is True:
        return PRESENCE_CONNECTED_NO_DATA
    return PRESENCE_NOT_USED


# ═══════════════════════════════════════════════════════════════════════════
#  Přehled pro report — jeden objekt, ze kterého čte šablona i builder
# ═══════════════════════════════════════════════════════════════════════════

def build_overview(ownership: Mapping[str, SourceOwnership],
                   data_days: Mapping[str, int],
                   excluded: Optional[Mapping[str, int]] = None) -> dict:
    """Čistá funkce (bez DB) — testovatelná. Vstup: vlastnictví + dny dat per zdroj.

    ⭐ W-1 (2026-09-09): respektuje ZÁMĚR (``SourceOwnership.watch``, viz
    ``is_watched``). Zdroj s ``watch=False`` (``dont_use`` / ``pause``) se
    klasifikuje, jako by ho pacient NEMĚL (``connected=False``):
      * 0 dnů dat v období → ⚪ ``not_used`` — ⛔ žádné „Připojeno, ale bez
        dat", ⛔ žádný ``reconnect_hint``, ⛔ nevstupuje do kvality dat,
      * data v období JSOU → ``used`` — jsou to skutečná měření a do reportu
        patří (stejné pravidlo, jaké ``classify_presence`` už má pro zdroj,
        který uživatel mezitím odpojil). Záměr říká „nehlídej", ⛔ ne „smaž,
        co jsi naměřil".
    Pole ``connected`` v odpovědi zůstává FAKT (token existuje) — záměr fakt
    nepřepisuje, jen rozhoduje, co se o zdroji ŘEKNE. Aditivně se vrací
    ``intent`` a ``watch``, ať je v JSONu reportu vidět PROČ je stav takový.
    Bez řádku v ``user_data_sources`` ⇒ ``watch=True`` ⇒ chování beze změny.

    ⭐ ``excluded`` (2026-09-09, export pro lékaře) = ``{key: dny s daty}``
    zdrojů, které pacient z TOHOHLE JEDNOHO exportu vědomě vynechal
    (``POST /export/generate`` s ``exclude_sources``). To je jiná věc než
    záměr výš: záměr je trvalý („nehlídej mě") a data nechává; vynechání
    je jednorázové a data z té jedné zprávy opravdu odstraní. Takový zdroj:
      * dostane stav ⚪ ``not_used`` — ⭐ JEDINÉ místo, odkud pak plyne, že
        nevstupuje do kvality dat (``build_data_quality``), do Wellness
        (``oura_state``), do řádků tabulky (``row_availability``) ani do
        faktoru kompletnosti (``export_report``) — ⛔ žádný čtenář si to
        neřeší vlastním pravidlem,
      * navíc ``excluded_by_patient=True`` a ``days`` = KOLIK dnů dat v období
        MĚL (spočítáno PŘED skrytím — proto sem přichází zvenku, ne z
        ``data_days``), aby zpráva mohla poctivě říct, co lékařka nevidí,
      * ⛔ nikdy ``reconnect_hint`` (nic není rozbité).
    Do ``summary`` se tím připojí věta ``excluded_note`` — vynechání ⛔ nesmí
    být zamlčené. ``None``/prázdné = chování beze změny (byte-identický výstup).
    """
    excluded = dict(excluded or {})
    sources: list[dict] = []
    for spec in REGISTRY:
        own = ownership.get(spec.key)
        connected = own.connected if own else None
        watched = is_watched(own)
        is_excluded = spec.key in excluded
        days = int((excluded[spec.key] if is_excluded else data_days.get(spec.key, 0)) or 0)
        # ⛔ „nehlídat" ⇒ pro klasifikaci jako NEMÁ; skutečná data v období
        # dají i tak ``used`` (viz docstring). ``connected`` níž zůstává fakt.
        # ⭐ Vynechal-li pacient zdroj z téhle zprávy, je pro ni ``not_used``
        # bez ohledu na data — ta se ve zprávě nesmí objevit (viz docstring).
        if is_excluded:
            state = PRESENCE_NOT_USED
        else:
            state = classify_presence(connected if watched else False, days)
        sources.append({
            "key": spec.key,
            "label": spec.label,
            "device_noun": spec.device_noun,
            "state": state,
            "connected": connected,
            "intent": (own.intent if own else None),
            "watch": watched,
            "since": (own.since.isoformat() if own and own.since else None),
            "days": days,
            "absent_items": list(spec.report_absent_items),
            "absent_note": spec.report_absent_note,
            "reconnect_hint": spec.reconnect_hint if state == PRESENCE_CONNECTED_NO_DATA else None,
            "metrics": list(metrics_for(spec.key)),
            "excluded_by_patient": is_excluded,
        })
    used = [s["key"] for s in sources if s["state"] == PRESENCE_USED]
    no_data = [s["key"] for s in sources if s["state"] == PRESENCE_CONNECTED_NO_DATA]
    not_used = [s["key"] for s in sources if s["state"] == PRESENCE_NOT_USED]
    absent_items: list[str] = []
    for s in sources:
        if s["state"] != PRESENCE_USED:
            for item in s["absent_items"]:
                if item not in absent_items:
                    absent_items.append(item)
    return {
        "sources": sources,
        "used": used,
        "connected_no_data": no_data,
        "not_used": not_used,
        "any_wearable": bool(used or no_data),
        "absent_items": absent_items,
        "summary": summary_sentence(sources),
        # ⭐ aditivně: co pacient z TÉHLE zprávy vynechal + hotová věta pro
        # lékařku (tatáž, která je už připojená v ``summary``)
        "excluded_by_patient": [s["key"] for s in sources if s["excluded_by_patient"]],
        "excluded_note": excluded_note(sources),
    }


def summary_sentence(sources: Iterable[Mapping[str, Any]]) -> str:
    """Věta pro lékařku (česky, bez žargonu). Vstup = ``overview["sources"]``.

    ⭐ 2026-09-09: končí větou ``excluded_note`` (jen když pacient něco z
    téhle zprávy vynechal) — šablona ``summary`` vypisuje v sekci „Zdroje dat
    v tomto reportu", takže vynechání je ve zprávě napsané bez další větve.
    """
    src = list(sources)
    used = [s for s in src if s["state"] == PRESENCE_USED]
    no_data = [s for s in src if s["state"] == PRESENCE_CONNECTED_NO_DATA]
    parts: list[str] = []
    if used:
        parts.append("Pacient používá: " + ", ".join(
            f'{s["device_noun"]} ({s["days"]} dní s daty)' for s in used) + ".")
    else:
        parts.append("Pacient nepoužívá žádnou nositelnou elektroniku "
                     "(hodinky, prsten ani data z telefonu).")
    if no_data:
        parts.append("Připojeno, ale bez dat za období: " + ", ".join(
            s["device_noun"] for s in no_data) + ".")
    note = excluded_note(src)
    if note:
        parts.append(note)
    return " ".join(parts)


async def build_report_overview(db, user_id: int, period_from: datetime,
                                period_to: datetime, tz_name: str = "Europe/Prague",
                                excluded: Optional[Mapping[str, int]] = None) -> dict:
    """DB varianta ``build_overview`` pro builder reportu. FAIL-SAFE per zdroj.

    ``excluded`` = ``{key: dny s daty}`` zdrojů vynechaných z tohoto exportu —
    dny musí být spočítané VOLAJÍCÍM ještě před tím, než jejich tabulky skryl
    (tady už by ``count_data_days`` vrátil 0). Viz ``build_overview``.
    """
    ownership = await user_wearable_sources(db, user_id)
    days: dict[str, int] = {}
    for spec in REGISTRY:
        try:
            days[spec.key] = await spec.count_data_days(db, user_id, period_from,
                                                        period_to, tz_name)
        except Exception:  # noqa: BLE001
            logger.exception("wearable_source_registry: počet dnů %s selhal", spec.key)
            days[spec.key] = 0
    return build_overview(ownership, days, excluded=excluded)


# ═══════════════════════════════════════════════════════════════════════════
#  Pomocníci pro čtenáře (report) — ať šablona nemá vlastní seznamy
# ═══════════════════════════════════════════════════════════════════════════

def states_by_key(overview: Optional[Mapping[str, Any]]) -> dict[str, str]:
    """``{key: state}`` z přehledu; prázdný přehled = ``{}`` (staré chování)."""
    if not overview:
        return {}
    return {s["key"]: s["state"] for s in overview.get("sources", [])}


def metric_has_source(metric: str, overview: Optional[Mapping[str, Any]]) -> Optional[bool]:
    """Má metrika (dle registru priorit) aspoň jeden zdroj, který pacient používá
    nebo má připojený?

    * True  — ano (used / connected_no_data),
    * False — ⚪ žádný z jejích zdrojů pacient nemá → o metrice mlčet,
    * None  — přehled chybí (zpětná kompatibilita: chovat se jako dřív).
    """
    if not overview:
        return None
    from services import wearable_source_priority as _prio
    states = states_by_key(overview)
    for source_name in _prio.default_priority(metric):
        if states.get(source_name) in (PRESENCE_USED, PRESENCE_CONNECTED_NO_DATA):
            return True
    return False


def row_availability(days: int, source_names: Iterable[str],
                     overview: Optional[Mapping[str, Any]]) -> Optional[bool]:
    """Třístavová dostupnost řádku tabulky „Zdroje dat":

    * ``True``  — data jsou,
    * ``False`` — ⛔ pacient některý z těch zdrojů má (used/connected), ale pro
                  tenhle řádek nic nepřišlo,
    * ``None``  — ⚪ žádný z těch zdrojů nepoužívá → řádek se v reportu vynechá.
    Bez přehledu (None) se vrací staré dvoustavové chování.
    """
    if days > 0:
        return True
    if not overview:
        return False
    states = states_by_key(overview)
    for name in source_names:
        if states.get(name) in (PRESENCE_USED, PRESENCE_CONNECTED_NO_DATA):
            return False
    return None


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ Texty pro sekci bez obsahu — nadpis zůstává, text říká PROČ
# ═══════════════════════════════════════════════════════════════════════════

ABSENCE_NOT_COLLECTED = "not_collected"
ABSENCE_NO_DATA = "no_data"
#: ⭐ Čtvrtý případ (2026-09-09): pacient zdroj z TÉHLE zprávy vynechal.
#: ⛔ Není to „nesbírá" (data má) ani „chybí" (nic není rozbité).
ABSENCE_EXCLUDED_BY_PATIENT = "excluded_by_patient"
ABSENT_TEXT_EXCLUDED_BY_PATIENT = "Na přání pacienta vynecháno z této zprávy"


def absence_for(source_keys: Iterable[str],
                overview: Optional[Mapping[str, Any]]) -> Optional[dict]:
    """Proč sekce nemá obsah — z pohledu zdrojů, které ji plní.

    * ``None``  — aspoň jeden zdroj pacient používá (data v období jsou) →
                  sekce si o obsahu rozhodne sama (málo dat ≠ žádný zdroj),
                  nebo přehled chybí (staré chování).
    * ``{"kind": "no_data", ...}``       — ⛔ má připojený zdroj, ale nic
                  nedorazilo; ``text`` = ``ABSENT_TEXT_NO_DATA``, ``hint`` =
                  rada z registru, ``devices`` = co je připojené.
    * ``{"kind": "excluded_by_patient", ...}`` — ⭐ zdroj (aspoň jeden) pacient
                  z téhle zprávy vědomě vynechal; ``text`` =
                  ``ABSENT_TEXT_EXCLUDED_BY_PATIENT``, ``devices`` = co
                  vynechal, ``hint`` = "" (nic není rozbité, žádná rada).
                  Má přednost před ``not_collected``: „vynechal" je
                  konkrétnější a pravdivější než „nesbírá".
    * ``{"kind": "not_collected", ...}`` — ⚪ žádný z těch zdrojů nemá;
                  ``text`` = ``ABSENT_TEXT_NOT_COLLECTED``, ``devices`` = co
                  by to měřilo (lidsky), ``hint`` = "".
    """
    if not overview:
        return None
    by_key = {s["key"]: s for s in overview.get("sources", [])}
    rows = [by_key[k] for k in source_keys if k in by_key]
    if not rows:
        return None
    if any(r["state"] == PRESENCE_USED for r in rows):
        return None
    no_data = [r for r in rows if r["state"] == PRESENCE_CONNECTED_NO_DATA]
    if no_data:
        return {
            "kind": ABSENCE_NO_DATA,
            "text": ABSENT_TEXT_NO_DATA,
            "devices": [r["device_noun"] for r in no_data],
            "hint": " ".join(r["reconnect_hint"] for r in no_data if r.get("reconnect_hint")),
        }
    excluded = [r for r in rows if r.get("excluded_by_patient") is True]
    if excluded:
        return {
            "kind": ABSENCE_EXCLUDED_BY_PATIENT,
            "text": ABSENT_TEXT_EXCLUDED_BY_PATIENT,
            "devices": [r["device_noun"] for r in excluded],
            "hint": "",
        }
    return {
        "kind": ABSENCE_NOT_COLLECTED,
        "text": ABSENT_TEXT_NOT_COLLECTED,
        "devices": [r["device_noun"] for r in rows],
        "hint": "",
    }


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐⭐ KVALITA DAT — individuální 100 % = nejlepší den v období
# ═══════════════════════════════════════════════════════════════════════════
# Majitel: „Pokud sbírám Oura ring a Garmin data, tyhle dvě dohromady dají
# 100 %. Pokud hodinky na noc sundávám, tak tam bude nějaký úbytek dat a ten
# by se měl v hodnocení promítnout — individuálně u každého člověka."
#
# Výpočet per zdroj, který pacient MÁ (used / connected_no_data):
#   best        = max(objem za den) přes období           ← ⭐ jeho 100 %
#   daily_pct_d = objem_d / best × 100 (den bez dat = 0 %)
#   quality_pct = průměr daily_pct přes VŠECHNY dny období
# Celkem: prostý průměr přes zdroje, které má. Zdroj, který nemá, ⛔ NEVSTUPUJE
# (ani jako 0, ani jako 100). Bez jediného zdroje → ``None``, ⛔ ne číslo.
#
# ⚠️ Poctivě, co to znamená: kdo nosí hodinky vždy 16 h, má 100 %. Kdo je
# nosil 3 dny 24 h a jinak 16 h, má ~70 %. „Úbytek" se tedy měří vůči JEHO
# nejlepšímu dni, ne vůči 24 h — přesně tak to majitel schválil.
# 🪤 Jeden anomální den (duplicitní vzorky) zvedne laťku všem ostatním —
# proto je u čísla vždy vidět, kolik nejlepší den měl (``best_day_volume``).

def data_quality_from_volumes(volumes: Mapping[_date, int], d_from: _date, d_to: _date) -> dict:
    """Čistá funkce (bez DB), testovatelná. ``volumes`` = {lokální den: objem}."""
    n_days = (d_to - d_from).days + 1
    if n_days <= 0:
        return {"quality_pct": None, "best_day": None, "best_day_volume": 0,
                "days_with_data": 0, "days_total": 0, "daily_pct": {}}
    days = [d_from + timedelta(days=i) for i in range(n_days)]
    vol = {d: int(volumes.get(d, 0) or 0) for d in days}
    best_day = max(days, key=lambda d: vol[d])
    best = vol[best_day]
    if best <= 0:
        return {"quality_pct": 0.0, "best_day": None, "best_day_volume": 0,
                "days_with_data": 0, "days_total": n_days,
                "daily_pct": {d.isoformat(): 0.0 for d in days}}
    daily_pct = {d.isoformat(): round(vol[d] / best * 100.0, 1) for d in days}
    quality = sum(daily_pct.values()) / n_days
    return {
        "quality_pct": round(quality, 1),
        "best_day": best_day.isoformat(),
        "best_day_volume": best,
        "days_with_data": sum(1 for d in days if vol[d] > 0),
        "days_total": n_days,
        "daily_pct": daily_pct,
    }


def build_data_quality(overview: Mapping[str, Any],
                       per_source: Mapping[str, Mapping[str, Any]]) -> dict:
    """Složí celkovou kvalitu dat ze zdrojů, které pacient MÁ (čistá funkce).

    ``per_source`` = {key: výstup ``data_quality_from_volumes``}. Zdroj ve stavu
    ⚪ ``not_used`` se ⛔ vynechá (ani 0, ani 100). ⛔ ``connected_no_data``
    dostane 0 % — má ho, nic neteklo, to JE špatná kvalita dat.
    """
    sources: list[dict] = []
    for s in overview.get("sources", []):
        state = s["state"]
        if state == PRESENCE_NOT_USED:
            continue
        q = dict(per_source.get(s["key"]) or {})
        spec = _BY_KEY.get(s["key"])
        pct = q.get("quality_pct")
        if state == PRESENCE_CONNECTED_NO_DATA or pct is None:
            pct = 0.0
        sources.append({
            "key": s["key"],
            "label": s["label"],
            "device_noun": s["device_noun"],
            "state": state,
            "quality_pct": round(float(pct), 1),
            "best_day": q.get("best_day"),
            "best_day_volume": int(q.get("best_day_volume") or 0),
            "days_with_data": int(q.get("days_with_data") or 0),
            "days_total": int(q.get("days_total") or 0),
            "volume_unit": spec.volume_unit if spec else "záznamů",
        })
    overall = (round(sum(x["quality_pct"] for x in sources) / len(sources), 1)
               if sources else None)
    return {
        "overall_pct": overall,
        "sources": sources,
        "basis": [x["label"] for x in sources],
        # ⭐ Disclaimer patří k číslu, ne pod čáru — šablona ho MUSÍ vypsat.
        "disclaimer": (
            "100 % = nejlepší den pacienta v tomto období (u každého zdroje "
            "zvlášť). Kvalita dat je individuální a nelze ji srovnávat mezi "
            "pacienty; zdroje, které pacient nepoužívá, do ní nevstupují."
        ),
    }


async def build_report_data_quality(db, user_id: int, period_from: datetime,
                                    period_to: datetime, overview: Mapping[str, Any],
                                    tz_name: str = "Europe/Prague") -> dict:
    """DB varianta pro builder reportu. FAIL-SAFE per zdroj (chyba = 0 %, log)."""
    d_from, d_to = _local_dates(period_from, period_to, tz_name)
    # period_to je exkluzivní lokální půlnoc → poslední den je o den dřív.
    d_to = d_to - timedelta(days=1)
    per_source: dict[str, dict] = {}
    for s in overview.get("sources", []):
        if s["state"] == PRESENCE_NOT_USED:
            continue
        spec = _BY_KEY.get(s["key"])
        if spec is None or spec.daily_volume is None:
            continue
        try:
            volumes = await spec.daily_volume(db, user_id, d_from, d_to, tz_name)
        except Exception:  # noqa: BLE001
            logger.exception("wearable_source_registry: objem %s selhal", s["key"])
            volumes = {}
        per_source[s["key"]] = data_quality_from_volumes(volumes, d_from, d_to)
    return build_data_quality(overview, per_source)
