"""
Dohledové centrum (interní admin dashboard) — SERVICE vrstva.

FÁZE F1: společný response kontrakt (spec §3) + `/overview` + `/system`
agregace. Read-only, additivní, NESAHÁ na klinickou cestu (bolus/IOB/alerty).

Bezpečnostní invarianty (viz docs/admin/BACKEND-REQUIREMENTS-DOHLEDOVE-CENTRUM.md):
- Chybějící hodnota = ``null``, NIKDY nula / falešná OK.
- Výpadek zdroje → ``state=unknown`` (bez fabrikovaných dat).
- Žádný raw exception / host / path / DSN / token / user ID / klinická hodnota.
- Všechny časy UTC ISO 8601.

Zdroje jsou allowlisted a každý čte izolovaně (výpadek jednoho nekazí ostatní).

⚠️ 2026-09-18 — SPEC §8 (Privacy suppression) UŽ NEPLATÍ TAK, JAK JE NAPSANÁ.
Majitel rozhodl práh k≥5 z celého dohledu SUNDAT a nahradit ho anonymizací
(zápis `docs/BACKLOG.md`, sekce 🟡 Dohled; podrobně u `K_THRESHOLD` níž).
⛔ Kód je zdroj pravdy, ⛔ ne ten odstavec ve specifikaci — §9 („Zakázaná pole
a data") ale platí BEZE ZMĚNY a je to teď ta ochrana, která zbyla: vynucuje ji
fail-closed síto `admin-dashboard/app/api_client._assert_aggregate_anonymous`.
📌 K opravě ve specifikaci: `docs/admin/BACKEND-REQUIREMENTS-DOHLEDOVE-CENTRUM.md`
§8 (ř. ~234-242) a odrážky v §1 (ř. ~15-16).
"""
from __future__ import annotations

import asyncio
import json
import math
import time
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from build_info import BACKEND_VERSION
from config import settings
from models.user import User

# ── Response kontrakt (spec §3) ─────────────────────────────────────────
SCHEMA_VERSION = "admin-dashboard-api-v1"

# state: ok|degraded|unknown|suppressed|stale|conflict|not_instrumented
STATE_OK = "ok"
STATE_DEGRADED = "degraded"
STATE_UNKNOWN = "unknown"
STATE_SUPPRESSED = "suppressed"
STATE_STALE = "stale"
STATE_CONFLICT = "conflict"
STATE_NOT_INSTRUMENTED = "not_instrumented"
# ⭐ 2026-09-09 (rozbor wearables, Vlna 1 — D-01): ⚪ „tenhle zdroj NIKDO
# z aktivních účtů nemá připojený". ⛔ NENÍ to porucha ani nejistota — je to
# volba uživatelů. Proto:
#   * do `_worst_state` NEVSTUPUJE (severita 0 = jako OK; `get_system` ho
#     navíc filtruje explicitně, ať to nezávisí na tabulce),
#   * do obálky se NIKDY nedostane (dohled má fail-closed allowlist stavů
#     obálky a tenhle stav v ní ⛔ nepotřebuje) — žije JEN v řádcích
#     `data.ingest[]` / `data.sources[]`,
#   * je to JEN pro wearables (registr `wearable_source_registry`). ⛔ CGM
#     ho nedostává — CGM se v dohledu hlídá jako skupina (`policy.classify_ingest`).
# 🪤 Rozdíl proti `not_instrumented` („nikdy sem nic nedodal"): zdroj může mít
# v DB roky starých dat (test, bývalý účet) a přesto ho dnes nikdo nemá —
# `max(timestamp)` o tom neřekne nic, token ano.
STATE_NOT_CONFIGURED = "not_configured"

# source_kind: runtime|artifact|document|not_instrumented|mixed
SOURCE_RUNTIME = "runtime"
SOURCE_ARTIFACT = "artifact"
SOURCE_DOCUMENT = "document"
SOURCE_NOT_INSTRUMENTED = "not_instrumented"
SOURCE_MIXED = "mixed"

# freshness: fresh|aging|stale|unknown
FRESH_FRESH = "fresh"
FRESH_AGING = "aging"
FRESH_STALE = "stale"
FRESH_UNKNOWN = "unknown"

# ═══════════════════════════════════════════════════════════════════════
# SOUKROMÍ V AGREGÁTECH — ⭐ ROZHODNUTÍ MAJITELE 2026-09-18
# ═══════════════════════════════════════════════════════════════════════
#
# 🗣️ Majitel: *„tuhle ochranu bych sundal z celého dohledového centra a udělal
# to stejně jako u stránky s pacienty… k čemu mi je, že mám chráněné soukromí,
# když apka, kterou vědomě chci používat, nefunguje?"*
# (zápis `docs/BACKLOG.md`, sekce 🟡 Dohled)
#
# ⭐⭐ JÁDRO ÚVAHY: k-anonymita neřeší *jestli* data vidím — řeší **v jaké
# podobě**. Schovat souhrn ⛔ není jediný způsob ochrany; **anonymizovat ho**
# je druhý, a ⭐ ten navíc nechá dohled fungovat.
# ⇒ *Ochrana, která vypne měřidlo, chrání soukromí za cenu toho, že nevíme,
#    jestli appka funguje.* U appky, která hlídá v noci, je to špatný obchod.
#
# ⭐ PRECEDENS, ⛔ ne nový vzor: `get_study_summary` níž má v docstringu
# „k=5 se zde NEuplatňuje (provozní metadata uzavřené studie — rozhodnutí
# majitele)". Tohle je ROZŠÍŘENÍ téhož rozhodnutí na zbytek dohledu.
#
# ⭐ ČÍM SE TO NAHRAZUJE (vzor `/patients`, ⛔ nic nového se nevymýšlí):
#   | `/patients` (per-pacient)              | agregáty (od 2026-09-18)          |
#   |----------------------------------------|-----------------------------------|
#   | osoba = štítek `P-xxxxxx` (HMAC)       | ⛔ v agregátu NENÍ co pseudonymi- |
#   |   ⛔ nikdy e-mail / jméno / ID         |   zovat — nesmí tam být ŽÁDNÝ     |
#   |                                        |   identifikátor, ani `user_id`    |
#   | ⛔ ani jedna zdravotní hodnota;        | ven jde JEN **distribuce**        |
#   |   jen časy, počty, boolean             |   (medián/IQR/p95/počty),         |
#   |                                        |   ⛔ nikdy per-user řádek         |
#   | fail-closed kontrola v dohledu         | fail-closed kontrola v dohledu    |
#   |   (`api_client.get_patient_ops`)       |   (`api_client._assert_aggregate_ |
#   |                                        |   anonymous`)                     |
#   | na obrazovce věta, PROČ k≥5 neplatí    | v datech `anonymization{}`, ze    |
#   |                                        |   které si obrazovka napíše, co   |
#   |                                        |   ten údaj při n=1 DOOPRAVDY je   |
#
# ⚠️ Práh se SUNDÁVÁ, ⛔ NESNIŽUJE. `K_THRESHOLD` zůstává jako ČÍSLO
# v kontraktu (kvůli popiskům a kvůli tomu, aby se dal jedním řádkem vrátit),
# ⛔ ale už sám o sobě nic neschovává — o tom rozhoduje `AGGREGATE_K_SUPPRESSION`.
K_THRESHOLD = 5

#: ⭐ JEDINÝ VYPÍNAČ. `True` = chování do 2026-09-18 (agregát pod prahem se
#: vůbec nevrací). `False` = rozhodnutí majitele: agregát se vrací vždy,
#: anonymizovaný a s poctivým popiskem, co v něm doopravdy je.
#: ⛔ Nesahat na to bez zápisu v `docs/BACKLOG.md` — je to rozhodnutí, ⛔ ne
#: konfigurace.
AGGREGATE_K_SUPPRESSION = False

# ── 🔴 PODMÍNKA, ZA KTERÉ SE TOHLE ROZHODNUTÍ MUSÍ ZVÁŽIT ZNOVU ──────────
#
# 🔴 Má-li server **JEDINÉHO PACIENTA** (typicky provozovatele samotného),
# „ochrana soukromí" tu znamená, že chrání soukromí **sám před sebou**, což je nesmysl. ⛔ JAKMILE PŘIBUDE
# DRUHÝ SKUTEČNÝ PACIENT, jsou to **cizí data** — a tahle úvaha se musí
# zvážit ZNOVU. ⭐ Tehdy už anonymizace ⛔ není formalita, ale **jediná
# ochrana**, která zbyla.
#
# ⚠️ Komentář, který nikdo nepřečte, není pojistka. Proto to tady ⛔ nekončí
# u komentáře: `privacy_review_state()` níž z toho dělá STROJOVÝ STAV, který
# jde v `/overview` ven jako `data.privacy.review` a dohled ho na Přehledu
# vykreslí jako 🔴 hlasitý pruh. Zamčeno testem (backend i dohled).
#: Kolik SKUTEČNÝCH pacientů (aktivní účty minus servisní) se ještě vejde pod
#: úvahu „chrání soukromí sám před sebou". Druhý pacient = revize —
#: ⭐ pokud ho majitel výslovně nepotvrdil (T1-29: potvrzeno pro 2, viz níž).
PRIVACY_REVIEW_PATIENT_LIMIT = 1

# ── ✅ POTVRZENÍ MAJITELE: ROZHODNUTÍ PLATÍ I PRO 2 PACIENTY (T1-29 / O14 A) ──
#
# 🗣️ Majitel 29. 9. 2026 večer (dialog, `docs/tester1/PLAN-VLN.md` — sekce
# „Rozhodnutí majitele", O14 A): *„ted neresim -> tester vyslovne i na schuzce
# rekl ze s tim nema problem"*. ⇒ Druhý skutečný pacient (tester 1) je
# potvrzený: rozhodnutí „práh sundán, místo něj anonymizace" platí i pro něj.
#
# ⭐ Pojistka ⛔ nezmizela — posunula se o krok: 🔴 pruh se vrátí u TŘETÍHO
# skutečného pacienta (další cizí data, ke kterým žádné potvrzení není).
# ⛔ Tohle ⛔ NENÍ konfigurace: změna = nové rozhodnutí majitele se zápisem
# (datum + odkaz). Potvrzení v DB (tlačítko) by znamenalo migraci — varianta
# O14 B, majitel ji nevybral.
#
# ⭐ U14 / F9 (18. 10. 2026): hodnoty jdou z KONFIGURACE (`config.py`,
# env PRIVACY_REVIEW_CONFIRMED_FOR / _ON / _REF), defaulty = přesně dosavadní
# (2 / 2026-09-29 / PLAN-VLN O14 A) ⇒ produkce beze změny. Cizí self-host
# potvrzení majitele nemá ⇒ `PRIVACY_REVIEW_CONFIRMED_FOR=0` = bez potvrzení.
# Konstanty níž = DEFAULTY z konfigurace (ne `.env`); za běhu se čte
# `settings` přes `_potvrzeni_soukromi()`.
from config import Settings as _Settings  # noqa: E402

#: Pro kolik SKUTEČNÝCH pacientů majitel rozhodnutí o soukromí výslovně potvrdil.
PRIVACY_REVIEW_CONFIRMED_FOR = _Settings.model_fields["privacy_review_confirmed_for"].default
#: Kdy (ISO datum) — jde ven v `/overview`, dohled ho ukáže.
PRIVACY_REVIEW_CONFIRMED_ON = _Settings.model_fields["privacy_review_confirmed_on"].default
#: Kde je potvrzení zapsané.
PRIVACY_REVIEW_CONFIRMED_REF = _Settings.model_fields["privacy_review_confirmed_ref"].default


def _potvrzeni_soukromi() -> tuple[Optional[int], Optional[str], Optional[str]]:
    """(pro kolik, kdy, kde) z konfigurace; ``FOR <= 0`` ⇒ bez potvrzení
    ``(None, None, None)`` (původní hranice, ⛔ žádné vymyšlené datum)."""
    try:
        pro_kolik = int(settings.privacy_review_confirmed_for)
    except (TypeError, ValueError):
        pro_kolik = 0
    if pro_kolik <= 0:
        return None, None, None
    kdy = (settings.privacy_review_confirmed_on or "").strip() or None
    kde = (settings.privacy_review_confirmed_ref or "").strip() or None
    return pro_kolik, kdy, kde

#: Jak se anonymizovaný agregát jmenuje v kontraktu. Verzované schválně:
#: kdyby se způsob anonymizace změnil, ⛔ nesmí to projít tiše.
ANONYMIZATION_MODE = "aggregate_no_identifiers_v1"


def suppress_aggregate(cohort_size: Optional[int]) -> bool:
    """Má se agregát o téhle velikosti kohorty SCHOVAT?

    ⭐ Jediné místo, kde se o suppression rozhoduje — sedm tvrdých bran
    v tomhle souboru se ptá sem. Kdyby se práh vracel, mění se JEDEN řádek
    (`AGGREGATE_K_SUPPRESSION = True`) a ⛔ ne sedm větví.

    ⚠️ ``None`` (neumíme kohortu spočítat) je „nevíme" — a „nevíme" se
    v tomhle projektu ⛔ nikdy nevydává za ok. Volající to ošetřuje vlastním
    ``unknown``; tady se z toho ⛔ nedělá suppression (to by bylo tiché
    schování poruchy za soukromí).
    """
    if not AGGREGATE_K_SUPPRESSION:
        return False
    return cohort_size is None or cohort_size < K_THRESHOLD


def anonymization_meta(cohort_size: Optional[int]) -> dict:
    """Co přesně ten agregát je — ⭐ strojově, ⛔ ne jen v popisku šablony.

    ⭐ PROČ TO TU JE: „medián napříč uživateli" nad kohortou 1 je ve
    skutečnosti **vlastní hodnota jednoho člověka**. Popisek, který to
    zamlčí, ⛔ LŽE o tom, co obrazovka ukazuje — a dohled, který lže
    o vlastních číslech, je horší než dohled, který mlčí.
    ⇒ Obrazovka si podle ``single_subject`` napíše pravdu sama; ⛔ nehádá
    ji z počtu řádků.

    Klíče:
      * ``mode`` — verze způsobu anonymizace (``ANONYMIZATION_MODE``);
      * ``cohort_size`` — kolik SUBJEKTŮ je v TOMHLE řezu (⛔ ne kolik je
        pacientů na platformě — to je `privacy.real_patients` v `/overview`);
      * ``below_k`` — je kohorta pod prahem, který se dřív schovával?
      * ``single_subject`` — ⭐ „tohle číslo je jednoho konkrétního člověka".
        ⚠️ PŘESNĚ ``== 1``, ⛔ ne ``<= 1``: kohorta 0 ⛔ není „jeden člověk",
        je to „žádný" — a popisek „hodnota jednoho člověka" by nad prázdným
        řezem lhal úplně stejně jako „medián napříč uživateli" nad jedním.
        ``None`` = nevíme (kohorta se nedala spočítat).
    """
    below = None if cohort_size is None else cohort_size < K_THRESHOLD
    single = None if cohort_size is None else cohort_size == 1
    return {
        "mode": ANONYMIZATION_MODE,
        "cohort_size": cohort_size,
        "k_threshold": K_THRESHOLD,
        "k_suppression": AGGREGATE_K_SUPPRESSION,
        "below_k": below,
        "single_subject": single,
    }


_CONFIRMED_DEFAULT = object()


def privacy_review_limit(confirmed_for=_CONFIRMED_DEFAULT) -> int:
    """Kolik skutečných pacientů rozhodnutí o soukromí KRYJE.

    = větší z původní hranice (``PRIVACY_REVIEW_PATIENT_LIMIT`` = majitel sám)
    a výslovného potvrzení majitele (``PRIVACY_REVIEW_CONFIRMED_FOR``).
    ``confirmed_for=None`` = bez potvrzení (původní chování). Potvrzení
    ⛔ nemůže hranici snížit pod původní.
    """
    if confirmed_for is _CONFIRMED_DEFAULT:
        confirmed_for = _potvrzeni_soukromi()[0]  # U14 / F9: z konfigurace
    if confirmed_for is None:
        return PRIVACY_REVIEW_PATIENT_LIMIT
    return max(PRIVACY_REVIEW_PATIENT_LIMIT, int(confirmed_for))


def privacy_review_state(real_patients: Optional[int], confirmed_for=_CONFIRMED_DEFAULT) -> str:
    """🔴 „Přibyl další skutečný pacient nad potvrzené rozhodnutí?" — strojová
    podoba podmínky výš.

    Tři stavy, ⛔ ne dva (pravidlo projektu — ✅ víme · 🔴 víme o nálezu ·
    ❔ neumíme zjistit):

      * ``"not_required"`` — ≤ ``privacy_review_limit()`` pacientů; majitel
        chrání soukromí sám před sebou, nebo další pacienty výslovně potvrdil
        (T1-29 / O14 A, 29. 9. 2026: potvrzeno pro 2) — rozhodnutí platí;
      * ``"required"``     — 🔴 přibyl CIZÍ člověk nad potvrzený počet ⇒
        rozhodnutí o sundání prahu se musí zvážit znovu, protože anonymizace
        je teď JEDINÁ ochrana;
      * ``"unknown"``      — počet se nedal zjistit. ⛔ ZÁMĚRNĚ ⛔ ne
        ``required``: pojistka, která zvoní při každém škytnutí databáze, se
        do třetího dne naučí ignorovat — a pak proteče ta skutečná.
        ⭐ Na obrazovce je to ❔, ⛔ ne ✅ (viz `overview.html`).
    """
    if real_patients is None:
        return "unknown"
    limit = privacy_review_limit(confirmed_for)
    return "required" if real_patients > limit else "not_required"


def privacy_review_fields(real_patients: Optional[int]) -> dict:
    """Pole pojistky pro `/overview` → ``data.privacy`` (jedno místo pravdy).

    ⭐ T1-29 (2026-09-29): ``review_limit`` = kolik pacientů rozhodnutí KRYJE
    (po potvrzení 2). Aditivně ``review_confirmed_for`` / ``_on`` / ``_ref`` —
    ať dohled ukáže, CO a KDY majitel potvrdil (DK11: ⛔ nic nezmizí potichu).
    ⛔ Žádný identifikátor — jen čísla, datum a odkaz na dokument.
    """
    pro_kolik, kdy, kde = _potvrzeni_soukromi()  # U14 / F9: z konfigurace
    return {
        "real_patients": real_patients,
        "review": privacy_review_state(real_patients, confirmed_for=pro_kolik),
        "review_limit": privacy_review_limit(pro_kolik),
        "review_confirmed_for": pro_kolik,
        "review_confirmed_on": kdy,
        "review_confirmed_ref": kde,
    }

# Severita pro odvození "nejhoršího" stavu z podčástí (vyšší = horší).
_SEVERITY = {
    STATE_OK: 0,
    # ⚪ Volba uživatelů = nikdy horší než OK. ⛔ Kdyby tu chyběl, `_worst_state`
    # by neznámý stav bral jako 4 (= unknown) a celá stránka Systém by
    # zežloutla kvůli zdroji, který nikdo nemá — přesně D-03 z rozboru.
    STATE_NOT_CONFIGURED: 0,
    STATE_NOT_INSTRUMENTED: 1,
    STATE_SUPPRESSED: 1,
    STATE_DEGRADED: 2,
    STATE_STALE: 3,
    STATE_UNKNOWN: 4,
    STATE_CONFLICT: 5,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _worst_state(states) -> str:
    worst = STATE_OK
    for s in states:
        if _SEVERITY.get(s, 4) > _SEVERITY.get(worst, 0):
            worst = s
    return worst


def build_envelope(
    data: Any,
    *,
    state: str,
    source_kind: str,
    freshness: str,
    as_of: Optional[datetime] = None,
) -> dict:
    """Zabalí ``data`` do společného kontraktu (spec §3). ``generated_at`` = teď.
    ``as_of`` = čas, ke kterému data platí (default teď)."""
    now = _utcnow()
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _iso(now),
        "as_of": _iso(as_of) if as_of else _iso(now),
        "state": state,
        "source_kind": source_kind,
        "freshness": freshness,
        "data": data,
    }


# ── Prahy čerstvosti (spec §4.2 návrh; PŘED PRODUKCÍ ověřit s vlastníky) ──
# realtime CGM: aging >15 min, stale >30 min
_REALTIME_THRESH = (15 * 60, 30 * 60)
# Garmin CIQ = realtime push, ale běžné mezery (mimo dosah / na nabíječce)
# → tolerantnější práh (N4 tuning 90 min), ať to falešně nealarmuje.
_GARMIN_THRESH = (90 * 60, 180 * 60)
# denní wearables: aging >36 h, stale >72 h
_DAILY_THRESH = (36 * 3600, 72 * 3600)

# Ingest allowlist — POUZE reálné zdroje. Vyloučeny simulátorové/externí
# ('dexcom_simglucose_counterfactual', 'libre_public_shanghai_t1dm', 'manual',
# 'mock') — ty NEJSOU živý ingest a nesmí maskovat výpadek.
_CGM_DEXCOM_SOURCES = ("dexcom_share", "dexcom_g7")
_CGM_LIBRE_SOURCES = ("libre_api", "libre2", "libre3", "libre_ble")
# ⭐ SYAI-1 (27. 10. 2026, runbook vlny §3.4): Syai Tag přes telefon. Klíč
# dohledu ``syai`` (dohled `policy.CGM_INGEST_SOURCES` ho má ve skupině CGM).
_CGM_SYAI_SOURCES = ("syai_app",)
#: ⭐ SYAI-1: zdroje, které zapisuje JEN telefon a nemají serverové připojení
#: (žádný token, žádná tabulka spojení). „Kdo ho má" se u nich NEDÁ zjistit
#: z registru ⇒ jmenovatel karty ``/system/ingest-health`` = kdo za
#: ``_CONNECTED_LOOKBACK`` poslal data. 0 takových ⇒ ⚪ ``not_configured``
#: (nikdo ho nepoužívá), ⛔ ne ❔ ``unknown`` — trvalé ❔ nad zdrojem, který
#: zatím nikdo nemá, by barvilo platformu (nález D-03). Dexcom / Libre beze změny.
_CGM_PHONE_ONLY_KEYS = frozenset({"syai"})


@asynccontextmanager
async def _probe(db: AsyncSession):
    """SAVEPOINT kolem diagnostického dotazu, který se smí „jen tak" nepovést.

    ⛔ PROČ TO TU JE (2026-09-03, nález z K2 brány)
    ----------------------------------------------
    Dohled se skládá z desítek sond a **každá je schválně obalená
    ``except Exception``** — výpadek jednoho zdroje nesmí shodit celý panel
    (spec §10: raději ``unknown`` než falešná nula). Jenže v PostgreSQL platí,
    že **jakákoli chyba SQL zruší celou transakci**: od té chvíle každý další
    dotaz na tom spojení skončí ``InFailedSQLTransactionError``.

    Důsledek: první sonda, která selže, **tiše shodí všechny sondy za sebou** —
    a to zrovna v situaci, kdy dohled potřebujeme nejvíc (rozjetá migrace,
    chybějící tabulka). Panel by ukázal „unknown" všude a vypadalo by to jako
    problém desítek zdrojů místo jednoho. To je přesně ta „alert dead-path".
    Odhalilo se to na sondě ``alembic_version``: v testovacím schématu (staví
    se z ORM metadat, ne migracemi) ta tabulka neexistuje → od ``/overview``
    dál padalo v témže requestu úplně všechno.

    ⛔ NELZE použít ``db.rollback()``: sešrotoval by celou transakci requestu
    (a v testech i data z fixtur). SAVEPOINT vrátí jen tenhle jeden dotaz
    a spojení nechá použitelné.
    """
    async with db.begin_nested():
        yield


def _freshness_from_age(age_sec, aging_sec, stale_sec, configured=None):
    """(freshness, state) z věku dat. None věk = zdroj nikdy nic nedodal.

    ⭐ 2026-09-09 (D-01): ``configured`` = „má zdroj aspoň jeden aktivní účet?"
      * ``False`` → ⚪ ``not_configured`` — ⛔ BEZ OHLEDU na věk dat. Kdo zdroj
        odpojil, nechal data v DB (rozbor V2); z ``max(timestamp)`` by byl
        ⏳ stale navždy.
      * ``True`` / ``None`` (nevíme, nebo zdroj bez detekce — HC, CGM) →
        rozhoduje věk jako dřív.
    ⚠️ ``configured=True`` + ``age None`` zůstává ``not_instrumented``: „někdo
    ho má, ale nikdy nic nedorazilo" je platformně vidět v ``configured``
    poli řádku; zda je to porucha, rozhoduje per-uživatelský watchdog
    (``tasks.wearables_sync``), ⛔ ne platformní maximum.
    """
    if configured is False:
        return FRESH_UNKNOWN, STATE_NOT_CONFIGURED
    if age_sec is None:
        return FRESH_UNKNOWN, STATE_NOT_INSTRUMENTED
    if age_sec > stale_sec:
        return FRESH_STALE, STATE_STALE
    if age_sec > aging_sec:
        return FRESH_AGING, STATE_DEGRADED
    return FRESH_FRESH, STATE_OK


async def _wearable_configured(db: AsyncSession) -> dict[str, Optional[bool]]:
    """⭐ Per wearable: má ho aspoň jeden AKTIVNÍ účet? ``None`` = nevíme.

    Čte JEN registr ``wearable_source_registry`` (⛔ žádný seznam zdrojů tady).
    FAIL-SAFE: cokoli selže → prázdný slovník → sonda se chová jako dřív
    (jen z věku dat). ⛔ Nikdy nesmí shodit `/system`.
    ⚠️ Vrací se BOOL, ⛔ ne počet: platformní sonda nemá k-anonymitu a počet
    „1 účet má Ouru" by byl profil jednoho člověka. „Někdo má" už z řádku
    plyne i dnes (čas posledního přítoku), takže bool nic nového neprozradí.
    """
    try:
        from services import wearable_source_registry as _wsr
        async with _probe(db):
            active_ids = list(
                (await db.execute(select(User.id).where(User.is_active.is_(True)))).scalars().all()
            )
        # ⭐ SAVEPOINT per ZDROJ (`isolate`), ⛔ ne jeden kolem všech: chyba
        # dotazu na Ouru by jinak v Postgresu shodila i dotaz na Garmin a
        # všechny sondy za nimi (viz `_probe`).
        owners = await _wsr.platform_connected_users(db, active_ids,
                                                     isolate=lambda: _probe(db))
    except Exception:
        return {}
    out: dict[str, Optional[bool]] = {}
    for key, users in owners.items():
        out[key] = None if users is None else bool(users)
    return out


async def _ingest_freshness(db: AsyncSession) -> list[dict]:
    """System-wide (napříč účty) čerstvost ingest zdrojů. Každý izolovaně.

    ⭐ 2026-09-09 (D-02): wearables dostávají navíc vstup ``configured``
    z registru (Oura = token, Garmin = aktivní device token, HC = nevíme).
    Zdroj, který nikdo nemá, je ⚪ ``not_configured`` a ⛔ nebarví platformu.
    CGM zdroje ``configured`` nemají (``None``) — hlídají se jako skupina.
    """
    from models.glucose_reading import GlucoseReading
    from models.garmin_realtime_reading import GarminRealtimeReading
    from models.oura_daily_sleep import OuraDailySleep
    from models.health_connect_daily import HealthConnectDaily

    now = _utcnow()
    configured_by_key = await _wearable_configured(db)

    async def _glucose(sources):
        r = await db.execute(
            select(func.max(GlucoseReading.timestamp)).where(
                GlucoseReading.source.in_(sources)
            )
        )
        return r.scalar()

    async def _model_max(model, col):
        r = await db.execute(select(func.max(getattr(model, col))))
        return r.scalar()

    # (key, kind, thresh, resolver)
    registry = [
        ("dexcom", "realtime", _REALTIME_THRESH, lambda: _glucose(_CGM_DEXCOM_SOURCES)),
        ("libre", "realtime", _REALTIME_THRESH, lambda: _glucose(_CGM_LIBRE_SOURCES)),
        ("garmin", "realtime", _GARMIN_THRESH, lambda: _model_max(GarminRealtimeReading, "timestamp")),
        ("oura", "daily", _DAILY_THRESH, lambda: _model_max(OuraDailySleep, "created_at")),
        ("health_connect", "daily", _DAILY_THRESH, lambda: _model_max(HealthConnectDaily, "created_at")),
        # ⭐ SYAI-1: nikdy žádná data ⇒ `not_instrumented` (⛔ nebarví, ⛔ poplach).
        # Řádek až NA KONCI: pořadí dotazů starších zdrojů zůstává beze změny.
        ("syai", "realtime", _REALTIME_THRESH, lambda: _glucose(_CGM_SYAI_SOURCES)),
    ]
    out: list[dict] = []
    for key, kind, thresh, resolver in registry:
        # ⚪ `configured` jen pro wearables z registru; CGM klíče tam nejsou → None.
        configured = configured_by_key.get(key)
        try:
            if key == "garmin":
                # ⌚ 2026-09-23 (`GB-CIQ-FRESH`): čerstvost Garminu PER METRIKA.
                # `MAX(timestamp)` byl vždycky z řádku s KROKY (razítko `now`),
                # takže smrt tepu / SpO₂ dohled nepoznal. Stav řádku = nejhorší
                # ze ZNÁMÝCH metrik; ❔ `unknown_metric` (nikdo neposlal) do něj
                # ⛔ nevstupuje, ⭐ ale jde ven v `metrics[]`, aby byl vidět.
                # Řádkové `age_seconds` zůstává „kdy naposledy COKOLI přiteklo"
                # (západka „očekávané zdroje" v hlídači ho čte dál).
                from services import garmin_metric_freshness as _gmf
                async with _probe(db):
                    by_metric = await _gmf.last_by_metric(db, now=now)
                metrics = _gmf.metric_rows(by_metric, now)
                st, fresh, age, last_iso = _gmf.row_state(metrics)
                if configured is False:
                    # ⚪ Nikdo hodinky nemá — jako u `_freshness_from_age`.
                    st, fresh = STATE_NOT_CONFIGURED, FRESH_UNKNOWN
                # ⌚ 2026-09-24 (`GB-CIQ-REJECTED`): co server z hodinek
                # ODMÍTL (neznámá metrika, vadný tvar, mimo rozsah…). Dosud
                # to tiše zahodil a nikdo se to nedozvěděl. Tři stavy:
                # ✅ nic / 🔴 odmítá (a co) / ❔ od startu procesu žádná
                # dávka. ⛔ Nevstupuje do stavu řádku ani do poplachu —
                # je to informace na obrazovce, ⛔ ne tlak. Selhání
                # počítadla ⛔ neshodí sondu Garminu: pole se prostě
                # nepošle a dohled řekne „nevíme".
                try:
                    from services import garmin_ciq_reject_stats as _rs
                    rejected = _rs.snapshot(now)
                except Exception:  # noqa: BLE001
                    rejected = None
                out.append({
                    "key": key,
                    "kind": kind,
                    "age_seconds": age,
                    "state": st,
                    "freshness": fresh,
                    "last_ingest_at": last_iso,
                    "configured": configured,
                    # ⭐ ADITIVNÍ: per-metrika (starší dohled pole ignoruje).
                    "metrics": metrics,
                    # ⭐ ADITIVNÍ: odmítnuté vzorky z hodinek (viz výš).
                    "rejected": rejected,
                })
                continue
            async with _probe(db):
                last = await resolver()
            age = (now - last).total_seconds() if last else None
            fresh, st = _freshness_from_age(age, thresh[0], thresh[1], configured)
            out.append({
                "key": key,
                "kind": kind,
                # ⭐ Věk a čas se u ⚪ nechávají: obrazovka smí říct „nikdo ho
                # nepoužívá (poslední záznam před 40 dny)" — je to kontext,
                # ⛔ ne poplach. Hlídač (`alerting._apply_ingest_flow`) věk u
                # `not_configured` do západky „očekávané zdroje" ⛔ nesype.
                "age_seconds": round(age, 1) if age is not None else None,
                "state": st,
                "freshness": fresh,
                "last_ingest_at": _iso(last),
                # ⭐ ADITIVNÍ pole (starší dohled ho ignoruje): True = aspoň
                # jeden aktivní účet zdroj má · False = nikdo · None = nevíme
                # (CGM, Health Connect, selhaná detekce).
                "configured": configured,
            })
        except Exception:
            # Výpadek zdroje → unknown, NIKDY falešná nula/OK (spec §10).
            out.append({
                "key": key,
                "kind": kind,
                "age_seconds": None,
                "state": STATE_UNKNOWN,
                "freshness": FRESH_UNKNOWN,
                "last_ingest_at": None,
                "configured": configured,
            })
    return out


def _alembic_heads() -> set:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    return set(script.get_heads())


async def _migrations_state(db: AsyncSession):
    """(state, {current, head, match}) — bez raw chyby (spec §4.2/§9)."""
    try:
        loop = asyncio.get_event_loop()
        heads = set(await loop.run_in_executor(None, _alembic_heads))
        # ⚠️ Tahle sonda je hlavní podezřelý na „chyba shodí celou transakci":
        # `alembic_version` je jediná tabulka mimo ORM metadata, takže tam, kde
        # se schéma nestaví migracemi (testy), prostě NENÍ. Viz `_probe`.
        async with _probe(db):
            res = await db.execute(text("SELECT version_num FROM alembic_version"))
            db_revs = {r[0] for r in res.fetchall()}
        ok = bool(db_revs) and db_revs == heads
        return (
            STATE_OK if ok else STATE_DEGRADED,
            {"current": sorted(db_revs), "head": sorted(heads), "match": ok},
        )
    except Exception:
        return STATE_UNKNOWN, {"current": None, "head": None, "match": None}


async def _database_state(db: AsyncSession):
    """(state, response_time_ms) — lehký ping."""
    t0 = time.monotonic()
    try:
        async with _probe(db):
            await db.execute(text("SELECT 1"))
        return STATE_OK, round((time.monotonic() - t0) * 1000, 1)
    except Exception:
        return STATE_UNKNOWN, None


def _outcome_projection(rec: dict) -> Optional[dict]:
    """Projekce výsledků (hit / miss / ❔ unknown) jedné smyčky pro dohled.

    Vrací ``None``, když registr výsledky ⛔ nezná (starší kód bez
    ``record_outcome``) — dohled pak ⛔ netvrdí nic. ⛔ Nikdy nevyhodí: kdyby
    projekce spadla, přišel by dohled o CELOU kartu plánovaných úloh kvůli
    jednomu číslu.
    """
    try:
        if not isinstance(rec, dict) or "outcome_hit" not in rec:
            return None

        def _cele(v: object) -> int:
            try:
                return int(v or 0)
            except (TypeError, ValueError):
                return 0

        hit = _cele(rec.get("outcome_hit"))
        miss = _cele(rec.get("outcome_miss"))
        unknown = _cele(rec.get("outcome_unknown"))
        rozhodnuto = hit + miss
        return {
            "measured": bool(rec.get("outcome_measured", False)),
            "hit": hit,
            "miss": miss,
            "unknown": unknown,
            "total": hit + miss + unknown,
            # ⭐ Přepočítáno tady (⛔ ne opsáno), ať dohled nikdy nedostane
            # procento, které nesedí na součty vedle něj.
            "hit_rate_pct": round(100.0 * hit / rozhodnuto, 1) if rozhodnuto else None,
        }
    except Exception:
        return None


def _scheduler_summary(snap: dict):
    """(state, counts, allowlist_items) z task_registry.snapshot().
    ALLOWLIST polí (spec §4.2): name, state, last_success_at,
    consecutive_failures, processed_count, interval_sec.
    ZÁMĚRNĚ VYNECHÁVÁ last_error/last_error_at (žádný exception text §9).

    ⭐ 2026-09-24 (b): + ``outcome`` — JAK DOPADLA upozornění téhle smyčky
    (``task_registry.record_outcome``): ``measured`` (smyčka výsledek vůbec
    měří — viz ``task_registry.OUTCOME_TASKS``), ``hit`` / ``miss`` /
    ``unknown`` / ``total`` (celá čísla, součty od startu procesu) a
    ``hit_rate_pct`` (``None``, dokud není co počítat — ⛔ ne 0).
    ⛔ ŽÁDNÁ PACIENTSKÁ DATA: jsou to součty per smyčka, ⛔ bez user_id a
    ⛔ bez hodnot glykémie — registr je ani nemá. ⭐ Aditivní pole: starší
    dohled ho ignoruje, novější ho vykreslí (⛔ ne jako poplach — jen údaj,
    viz ``admin-dashboard/app/policy.outcome_summary``). Starší registr bez
    výsledků ⇒ ``outcome`` chybí ⇒ dohled řekne „nevíme"."""
    tasks = snap.get("tasks", {}) or {}
    missing = snap.get("missing_tasks", []) or []
    stale = snap.get("stale_tasks", []) or []
    failing = snap.get("failing_tasks", []) or []
    counts = {
        "expected": snap.get("expected_task_count"),
        "running": snap.get("running_task_count"),
        "missing": len(missing),
        "stale": len(stale),
        "failing": len(failing),
    }
    items = []
    for name in sorted(tasks.keys()):
        rec = tasks[name] or {}
        if name in failing:
            st = STATE_DEGRADED
        elif name in stale:
            st = STATE_STALE
        elif not rec.get("ever_ran"):
            st = STATE_UNKNOWN
        else:
            st = STATE_OK
        item = {
            "name": name,
            "state": st,
            "last_success_at": rec.get("last_success_at"),  # už ISO ze snapshotu
            "consecutive_failures": rec.get("consecutive_failures"),
            "processed_count": rec.get("processed_count"),
            "interval_sec": rec.get("interval_sec"),
        }
        vysledek = _outcome_projection(rec)
        if vysledek is not None:
            item["outcome"] = vysledek
        items.append(item)
    if snap.get("all_ok"):
        state = STATE_OK
    elif missing or failing:
        state = STATE_DEGRADED
    elif stale:
        state = STATE_STALE
    else:
        # ⭐ SECOPS15 (2026-09-25): snapshot bez ``all_ok`` a bez jakéhokoli
        # nálezu (prázdný / poškozený / starý registr) ⛔ NENÍ důkaz zdraví ⇒
        # ❔ ``unknown``. Dřív tu bylo ``ok`` ⇒ dohled zelený z ničeho.
        state = STATE_UNKNOWN
    return state, counts, items


async def _accounts_counts(db: AsyncSession):
    """(total, active, admin) system account counts — NE eligible cohort,
    proto se NEsuppressuje (spec §4.1 příklad ukazuje total:1)."""
    try:
        async with _probe(db):
            row = (await db.execute(
                select(
                    func.count(),
                    func.count().filter(User.is_active.is_(True)),
                    func.count().filter(User.is_admin.is_(True)),
                ).select_from(User)
            )).one()
        return int(row[0]), int(row[1]), int(row[2])
    except Exception:
        return None, None, None


async def _real_patient_count(db: AsyncSession) -> Optional[int]:
    """Kolik je SKUTEČNÝCH pacientů = aktivní účty **minus servisní**.

    ⭐ Definici „kdo je pacient" si tu ⛔ NEVYMÝŠLÍME — bere se kanonická
    z `services.patient_ops_service.split_service_accounts` (dva explicitní
    zdroje pravdy: `users.created_via='service'` a seznam e-mailů v configu).
    ⛔ Dvě definice „pacienta" v jednom repozitáři by se dřív nebo později
    rozešly a pojistka `privacy_review_state` by hlídala něco jiného než
    stránka Pacienti.

    ⚠️ E-mail se načítá VÝHRADNĚ kvůli porovnání se seznamem servisních účtů
    a ⛔ do odpovědi nejde ani omylem — ven jde jediné číslo.

    ⛔ Fail direction: jakákoli chyba → ``None`` = „nevíme". ⛔ Ne 0 a ⛔ ne 2;
    falešná nula by pojistku tiše uspala, falešná dvojka by zvonila napořád.

    ⚠️ Strop 10 000 řádků: nad ním je vrácené číslo DOLNÍ ODHAD. ⛔ Pojistce to
    nevadí — ta se ptá jen „je jich víc než jeden?", a to je nad stropem
    pravda tak jako tak. ⛔ Kdyby se to číslo někdy začalo používat k něčemu
    jinému než k té otázce, tenhle strop se musí řešit.
    """
    try:
        from services.patient_ops_service import split_service_accounts

        async with _probe(db):
            rows = (await db.execute(
                select(User.id, User.email, User.created_via)
                .where(User.is_active.is_(True))
                .limit(10000)
            )).all()
        patients, _excluded = split_service_accounts(rows)
        return len(patients)
    except Exception:
        return None


async def _storage_state() -> tuple[str, dict]:
    """2026-08-04: stav zápisu do ``settings.upload_dir`` (lékařské dokumenty
    + cache reportu). Zdroj je ``utils.storage_health`` — skutečný zápisový
    test, ne jen počítání spadlých requestů.

    Bez tohohle dlaždice v dohledu chyběl celý jeden režim selhání: bind-mount
    přebije ``chown`` z Dockerfile → ``/app/data`` je root:root → uploady tiše
    nefungují. Projekce NEobsahuje cestu ani text výjimky (spec: žádné path).
    """
    try:
        from utils import storage_health

        snap = await storage_health.check_upload_dir()
        raw = snap.get("state")
        state = {
            storage_health.STATE_OK: STATE_OK,
            storage_health.STATE_ERROR: STATE_DEGRADED,
        }.get(raw, STATE_UNKNOWN)
        return state, {
            "writable": snap.get("writable"),
            "checked_at": snap.get("checked_at"),
            "stage": snap.get("stage"),
            "error_type": snap.get("error_type"),
        }
    except Exception:
        return STATE_UNKNOWN, {
            "writable": None, "checked_at": None,
            "stage": None, "error_type": None,
        }


async def get_overview(db: AsyncSession) -> dict:
    """Lehké shrnutí pro první render (spec §4.1)."""
    now = _utcnow()
    total, active, admin = await _accounts_counts(db)
    accounts = {
        "total": total,
        "active": active,
        "inactive": (total - active) if (total is not None and active is not None) else None,
        "admin": admin,
    }

    db_state, _ = await _database_state(db)
    mig_state, _ = await _migrations_state(db)
    try:
        from tasks.task_registry import snapshot as _snap
        sched_state, _, _ = _scheduler_summary(_snap())
    except Exception:
        sched_state = STATE_UNKNOWN
    storage_state, _storage_detail = await _storage_state()
    system = {
        "api": STATE_OK,  # když odpovídáme, API běží
        "database": db_state,
        "migrations": mig_state,
        "schedulers": sched_state,
        "storage": storage_state,
    }

    # ── SOUKROMÍ (spec §8, ⭐ přepsáno 2026-09-18 — viz blok u `K_THRESHOLD`)
    #
    # ⛔ Do 2026-09-18: `clinical_cards = "suppressed"`, dokud kohorta < 5.
    # ⭐ Od 2026-09-18: karty se ⛔ neschovávají — vrací se anonymizované
    # (žádný identifikátor, jen distribuce) a s popiskem, co v nich při malé
    # kohortě doopravdy je. `"unknown"` zůstává pro „počet účtů se nedal
    # zjistit" — ⛔ to ⛔ není totéž co „je vás málo".
    clinical = "unknown" if total is None else (
        "suppressed" if suppress_aggregate(total) else "available"
    )
    real_patients = await _real_patient_count(db)
    privacy = {
        "k_threshold": K_THRESHOLD,
        "clinical_cards": clinical,
        "anonymization": anonymization_meta(total),
        # 🔴 Kolik je SKUTEČNÝCH pacientů (bez servisních účtů) a co z toho
        # plyne pro rozhodnutí „práh sundán". Viz `privacy_review_state`.
        # ⭐ T1-29 (2026-09-29): + potvrzení majitele pro 2 pacienty.
        **privacy_review_fields(real_patients),
    }

    # F1: instrumentace personalizační platformy zatím není → false (ne fake).
    instrumentation = {"readiness": False, "per_user_models": False, "training_queue": False}

    data = {
        "system": system,
        "accounts": accounts,
        "privacy": privacy,
        "instrumentation": instrumentation,
    }
    overall = _worst_state([db_state, mig_state, sched_state, storage_state])
    return build_envelope(data, state=overall, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


def _update_check_state() -> dict | None:
    """P3: stav kontroly nové verze; selhání ⇒ ``None`` (dohled ukáže ❔)."""
    try:
        from services import update_check_service
        return update_check_service.get_state()
    except Exception:  # noqa: BLE001 — kosmetika nesmí shodit /system
        return None


async def get_system(db: AsyncSession) -> dict:
    """Sanitizovaná projekce /api/health/ops + ingest freshness (spec §4.2).
    ŽÁDNÝ exception text / hostname / path / env / credential."""
    now = _utcnow()
    db_state, db_ms = await _database_state(db)
    mig_state, mig_detail = await _migrations_state(db)
    try:
        from tasks.task_registry import snapshot as _snap
        snap = _snap()
    except Exception:
        snap = {}
    sched_state, sched_counts, sched_items = _scheduler_summary(snap)
    ingest = await _ingest_freshness(db)
    storage_state, storage_detail = await _storage_state()

    # ⭐ D-03 (2026-09-09): ⚪ `not_configured` do obálky NEVSTUPUJE — volba
    # uživatelů nesmí zbarvit „Technický stav systému". (`_SEVERITY` ho má
    # jako 0, tohle je druhá, na tabulce nezávislá pojistka.)
    substates = [db_state, mig_state, sched_state, storage_state] + [
        i["state"] for i in ingest if i["state"] != STATE_NOT_CONFIGURED
    ]
    overall = _worst_state(substates)

    data = {
        "api": {"state": STATE_OK},
        # ⭐ 2026-09-02: verze BĚŽÍCÍHO backendu (semver, `build_info.py`).
        # Doteď dohled o verzi serveru nevěděl nic a jediný odvozený
        # identifikátor byl Alembic head — jenže head se při deployi BEZ
        # migrace nezmění, takže „head sedí" ⛔ neznamená „běží nový kód".
        # ADITIVNÍ pole: starší dohled ho ignoruje, novější dohled jeho
        # NEPŘÍTOMNOST vykreslí jako „❔ nevíme" (⛔ ne jako „v pořádku") —
        # a tím zároveň odpoví na otázku „proběhl vůbec ten deploy?".
        "backend": {
            "version": BACKEND_VERSION,
            # 📱 2026-09-24: co server považuje za NEJNOVĚJŠÍ VYDANÉ APK
            # (`settings.latest_app_version` = `build_info.LATEST_APP_VERSION`,
            # `.env` ho přebije). ⭐ Táž hodnota, kterou dostává telefon
            # z `/api/v1/version-info` — dohled se tak na `/patients` ptá
            # „má pacient starší APK, než je k mání?" nad STEJNÝM číslem, jaké
            # vidí appka. ADITIVNÍ pole: starší dohled ho ignoruje, novější
            # jeho nepřítomnost vykreslí jako ❔ (⛔ ne jako „má aktuální").
            "latest_app_version": settings.latest_app_version,
            # ⭐ Jen ANO/NE, ⛔ nikdy samotný odkaz: poplach z toho řekne, jestli
            # si pacient novou verzi stáhne sám z appky, nebo mu ji musí
            # majitel poslat ručně.
            "app_update_url_set": bool((settings.app_update_url or "").strip()),
            # 📣 P3 RUN9b (10. 11. 2026): vyšla nová verze serveru? (veřejný
            # seznam vydání na GitHubu, nejvýš 1× za 24 h, `UPDATE_CHECK_ENABLED`).
            # ⛔ Do `state` obálky NEVSTUPUJE — „nelze ověřit" není porucha.
            "update_check": _update_check_state(),
        },
        "database": {"state": db_state, "response_time_ms": db_ms},
        "migrations": {"state": mig_state, **mig_detail},
        "schedulers": {"state": sched_state, "counts": sched_counts, "items": sched_items},
        # 2026-08-04: úložiště (lékařské dokumenty + cache reportu). Skutečný
        # zápisový test — viz utils/storage_health.py.
        "storage": {"state": storage_state, **storage_detail},
        "ingest": ingest,
    }
    return build_envelope(data, state=overall, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


# ═══════════════════════════════════════════════════════════════════════
# FÁZE F2 — Model A karty (status + shadow). Read-only, jen user_id=1.
# ═══════════════════════════════════════════════════════════════════════

STATUS_CONTRACT_VERSION = "model-a-status-v1"  # spec §4.4 (uvnitř data)

# Enum okna (spec §4.5) — jiné hodnoty router odmítne.
_WINDOW_MAP = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}

# Operační DISPLAY prahy — NE frozen M4 verdikt (ten běží OFFLINE přes
# services.model_a_m4_evaluation nad exportem). Malý N = šumivé MAE/coverage.
_OP_MIN_PAIRED_MAE = 100
_OP_MIN_PAIRED_COVERAGE = 100


def _normalize_reason(reason: str) -> str:
    """Raw reason → allowlist bucket (spec §4.5). Raw reason se NEVRACÍ."""
    from services.model_shadow import CONTRACT_ABSTAIN_REASONS

    r = (reason or "").strip()
    if "no_label" in r:
        return "no_label"
    if r == "model_timeout":
        return "model_timeout"
    if r in ("model_error", "model_output_unparseable"):
        return "model_error"
    if r == "shadow_rolled_back":
        return "shadow_rolled_back"
    if r == "model_not_deployed":
        return "model_not_deployed"
    if r in CONTRACT_ABSTAIN_REASONS:
        return "contract_abstain"
    return "other"


def _p95_ceil(values) -> Optional[float]:
    """p95 stejnou metodou jako services.model_a_m4_evaluation._p95 (ceil-1)."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    idx = max(0, math.ceil(0.95 * len(vals)) - 1)
    return vals[idx]


async def get_model_a_status(db: AsyncSession) -> dict:
    """Runtime kontrakt model-a-status-v1 (spec §4.4). Zdroj: live config +
    načtený serving slot + shadow DB. Fail-closed `unknown` při chybě/nesouladu.
    NEVRACÍ user ID, registry path, env, soubory bundlu ani predikci."""
    now = _utcnow()
    try:
        import services.model_shadow_service as mss
        from models.model_shadow_prediction import ModelAShadowPrediction as P

        enabled = bool(settings.model_shadow_enabled)
        slot_loaded = getattr(mss, "_model_infer", None) is not None
        rolled_back = bool(getattr(mss, "_shadow_state").rolled_back)

        # ⭐ VV-S3 (29. 10. 2026): účet shadow sběru z konfigurace
        # (`MODEL_SHADOW_USER_ID`) — STEJNÁ funkce jako sběr (⛔ rozejít se).
        uid = mss.shadow_user_id()

        if not enabled:
            runtime_state = "dormant"
        elif uid is None:
            # ⭐ R3-5 (3. 11. 2026, DK11): zapnuto, ale není pro koho ⇒ nic
            # neběží. Dřív `dormant` (= „spí, v pořádku") ⇒ ⛔ žádný poplach,
            # ačkoli provozovatel shadow chtěl. Teď `misconfigured` (dohled
            # ho má v CRITICAL_STATES) + `reason` níž.
            runtime_state = "misconfigured"
        elif rolled_back:
            runtime_state = "rolled_back"
        elif not slot_loaded:
            runtime_state = "dormant"  # model není nasazen → běží dormant
        else:
            runtime_state = "active"

        # identita z POSLEDNÍHO shadow řádku = co se reálně loguje
        last = (await db.execute(
            select(P.model_id, P.contract_version, P.decision_at)
            .where(P.user_id == uid)
            .order_by(P.decision_at.desc())
            .limit(1)
        )).first()
        last_ok = (await db.execute(
            select(func.max(P.decision_at)).where(
                P.user_id == uid, P.status == "ok"
            )
        )).scalar()

        data = {
            "contract": STATUS_CONTRACT_VERSION,
            "enabled": enabled,
            "scope": "single_user_shadow",
            "model_id": last.model_id if last else None,
            "contract_version": last.contract_version if last else None,
            "serving_approved": False,  # zmrazeně false (spec §4.4)
            "runtime_state": runtime_state,   # active|dormant|misconfigured|rolled_back|unknown
            "rollback_state": "engaged" if rolled_back else "clear",  # |unknown
            "last_attempt_at": _iso(last.decision_at) if last else None,
            "last_success_at": _iso(last_ok),
            # ⭐ VV-S3 (aditivní, DK11): proč nic neběží, když účet chybí.
            "reason": mss.SHADOW_NENASTAVEN_REASON if uid is None else None,
        }
        return build_envelope(data, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)
    except Exception:
        data = {
            "contract": STATUS_CONTRACT_VERSION,
            "enabled": None,
            "scope": "single_user_shadow",
            "model_id": None,
            "contract_version": None,
            "serving_approved": False,
            "runtime_state": "unknown",
            "rollback_state": "unknown",
            "last_attempt_at": None,
            "last_success_at": None,
        }
        return build_envelope(data, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)


async def get_model_a_shadow(db: AsyncSession, window: str) -> dict:
    """Shadow provozní agregáty (spec §4.5). NIKDY nevrací rows / decision
    timestamps / predicted / actual / intervaly jednotlivých řádků.
    KRITICKÝ INVARIANT: eligible denominator přes KANONICKOU
    services.model_shadow.is_eligible_shadow_attempt (žádná druhá definice)."""
    now = _utcnow()
    delta = _WINDOW_MAP.get(window)
    if delta is None:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)
    since = now - delta

    try:
        from services.model_shadow_service import shadow_user_id
        from models.model_shadow_prediction import ModelAShadowPrediction as P

        uid = shadow_user_id()  # ⭐ VV-S3: None ⇒ IS NULL ⇒ žádné řádky
        rows = (await db.execute(
            select(
                P.status, P.reason, P.predicted_value, P.actual_cgm,
                P.interval_low, P.interval_high, P.latency_ms,
            )
            .where(P.user_id == uid, P.decision_at >= since)
            .limit(50000)  # bezpečnostní strop (žádný neomezený endpoint, spec §6)
        )).all()
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    m = _shadow_metrics(rows)

    # reason_counts nad NE-ok + no_label (proč nebyla predikce/label), normalizováno
    buckets: Counter = Counter()
    for r in rows:
        if r.status != "ok" or "no_label" in (r.reason or ""):
            buckets[_normalize_reason(r.reason)] += 1
    reason_counts = [{"reason": k, "count": v} for k, v in sorted(buckets.items())]

    data = {
        "window": window,
        "scope": "single_user_shadow",
        "attempt_count": m["attempt_count"],
        "eligible_attempt_count": m["eligible_attempt_count"],
        "ok_count": m["ok_count"],
        "unavailable_count": m["unavailable_count"],
        "availability_pct": m["availability_pct"],
        "paired_count": m["paired_count"],
        "mae_mmol": m["mae_mmol"],
        "interval_coverage_pct": m["interval_coverage_pct"],
        "p95_latency_ms": m["p95_latency_ms"],
        "reason_counts": reason_counts,
        "support": {
            "mae": {
                "paired_count": m["paired_count"],
                "operational_min": _OP_MIN_PAIRED_MAE,
                "sufficient": m["paired_count"] >= _OP_MIN_PAIRED_MAE,
            },
            "coverage": {
                "eligible_count": m["coverage_eligible_count"],
                "operational_min": _OP_MIN_PAIRED_COVERAGE,
                "sufficient": m["coverage_eligible_count"] >= _OP_MIN_PAIRED_COVERAGE,
            },
            "note": "operacni display support; frozen M4 verdikt bezi OFFLINE (model_a_m4_evaluation nad exportem), NE zde",
        },
        "m4_verdict": None,  # verdikt se ZDE nepočítá (offline, frozen)
    }
    return build_envelope(data, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


# ═══════════════════════════════════════════════════════════════════════
# FÁZE F3 — /models (manifest hash-allowlist) + /accounts-consents + k=5.
# ═══════════════════════════════════════════════════════════════════════

# Manifest allowlist (spec §7). ŽÁDNÉ globy ani cesta z requestu. Kontrolní
# hashe zachycují SOUČASNÝ časový řez — legitimní nová verze = EXPLICITNÍ update
# téhle konstanty, NIKDY vypnutí kontroly. MD nikdy není `artifact`.
_MANIFEST_ALLOWLIST = {
    "model_b_m1": {
        "filename": "MODEL-B-M1-BASELINE-MANIFEST.json",
        "sha256": "a5b87bff5a7d643efa5936356dbfabd49f2f27e9eb2579d9bc0fd0bb15439dec",
        "manifest_version": "model-b-m1-baseline-manifest-v1",
        "fields": (
            "manifest_version", "gate_version", "harness_version", "run_date",
            "model_artifact_saved", "sealed_holdout_outcomes_opened",
            "serving_approved", "server_or_production_write",
        ),
    },
    "model_c_m3": {
        "filename": "MODEL-C-M3-CROSS-COHORT-MANIFEST.json",
        "sha256": "bb689cd18a1e229d59297fade0d2eeafb08f0e55aae9d314a63976e907ae221f",
        "manifest_version": "model-c-m3-cross-cohort-manifest-v1",
        "fields": (
            "manifest_version", "pipeline_versions", "run_date", "clinical_evidence",
            "model_registry_artifact_written", "serving_approved",
            "server_or_production_write", "post_result_tuning_or_reselection",
            "m2_raw_holdout_reopen_count",
        ),
    },
    "model_c_m3_v2": {
        "filename": "MODEL-C-M3-V2-CALIBRATION-MANIFEST.json",
        "sha256": "81a4bcfe0b4bf805ddb62ebb30661700e106315f27c788d065aeffccb62424bb",
        "manifest_version": "model-c-m3-v2-calibration-manifest-v1",
        "fields": (
            "manifest_version", "run_date", "m3_verdict_changed", "serving_approved",
            "sealed_holdout_reads", "burned_external_reads",
            "model_registry_artifact_written",
        ),
    },
    "model_c_m3_v2_frozen": {
        "filename": "MODEL-C-M3-V2-FROZEN-HYPOTHESIS.json",
        "sha256": "87c278db31a2d5a48b3fd794d1a10547852598c8968d597e1e299598cfbe2662",
        "manifest_version": None,  # frozen hypothesis nemá manifest_version
        "fields": ("hypothesis_version", "frozen_on", "m3_verdict_changed", "serving_approved"),
    },
}


def _manifest_dir_candidates():
    cands = []
    override = getattr(settings, "admin_dashboard_manifest_dir", "") or ""
    if override:
        cands.append(Path(override))
    try:
        # repo/backend/services/admin_dashboard_service.py → parents[2] = repo → docs/
        cands.append(Path(__file__).resolve().parents[2] / "docs")
    except Exception:
        pass
    cands.append(Path("docs"))
    cands.append(Path("/app/docs"))
    return cands


def _verify_manifest(key: str):
    """(ok, projection|None, reason). Ověří sha256 + manifest_version + vrátí JEN
    allowlist pole. Selhání (chybí / hash / schema) → (False, None, reason);
    NIKDY fallback na MD ani na neověřený obsah (spec §7/§10)."""
    spec = _MANIFEST_ALLOWLIST[key]
    path = None
    for base in _manifest_dir_candidates():
        try:
            p = base / spec["filename"]
            if p.is_file():
                path = p
                break
        except Exception:
            continue
    if path is None:
        return False, None, "manifest_not_found"
    try:
        raw = path.read_bytes()
    except Exception:
        return False, None, "manifest_unreadable"
    if sha256(raw).hexdigest() != spec["sha256"]:
        return False, None, "hash_mismatch"
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return False, None, "manifest_unparseable"
    if spec["manifest_version"] is not None and data.get("manifest_version") != spec["manifest_version"]:
        return False, None, "manifest_version_mismatch"
    return True, {k: data.get(k) for k in spec["fields"]}, "verified"


def _source(kind, id_, as_of, hash_verified):
    return {"kind": kind, "id": id_, "as_of": as_of, "hash_verified": hash_verified}


async def _card_model_a(db: AsyncSession) -> dict:
    """A live deployment/gate stav POUZE z runtime /model-a/status (spec §4.3)."""
    env = await get_model_a_status(db)
    d = env.get("data") or {}
    return {
        "model_key": "A",
        "gate": "M4",  # shadow fáze
        "verdict": None,  # M4 probíhá, žádný frozen verdikt
        "deployment": d.get("runtime_state"),  # active|dormant|rolled_back|unknown
        "serving_approved": False,
        "model_id": d.get("model_id"),
        "contract_version": d.get("contract_version"),
        "source": _source("runtime", STATUS_CONTRACT_VERSION, env.get("as_of"), None),
    }


def _card_model_b() -> dict:
    ok, proj, reason = _verify_manifest("model_b_m1")
    if not ok:
        return {
            "model_key": "B", "gate": None, "verdict": None, "deployment": None,
            "serving_approved": None, "model_id": None, "contract_version": None,
            "source": _source("not_instrumented", "MODEL-B-M1-BASELINE-MANIFEST.json", None, False),
            "note": f"manifest_unverified:{reason}",
        }
    return {
        "model_key": "B",
        "gate": "M1",  # manifest dokládá M1 artefakt
        "verdict": None,  # M2 STOP NENÍ ve strojovém lifecycle artefaktu → not_instrumented
        "verdict_state": "not_instrumented",
        "deployment": "not_serving",
        "serving_approved": bool(proj.get("serving_approved")),
        "model_id": None,
        "contract_version": None,
        "source": _source("artifact", "MODEL-B-M1-BASELINE-MANIFEST.json", proj.get("run_date"), True),
        "manifest": proj,  # jen allowlist pole
    }


def _card_model_c() -> dict:
    ok3, proj3, r3 = _verify_manifest("model_c_m3")
    okv2, projv2, rv2 = _verify_manifest("model_c_m3_v2")
    okfr, projfr, rfr = _verify_manifest("model_c_m3_v2_frozen")
    if not ok3:
        return {
            "model_key": "C", "gate": None, "verdict": None, "deployment": None,
            "serving_approved": None, "model_id": None, "contract_version": None,
            "source": _source("not_instrumented", "MODEL-C-M3-CROSS-COHORT-MANIFEST.json", None, False),
            "note": f"manifest_unverified:{r3}",
        }
    # M3-v2 NESMÍ přepsat M3 NO-GO; jen doplní „development hypothesis frozen".
    dev_frozen = bool(
        okv2 and okfr
        and projv2.get("m3_verdict_changed") is False
        and projfr.get("m3_verdict_changed") is False
    )
    return {
        "model_key": "C",
        "gate": "M3",
        "verdict": "NO-GO",  # zdroj = hash-ověřený cross-cohort manifest (spec §4.3)
        "deployment": "not_serving",
        "serving_approved": bool(proj3.get("serving_approved")),
        "model_id": None,
        "contract_version": None,
        "development_hypothesis_frozen": dev_frozen,
        "m3_verdict_changed": False,  # z M3-v2 (nepřepisuje NO-GO)
        "source": _source("mixed" if okv2 else "artifact", "MODEL-C-M3-CROSS-COHORT-MANIFEST.json", proj3.get("run_date"), True),
        "manifest": proj3,
        "m3_v2": projv2 if okv2 else {"unverified": rv2},
    }


async def get_models(db: AsyncSession) -> dict:
    """3 pevné karty A|B|C (spec §4.3). A z runtime, B/C z hash-ověřených
    manifestů. Neověřený manifest → not_instrumented (NE fallback na MD)."""
    now = _utcnow()
    try:
        cards = [await _card_model_a(db), _card_model_b(), _card_model_c()]
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_MIXED, freshness=FRESH_UNKNOWN, as_of=now)
    any_unverified = any((c.get("source") or {}).get("kind") == "not_instrumented" for c in cards)
    state = STATE_DEGRADED if any_unverified else STATE_OK
    return build_envelope({"models": cards}, state=state, source_kind=SOURCE_MIXED, freshness=FRESH_FRESH, as_of=now)


async def _consent_breakdown(db: AsyncSession):
    """(consents[], conflict). Purpose × aktivní uživatelé; unknown pro chybějící
    current state. Duplicita (user_id,purpose) → conflict (ne dvojí započtení)."""
    from models.consent_purpose import CONSENT_PURPOSES
    from models.user_consent import UserConsent

    active_ids = set(
        (await db.execute(select(User.id).where(User.is_active.is_(True)))).scalars().all()
    )
    n_active = len(active_ids)

    dup = (await db.execute(
        select(UserConsent.user_id, UserConsent.purpose)
        .where(UserConsent.user_id.in_(active_ids) if active_ids else False)
        .group_by(UserConsent.user_id, UserConsent.purpose)
        .having(func.count() > 1)
    )).all()
    conflict = len(dup) > 0

    rows = (
        (await db.execute(
            select(
                UserConsent.user_id, UserConsent.purpose,
                UserConsent.granted_at, UserConsent.revoked_at,
            ).where(UserConsent.user_id.in_(active_ids))
        )).all()
        if active_ids else []
    )
    by_purpose: dict = defaultdict(dict)  # purpose -> {user_id: state}
    for uid, purpose, granted_at, revoked_at in rows:
        if revoked_at is not None:
            st = "revoked"
        elif granted_at is not None:
            st = "granted"
        else:
            st = "unknown"
        by_purpose[purpose][uid] = st

    out = []
    for purpose in CONSENT_PURPOSES:
        states = by_purpose.get(purpose, {})
        granted = sum(1 for s in states.values() if s == "granted")
        revoked = sum(1 for s in states.values() if s == "revoked")
        unknown = max(0, n_active - len(states))
        out.append({"purpose": purpose, "granted": granted, "revoked": revoked, "unknown": unknown})
    return out, conflict


async def _aktivni_ids(db: AsyncSession) -> list[int] | None:
    """ID aktivních účtů — ⭐ jen jako vstup pro počítání, ⛔ nikdy ven.

    ⛔ Chyba ⇒ ``None`` = ❔ *nevíme*, ⛔ ne prázdný seznam (ten by se
    v `_reconsent_stav` choval jako „nikdo nečeká" = ⛔ tichá zelená).
    """
    try:
        async with _probe(db):
            return list(
                (await db.execute(
                    select(User.id).where(User.is_active.is_(True))
                )).scalars().all()
            )
    except Exception:  # noqa: BLE001
        return None


async def _reconsent_stav(db: AsyncSession, active_ids: list[int] | None) -> dict:
    """⚖️ OBNOVENÍ SOUHLASU (#95) — kdo se po bumpu verze ⛔ ještě nepotvrdil.

    ⭐⭐ **INERTNÍ, DOKUD LHŮTU NĚKDO NESTANOVÍ.** ``settings.reconsent_lhuta_dnu``
    je ve výchozím stavu ``None`` ⇒ ``po_lhute`` vrací ❔ ``None``, ⛔ ne 0.
    ⛔ *Nevím ⛔ není nula.* Poplach se rozsvítí ⛔ teprve tehdy, když člověk
    (právnička / majitel) to číslo doplní — ⛔ kód si ho ⛔ nevymyslí.

    ⭐ POZITIVNÍ DETEKCE NADVAKRÁT:
    1. ⭐ Počítají se ⛔ **jen účely, které mají text** — ⛔ u účelu bez textu
       se nikdo nikdy nezeptal, ⇒ ⛔ nemá smysl hlásit, že se nepotvrdil.
       🪤 Jinak by `report_sharing` po prvním seedu vyrobil falešný poplach
       na všechny uživatele najednou.
    2. ⭐ Zelená (`ceka == 0`) platí ⛔ jen když se to **opravdu spočítalo**.
       Jakákoli chyba ⇒ ❔ ``None`` napříč, ⛔ ne uklidňující nuly.

    ⛔ Ven jdou **jen počty** — ⛔ ani jeden identifikátor osoby.
    """
    lhuta = settings.reconsent_lhuta_dnu
    # ⚖️ 19. 9. 2026 — ⭐ PŘEPÍNAČ MUSÍ BÝT VIDĚT.
    #
    # 🔴 Nález: `reconsent_zastavit_po_lhute` se objevoval ⛔ **v žádném
    # výstupu** — ani v `/api/health/ops`, ani v dohledu. ⇒ Po přepnutí se
    # ⛔ nedalo poznat, jestli platí; poznalo by se to teprve tím, že někomu
    # něco přestalo fungovat.
    #
    # ⚠️ A je to přepínač s **právním účinkem** (zastaví zpracování).
    # ⭐⭐ *Přepínač, jehož stav se nedá přečíst, je přepínač, na který se
    # dřív nebo později zapomene — a pak se hádá, jestli je zapnutý.*
    #
    # 🪶 Táž třída chyby jako `ALERTING_ENABLED=true` vs. `alerting: armed`
    # (viz deploy příručka): **nastavení ⛔ NENÍ důkaz o chování.**
    #
    # ⛔ Jde ven ⭐ jen `true`/`false` — ⛔ žádná jiná část konfigurace.
    zastavuje = bool(settings.reconsent_zastavit_po_lhute)
    prazdno = {
        "lhuta_dnu": lhuta,
        "zastavuje_po_lhute": zastavuje,
        "ceka": None,
        "po_lhute": None,
        "nejdele_ceka_dnu": None,
    }
    if active_ids is None:
        # ❔ Seznam účtů se nepodařilo zjistit ⇒ ⛔ NEZELENAT. `None` napříč.
        # 🪤 `if not active_ids` by sem spolklo i tenhle případ a vrátilo
        # uklidňující nuly — přesně ta chyba, kterou dohled dělat ⛔ nesmí.
        return prazdno
    if not active_ids:
        # ⭐ Žádný aktivní účet = ⛔ opravdu nikdo nečeká (⛔ ne „nevíme").
        return {
            "lhuta_dnu": lhuta,
            "zastavuje_po_lhute": zastavuje,
            "ceka": 0,
            "po_lhute": 0 if lhuta is not None else None,
            "nejdele_ceka_dnu": None,
        }
    try:
        from models.consent_version import ConsentVersion
        from models.user_consent import UserConsent
        from services.consent_katalog import ucely_s_textem

        s_textem = ucely_s_textem()
        if not s_textem:
            return prazdno

        # Nejvyšší AKTIVNÍ verze per účel + KDY vznikla (= odkdy běží lhůta).
        async with _probe(db):
            verze_rows = (await db.execute(
                select(
                    ConsentVersion.purpose,
                    ConsentVersion.version,
                    ConsentVersion.created_at,
                ).where(ConsentVersion.is_active.is_(True))
            )).all()
        aktivni: dict[str, tuple[int, Any]] = {}
        for purpose, verze, vznikla in verze_rows:
            if purpose not in s_textem:
                continue  # ⭐ účel bez textu se ⛔ nepočítá (viz docstring)
            stavajici = aktivni.get(purpose)
            if stavajici is None or verze > stavajici[0]:
                aktivni[purpose] = (int(verze), vznikla)
        if not aktivni:
            return {
                "lhuta_dnu": lhuta,
                "zastavuje_po_lhute": zastavuje,
                "ceka": 0,
                "po_lhute": 0 if lhuta is not None else None,
                "nejdele_ceka_dnu": None,
            }

        async with _probe(db):
            rows = (await db.execute(
                select(
                    UserConsent.user_id,
                    UserConsent.purpose,
                    UserConsent.status,
                    UserConsent.consent_version,
                ).where(UserConsent.user_id.in_(active_ids))
            )).all()

        now = _utcnow()
        ceka_uzivatele: set[int] = set()
        po_lhute_uzivatele: set[int] = set()
        nejdele: int | None = None
        for uid, purpose, status, granted_v in rows:
            if status != "granted":
                continue
            zaznam = aktivni.get(purpose)
            if zaznam is None:
                continue
            aktivni_v, vznikla = zaznam
            if granted_v is not None and granted_v >= aktivni_v:
                continue  # ⭐ potvrzeno na aktuální znění
            ceka_uzivatele.add(uid)
            if vznikla is None:
                continue
            vznikla_utc = vznikla if vznikla.tzinfo else vznikla.replace(tzinfo=timezone.utc)
            dnu = int((now - vznikla_utc).total_seconds() // 86400)
            nejdele = dnu if nejdele is None else max(nejdele, dnu)
            if lhuta is not None and dnu > lhuta:
                po_lhute_uzivatele.add(uid)

        return {
            "lhuta_dnu": lhuta,
            "zastavuje_po_lhute": zastavuje,
            "ceka": len(ceka_uzivatele),
            # ❔ Bez stanovené lhůty ⛔ NELZE říct, kdo je „po lhůtě".
            "po_lhute": len(po_lhute_uzivatele) if lhuta is not None else None,
            "nejdele_ceka_dnu": nejdele,
        }
    except Exception:  # noqa: BLE001 — ❔ nevíme ⇒ ⛔ nezelenat
        return prazdno


async def _sber_bez_souhlasu(db: AsyncSession, active_ids: list[int] | None) -> dict:
    """⚖️🔴 Kolik AKTIVNÍCH účtů sbírá bez doloženého souhlasu.

    ⭐ Samotný výpočet dělá ``services/reconsent_potreba`` — ⛔ tady je jen
    obal, který ⭐ **nesmí shodit celou kartu**: kdyby `/accounts-consents`
    spadlo kvůli tomuhle číslu, zmizel by z dohledu i stav znění souhlasů
    a historie účtů. ⇒ ❔ Chyba ⇒ ``None`` napříč, ⛔ ne výjimka a ⛔ ne nula.
    """
    try:
        from services.reconsent_potreba import prehled_pro_dohled

        return await prehled_pro_dohled(db, active_ids)
    except Exception:  # noqa: BLE001 — ❔ nevíme ⇒ ⛔ nezelenat
        return {
            "sbira_bez_souhlasu": None,
            "odvolano": None,
            "chybi": None,
            "nevime": None,
        }


def _consent_texty_stav(locale: str = "cs") -> dict:
    """⚖️ Stav katalogu textů souhlasu pro dohled — ⭐ POZITIVNÍ DETEKCE.

    🔴 Nález 17. 9. 2026: ``report_sharing`` je účel bez textu. ⛔ Dnes to
    není vidět **nikde** — ani v appce, ani v dohledu; ⇒ jediná stopa je
    červený test, který nikdo nemusí pustit.

    ⭐ Tvar je schválně plochý a **bez identifikátorů** (jména účelů, počty):
    ``{"uplny": bool, "s_textem": [...], "bez_textu": [{purpose, duvod}]}``.
    ⛔ `uplny=True` znamená *„KAŽDÝ účel z `ConsentPurpose` má prokazatelně
    text"* — ⛔ ne „soubor existuje".

    ⚠️ Fail-safe: kdyby modul katalogu spadl, vrátí se ❔ ``uplny=None``
    (= *nevíme*), ⛔ **ne** ``True``. ⭐ Dohled ⛔ nesmí lhát zeleně.
    """
    try:
        from services.consent_katalog import ucely_bez_textu, ucely_s_textem

        bez = ucely_bez_textu(locale)
        return {
            "uplny": not bez,
            "s_textem": sorted(ucely_s_textem(locale)),
            "bez_textu": bez,
            "locale": locale,
        }
    except Exception:  # noqa: BLE001 — ❔ nevíme ⇒ ⛔ nezelenat
        return {"uplny": None, "s_textem": None, "bez_textu": None, "locale": locale}


async def get_accounts_consents(db: AsyncSession) -> dict:
    """Accounts (system counts, nesuppressují se) + consent breakdown
    + enforcement z runtime config.

    ⭐ 2026-09-18: do dneška se breakdown pod k≥5 vůbec nevracel. Teď se vrací
    vždy — jsou to POČTY LIDÍ na účel, ⛔ bez identifikátoru a ⛔ bez zdravotní
    hodnoty — a `data.anonymization` říká, jak velká ta kohorta je.
    ⛔ Vypínač (návrat prahu): `AGGREGATE_K_SUPPRESSION`."""
    now = _utcnow()
    total, active, admin = await _accounts_counts(db)
    accounts = {
        "total": total,
        "active": active,
        "inactive": (total - active) if (total is not None and active is not None) else None,
        "admin": admin,
    }
    enforcement = "enabled" if settings.consent_enforced else "disabled"

    if active is None:
        data = {
            "accounts": accounts,
            "consents": None,
            "consent_enforcement": "unknown",
            "consent_texty": _consent_texty_stav(),
        }
        return build_envelope(data, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)

    # ⭐ 2026-09-18: brána už není `active < K_THRESHOLD`, ale `suppress_aggregate`
    # (dnes vypnutá — viz rozhodnutí u `K_THRESHOLD`). Větev se ⛔ NERUŠÍ:
    # kdyby se práh vracel, musí být kam se vrátit, a testy na ni zůstávají.
    if suppress_aggregate(active):
        # k=5 suppression (spec §8): kohorta pod práh → žádný per-purpose count.
        data = {
            "accounts": accounts,
            "consents": None,
            "consent_enforcement": enforcement,
            "suppressed": True,
            "reason": "cohort_below_k",
            "k_threshold": K_THRESHOLD,
            # ⚖️ Stav katalogu textů ⛔ NENÍ kohortní údaj (jsou to jména
            # účelů, ⛔ ne lidí) ⇒ ⭐ jde ven i pod prahem. Jinak by se
            # právní nedodělek schoval za ochranu soukromí.
            "consent_texty": _consent_texty_stav(),
            # ⛔⛔ `sber_bez_souhlasu` tu ZÁMĚRNĚ ⛔ NENÍ: ⭐ to UŽ je počet
            # LIDÍ, takže pod prahem ven nesmí. ⚠️ A ⛔ nesmí z toho vzniknout
            # ani tichá nula — klíč proto ⛔ **chybí úplně**, což dohled
            # vykreslí jako ❔ „nevíme" a poplach z něj ⛔ nevyhlásí ani
            # nezruší (⛔ žádná falešná zpráva o zotavení).
            # 🪤 Přesně tahle past umlčela `ingest_pipeline` až do 18. 9.:
            # karta byla `suppressed` ⇒ poplach ⛔ NEMOHL vzniknout NIKDY.
            # ⇒ Kdyby se práh vracel, ⭐ tohle číslo potřebuje vlastní cestu
            # ven (např. jen `bool` „je jich víc než nula"), ⛔ ne mlčení.
        }
        return build_envelope(data, state=STATE_SUPPRESSED, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)

    # ⛔ Souhlasy jsou POČTY LIDÍ na účel (udělené / odvolané / nevíme) — ⛔ ani
    # jeden identifikátor, ⛔ ani jedna zdravotní hodnota. Při kohortě 1 je
    # „udělené 1" přesně to, co si o sobě majitel může přečíst v appce; ⭐ proto
    # to ⛔ není únik, ale provozní kontrola, že enforcement souhlasů funguje.
    consents, conflict = await _consent_breakdown(db)
    # ⭐ JEDNO čtení seznamu účtů pro obě čísla níž (⛔ ne dvě).
    aktivni = await _aktivni_ids(db)
    data = {
        "accounts": accounts,
        "consents": consents,
        "consent_enforcement": enforcement,
        "anonymization": anonymization_meta(active),
        # ⚖️🔴 18. 9. 2026 — ❔ HLASITÝ STAV „účel bez textu".
        # ⭐ Dohled je jediné místo, kde je tenhle nedodělek **vidět**, aniž
        # by se musel někdo dívat do logu serveru. ⛔ Jména účelů, ⛔ ne lidí
        # ⇒ projde to i sítem `_assert_aggregate_anonymous` v dohledu.
        "consent_texty": _consent_texty_stav(),
        # ⚖️ #95 — kdo se po bumpu verze textu ještě nepotvrdil.
        # ⭐ INERTNÍ, dokud `RECONSENT_LHUTA_DNU` nestanoví člověk.
        "reconsent": await _reconsent_stav(db, aktivni),
        # ⚖️🔴 22. 9. 2026 — ⭐ KOLIK ÚČTŮ SBÍRÁ BEZ DOLOŽENÉHO SOUHLASU.
        #
        # 🔴 Do dneška to ⛔ **nebylo vidět nikde**: fail-open v
        # `utils/consent_pro_ulohy` psal `consent.task_missing_consent` do
        # logu serveru a ⭐ `task_missing_consent` mělo v celém
        # `admin-dashboard/` ⛔ **nula výskytů**.
        # ⭐⭐ *Potvrzenka bez čtenáře není potvrzenka* — táž věta, jakou
        # 17. 9. dostal úklid dat.
        #
        # ⛔ Je to jiné číslo než `reconsent` o řádek výš, ⛔ nesměšovat:
        #   `reconsent.ceka`  → ⭐ má souhlas, ⛔ jen na STARŠÍM znění
        #   `sber_bez_souhlasu` → ⛔ **nemá ho vůbec**, a přesto se sbírá
        "sber_bez_souhlasu": await _sber_bez_souhlasu(db, aktivni),
    }
    state = STATE_CONFLICT if conflict else STATE_OK
    return build_envelope(data, state=state, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


async def get_study_summary(db: AsyncSession) -> dict:
    """Provozní agregát STUDIJNÍCH účtů (``users.created_via='study_invite'``) pro
    dashboard sekci „Studie". Kontrakt: docs/admin/KONTRAKT-POZADAVEK-STUDIE-SUMMARY.

    Vrací JEN agregáty:
      - ``accounts`` = {total, active, inactive, active_last_7d};
      - ``registrations_series`` = denní body {as_of(date), registered_count,
        cumulative_count} JEN pro dny s registrací, vzestupně, max 200.
    Invarianty: ``active+inactive==total`` (z definice), poslední
    ``cumulative_count==total``. ``active_last_7d=null`` (zatím žádná schválená
    definice aktivity — NEfabrikovat z loginů/ingestu). ŽÁDNÉ identifikátory osob
    (user/invite ID, e-mail, username, note, kód/hash), žádná zdravotní data,
    žádný per-user seznam. k=5 se zde NEuplatňuje (provozní metadata uzavřené
    studie — rozhodnutí majitele). Čistě read-only (jen SELECT)."""
    now = _utcnow()
    try:
        rows = (
            await db.execute(
                select(User.created_at, User.is_active)
                .where(User.created_via == "study_invite")
                .limit(200000)
            )
        ).all()
    except Exception:
        return build_envelope(
            None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME,
            freshness=FRESH_UNKNOWN, as_of=now,
        )

    total = len(rows)
    active = sum(1 for (_ca, ia) in rows if ia)
    accounts = {
        "total": total,
        "active": active,
        "inactive": total - active,          # invariant: active+inactive==total
        "active_last_7d": None,              # zatím bez schválené definice aktivity
    }

    # Denní řada: seskup podle UTC data created_at; JEN dny s registrací; kumulativně.
    # created_at je NOT NULL (TimestampMixin) → součet přes dny == total →
    # poslední cumulative == total (invariant držen).
    per_day: dict = defaultdict(int)
    for (ca, _ia) in rows:
        if ca is None:
            continue
        d = (ca if ca.tzinfo else ca.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).date()
        per_day[d] += 1
    registrations_series = []
    cumulative = 0
    for d in sorted(per_day.keys()):
        cumulative += per_day[d]
        registrations_series.append({
            "as_of": d.isoformat(),          # date-only YYYY-MM-DD (dle kontraktu)
            "registered_count": per_day[d],
            "cumulative_count": cumulative,
        })
    # Strop 200 bodů: ponech POSLEDNÍCH 200 (kumulativa v nich už zahrnuje dřívější
    # → poslední cumulative == total zůstává; řada dál vzestupná).
    if len(registrations_series) > 200:
        registrations_series = registrations_series[-200:]

    data = {"accounts": accounts, "registrations_series": registrations_series}
    return build_envelope(
        data, state=STATE_OK, source_kind=SOURCE_RUNTIME,
        freshness=FRESH_FRESH, as_of=now,
    )


# ═══════════════════════════════════════════════════════════════════════
# FÁZE F4 — historické / trend endpointy (časové řady pro grafy).
# Read-only, stejný obal + fail-closed. Max ~180 bodů/řada.
# ⭐ 2026-09-18: „+ k=5" tu už neplatí — viz rozhodnutí u `K_THRESHOLD`.
# ═══════════════════════════════════════════════════════════════════════

# Kontrakt DASHBOARD-HISTORIE-60-90D (2026-07): delší okna pro 30d trend deltu
# (60d = aktuálních 30 + předchozích 30) a dlouhodobé grafy (90d). Jen víc dní —
# stejná per-den/per-řez agregace i strop bodů (90 ≤ _MAX_SERIES_POINTS).
_HISTORY_WINDOW_MAP = {
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "60d": timedelta(days=60),
    "90d": timedelta(days=90),
}
_MAX_SERIES_POINTS = 180  # strop bodů na řadu (spec §rate/objem) — 90d/den = 90 OK

# Kanonická rapid-change definice (kontrakt Model A rapid-breakdown §1). Rapid =
# |slope CGM| ≥ 0.10 mmol/L/min — TÝŽ práh jako Model A shadow / A-v2 ablace
# (scripts/model_a_v2_wearable_ablation.RAPID_SLOPE_MMOL_PER_MIN). Dashboard flag
# NEPOČÍTÁ; tagne ho shadow pipeline (FÁZE 2: sloupec is_rapid_change +
# výpočet v run_shadow_cycle). Verzuj při jakékoli změně prahu/okna.
_RAPID_DEFINITION_VERSION = "model-a-rapid-change-v1"


def _rapid_block_not_instrumented() -> dict:
    """Rapid řez, dokud shadow pipeline netaguje kanonický rapid flag (FÁZE 2).
    Kontrakt: rapid instrumentace nedostupná → ``not_instrumented`` (NIKDY nuly),
    jen ``state`` + ``definition_version``."""
    return {
        "state": STATE_NOT_INSTRUMENTED,
        "definition_version": _RAPID_DEFINITION_VERSION,
    }


def _rapid_block(rows) -> dict:
    """Rapid řez dashboard agregátu (kontrakt §1). Rows mají atribut
    ``is_rapid_change`` (FÁZE 2 tag). VŠECHNY NULL → pipeline netaguje →
    ``not_instrumented``. Jinak DISTRIBUCE přes uživatele NAD rapid řádky
    (``is_rapid_change is True``). Shodná
    metodika jako overall (``_shadow_distribution``); liší se jen rapid filtrem."""
    tagged = [r for r in rows if getattr(r, "is_rapid_change", None) is not None]
    if not tagged:
        return _rapid_block_not_instrumented()
    rapid_rows = [r for r in tagged if r.is_rapid_change is True]
    dist = _shadow_distribution(rapid_rows)
    dist["definition_version"] = _RAPID_DEFINITION_VERSION
    return dist


def _shadow_distribution(rows) -> dict:
    """Per-user DISTRIBUCE shadow metrik z řádků jednoho řezu (den / okno).
    Shodná eligibility/pairing/MAE jako snapshot i rapid řez (kontrakt §1.overall).
    Latence = p50 (medián) + p95 přes VŠECHNY eligible latence řezu.

    ⭐ 2026-09-18: k-anon brána (``< K`` → ``suppressed``) je vypnutá — viz
    rozhodnutí u ``K_THRESHOLD``. Ven jde pořád JEN distribuce (medián, IQR,
    p50/p95, počty), ⛔ nikdy per-user řádek a ⛔ nikdy `user_id`. Co ta
    distribuce při jednom uživateli doopravdy je, říká ``anonymization``.

    ⚠️ PRÁZDNÝ ŘEZ (0 uživatelů) ⛔ NENÍ ``ok`` se samými ``None`` — to by byla
    přesně ta „lež zeleně", kterou projekt opravoval 7. 9. Je to
    ``not_instrumented`` + ``reason=no_rows_in_window``: v tomhle okně se
    ⛔ nic nenaměřilo, takže se o výkonu ⛔ netvrdí vůbec nic."""
    by_user: dict = defaultdict(list)
    for r in rows:
        by_user[r.user_id].append(r)
    active_users = len(by_user)
    if suppress_aggregate(active_users):
        return {"state": STATE_SUPPRESSED, "reason": "cohort_below_k"}
    if active_users == 0:
        return {
            "state": STATE_NOT_INSTRUMENTED,
            "reason": "no_rows_in_window",
            "anonymization": anonymization_meta(0),
        }

    from services.model_shadow import is_eligible_shadow_attempt

    paired_total = 0
    maes: list = []
    covs: list = []
    for _uid, urows in by_user.items():
        m = _shadow_metrics(urows)
        paired_total += m["paired_count"]
        if m["mae_mmol"] is not None:
            maes.append(m["mae_mmol"])
        if m["interval_coverage_pct"] is not None:
            covs.append(m["interval_coverage_pct"])
    lat = [
        r.latency_ms for r in rows
        if r.latency_ms is not None
        and is_eligible_shadow_attempt(status=r.status, reason=r.reason)
    ]
    maes.sort()
    covs.sort()
    p95 = _p95_ceil(lat)
    return {
        "state": STATE_OK,
        "anonymization": anonymization_meta(active_users),
        "active_users": active_users,
        "paired_count": paired_total,
        "mae_mmol": {
            "median": _quantile(maes, 0.5),
            "iqr": [_quantile(maes, 0.25), _quantile(maes, 0.75)],
            "n_users": len(maes),
        },
        "interval_coverage_pct": {
            "median": _quantile(covs, 0.5),
            "iqr": [_quantile(covs, 0.25), _quantile(covs, 0.75)],
            "n_users": len(covs),
        },
        "latency_ms": {
            "p50": _quantile(sorted(lat), 0.5) if lat else None,
            "p95": round(p95, 3) if p95 is not None else None,
            "n": len(lat),
        },
    }


def _shadow_metrics(rows) -> dict:
    """Numerické shadow metriky ze seznamu řádků. `eligible` přes KANONICKOU
    services.model_shadow.is_eligible_shadow_attempt (žádná druhá definice).
    Sdílí get_model_a_shadow (snapshot) i get_history_model_a_shadow (per-den)."""
    from services.model_shadow import is_eligible_shadow_attempt

    attempt_count = len(rows)
    eligible = [r for r in rows if is_eligible_shadow_attempt(status=r.status, reason=r.reason)]
    eligible_count = len(eligible)
    ok_count = sum(1 for r in rows if r.status == "ok")
    unavailable_count = sum(1 for r in rows if r.status == "unavailable")
    eligible_ok = sum(1 for r in eligible if r.status == "ok")
    availability_pct = round(100.0 * eligible_ok / eligible_count, 3) if eligible_count else None

    paired = [
        r for r in rows
        if r.status == "ok" and r.predicted_value is not None and r.actual_cgm is not None
    ]
    paired_count = len(paired)
    mae = round(sum(abs(r.predicted_value - r.actual_cgm) for r in paired) / paired_count, 4) if paired_count else None

    cov_rows = [
        r for r in paired
        if r.interval_low is not None and r.interval_high is not None and r.interval_low <= r.interval_high
    ]
    cov_hits = sum(1 for r in cov_rows if r.interval_low <= r.actual_cgm <= r.interval_high)
    interval_coverage_pct = round(100.0 * cov_hits / len(cov_rows), 3) if cov_rows else None

    p95 = _p95_ceil([r.latency_ms for r in eligible if r.latency_ms is not None])

    return {
        "attempt_count": attempt_count,
        "eligible_attempt_count": eligible_count,
        "ok_count": ok_count,
        "unavailable_count": unavailable_count,
        "availability_pct": availability_pct,
        "paired_count": paired_count,
        "mae_mmol": mae,
        "interval_coverage_pct": interval_coverage_pct,
        "p95_latency_ms": round(p95, 3) if p95 is not None else None,
        "coverage_eligible_count": len(cov_rows),
    }


async def get_history_model_a_shadow(db: AsyncSession, window: str, bucket: str = "day") -> dict:
    """Denní časová řada shadow metrik (spec §history 1). Zdroj:
    model_a_shadow_predictions, agregace po dni (decision_at). Den bez dat = VYNECH
    (ne 0). eligible přes kanonickou funkci (přes _shadow_metrics)."""
    now = _utcnow()
    delta = _HISTORY_WINDOW_MAP.get(window)
    if delta is None or bucket != "day":
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)
    since = now - delta

    try:
        from services.model_shadow_service import shadow_user_id
        from models.model_shadow_prediction import ModelAShadowPrediction as P

        uid = shadow_user_id()  # ⭐ VV-S3: None ⇒ IS NULL ⇒ žádné řádky
        rows = (await db.execute(
            select(
                P.status, P.reason, P.predicted_value, P.actual_cgm,
                P.interval_low, P.interval_high, P.latency_ms, P.decision_at,
            )
            .where(P.user_id == uid, P.decision_at >= since)
            .limit(100000)
        )).all()
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    by_day: dict = defaultdict(list)
    for r in rows:
        d = r.decision_at
        if d is None:
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        by_day[d.astimezone(timezone.utc).date()].append(r)

    series = []
    for day in sorted(by_day.keys())[:_MAX_SERIES_POINTS]:
        m = _shadow_metrics(by_day[day])
        series.append({
            "as_of": _iso(datetime(day.year, day.month, day.day, tzinfo=timezone.utc)),
            "attempt_count": m["attempt_count"],
            "eligible_attempt_count": m["eligible_attempt_count"],
            "paired_count": m["paired_count"],
            "availability_pct": m["availability_pct"],
            "mae_mmol": m["mae_mmol"],
            "interval_coverage_pct": m["interval_coverage_pct"],
            "p95_latency_ms": m["p95_latency_ms"],
        })

    data = {"window": window, "bucket": bucket, "scope": "single_user_shadow", "series": series}
    return build_envelope(data, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


async def get_history_ingest(db: AsyncSession, window: str) -> dict:
    """Per-source denní flow (spec §history 2). Rekonstrukce z raw ingest tabulek:
    počet + poslední čas za den; den BEZ dat = vynechán → mezera v grafu = výpadek.
    POZN.: skutečná spojitá freshness-historie (age v každém okamžiku minulosti)
    se neloguje; tohle je per-den rekonstrukce. Pro jemnější freshness by šel
    přidat snapshot-logging (viz zadání)."""
    now = _utcnow()
    delta = _HISTORY_WINDOW_MAP.get(window)
    if delta is None:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)
    since = now - delta

    from models.glucose_reading import GlucoseReading
    from models.garmin_realtime_reading import GarminRealtimeReading
    from models.oura_daily_sleep import OuraDailySleep
    from models.health_connect_daily import HealthConnectDaily

    async def _grouped(col, extra_filter=None):
        day = func.date_trunc("day", col)
        stmt = select(day, func.count(), func.max(col)).where(col >= since)
        if extra_filter is not None:
            stmt = stmt.where(extra_filter)
        stmt = stmt.group_by(day).order_by(day)
        return (await db.execute(stmt)).all()

    def _points(groups):
        pts = []
        for d, cnt, last in groups[:_MAX_SERIES_POINTS]:
            if d is None:
                continue
            age = None
            if last is not None:
                last_utc = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
                d_utc = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
                ref = min(d_utc + timedelta(days=1), now)  # konec dne, ne z budoucna
                age = round((ref - last_utc).total_seconds(), 1)
            pts.append({
                "as_of": _iso(d),
                "reading_count": int(cnt or 0),
                "last_ingest_at": _iso(last),
                "age_seconds": age,
                "state": STATE_OK,       # grupujeme jen dny S daty (výpadek = mezera)
                "freshness": FRESH_FRESH,
            })
        return pts

    registry = [
        ("dexcom", "realtime", lambda: _grouped(GlucoseReading.timestamp, GlucoseReading.source.in_(_CGM_DEXCOM_SOURCES))),
        ("libre", "realtime", lambda: _grouped(GlucoseReading.timestamp, GlucoseReading.source.in_(_CGM_LIBRE_SOURCES))),
        ("garmin", "realtime", lambda: _grouped(GarminRealtimeReading.timestamp)),
        ("oura", "daily", lambda: _grouped(OuraDailySleep.created_at)),
        ("health_connect", "daily", lambda: _grouped(HealthConnectDaily.created_at)),
        ("syai", "realtime", lambda: _grouped(GlucoseReading.timestamp, GlucoseReading.source.in_(_CGM_SYAI_SOURCES))),
    ]
    series = []
    for key, kind, q in registry:
        try:
            series.append({"source_key": key, "kind": kind, "points": _points(await q())})
        except Exception:
            # výpadek zdroje → points=null + unknown, NIKDY falešná 0/OK
            series.append({"source_key": key, "kind": kind, "points": None, "state": STATE_UNKNOWN})
    return build_envelope({"window": window, "series": series}, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


async def get_history_accounts(db: AsyncSession, window: str) -> dict:
    """Růst účtů/consentů v čase (spec §history 3). ⭐ 2026-09-18: k=5
    suppression je vypnutá (viz `K_THRESHOLD`) — řada jsou počty účtů/souhlasů
    v čase, ⛔ bez identifikátorů. Rekonstrukce z users.created_at a
    user_consents.granted_at/revoked_at (historický `active` je aproximace
    z aktuálního is_active × created_at — deaktivace nemá časový log)."""
    now = _utcnow()
    delta = _HISTORY_WINDOW_MAP.get(window)
    if delta is None:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    total, active, admin = await _accounts_counts(db)
    if active is None:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)
    # ⭐ 2026-09-18: brána přes `suppress_aggregate` (dnes vypnutá). Řada je
    # čistě RŮST POČTŮ v čase (účty, souhlasy) — ⛔ žádný identifikátor,
    # ⛔ žádná zdravotní hodnota, ⛔ žádný per-user bod.
    if suppress_aggregate(active):
        # k=5 suppression (spec §8) — stejně jako /accounts-consents.
        data = {"series": None, "suppressed": True, "reason": "cohort_below_k", "k_threshold": K_THRESHOLD}
        return build_envelope(data, state=STATE_SUPPRESSED, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)

    from models.user_consent import UserConsent

    try:
        users = (await db.execute(
            select(User.created_at, User.is_active, User.is_admin).limit(200000)
        )).all()
        consents = (await db.execute(
            select(UserConsent.granted_at, UserConsent.revoked_at).limit(500000)
        )).all()
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    # denní buckety since→now (strop bodů)
    start_day = (now - delta).date()
    end_day = now.date()
    series = []
    day = start_day
    while day <= end_day and len(series) < _MAX_SERIES_POINTS:
        day_end = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1)
        ref = min(day_end, now)
        t = sum(1 for (ca, _ia, _ad) in users if ca is not None and ca <= ref)
        a = sum(1 for (ca, ia, _ad) in users if ia and ca is not None and ca <= ref)
        ad = sum(1 for (ca, _ia, iad) in users if iad and ca is not None and ca <= ref)
        cg = sum(
            1 for (g, r) in consents
            if g is not None and g <= ref and (r is None or r > ref)
        )
        series.append({
            "as_of": _iso(ref),
            "total": t,
            "active": a,
            "admin": ad,
            "consents_granted": cg,
        })
        day = day + timedelta(days=1)

    return build_envelope({"window": window, "series": series}, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


# ═══════════════════════════════════════════════════════════════════════
# DOHLED — AGREGAČNÍ endpointy (multi-user). Zdraví PLATFORMY, ne jednotlivce.
# Každá per-user metrika agregovaná přes uživatele. ŽÁDNÝ drill-down na osobu,
# žádná PII.
#
# ⭐ 2026-09-18: „suppressed pod k_threshold" tu už NEPLATÍ (rozhodnutí majitele,
# viz blok u `K_THRESHOLD`). Ochrana zůstává, ⛔ jen v jiné podobě: ven jde
# výhradně DISTRIBUCE bez identifikátorů + `anonymization{}`, ze které obrazovka
# pozná, že „medián napříč uživateli" je při kohortě 1 hodnota jednoho člověka.
# ═══════════════════════════════════════════════════════════════════════

# „Připojený" = aktivní uživatel s daty ze zdroje za posledních N dní.
_CONNECTED_LOOKBACK = timedelta(days=90)


def _quantile(sorted_vals, q: float):
    """Lineárně interpolovaný kvantil ze SETŘÍDĚNÉHO seznamu. None když prázdné."""
    if not sorted_vals:
        return None
    n = len(sorted_vals)
    if n == 1:
        return round(float(sorted_vals[0]), 4)
    pos = q * (n - 1)
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 4)


#: ⭐ B-8: hodnoty ``device_monitor_heartbeats.cgm_source`` pro zdroje „jen
#: telefon" (telefon posílá ``source`` posledního bodu, tj. ``syai_app``).
_PHONE_ONLY_HEARTBEAT_SOURCES = {"syai": _CGM_SYAI_SOURCES}


async def _phone_only_heartbeat_users(db: AsyncSession, key: str, active_ids, since) -> set:
    """B-8: aktivní uživatelé, jejichž tep telefonu (za ``since``) hlásí zdroj
    ``key`` (jen ``_CGM_PHONE_ONLY_KEYS``). ⛔ Selhání ⇒ prázdná množina (karta
    se chová jako dřív — jmenovatel jen z dat); jen ``user_id``, ⛔ ven nejde."""
    values = _PHONE_ONLY_HEARTBEAT_SOURCES.get(key)
    if not values or not active_ids:
        return set()
    try:
        from models.device_monitor_heartbeat import DeviceMonitorHeartbeat as _HB

        async with _probe(db):
            return set((await db.execute(
                select(_HB.user_id).where(
                    _HB.cgm_source.in_(values),
                    _HB.received_at >= since,
                    _HB.user_id.in_(active_ids),
                ).distinct()
            )).scalars().all())
    except Exception:
        return set()


async def get_ingest_health(db: AsyncSession) -> dict:
    """Per-source AGREGÁT zdraví ingestu napříč uživateli (spec dohled §1).
    Odpovídá „funguje pipeline zdroje pro PLATFORMU", ne „má konkrétní člověk
    čerstvá data". Read-only, žádná PII, žádný drill-down.

    ⭐ 2026-09-18: `connected_users < k` už zdroj NESCHOVÁVÁ (viz `K_THRESHOLD`).
    ⚪ „nikdo ho nemá" (0 připojených podle registru) je `not_configured`,
    ⛔ ne `suppressed` a ⛔ ne `unknown`."""
    now = _utcnow()
    since = now - _CONNECTED_LOOKBACK

    try:
        active_ids = set(
            (await db.execute(select(User.id).where(User.is_active.is_(True)))).scalars().all()
        )
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    from models.glucose_reading import GlucoseReading
    from models.garmin_realtime_reading import GarminRealtimeReading
    from models.oura_daily_sleep import OuraDailySleep
    from models.health_connect_daily import HealthConnectDaily

    async def _per_user_last(model, col, extra_filter=None):
        """(user_id, max_ts) za posledních N dní, jen aktivní uživatelé."""
        if not active_ids:
            return []
        stmt = select(model.user_id, func.max(col)).where(
            col >= since, model.user_id.in_(active_ids)
        )
        if extra_filter is not None:
            stmt = stmt.where(extra_filter)
        stmt = stmt.group_by(model.user_id)
        return (await db.execute(stmt)).all()

    # ⭐ 2026-09-09 (D-04): „připojeno" u wearables = KDO ZDROJ MÁ (token /
    # spárování z registru), ⛔ ne „kdo v okně poslal data". Dřív byl jmenovatel
    # z dat, takže porucha delší než lookback SAMA ZMIZELA (účet vypadl z
    # čitatele i jmenovatele) a ⛔ stav se překlopil do ⚪. Teď: 5 účtů má
    # Ouru a nula čerstvých ⇒ `stale`, ať to trvá jakkoli dlouho.
    # ⚠️ 2026-09-09 tu stálo: „K-anonymita se NEMĚNÍ … »nikdo ho nemá« (0 < k)
    # je proto na TÉHLE kartě pořád `suppressed`". ⭐ 2026-09-18 to už NEPLATÍ —
    # práh je sundaný, takže „nikdo ho nemá" musí kartu ⛔ přestat schovávat
    # a začít ŘÍKAT (⚪ `not_configured`, týž stav jako na platformní sondě).
    # ⛔ Jinak by se z bývalého `suppressed` stalo ❔ `unknown` a celá platforma
    # by zežloutla kvůli zdroji, který nikdo nemá — přesně nález D-03.
    # FAIL-SAFE: selhání registru → `{}` → jmenovatel z dat jako dřív.
    owners: dict = {}
    try:
        from services import wearable_source_registry as _wsr
        # SAVEPOINT per zdroj (viz `_wearable_configured`).
        owners = await _wsr.platform_connected_users(db, list(active_ids),
                                                     isolate=lambda: _probe(db))
    except Exception:
        owners = {}

    # (key, kind, threshold_sec, model, ts_col, extra_filter)
    registry = [
        ("dexcom", "realtime", settings.admin_ingest_fresh_cgm_sec, GlucoseReading, GlucoseReading.timestamp, GlucoseReading.source.in_(_CGM_DEXCOM_SOURCES)),
        ("libre", "realtime", settings.admin_ingest_fresh_cgm_sec, GlucoseReading, GlucoseReading.timestamp, GlucoseReading.source.in_(_CGM_LIBRE_SOURCES)),
        ("garmin", "realtime", settings.admin_ingest_fresh_garmin_sec, GarminRealtimeReading, GarminRealtimeReading.timestamp, None),
        ("oura", "daily", settings.admin_ingest_fresh_daily_sec, OuraDailySleep, OuraDailySleep.created_at, None),
        ("health_connect", "daily", settings.admin_ingest_fresh_daily_sec, HealthConnectDaily, HealthConnectDaily.created_at, None),
        ("syai", "realtime", settings.admin_ingest_fresh_cgm_sec, GlucoseReading, GlucoseReading.timestamp, GlucoseReading.source.in_(_CGM_SYAI_SOURCES)),
    ]

    sources = []
    for key, kind, thresh, model, col, extra in registry:
        try:
            # `_probe` = SAVEPOINT: chyba jednoho zdroje nesmí shodit
            # transakci a s ní i všechny zdroje ZA ním (viz `_probe`).
            async with _probe(db):
                rows = await _per_user_last(model, col, extra)
            configured_users = owners.get(key)
            if configured_users is None and key in _CGM_PHONE_ONLY_KEYS:
                # ⭐ SYAI-1: jen telefon ⇒ „kdo ho má" = kdo poslal data (viz
                # `_CGM_PHONE_ONLY_KEYS`). Dotaz výš prošel ⇒ ⛔ není to selhání.
                configured_users = {uid for uid, _last in rows}
                # ⭐ B-8 (KONTROLA-VLNA-SYAI-R1-SERVER, 28. 10. 2026): „kdo ho
                # má" = i kdo ho hlásí v TEPU telefonu (``cgm_source``).
                # Jen podle dat by telefon, který Syai má, ale už 90 dní nic
                # neposlal, z karty SÁM ZMIZEL (nález D-04) ⇒ teď ``stale``.
                configured_users |= await _phone_only_heartbeat_users(
                    db, key, active_ids, since)
            if configured_users is not None:
                # ⭐ Jmenovatel = kdo zdroj MÁ; čitatel jen z nich (účet, který
                # zdroj odpojil, ale v okně ještě poslal data, se nepočítá).
                rows = [(uid, last) for uid, last in rows if uid in configured_users]
                connected = len(configured_users)
            else:
                connected = len(rows)
            # ⭐ 2026-09-18: brána přes `suppress_aggregate` (dnes vypnutá).
            # ⚠️ TOHLE JE TA KARTA, KVŮLI KTERÉ SE PRÁH SUNDÁVÁ: právě ona byla
            # 1.–4. 9. 2026 celá `suppressed`, takže tři dny bez Oury neměly
            # kudy vyjít ven (`policy.py`, blok „TOK DAT ZE ZDROJŮ").
            # ⛔ Ven jdou i teď JEN agregáty (počty, procenta, medián/p90 stáří
            # v sekundách) — ⛔ žádný `user_id`, ⛔ žádná glykémie.
            if suppress_aggregate(connected):
                sources.append({
                    "source_key": key, "kind": kind, "state": STATE_SUPPRESSED,
                    "reason": "cohort_below_k", "k_threshold": K_THRESHOLD,
                    "connected_users": None,
                })
                continue

            # ⚪ „NIKDO HO NEMÁ" — ⛔ ne porucha, ⛔ ne nula, ⛔ ne ❔.
            # ⚠️ Rozlišuje se podle TOHO, ODKUD je jmenovatel:
            #   * registr odpověděl a je prázdný ⇒ zdroj opravdu nikdo nemá
            #     ⇒ ⚪ `not_configured` (severita 0, ⛔ nebarví platformu);
            #   * registr selhal (`configured_users is None`) a data nepřišla
            #     ⇒ ⛔ NEVÍME, jestli ho někdo má ⇒ ❔ `unknown`.
            # ⛔ Bez tohohle rozdílu by se z bývalého `suppressed` stalo trvalé
            # ❔ — a trvalé ❔ nad něčím, co je v pořádku, je trénink ignorovat ❔.
            if connected == 0:
                if configured_users is not None:
                    sources.append({
                        "source_key": key, "kind": kind,
                        "state": STATE_NOT_CONFIGURED,
                        "connected_users": 0,
                        "pipeline_state": STATE_NOT_CONFIGURED,
                        "anonymization": anonymization_meta(0),
                    })
                else:
                    sources.append({
                        "source_key": key, "kind": kind, "state": STATE_UNKNOWN,
                        "connected_users": None, "pipeline_state": "unknown",
                    })
                continue

            if key == "garmin":
                # ⌚ 2026-09-23 (`GB-CIQ-FRESH`): i tady byl `MAX(timestamp)` vždy
                # z KROKŮ. Per uživatel se teď bere NEJSTARŠÍ ze známých metrik
                # (`garmin_metric_freshness`): kdo má tep 3 dny mrtvý a kroky
                # z minuty, ⛔ není „čerstvý". Metrika, kterou nikdy neposlal,
                # do toho ⛔ nevstupuje (❔ nevíme ≠ porucha).
                from services import garmin_metric_freshness as _gmf
                uids = sorted(configured_users) if configured_users is not None else [u for u, _l in rows]
                rebuilt = []
                for uid in uids:
                    async with _probe(db):
                        by_metric = await _gmf.last_by_metric(db, user_ids=[uid], now=now)
                    known = [t for t in by_metric.values() if t is not None]
                    if known:
                        rebuilt.append((uid, min(known)))
                rows = rebuilt

            stales = []
            fresh = 0
            for _uid, last in rows:
                if last is None:
                    continue
                last_u = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
                age = (now - last_u).total_seconds()
                stales.append(age)
                if age < thresh:
                    fresh += 1
            stales.sort()
            # pipeline_state = teče od aspoň někoho? (globální signál, ne osoba)
            pipeline = "ok" if fresh > 0 else ("stale" if connected > 0 else "unknown")
            sources.append({
                "source_key": key,
                "kind": kind,
                "state": STATE_OK,
                # ⭐ Co ten „agregát napříč uživateli" při jednom připojeném
                # účtu doopravdy je — ať si to obrazovka ⛔ nemusí domýšlet.
                "anonymization": anonymization_meta(connected),
                "connected_users": connected,
                "fresh_users": fresh,
                "fresh_pct": round(100.0 * fresh / connected, 1) if connected else None,
                "median_staleness_seconds": _quantile(stales, 0.5),
                "p90_staleness_seconds": _quantile(stales, 0.9),
                "pipeline_state": pipeline,
                "fresh_threshold_seconds": thresh,
            })
        except Exception:
            # Výpadek zdroje → unknown, NIKDY falešná OK.
            sources.append({
                "source_key": key, "kind": kind, "state": STATE_UNKNOWN,
                "connected_users": None, "pipeline_state": "unknown",
            })

    # ⭐ 2026-09-07 — OBÁLKA MUSÍ ŘÍCT PRAVDU (nález „připojeno None").
    #
    # Do 1.9.2 se tady vracelo `state=ok` I TEHDY, když byl KAŽDÝ zdroj
    # `suppressed`. Šablona `system.html` kontrolovala suppression jen na
    # OBÁLCE, takže spadla do „ok" větve a poskládala řetězec z chybějících
    # klíčů: „připojeno None · čerstvých  % · medián None s".
    # ⛔ Karta tedy neřekla „nemůžu to ukázat, je vás míň než pět" — řekla
    # nesmysl, který se čte jako „data jsou, jen divná". To je porušení
    # pravidla tří stavů (✅ víme · ⛔ víme o poruše · 🔒/❔ neukážeme).
    #
    # ⛔ K-anonymita se tím NEMĚNÍ ANI O PÍĎ: pod prahem se pořád nevrací
    # jediné číslo. Mění se jen to, že obálka o tom nelže.
    # ⚠️ `reason` je na úrovni `data` (aditivní klíč) i ve `state` obálky —
    # spec §8 chce suppression na obálce, starší dohled čte `data.reason`.
    #
    # ⭐ 2026-09-18: s vypnutou suppression sem `suppressed_all` ⛔ nespadne
    # nikdy (žádný řádek `suppressed` nevznikne). Větev ⛔ NERUŠÍME — je to
    # jediná cesta zpátky, kdyby se práh vracel, a `AGGREGATE_K_SUPPRESSION`
    # je jediný řádek, který to přepne.
    suppressed_all = bool(sources) and all(
        s.get("state") == STATE_SUPPRESSED for s in sources
    )
    # ⭐ 2026-09-18 — TÝŽ POŽADAVEK, NOVÁ CESTA, JAK HO PORUŠIT.
    #
    # Se sundaným prahem se „nula připojených" už nemaskuje jako `suppressed`.
    # Když se ale sonda KAŽDÉHO zdroje nepovede (⛔ nebo neumíme určit
    # jmenovatele), skončí všech pět řádků na ❔ `unknown` — a obálka by podle
    # staré logiky řekla `ok`. ⛔ To je PŘESNĚ ta lež ze 7. 9., jen z druhé
    # strany: „karta je v pořádku, jen v ní nic není."
    # ⇒ Všechno ❔ ⇒ obálka je ❔.
    unknown_all = bool(sources) and all(
        s.get("state") == STATE_UNKNOWN for s in sources
    )
    payload = {
        "sources": sources,
        "k_threshold": K_THRESHOLD,
        # ⭐ Souhrnná anonymizace celé karty = největší kohorta přes zdroje.
        # ⛔ Ne minimum: „aspoň u jednoho zdroje je nás víc než jeden" je to,
        # co rozhoduje, jestli je „agregát" slovo, nebo eufemismus.
        "anonymization": anonymization_meta(
            max(
                [s["connected_users"] for s in sources
                 if isinstance(s.get("connected_users"), int)],
                default=None,
            )
        ),
    }
    if suppressed_all:
        payload["reason"] = "cohort_below_k"
    if suppressed_all:
        envelope_state = STATE_SUPPRESSED
    elif unknown_all:
        envelope_state = STATE_UNKNOWN
    else:
        envelope_state = STATE_OK
    return build_envelope(payload, state=envelope_state,
                          source_kind=SOURCE_RUNTIME,
                          freshness=FRESH_FRESH if envelope_state != STATE_UNKNOWN else FRESH_UNKNOWN,
                          as_of=now)


async def get_shadow_aggregate(db: AsyncSession, window: str) -> dict:
    """Model A shadow AGREGÁT přes uživatele (spec dohled §2). Výkon jako
    DISTRIBUCE (medián + IQR MAE, medián coverage, p95 latence), ne průměr
    jednoho. ⭐ 2026-09-18: `active_shadow_users < k` už nic neschovává
    (viz `K_THRESHOLD`); při jednom uživateli je „medián" jeho vlastní hodnota
    a říká to `data.anonymization.single_subject`. Prázdné okno (0 uživatelů)
    → `not_instrumented`, ⛔ ne `ok` se samými `None`.
    eligible přes kanonickou funkci (přes _shadow_metrics)."""
    now = _utcnow()
    delta = _WINDOW_MAP.get(window)
    if delta is None:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)
    since = now - delta

    try:
        from services.model_shadow import is_eligible_shadow_attempt
        from models.model_shadow_prediction import ModelAShadowPrediction as P

        rows = (await db.execute(
            select(
                P.user_id, P.status, P.reason, P.predicted_value, P.actual_cgm,
                P.interval_low, P.interval_high, P.latency_ms, P.is_rapid_change,
            ).where(P.decision_at >= since).limit(200000)
        )).all()
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    by_user: dict = defaultdict(list)
    for r in rows:
        by_user[r.user_id].append(r)
    active_shadow_users = len(by_user)

    # ⭐ 2026-09-18: brána přes `suppress_aggregate` (dnes vypnutá).
    if suppress_aggregate(active_shadow_users):
        data = {
            "window": window,
            "active_shadow_users": None,
            "suppressed": True,
            "reason": "cohort_below_k",
            "k_threshold": K_THRESHOLD,
            "scope": "aggregate_across_users",
        }
        return build_envelope(data, state=STATE_SUPPRESSED, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)

    # ⚠️ PRÁZDNÉ OKNO ⛔ NENÍ `ok` se samými `None` (to by byla „lež zeleně").
    # Shadow pipeline v tomhle okně nic nezkusila ⇒ o výkonu ⛔ netvrdíme nic.
    if active_shadow_users == 0:
        data = {
            "window": window,
            "scope": "aggregate_across_users",
            "active_shadow_users": 0,
            "reason": "no_rows_in_window",
            "anonymization": anonymization_meta(0),
        }
        return build_envelope(data, state=STATE_NOT_INSTRUMENTED, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)

    total_attempts = 0
    total_paired = 0
    maes = []
    coverages = []
    for _uid, urows in by_user.items():
        m = _shadow_metrics(urows)
        total_attempts += m["attempt_count"]
        total_paired += m["paired_count"]
        if m["mae_mmol"] is not None:
            maes.append(m["mae_mmol"])
        if m["interval_coverage_pct"] is not None:
            coverages.append(m["interval_coverage_pct"])

    lat = [
        r.latency_ms for r in rows
        if r.latency_ms is not None
        and is_eligible_shadow_attempt(status=r.status, reason=r.reason)
    ]
    p95 = _p95_ceil(lat)
    maes.sort()
    coverages.sort()

    data = {
        "window": window,
        "scope": "aggregate_across_users",
        # ⭐ „Medián napříč uživateli" nad kohortou 1 je vlastní hodnota
        # jednoho člověka. ⛔ Popisek, který to zamlčí, lže — proto to jde ven
        # STROJOVĚ (`single_subject`) a obrazovka si podle toho napíše pravdu.
        "anonymization": anonymization_meta(active_shadow_users),
        "active_shadow_users": active_shadow_users,
        "total_attempts": total_attempts,
        "paired_count": total_paired,
        "mae_mmol": {
            "median": _quantile(maes, 0.5),
            "iqr": [_quantile(maes, 0.25), _quantile(maes, 0.75)],
            "n_users": len(maes),
        },
        "interval_coverage_pct": {"median": _quantile(coverages, 0.5), "n_users": len(coverages)},
        "p95_latency_ms": round(p95, 3) if p95 is not None else None,
        # Kontrakt rapid-breakdown §1: aditivní blok, stávající pole beze změny.
        # FÁZE 2: reálný rapid řez z is_rapid_change (dokud pipeline netaguje →
        # not_instrumented; ⭐ 2026-09-18 single-user už ⛔ NE suppressed, ale
        # `ok` + `anonymization.single_subject=true` — viz `K_THRESHOLD`).
        "rapid_change": _rapid_block(rows),
        "note": "distribuce napříč uživateli (ne průměr jednoho); frozen M4 verdikt běží offline",
    }
    return build_envelope(data, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


async def get_history_shadow_aggregate(db: AsyncSession, window: str, bucket: str = "day") -> dict:
    """Denní AGREGÁT přes uživatele (kontrakt rapid-breakdown §2) — SAMOSTATNÝ od
    per-event ``/history/model-a-shadow``. Per den: skupina po uživatelích →
    distribuce (medián/IQR MAE, medián/IQR coverage, p50/p95 latence), k-anon
    per den I per řez. Den bez pokusů = VYNECH (ne 0). Max 180 bodů. rapid_change
    řez = ``not_instrumented`` dokud pipeline netaguje kanonický flag (FÁZE 2)."""
    now = _utcnow()
    delta = _HISTORY_WINDOW_MAP.get(window)
    if delta is None or bucket != "day":
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)
    since = now - delta

    try:
        from models.model_shadow_prediction import ModelAShadowPrediction as P

        rows = (await db.execute(
            select(
                P.user_id, P.status, P.reason, P.predicted_value, P.actual_cgm,
                P.interval_low, P.interval_high, P.latency_ms, P.decision_at,
                P.is_rapid_change,
            ).where(P.decision_at >= since).limit(200000)
        )).all()
    except Exception:
        return build_envelope(None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME, freshness=FRESH_UNKNOWN, as_of=now)

    by_day: dict = defaultdict(list)
    for r in rows:
        d = r.decision_at
        if d is None:
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        by_day[d.astimezone(timezone.utc).date()].append(r)

    series = []
    for day in sorted(by_day.keys())[:_MAX_SERIES_POINTS]:
        # konec dne (UTC) jako as_of, nikdy z budoucna
        end = min(datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(days=1), now)
        series.append({
            "as_of": _iso(end),
            "overall": _shadow_distribution(by_day[day]),
            "rapid_change": _rapid_block(by_day[day]),
        })

    data = {
        "window": window,
        "bucket": bucket,
        "scope": "aggregate_across_users",
        "series": series,
        "definition_version": _RAPID_DEFINITION_VERSION,
    }
    return build_envelope(data, state=STATE_OK, source_kind=SOURCE_RUNTIME, freshness=FRESH_FRESH, as_of=now)


# ── Diagnostika chyb aplikace (app_error_log, 0065) ─────────────────────

# Kolik skupin vrátit v každém řezu (dohled potřebuje „top", ne výpis).
_ERRORS_TOP_N = 10


async def get_app_errors(db: AsyncSession, window: str = "7d") -> dict:
    """„Co se nejčastěji rozbíjí" — agregát diagnostické telemetrie chyb.

    ⚠️ PROČ TADY NENÍ k-anon (a je to v pořádku): tenhle agregát neobsahuje
    ŽÁDNÝ osobní ani klinický atribut a ani z něj nejde odvodit kohortní
    statistika o lidech. Skupiny jsou technické — typ výjimky, šablona
    endpointu, obrazovka, verze APK — a metrika je „kolikrát se to stalo",
    NE „kolika lidem se to stalo". Počet dotčených uživatelů se záměrně
    NEPOČÍTÁ ani nevrací, aby tu žádná kohortní veličina nevznikla.

    Volný text (zpráva/stack) tu nefiguruje vůbec — v DB je šifrovaný (D-02)
    a do dohledu se nedešifruje.

    DVA KANÁLY (2026-08)
    --------------------
    Tabulka má od 0068 dva zdroje a **každý má jiný důvod, proč může být
    prázdný** — proto se stav počítá zvlášť:

      * ``mobile``  — opt-in pod souhlasem ``analytics_diagnostics``. Prázdno
        znamená „nikdo nedal souhlas" NEBO „nic se nerozbilo"; nejde je odlišit,
        takže se kreslí ``not_instrumented`` (nikdy zelená).
      * ``server``  — provozní log, běží vždy (``utils/logging_telemetry``).
        Tady prázdno JDE interpretovat, ale JEN když je prokazatelně živý sběr.
        Proto se čte ``pipeline_status()`` (kdy naposledy proběhl flush, kolik
        se zachytilo/zapsalo/zahodilo) a stav se odvozuje z NĚJ, ne z počtu
        řádků. Bez toho by „mrtvý sběrač" vypadal identicky jako „nic se
        nerozbilo" — přesně ta falešná zelená, kterou zakazuje
        docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md.
    """
    now = _utcnow()
    days = {"7d": 7, "30d": 30, "60d": 60, "90d": 90}.get(window, 7)
    since = now - timedelta(days=days)

    # Stav sběrače serverových chyb (in-process, žádná DB). Nikdy nevyhazuje.
    try:
        from utils.logging_telemetry import SERVER_SOURCES, pipeline_status

        pipeline = pipeline_status()
        server_sources = set(SERVER_SOURCES)
    except Exception:
        pipeline = {"state": "unknown"}
        server_sources = set()

    try:
        from repositories.app_error_log_repo import AppErrorLogRepository

        repo = AppErrorLogRepository(db)
        total_rows, total_events = await repo.totals(since)
        server_rows, server_events = (
            await repo.totals(since, sources=server_sources)
            if server_sources else (0, 0)
        )
        mobile_rows = max(0, total_rows - server_rows)
        mobile_events = max(0, total_events - server_events)
        slices = {}
        # 0067: k „typu chyby / endpointu / obrazovce / verzi APK" přibyly řezy
        # podle ZAŘÍZENÍ a VERZE SYSTÉMU — bez nich nešlo odpovědět „padá to
        # jen na Samsungu?" a „rozbilo se to od Androidu 15?". Pořád jde
        # o technické skupiny, ne o lidi (žádná kohortní veličina).
        # 0068: + `source` a `platform` = řez „mobil vs. server". U serverových
        # řádků nese `screen` MODUL backendu ("routers.export_report"), takže
        # tentýž řez odpovídá na „kde v systému" i „kde v appce".
        for key in (
            "kind", "endpoint", "screen", "version",
            "device", "manufacturer", "os", "source", "platform",
        ):
            rows = await repo.aggregate(key, since, limit=_ERRORS_TOP_N)
            slices[key] = [
                {
                    "key": "—" if r[0] is None else str(r[0]),
                    "rows": int(r[1] or 0),
                    "events": int(r[2] or 0),
                    "last_seen": _iso(r[4]),
                    # Kolika RŮZNÝCH modelů telefonu se skupina týká
                    # (1 = jeden telefon, víc = plošné).
                    "device_variants": int(r[11] or 0),
                }
                for r in rows
            ]
        # Top serverových chyb zvlášť — bez toho by je pár set mobilních řádků
        # v celkovém topu utopilo a nález „report.section_degraded" by se
        # v dohledu neobjevil.
        server_slices = {}
        if server_sources:
            for key in ("kind", "screen", "endpoint"):
                rows = await repo.aggregate(
                    key, since, limit=_ERRORS_TOP_N, sources=server_sources
                )
                server_slices[key] = [
                    {
                        "key": "—" if r[0] is None else str(r[0]),
                        "rows": int(r[1] or 0),
                        "events": int(r[2] or 0),
                        "last_seen": _iso(r[4]),
                    }
                    for r in rows
                ]
    except Exception:
        return build_envelope(
            None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME,
            freshness=FRESH_UNKNOWN, as_of=now,
        )

    pipeline_state = str(pipeline.get("state") or "unknown")
    # Serverový kanál: stav SE NEODVOZUJE od počtu řádků, ale od toho, jestli
    # sběr prokazatelně žije. „0 chyb a živý sběrač" = poctivá zelená;
    # „0 chyb a mrtvý/neznámý sběrač" = nikdy ne zelená.
    if pipeline_state == "alive":
        server_state = STATE_OK
    elif pipeline_state in ("disabled", "not_started"):
        server_state = STATE_NOT_INSTRUMENTED
    elif pipeline_state in ("degraded", "starting"):
        server_state = STATE_DEGRADED
    else:  # stalled | unknown
        server_state = STATE_UNKNOWN
    # Mobilní kanál: prázdno nejde odlišit od „nikdo nedal souhlas".
    mobile_state = STATE_OK if mobile_rows > 0 else STATE_NOT_INSTRUMENTED

    channels = {
        "mobile": {
            "state": mobile_state,
            "rows": mobile_rows,
            "events": mobile_events,
            "consent_gated": True,
            "consent_purpose": "analytics_diagnostics",
        },
        "server": {
            "state": server_state,
            "rows": server_rows,
            "events": server_events,
            # Serverové chyby jsou provozní log správce infrastruktury, ne
            # uživatelská diagnostika → bez souhlasu a BEZ vazby na uživatele.
            "consent_gated": False,
            "user_linked": False,
            "pipeline": {
                "state": pipeline_state,
                "enabled": bool(pipeline.get("enabled")),
                "captured": pipeline.get("captured"),
                "written": pipeline.get("written"),
                "dropped": pipeline.get("dropped"),
                "pending": pipeline.get("pending"),
                "flush_count": pipeline.get("flush_count"),
                # ⭐ 2026-09-11: kolik řádků SCHVÁLNĚ nesbíráme (jmenovité
                # filtry v `utils/logging_telemetry._NOISE_FILTER_RULES`).
                # ⛔ Filtr, o kterém není v dohledu vidět, že zabral, je sám
                # tichá díra — a proti tichým dírám je tahle sekce postavená.
                "noise_filtered": pipeline.get("noise_filtered"),
                "noise_filter_rules": pipeline.get("noise_filter_rules"),
                "last_flush_at": _iso(pipeline.get("last_flush_at")),
                "last_capture_at": _iso(pipeline.get("last_capture_at")),
                "last_flush_error": pipeline.get("last_flush_error"),
            },
            "slices": server_slices,
        },
    }

    data = {
        "window": window,
        "scope": "aggregate_across_users",
        "total_events": total_events,
        "total_rows": total_rows,
        "slices": slices,
        "channels": channels,
    }

    # Celkový stav = ten horší z kanálů. Sekce nesmí zezelenat jen proto, že
    # jeden ze dvou zdrojů něco dodal (pravidlo „jeden ze dvou zdrojů mlčí").
    overall = _worst_state([server_state, mobile_state])
    if total_rows == 0 and overall == STATE_OK:
        # Obojí prokazatelně měří a přesto nula → to je legitimní zelená,
        # ale ať je z dat vidět, že jde o prázdno, ne o chybějící měření.
        data["empty_but_instrumented"] = True
    return build_envelope(
        data, state=overall, source_kind=SOURCE_RUNTIME,
        freshness=FRESH_FRESH if overall == STATE_OK else FRESH_UNKNOWN,
        as_of=now,
    )


# ═══════════════════════════════════════════════════════════════════════
# PER-PACIENTSKÝ PROVOZNÍ DOHLED (2026-08-31)
# ═══════════════════════════════════════════════════════════════════════
#
# ⚠️ TADY SE VĚDOMĚ NEUPLATŇUJE k≥5 — a je to jediné místo v dohledu, kde to
# tak je. Důvod: k-anonymita chrání KLINICKÉ agregáty (kolik lidí má jaký TIR).
# Otázka „funguje TOMUHLE člověku hypo alarm?" je z definice individuální;
# zprůměrovat ji přes pět lidí znamená ji nezodpovědět. Kompenzuje se to tím,
# že řez neobsahuje ANI JEDNU zdravotní hodnotu (jen časy, počty a boolean
# příznaky) a osoba je zastoupena štítkem, ne e-mailem ani ID.
#
# Právní opora: informovaný souhlas se studií (docs/DOHLED-PACIENTA-2026-08-31.md,
# sekce „Co přesně se o vás sbírá a proč").

async def get_patient_ops(db: AsyncSession) -> dict:
    """Per-pacientský provozní stav (``patient-ops-v1``).

    Odpovídá na jedinou otázku: **fungovalo tomuhle člověku v noci sledování
    a tedy i hypo alarm?** Read-only, fail-closed (``unknown`` místo falešné
    zelené). Rozhodovací logika je v ``services.patient_ops_service`` — tady
    je jen obal a přepínač.
    """
    now = _utcnow()
    if not getattr(settings, "patient_ops_enabled", True):
        # Vypnuto vědomě → `not_instrumented`, NE `ok`. Dohled nesmí být zelený
        # jen proto, že se nic neměří.
        return build_envelope(
            {"contract": "patient-ops-v1", "patients": [], "disabled": True},
            state=STATE_NOT_INSTRUMENTED, source_kind=SOURCE_RUNTIME,
            freshness=FRESH_UNKNOWN, as_of=now,
        )
    try:
        from services.patient_ops_service import collect_patient_ops

        data = await collect_patient_ops(db, now=now)
    except Exception:
        return build_envelope(
            None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME,
            freshness=FRESH_UNKNOWN, as_of=now,
        )

    # Obálkový stav: `critical` v obálce neexistuje → mapuje se na `degraded`,
    # protože obálka popisuje ZDRAVÍ ŘEZU, ne závažnost nálezu. Závažnost nese
    # `data.worst_state` a poplach se řídí jí.
    worst = data.get("worst_state", "unknown")
    envelope_state = {
        "ok": STATE_OK,
        "not_started": STATE_OK,
        "unknown": STATE_UNKNOWN,
        "degraded": STATE_DEGRADED,
        "critical": STATE_DEGRADED,
    }.get(worst, STATE_UNKNOWN)
    return build_envelope(
        data, state=envelope_state, source_kind=SOURCE_RUNTIME,
        freshness=FRESH_FRESH, as_of=now,
    )


# ── ⭐ U7-7 (15. 10. 2026): „Potraviny: co lidé nenajdou" ──────────────────

#: Kolik položek na druh smí dohled chtít (stránka bere 20).
FOODS_NOT_FOUND_TOP_MAX = 100


def get_foods_not_found(top: int = 20) -> dict:
    """Top N nenalezených skenů EAN a hledání pro dohled (BACKLOG „🧾 Zbytky B8").

    Uvnitř ⛔ nic jiného než ``food_lookup_service.nenalezeno_prehled`` (POTRAVINY-
    OFF): jen agregát — EAN / normalizovaný dotaz, počet, kolikrát OFF
    neodpověděl, první a poslední DEN. ⛔ Žádné user_id, IP ani časy ⇒ žádná
    osobní ani zdravotní data, žádná DB.

    ⛔ Bez poplachů: stav je ``ok`` i při prázdných datech (prázdno = „zatím
    nic", ⛔ ne porucha). Chyba čtení ⇒ ``unknown`` a ``data: None`` — dohled
    ukáže „nenačetlo se" (DK11: ⛔ ne prázdnou tabulku).
    """
    from services.food_lookup_service import nenalezeno_prehled

    now = _utcnow()
    top = max(1, min(int(top), FOODS_NOT_FOUND_TOP_MAX))
    try:
        prehled = nenalezeno_prehled(top=top)
    except Exception:
        from utils.logging import get_logger

        get_logger("glucobite.admin_dashboard").exception(
            "admin_dashboard.foods_not_found_failed")
        return build_envelope(
            None, state=STATE_UNKNOWN, source_kind=SOURCE_RUNTIME,
            freshness=FRESH_UNKNOWN, as_of=now,
        )
    return build_envelope(
        prehled, state=STATE_OK, source_kind=SOURCE_RUNTIME,
        freshness=FRESH_FRESH, as_of=now,
    )
