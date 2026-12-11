"""
M150g: HTML/PDF report — accessible via token (no auth).
GET /report/{token}     → HTML report with Chart.js
GET /report/{token}/pdf → ⚠️ NENÍ PDF: HTML návod „Jak uložit jako PDF" (tisk
                          z prohlížeče). Server-side PDF (WeasyPrint) v obrazu
                          není — U14 / F5, viz docstring `get_pdf_report`.

═══════════════════════════════════════════════════════════════════════════════
⚠️  TENHLE SOUBOR SE **NEPŘELOŽÍ NA PYTHONU 3.10**. NENÍ TO CHYBA.
═══════════════════════════════════════════════════════════════════════════════
Používá **PEP 701 f-stringy** (vnořené uvozovky, víceřádkové výrazy), které umí
až **Python 3.12**. Produkce i CI jedou 3.12 (`docker/Dockerfile`, `ci.yml`),
takže je to v pořádku.

Na 3.10 (a tedy ve vývojovém sandboxu) uvidíš:

    SyntaxError: leading zeros in decimal integer literals are not permitted

…a ukáže to na řádek s HTML textem typu ``02:00&#8211;05:00``. **Ten kód je
v pořádku** — 3.10 jen neumí rozparsovat f-string a splete se uvnitř řetězce.

Než tohle nahlásíš jako rozbitý soubor, **ověř si to na 3.12**:

    $(uv python find 3.12) -m py_compile backend/routers/report_html.py

Důsledek: `--noconftest` u pytestu, protože `conftest.py` importuje `main`
→ ten importuje tenhle soubor. Testy, které `main` potřebují, běží až v CI.

(Nahlášeno jako „rozbité" už 3× nezávisle na sobě — 4. 8., 5. 8. a 16. 8. 2026.
Proto to stojí tady nahoře a ne jen v `docs/CLAUDE-KNOWLEDGE-GOTCHAS.md`.)
"""
import asyncio
import contextvars
import functools
import hashlib
import inspect
import html
import json
import logging
import os
import re
import statistics as pystats
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from build_info import BACKEND_VERSION  # ⭐ R-1.6 (DO-12): verze v patičce reportu
from config import settings
from middleware.rate_limit import (
    public_report_rate_limit,
    public_report_status_rate_limit,
)
from middleware.timeout import ReportTimeoutError, public_report_timeout
from models.report_snapshot import ReportSnapshot  # M320 (Uloha 5.2)
from models.report_token import ReportToken
from models.user_profile import UserProfile
from models.base import Base
from services.audit_service import AuditService  # D-05: audit report.viewed
from services import report_jobs  # AUD8-015: fronta + stav + CPU offload
from services import glucose_stats as gs  # B21.5: nejistota procent podle dní
from services import denni_okna  # V3-5: bloky dne podle klíče, ne podle popisku
from services.report_zdroje import (  # ⭐ B19.7: číslované zdroje
    INTERNI_STITEK, ODDIL_ZNACKA, cit, ocisluj,
)
from utils.field_crypto import (
    FieldCryptoError,
    decrypt_bytes,
    decrypt_json,
    encrypt_bytes,
    is_encrypted_bytes,
)
from utils.i18n import localize_report_html, normalize_locale, resolve_locale, translator
from utils.time_utils import (  # P-04: per-user zona reportu
    resolve_user_timezone,
    safe_zoneinfo,
)

# M196: Report version (independent from App version)
# App version = Flutter/FastAPI major.minor; Report version = HTML template version.
# Report changes (backend-only) don't require new App release.
# AUD8-037 (2026-08-04): konstanta stála MEZI dvěma bloky importů, takže ruff
# hlásil 17× E402 („import not at top of file"). Přesunuta pod importy —
# hodnota ani chování se nemění, nic z importů ji nepoužívá.
REPORT_VERSION = "2.0"  # M265: Insulin Assistant integration

logger = logging.getLogger(__name__)

router = APIRouter(tags=["report-html"])

#: ⭐ V3-5 (24. 11. 2026, KONTROLA 1.56.3): popisek bloku dne podle klíče
#: z jediné tabulky ``denni_okna.BLOKY_DNE`` (jen pro starší payload bez klíče).
_POPISEK_BLOKU_DNE = {_k: _lbl for _k, _lbl, _od, _do in denni_okna.BLOKY_DNE}


def _blok_dne_je(blk: dict, klic: str) -> bool:
    """⭐ V3-5: je ``blk`` (semafor bloku dne) blok ``klic`` (např. ``"rano"``)?

    Porovnává se KLÍČ okna (``key`` z :data:`denni_okna.BLOKY_DNE`), ⛔ ne
    text popisku — úprava textu („Rano" → „Ráno") porovnání nerozbije.
    Starší payload bez ``key`` (cache) ⇒ popisek téhož bloku z téže tabulky.
    """
    k = blk.get("key")
    if k is not None:
        return k == klic
    return blk.get("label") == _POPISEK_BLOKU_DNE.get(klic)


def _esc(value) -> str:
    """B8 (2026-07): HTML-escape user-controlled textu před interpolací do reportu.

    quote=True escapuje i uvozovky, takže je bezpečné pro text nodes I atributy
    (title="..."). Chrání proti stored-XSS z rescue note a meal/category names:
    utils.text.sanitize_text jen strhne HTML tagy, NEescapuje uvozovky, takže
    payload typu `x" onmouseover="alert(1)` v title atributu jinak rozbil kontext.
    """
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def _fmt_limit_parovani_b203(od_min, do_min) -> str:
    """⭐ B20.3: limit párování (doba působení, min) jako „6 h" / „4 h 30 min" /
    „4-6 h" (rozsah, když večerní dávky měly různý inzulin). Jazykově neutrální.
    Bez údaje ⇒ „?" (nic potichu)."""
    def _f(m: int) -> str:
        h, r = divmod(int(m), 60)
        return f"{h} h" if r == 0 else f"{h} h {r} min"
    if od_min is None or do_min is None:
        return "?"
    if od_min == do_min:
        return _f(od_min)
    if od_min % 60 == 0 and do_min % 60 == 0:
        return f"{od_min // 60}-{do_min // 60} h"
    return f"{_f(od_min)} - {_f(do_min)}"


def _report_zone():
    """C9: zóna TOHOTO buildu reportu (per-user; fail-safe Europe/Prague).

    Jediný zdroj pravdy = ``export_report._report_tz_var`` (P-04 contextvar,
    který každý entrypoint buildu nastaví z ``user_profiles.timezone``).
    Žádný druhý mechanismus se nezavádí — o to při AUD8-037 šlo.

    Import je záměrně LAZY: ``export_report`` si tenhle modul importuje zpět
    (``build_report_data_cached`` → ``report_html``), takže import na úrovni
    modulu by uzavřel cyklus.
    """
    try:
        from routers.export_report import _report_tz
        return _report_tz()
    except Exception:  # pragma: no cover — jen kdyby se rozpadl import
        logger.warning(
            "report: zonu reportu se nepodarilo zjistit, fallback Europe/Prague",
            exc_info=True)
        return safe_zoneinfo(None)


def _local_day_iso(iso_instant: str, offset_days: int = 0) -> str:
    """C9: ISO **instant** → LOKÁLNÍ kalendářní den (``YYYY-MM-DD``).

    ``quality.data_from`` / ``data_to`` jsou ``period_from`` / ``period_to``
    serializované jako **UTC instanty** (``build_report_data`` je před
    ``isoformat()`` převádí přes ``astimezone(timezone.utc)``). Report je
    přitom ukrajoval prostým ``[:10]``, tedy četl UTC den jako by to byl den
    pacienta. Pro Prahu (UTC+1/+2) je lokální půlnoc v UTC ještě předchozí den,
    takže:

    * ``pfrom`` se ukazovalo **o den dřív** → 14denní report se v záhlaví tvářil
      jako 15denní (``01.07 – 15.07`` místo ``02.07 – 15.07``),
    * pro uživatele v zóně UTC nebo západněji se naopak jako poslední den
      ukazoval **dnešek** — hned vedle věty „Dnes (…) není zahrnuto".

    ``offset_days=-1`` slouží pro ``period_to``: ta je EXKLUZIVNÍ konec okna
    (lokální půlnoc dneška), takže poslední ZAHRNUTÝ den je o den dřív.

    Fail-safe: neparsovatelný vstup se vrátí ořezaný jako dřív (``[:10]``) —
    hlavička reportu se kvůli formátu data nikdy nesmí položit.
    """
    if not iso_instant:
        return ""
    try:
        moment = datetime.fromisoformat(iso_instant)
    except ValueError:
        return iso_instant[:10]
    if moment.tzinfo is None:  # pojistka: naivní hodnota = UTC
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(_report_zone()) + timedelta(days=offset_days)
    return local.date().isoformat()


def _report_now_local() -> datetime:
    """C9 / AUD8-037 (2026-08): „teď" v ZÓNĚ PACIENTA, ne v zóně serveru.

    PROBLÉM: razítko „Vygenerováno" i „dnes (…) není zahrnuto" v hlavičce
    reportu se braly přes naivní ``datetime.now()`` = zóna PROCESU (v Dockeru
    UTC). Report vygenerovaný ve 22:30 pražského letního času tak lékařce
    ukázal PŘEDCHOZÍ datum — a ta nemá jak poznat, jestli data sedí na dnešek.

    ŘEŠENÍ: zóna se bere ze STEJNÉHO aparátu jako všechny ostatní časy
    v reportu — ``export_report._report_tz_var`` (P-04 contextvar, který každý
    entrypoint buildu nastaví z ``user_profiles.timezone``; default
    ``REPORT_TZ`` = Europe/Prague). Žádný druhý mechanismus se nezavádí.
    ``report_jobs.run_cpu`` / ``asyncio.to_thread`` contextvary KOPÍRUJE,
    takže i v renderovacím vlákně je zóna ta správná.

    Fail-safe: když se zóna z jakéhokoli důvodu nezjistí, použije se
    Europe/Prague (viz ``_report_zone``) — NIKDY naivní čas serveru.
    Vždy vrací tz-aware datetime (DST-safe, ZoneInfo, ne fixní offset).
    """
    return datetime.now(_report_zone())


# 0071: popisky typu sacharidu do sekce "Lecba hypoglykemie". Dřív záměrně ASCII
# (jen zvyklost šablony); ⭐ 20. 11. 2026 (1.56.3) s diakritikou jako celá zpráva.
# Zdroj kodu: services/rescue_carbs.py.
_RS_CTYPE_LABELS = {
    "glucose": "glukóza",
    "sucrose": "sacharóza",
    "mixed": "směs",
    "other": "jiné",
}


# ── #192: self-host Chart.js (supply-chain — medicínský report nesmí tahat
# 3rd-party skript z CDN bez integrity). Když jsou knihovny vendorované na disku
# (scripts/vendor_report_assets.sh na serveru), servírují se same-origin z
# /report/_assets/ → žádný CDN, žádné SRI potřeba. Dokud nejsou vendorované →
# fallback na CDN, a to BEZ SRI `integrity` atributu (viz _chart_lib_script_tags
# níže) — supply-chain riziko tedy v CDN větvi TRVÁ, jen zmírněné nginx CSP
# (script-src uzamčen na cdn.jsdelivr.net; AUD8-046: dřívější tvrzení „žádná
# regrese" bylo nepravdivé). Plná ochrana = vendorovat na serveru, nebo doplnit
# SRI hashe k CDN tagům. Cesta /report/_assets/* spadá pod stejné nginx
# pravidlo jako /report/{token} (segmentově se s ním nekříží).
_VENDOR_DIR = Path(__file__).resolve().parent.parent / "static" / "vendor"
_CHART_LIBS = [
    ("chart.umd.js",
     "https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.js"),
    ("chartjs-plugin-annotation.min.js",
     "https://cdn.jsdelivr.net/npm/chartjs-plugin-annotation@3.0.1/dist/chartjs-plugin-annotation.min.js"),
]
_ALLOWED_REPORT_ASSETS = {fname for fname, _ in _CHART_LIBS}


def missing_vendor_assets() -> list[str]:
    """Jména Chart.js knihoven, které NEJSOU vendorované na disku.

    Prázdný seznam = vše se servíruje same-origin z ``/report/_assets/``.
    Neprázdný = report spadne na CDN (viz ``_chart_lib_script_tags``).

    ⚠️ POZITIVNÍ DETEKCE (2026-08-25). Hlídá se STAV („je vendorováno?"),
    ne příznak selhání — chybějící soubory se totiž **nijak neprojeví**:
    report se vykreslí úplně stejně, jen zase přes cizí CDN. Tichá supply-chain
    regrese v medicínském reportu je přesně to, co nesmí zůstat neviditelné.

    Volá se při startu backendu (``main.py``). ⭐ U14 / F6 (18. 10. 2026):
    ``static/vendor/*.js`` jsou **v gitu** (dřív ne ⇒ čistý klon = report bez
    grafů); pinnuté SHA-256 hlídá ``tests/test_u14_backend_zbytky_2026_10_18.py``.
    Poplach tu zůstává pro případ, že by soubory někdo smazal.
    """
    return [fname for fname, _ in _CHART_LIBS if not (_VENDOR_DIR / fname).is_file()]


def _chart_lib_script_tags() -> str:
    """<script> tagy pro Chart.js: lokální same-origin když vendorováno, jinak CDN."""
    tags = []
    for fname, cdn in _CHART_LIBS:
        if (_VENDOR_DIR / fname).is_file():
            tags.append(f'<script src="/report/_assets/{fname}"></script>')
        else:
            tags.append(
                f'<script src="{cdn}" crossorigin="anonymous" '
                f'referrerpolicy="no-referrer"></script>'
            )
    return "\n".join(tags)


@router.get("/report/_assets/{filename}")
async def get_report_asset(filename: str) -> Response:
    """#192: servíruje self-hostované JS knihovny reportu (same-origin, bez CDN).
    Whitelist jmen (žádný path traversal). Vendoruje scripts/vendor_report_assets.sh."""
    if filename not in _ALLOWED_REPORT_ASSETS:
        raise HTTPException(status_code=404, detail="unknown asset")
    path = _VENDOR_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="asset not vendored (spusť scripts/vendor_report_assets.sh)")
    return Response(
        content=path.read_bytes(),
        media_type="application/javascript",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


async def _validate_token(
    token: str, db: AsyncSession, locale: str | None = None,
) -> ReportToken:
    now = datetime.now(timezone.utc)
    # AUD7-005 (audit Codex #7, 2026-07): v DB je jen SHA-256 hash bearer tokenu
    # (ne plaintext). URL token z /report/{token} zahashujeme a hledame podle
    # token_hash; legacy plaintext `token` uz NECTEME (od migrace 0053 je NULL).
    # D-05: revokovaný token (revoked_at != NULL) je neplatný stejně jako
    # expirovaný — dotaz ho odfiltruje → 404. Fail-closed: neznámý hash → 404.
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    result = await db.execute(
        select(ReportToken).where(
            ReportToken.token_hash == token_hash,
            ReportToken.expires_at > now,
            ReportToken.revoked_at.is_(None)))
    rt = result.scalar()
    if not rt:
        raise HTTPException(
            status_code=404, detail=translator(locale)("report.not_found"))
    return rt


#: ⚖️ U15 / B3 B (majitel 19. 10. 2026 „B3 - B", O-P4-3): report pro lékaře
#: (veřejný odkaz ``/report/{token}``, ``/status``, ``/pdf``) je do odborné
#: (lékařské) revize anglických textů **VŽDY ČESKY** — bez ohledu na
#: ``Accept-Language`` prohlížeče lékaře i na ``locale`` v profilu pacienta.
#: Dřív: profil > prohlížeč ⇒ lékař s anglickým prohlížečem (nebo pacient
#: s telefonem v jiném jazyce než cs — appka pak posílá ``en``) dostal
#: nerevidovaný EN text. ⭐ Zapnutí EN po revizi = změnit TENHLE jeden řádek
#: na ``True`` (pak platí dosavadní pořadí profil > prohlížeč > cs).
#: ⛔ ``MEDICAL_TEXT_VERSION`` se tím nemění.
REPORT_EN_POVOLENO = False


def _jazyk_reportu(locale: str | None) -> str:
    """Jazyk reportu pro lékaře: dokud ``REPORT_EN_POVOLENO`` je ``False``,
    vždy ``cs``; jinak normalizovaný ``locale``."""
    if not REPORT_EN_POVOLENO:
        return "cs"
    return normalize_locale(locale)


def _jazyk_pred_overenim(request: Request) -> str:
    """Jazyk chybových stránek PŘED ověřením tokenu (dřív jen prohlížeč)."""
    return _jazyk_reportu(resolve_locale(request=request))


async def _resolve_report_locale(
    rt: ReportToken, request: Request, db: AsyncSession,
) -> str:
    """P-05: profile locale (future column) > Accept-Language > Czech.

    ⚖️ U15 / B3 B: dokud ``REPORT_EN_POVOLENO`` je ``False``, vždy ``cs``."""
    if not REPORT_EN_POVOLENO:
        return "cs"
    profile = None
    try:
        result = await db.execute(
            select(UserProfile).where(UserProfile.user_id == rt.user_id))
        profile = result.scalar_one_or_none()
    except Exception:
        # Locale lookup is non-clinical metadata; a failure must not hide a
        # valid report.  The request header / Czech fallback remains usable.
        logger.warning("P-05: report locale profile lookup failed", exc_info=True)
    return resolve_locale(profile=profile, request=request)


async def _record_access(rt: ReportToken, db: AsyncSession, request: Request | None) -> None:
    """D-05: best-effort telemetrie + audit otevření public reportu.

    Bumpne access_count + last_accessed_at a zapíše audit 'report.viewed'
    (user_id = VLASTNÍK tokenu; detail BEZ PHI — jen token id, perioda, IP/UA).
    Chyba NESMÍ shodit render: při selhání jen rollback + warning, report se
    stejně zobrazí (audit/telemetrie je vedlejší, ne blokující).
    """
    try:
        now = datetime.now(timezone.utc)
        rt.last_accessed_at = now
        rt.access_count = (rt.access_count or 0) + 1
        _ip = getattr(getattr(request, "client", None), "host", None) if request else None
        _ua = request.headers.get("user-agent") if request else None
        await AuditService(db).log(
            action="report.viewed",
            user_id=rt.user_id,
            entity_type="report_token",
            entity_id=rt.id,
            new_value={"period_days": rt.period_days, "access_count": rt.access_count},
            ip_address=_ip,
            user_agent=(_ua[:500] if _ua else None),
        )
        await db.commit()
    except Exception:
        logger.warning("D-05: report.viewed audit/telemetrie selhala (render pokračuje)",
                       exc_info=True)
        try:
            await db.rollback()
        except Exception:
            pass


_EXPIRES_PLACEHOLDER = "__GLUCOBITE_REPORT_EXPIRES__"
_REMAINING_PLACEHOLDER = "__GLUCOBITE_REPORT_REMAINING__"
# 2026-08-04: bump kvuli zmene skladby klice (bez identity tokenu, + den okna).
# 2026-08-27: bump na v4 — ReportCGMData ma nove pole `below_target_percent`
# (pruh "Cas v rozmezich"). Ulozena data ze stare cache by ho nemela a pruh by
# u pacienta s cilem mimo 3,9 ukazal 0 % pod cilem. Bump = stara cache se
# nepouzije (klic se lisi), nova se dopocita.
# 2026-08-27 (2): bump na v5 — advanced ma novy blok `breathing` (dech +
# saturace z migrace 0078) a `data_sources_used.steps` uz nema zadratovany
# zdroj. Ulozena data ze stare cache by novy blok nemela a report by ho tise
# vynechal — cache musi byt neplatna, jinak by se zmena projevila az za 15 min.
# 2026-08-27 (3): bump na v6 — ⛔ BEZPEČNOSTNÍ, ne kosmetický. `advanced`
# nese nová pole, BEZ kterých report neumí odlišit „nula" od „neměřilo se":
# `hypo_risk_blocks[].n`, `tar_risk_blocks[].n` (+ risk "nodata"),
# `exercise_tar.exercise_evaluable_days`, `heatmap_data.cells_with_data`,
# `activity_glucose.during_evaluable_count`, `breathing.baseline_days`.
# Uložená data ze staré cache je nemají → fallbacky by 15 minut po nasazení
# dál servírovaly ZELENÁ tvrzení nad nulou dat. Cache musí být neplatná.
# 2026-09-23: bump na v7 — advanced má nový blok `resting_hr` (klidový tep
# podle priority zdrojů, rozhodnutí majitele). Stará cache by ho neměla a
# sekce by 15 minut po nasazení tiše chyběla — přesně ta „tichá změna",
# které se tahle úprava vyhýbá.
# 2026-09-26: bump na v8 — vlna V3 (audit 2026-09-23): V3-A změnila výpočty
# a klíče (`gbite_wellness.unavailable`, `bolus_assistant.meal_*`,
# `engagement_stats.*_recorded_pen_*`, `prev_period_diff.tir_scale`, AGP
# z období) a V3-B texty a ISF sekci (`isf_odhad`). Stará cache by do půlnoci
# servírovala „riziko burnoutu", „Nejlepší zotavení" a ISF ze snímků.
# 2026-09-26 (2): bump na v9 — vlna V5-C: V3-2 (ISF pro Overcorrection
# a odhad léčby z `isf_service`), V3-4 (zbylé rady ⇒ popis dat + „probrat
# s lékařem"), V3-7 (TAR epizody do konce dat / dělení při mezeře), V3-1
# (počet jídel vynechaných pro pokrytí), V4-19 (denní zátěž: neznámé složky).
# Stará cache by do půlnoci servírovala staré rady a čísla.
# 2026-09-27: bump na v10 — balík P4 „Report pro lékaře v10": V5-9 (zbylé
# rady ⇒ popis dat + „probrat s lékařem"), O132 B (ISF příčiny hypa „blok,
# jinak den"), O133 (`estimated_rescue_g` pryč z dat), V3-6 (aliasy V3-A pryč).
# 2026-09-28: bump na v11 — balík N3 (audit 27. 9.): CL-NEW-03 (hodnocení TIR
# proti ≥ 70 % jen z mezinárodního TIR, tabulka dva řádky), CL-NEW-04 (denní
# wellness jen při pokrytí CGM ≥ 70 %, `score None`), K2 (zotavení přes mezeru
# v datech = neznámé). Mění texty i data reportu ⇒ stará cache nesmí zůstat.
# (Pokrývá i EN výstup P3b — v10 nebyla nasazená.)
# 2026-10-02: bump na v12 — balík B31 (M-151, M-152, M-154, M-155): snapshot
# trendu ukládá `tir_std_pct` + meze cíle a tabulka barví jen mezinárodní TIR,
# krevní tlak (trend neutrálně, posledních 20, okno [od, do)), sleep_phases
# `sources`, zastaralé texty. Stará cache by do půlnoci servírovala staré texty.
# 2026-10-02: bump na v13 — balík B18 (M-101–M-104): řádky „pod 3,9 celkem"
# s rozpadem, „nad tvým cílem" × „nad 10,0", nadpis hypo rizika podle
# konsenzu, noční věta, pruhy Noc / Den = 100 %, semafory TAR proti 10,0.
# Mění texty i data reportu (nová pole `tar_std_*`) ⇒ stará cache pryč.
# 2026-10-02: bump na v14 — balík B21 (M-105, M-110, M-111, M-116, M-117,
# M-138): vážení časem, pokrytí časem + „den s daty" ≥ 70 % + jeden banner,
# vzorce až ze 3 dní, AGP 15 min od 10 dní, rámeček nejistoty místo Wilsona,
# MAGE a „✓ Validováno" pryč. Mění čísla i texty ⇒ stará cache pryč.
# 2026-10-02: bump na v15 — balík B19 (M-112–M-115, M-134–M-136): GMI / CV /
# TITR / průměr bez nedoložených hodnocení, GMI až od 10 dní, rizikové indexy
# bez kategorií, vysvětlení cíle 65+, číslované zdroje + oddíl „Zdroje".
# Mění texty reportu ⇒ stará cache pryč.
# 2026-10-02: bump na v16 — balík B20 (M-106, M-109): epizody hypo podle
# Battelino 2023 tab. 4 (jedna funkce `services/cgm_epizody.py` — počty,
# délky a úrovně epizod se mění), frekvence za týden MĚŘENÍ bez cíle ADA.
# 2026-10-03: bump na v17 — noc 3. 10. (B20.2–B20.8, B24, B25, NOC-REP) + OPR-3
# (trend mezi reporty). Mění texty i data reportu ⇒ stará cache pryč.
# 2026-10-03: bump na v18 — denní balík D1 (doba zotavení z jedné definice, barvy
# „pod 3,0" z tabulky B20.7, kauzální věty pryč, stacking ze známých dávek,
# medián dávky na 10 g bez vlastního jídla). Mění texty i data ⇒ stará cache pryč.
# 2026-10-03: bump na v19 — denní balík D2 (pod 3,9 z jedné tabulky cílů, stacking
# „málo dat" pod 20 známých dávek, doba zotavení bez hodnocení, citace spánku
# L4-42, věty o inzulinové rezistenci → popis dat). Mění texty ⇒ stará cache pryč.
# 2026-10-04: bump na v20 — denní balík D3 (od 65 let včetně + karta „Bazál a noční
# hypo" z tabulky, věty o pohybu jako popis dat s citací L4-27 — mění i uložené pole
# `interpretation` u kroků, „dávka na dávku" při 0 známých dávkách, poslední barvy
# hodnocení pryč). Mění texty i data ⇒ stará cache pryč.
# 2026-10-05: bump na v21 — denní balík D4 (ruční „Riddell 2017" → citace L4-27,
# třetí varianta sekce kroků s popisem dat, „dospělí 18–64 let" z konstant, tvar
# „dávka / dávky / dávek", úklid katalogu). Mění texty ⇒ stará cache pryč.
# 2026-10-05: bump na v22 — balík D6 (banner hypa a heatmapa z tabulky B20.7, GMI × HbA1c
# podle L4-04, phantom > 5 U, rady k dávce → popis dat, „cíl ≥ 70 % splněn / nesplněn",
# TDD/kg, bazál a nalačno podle ADA 2026, bez slovního verdiktu Wellness, smazaná
# doporučení bez zdroje). Mění texty i data (spánek, vzorce) ⇒ stará cache pryč.
# 2026-10-06: bump na v23 — balík D7 + D8 (barvy hodnocení pryč, citace, prahy
# „pravidlo GlucoBite", vrácené cíle s citací, EN desetinná tečka D8-9). Mění texty
# i data: nové aditivní pole `eating_window.late_meal_night_hyper_pct_d86` (D8-6) —
# stará cache ho nemá ⇒ box pozdního jídla by se do její expirace nekreslil.
# 2026-10-07: bump na v24 — R-1 (texty reportu po „druhých očích") + R-1.9 (N-2, DO-2):
# zobrazené počty dní / nocí / jídel jen za uzavřené dny období, nové aditivní pole
# `wearable_sources.sources[].days_closed_r19` ⇒ stará cache pryč.
# 2026-10-07: bump na v25 — U2 + R2 (R2-a „p. b." ve srovnání s minulým reportem,
# R2-b „(14 nocí)", R2-c „souvislost (r)", R2-d vykání) ⇒ stará cache by do své
# expirace ukazovala staré texty.
# 2026-11-20: bump na v26 — texty zprávy s diakritikou (backend 1.56.3) ⇒ stará
# cache by do expirace ukazovala ASCII texty (a EN by staré fragmenty nepřeložila).
# 2026-11-24: bump na v27 — V3-2 (EN „Rapid-acting insulin“ v Kvalitě dat a legendě)
# a V3-5 (bloky dne nesou klíč okna `key`) ⇒ stará cache by do expirace ukazovala staré texty.
_REPORT_CACHE_SCHEMA_VERSION = "gb024-v27"
_REPORT_CACHE_LOCKS: dict[str, asyncio.Lock] = {}
_MAX_CACHED_ARTIFACT_BYTES = 16 * 1024 * 1024
_MAX_ENCRYPTED_CACHE_BYTES = 24 * 1024 * 1024
_REPORT_CACHE_TTL_SECONDS = 15 * 60

# 2026-08-04 (diagnostika trojiho generovani): posledni videna revize dat pro
# dany report. Slouzi VYHRADNE k logovani DUVODU cache MISS ("zmenila se data"
# vs. "artefakt tu nebyl"), na rozhodovani se nepouziva. Per-proces, omezene.
_LAST_SEEN_REVISION: dict[str, str] = {}
_LAST_SEEN_REVISION_MAX = 512

# ── 2026-08-04 (GB-REP-PRELOAD): predstranka "Report pripravujeme" ────────────
#
# PROBLEM (slovy majitele): "Pri otvirani toho HTML reportu proste nic nenaskoci
# a jen cekas na prazdne strance, jako kdyby nesel internet." Studeny report se
# stavi ~10 s a po celou dobu drzel prohlizec otevrene spojeni bez jedineho bytu
# odpovedi. Cekani samo o sobe nevadi — vadi, ze o nem uzivatel (a hlavne
# LEKARKA, ktera odkaz dostane) nevi.
#
# RESENI: pri cache MISS uz request na build NECEKA. Postavi se BACKGROUND uloha
# (stejny builder, stejna fronta, stejna cache — nic noveho se nepocita navic) a
# prohlizec dostane OKAMZITE malou znackovou stranku, ktera se sama doptava na
# stav a jakmile je artefakt v cache, nacte report.
#
# CO SE TIM NEMENI:
#   * Cache HIT jde porad primo — predstranka se v tom pripade NEUKAZE VUBEC.
#   * Strojovy klient (Accept bez text/html) dostane PRESNE puvodni chovani:
#     synchronni build a hotovy report. Zadny mobil ani skript se nerozbije.
#   * Souběznost tezkych renderu dal ridi report_jobs.render_slot (default 1) —
#     zadna dalsi CPU zatez, tedy zadny dopad na alarmy/CGM cesty.
#   * Vypinac: REPORT_INTERSTITIAL=0 vrati presne stav pred touto zmenou.
_REPORT_PREPARE_ENABLED = os.getenv(
    "REPORT_INTERSTITIAL", "1").strip().lower() not in {"0", "false", "no", "off"}
# cache_key -> bezici background build. Drzi referenci (bez ni by task mohl
# spolknout GC) a zaroven slouzi jako deduplikace: jeden report = jedna uloha.
_REPORT_PREPARE_TASKS: dict[str, asyncio.Task] = {}
# cache_key -> duvod posledniho NEUSPESNEHO pokusu. Cte se JEDNOU (pop), aby
# dalsi otevreni odkazu spadlo zpatky na puvodni SYNCHRONNI cestu — transientni
# chyba se tak sama zahoji a trvala chyba skonci srozumitelnou hlaskou.
_REPORT_PREPARE_ERRORS: dict[str, str] = {}
_REPORT_PREPARE_ERRORS_MAX = 256
# token_id -> cache_key naposledy zalozene ulohy. Slouzi VYHRADNE k tomu, aby
# doptavani na stav nemuselo pri kazdem tiku pocitat otisk dat (`union_all` pres
# ~40 tabulek). Dokud pro tenhle odkaz PROKAZATELNE bezi uloha, je odpoved
# "pracujeme" pravdiva bez jedineho dotazu do DB — a DB tim padem zustava volna
# pro CGM/alarm cesty. Jakmile uloha dobehne, jde se zase plnou cestou (cteni
# cache), takze se nic nemuze "zaseknout" na starem klici.
_REPORT_PREPARE_KEYS: dict[int, str] = {}
# Kdyz je render slot obsazeny CIZIM reportem, uloha chvili pocka a zkusi znovu
# (jinak by "busy" vypadalo jako selhani). Cekani je spici korutina, ne CPU.
_REPORT_PREPARE_BUSY_RETRIES = 3
_REPORT_PREPARE_BUSY_BACKOFF_S = 3.0
# STROP na pocet soubeznych uloh na pozadi. Kazda uloha drzi po dobu sveho behu
# JEDNO DB spojeni (pool 10 + overflow 20), a protoze render_slot pousti jen
# jeden tezky render naraz, ty ostatni jen cekaji. Bez stropu by N soubezne
# otevrenych studenych reportu drzelo N spojeni — a o ta by se pripravily CGM a
# alarmove cesty. Kdyz je strop plny, predstranka se ukaze dal (a pravdive rekne
# "čekáme na volnou kapacitu"); ulohu zalozi az nektery z dalsich tiku
# doptavani, jakmile se misto uvolni. Nic se tedy neztrati, jen se to seradi.
_REPORT_PREPARE_MAX_TASKS = 4
# Doptavani na stav je levne (validace tokenu + cteni cache), ale nesmi viset.
_REPORT_STATUS_TIMEOUT_SECONDS = 20.0


# AUD7-015 (audit Codex #7, 2026-07): omezeni soubezneho TEZKEHO renderu reportu.
# Nasazeni ma 1 uvicorn worker a jeden 90denni report se generoval minuty (viz
# middleware/timeout.py, timeout az 240 s). Bez limitu by N soubeznych
# cache-MISS reportu na minuty zablokovalo cely worker.
#
# AUD8-015 (2026-08, po incidentu 3. 8.): limit souběžnosti ZUSTAVA (default 1),
# ale prestehoval se do services/report_jobs.py a doplnily se dve veci, ktere
# tady chybely:
#   * KRATKA FRONTA — dalsi zadost uz nedostane holy 503 hned, ale chvili pocka
#     na volny slot (cekani je spici korutina, nestoji CPU);
#   * STAV GENEROVANI — kdyz uz busy nastane, uzivatel dostane stranku "bezi od
#     HH:MM, hotovo z X %, obvykle ~N s" misto holeho kodu.
# Puvodni HRANICE OCHRANY ("semafor nechrani event loop behem CPU useku") se
# resila dvema kroky mimo tenhle soubor: odstranenim kvadratickych smycek v
# routers/export_report.py (PERF-FIX AUD8-015 — hlavni vyhra) a offloadem
# zbyle ciste CPU prace do vlakna pres report_jobs.run_cpu.
ReportBusyError = report_jobs.ReportBusyError


def _report_cache_key(
    user_id: int, period_days: int, locale: str, data_revision: str,
    window_key: str, kind: str = "html", excluded=None,
) -> str:
    """Hash identity, representation dimensions and current data revision.

    Locale and template version are representation dimensions, not clinical
    identity.  Including them prevents cross-language/stale-template reuse.

    ⭐ 2026-09-09: ``excluded`` = klíče wearable zdrojů vynechaných z tohoto
    exportu na přání pacienta (``report_tokens.excluded_sources``). Jsou
    SOUČÁSTÍ identity: zpráva bez Garminu a zpráva s Garminem jsou dva různé
    dokumenty a ⛔ nesmí si vzájemně servírovat cache. Prázdné/None ⇒ klíč
    beze změny (byte-identický s dosavadním).

    2026-08-04 (trojí generování reportu): z klice ZMIZELA identita TOKENU
    (drive ``rt.created_at``). Byla to nejcastejsi pricina zbytecneho
    prepocitavani: kazde klepnuti na "Generovat report" zalozi NOVY token, takze
    stejny report se stejnymi daty dostal jiny klic a stavel se cely znovu — a to
    i kdyz byl vysledny artefakt BYTE-IDENTICKY (overeno testem
    ``test_new_token_same_data_reuses_cached_artifact``). Obsah reportu na tokenu
    nezavisi: platnost odkazu se do sablony dosazuje az po vytazeni z cache
    (``_materialize_report_artifact``), takze token urcuje jen PRISTUP, ne data.
    Cache je nadale per-user adresar → revokace i smazani uctu ji zahodi.

    ``window_key`` = lokalni den uzivatele (report konci vcerejsi pulnoci), takze
    artefakt nikdy nemuze prezit pres pulnoc do jineho reportoveho okna.
    ``kind`` oddeluje HTML artefakt od cache spocitanych dat ("data").
    """
    identity = (
        f"{user_id}:{period_days}:{kind}:{window_key}:"
        f"{locale}:report-{REPORT_VERSION}:{_REPORT_CACHE_SCHEMA_VERSION}:"
        f"{data_revision}"
    )
    if excluded:
        identity += ":x=" + ",".join(sorted(str(k) for k in excluded))
    return f"u{user_id}-{hashlib.sha256(identity.encode('utf-8')).hexdigest()}"


async def _report_window_key(user_id: int, db: AsyncSession) -> str:
    """Lokalni den uzivatele = identita reportoveho okna.

    Report konci lokalni pulnoci (``period_to`` = dnesni 00:00 v zone pacienta),
    takze po pulnoci JE report jiny i pri nezmenenych datech. Bez teto casti by
    cache s TTL 15 min mohla pres pulnoc vratit okno predchoziho dne.
    Fail-safe: kdyz se zona neda zjistit, vrati se UTC den (nikdy se nepouzije
    stary klic).
    """
    tz = None
    try:
        tz_name = await db.scalar(
            select(UserProfile.timezone).where(UserProfile.user_id == user_id))
        tz = safe_zoneinfo(tz_name)
    except Exception:
        logger.warning("report cache: nacteni zony pro window_key selhalo",
                       exc_info=True)
    if tz is None:
        tz = timezone.utc
    return datetime.now(tz).date().isoformat()


def _report_cache_path(cache_key: str) -> Path:
    # Store PHI under the existing per-user upload tree. GDPR hard-delete
    # already removes upload_dir/<user_id> recursively, so account deletion
    # automatically deletes report cache without a second lifecycle hook.
    user_prefix, digest = cache_key.split("-", 1)
    user_id = int(user_prefix.removeprefix("u"))
    return Path(settings.upload_dir) / str(user_id) / "report-cache" / f"{digest}.bin"


# Tabulky, ktere se do otisku dat reportu NEZAPOCITAVAJI.
#
# Pravidlo: vyloucit smi JEN tabulka, ze ktere report NIC necte — pak jeji zmena
# nemuze zmenit vystup. Seznam je zamerne EXPLICITNI a maly; nova tabulka se do
# otisku zapocita automaticky (fail-safe smerem k prepocitani).
#
# 1) Vystupni / pristupova metadata (puvodni sada, AUD7-014): report je zapisuje
#    SAM (snapshot, audit "report.viewed", telemetrie), takze by se okamzite
#    invalidoval vlastnim behem.
# 2) 2026-08-04 — BOOKKEEPING SYNCHRONIZACE (nove): pripojeni CGM/wearables si
#    pri KAZDEM pollu (Dexcom ~5 min, Libre, Garmin CIQ, obnova Oura tokenu)
#    bumpne ``updated_at``. Report z techto tabulek necte ANI JEDEN udaj — jsou
#    v nich pristupove tokeny a stav synchronizace, ne klinicka data (overeno:
#    zadny z modelu se v export_report.py/report_html.py neimportuje). Drzet je
#    v otisku znamenalo, ze se cache reportu rozpadala kazdych par minut z
#    duvodu, ktery s obsahem reportu nema nic spolecneho.
#    POZOR pri rozsirovani reportu: kdyby nekdy zacal ukazovat "posledni
#    synchronizace zdroje", musi se prislusna tabulka z tohoto seznamu VYNDAT.
_REVISION_EXCLUDED_TABLES = frozenset({
    # (1) vystup/pristup
    "app_event_logs", "audit_logs", "report_snapshots", "report_tokens",
    "notification_logs",
    # (2) bookkeeping synchronizace a pristupove udaje
    "dexcom_connections", "libre_connections", "garmin_connections",
    "oura_tokens", "garmin_ciq_agg_state",
})


# ── 2026-08-04: HORIZONT OTISKU DAT ────────────────────────────────────────────
#
# PROBLEM: otisk se pocital pres VSECHNY radky uzivatele bez ohledu na cas. Dexcom
# pridava mereni kazdych 5 minut -> jiny ``count(*)`` -> jiny otisk -> jiny klic
# cache -> plny prepocet (~10 s). Cache reportu tak fakticky vydrzela nejvys do
# dalsiho CGM mereni, i kdyz s obsahem 30/90denniho retrospektivniho reportu to
# nove mereni nema co delat (report konci LOKALNI PULNOCI, viz `period_to` v
# export_report.build_report_data — cerstve mereni uz je za hranici okna).
#
# RESENI: otisk se pocita jen z radku, ktere existovaly k HORIZONTU = ted
# zaokrouhleno DOLU na ctvrthodinu. Radek se do otisku zapocita, pokud
# ``created_at <= horizont`` NEBO ``timestamp <= horizont``:
#   * ``created_at`` = kdy radek vznikl -> cerstve prichozi CGM mereni horizont
#     jeste "nevidi" a otisk se jim nemeni,
#   * ``timestamp`` = klinicky cas udalosti -> davkovy import/backfill historie
#     (radky se STARYM casem, ale vzniknuvsi prave ted) se do otisku promitne
#     OKAMZITE, takze se cache nezacykli na starem reportu bez nove nahranych dat.
# Tabulka bez ``created_at`` se nefiltruje vubec (fail-safe smerem k prepoctu).
#
# ⚠️ CO SE TIM NESMI ZTRATIT — AUD7-014 (audit Codex #7): sifrovana cache nesmi
# servirovat SMAZANA PHI. Trojice max(updated_at)/count(*)/max(id) se pocita dal,
# jen nad oknem po horizont — takze smazani NEBO zmena ceholiv, co je starsi nez
# posledni ctvrthodina, otisk porad zmeni a cache okamzite MISSne. Neviditelne
# zustava jen to, co VZNIKLO A ZANIKLO uvnitr rozdelane ctvrthodiny; takovy radek
# je navic uz za koncem reportoveho okna (za lokalni pulnoci) a maximalni doba,
# po kterou by mohl v artefaktu prezit, je doba do dalsi ctvrthodinove hranice —
# tedy <= 15 min, coz je presne TTL, ktere ma cache reportu uz ted
# (``_REPORT_CACHE_TTL_SECONDS``). Horizont proto NErozsiruje puvodni riziko.
#
# Kvantum musi byt VETSI nez perioda CGM pollu (Dexcom 5 min), jinak by se otisk
# menil dal. Drzi se na 15 min zamerne = stejne cislo jako TTL cache.
_REVISION_HORIZON_QUANTUM_SECONDS = 15 * 60


def _revision_horizon(now: datetime | None = None) -> datetime:
    """``now`` zaokrouhlene DOLU na ctvrthodinu (UTC). Deterministicke okno."""
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    epoch = int(moment.timestamp())
    floored = epoch - (epoch % _REVISION_HORIZON_QUANTUM_SECONDS)
    return datetime.fromtimestamp(floored, tz=timezone.utc)


def _revision_time_filter(table, horizon: datetime):
    """Predikat "radek uz existoval k horizontu" — nebo None (nefiltrovat).

    ``created_at`` je v tomhle projektu TIMESTAMPTZ NOT NULL (models.base
    .TimestampMixin i samostatne definice), takze ``created_at <= horizon`` je
    jednoznacne. ``timestamp`` (kdyz existuje) predikat jen ROZSIRUJE, aby
    zpetne doplnena historie invalidovala cache hned.

    ``created_at IS NULL`` je tam jako pojistka pro pripad, ze by nejaka starsi
    migrace NOT NULL neuhlidala: radek bez casove kotvy se zapocita VZDY. Bez
    toho by SQL trojhodnotova logika takovy radek z otisku tise vypustila a jeho
    smazani by cache neinvalidovalo (AUD7-014).
    """
    created_at = table.c.get("created_at")
    if created_at is None:
        return None  # fail-safe: bez casove kotvy se pocita cela tabulka
    conditions = [created_at <= horizon, created_at.is_(None)]
    event_ts = table.c.get("timestamp")
    if event_ts is not None:
        conditions.append(event_ts <= horizon)
    return or_(*conditions)


async def _report_data_revision(user_id: int, db: AsyncSession) -> str:
    """Fingerprint of user-owned report input data across mutable tables.

    AUD7-014 (audit Codex #7, 2026-07): drivejsi revize byla POUZE globalni
    max(updated_at). Smazani STARSIHO (ne maximalniho) radku maximum nezmenilo,
    takze sifrovana cache mohla az 15 min servirovat smazane PHI nebo stare
    klinicke cislo. Nyni se per tabulka snima trojice:
      * max(updated_at) — zachyti insert i update (vcetne soft-delete, ktery
        bumpne updated_at);
      * count(*)        — zachyti HARD-DELETE libovolneho radku (count klesne
        -> jiny fingerprint -> jiny cache klic -> cache MISS). Toto je jadro
        opravy: delete starsiho radku uz revizi zmeni;
      * max(id)         — zachyti insert, jehoz updated_at neni nejnovejsi
        (napr. backfill/import se starsim casem ale vyssim PK).
    Jeden index-scan per tabulka (WHERE user_id) pokryje vsechny tri agregace,
    takze naklady jsou srovnatelne s puvodnim jedinym max() unionem.

    2026-08-04: agregace se navic omezuje na radky existujici k HORIZONTU
    (``_revision_horizon`` = ted zaokrouhlene dolu na ctvrthodinu). Bez toho
    kazde nove CGM mereni (Dexcom po 5 minutach) zmenilo ``count(*)`` a tim i
    cely cache klic — cache reportu tak nikdy nevydrzela ani do dalsiho mereni.
    Ochrana AUD7-014 tim NEslabne: viz komentar u ``_REVISION_HORIZON_QUANTUM_SECONDS``.

    Import report builderu zajisti, ze jsou vsechny report model tabulky v
    SQLAlchemy metadata. Vylucovaci seznam a jeho oduvodneni viz
    ``_REVISION_EXCLUDED_TABLES``.
    """
    from routers import export_report as _report_models  # noqa: F401

    excluded = set(_REVISION_EXCLUDED_TABLES)
    horizon = _revision_horizon()
    statements = []
    for table in Base.metadata.sorted_tables:
        if (
            table.name not in excluded
            and "user_id" in table.c
            and "updated_at" in table.c
        ):
            # coalesce(max(id), 0) drzi sloupec vzdy jako INTEGER (i pro
            # prazdnou tabulku / chybejici id), aby union_all mel konzistentni
            # typy napric vetvemi.
            max_id = (
                func.coalesce(func.max(table.c.id), 0)
                if "id" in table.c else literal(0)
            )
            conditions = [table.c.user_id == user_id]
            # DOLNI mez se ZAMERNE neaplikuje: report cte i pred zacatek okna
            # (prev_period_diff, look-back okna korekci/IOB/rescue), takze
            # historie musi zustat v otisku cela. Omezuje se jen HORNI hrana,
            # protoze jedine ta zpusobovala rozpad cache.
            time_filter = _revision_time_filter(table, horizon)
            if time_filter is not None:
                conditions.append(time_filter)
            statements.append(
                select(
                    literal(table.name).label("tbl"),
                    func.max(table.c.updated_at).label("mx"),
                    func.count().label("cnt"),
                    max_id.label("mid"),
                ).where(*conditions)
            )
    if not statements:
        return "empty"
    result = await db.execute(union_all(*statements))
    parts = []
    for row in result:
        # Positional access: union_all bere jmena sloupcu z prvni vetve; poradi
        # je zde vsak u vsech vetvi shodne (tbl, mx, cnt, mid).
        tbl, mx, cnt, mid = row[0], row[1], row[2], row[3]
        mx_iso = mx.isoformat() if mx is not None else ""
        parts.append(f"{tbl}:{cnt}:{mid}:{mx_iso}")
    if not parts:
        return "empty"
    parts.sort()
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _read_cache_sync(path: Path) -> str | None:
    try:
        stat = path.stat()
        if datetime.now(timezone.utc).timestamp() - stat.st_mtime > _REPORT_CACHE_TTL_SECONDS:
            path.unlink(missing_ok=True)
            return None
        if stat.st_size <= 0 or stat.st_size > _MAX_ENCRYPTED_CACHE_BYTES:
            path.unlink(missing_ok=True)
            return None
        encrypted = path.read_bytes()
        # Never retain/reuse the legacy plaintext cache from S-02.
        if not is_encrypted_bytes(encrypted):
            path.unlink(missing_ok=True)
            return None
        plaintext = decrypt_bytes(encrypted)
        if plaintext is None or is_encrypted_bytes(plaintext):
            return None
        return plaintext.decode("utf-8")
    except (FileNotFoundError, OSError, UnicodeError):
        return None


async def _read_cached_artifact(cache_key: str) -> str | None:
    return await asyncio.to_thread(_read_cache_sync, _report_cache_path(cache_key))


def _write_cache_sync(path: Path, artifact: str) -> None:
    encoded = artifact.encode("utf-8")
    if not encoded or len(encoded) > _MAX_CACHED_ARTIFACT_BYTES:
        raise ValueError("report cache artifact outside allowed size")
    encrypted = encrypt_bytes(encoded)
    if not encrypted or len(encrypted) > _MAX_ENCRYPTED_CACHE_BYTES:
        raise ValueError("encrypted report cache artifact outside allowed size")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=".report-", suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name
            tmp.write(encrypted)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except OSError:
                pass


async def _write_cached_artifact(cache_key: str, artifact: str) -> None:
    try:
        await asyncio.to_thread(
            _write_cache_sync, _report_cache_path(cache_key), artifact)
    except (FieldCryptoError, OSError, ValueError):
        # Cache is an availability optimisation. A read-only/full volume must
        # not make a clinically valid report unavailable.
        #
        # 2026-08-04: uroven zvysena na ERROR a doplnena velikost + cilovy
        # adresar. Neuspesny zapis je TICHA pricina toho, ze se KAZDY pozadavek
        # pocita znovu (nepravami prava na bind-mountu /app/data, plny disk).
        # Pravidlo pozitivni detekce: nema se hlidat jen "spadlo to", ale i
        # "opravdu se to ulozilo?" — proto to musi byt videt v logu.
        logger.error(
            "report.cache_write_failed",
            exc_info=True,
            extra={
                "cache_dir": str(_report_cache_path(cache_key).parent),
                "artifact_bytes": len(artifact.encode("utf-8", "ignore")),
            },
        )


def _revision_marker(user_id: int, period_days: int, locale: str) -> str:
    return f"{user_id}:{period_days}:{locale}"


def _note_revision(user_id: int, period_days: int, locale: str, revision: str) -> None:
    """Zapamatuj si posledni revizi dat, se kterou byl report k dispozici."""
    if len(_LAST_SEEN_REVISION) > _LAST_SEEN_REVISION_MAX:
        _LAST_SEEN_REVISION.clear()
    _LAST_SEEN_REVISION[_revision_marker(user_id, period_days, locale)] = revision


def _log_cache_miss(user_id: int, period_days: int, locale: str, revision: str) -> None:
    """Zaloguj cache MISS i s DUVODEM (bez PHI — jen otisky a priznaky).

    Duvody:
      * ``first_seen``       — tenhle report jsme v tomto procesu jeste nestavili
        (restart, prvni generovani);
      * ``data_changed``     — revize dat se od posledniho behu zmenila, tzn.
        prepocet je SPRAVNE (mezitim pribyla/zmizela data);
      * ``artifact_missing`` — data se NEZMENILA a stejne tu artefakt neni:
        bud vyprsel TTL (15 min), nebo se zapis do cache nezdaril.
    """
    marker = _revision_marker(user_id, period_days, locale)
    previous = _LAST_SEEN_REVISION.get(marker)
    if previous is None:
        reason = "first_seen"
    elif previous != revision:
        reason = "data_changed"
    else:
        reason = "artifact_missing"
    logger.info(
        "report.cache_miss",
        extra={
            "period_days": period_days,
            "locale": locale,
            "reason": reason,
            "revision": revision[:12],
            "previous_revision": (previous or "")[:12],
        },
    )


def _invalidate_report_cache_sync(user_id: int) -> int:
    cache_root = Path(settings.upload_dir)
    cache_dir = cache_root / str(int(user_id)) / "report-cache"
    removed = 0
    try:
        # SECOPS12 (audit 2026-09-23, V5-C): artefakt se ukládá jako
        # `<uid>/report-cache/<digest>.bin` (`_report_cache_path` prefix
        # `u<uid>-` odřízne) — dřív se tu hledalo `u<uid>-*.bin` a nesmazalo se
        # NIC. Adresář je per-uživatel ⇒ všechno `*.bin` v něm je jeho.
        for path in cache_dir.glob("*.bin"):
            try:
                path.unlink(missing_ok=True)
                removed += 1
            except OSError:
                logger.warning("GB-024: report cache unlink failed", exc_info=True)
        # S-02 keys did not encode user ownership, so targeted invalidation is
        # impossible. Remove all legacy plaintext .html artifacts fail-safe.
        for path in (cache_root / "report-cache").glob("*.html"):
            try:
                path.unlink(missing_ok=True)
                removed += 1
            except OSError:
                logger.warning("GB-024: legacy report cache unlink failed", exc_info=True)
    except OSError:
        logger.warning("GB-024: report cache invalidation failed", exc_info=True)
    return removed


async def invalidate_report_cache(user_id: int) -> int:
    """Delete every cached PHI report artifact for one account."""
    return await asyncio.to_thread(_invalidate_report_cache_sync, user_id)


def _purge_expired_report_cache_sync() -> None:
    cache_root = Path(settings.upload_dir)
    cutoff = datetime.now(timezone.utc).timestamp() - _REPORT_CACHE_TTL_SECONDS
    try:
        for path in cache_root.glob("*/report-cache/*.bin"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except (FileNotFoundError, OSError):
                continue
        # All pre-GB-024 cache artifacts are plaintext and must not survive.
        for path in (cache_root / "report-cache").glob("*.html"):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                continue
    except OSError:
        logger.warning("GB-024: report cache TTL purge failed", exc_info=True)


async def _build_report_artifact(
    rt: ReportToken, locale: str, db: AsyncSession,
    job: "report_jobs.ReportJob | None" = None,
) -> str:
    from routers.export_report import get_agp_data_internal, get_report_data_internal

    def _phase(name: str) -> None:
        # AUD8-015: hlaseni faze pro stranku "probiha generovani". Job je
        # volitelny, aby se builder dal volat i z testu/skriptu bez fronty.
        if job is not None:
            job.set_phase(name)

    _phase("data")
    # ⭐ 2026-09-09: co pacient z TOHOTO exportu vynechal, nese token
    # (report se staví až tady, ne při generate) — NULL = beze změny.
    data = await get_report_data_internal(
        rt.user_id, rt.period_days, db, locale=locale,
        excluded_sources=getattr(rt, "excluded_sources", None))
    _phase("agp")
    # ⭐ R08 (audit 2026-09-23, V3-A kontrakt → V3-B): AGP PŘESNĚ z období
    # reportu (half-open [period_from, period_to), arbitráž CGM pro totéž okno).
    # Dřív `teď − (days + 1)` bez horní meze ⇒ graf obsahoval i dnešní
    # rozběhnutý den a kus dne navíc a neseděl na TIR/GMI nad ním.
    agp = await get_agp_data_internal(
        rt.user_id, rt.period_days, db,
        period_from=datetime.fromisoformat(data.period_from),
        period_to=datetime.fromisoformat(data.period_to),
    )

    # ⭐⭐ V2c-7 (V3-B): ISF po blocích = TENTÝŽ odhad, se kterým počítá návrh
    # dávky (`isf_service.odhad_isf`, k okamžiku konce období). Selhání ⛔
    # neshodí report a zaloguje se. ⭐ B24.3 (3. 10. 2026): ⛔ žádný návrat
    # ke snímkům — `isf_timeline` z buildu je taky jen z `isf_service`
    # (`export_report.isf_z_odhadu_b243`); když selže i tam, sekce napíše
    # „ISF se nepodarilo vypocitat" bez čísel.
    try:
        from services import isf_service
        # SAVEPOINT: chyba dotazu nesmí otrávit transakci pro zbytek buildu.
        async with db.begin_nested():
            _odhad = await isf_service.odhad_isf(
                db, rt.user_id, k_okamziku=datetime.fromisoformat(data.period_to))
        if isinstance(data.advanced, dict):
            data.advanced["isf_odhad"] = isf_odhad_pro_report(_odhad)
    except Exception:
        logger.exception("V2c-7: isf_service.odhad_isf pro report selhal — ISF sekce z isf_timeline buildu (B24.3)")

    # M320: trend snapshots are optional; their failure must not hide report.
    _phase("history")
    snapshots: list = []
    try:
        result = await db.execute(
            select(ReportSnapshot)
            .where(
                ReportSnapshot.user_id == rt.user_id,
                ReportSnapshot.period_days == rt.period_days,
            )
            .order_by(ReportSnapshot.generated_at.desc())
            .limit(12)
        )
        snapshots = list(reversed(result.scalars().all()))
    except Exception:
        logger.exception("M320: nacteni report snapshotu selhalo — sekce se skryje")

    # AUD8-015: _build_html je CISTA funkce bez DB (jen formatovani + json.dumps
    # nad uz spoctenymi daty), takze se da bez rizika pustit v thread poolu.
    # Namereno ~80 ms na 90dennim reportu — samo o sobe malo, ale je to posledni
    # souvisly CPU blok v ceste a offload je zdarma. run_cpu kopiruje contextvars
    # (timezone/locale reportu), takze vystup je identicky.
    _phase("render")
    return await report_jobs.run_cpu(
        _build_html,
        data,
        agp,
        expires_str=_EXPIRES_PLACEHOLDER,
        remaining_str=_REMAINING_PLACEHOLDER,
        snapshots=snapshots,
        locale=locale,
    )


async def _lookup_cached_report(
    rt: ReportToken, locale: str, db: AsyncSession,
    *, purge: bool = True, log_miss: bool = True,
) -> tuple[str, str, str | None]:
    """Spocitej klic cache a zkus z ni precist hotovy artefakt. NIC nestavi.

    Vraci ``(cache_key, data_revision, artifact | None)``.

    Vydeleno z ``_get_or_build_report_artifact`` (2026-08-04), aby stejnou
    "nahlednuti do cache" cestou mohla jit i predstranka a jeji doptavani na
    stav — bez rizika, ze by nekde vznikl DRUHY, jinak pocitany klic.

    ``purge``/``log_miss`` se vypinaji pro doptavani na stav: to bezi kazdych par
    sekund a nesmi ani prochazet cely cache strom, ani zaplavit provozni log
    hlaskou ``report.cache_miss`` (ta ma zustat udalosti "zacal se stavet").
    """
    if purge:
        await asyncio.to_thread(_purge_expired_report_cache_sync)
    data_revision = await _report_data_revision(rt.user_id, db)
    window_key = await _report_window_key(rt.user_id, db)
    cache_key = _report_cache_key(
        rt.user_id, rt.period_days, locale, data_revision, window_key,
        # ⭐ 2026-09-09: vynechané zdroje jsou součástí identity artefaktu
        excluded=getattr(rt, "excluded_sources", None))
    cached = await _read_cached_artifact(cache_key)
    if cached is not None:
        _note_revision(rt.user_id, rt.period_days, locale, data_revision)
    elif log_miss:
        # 2026-08-04: MISS se loguje i s DUVODEM. Bez toho neslo z provoznich logu
        # poznat, jestli se report stavi znovu proto, ze se zmenila data (spravne),
        # nebo proto, ze se artefakt neulozil (chyba). Neobsahuje PHI — jen otisky.
        _log_cache_miss(rt.user_id, rt.period_days, locale, data_revision)
    return cache_key, data_revision, cached


async def _get_or_build_report_artifact(
    rt: ReportToken, locale: str, db: AsyncSession,
) -> tuple[str, str]:
    """Return (artifact, HIT|MISS), coalescing concurrent cache misses."""
    cache_key, data_revision, cached = await _lookup_cached_report(rt, locale, db)
    if cached is not None:
        return cached, "HIT"

    lock = _REPORT_CACHE_LOCKS.setdefault(cache_key, asyncio.Lock())
    async with lock:
        # Another request may have completed the artifact while we waited.
        cached = await _read_cached_artifact(cache_key)
        if cached is not None:
            _note_revision(rt.user_id, rt.period_days, locale, data_revision)
            return cached, "HIT"
        # AUD7-015 + AUD8-015: bound concurrent HEAVY renders. Cache HITs return
        # above and never reach here, so only genuine (miss) generation is
        # limited. Soubeznost je dal max REPORT_MAX_CONCURRENT_RENDERS (1);
        # navic je pred nim kratka fronta (REPORT_MAX_QUEUED_RENDERS /
        # REPORT_QUEUE_WAIT_SECONDS). Az kdyz je plna i ta, poleti ReportBusyError
        # — nove i se stavem bezicicho buildu pro hlasku uzivateli.
        #
        # Souběžná zadost o TYZ report (stejny cache_key) se sem VUBEC nedostane:
        # ceka na `lock` vys a po dobehnuti prvniho buildu si precte hotovou
        # cache (HIT). Druhy vypocet tedy nikdy nevznikne — viz test
        # tests/test_report_perf_aud8_015.py::
        #   test_concurrent_requests_for_same_report_build_once.
        async with report_jobs.render_slot(
            rt.user_id, rt.period_days, locale,
        ) as job:
            artifact = await _build_report_artifact(rt, locale, db, job=job)
            # Close revoke/account-delete race: a report that started just before
            # deletion must not recreate the already removed user cache directory.
            token_still_valid = await db.scalar(
                select(ReportToken.id).where(
                    ReportToken.id == rt.id,
                    ReportToken.user_id == rt.user_id,
                    ReportToken.expires_at > datetime.now(timezone.utc),
                    ReportToken.revoked_at.is_(None),
                )
            )
            job.set_phase("store")
            if token_still_valid is not None:
                await _write_cached_artifact(cache_key, artifact)
                _note_revision(rt.user_id, rt.period_days, locale, data_revision)

    # Bound lock bookkeeping. Never evict a lock held by an active builder.
    if len(_REPORT_CACHE_LOCKS) > 1024:
        for key, candidate in list(_REPORT_CACHE_LOCKS.items()):
            if key != cache_key and not candidate.locked():
                _REPORT_CACHE_LOCKS.pop(key, None)
                if len(_REPORT_CACHE_LOCKS) <= 768:
                    break
    return artifact, "MISS"


# ══════════════════════════════════════════════════════════════════════════════
# GB-REP-PRELOAD (2026-08-04): build NA POZADI + predstranka
# ══════════════════════════════════════════════════════════════════════════════

def _note_prepare_error(cache_key: str, reason: str) -> None:
    """Zapamatuj si, ze posledni pokus o build na pozadi neprosel (bez PHI)."""
    if len(_REPORT_PREPARE_ERRORS) > _REPORT_PREPARE_ERRORS_MAX:
        _REPORT_PREPARE_ERRORS.clear()
    _REPORT_PREPARE_ERRORS[cache_key] = reason


async def _prepare_report_in_background(
    token_id: int, locale: str, cache_key: str,
) -> None:
    """Postav report mimo request. Vysledek jde VYHRADNE do cache.

    BEZPECNOST: uloha dostane jen ``token_id`` (cislo z DB), NIKDY samotny bearer
    token. Platnost tokenu se overuje ZNOVU tady (expirace + revokace) i podruhe
    uvnitr ``_get_or_build_report_artifact`` tesne pred zapisem do cache — mezi
    otevrenim odkazu a dopoctenim se totiz odkaz muze stihnout zneplatnit.

    STABILITA: bezi pres tentyz ``report_jobs.render_slot`` jako drive request,
    takze soubeznost tezkych renderu se NEZVYSUJE (default 1) a CPU zatez je
    stejna jako pred zmenou. Vyjimka nesmi propadnout do event loopu jako
    "Task exception was never retrieved" — proto siroky except na konci.
    """
    from database import AsyncSessionLocal

    reason: str | None = None
    try:
        async with public_report_timeout():
            async with AsyncSessionLocal() as db:
                rt = await db.get(ReportToken, token_id)
                now = datetime.now(timezone.utc)
                if (rt is None or rt.revoked_at is not None
                        or rt.expires_at is None or rt.expires_at <= now):
                    # Odkaz mezitim vyprsel/byl revokovan → NIC nepocitat.
                    logger.info("report.prepare_skipped_invalid_token")
                    return
                for attempt in range(_REPORT_PREPARE_BUSY_RETRIES):
                    try:
                        await _get_or_build_report_artifact(rt, locale, db)
                        return
                    except ReportBusyError:
                        # Slot drzi CIZI report. To neni chyba — chvili pockej.
                        if attempt == _REPORT_PREPARE_BUSY_RETRIES - 1:
                            reason = "busy"
                            break
                        await asyncio.sleep(_REPORT_PREPARE_BUSY_BACKOFF_S)
    except asyncio.CancelledError:
        # Shutdown workeru — nesmi se hlasit jako selhani reportu.
        raise
    except ReportTimeoutError:
        reason = "timeout"
        logger.warning("report.prepare_timeout", exc_info=True)
    except Exception:
        reason = "failed"
        logger.exception("report.prepare_failed")
    finally:
        if reason:
            _note_prepare_error(cache_key, reason)


def _schedule_report_build(
    token_id: int, locale: str, cache_key: str,
) -> bool:
    """Zajisti, ze pro tenhle report bezi (prave jedna) uloha na pozadi.

    Deduplikace je na ``cache_key``, takze deset otevrenych zalozek = jeden
    vypocet. Vraci True, kdyz se prave ted nova uloha zalozila.
    """
    existing = _REPORT_PREPARE_TASKS.get(cache_key)
    if existing is not None and not existing.done():
        _REPORT_PREPARE_KEYS[token_id] = cache_key
        return False
    running = sum(1 for t in _REPORT_PREPARE_TASKS.values() if not t.done())
    if running >= _REPORT_PREPARE_MAX_TASKS:
        # Strop kapacity — viz _REPORT_PREPARE_MAX_TASKS. Zkusi se pri dalsim
        # tiku doptavani; ctenar zatim vidi pravdive "čekáme na kapacitu".
        logger.info("report.prepare_deferred_capacity")
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:  # pragma: no cover — mimo event loop (testy/skripty)
        return False
    task = loop.create_task(
        _prepare_report_in_background(token_id, locale, cache_key))
    _REPORT_PREPARE_TASKS[cache_key] = task
    _REPORT_PREPARE_KEYS[token_id] = cache_key

    def _cleanup(done: asyncio.Task, key: str = cache_key,
                 tid: int = token_id) -> None:
        if _REPORT_PREPARE_TASKS.get(key) is done:
            _REPORT_PREPARE_TASKS.pop(key, None)
        if _REPORT_PREPARE_KEYS.get(tid) == key:
            _REPORT_PREPARE_KEYS.pop(tid, None)

    task.add_done_callback(_cleanup)
    return True


def _running_prepare_task(token_id: int) -> asyncio.Task | None:
    """Bezi PRAVE TED uloha pro tenhle odkaz? (bez jedineho dotazu do DB)"""
    key = _REPORT_PREPARE_KEYS.get(token_id)
    if not key:
        return None
    task = _REPORT_PREPARE_TASKS.get(key)
    if task is None or task.done():
        return None
    return task


# Faze buildu -> veta, kterou uvidi ctenar predstranky.
#
# ⚠️ Hlasky NELZOU: kazda odpovida SKUTECNE fazi, kterou hlasi bezici job
# (``report_jobs.PHASES``, nastavuje ji sam builder pres ``job.set_phase``).
# Kdyz zadny job jeste nebezi, pouzije se neutralni "Připravujeme podklady",
# ktera plati vzdy. Zadna procenta se nezobrazuji — odhad z prumeru by byl
# vymysl; misto toho bezi neurcity ukazatel a PRAVDIVY pocet uplynulych sekund.
# Formulace jsou NEOSOBNI (odkaz cte i osetrujici lekarka, ne jen majitel).
_PREPARE_PHASE_TEXT_CS: dict[str, str] = {
    "queued": "Čekáme na volnou kapacitu serveru",
    "data": "Načítáme data z CGM a inzulinového pera",
    "agp": "Skládáme denní profil glykémie (AGP)",
    "history": "Přidáváme srovnání s předchozími reporty",
    "render": "Připravujeme vzhled a grafy",
    "store": "Dokončujeme a odesíláme report",
}
_PREPARE_PHASE_TEXT_EN: dict[str, str] = {
    "queued": "Waiting for free server capacity",
    "data": "Loading CGM and insulin data",
    "agp": "Building the daily glucose profile (AGP)",
    "history": "Adding comparison with previous reports",
    "render": "Preparing layout and charts",
    "store": "Finishing and sending the report",
}
_PREPARE_PHASE_FALLBACK_CS = "Připravujeme podklady reportu"
_PREPARE_PHASE_FALLBACK_EN = "Preparing the report data"


def _prepare_phase_message(status: dict | None, czech: bool) -> str:
    """Pravdiva veta o tom, co se prave deje (nebo neutralni fallback)."""
    if not status:
        return _PREPARE_PHASE_FALLBACK_CS if czech else _PREPARE_PHASE_FALLBACK_EN
    if not status.get("same_report", True):
        # Bezi CIZI report; nas jeste ne. Rikat "nacitame data" by byla lez.
        return ("Čekáme na volnou kapacitu serveru" if czech
                else "Waiting for free server capacity")
    table = _PREPARE_PHASE_TEXT_CS if czech else _PREPARE_PHASE_TEXT_EN
    fallback = _PREPARE_PHASE_FALLBACK_CS if czech else _PREPARE_PHASE_FALLBACK_EN
    return table.get(status.get("phase") or "", fallback)


def _expiry_strings(
    rt: ReportToken, locale: str, tz=None,
) -> tuple[str, str]:
    """Text „Report vyprší: …" + zbývající čas.

    C9 (2026-08-26): platnost odkazu je TŘETÍ místo v reportu, kde se člověku
    tiskne konkrétní datum a čas — a jediné, které se tisklo v UTC (aspoň to
    bylo poctivě označené). Teď jde do stejné zóny jako zbytek reportu (zóna
    pacienta). Zóna se předává EXPLICITNĚ, ne přes ``_report_tz_var``: tenhle
    text se dosazuje až PO cache (``_materialize_report_artifact``), takže při
    cache HIT žádný build zónu do contextvaru nenastavil a razítko by se
    lišilo HIT vs. MISS. ``tz=None`` → Europe/Prague (fail-safe).

    Zkratka zóny (``%Z`` → CET/CEST) zůstává v textu, aby čas nebyl
    dvojznačný, stejně jako dřív bylo „UTC".
    """
    tr = translator(locale)
    _tz = tz if tz is not None else safe_zoneinfo(None)
    seconds = max(0, int((rt.expires_at - datetime.now(timezone.utc)).total_seconds()))
    days, remainder = divmod(seconds, 86_400)
    hours, remainder = divmod(remainder, 3_600)
    minutes = remainder // 60
    _exp_at = rt.expires_at
    if _exp_at.tzinfo is None:  # pojistka: legacy naivní hodnota = UTC
        _exp_at = _exp_at.replace(tzinfo=timezone.utc)
    expires = _exp_at.astimezone(_tz).strftime("%d.%m.%Y %H:%M %Z")
    if days:
        remaining = tr(
            "report.remaining.days", days=days, hours=hours, minutes=minutes)
    elif hours:
        remaining = tr(
            "report.remaining.hours", hours=hours, minutes=minutes)
    else:
        remaining = tr("report.remaining.minutes", minutes=minutes)
    return expires, remaining


def _materialize_report_artifact(
    artifact: str, rt: ReportToken, locale: str, tz=None,
) -> str:
    expires, remaining = _expiry_strings(rt, locale, tz=tz)
    return artifact.replace(_EXPIRES_PLACEHOLDER, expires).replace(
        _REMAINING_PLACEHOLDER, remaining)


def _report_response_headers(markup: str, locale: str, cache_status: str) -> dict[str, str]:
    digest = hashlib.sha256(markup.encode("utf-8")).hexdigest()
    return {
        "ETag": f'"{digest}"',
        # Bearer URL exposes PHI: allow only a private browser cache and force
        # revalidation. Never permit shared proxy/CDN caching.
        "Cache-Control": "private, no-cache, max-age=0, must-revalidate",
        "Vary": "Accept-Language",
        "Content-Language": locale,
        "X-Report-Cache": cache_status,
        "X-Content-Type-Options": "nosniff",
    }


def _etag_matches(request: Request, etag: str) -> bool:
    supplied = request.headers.get("if-none-match", "")
    for candidate in supplied.split(","):
        value = candidate.strip()
        if value == "*":
            return True
        if value.startswith("W/"):
            value = value[2:].strip()
        if value == etag:
            return True
    return False


def _report_busy_response(
    request: Request, locale: str, status: dict | None,
) -> Response:
    """AUD8-015: odpoved "report se generuje" — se stavem, ne holym kodem.

    Prohlizec (Accept: text/html) dostane malou stranku: od kdy build bezi, v
    jake je fazi, kolik je hotovo a za jak dlouho to obvykle konci; stranka se
    sama obnovi, takze uzivatel nemusi nic delat. Strojovy klient dostane JSON
    se STEJNYMI poli (mobil si tim muze rict totez vlastnim UI).

    HTTP kod zustava 503 + Retry-After — presne jako pred AUD8-015, aby se
    nezmenilo chovani mobilu, nginx logu ani monitoringu. Meni se jen TELO.
    Stav neobsahuje zadna klinicka data (jen casy a delku obdobi).
    """
    czech = locale.startswith("cs")
    # 2026-08-04: casy a % se ukazuji JEN kdyz patri TOMUTO reportu. Kdyz slot
    # drzi report jineho pacienta, `report_jobs.current_status` uz jeho casy
    # nevraci (nemame co prozrazovat) — a hlavne by veta "běží od 21:00, hotovo
    # z 27 %" byla o CIZI praci, tedy lez.
    if status is not None and not status.get("same_report", True):
        status = {"running": True, "same_report": False,
                  "phase_cs": "Čeká na volnou kapacitu serveru",
                  "phase_en": "Waiting for free server capacity"}
    eta = (status or {}).get("eta_s")
    retry_after = 10
    if isinstance(eta, int) and eta > 0:
        retry_after = max(5, min(30, eta))

    if status:
        pct = status.get("percent")
        typical = status.get("typical_s")
        started_hhmm = status.get("started_hhmm")
        if czech:
            headline = "Report se právě generuje"
            lines = [_esc(status.get("phase_cs") or "Pracuji na tom")]
            if started_hhmm:
                lines.insert(0, f"Běží od <strong>{_esc(started_hhmm)}</strong>"
                                f" (už {int(status.get('elapsed_s') or 0)} s).")
            if typical:
                lines.append(f"Obvykle to trvá zhruba {int(typical)} s.")
            if not status.get("same_report", True):
                # ⭐ F1-4 (majitel 7. 10. 2026 „c"): čekací stránka VYKÁ
                # (dřív „tvůj přijde", „nemusíš nic dělat").
                lines.append("Zrovna se dokončuje jiný report — váš přijde hned po něm.")
            foot = ("Stránka se sama obnoví, nemusíte nic dělat. "
                    "Report se počítá jen jednou — víc otevřených záložek "
                    "další výpočet nespustí.")
            pct_txt = f"Hotovo z {pct} %" if isinstance(pct, int) else "Počítám…"
        else:
            headline = "The report is being generated"
            lines = [_esc(status.get("phase_en") or "Working on it")]
            if started_hhmm:
                lines.insert(0, f"Started at <strong>{_esc(started_hhmm)}</strong>"
                                f" ({int(status.get('elapsed_s') or 0)} s ago).")
            if typical:
                lines.append(f"It usually takes about {int(typical)} s.")
            if not status.get("same_report", True):
                lines.append("Another report is finishing first — yours starts right after.")
            foot = ("This page refreshes itself. The report is computed only "
                    "once, extra tabs do not start a second run.")
            pct_txt = f"{pct} % done" if isinstance(pct, int) else "Computing…"
        bar_pct = pct if isinstance(pct, int) else 0
    else:
        # Zavod: build dobehl mezi vyhozenim vyjimky a stavbou odpovedi.
        if czech:
            headline = "Report se právě generuje"
            lines = ["Server je chvíli zaneprázdněný."]
            foot = "Stránka se sama obnoví."
            pct_txt = "Počítám…"
        else:
            headline = "The report is being generated"
            lines = ["The server is busy for a moment."]
            foot = "This page refreshes itself."
            pct_txt = "Computing…"
        bar_pct = 0

    payload = {
        "detail": (
            "Report se právě generuje. Stránka se sama obnoví."
            if czech else
            "The report is being generated. This page refreshes itself."
        ),
        "status": status or {"running": False},
    }
    headers = {"Retry-After": str(retry_after), "Cache-Control": "no-store"}

    accept = request.headers.get("accept", "")
    if "text/html" not in accept and "*/*" not in accept:
        from fastapi.responses import JSONResponse
        return JSONResponse(payload, status_code=503, headers=headers)

    body = "".join(f"<p>{line}</p>" for line in lines)
    markup = (
        f'<!DOCTYPE html><html lang="{_esc(locale)}"><head><meta charset="UTF-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="refresh" content="{retry_after}">'
        f'<title>{_esc(headline)}</title><style>'
        'body{font-family:system-ui,sans-serif;display:flex;align-items:center;'
        'justify-content:center;min-height:100vh;margin:0;background:#f5f5f5}'
        '.card{background:#fff;border-radius:16px;padding:32px;max-width:460px;'
        'text-align:center;box-shadow:0 4px 20px rgba(0,0,0,.1)}'
        'h2{color:#1A237E;margin:8px 0 16px}p{color:#555;line-height:1.6;margin:6px 0}'
        '.bar{height:10px;border-radius:6px;background:#E3E6F0;overflow:hidden;margin:18px 0 8px}'
        '.fill{height:100%;background:#1565C0;transition:width .4s}'
        '.pct{font-weight:700;color:#1565C0}'
        '.foot{font-size:12px;color:#888;margin-top:18px}</style></head><body>'
        f'<div class="card"><div style="font-size:40px">&#9203;</div>'
        f'<h2>{_esc(headline)}</h2>{body}'
        f'<div class="bar"><div class="fill" style="width:{int(bar_pct)}%"></div></div>'
        f'<div class="pct">{_esc(pct_txt)}</div>'
        f'<p class="foot">{_esc(foot)}</p></div></body></html>'
    )
    return HTMLResponse(content=markup, status_code=503, headers=headers)


# ── Znackova slupka predstranky a chybovych stranek ──────────────────────────
#
# Barvy i pismo jsou PREVZATE z hotoveho reportu (``_build_html``), aby na sebe
# obe stranky navazovaly: indigo #1A237E -> modra #1565C0 v gradientu hlavicky,
# svetle #E3F2FD pro plochy, system-ui font stack. Vsechno je INLINE — zadne
# CDN, zadny externi obrazek, zadny font z internetu: report je PHI dokument a
# musi se vykreslit i bez pripojeni k cemukoli tretimu.
_SHELL_CSS = """*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{min-height:100vh;background:#eef1f7;color:#333;padding:24px;
font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;
display:flex;align-items:center;justify-content:center}
.card{width:100%;max-width:540px;background:#fff;border-radius:16px;overflow:hidden;
box-shadow:0 10px 40px rgba(26,35,126,.15)}
.hd{background:linear-gradient(135deg,#1A237E,#1565C0);color:#fff;padding:22px 28px}
.wm{font-size:26px;font-weight:800;letter-spacing:-1px;line-height:1}
.ws{font-size:12px;opacity:.85;margin-top:5px}
.bd{padding:26px 28px}
.row{display:flex;align-items:flex-start;gap:16px}
.sp{width:34px;height:34px;flex:0 0 34px;border-radius:50%;margin-top:2px;
border:3px solid #E3F2FD;border-top-color:#1565C0;animation:gbspin 1s linear infinite}
@keyframes gbspin{to{transform:rotate(360deg)}}
h1{font-size:19px;font-weight:700;color:#1A237E;margin:0;line-height:1.35}
.sub{font-size:13.5px;color:#5a6472;margin:6px 0 0;line-height:1.6}
.bar{height:6px;border-radius:4px;background:#E3F2FD;overflow:hidden;
margin:22px 0 12px;position:relative}
.bar i{position:absolute;top:0;height:100%;width:38%;border-radius:4px;
background:linear-gradient(90deg,#1A237E,#1565C0);animation:gbslide 1.7s ease-in-out infinite}
@keyframes gbslide{0%{left:-40%}100%{left:102%}}
.phase{font-size:13.5px;font-weight:600;color:#1565C0;min-height:20px;line-height:1.45}
.el{font-size:11.5px;color:#9aa3b0;margin-top:4px}
.note{margin-top:22px;padding:12px 15px;background:#f6f8fd;border-left:3px solid #90CAF9;
border-radius:0 8px 8px 0;font-size:12.5px;color:#5a6472;line-height:1.65}
.warn{margin-top:20px;padding:14px 16px;background:#FFF3E0;border:1px solid #FFE0B2;
border-radius:10px;font-size:13px;color:#E65100;line-height:1.65}
.btn{display:inline-block;margin-top:12px;background:#1565C0;color:#fff;border:0;
border-radius:8px;padding:10px 20px;font-size:13.5px;font-weight:600;cursor:pointer;
text-decoration:none;font-family:inherit}
.btn:hover{background:#0D47A1}
.ft{padding:12px 28px;background:#fafbfe;border-top:1px solid #eef1f7;font-size:11px;
color:#9aa3b0;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
#gb-err{display:none}
@media (prefers-reduced-motion:reduce){.sp{animation:none}.bar i{animation:none;width:100%;left:0}}
@media (max-width:480px){.bd{padding:22px 20px}.hd{padding:20px}}"""


def _shell_page(
    *, locale: str, title: str, head_extra: str = "", body: str,
    footer_left: str, footer_right: str, body_extra: str = "",
) -> str:
    """Jedna znackova slupka pro predstranku i chybove stranky.

    ``title`` je NEUTRALNI a nikdy neobsahuje token ani nic o pacientovi —
    projevi se v zalozce prohlizece, v historii a pri sdileni obrazovky.
    """
    return (
        f'<!DOCTYPE html><html lang="{_esc(locale)}"><head><meta charset="UTF-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        # Odkaz nese PHI: zadne indexovani, zadny odchozi Referer.
        f'<meta name="robots" content="noindex,nofollow,noarchive">'
        f'<meta name="referrer" content="no-referrer">'
        f'<meta name="color-scheme" content="light">'
        f'<title>{_esc(title)}</title>{head_extra}'
        f'<style>{_SHELL_CSS}</style></head><body>'
        f'<div class="card"><div class="hd"><div class="wm">GlucoBite</div>'
        f'<div class="ws">{_esc(footer_left)}</div></div>'
        f'<div class="bd">{body}</div>'
        f'<div class="ft"><span>{_esc(footer_right)}</span>'
        f'<span>Report v{REPORT_VERSION}</span></div></div>{body_extra}</body></html>'
    )


# JS predstranky. Zamerne bez frameworku a bez jedineho externiho pozadavku.
#
# ⚠️ TOKEN: skript ho NIKDY nevypisuje ani neuklada. Adresu doptavani si sklada
# z ``location.pathname`` (token uz v adresnim radku je — nikam se nekopiruje),
# fetch bezi s ``referrerPolicy:'no-referrer'`` a ``credentials:'omit'``.
_PREPARE_JS = r"""(function(){
var P=document.getElementById('gb-phase'),E=document.getElementById('gb-el'),
X=document.getElementById('gb-err'),B=document.getElementById('gb-box');
var url=location.pathname.replace(/\/+$/,'')+'/status';
var base=parseInt(P.getAttribute('data-elapsed')||'0',10)||0;
var t0=Date.now(),delay=1200,started=Date.now(),MAX=6*60*1000,cs=CSFLAG;
function tick(){var s=base+Math.round((Date.now()-t0)/1000);
E.textContent=cs?('příprava běží '+s+' s'):('running for '+s+' s');}
setInterval(tick,1000);tick();
function stop(msg){B.style.display='none';X.style.display='block';
document.getElementById('gb-errtxt').textContent=msg;}
function poll(){
if(Date.now()-started>MAX){stop(cs?'Příprava trvá déle než obvykle. Zkuste prosím stránku načíst znovu.':'This is taking longer than usual. Please reload the page.');return;}
fetch(url,{credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer',
headers:{'Accept':'application/json'}})
.then(function(r){if(r.status===429){var e=new Error('rl');e.slow=1;throw e;}
if(!r.ok)throw new Error('http');return r.json();})
.then(function(d){
if(d.state==='ready'){location.reload();return;}
if(d.state==='failed'){stop(d.message||(cs?'Report se teď nepodařilo připravit.':'The report could not be prepared right now.'));return;}
if(d.message){P.textContent=d.message;}
if(typeof d.elapsed_s==='number'){base=d.elapsed_s;t0=Date.now();tick();}
delay=Math.min(5000,delay+900);setTimeout(poll,delay);})
.catch(function(e){delay=(e&&e.slow)?20000:Math.min(15000,delay*2);
setTimeout(poll,delay);});}
setTimeout(poll,900);})();"""


def _report_pending_response(
    request: Request, locale: str, status: dict | None,
) -> Response:
    """GB-REP-PRELOAD: "Report připravujeme" — vraci se OKAMZITE pri cache MISS.

    Zadna PHI: ani jmeno, ani jedina hodnota, ani delka obdobi. Jen neutralni
    text, znacka a PRAVDIVA informace o fazi vypoctu.

    HTTP 202 Accepted (ne 503): request je prijaty a prace bezi — z pohledu
    monitoringu a nginx logu to neni vypadek. Puvodni 503 vetev
    (``_report_busy_response``) zustava netknuta pro pripad zahlceni fronty.
    """
    czech = locale.startswith("cs")
    phase = _prepare_phase_message(status, czech)
    # Pocitadlo sekund smi vychazet JEN z behu TOHOTO reportu. Cizi beh by
    # ukazal "příprava běží 40 s" o praci nekoho jineho — tedy nepravdu.
    elapsed = 0
    if status and status.get("same_report", True):
        elapsed = int(status.get("elapsed_s") or 0)
    if czech:
        title = "GlucoBite — připravujeme report"
        headline = "Připravujeme váš report"
        # ⚠️ Zamerne BEZ konkretniho cisla: build trva radove sekundy, u delsich
        # obdobi (90 dni) i podstatne dele. Slib "do 10 s" by se nedal dodrzet.
        sub = ("Načítáme data ze senzoru, dopočítáváme hodnoty a skládáme grafy. "
               "U delších období to chvíli trvá.")
        note = ("Stránka se aktualizuje sama — nemusíte nic dělat ani nic mačkat. "
                "Jakmile je report hotový, zobrazí se zde. "
                "Počítá se jen jednou; další otevření tohoto odkazu je okamžité.")
        noscript = ("Stránka se sama načte znovu za několik sekund. "
                    "Pokud se nic nestane, načtěte ji prosím ručně.")
        foot_l = "Zabezpečený odkaz na report"
        foot_r = "Data se nepočítají znovu při každém otevření"
        err_btn = "Zkusit znovu"
    else:
        title = "GlucoBite — preparing the report"
        headline = "Preparing your report"
        sub = ("Loading sensor data, computing the metrics and building the "
               "charts. Longer periods také a little while.")
        note = ("This page updates itself — there is nothing to click. "
                "The report appears here as soon as it is ready. "
                "It is computed only once; opening this link again is instant.")
        noscript = ("The page reloads itself in a few seconds. "
                    "If nothing happens, please reload it manually.")
        foot_l = "Secure report link"
        foot_r = "The data is not recomputed on every open"
        err_btn = "Try again"

    body = (
        f'<div id="gb-box"><div class="row"><div class="sp"></div><div>'
        f'<h1>{_esc(headline)}</h1><p class="sub">{_esc(sub)}</p></div></div>'
        f'<div class="bar"><i></i></div>'
        f'<div class="phase" id="gb-phase" role="status" aria-live="polite" '
        f'data-elapsed="{elapsed}">{_esc(phase)}</div>'
        f'<div class="el" id="gb-el"></div>'
        f'<div class="note">{_esc(note)}</div>'
        f'<noscript><div class="note">{_esc(noscript)}</div></noscript></div>'
        f'<div id="gb-err"><div class="warn"><span id="gb-errtxt"></span></div>'
        f'<button class="btn" onclick="location.reload()">{_esc(err_btn)}</button></div>'
    )
    # BEZ JS: obnovu zaridi meta refresh. Je zamerne AZ v <noscript>, aby s
    # povolenym JS neprerusil doptavani uprostred vypoctu.
    head_extra = '<noscript><meta http-equiv="refresh" content="7"></noscript>'
    markup = _shell_page(
        locale=locale, title=title, head_extra=head_extra, body=body,
        footer_left=foot_l, footer_right=foot_r,
        body_extra=(
            "<script>"
            + _PREPARE_JS.replace("CSFLAG", "true" if czech else "false")
            + "</script>"
        ),
    )
    return HTMLResponse(
        content=markup,
        status_code=202,
        headers={
            "Retry-After": "5",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Robots-Tag": "noindex, nofollow",
            "Content-Language": locale,
        },
    )


# Chybove stavy predstranky. Texty pise CLOVEK pro CLOVEKA (odkaz otevira i
# osetrujici lekarka) — zadny stack trace, zadny kod, vzdy s navodem CO DELAT.
_ERROR_TEXTS: dict[str, dict[str, tuple[str, str, str]]] = {
    "cs": {
        "not_found": (
            "GlucoBite — odkaz už není platný",
            "Odkaz na report už není platný",
            "Odkazy na report mají omezenou platnost a tento už vypršel, "
            "nebo ho pacient zrušil. Zdravotní data proto nejsou dostupná.<br><br>"
            "<strong>Co s tím:</strong> požádejte pacienta, aby v aplikaci "
            "GlucoBite vygeneroval nový odkaz a poslal vám ho. "
            "Trvá to chvilku a starý odkaz tím přestane platit.",
        ),
        "failed": (
            "GlucoBite — report se nepodařilo připravit",
            "Report se teď nepodařilo připravit",
            "Při sestavování reportu došlo k chybě na naší straně. "
            "Zdravotní data jsou v pořádku, jen se je teď nepodařilo zobrazit."
            "<br><br><strong>Co s tím:</strong> zkuste prosím načíst stránku "
            "znovu za minutu. Pokud se to bude opakovat, požádejte pacienta "
            "o nový odkaz.",
        ),
        "timeout": (
            "GlucoBite — příprava reportu trvá příliš dlouho",
            "Příprava reportu trvá déle než obvykle",
            "Report se nestihl sestavit v obvyklém čase. Data jsou v pořádku, "
            "server je jen momentálně vytížený.<br><br>"
            "<strong>Co s tím:</strong> zkuste prosím načíst stránku znovu "
            "za minutu. Rozpracovaný výpočet mezitím běží dál, takže "
            "další pokus bývá výrazně rychlejší.",
        ),
    },
    "en": {
        "not_found": (
            "GlucoBite — link no longer valid",
            "This report link is no longer valid",
            "Report links have a limited lifetime and this one has expired "
            "or was revoked by the patient.<br><br>"
            "<strong>What to do:</strong> ask the patient to generate a new "
            "link in the GlucoBite app and send it to you.",
        ),
        "failed": (
            "GlucoBite — the report could not be prepared",
            "The report could not be prepared",
            "Something went wrong while building the report. The health data "
            "itself is fine.<br><br><strong>What to do:</strong> please reload "
            "this page in a minutě. If it keeps failing, ask the patient for "
            "a new link.",
        ),
        "timeout": (
            "GlucoBite — the report is taking too long",
            "The report is taking longer than usual",
            "The report did not finish in the usual time; the server is busy."
            "<br><br><strong>What to do:</strong> please reload this page in "
            "a minutě. The computation keeps running, so the next attempt is "
            "usually much faster.",
        ),
    },
}


def _report_error_response(
    locale: str, kind: str, status_code: int, retry_after: int | None = None,
) -> Response:
    """Srozumitelna ceska (nebo anglicka) chybova stranka misto JSON ``detail``.

    ⚠️ Text NEROZLISUJE "token neexistuje" od "token vyprsel/byl revokovan" —
    utocnik se z nej tedy nedozvi nic o existenci cizich odkazu. HTTP kod
    zustava stejny jako drive (404/503/504), aby se nemenilo chovani nginx,
    monitoringu ani strojovych klientu.
    """
    czech = locale.startswith("cs")
    texts = _ERROR_TEXTS["cs" if czech else "en"]
    title, headline, body_html = texts.get(kind, texts["failed"])
    icon = "&#9888;&#65039;" if kind != "not_found" else "&#128274;"
    foot_l = "Zabezpečený odkaz na report" if czech else "Secure report link"
    foot_r = ("Žádná zdravotní data se nezobrazila" if czech
              else "No health data was shown")
    body = (
        f'<div class="row"><div style="font-size:30px;line-height:1">{icon}</div>'
        f'<div><h1>{_esc(headline)}</h1></div></div>'
        f'<div class="note" style="margin-top:18px">{body_html}</div>'
    )
    markup = _shell_page(
        locale=locale, title=title, body=body,
        footer_left=foot_l, footer_right=foot_r)
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, nofollow",
        "Content-Language": locale,
    }
    if retry_after:
        headers["Retry-After"] = str(retry_after)
    return HTMLResponse(content=markup, status_code=status_code, headers=headers)


def _wants_html_page(request: Request) -> bool:
    """Dostane tenhle klient HTML stranku, nebo puvodni strojovou odpoved?

    Zamerne PRISNE: jen ``text/html`` v ``Accept`` (tj. navigace v prohlizeci).
    ``*/*`` (curl, dio, skripty) sem NEPATRI — takovy klient by predstranku ani
    meta refresh neuměl pouzit, takze pro nej zustava PRESNE puvodni chovani:
    synchronni build a hotovy report / JSON chyba. Zadna regrese mimo prohlizec.
    """
    return "text/html" in request.headers.get("accept", "").lower()


# Hlavicky odpovedi o stavu. `no-store` je zasadni: mezi predstrankou a hotovym
# reportem nesmi stat zadna cache, jinak by se ctenar "zasekl" na starem stavu.
_STATUS_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
}


def _report_status_working(status: dict | None, locale: str) -> JSONResponse:
    """Odpoved "jeste pracujeme". Zadna PHI, zadna vymyslena procenta.

    Do tela jde jen PRAVDIVA veta o aktualni fazi, jeji klic a pocet uz
    uplynulych sekund. Kdyz o behu nic nevime, veta je neutralni ("Připravujeme
    podklady reportu") — plati vzdycky, takze se nelze splest.
    """
    payload: dict = {
        "state": "working",
        "message": _prepare_phase_message(status, locale.startswith("cs")),
    }
    # Faze a uplynuly cas jen z behu TOHOTO reportu — jinak by predstranka
    # ukazovala cizi praci jako svoji (a bylo by to i zbytecne prozrazeni).
    if status and status.get("same_report", True):
        payload["phase"] = status.get("phase")
        payload["elapsed_s"] = status.get("elapsed_s")
    return JSONResponse(payload, headers=dict(_STATUS_HEADERS))


@router.get("/report/{token}/status")
async def get_html_report_status(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _rl: None = Depends(public_report_status_rate_limit),
):
    """Stav pripravy reportu pro predstranku. Odpoved NEOBSAHUJE zadna PHI.

    BEZPECNOST — proc tohle neni obchvat niceho:
      * Token se overuje STEJNOU funkci ``_validate_token`` jako u reportu
        (SHA-256 hash, expirace, revokace). Neplatny/revokovany → 404, presne
        jako u reportu. Revokace se tedy obejit neda a stav se nikdy nevrati
        drive nez token projde kontrolou.
      * Rate limit: kbelik podle IP je TYZ a se STEJNYM limitem (60/min) jako u
        reportu — ochrana proti HADANI odkazu se tedy nemeni ani o kus. Vlastni
        (volnejsi) kbelik ma jen otisk PLATNEHO tokenu, aby doptavani nesnedlo
        limit, ktery patri samotnemu reportu. Podrobne oduvodneni viz
        ``middleware.rate_limit.public_report_status_rate_limit``.
      * Vraci JEN ``state``/``phase``/``elapsed_s`` — zadne jmeno, zadna hodnota,
        zadny kus reportu. Jako "oracle" tedy neprozradi nic nad ramec toho, co
        uz drzitel platneho tokenu vidi na samotnem reportu.
      * Audit ``report.viewed`` se tu ZAMERNE nezapisuje: predstranka ani stav
        neobsahuji zadna zdravotni data. Audit se poridi az v okamziku, kdy se
        skutecne odesle report (``_record_access`` v ``get_html_report``), takze
        se ani jedno DORUCENI PHI nedostane mimo audit — a soucasne se log
        nezaplevelí desitkami zaznamu za jedno otevreni.
    """
    locale = _jazyk_pred_overenim(request)
    try:
        async with public_report_timeout(_REPORT_STATUS_TIMEOUT_SECONDS):
            rt = await _validate_token(token, db, locale)
            locale = await _resolve_report_locale(rt, request, db)
            # ZKRATKA (uspora DB): kdyz pro tenhle odkaz PROKAZATELNE bezi
            # uloha, je "pracujeme" pravdive i bez cteni cache a bez otisku dat
            # (``union_all`` pres ~40 tabulek). Doptavani tak nezatezuje DB,
            # kterou v tu chvili potrebuji CGM a alarmove cesty. Az uloha
            # dobehne, jde se plnou cestou nize — zkratka nikdy nemuze zpusobit,
            # ze by se hotovy report neukazal (nejpozdeji pri dalsim tiku).
            if _running_prepare_task(rt.id) is not None:
                return _report_status_working(
                    report_jobs.current_status(rt.user_id, rt.period_days),
                    locale)
            cache_key, _revision, cached = await _lookup_cached_report(
                rt, locale, db, purge=False, log_miss=False)
    except ReportTimeoutError:
        # Doptavani nesmi shodit predstranku — rekne "pracujeme" a zkusi znovu.
        return _report_status_working(None, locale)

    czech = locale.startswith("cs")
    headers = dict(_STATUS_HEADERS)
    if cached is not None:
        return JSONResponse({"state": "ready"}, headers=headers)

    failure = _REPORT_PREPARE_ERRORS.pop(cache_key, None)
    if failure in {"failed", "timeout"}:
        message = (
            "Report se teď nepodařilo připravit. Zkuste to prosím znovu; "
            "pokud potíže potrvají, požádejte pacienta o nový odkaz."
            if czech else
            "The report could not be prepared right now. Please try again; "
            "if it keeps failing, ask the patient for a new link.")
        return JSONResponse(
            {"state": "failed", "message": message}, headers=headers)

    # "busy" (slot drzel cizi report) i "uloha uz dobehla" resi totez: zaloz
    # ji znovu. Deduplikace v _schedule_report_build zajisti jednu na report,
    # takze ani deset zalozek nespusti druhy vypocet.
    if _REPORT_PREPARE_ENABLED:
        _schedule_report_build(rt.id, locale, cache_key)

    return _report_status_working(
        report_jobs.current_status(rt.user_id, rt.period_days), locale)


@router.get("/report/{token}", response_class=HTMLResponse)
async def get_html_report(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _rl: None = Depends(public_report_rate_limit),
):
    """Public HTML report — no auth, just token."""
    locale = _jazyk_pred_overenim(request)
    browser = _wants_html_page(request)
    try:
        async with public_report_timeout():
            # The direct guard covers token/profile DB lookups, cache I/O,
            # rendering and access audit — not only the expensive builder.
            rt = await _validate_token(token, db, locale)
            locale = await _resolve_report_locale(rt, request, db)

            # ── GB-REP-PRELOAD (2026-08-04) ───────────────────────────────────
            # Prohlizec uz NECEKA na studeny build. Nahlednuti do cache je
            # levne (otisk dat + jedno cteni souboru); kdyz je artefakt hotovy,
            # pokracuje se PRESNE jako drive a predstranka se neukaze VUBEC.
            # Kdyz hotovy neni, prace se preda uloze na pozadi a ctenar dostane
            # okamzitou stranku "Připravujeme report".
            if browser and _REPORT_PREPARE_ENABLED:
                cache_key, _rev, cached = await _lookup_cached_report(
                    rt, locale, db)
                if cached is None:
                    if _REPORT_PREPARE_ERRORS.pop(cache_key, None):
                        # Predchozi pokus na pozadi selhal → NEcyklit
                        # predstrankou. Spadneme na puvodni synchronni cestu:
                        # bud to tentokrat vyjde, nebo skonci srozumitelnou
                        # chybovou strankou nize.
                        logger.warning("report.prepare_retry_inline")
                        artifact, cache_status = (
                            await _get_or_build_report_artifact(rt, locale, db))
                    else:
                        _schedule_report_build(rt.id, locale, cache_key)
                        return _report_pending_response(
                            request, locale,
                            report_jobs.current_status(
                                rt.user_id, rt.period_days))
                else:
                    artifact, cache_status = cached, "HIT"
            else:
                artifact, cache_status = await _get_or_build_report_artifact(
                    rt, locale, db)

            # C9: zóna pacienta pro razítko platnosti odkazu. Selhání dotazu
            # nesmí shodit report — fallback Europe/Prague (safe_zoneinfo).
            try:
                _tz_exp = await resolve_user_timezone(db, rt.user_id)
            except Exception:
                logger.warning(
                    "report: zona uzivatele pro platnost odkazu nezjistena",
                    exc_info=True)
                _tz_exp = None
            markup = _materialize_report_artifact(artifact, rt, locale, tz=_tz_exp)
            headers = _report_response_headers(markup, locale, cache_status)
            # D-05: audit + telemetry remain best effort inside _record_access.
            # Audit je navazany na SKUTECNE ODESLANI reportu, ne na otevreni
            # odkazu — predstranka zadna PHI neobsahuje, takze se timto
            # rozdelenim nic z auditu neztrati.
            await _record_access(rt, db, request)
    except HTTPException as exc:
        # Lekarce nema vypadnout JSON {"detail": ...}. Kod i telo pro strojove
        # klienty zustavaji beze zmeny — prepisuje se jen HTML navigace.
        if browser and exc.status_code == 404:
            return _report_error_response(locale, "not_found", 404)
        raise
    except ReportBusyError as exc:
        # AUD7-015 + AUD8-015: render limit saturated i po cekani ve fronte.
        # Drive se vracel holy 503 "zkuste to za chvili" — uzivatel nevedel, jestli
        # se neco deje, jak dlouho to potrva, ani jestli ma refreshovat. Nyni:
        # prohlizec dostane STRANKU se stavem (bezi od HH:MM, hotovo z X %,
        # obvykle ~N s) s automatickym obnovenim; strojovy klient (mobil) dal
        # dostane 503 + Retry-After, aby se nic nerozbilo.
        return _report_busy_response(request, locale, exc.status)
    except ReportTimeoutError as exc:
        if browser:
            return _report_error_response(locale, "timeout", 504, retry_after=60)
        raise HTTPException(
            status_code=504, detail=translator(locale)("report.timeout")) from exc
    except Exception:
        # Predtim koncil rozbity build 500 strankou serveru ("Internal Server
        # Error"). Lekarka z toho neni moudra — dostane lidskou hlasku a navod.
        # Chyba se dal loguje a strojovy klient dostane puvodni 500.
        logger.exception("report.render_failed")
        if browser:
            return _report_error_response(locale, "failed", 503, retry_after=60)
        raise

    if _etag_matches(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return HTMLResponse(content=markup, headers=headers)


@router.get("/report/{token}/pdf")
async def get_pdf_report(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _rl: None = Depends(public_report_rate_limit),
):
    """⚠️ Navzdory cestě ``/pdf`` vrací **HTML stránku** (``text/html``, 200),
    ⛔ ne soubor PDF.

    Server-side generování PDF je vypnuté (WeasyPrint v obrazu není). Stránka
    po ověření tokenu ukáže návod „Jak uložit jako PDF" — otevřít report
    (``/report/{token}``) a uložit přes tisk prohlížeče (Ctrl+P / ⌘+P →
    „Uložit jako PDF"). Neplatný / prošlý token ⇒ stejné chyby jako report.

    ⭐ U14 / F5 (zkušebna U11-A, 18. 10. 2026): ověřeno, že mobil s tím
    nepočítá jako se stažením PDF — ``pdf_url`` z ``POST
    /export/generate-report`` si přečte, ale nikde nepoužije (BUG-020: volba
    PDF v appce odebrána, jen HTML). ``pdf_url`` zůstává v odpovědi kvůli
    tvaru (test ``test_export_report_unused_sources_2026_09_09``).
    ⛔ PDF engine se sem nepřidává (rozhodnutí U14)."""
    locale = _jazyk_pred_overenim(request)
    try:
        async with public_report_timeout():
            rt = await _validate_token(token, db, locale)
            locale = await _resolve_report_locale(rt, request, db)
    except ReportTimeoutError as exc:
        raise HTTPException(
            status_code=504, detail=translator(locale)("report.timeout")) from exc
    tr = translator(locale)
    markup = f"""<!DOCTYPE html><html lang="{locale}"><head><meta charset="UTF-8"><title>PDF Export</title>
<style>body{{font-family:sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;background:#f5f5f5}}
.card{{background:#fff;border-radius:16px;padding:40px;max-width:480px;text-align:center;box-shadow:0 4px 20px rgba(0,0,0,.1)}}
h2{{color:#1A237E}}p{{color:#555;line-height:1.6}}kbd{{background:#eee;padding:2px 6px;border-radius:4px;font-size:13px}}
.btn{{display:inline-block;background:#1565C0;color:#fff;padding:12px 28px;border-radius:8px;text-decoration:none;font-weight:600;margin-top:16px}}</style>
</head><body><div class="card"><div style="font-size:48px">&#128424;&#65039;</div><h2>{tr("report.pdf.title")}</h2>
<p>{tr("report.pdf.disabled")}<br>{tr("report.pdf.browser_print")}</p>
<p><strong>{tr("report.pdf.steps")}</strong><br>1. {tr("report.pdf.open")}<br>2. {tr("report.pdf.press")} <kbd>Ctrl+P</kbd> (Windows/Linux) {tr("report.pdf.or")} <kbd>⌘+P</kbd> (Mac)<br>
3. {tr("report.pdf.printer")}<br>4. {tr("report.pdf.button")}</p>
<a href="javascript:history.back()" class="btn">{tr("report.pdf.back")}</a></div></body></html>"""
    return HTMLResponse(
        content=markup,
        status_code=200,
        headers={
            "Cache-Control": "private, no-cache, max-age=0, must-revalidate",
            "Vary": "Accept-Language",
            "Content-Language": locale,
            "X-Content-Type-Options": "nosniff",
        },
    )


# ─── M320 (Uloha 5.2): Trend metrik mezi reporty (ze snapshotu) ───

def _snap_arrow(curr, prev, higher_is_better: bool = True, threshold: float = 0.5,
                neutral: bool = False) -> str:
    """M320: mala sipka vyvoje metriky vs. predchozi snapshot (HTML span).

    Vraci "" kdyz neni s cim srovnat; &#8594; (→) pri zmene < threshold;
    jinak &#8593;/&#8595; (↑/↓) + delta, zelene kdyz jde o zlepseni.
    ``neutral=True`` (B31.3): sipka i delta SEDE, bez hodnoceni (TIR za cilem
    pacienta nema normu ⇒ nesmi byt „zlepseni / zhorseni").
    Cista funkce — testy: tests/test_report_snapshots.py.
    """
    if curr is None or prev is None:
        return ""
    diff = curr - prev
    if abs(diff) < threshold:
        return ' <span style="color:#666;font-size:9px">&#8594;</span>'
    good = (diff > 0) == higher_is_better
    # ⭐ D7-2 (S5-56): sekce trendu snapshotů volá všechny šipky s neutral=True
    # (jen směr); hodnotící větev zůstává jen pro přímé volání funkce.
    color = "#666" if neutral else ("#2E7D32" if good else "#C62828")
    arrow = "&#8593;" if diff > 0 else "&#8595;"
    sign = "+" if diff > 0 else ""
    return (f' <span style="color:{color};font-size:9px;font-weight:600">'
            f'{arrow}{sign}{_cislo_cz_d73(diff)}</span>')


def _bp_delta_txt(delta: float, trend: str, locale: str = "cs") -> str:
    """⭐ NOC-REP-08 (3. 10. 2026): rozdíl systoly u trendu TK tak, aby text
    NEODPOROVAL definici „> 5 mmHg" vedle něj. Dřív ``{:+.0f}`` ⇒ 5,4 mmHg
    jako „+5 mmHg" vedle „rozdil … &gt; 5 mmHg".

    * celé číslo ⇒ bez desetin („+10"), jinak 1 desetinné místo („+5,4";
      čárka jen v češtině, EN tečka);
    * ``delta`` z dat je už zaokrouhlená na 0,1 ⇒ skutečný rozdíl 5,01–5,04
      by se ukázal „+5,0" — pak „+&gt;5" (trend „rising"/„falling" je
      rozhodnutý z NEzaokrouhleného rozdílu, ``BP_TREND_THRESHOLD_MMHG``).
    """
    from routers.export_report import BP_TREND_THRESHOLD_MMHG as _prah
    znam = "+" if trend == "rising" else "-"
    a = abs(float(delta))
    if a <= _prah:
        return f"{znam}&gt;{_prah:g}"
    s = f"{a:.0f}" if float(a).is_integer() else f"{a:.1f}"
    if str(locale or "cs").lower().startswith("cs"):
        s = s.replace(".", ",")
    return f"{znam}{s}"


#: ⭐ OPR-3 N3-REP-1: den nasazení backendu 1.36.0 (B21.1, procenta z času).
#: Snapshot z tohoto dne mohl vzniknout před i po nasazení ⇒ metodika neznámá.
#: Ruff DTZ001 (19. 11. 2026): ``tzinfo`` je jen formální — ``.date()`` vrací
#: tentýž kalendářní den 2. 10. 2026 (porovnává se s pražským datem níž).
_DEN_ZMENY_METODIKY_SNAPSHOTU = datetime(2026, 10, 2, tzinfo=timezone.utc).date()


def _metodika_snimku(s, m: dict):
    """⭐ OPR-3 N3-REP-1 (3. 10. 2026): metodika výpočtu procent snapshotu.

    ``m["metodika"]`` (číslo) má přednost. Starý snapshot bez klíče se určí
    podle data ``generated_at`` (pražské datum): do 1. 10. 2026 ⇒ 1 (počet
    čtení), 2. 10. 2026 ⇒ ``None`` (den nasazení 1.36.0 — nevíme), od 3. 10.
    ⇒ 2 (čas se senzorem). Neznámé ⇒ ``None`` (šipka se nekreslí).
    """
    v = m.get("metodika") if isinstance(m, dict) else None
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    g = getattr(s, "generated_at", None)
    if isinstance(g, datetime):
        if g.tzinfo is not None:
            from utils.time_utils import PRAGUE_TZ
            g = g.astimezone(PRAGUE_TZ)
        g = g.date()
    if not hasattr(g, "year"):
        return None
    if g < _DEN_ZMENY_METODIKY_SNAPSHOTU:
        return 1
    if g == _DEN_ZMENY_METODIKY_SNAPSHOTU:
        return None
    return 2


def _build_snapshot_trend_section(snapshots: list) -> str:
    """M320: sekce dlouhodobeho trendu metrik z ulozenych report snapshotu.

    `snapshots` = CHRONOLOGICKY serazene radky report_snapshots (stejny
    user + period_days, max ~12). Pri <2 snapshotech vraci "" — sekce se
    skryje (neni co trendovat). Styl shodny s ostatnimi sekcemi reportu.
    """
    if not snapshots or len(snapshots) < 2:
        return ""

    def _cell(val, dec: int = 1) -> str:
        # BE-4 (Z7 29. 10.): jen zobrazení — čárka v češtině (EN tečka).
        return _carka_d89(f"{val:.{dec}f}") if isinstance(val, (int, float)) else "—"

    def _num(val) -> bool:
        return isinstance(val, (int, float)) and not isinstance(val, bool)

    def _limits(mm: dict):
        lo, hi = mm.get("target_low"), mm.get("target_high")
        return (float(lo), float(hi)) if _num(lo) and _num(hi) else None

    _small = '<span style="color:#888;font-size:9px">'
    # ⭐ OPR-3 N3-REP-1: jiná / neznámá metodika ⇒ místo šipky šedé „—".
    _jina_met = f' {_small}— (jiná metodika)</span>'
    rows_html = ""
    prev_m: dict | None = None
    prev_met = None
    for s in snapshots:
        # D-02: metrics je at-rest šifrované ({"_enc": token}). decrypt_json
        # dešifruje nové řádky, legacy plaintext vrátí beze změny (bez mutace ORM).
        m = decrypt_json(s.metrics) or {}
        met = _metodika_snimku(s, m)
        # Šipka u procent / GMI / CV / GRI jen mezi snapshoty se STEJNOU
        # (a známou) metodikou; jinak „— (jina metodika)" bez delty.
        je_prvni = prev_m is None  # ⚠️ níž se `prev_m` přepíše na {}
        stejna_met = (not je_prvni) and met is not None and met == prev_met

        def _sipka(curr, prev, higher_is_better, threshold=0.5, neutral=False,
                   je_prvni=je_prvni, stejna_met=stejna_met):
            if je_prvni:
                return ""
            if not stejna_met:
                return _jina_met if curr is not None else ""
            return _snap_arrow(curr, prev, higher_is_better, threshold,
                               neutral=neutral)
        tir_v = m.get("tir_pct")
        tir_std_v = m.get("tir_std_pct")
        gmi_v = m.get("gmi_pct")
        cv_v = m.get("cv_pct")
        # ⭐ B31.3 (2. 10. 2026, M-154, CL-NEW-03): barvou proti 70 % se hodnotí
        # JEN mezinárodní TIR 3,9–10,0. Starý snapshot bez `tir_std_pct` ⇒
        # „nelze hodnotit" (DK11) — ⛔ nikdy zelená / „splňuje".
        if _num(tir_std_v):
            # ⭐ D7-2 (S5-56): pod 70 % žlutě (dřív červeně), šipka jen směr.
            std_col = _tir_barva_d72(tir_std_v)
            _prev_std = prev_m.get("tir_std_pct") if prev_m else None
            std_cell = (f'<td style="color:{std_col};font-weight:600">{_cell(tir_std_v)}'
                        f'{_sipka(tir_std_v, _prev_std if _num(_prev_std) else None, True, neutral=True)}</td>')
        else:
            std_cell = f'<td style="color:#333">—<br>{_small}nelze hodnotit</span></td>'
        # TIR za cílem pacienta: BEZ barvy (nemá normu); šipka šedá a jen mezi
        # snapshoty se STEJNÝMI mezemi cíle. Jiný cíl ⇒ „— (jiny cil)";
        # snapshot bez uložených mezí (starší než B31.3) ⇒ „—".
        _lim = _limits(m)
        if prev_m is None:
            tir_arrow = ""
        elif not stejna_met:
            # OPR-3: pravidlo „jiný cíl" platí až při stejné metodice.
            tir_arrow = _jina_met if _num(tir_v) else ""
        else:
            _plim = _limits(prev_m)
            if _lim is None or _plim is None or not _num(tir_v) or not _num(prev_m.get("tir_pct")):
                tir_arrow = f' {_small}—</span>'
            elif abs(_lim[0] - _plim[0]) >= 0.05 or abs(_lim[1] - _plim[1]) >= 0.05:
                tir_arrow = f' {_small}— (jiný cíl)</span>'
            else:
                tir_arrow = _snap_arrow(tir_v, prev_m.get("tir_pct"), True, neutral=True)
        _lim_txt = (f'<br>{_small}{_cislo_cz_d73(_lim[0])}–{_cislo_cz_d73(_lim[1])}</span>' if _lim else "")
        # ⭐ B19.1 (M-113): GMI bez hodnocení ⇒ bez barvy, šipka šedá (jen směr).
        gmi_col = "#333"
        cv_col = ("#2E7D32" if cv_v <= 36 else CV_NESPLNUJE_BARVA_O1) if isinstance(cv_v, (int, float)) else "#333"  # ⭐ O-1.2 (dřív #C62828)
        _d = s.generated_at.strftime("%d.%m.%Y") if hasattr(s.generated_at, "strftime") else str(s.generated_at)
        prev_m = prev_m or {}
        rows_html += (
            f'<tr><td>{_d}</td>'
            f'{std_cell}'
            f'<td style="color:#333">{_cell(tir_v)}{tir_arrow}{_lim_txt}</td>'
            f'<td style="color:{gmi_col}">{_cell(gmi_v)}'
            f'{_sipka(gmi_v, prev_m.get("gmi_pct"), False, 0.1, neutral=True)}</td>'
            f'<td style="color:{cv_col}">{_cell(cv_v)}'
            f'{_sipka(cv_v, prev_m.get("cv_pct"), False, neutral=True)}</td>'
            f'<td>{_cell(m.get("mean_glucose"), 2)}</td>'
            f'<td>{_cell(m.get("gri"))}'
            f'{_sipka(m.get("gri"), prev_m.get("gri"), False, 1.0, neutral=True)}</td>'
            # OPR-3: TDD bez hodnocení (šedá šipka), metodikou se neřídí
            # (výpočet TDD se v B21 neměnil).
            f'<td>{_cell(m.get("tdd"))}'
            f'{_snap_arrow(m.get("tdd"), prev_m.get("tdd"), False, 1.0, neutral=True)}</td>'
            f'<td>{_cell(m.get("sensor_active_pct"), 0)}</td></tr>')
        prev_m = m
        prev_met = met

    _sn_period = getattr(snapshots[-1], "period_days", 0)
    return (
        '<div class="sec"><div class="st">&#128200; Trend metrik mezi reporty</div>'
        f'<div class="se">Vývoj klíčových metrik napříč uloženými snapshoty reportu '
        f'(období {_sn_period} dní, posledních {len(snapshots)} snapshotu). '
        # ⭐ D7-2 (S5-56): šipky jen směr (dřív „zelena = zlepseni, cervena =
        # zhorseni" už od ±0,5 b.); barvy TIR ≥ 70 % a CV ≤ 36 % zůstávají s
        # citací L4-01 / L4-08 (čísla z konstant ZA českým fragmentem).
        'Každý řádek = jeden den, kdy byl report vygenerován (max 1 snapshot/den). '
        'Šipka = směr změny vs. předchozí snapshot, bez hodnocení (šedá). '
        # B31.3: hodnocení TIR jen mezinárodní; TIR za cílem pacienta bez barvy.
        'Barvou se hodnotí jen mezinárodní TIR 3,9-10,0 (cíl &gt;=70 %). TIR za cílem pacienta '
        'je bez hodnocení (šedá šipka) a srovnává se jen mezi snapshoty se stejným cílem. '
        f'Prahy barev: TIR &#8805;&#160;{TIR_CIL_PCT_D72} %' + cit("L4-01")
        + f' (pod tím žlutě), CV &#8804;&#160;{CV_CIL_PCT_D72} %' + cit("L4-08") + '. '
        # OPR-3 N3-REP-1: metodika výpočtu a TDD bez hodnocení.
        'Od 2. 10. 2026 se procenta počítají z času se senzorem, dřív z počtu čtení; '
        'šipka se kreslí jen mezi snímky se stejným výpočtem. TDD je bez hodnocení (šedá šipka).</div>'
        '<table><thead><tr><th>Datum</th><th>TIR mezinárodní 3,9-10,0 %</th>'
        '<th>TIR za cílem pacienta %</th><th>GMI %</th><th>CV %</th>'
        '<th>Průměr mmol/L</th><th>GRI</th><th>TDD U/den</th><th>Senzor %</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table>'
        '<div style="font-size:10px;color:#888;margin-top:4px">'
        'Snapshot se ukládá automaticky při každém vygenerování reportu se stejnou délkou období. '
        'Chybějící hodnota (—) = metrika nebyla v době generování dostupná.</div></div>')


#: Mezinárodní (konsenzuální) cílové rozmezí pro TIR — ADA/ATTD, Battelino 2019.
#: ⛔ NENÍ to fallback za chybějící profil (ten je uvnitř `_build_html`), ale
#: DRUHÉ, záměrně neměnné měřítko. Shoduje se s `export_report.STD_TIR_*`
#: a shodovat se MUSÍ; ⛔ nepřepisovat jedno bez druhého.
STD_TIR_LOW = 3.9
STD_TIR_HIGH = 10.0


def is_standard_tir_range(tir_low: float, tir_high: float) -> bool:
    """Cíl pacienta = mezinárodní 3,9–10,0? ⭐ R22: OBĚ meze oboustranně (±0,05)."""
    return (abs(float(tir_high) - STD_TIR_HIGH) < 0.05
            and abs(float(tir_low) - STD_TIR_LOW) < 0.05)


def build_tir_scale_note(*, tir_patient: float, tir_low: float, tir_high: float,
                         tir_std: float | None, cgm_readings: int | None = None) -> str:
    """⭐⭐ DVĚ MĚŘÍTKA TIR, OBĚ VŽDY VIDĚT (rozhodnutí majitele 18. 9. 2026).

    Vrací HTML poznámku pod exec grid: HLAVNÍ (headline) TIR je za cílem
    PACIENTA, VEDLEJŠÍ je mezinárodní 3,9–10,0.

    🪤 CO TU BYLO DO 18. 9. 2026: poznámka se ukazovala **jen u nestandardního
    cíle** (`if (not _tir_is_standard) and ...`). Jenže jakmile se meze pacienta
    reálně promítly do celého reportu, zmizelo jediné číslo, které
      * jde srovnat s prahem ≥ 70 % a s literaturou,
      * jde srovnat s LibreView/Clarity a s vlastní historií pacienta,
      * krmí GlucoBite Wellness Score.
    Lékařka by pak četla skóre postavené na čísle, které v dokumentu není.

    ⛔ Věta „jsou to dvě různá měřítka" tu musí být DOSLOVA. Bez ní přečte
    čtenář dvě různá procenta u téhož pojmu jako rozpor nebo chybu výpočtu.

    DVA (a jen dva) důvody, proč poznámka smí chybět — vrací se ``''``:
      * ``tir_std is None`` — starší uložený report bez `tir_std_pct`,
      * ``cgm_readings == 0`` — ⛔ ŽÁDNÁ ČÍSLA NAD PRÁZDNEM. Bez jediného
        čtení by poznámka tvrdila „TIR = 0,0 %", což je nepravda stejného
        druhu jako „14 dnů bez hypoglykémie" u někoho, kdo neměřil
        (viz `test_report_no_false_reassurance_2026_08.py`). Wellness box se
        v tomhle stavu taky nekreslí.
    ⛔ NIKDY ne „protože je cíl standardní" — právě to se 18. 9. 2026 opravovalo.

    📌 Funkce je module-level ZÁMĚRNĚ: `_build_html()` se bez kompletního DTO
    nedá zavolat, takže by tahle vlastnost jinak šla testovat jen shodou
    řetězců ve zdrojáku (viz `tests/test_report_labels.py`).
    """
    if tir_std is None or cgm_readings == 0:
        return ''
    # Shodné meze jako konsenzus? Obě, ⛔ nejen horní — viz oprava 2026-08-27
    # (cíl 3,5–10,0 se tvářil jako standardní).
    # ⭐ R22 (audit 2026-09-23, V3-B): i HORNÍ mez oboustranně — dřív
    # `tir_high >= 9.95` ⇒ cíl 3,9–13,0 se tvářil jako standardní
    # („obě čísla jsou proto stejná") nad různými čísly.
    _is_std = is_standard_tir_range(tir_low, tir_high)
    _expl = (
        'Cílové rozmezí pacienta se shoduje s mezinárodním, obě čísla jsou '
        'proto stejná.' if _is_std else
        'Obě čísla jsou <b>ze stejných dat, ale za jiné cílové rozmezí</b> '
        '&#8212; nejde o rozpor a nelze je odečítat.'
    )
    _std_lbl = _carka_d89(f'{STD_TIR_LOW:.1f}&#8211;{STD_TIR_HIGH:.1f}')  # D8-9
    # ⭐ O-1.3 (6. 10. 2026, KONTROLA-D7-D8 6🅱️ #1): rámeček byl zelený
    # (#e8f5e9 / #2E7D32) bez zdroje — vysvětlivka nic nehodnotí ⇒ neutrální.
    return (
        f'<div style="margin-top:4px;padding:6px 12px;background:{NEUTRALNI_POZADI_D73};'
        f'border-radius:6px;border-left:3px solid {NEUTRALNI_RAMECEK_D73};font-size:10px;color:#555">'
        '&#8505; <b>TIR se v tomto reportu uvádí ve dvou měřítkách.</b> '
        '<b>Hlavní</b> (velké číslo v přehledu, karty, grafy, noc/den, '
        'pracovní dny vs. víkend): cílové rozmezí <b>pacienta</b> '
        f'{_cislo_cz_d73(tir_low)}&#8211;{_cislo_cz_d73(tir_high)} mmol/L = <b>{_cislo_cz_d73(tir_patient)} %</b>. '
        # ⭐ D8-2 (6. 10. 2026, S5-107): ruční „ADA/ATTD" → cit("L4-01");
        # 70 z TIR_CIL_PCT_D72, značka MIMO český fragment.
        f'<b>Vedlejší</b> (mezinárodní {_std_lbl} mmol/L, cíl &#8805;{TIR_CIL_PCT_D72} %'
        + cit("L4-01")
        + f'): <b>{_cislo_cz_raw_be4(tir_std)} %</b>. '
        f'{_expl} '
        'S prahem &#8805;70 % a s literaturou lze srovnávat <b>jen mezinárodní</b> '
        'číslo; to také jako jediné vstupuje do <b>GlucoBite Wellness Score</b> '
        '(aby se skóre nezměnilo jen tím, že si pacient přenastaví cílové rozmezí).'
        '</div>'
    )


#: ⭐ V2c-7: popisky bloků ISF (`isf_service.TIME_BLOCKS`, místní čas pacienta).
ISF_BLOK_POPISKY = {
    "noc": "Noc (0-6h)", "rano": "Ráno (6-12h)",
    "odpoledne": "Odpoledne (12-18h)", "vecer": "Večer (18-24h)",
}


#: ⭐ B24.4 (3. 10. 2026, M-122): krátké popisky souvislostí u hyp — CO se
#: v datech stalo, ⛔ ne PROČ. Klíče = ``root_cause`` z
#: ``export_report._add_hypo_root_cause`` (beze změny kvůli barvám a počtům).
HYPO_SOUVISLOST_KRATCE = {
    "Stacking": "Vysoký aktivní inzulin + další dávka",
    "Velky bolus": "Vysoký aktivní inzulin, jídlo do 4 h",
    "Bazalni preucinek": ("Noc, nízký rychlý aktivní inzulin &#8212; příčina neurčena "
                          "(bazál, pohyb, alkohol&#8230;)"),
    "Tail efekt": "Aktivní inzulin, jídlo 3 a více h před",
    "Overcorrection": "Korekce před hypem",
    "Fyzicka zatez": "Tep nad 100 před hypem",
    "Prodlouzene lacneni (IF)": "Ráno, dlouho od jídla",
    "Pravdepodobne tail efekt (nezaznam. jidlo)": "Vzestup CGM před hypem bez zapsaného jídla",
    "Pravdepodobne korekce bez zaznamu jidla": "Dávka 1&#8211;3 h před hypem bez zapsaného jídla",
    "Pozdni tail efekt (tucne jidlo)": "Dávka bez zapsaného jídla 3&#8211;6 h před hypem",
    "Nezjistena": "Bez zjištěné souvislosti",
}


# ⭐ D8-9 (6. 10. 2026, T-30 / K-D6-6): desetinný oddělovač podle jazyka
# reportu — JEDNO místo. Český report „3,9–10,0", anglický „3.9–10.0" (dřív
# v EN desetinná čárka u čísel, která šablona skládá mimo český fragment
# katalogu: D6 / D7 / D8 konstanty, rozmezí ADA, legendy heatmap, čáry grafů).
# Jen ZOBRAZENÍ čísla — hodnoty, výpočty a datová pole beze změny.
# Výchozí = čárka (čeština); `_build_html` nastaví podle `locale` po dobu
# renderu (`_s_jazykem_cisel_d89`) a po něm vrátí. ContextVar ⇒ bezpečné
# i v `report_jobs.run_cpu` (vlákno) a mezi souběžnými rendery.
_DESETINNA_CARKA_D89: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "report_desetinna_carka_d89", default=True)


def _carka_d89(s: str) -> str:
    """Už naformátované číslo / rozmezí s tečkou (např. ``"0.4&#8211;1.0"``) →
    v českém reportu desetinná čárka, jinak beze změny (tečka)."""
    return s.replace(".", ",") if _DESETINNA_CARKA_D89.get() else s


def _s_jazykem_cisel_d89(fn):
    """Dekorátor `_build_html`: po dobu renderu oddělovač podle ``locale``
    (cs ⇒ čárka, en ⇒ tečka); ``finally`` vrátí předchozí stav."""
    _sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _obal(*args, **kwargs):
        try:
            _loc = _sig.bind_partial(*args, **kwargs).arguments.get("locale", "cs")
        except TypeError:
            _loc = kwargs.get("locale", "cs")
        _tok = _DESETINNA_CARKA_D89.set(normalize_locale(_loc) == "cs")
        try:
            return fn(*args, **kwargs)
        finally:
            _DESETINNA_CARKA_D89.reset(_tok)
    return _obal


def _cislo_cz(x, des: int = 1) -> str:
    """Číslo s desetinnou čárkou, bez „,0" (2,0 → 2). ⭐ D8-9: v EN tečka."""
    s = f"{float(x):.{des}f}".rstrip("0").rstrip(".")
    return _carka_d89(s)


# ⭐ D6-6 (5. 10. 2026, rozhodnutí majitele 2; S5-16, S5-12, S5-10, S5-30, S5-05):
# čísla ADA 2026 z registru zdrojů — JEDINÉ místo v šabloně.
#: L1-18 (ADA 2026 sekce 9): běžná celková denní dávka 0,4–1,0 U/kg/den.
#: Dřív „Typicky 0,5–0,7" + verdikt Nízká / Normální / Vysoká potřeba (AUDIT-FIX
#: 2026-07, kap. 4.3) — 0,8 U/kg svítilo červeně „Vysoká potřeba".
TDD_KG_ADA_D66 = (0.4, 1.0)
#: L1-18 (ADA 2026 sekce 9): bazál 30–50 % celkové denní dávky. Dřív tři různá
#: čísla (30–50 / 40–50 / 40:60 až 50:50 „ADA 2024").
BAZAL_PODIL_ADA_D66 = (30, 50)
#: L4-20 (ADA 2026 sekce 6): cíl před jídlem 4,4–7,2 mmol/L. JEDNO rozmezí pro
#: sekci Ranní glykémie nalačno, pravidlo pro lékaře, M185 / M196 a podmínky
#: M232 / R20 (dřív 4,5 / 6,5 / 7,0 / 7,5 natvrdo a vzájemně nesedělo).
NALACNO_ROZMEZI_D66 = (4.4, 7.2)

# ⭐ D7-2 (6. 10. 2026, rozhodnutí majitele 1; S5-25 / S5-26 / S5-56 / S5-57 /
# S5-130): čas v rozmezí má v celém reportu JEDEN práh — cíl ≥ 70 % (L4-01).
# Mezistupeň 50 % („Pod cilem" oranžově 50–70, „Nesplnuje cil" červeně < 50)
# pryč: 50 % má v L4-01 oporu jen pro seniory a vysoce rizikové. Pod 70 % žlutá
# ze stejné rodiny jako hlavička (#FFE082 pozadí, #F9A825 text / rámeček);
# ⛔ červená u TIR (červená zůstává jen hypo). Platí i v JS grafech šablony
# (denní TIR, 12 měsíců, denní karty — červené záhlaví karty jen u těžkého hypa,
# dřív i u TIR < 50 %).
#: L4-01: cíl času v rozmezí 3,9–10,0 mmol/L ≥ 70 %.
TIR_CIL_PCT_D72 = 70
#: L4-08: CV ≤ 36 % (jen pro legendu barev v trendu snapshotů).
CV_CIL_PCT_D72 = 36
#: ⭐ D8-2 (6. 10. 2026, S5-133 / T-10): L4-01 (tab. 2) uvádí u CV poznámku
#: „< 33 % může dále chránit" (inzulin / SU) ⇒ v reportu jen „Poznamka
#: konsenzu: < 33 %" + cit("L4-01"), bez „velmi stabilni" a bez barvy.
CV_POZNAMKA_PCT_D82 = 33
#: ⭐ D8-3 (6. 10. 2026, S5-90 / T-14): popisy pásem v tabulce CGM statistik
#: a v sekci hypoglykémií jen jako DEFINICE pásem podle L4-01 (úroveň 1
#: hypo 3,0–3,8, úroveň 2 pod 3,0; úroveň 1 hyper 10,1–13,9, úroveň 2 nad
#: 13,9 mmol/L). Jen text reportu — výpočty procent beze změny.
HYPO_L2_POD_D83 = 3.0
HYPO_L1_DO_D83 = 3.8
HYPER_L1_OD_D83 = 10.1
#: ⭐ D8-4 (6. 10. 2026, S5-35 / T-17): L1-19 (konsenzus ADA/EASD, Holt 2021):
#: „prandialni inzulin asi 15 min pred jidlem". Jen text reportu (sekce Bolus
#: timing) — ⛔ s výpočtem dávky ani načasováním nic nedělá.
BOLUS_PRED_JIDLEM_MIN_D84 = 15
#: ⭐ D8-5 (6. 10. 2026, S5-121 / T-26): štítek u prahů a definic bez
#: literární opory (síla korelace podle CLINICAL §17.1). Jeden text katalogu
#: `report.d8.pravidlo_gb` — sdílí ho i D8-6 (prahy zjištění).
PRAVIDLO_GB_D8 = "pravidlo GlucoBite"
#: ⭐ D8-6 (6. 10. 2026, rozhodnutí majitele 4): prahy zjištění bez literární
#: opory zůstávají, ale za číslem prahu stojí štítek „pravidlo GlucoBite"
#: (`prah_gb_d86`). Hodnoty = dosavadní prahy (⛔ beze změny chování); jen
#: text / zobrazení reportu. Fragment `report.d8.prah_zjisteni`.
PRAH_ZJISTENI_D86 = "práh zjištění"
#: S5-105: Bolus timing — průměr > +5 min po jídle (zjištění i pravidlo).
BOLUS_TIMING_PRAH_MIN_D86 = 5
#: S5-105: Postprandiální spike — > 30 % jídel nad 10,0 za 2 h.
SPIKE_PRAH_PCT_D86 = 30
#: S5-22: vynechané bolusy — > 15 % jídel bez inzulinu.
VYNECHANE_PRAH_PCT_D86 = 15
#: S5-21: označené dny (interní ukazatel) — zjištění při > 3 dnech.
OZNACENE_DNY_PRAH_D86 = 3
#: S5-21: definice označeného dne v legendě Wellness — KOPIE prahů
#: `export_report.calc_wellness_scores` (TIR dne < 50 %, BB < 25); text, ne výpočet.
OZNACENY_DEN_TIR_PCT_D86 = 50
OZNACENY_DEN_BB_D86 = 25
#: S5-127: večerní bolus → hypo — ≥ 2× (= `warning` z
#: `export_report._detect_evening_bolus_hypo_pattern`; pravidlo „1–3 h před
#: spaním" `ns_late_bolus > 1` stejně).
VECERNI_BOLUS_HYPO_PRAH_D86 = 2
#: S5-115: laboratorní HbA1c „starý záznam" — KOPIE prahu `export_report`
#: (`_days_lab > 120`, příznak `stale` / `reliable`); text, ne výpočet.
LAB_STARY_DNI_D86 = 120
#: S5-116: stravovací okno < 10 h = vzorec IF (definice, `_if_indicated`).
IF_OKNO_H_D86 = 10.0
#: S5-102 / T-28: kvalita jídelních dat — „práh GlucoBite > 80 % dní" (KOPIE
#: hranice `good` v `export_report` `meal_quality.quality_level`).
JIDLA_DNY_PRAH_PCT_D86 = 80
#: S5-50: box pozdního jídla — zjištění při > 50 % pozdních nocí s noční
#: hyperglykémií. Noc se počítá z `late_meal_night_hyper_pct_d86`
#: (`export_report.NOCNI_HYPER_PRUMER_D86` = 10,0 L4-01, maximum > 11,0).
POZDNI_JIDLO_NOCI_PCT_D86 = 50
#: KOPIE `export_report.NOCNI_HYPER_MAX_D86` (maximum noci > 11,0; pravidlo
#: GlucoBite) — import je v šabloně líný, shodu hlídá test D8-6.
POZDNI_JIDLO_MAX_D86 = 11.0
PRAH_GB_TEXT_D86 = "práh GlucoBite"
#: ⭐ D8-7 (6. 10. 2026, rozhodnutí majitele 3, varianta A): prahy spuštění
#: karty podílu bazálu (M183 / M185 / M196) a boxu / poznámky M232 = dosavadní
#: čísla (⛔ beze změny chování) jako „pravidlo GlucoBite"; ADA 2026 (L1-18)
#: uvádí 30–50 % (`BAZAL_PODIL_ADA_D66`). Jen text / zobrazení reportu.
BAZAL_KARTA_POD_PCT_D87 = 30
BAZAL_KARTA_NAD_PCT_D87 = 60
BAZAL_M232_POD_PCT_D87 = 25
#: ⭐ D8-8 (6. 10. 2026, rozhodnutí majitele 5–7): cíle a kategorie, které
#: D6-8 smazal, se vracejí JEN s citací a JEN v podobě, kterou dovoluje zdroj
#: (docs/audit-overeni-2026-10-02/ZDROJE-DOPLNEK-D8.md). Jen text / čáry grafů
#: reportu, ⛔ bez barev hodnocení. Čísla stojí MIMO české fragmenty
#: katalogu (`report.d8.cil_*`, `report.d8.bmi_*`, `report.d8.spanek_*`).
#: LX5-01 (ADA, Check Your Blood Glucose): A1C < 7 % pro mnoho netěhotných dospělých.
HBA1C_CIL_DOSPELI_PCT_D88 = 7
#: L4-21 (ADA 2026, 13.7a / 13.7b): zdraví senioři < 7,0–7,5 %, složitější
#: zdravotní stav < 8,0 %. Od 65 let (`age_group == "senior"`); čára v grafu 7,5.
HBA1C_CIL_SENIORI_PCT_D88 = (7.0, 7.5)
HBA1C_CIL_SENIORI_SLOZITE_PCT_D88 = 8.0
#: LX5-01: kapilární glykémie 1–2 h po začátku jídla < 10,0 mmol/L (180 mg/dl).
PPG_KAPILARNI_ADA_MMOL_D88 = 10.0
PPG_OKNO_H_D88 = (1, 2)
#: LX5-02 (ADA 2026, HCP infografika): cíl TK PŘI LÉČBĚ hypertenze u diabetu
#: < 130/80 mmHg, pokud ho lze bezpečně dosáhnout. ⛔ kategorie TK (zdroj je neuvádí).
TK_CIL_LECBA_SYS_D88 = 130
TK_CIL_LECBA_DIA_D88 = 80
#: LX5-03 (WHO GHO): podváha < 18,5, nadváha ≥ 25, obezita ≥ 30. Pásmo
#: 18,5–< 25 WHO na stránce nepojmenovává ⇒ bez štítku.
BMI_PODVAHA_POD_D88 = 18.5
BMI_NADVAHA_OD_D88 = 25.0
BMI_OBEZITA_OD_D88 = 30.0
#: LX5-04 (AASM): dospělí 7 a více hodin spánku (horní hranici neuvádí).
SPANEK_AASM_H_D88 = 7


def _bmi_kategorie_d88(bmi) -> str:
    """⭐ D8-8: „podvaha (WHO)" / „nadvaha (WHO)" / „obezita (WHO)" podle
    LX5-03; 18,5–< 25 a neznámá hodnota ⇒ "" (bez štítku). Bez citace a bez
    barvy — citaci přidává volající."""
    try:
        v = float(bmi)
    except (TypeError, ValueError):
        return ""
    if v < BMI_PODVAHA_POD_D88:
        return "podváha (WHO)"
    if v >= BMI_OBEZITA_OD_D88:
        return "obezita (WHO)"
    if v >= BMI_NADVAHA_OD_D88:
        return "nadváha (WHO)"
    return ""


def hba1c_cil_veta_d88(senior: bool) -> str:
    """⭐ D8-8: věta s cílem HbA1c. Dospělí (a pediatrie, viz ❔ v OPRAVY):
    „HbA1c: cil < 7 % pro mnoho dospelych (ADA)" + cit LX5-01. Od 65 let:
    „HbA1c (65+): zdravi seniori < 7,0–7,5 %, slozitejsi zdravotni stav
    < 8,0 % (ADA 2026)" + cit L4-21."""
    if senior:
        lo, hi = HBA1C_CIL_SENIORI_PCT_D88
        return ("HbA1c (65+): zdraví senioři &lt;&#160;"
                + f"{_cislo_cz_d73(lo)}&#8211;{_cislo_cz_d73(hi)}"
                + "&#160;%, složitější zdravotní stav &lt;&#160;"
                + _cislo_cz_d73(HBA1C_CIL_SENIORI_SLOZITE_PCT_D88)
                + "&#160;% (ADA 2026)" + cit("L4-21"))
    return ("HbA1c: cíl &lt;&#160;" + f"{HBA1C_CIL_DOSPELI_PCT_D88}"
            + "&#160;% pro mnoho dospělých (ADA)" + cit("LX5-01"))


def hba1c_cara_d88(senior: bool) -> tuple[float, str]:
    """⭐ D8-8: (hodnota, popisek) čáry v grafu HbA1c — „< 7 % (ADA)" nebo
    „< 7,5 % (ADA 2026, 65+)". Popisek bez češtiny (graf v EN stejný)."""
    if senior:
        hi = HBA1C_CIL_SENIORI_PCT_D88[1]
        return float(hi), f"< {_cislo_cz_d73(hi)} % (ADA 2026, 65+)"
    return float(HBA1C_CIL_DOSPELI_PCT_D88), f"< {HBA1C_CIL_DOSPELI_PCT_D88} % (ADA)"


def ppg_ada_veta_d88() -> str:
    """⭐ D8-8: „ADA uvadi pro kapilarni glykemii 1–2 h po zacatku jidla
    < 10,0 mmol/L; CGM hodnota je priblizne srovnani" + cit LX5-01.
    ⛔ slovo „cil" u CGM karty."""
    od, do = PPG_OKNO_H_D88
    return ("ADA uvádí pro kapilární glykemii " + f"{od}&#8211;{do}"
            + " h po začátku jídla &lt;&#160;"
            + _cislo_cz_d73(PPG_KAPILARNI_ADA_MMOL_D88)
            + "&#160;mmol/L; CGM hodnota je přibližně srovnání" + cit("LX5-01") + ".")


def tk_cil_veta_d88() -> str:
    """⭐ D8-8: „Cil TK pri lecbe hypertenze u diabetu: < 130/80 mmHg, pokud
    ho lze bezpecne dosahnout (ADA 2026)" + cit LX5-02. ⛔ kategorie TK."""
    return ("Cíl TK při léčbě hypertenze u diabetu: &lt;&#160;"
            + f"{TK_CIL_LECBA_SYS_D88}/{TK_CIL_LECBA_DIA_D88}"
            + "&#160;mmHg, pokud ho lze bezpečně dosáhnout (ADA 2026)" + cit("LX5-02") + ".")


def spanek_aasm_veta_d88() -> str:
    """⭐ D8-8: „AASM doporucuje dospelym 7 a vice hodin spanku" + cit LX5-04."""
    return ("AASM doporučuje dospělým " + f"{SPANEK_AASM_H_D88}"
            + " a více hodin spánku" + cit("LX5-04") + ".")


def prah_gb_d86(prah: str, *, zjisteni: bool = True) -> str:
    """⭐ D8-6: „ (prah zjisteni &gt; 15 % — pravidlo GlucoBite)". ``prah`` =
    znak + číslo z konstanty (mimo český fragment). ``zjisteni=False`` u
    definic (stravovací okno IF, starý laboratorní záznam): „ (&lt; 10 h —
    pravidlo GlucoBite)"."""
    uvod = f"{PRAH_ZJISTENI_D86} " if zjisteni else ""
    return f" ({uvod}{prah} &#8212; {PRAVIDLO_GB_D8})"


TIR_SPLNUJE_BARVA_D72 = "#2E7D32"
TIR_NESPLNUJE_BARVA_D72 = "#F9A825"
#: ⭐ O-1.2 (6. 10. 2026, K-D78-3): CV nad 36 % všude JEDNA žlutá (analogie
#: rozhodnutí 1A u TIR). Práh 36 % má zdroj (L4-08), stupeň barvy ne ⇒ dřív
#: červená / oranžová podle místa. ≤ 36 % zůstává zeleně (TIR_SPLNUJE_BARVA_D72).
CV_NESPLNUJE_BARVA_O1 = TIR_NESPLNUJE_BARVA_D72
#: Šipky „vs předchozí měsíc / období / snapshot": jen směr, bez hodnocení
#: (neutrální text D6). U TDD a GMI se směr hodnotit nedá.
SIPKA_NEUTRALNI_BARVA_D72 = "#455A64"


def _tir_barva_d72(tir) -> str:
    """Zelená ≥ 70 % (L4-01), jinak žlutá — jeden práh, žádný třetí stupeň."""
    return TIR_SPLNUJE_BARVA_D72 if tir >= TIR_CIL_PCT_D72 else TIR_NESPLNUJE_BARVA_D72


def _tir_stitek_d72(tir, ikona: bool = True) -> str:
    """„✓ Splnuje cil ≥ 70 %" / „✗ Nesplnuje cil ≥ 70 %". Český fragment
    (klíče ``report.d7.*``) končí „≥", číslo z ``TIR_CIL_PCT_D72`` stojí ZA ním."""
    if tir >= TIR_CIL_PCT_D72:
        txt = "&#10003; Splňuje cíl &#8805;" if ikona else "Splňuje cíl &#8805;"
    else:
        txt = "&#10007; Nesplňuje cíl &#8805;" if ikona else "Nesplňuje cíl &#8805;"
    return f"{txt}&#160;{TIR_CIL_PCT_D72} %"


# ⭐ D7-3 (6. 10. 2026; S5-34 / S5-36 / S5-86 / S5-99 / S5-117 / S5-125 /
# S5-134 + zbytky D6): hypo a léčba — barvy a slovní stupně bez zdroje pryč.
# Aktivní inzulin při hypu, léčba hypa, kategorie souvislostí (hypo i TAR),
# rychlost poklesu, post-cvičení TAR, „Vynechan" a nárůst CGM, počty hyp
# v nočních oknech a u aktivit, rebound v tabulce léčby, karty vzorců
# z heatmapy (bez „Vysoka / Stredni zavaznost", bez „Spolehlivy /
# Pravdepodobny / Predbezny" — místo toho „N z 7 dnu tydne") a TAR clustery
# ⇒ neutrální barva D6. Pole `severity` / `confidence` v datech zůstávají.
# ZŮSTÁVÁ: nadir červeně, minimum CGM pod 3,0 / 3,9 (L4-01), heatmapa rizika
# (červená pod 3,9 z tabulky B20.7; žlutá TAR jen podle B20.7, viz níž).
NEUTRALNI_TEXT_D73 = "#455A64"
NEUTRALNI_POZADI_D73 = "#ECEFF1"
NEUTRALNI_RAMECEK_D73 = "#607D8B"
#: L4-01: úroveň 2 nad cílem = nad 13,9 mmol/L (popis TAR clusteru místo
#: „Vysoka zavaznost").
TAR2_PRAH_D73 = 13.9


def _cislo_cz_d73(x, des: int = 1) -> str:
    """„13,9" — desetinná čárka, pevný počet míst. ⭐ D8-9: v EN tečka."""
    return _carka_d89(f"{float(x):.{des}f}")


# ⭐ BE-4 (29. 10. 2026): jen ZOBRAZENÍ — desetinný oddělovač podle jazyka,
# ⛔ hodnota ani zaokrouhlení se nemění (žádné nové `.Nf`).
_DES_CISLO_BE4 = re.compile(r"(?<![\d.])(-?\d+)\.(\d+)(?![\d.])")


def _cislo_cz_znam_be4(x, des: int = 1) -> str:
    """Se znaménkem („+1,8" / „-0,45"); v EN tečka."""
    return _carka_d89(f"{float(x):+.{des}f}")


def _cislo_cz_raw_be4(v) -> str:
    """Hodnota tak, jak přišla z dat (``str(v)``), jen s čárkou v češtině.
    Pro čísla, která šablona dřív vkládala bez formátu (``{v}``)."""
    s = str(v)
    if isinstance(v, bool) or not _DESETINNA_CARKA_D89.get():
        return s
    if isinstance(v, float) or _DES_CISLO_BE4.fullmatch(s):
        return s.replace(".", ",")
    return s


def _text_cz_be4(s) -> str:
    """Hotový text z datové vrstvy (popisy vzorců, řetězec dávek) — desetinná
    čísla s čárkou v češtině; čas „10:40", data a verze (a.b.c) se nemění."""
    if not isinstance(s, str) or not _DESETINNA_CARKA_D89.get():
        return s
    return _DES_CISLO_BE4.sub(r"\1,\2", s)


# ⭐ R-1.8 (7. 10. 2026, DO-3): oddělovač tisíců podle jazyka reportu — JEDNO
# místo (jako `_carka_d89`). Český report „7 836", anglický „7,836" (dřív
# `{x:,}` ⇒ „7,836" i v češtině, kde se čárka čte jako desetinná). Jen
# ZOBRAZENÍ — hodnota, zaokrouhlení i výpočty beze změny (stejné `{x:,}`).
# ⚠️ Formátuj JEN číslo, nikdy kus HTML (čárky jsou i v CSS).
def _tisice_r18(x) -> str:
    """``{x:,}`` podle jazyka: cs ⇒ tisíce mezerou (a desetinná čárka),
    en ⇒ beze změny („7,500")."""
    s = f"{x:,}"
    if _DESETINNA_CARKA_D89.get():
        # 1428 (28. 10. 2026): nezlomitelná mezera — „7&#160;500" se nezalomí.
        s = s.replace(",", "\x00").replace(".", ",").replace("\x00", "&#160;")
    return s


# ⭐ R-1.7 (6. 10. 2026, N-5 / DO-16): skloňování podle čísla v tištěných
# textech („3 příhod" → „3 příhody", „DM1 1 let" → „1 rok", „2 vzorků
# tepu" → „2 vzorky tepu"). Jen tvar slova, ⛔ žádné číslo se nemění.
# EN: české tvary jsou fragmenty katalogu (report.r1.*) ⇒ překlad je dosadí.
def tvar_cz_r17(n) -> int:
    """Český tvar podle čísla: 1 (1 rok), 2 (2–4 roky), 5 (0, 5+ let;
    i desetinná a neznámá čísla)."""
    try:
        f = abs(float(n))
    except (TypeError, ValueError):
        return 5
    if f != int(f):
        return 5
    i = int(f)
    return 1 if i == 1 else 2 if 2 <= i <= 4 else 5


def sklonuj_r17(n, tvar_1: str, tvar_2: str, tvar_5: str) -> str:
    """``sklonuj_r17(3, "rok", "roky", "let")`` → ``"roky"``."""
    return {1: tvar_1, 2: tvar_2, 5: tvar_5}[tvar_cz_r17(n)]


#: Jednotky objemu z registru zdrojů (`wearable_source_registry.volume_unit`,
#: tvar pro 5+) → tvar pro 1 a pro 2–4. ⛔ registr beze změny.
_OBJEM_TVARY_R17 = {
    "vzorků tepu": ("vzorek tepu", "vzorky tepu"),
    "vzorků tepu z telefonu": ("vzorek tepu z telefonu", "vzorky tepu z telefonu"),
    "minutových vzorků": ("minutový vzorek", "minutové vzorky"),
}


def objem_dne_r17(n, unit: str) -> str:
    """„288 vzorků tepu" / „2 vzorky tepu" / „1 vzorek tepu". Neznámá
    jednotka u 1–4 ⇒ „jednotka: N" (⛔ špatný pád)."""
    unit = unit or ""
    if not unit:
        return f"{n}"
    t = tvar_cz_r17(n)
    if t == 5:
        return f"{n} {unit}"
    tvary = _OBJEM_TVARY_R17.get(unit)
    if tvary is None:
        return f"{unit}: {n}"
    return f"{n} {tvary[0] if t == 1 else tvary[1]}"


# ⭐ R2-b (7. 10. 2026, KONTROLA-ZAPIS-1.37.7 oddíl 3): jednotka nocí za
# počtem ve „Zdrojích dat" a ve štítku zdroje sekce („(zdroj: …, 14 nocí)").
# Dřív „(14noci)" / „14 noci" v CZ i EN. Vrací „&#160;<tvar>)" VČETNĚ
# závorky ⇒ fragment katalogu `report.r2.noci_*` je jednoznačný (EN „nights").
# ⛔ Číslo se nemění; „d" a „x" se tudy nepouštějí.
def _noci_r2b(n) -> str:
    return sklonuj_r17(n, "&#160;noc)", "&#160;noci)", "&#160;noc&#237;)")


# ⭐ R-1.7 (6. 10. 2026, N-10): tabulky oříznuté na N řádků mlčely, že řádků
# je víc (DK11). Seznamy z exportu jsou vzestupně podle času (dotazy
# `order_by(... asc)`, detekce příhod z řady CGM) ⇒ `[:20]` ukazovalo 20
# NEJSTARŠÍCH. Nově posledních N (pořadí v tabulce beze změny) a pod tabulkou
# „Zobrazeno N z M (nejnovejsi)." — jen když M > N. ⛔ Data a počty beze změny.
def tbr_bazal_text_r17(text: str, noc_tbr) -> str:
    """⭐ R-1.7 (N-12): v hotovém textu karty bazálu (export, cs / en) číslo
    nočního TBR celým číslem → 1 desetinné místo (cs čárka přes
    `_cislo_cz_d73`, en tečka). Jen první výskyt, jen přesný tvar z katalogu
    (``report.d8.bazal_hypo_text``: „ 4 % času" / „ 4% of the night");
    jiný text ⇒ beze změny."""
    if not text or not isinstance(noc_tbr, (int, float)):
        return text
    _cele = f"{noc_tbr:.0f}"
    for _old, _new in ((f" {_cele} % času", f" {_cislo_cz_d73(noc_tbr)} % času"),
                       (f" {_cele}% of the night", f" {_cislo_cz_d73(noc_tbr)}% of the night")):
        if _old in text:
            return text.replace(_old, _new, 1)
    return text


def nejnovejsi_r17(items, limit: int) -> list:
    """Posledních ``limit`` položek vzestupného seznamu (pořadí zachováno)."""
    items = list(items or [])
    return items if len(items) <= limit else items[-limit:]


def oriznuto_r17(zobrazeno: int, celkem: int, popisek: str = "") -> str:
    """Poznámka pod oříznutou tabulkou; '' když se nic neořízlo."""
    if not isinstance(celkem, int) or celkem <= zobrazeno:
        return ""
    return ('<div class="r1-oriznuto" style="font-size:10px;color:#777;margin:2px 0 8px">'
            f'{popisek}Zobrazeno {zobrazeno} z {celkem} (nejnovější).</div>')


def stacking_definice_r16(prah_u) -> str:
    """⭐ R-1.6 (6. 10. 2026, N-7): definice stackingu lidskou větou místo
    vzorce „pri IOB > X U … (dynamicky prah = 10% prumern. rapid TDD; min.
    1,5 U)". Práh ``prah_u`` je z exportu (⛔ výpočet beze změny), číslo MIMO
    fragmenty katalogu (``report.r1.stacking_*``). Za větu se v šabloně
    připojuje ``cit("L2-23")`` (D8-2)."""
    return (
        'Stacking = nová dávka podaná, když z předchozích dávek ještě působilo víc než '
        f'{_cislo_cz_d73(prah_u)} U aktivního inzulinu (práh = desetina průměrné denní dávky '
        'rychlého inzulinu, nejméně ' + _cislo_cz_d73(1.5) + ' U). '
        'Může vést k kumulativní hypoglykemii.')


def heatmapa_rizika_zluta_d73(tar_pct, tar_prah_bunky) -> bool:
    """⭐ D7-3 (T-02): žlutá TAR v heatmapě rizika JEN podle tabulky B20.7 —
    podíl nad MEZINÁRODNÍ 10,0 ≥ ``SEMAFOR_PRAHY_B207["nad_10_0"]`` (25 %, L4-01).
    Buňka nese ``tar_count`` nad horní mezí pacienta (``tir_high`` heatmapy);
    mezinárodní podíl zná jen tehdy, když ta mez = 10,0. Jinak žlutá není
    (dřív natvrdo ≥ 10 % nad cílem pacienta — práh bez zdroje)."""
    from routers.export_report import SEMAFOR_PRAHY_B207
    if tar_pct is None or tar_prah_bunky is None:
        return False
    if abs(float(tar_prah_bunky) - STD_TIR_HIGH) >= 0.05:
        return False
    return float(tar_pct) >= float(SEMAFOR_PRAHY_B207["nad_10_0"])


# ⭐ D7-4 (6. 10. 2026; S5-51 / S5-53 / S5-54 / S5-59 / S5-60 / S5-61 / S5-62 /
# S5-64, K-D6-5, T-07): jídla a bolusy — barvy a slovní stupně bez zdroje pryč.
# AUC (agregáty i fingerprint), úspěšnost jídel a TAR rate, celková úspěšnost,
# největší podíl na čase nad rozmezím, korekční bolusy a úspěšnost korekcí,
# vynechané bolusy, BVI, PPG „Jidel pod 10,0 za 2 h", úspěšnost v inzulínovém
# asistentovi a načasování bolusu ve fingerprintu (dřív < −5 min zeleně,
# > +15 min červeně) ⇒ neutrální barva D6 (konstanty ``*_D73``). Slova
# „zlepseni / zhorseni", „Dobra kompenzace / Stredni / Spatna", „bezpecna /
# rizikova", „vysoka / dobra odezva", „Velky / Mensi rozptyl" pryč.
# Prahy a pole v ``export_report`` (``icr_quality``, ``trend``,
# ``success_rate_pct``, ``tar_rate_pct``, ``pct_meals_in_range_2h``) beze změny.
#: Pásma AUC jen jako popis velikosti odezvy (hranice z ``icr_quality``
#: v export_report: < 200 / 200–500 / > 500; práh bez zdroje ⇒ bez barvy).
AUC_PASMA_D74 = (200, 500)


def auc_pasma_text_d74() -> str:
    """„&lt;200 / 200&#8211;500 / &gt;500" — čísla z ``AUC_PASMA_D74``, bez češtiny."""
    lo, hi = AUC_PASMA_D74
    return f"&lt;{lo} / {lo}&#8211;{hi} / &gt;{hi}"


# ⭐ D7-5 (6. 10. 2026; S5-45 / S5-58 / S5-106, T-03): heatmapa glykémie.
# PRŮMĚR — pásma JEN podle L4-01: pod 3,9 (hypo) / 3,9–10,0 / 10,0–13,9 /
# nad 13,9 (dřív navíc 5,5 a 7,8 bez zdroje: 3,9–5,5 zeleně, 5,5–7,8 světle
# zeleně, 7,8–10 žlutě). Barvy pásem zůstávají (pásma mají zdroj), legenda
# s cit("L4-01"). Meze jsou mezinárodní (STD_TIR_*), ne cíl pacienta — citace
# L4-01 se týká jen jich.
# SD — jedna neutrální škála (světlá → tmavá, odstíny rámečku D6), legenda jen
# čísla SD bez „stabilni / vysoka", věta „cervene okno = nestabilni glykemie …
# vysoka SD odhaluje rizikove vzorce" → „tmavsi = vetsi rozptyl hodnot".
#: L4-01: úroveň 2 nad cílem (nad 13,9 mmol/L).
HM_TAR2_D75 = 13.9
#: (horní mez pásma nebo None = bez horní meze, barva) — pod 3,9 / 3,9–10,0 /
#: 10,0–13,9 / nad 13,9.
HM_PRUMER_BARVY_D75 = ("#dc2626", "#22c55e", "#f97316", "#ef4444")
HM_BEZ_DAT_BARVA_D75 = "#e5e7eb"
#: SD škála: hranice (mmol/L) jen dělí škálu na odstíny, nic nehodnotí.
HM_SD_HRANICE_D75 = (0.5, 1.0, 1.5, 2.0)
HM_SD_BARVY_D75 = ("#ECEFF1", "#CFD8DC", "#90A4AE", "#607D8B", "#37474F")
#: Od kterého odstínu (index) je text v buňce bílý (tmavé pozadí).
HM_SD_BILY_TEXT_OD_D75 = 3


def hm_prumer_barva_d75(v) -> str:
    """Barva buňky heatmapy průměru jen podle pásem L4-01 (STD_TIR_*, 13,9)."""
    if v is None:
        return HM_BEZ_DAT_BARVA_D75
    v = float(v)
    if v < STD_TIR_LOW:
        return HM_PRUMER_BARVY_D75[0]
    if v <= STD_TIR_HIGH:
        return HM_PRUMER_BARVY_D75[1]
    if v <= HM_TAR2_D75:
        return HM_PRUMER_BARVY_D75[2]
    return HM_PRUMER_BARVY_D75[3]


def hm_sd_barva_d75(v) -> str:
    """Odstín neutrální škály SD (světlá = menší, tmavá = větší rozptyl)."""
    if v is None:
        return HM_BEZ_DAT_BARVA_D75
    for i, hranice in enumerate(HM_SD_HRANICE_D75):
        if float(v) < hranice:
            return HM_SD_BARVY_D75[i]
    return HM_SD_BARVY_D75[-1]


def _hm_ctverec_d75(barva: str, popis: str) -> str:
    return ('<span><span style="display:inline-block;width:12px;height:12px;background:'
            + barva + ';border-radius:2px;vertical-align:middle;margin-right:3px"></span>'
            + popis + '</span>')


def hm_legenda_prumer_d75() -> str:
    """Legenda průměru: 4 pásma L4-01 (čísla z konstant, čárka) + „bez dat" + cit."""
    lo, hi, t2 = (_cislo_cz_d73(STD_TIR_LOW), _cislo_cz_d73(STD_TIR_HIGH),
                  _cislo_cz_d73(HM_TAR2_D75))
    b = HM_PRUMER_BARVY_D75
    return "".join([
        _hm_ctverec_d75(b[0], f"&lt;{lo} hypo"),
        _hm_ctverec_d75(b[1], f"{lo}&#8211;{hi}"),
        _hm_ctverec_d75(b[2], f"{hi}&#8211;{t2}"),
        _hm_ctverec_d75(b[3], f"&gt;{t2}"),
        _hm_ctverec_d75(HM_BEZ_DAT_BARVA_D75, "bez dat"),
    ]) + '<span>mmol/L' + cit("L4-01") + '</span>'


def hm_legenda_sd_d75() -> str:
    """Legenda SD: jen čísla odstínů, bez „stabilni / vysoka"."""
    h = [_cislo_cz_d73(x) for x in HM_SD_HRANICE_D75]
    popisy = ([f"SD &lt;{h[0]}"]
              + [f"SD {a}&#8211;{b}" for a, b in zip(h, h[1:])]
              + [f"SD &#8805;{h[-1]}"])
    return "".join(_hm_ctverec_d75(c, p) for c, p in zip(HM_SD_BARVY_D75, popisy)) + \
        _hm_ctverec_d75(HM_BEZ_DAT_BARVA_D75, "bez dat")


# ⭐ D7-6 (6. 10. 2026, rozhodnutí majitele 2; S5-15 / S5-21 / S5-38 / S5-41 /
# S5-43 / S5-69 / S5-73 / S5-74 / S5-75 / S5-76 / S5-93 / S5-119, zbytek D6
# u TK, T-04, T-05): interní skóre a nositelná elektronika = ČÍSLO + štítek
# ``INTERNI_STITEK``, bez hodnoticích barev a bez slov „riziko", „anomalie",
# „Red Flag" v nadpisech a legendách. Wellness Score (box, pruhy, „Co zlepsit",
# denní graf), označené dny (dřív „Red Flag"), Ranní Strain Score (dřív „Vysoke /
# Zvysene / Mirne / Nizke riziko" + barvy + čára „Zvysene riziko"), Body Battery
# × hypoglykémie (dřív „× Riziko hypoglykemie", „Riziko (BB<40)", „Nizky BB?"
# ⚠ Ano červeně), r kroků a r spánku, změna glykémie během aktivity, Oura HRV /
# teplota / SpO2 (karta i „Dech a saturace"), „Teplotni anomalie" → popis
# „Dny s odchylkou teploty nad +0,5 °C: N", čára „+0.5 °C" v grafu pryč, rozpor
# dvou CGM, zóny GRI (zóna A–E zůstává, T-05), karta TK ⇒ neutrální barva D6
# (konstanty ``NEUTRALNI_*_D73``). Laboratoř (T-04): červeně ↑ / ↓ JEN podle
# rozmezí, které přišlo s výsledkem (``ref_source == "lab"``); výchozí rozmezí
# aplikace ⇒ bez barvy a šipky + poznámka „laborator rozmezi neuvedla".
# ZŮSTÁVÁ: nadir hypa červeně (Body Battery tabulka), den bez hodnocení
# s hodnotou pod 3,0 světle červeně (hypo, L4-01), oranžová poznámka
# o neúplných datech Strain (kvalita dat, rozhodnutí 3).
# Výpočty a pole v ``export_report`` (``is_red_flag``, ``high_risk_days``,
# ``temperature_alerts``, ``low_bb``, ``flag``, ``gri_zone``,
# ``classification``) beze změny.
#: = ``export_report`` ``high_risk_days`` (skóre ≥ 50) — jen popis počtu dnů.
STRAIN_PRAH_D76 = 50
#: = ``export_report`` ``temperature_alerts`` (odchylka > 0,5 °C).
OURA_TEPLOTA_PRAH_D76 = 0.5
#: = ``export_report`` ``low_bb`` (průměr BB 2 h před hypem < 40).
BB_NIZKY_PRAH_D76 = 40
#: Nadpis sekce (dřív „Body Battery x Riziko hypoglykemie").
BB_NADPIS_D76 = "Body Battery x hypoglykemie"
#: Denní graf Wellness: označený den tmavší, ostatní světlejší (bez hodnocení).
WL_SLOUPEC_OZNACENY_D76 = "rgba(55,71,79,.85)"
WL_SLOUPEC_D76 = "rgba(144,164,174,.8)"
WL_SLOUPEC_BEZ_HODNOCENI_D76 = "rgba(158,158,158,.25)"
#: Den bez hodnocení s hodnotou pod 3,0 (hypo, L4-01) — zůstává světle červeně.
WL_SLOUPEC_BEZ_HODNOCENI_HYPO_D76 = "rgba(198,40,40,.25)"


def lab_hodnota_bunka_d76(val_txt: str, join: str, unit: str, flag, ref_source) -> str:
    """⭐ D7-6 (T-04): hodnota laboratoře. Červeně + šipka JEN když je mimo
    rozmezí, které uvedla laboratoř (``ref_source == "lab"``). Výchozí rozmezí
    aplikace (``"catalog"``) nebo neznámý původ ⇒ bez barvy a bez šipky."""
    base = f'{val_txt}{join}{unit}'
    if ref_source != "lab" or flag not in ("high", "low"):
        return base
    sipka = "&#8593;" if flag == "high" else "&#8595;"
    return f'<span style="color:#C62828;font-weight:700">{base}&nbsp;{sipka}</span>'


def _rozmezi_cz_d66(lo, hi, des: int = 1) -> str:
    """„0,4&#8211;1,0" — pevný počet desetinných míst, desetinná čárka."""
    return _carka_d89(f"{float(lo):.{des}f}&#8211;{float(hi):.{des}f}")  # D8-9


def bazal_podil_veta_d66(podil) -> str:
    """⭐ D6-6 c: JEDNO znění podílu bazálu v celém reportu (S5-12, S5-10, S5-30).

    „Bazalni inzulin: X % celkove denni davky (ADA 2026 uvadi 30–50 %)" + citace
    L1-18. ⛔ „pouze", „v doporucenem rozmezi", „typicky 40–50 %", „40:60 az
    50:50 (ADA 2024)"; bez hodnotící barvy. Čísla ADA z ``BAZAL_PODIL_ADA_D66``
    stojí MEZI fragmenty katalogu (``report.d6.bazal_*``), citace MIMO ně.
    """
    lo, hi = BAZAL_PODIL_ADA_D66
    return (f"Bazální inzulin: {float(podil):.0f} % celkové denní dávky (ADA 2026 uvádí "
            f"{_rozmezi_cz_d66(lo, hi, 0)} %)" + cit("L1-18"))


def hypo_souvislost_detail(e: dict) -> str:
    """⭐ B24.4: údaje k souvislosti hypa z ``e["souvislost"]`` (+ M241 vzestup).

    Jen to, co v datech je: korekce bez jídla v 2 h před (a glykémie u ní),
    jinak rychlý inzulin v 2 h před, hodiny od posledního jídla, vzestup CGM.
    Chybějící údaj se vynechá (⛔ nepíše se 0)."""
    sv = e.get("souvislost") if isinstance(e.get("souvislost"), dict) else {}
    casti = []
    if sv.get("korekce_2h_u") is not None:
        t = f'korekce bez jídla v 2 h před hypem: {_cislo_cz(sv["korekce_2h_u"])} U'
        if sv.get("glykemie_pri_korekci") is not None:
            t += f', glykemie při korekci {_cislo_cz(sv["glykemie_pri_korekci"])} mmol/L'
        casti.append(t)
    elif sv.get("davky_2h_u") is not None:
        casti.append(f'rychlý inzulin v 2 h před hypem: {_cislo_cz(sv["davky_2h_u"])} U')
    if sv.get("jidlo_h_pred") is not None and float(sv["jidlo_h_pred"]) <= 24:
        casti.append(f'od posledního jídla: {_cislo_cz(sv["jidlo_h_pred"])} h')
    if e.get("m241_cgm_rise") is not None:
        casti.append(f'vzestup CGM 2&#8211;4 h před hypem: {_cislo_cz(e["m241_cgm_rise"])} mmol/L')
    return "; ".join(casti)


#: ⭐ B24.3 (3. 10. 2026): ISF se nepodařilo spočítat — ⛔ žádná čísla.
ISF_TEXT_NEPODARILO_B243 = ("<b>ISF se nepodařilo vypočítat.</b> Odhad z korekcí tentokrát "
                            "selhal; report proto neuvádí žádné číslo ISF.")
#: ⭐ B24.3: místo dřívější výzvy „Pro aktivaci: Podávejte korekční bolusy…".
ISF_TEXT_MALO_KOREKCI_B243 = ("<b>ISF zatím nelze odhadnout</b> &#8212; v datech je málo "
                              "izolovaných korekcí.")


def isf_vysvetleni_b243() -> str:
    """⭐ B24.3: popis výpočtu ISF PODLE KÓDU ``isf_service`` (K5-1) — čísla
    z jeho konstant, ⛔ ne z hlavy. Český text je celý fragment katalogu
    ``report.b24.isf_vysvetleni`` (test hlídá shodu s konstantami)."""
    from services import isf_service as _i

    return (
        "<b>ISF</b> (Insulin Sensitivity Factor) = o kolik mmol/L klesne glykemie po 1 U "
        "rychlého inzulinu. Počítá se jen z čistých korekcí, stejně jako návrh dávky: "
        f"pokles za {_i.CGM_WINDOW_H} h po korekci děleno inzulinem, který za tu dobu "
        f"opravdu zapůsobil; poslední jídlo aspoň {_i.MEAL_BEFORE_H} h před korekcí "
        f"(u jídla s pizza efektem {_i.MEAL_BEFORE_PIZZA_H} h); během okna žádné jídlo "
        f"ani záchranné sacharidy; pokrytí CGM aspoň {round(_i.CGM_COVERAGE_MIN * 100)} % "
        f"času okna; jeden senzor. Medián za posledních {_i.ODHAD_OKNO_DNI} dní; část dne "
        f"se použije od {_i.MIN_KOREKCI_BLOK} korekcí, celý den od {_i.MIN_KOREKCI_DEN} korekcí."
    )


def isf_odhad_pro_report(odhad) -> dict:
    """⭐ V2c-7: ``isf_service.IsfOdhad`` → JSON-bezpečný slovník pro renderer.

    Jen PŘEBÍRÁ čísla z ``odhad_isf`` (medián, počet různých korekcí,
    použitelnost podle minima 5 / 10) — nic nepřepočítává, aby report ukazoval
    PŘESNĚ to, s čím počítá návrh dávky.
    """
    from services import isf_service

    def _u(u) -> dict:
        return {
            "isf": u.isf,
            "pocet_korekci": u.pocet_korekci,
            "min_korekci": u.min_korekci,
            "pouzitelny": bool(u.pouzitelny),
            "rozsah": list(u.rozsah) if u.rozsah else None,
        }

    return {
        "k_okamziku": odhad.k_okamziku.isoformat(),
        "okno_dni": odhad.okno_dni,
        "min_blok": isf_service.MIN_KOREKCI_BLOK,
        "min_den": isf_service.MIN_KOREKCI_DEN,
        "bloky": [
            {"blok": b, "od": isf_service.TIME_BLOCKS[b][0], "do": isf_service.TIME_BLOCKS[b][1],
             **_u(odhad.bloky[b])}
            for b in isf_service.BLOKY
        ],
        "den": _u(odhad.den),
    }


def json_for_script(obj) -> str:
    """JSON pro vložení do ``<script>``: ``<`` ⇒ ``\\u003c`` (⭐ V2b-11).

    ``json.dumps`` neescapuje ``<`` ⇒ název jídla ``</script><img onerror=…>``
    by ukončil skript. ``\\u003c`` je v JS/JSON tentýž znak, data se nemění.
    """
    return json.dumps(obj).replace("<", "\\u003c")


def vynechana_jidla_pokryti_html(pocet) -> str:
    """⭐ V3-1 (V5-C): „N jídel vynecháno — senzor pokryl méně než 70 % okna".

    ``pocet`` = ``meal_*_excluded_low_coverage`` z exportu; ``None`` / 0
    (starý export, nic nevypadlo) ⇒ prázdný řetězec."""
    try:
        n = int(pocet or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    from services.meal_auc_service import MIN_POKRYTI_SROVNANI_PCT

    if n == 1:
        slovo = "jídlo vynecháno"
    elif 2 <= n <= 4:
        slovo = "jídla vynechaná"
    else:
        slovo = "jídel vynecháno"
    return (
        '<div style="margin-top:6px;padding:6px 10px;background:#F5F5F5;border-left:3px solid #9E9E9E;'
        'border-radius:0 4px 4px 0;font-size:11px;color:#555">'
        f'&#8505; {n} {slovo} ze srovnání &#8212; senzor pokryl méně než '
        f'{MIN_POKRYTI_SROVNANI_PCT:.0f}&#160;% okna po jídle (nelze porovnat, ne &#8222;dobrá&#8220; jídla).</div>'
    )


def hypo_duration_label(event: dict) -> str:
    """⭐ C11 (audit 2026-09-23, V3-A výpočet / V3-B render): délka hypo epizody.

    Epizoda, která trvala do KONCE DAT (``ongoing_at_data_end`` True), má
    ``duration_min`` jen jako DOLNÍ mez — její konec nikdo neviděl ⇒
    „≥ N min (konec mimo data)". ⛔ Nepsat to jako přesnou délku.

    ⭐ NOC-REP-03 / B20.6 (3. 10. 2026): epizoda, jejíž konec nikdo neviděl
    kvůli VÝPADKU dat (``konec_pozorovan`` False, B20.1), má délku také jen
    jako dolní mez ⇒ „≥ N min (konec nepozorovan)". Chybějící klíč (starší
    payload) = beze změny.
    """
    d = event.get("duration_min", 0)
    if event.get("ongoing_at_data_end") is True:
        return f'&#8805;&#160;{_esc(d)}&#160;min (konec mimo data)'
    if event.get("konec_pozorovan") is False:
        return f'&#8805;&#160;{_esc(d)}&#160;min (konec nepozorován)'
    return f'{_esc(d)}m'


def zotaveni_bunka_text(event: dict) -> str:
    """⭐ D1-1 (3. 10. 2026, N3-B20.6-2): buňka „doba zotavení" v tabulkách hyp.

    Jen ``zotaveni_min`` (B20.6: začátek epizody → potvrzený konec), ⛔ ne
    stará ``recovery_time_min``. Bez hodnocení — žádný práh „> 45 min".
    Konec nepozorován ⇒ „bez konce v datech" (⛔ nikdy číslo, DK11);
    starší payload bez údaje ⇒ „—".
    """
    z = event.get("zotaveni_min")
    if z is not None:
        return f'{_esc(z)} min'
    if event.get("konec_pozorovan") is False:
        return 'bez konce v datech'
    return '—'


def _zotaveni_bunka_styl(event: dict) -> str:
    """⭐ D1-1: číslo bez barvy (⛔ červeně > 45 min); bez údaje šedě."""
    return '' if event.get("zotaveni_min") is not None else ' style="color:#888"'


#: ⭐ D1-3 (3. 10. 2026, N3-B25-11): věty u spánku a Wellness Score = POPIS
#: DAT, ⛔ tvrzení o příčině („způsobuje / zvyšuje inzulinovou rezistenci").
#: ⭐ D2-4 (3. 10. 2026): obecná věta o literatuře má citaci `L4-42` (Spiegel
#: 2005, J Appl Physiol — ověřil auditor, je v `ZDROJE.md`); dřívější
#: „Spiegel K. et al. Sleep 2005" byla chybná. Značka citace stojí ZA českou
#: větou ⇒ klíč `report.p3b.correlation_between_sleep_duration_mean_morning`
#: dál sedí a anglická verze dostane stejné číslo. Překlad: `report.p3b.*`.
_D13_SPANEK_POPIS = (
    'Korelace mezi délkou spánku a průměrnou glykem. ráno (06:00-10:00): graf jen popisuje, '
    'jestli ve dnech s kratším spánkem bývá ranní glykemie ve vašich datech vyšší nebo nižší '
    '(souvislost ve vašich datech, ne příčina). Literatura popisuje souvislost krátkého spánku '
    's nižší citlivosti na inzulin.'
) + cit("L4-42")
_D13_WELLNESS_POPIS = (
    'Ve dnech s nižším Wellness Score (únava, stres, špatný spánek) může být glykemie ve vašich '
    'datech jiná než v ostatních dnech &#8212; souvislost ve vašich datech, ne příčina.'
)

#: ⭐ D3-2 (4. 10. 2026, K-D2-3): pohyb = POPIS DAT + JEDNA obecná věta
#: o literatuře s citací `L4-27` (Riddell 2017, konsenzus k pohybu u T1D).
#: ⛔ Žádné číslo z plného textu („24–72 h", „exercise window" — NEOVĚŘENO,
#: paywall), ⛔ tvrzení o příčině v datech pacienta. Značka citace stojí ZA
#: českou větou (vzor `_D13_SPANEK_POPIS`) ⇒ klíč `report.d3.pohyb_literatura`
#: sedí a anglická verze dostane stejné číslo. Stejná věta je v sekci kroků
#: s daty i bez dat.
_D32_POHYB_POPIS_DAT = (
    'Graf jen popisuje, jestli ve dnech s více kroky bývá glykemie ve vašich datech jiná '
    '&#8212; souvislost ve vašich datech, ne příčina.'
)
_D32_POHYB_LITERATURA = (
    'Literatura popisuje, že po fyzické zátěži bývá citlivost na inzulin vyšší a riziko '
    'hypoglykemie může trvat i hodiny po skončení.'
) + cit("L4-27")
#: ⭐ D6-2 a (5. 10. 2026, S5-65): GMI × laboratorní HbA1c — místo verdiktu
#: shody věta z TÉHOŽ zdroje, ze kterého vzorec GMI pochází (L4-04,
#: Bergenstal 2018): rozdíl ≥ 0,3 bodu má 51 %, ≥ 0,5 bodu 28 % lidí. Čísla
#: jsou ze zdroje (ne z dat pacienta) ⇒ součást fragmentu katalogu
#: (`report.d6.gmi_studie` / `report.d6.gmi_studie_diakritika`); citace ZA větou.
#: Řádek v tabulce CGM je bez diakritiky, sekce 🧪 s diakritikou (jako okolí).
_GMI_HBA1C_STUDIE_D62 = (
    'Ve studii, ze které vzorec GMI pochází, měla rozdíl alespoň 0,3 bodů asi polovina '
    'lidí (51 %) a alespoň 0,5 bodů 28 %.'
)
_GMI_HBA1C_STUDIE_D62_CS = (
    'Ve studii, ze které vzorec GMI pochází, měla rozdíl alespoň 0,3 bodů asi polovina '
    'lidí (51 %) a alespoň 0,5 bodů 28 %.'
)
#: ⭐ D4-3 (5. 10. 2026, K-D3-2): JEDEN blok „popis dat + věta o literatuře"
#: pro všechny tři varianty sekce kroků bez analýzy (žádná data / zdroj kroků
#: chybí / nedostatek dat < 5 dní). Česká věta = fragment katalogu
#: `report.p3b.physical_activity_increases_cellular_insulin_sen` (EN sedí).
_D43_POHYB_BEZ_ANALYZY_HTML = (
    '<div class="se">Sekce popisuje, jestli ve dnech s více kroky bývá glykemie ve vašich '
    'datech jiná než v ostatních dnech &#8212; souvislost ve vašich datech, ne příčina. '
    + _D32_POHYB_LITERATURA + '</div>'
)


def stacking_jmenovatel_text(stats: dict) -> str:
    """⭐ D1-4 (3. 10. 2026, B24.6): „{k} z {n} dávek se známým aktivním
    inzulinem (u {m} dávek neznámý)" — k = stacking, n = dávky se známým IOB
    (jmenovatel procenta), m = dávky s neznámým IOB. Payload bez
    ``doses_with_iob`` (starší cache) ⇒ prázdný řetězec (⛔ nedomýšlet)."""
    n = (stats or {}).get("doses_with_iob")
    if n is None:
        return ""
    k = int(stats.get("total_stacking_events", 0) or 0)
    m = int(stats.get("doses_unknown_iob", 0) or 0)
    return f'{k} z {int(n)} dávek se známým aktivním inzulinem (u {m} dávek neznámý)'


def stacking_dost_dat_d22(stats: dict) -> bool:
    """⭐ D2-2 (3. 10. 2026, K-D1-2): smí report ukázat procento stackingu,
    insight a pravidlo? Jen když ``doses_with_iob`` ≥
    ``export_report.STACKING_MIN_ZNAMYCH_DAVEK`` (20; pragmatické minimum
    majitele 3. 10., ne konsenzus). Chybějící klíč (starší payload) ⇒ False
    (DK11: chybějící ≠ dost dat)."""
    from routers.export_report import STACKING_MIN_ZNAMYCH_DAVEK
    n = (stats or {}).get("doses_with_iob")
    if n is None:
        return False
    return int(n) >= STACKING_MIN_ZNAMYCH_DAVEK


def stacking_malo_dat_text_d22(stats: dict) -> str:
    """⭐ D2-2: „málo dat: {n} dávek se známým aktivním inzulinem (potřeba ≥ 20)";
    bez klíče ``doses_with_iob`` ⇒ „málo dat: počet dávek se známým aktivním
    inzulinem chybí v datech (potřeba ≥ 20)" (⛔ nedomýšlet 0)."""
    from routers.export_report import STACKING_MIN_ZNAMYCH_DAVEK
    n = (stats or {}).get("doses_with_iob")
    # ⭐ D3-3 (4. 10. 2026, K-D2-2): všechny varianty „málo dat" doplní
    # „u {m} dávek neznámý", když je údaj (``doses_unknown_iob``) v datech;
    # starší payload bez klíče ⇒ beze změny (⛔ nedomýšlet 0).
    m = (stats or {}).get("doses_unknown_iob")
    if n is None:
        if m is None:
            return (f'málo dat: počet dávek se známým aktivním inzulinem chybí v datech '
                    f'(potřeba &#8805; {STACKING_MIN_ZNAMYCH_DAVEK})')
        return (f'málo dat: počet dávek se známým aktivním inzulinem chybí v datech '
                f'(u {int(m)} dávek neznámý; potřeba &#8805; {STACKING_MIN_ZNAMYCH_DAVEK})')
    # ⭐ D4-5 b (5. 10. 2026, K-D3-4): tvar slova u čísla na začátku
    # („1 davka", „2 davky", „5 davek"); „u {m} davek" je 2. pád ⇒ beze změny.
    _tvar = davka_tvar_d45(int(n))
    if m is None:
        return (f'málo dat: {int(n)} {_tvar} se známým aktivním inzulinem '
                f'(potřeba &#8805; {STACKING_MIN_ZNAMYCH_DAVEK})')
    return (f'málo dat: {int(n)} {_tvar} se známým aktivním inzulinem '
            f'(u {int(m)} dávek neznámý; potřeba &#8805; {STACKING_MIN_ZNAMYCH_DAVEK})')


def davka_tvar_d45(n: int) -> str:
    """⭐ D4-5 b (5. 10. 2026): tvar „dávka" (bez diakritiky jako šablona)
    v 1. pádě za číslem: 1 ⇒ „davka", 2–4 ⇒ „davky", 0 a 5+ ⇒ „davek".
    EN přes fragmenty katalogu ``report.d4.stk_davka_*`` („dose" / „doses")."""
    if n == 1:
        return "dávka"
    if 2 <= n <= 4:
        return "dávky"
    return "dávek"


def stacking_jen_nezname_d33(stats: dict) -> bool:
    """⭐ D3-3 (4. 10. 2026, K-D2-2): ``has_data`` False, ale rychlé dávky
    v období jsou a u žádné není známý aktivní inzulin (``doses_unknown_iob``
    > 0) ⇒ sekce „Dávka na dávku" se ukáže s „málo dat: 0 …". Žádné rychlé
    dávky (0) nebo starší payload bez klíče ⇒ False (sekce chybí jako dřív)."""
    st = stats or {}
    if st.get("has_data"):
        return False
    return int(st.get("doses_unknown_iob") or 0) > 0


def procento_pod_prahem_cervene_b207(metrika: str, hodnota, *, senior: bool = False) -> bool:
    """⭐ D1-2 (3. 10. 2026, N3-B20.7-1 / B18-2): má být PROCENTO času pod
    3,9 / pod 3,0 červeně? Jediný zdroj = ``export_report.SEMAFOR_PRAHY_B207``
    (táž tabulka jako semafor bloků B20.7):

    * ``"pod_3_0"`` ⇒ červeně při ≥ 1 %;
    * ``"pod_3_9"`` ⇒ červeně při ≥ 4 % (od 65 let, ``senior``, ≥ 1 %).

    Jinak ⛔ žádná varovná barva — ani oranžový mezistupeň. Neznámá hodnota
    (None) ⇒ False (DK11: chybějící ≠ nález). 🪤 Dřív: pod 3,0 červeně už
    od > 0 % a KPI dlaždice oranžově od > 0 %. POČTY událostí pod 3,0
    (banner, „Noční L2") se řídí jinak — červeně od 1 události (B20.8).
    """
    from routers.export_report import SEMAFOR_PRAHY_B207
    if hodnota is None:
        return False
    if metrika == "pod_3_9":
        prah = SEMAFOR_PRAHY_B207["pod_3_9_65" if senior else "pod_3_9"]
    else:
        prah = SEMAFOR_PRAHY_B207[metrika]
    return float(hodnota) >= prah


def cil_pod_3_9_d21(*, senior: bool = False) -> float:
    """⭐ D2-1 (3. 10. 2026, K-D1-1): cíl času pod 3,9 („< X %") z JEDINÉ
    tabulky ``export_report.SEMAFOR_PRAHY_B207`` — ``pod_3_9`` (4 %), od 65 let
    (``age_group == "senior"``, Q18 / B19.5) ``pod_3_9_65`` (1 %). Pediatrie
    beze změny (4 %). Všechna místa reportu (KPI TBR1, banner, pruh, insight,
    poznámka, pravidlo „TBR má prioritu", souhrn) porovnávají ``tbr1 >= cíl``
    = červeně / nad cílem, stejně jako tabulka. ⛔ Žádná vlastní kopie čísel,
    ⛔ žádný oranžový mezistupeň (dřív KPI oranžově od 2 %, pravidlo od 6 %)."""
    from routers.export_report import SEMAFOR_PRAHY_B207
    return float(SEMAFOR_PRAHY_B207["pod_3_9_65" if senior else "pod_3_9"])


def _fmt_cil_d21(cil: float) -> str:
    """4.0 → „4", 1.0 → „1" (česká desetinná čárka, kdyby cíl nebyl celý)."""
    return _carka_d89(f"{cil:g}")  # D8-9


def cil_pod_3_9_text_d21(*, senior: bool = False, velke: bool = False,
                         v_zavorce: bool = False) -> str:
    """⭐ D2-1: text cíle pod 3,9 z tabulky — „cil &lt;4 %", od 65 let
    „cil &lt;1 % (od 65 let)" (``v_zavorce`` = uvnitř závorky: „…, od 65 let").
    Fragmenty ``report.d2.*`` v ``locales/cs.py`` / ``en.py``."""
    cil = cil_pod_3_9_d21(senior=senior)
    txt = f'{"Cíl" if velke else "cíl"} &lt;{_fmt_cil_d21(cil)} %'
    if senior:
        txt += ", od 65 let" if v_zavorce else " (od 65 let)"
    return txt


def correlation_strength_label(r: float) -> str:
    """⭐ R13 (audit 2026-09-23, V3-B): POPISNÁ síla souvislosti z Pearsonova r.

    ⛔ Ne „statisticky významná" — |r| > 0,3 při N = 7 významnost nezaručuje
    (p-hodnota se nepočítá). Jen slovní popis velikosti |r|; směr řeší
    volající podle ZNAMÉNKA.
    """
    # Pásma podle `docs/CLINICAL-CALCULATIONS.md` §17.1 (> 0,7 silná,
    # > 0,5 střední, > 0,3 slabá, jinak velmi slabá).
    a = abs(float(r))
    if a <= 0.3:
        return "velmi slabá"
    if a <= 0.5:
        return "slabá"
    if a <= 0.7:
        return "střední"
    return "silná"


def correlation_direction_label(r: float) -> str:
    """Směr souvislosti podle znaménka r (⭐ R13: dřív se znaménko ignorovalo)."""
    return "kladná" if float(r) > 0 else "záporná" if float(r) < 0 else "žádná"


#: ⭐ B25.2 (3. 10. 2026, M-126): síla z `export_report.korelace_s_nejistotou`
#: → ASCII popisek šablony (překlad přes `locales`).
_B25_SILA_POPIS = {"zatim_nejiste": "zatím nejisté", "slaba": "slabá",
                   "stredni": "střední", "silna": "silná"}


def korelace_s_intervalem_text(k: dict, *, jednotka: str = "dni") -> str:
    """⭐ B25.2: „r −0.22 (95% interval −0.64; +0.31), n = 16 dni — zatim
    nejiste". ``k`` = výstup ``korelace_s_nejistotou`` (nebo starší dict
    jen s r, n ⇒ bez intervalu, síla „zatím nejisté")."""
    _r = k.get("r")
    if not isinstance(_r, (int, float)):
        return ""
    _lo, _hi = k.get("ci_low"), k.get("ci_high")
    _int = (f' (95% interval {_cislo_cz_znam_be4(float(_lo), 2)}; {_cislo_cz_znam_be4(float(_hi), 2)})'
            if isinstance(_lo, (int, float)) and isinstance(_hi, (int, float)) else '')
    _jed = "týdnů" if jednotka == "weeks" else "dní"
    _sila = _B25_SILA_POPIS.get(k.get("sila") or "zatim_nejiste", "zatím nejisté")
    return f'r {_cislo_cz_znam_be4(float(_r), 2)}{_int}, n = {int(k.get("n") or 0)} {_jed} &#8212; {_sila}'


def korelace_z_r_n_r14(r, n) -> dict | None:
    """⭐ R-1.4 (6. 10. 2026, DO-4 / DO-5): z holého ``r`` a ``n`` (spánek ×
    ranní glykémie, kroky × glykémie — ``export_report`` je dává bez intervalu)
    spočítá 95% interval a sílu TÝMIŽ funkcemi jako ostatní korelace
    (``export_report.interval_korelace`` / ``sila_korelace``, jen import —
    ⛔ výpočet r ani prahy se nemění). ``None`` = r chybí (šablona pak ukáže
    původní text z exportu, nic nezmizí potichu)."""
    if isinstance(r, bool) or not isinstance(r, (int, float)):
        return None
    try:
        _n = int(n or 0)
    except (TypeError, ValueError):
        _n = 0
    out = {"r": float(r), "n": _n, "ci_low": None, "ci_high": None,
           "sila": "zatim_nejiste"}
    if _n <= 3:
        return out
    from routers.export_report import interval_korelace, sila_korelace
    _lo, _hi = interval_korelace(float(r), _n)
    out.update(ci_low=_lo, ci_high=_hi, sila=sila_korelace(_lo, _hi))
    return out


def korelace_veta_r14(k: dict, *, jednotka: str, veta_nizsi: str, veta_vyssi: str) -> str:
    """⭐ R-1.4: JEDNO pravidlo pro text korelace — podle 95% intervalu.

    * „zatím nejisté" (interval prochází nulou / blíž nule než 0,3) ⇒ jen
      ``souvislost (r) −0,45 (95% interval −0,77; +0,08), n = 15 noci s daty
      — zatim nejiste``, ⛔ žádná věta o směru;
    * jinak věta o směru podle znaménka r + síla (``_B25_SILA_POPIS``).
    Dřív směr podle znaménka r a |r| > 0,3 bez intervalu (DO-4) a u kroků
    „Bez vyznamne korelace" (DO-5). Čísla s desetinnou čárkou jen v CZ."""
    _r = float(k["r"])
    _lo, _hi = k.get("ci_low"), k.get("ci_high")
    _int = (f' (95% interval {_carka_d89(f"{float(_lo):+.2f}")}; '
            f'{_carka_d89(f"{float(_hi):+.2f}")})' if _lo is not None and _hi is not None else '')
    _sila = _B25_SILA_POPIS.get(k.get("sila") or "zatim_nejiste", "zatím nejisté")
    _zaklad = (f'souvislost (r) {_carka_d89(f"{_r:+.2f}")}{_int}, '
               f'n = {int(k.get("n") or 0)} {jednotka} &#8212; {_sila}')
    if (k.get("sila") or "zatim_nejiste") == "zatim_nejiste" or _r == 0:
        return f'<b>{_zaklad}</b>'
    return f'<b>{veta_nizsi if _r < 0 else veta_vyssi}</b><br><small style="color:#666">{_zaklad}</small>'


def _korelace_sledujeme_html(polozky: list) -> str:
    """⭐ B25.2 (M-126): 🔬 seznam „Sledujeme — zatím nejisté". Každá položka
    s r, 95% intervalem a n; s přibývajícími daty se může přesunout do
    hlavního boxu „Vzorce v tvých datech" (nic nezmizí potichu)."""
    if not polozky:
        return ""
    _radky = "".join(
        f'<li>{_p.get("icon", "")} <b>{_p.get("title", "")}</b>: '
        f'{korelace_s_intervalem_text(_p.get("korelace") or {}, jednotka=(_p.get("korelace") or {}).get("jednotka", "days"))}</li>'
        for _p in polozky)
    return (
        '<div class="se" style="margin-top:10px">'
        '<b>&#128300; Sledujeme &#8212; zatím nejisté</b><br>'
        '<span style="font-size:11px;color:#888">Souvislosti, u kterých je 95% interval ještě '
        'moc široký (prochází nulou nebo je blíž nule než 0,3) nebo je málo dní (méně než 30). '
        'S přibývajícími daty se mohou přesunout do vzorců. Souvislost, ne příčina.</span>'
        f'<ul style="margin:6px 0 0;padding-left:18px;font-size:11px;color:#555;line-height:1.6">{_radky}</ul>'
        '</div>'
    )


def build_rebound_scale_note(rebound: dict) -> str:
    """⭐⭐ DVĚ MĚŘÍTKA REBOUND RATE, OBĚ VIDĚT (rozhodnutí majitele 23. 9. 2026).

    Týž vzor jako ``build_tir_scale_note`` (18. 9. 2026), jen s obrácenými
    rolemi: u reboundu je HLAVNÍ číslo za MEZINÁRODNÍM prahem 10,0 mmol/L
    (`export_report._REBOUND_THRESHOLD_MMOL`, z něj je verdikt „riziko")
    a VEDLEJŠÍ za horní mezí PACIENTA (`user_profiles.target_high`).

    Vrací HTML fragment, který se připojí POD hlavní hodnotu v buňce
    ukazatele („Post-hypo Rebound Rate"). ⛔ Dvě čísla bez vysvětlení jsou
    horší než jedno — u obou je napsáno, co to je, a věta „ze stejných dat,
    ale za jiný práh — nejde o rozpor" tu je DOSLOVA (jako u TIR).

    Čtyři stavy (klíče z ``_calc_rebound_rate``):
      * klíč ``patient_threshold_mmol`` v datech CHYBÍ (starší snapshot /
        starý slovník) ⇒ ``''`` — nic se nedomýšlí;
      * je ``None`` ⇒ pacient vlastní horní mez v profilu NEMÁ ⇒ píše se,
        že druhé číslo nejde spočítat. ⭐⭐ *Chybějící údaj je NEZNALOST* —
        ⛔ NIKDY nedosadit 10,0 a tvářit se, že je to „jeho" práh;
      * shoduje se s 10,0 ⇒ ⛔ ne dvakrát totéž — řekne se, že se shodují;
      * liší se ⇒ vedlejší číslo „K z M = P %" + vysvětlení. Když není
        hodnotitelná ani jedna příhoda (``rebound_rate_patient_pct`` None),
        nepíše se nic — hlavní buňka už říká, že data nejsou.

    📌 Module-level ZÁMĚRNĚ (viz ``build_tir_scale_note``) — jde testovat
    bez kompletního DTO.
    """
    if "patient_threshold_mmol" not in rebound:
        return ''
    _p_thr = rebound.get("patient_threshold_mmol")
    _span = '<br><span style="font-size:10px;font-weight:400;color:#555">'
    if _p_thr is None:
        return (_span + '<b>Vedlejší</b> (za horní mezí pacienta): &#8212; '
                'pacient nemá v profilu vlastní horní mez, druhé číslo nelze spočítat.'
                '</span>')
    _p_lbl = _carka_d89(f'{float(_p_thr):.1f}')  # D8-9
    if rebound.get("patient_threshold_is_intl"):
        return (_span + f'Horní mez pacienta ({_p_lbl} mmol/L) se shoduje s mezinárodním '
                'prahem, obě čísla jsou proto stejná.</span>')
    _p_pct = rebound.get("rebound_rate_patient_pct")
    if _p_pct is None:
        return ''
    _p_n = rebound.get("rebound_count_patient", 0)
    _m = rebound.get("rebound_evaluable", 0)
    # ⭐ D6-4a (5. 10. 2026, S5-06): vpravo uz neni verdikt „riziko", jen popis
    # dat z hlavniho cisla ⇒ „Verdikt vpravo…" → „Popis vpravo…"; prah z dat
    # (`threshold_mmol`, starsi payload ⇒ STD_TIR_HIGH), cislo MIMO fragment.
    _thr_d64 = rebound.get("threshold_mmol")
    if not isinstance(_thr_d64, (int, float)):
        _thr_d64 = STD_TIR_HIGH
    _thr_d64_lbl = _carka_d89(f'{float(_thr_d64):.1f}')  # D8-9
    return (_span + f'<b>Vedlejší</b> (za horní mezí <b>pacienta</b> &gt;{_p_lbl} mmol/L): '
            f'<b>{_p_pct:.0f}%</b> ({_p_n} z {_m} hodnotitelných příhod). '
            'Obě čísla jsou <b>ze stejných dat, ale za jiný práh</b> &#8212; nejde o rozpor. '
            # ⭐ R-1.6 (6. 10. 2026, N-7): „Popis vpravo" odkazoval na rozvržení
            # obrazovky ⇒ jmenovitě sloupec tabulky „Co meri".
            f'Popis ve sloupci Co měří je jen z hlavního čísla (mezinárodní práh {_thr_d64_lbl}).</span>')


def _hypo_okno_label(e: dict) -> str:
    """⭐ B20.2 (3. 10. 2026, M-107): štítek epizody v tabulce hyp — úroveň
    + okno podle ZAČÁTKU epizody (`services.denni_okna`): „Noc" 00:00–05:59,
    „Pozdni vecer" 22:00–23:59, jinak „Den"; epizoda přes půlnoc dostane
    „(pres pulnoc)". Dřív „Noc"/„Den" (22–23 h = „Den")."""
    _lvl = "L2" if e.get("level") == 2 else "L1"
    _okno = ("Noc" if e.get("nocturnal") else
             "Pozdní večer" if e.get("pozdni_vecer") else "Den")
    return f"{_lvl} {_okno}" + (" (přes půlnoc)" if e.get("pres_pulnoc") else "")


@_s_jazykem_cisel_d89  # ⭐ D8-9: desetinný oddělovač podle `locale`
def _build_html(data, agp: list, for_pdf: bool = False, expires_str: str = "", remaining_str: str = "",
                snapshots: list | None = None, locale: str = "cs") -> str:
    """Generate complete HTML report with inline CSS + Chart.js."""
    tir = data.cgm.tir_percent
    tbr1 = data.cgm.tbr1_percent
    tar1 = data.cgm.tar1_percent
    # ⭐ 2026-08-27: pásmo POD CÍLEM PACIENTA (v < target_low).
    # ⛔ NENÍ to TBR! TBR (`tbr1`) má fixní klinický práh 3,9 mmol/L a se
    # `tir` se u pacienta s cílem začínajícím pod 3,9 PŘEKRÝVÁ — pruh „Cas
    # v rozmezich" pak vypisoval čísla, která dala přes 100 % (reálný nález:
    # hodinky ukázaly 17 + 88 + 0 = 105 %, report kreslil totéž).
    # `below_t + tir + tar1` je rozklad → vždy 100 %.
    # Fallback na `tbr1` je jen pro data z doby před tímhle polem; u výchozího
    # cíle 3,9 jsou obě čísla stejná, takže se tím nic neposune.
    below_t = getattr(data.cgm, "below_target_percent", None)
    if below_t is None:
        below_t = tbr1
    # ⭐ B18.1 (2. 10. 2026, M-102): MEZINÁRODNÍ „nad 10,0" (cíl < 25 %)
    # a rozpad 10,1–13,9. ⛔ `tar1` je nad HORNÍ MEZÍ PACIENTA — hodnotit
    # proti 25 % se smí jen `tar_std`. Chybí-li pole (starší data), u horní
    # meze 10,0 je `tar1` totéž číslo; jinak zůstane None ⇒ „—" (DK11).
    tar_std = getattr(data.cgm, "tar_std_percent", None)
    tar_std_l1 = getattr(data.cgm, "tar_std_l1_percent", None)

    # ⭐⭐ B21.4 (2. 10. 2026, M-116): AGP podle počtu DNÍ S DATY (≥ 70 % dne,
    # B21.2): ≥ 14 normálně [L4-17]; 10–13 štítek „orientační"; < 10 se AGP
    # NEKRESLÍ (jediné noční hypo by udělalo „pásmo 5 %") — denní křivky
    # zůstávají. `None` (data bez B21.2) ⇒ beze změny (kreslí se).
    _agp_dny = getattr(data.quality, "days_with_data", None)
    _agp_malo_dni = _agp_dny is not None and _agp_dny < 10
    _agp_orientacni = _agp_dny is not None and 10 <= _agp_dny < 14
    if _agp_malo_dni:
        agp = []
    _agp_malo_dni_html = (
        f'<div style="font-size:12px;color:#555;padding:10px 14px;background:#f5f5f5;border-radius:6px">'
        f'&#8505; AGP se kreslí od 10 dní dat &#8212; tento report má {_agp_dny} '
        f'dní s &#8805;70&#160;% dat. Denní křivky jsou níže.</div>'
    ) if _agp_malo_dni else ''
    _agp_orientacni_html = (
        '<span style="font-size:10px;padding:2px 6px;border-radius:10px;background:#FFF3E0;'
        'color:#E65100;font-weight:700;margin-left:6px;vertical-align:middle">'
        'orientační (10&#8211;13 dní dat)</span>'
    ) if _agp_orientacni else ''
    agp_json = json.dumps(agp) if agp else "[]"
    dtir_json = json.dumps(data.cgm.daily_tir) if data.cgm.daily_tir else "[]"
    dtdd_json = json.dumps(data.insulin.daily_tdd) if data.insulin.daily_tdd else "[]"

    # M150h: Advanced metrics
    adv = data.advanced if hasattr(data, "advanced") and data.advanced else {}
    # M297: Data sources used — extract early for labels/table
    _dsu = adv.get("data_sources_used") or {}
    # ⭐ 2026-09-09 — KTERÉ WEARABLES PACIENT MÁ (services/wearable_source_registry).
    # Tři stavy per zdroj: used / connected_no_data / not_used. Šablona z toho
    # rozhoduje, co VŮBEC nekreslit (⚪ nepoužívá → mlčet), kde říct „data
    # chybí" (⛔ má, ale neteče) a jak sestavit sekci „Zdroje dat" na začátku.
    # ⛔ Žádný seznam zdrojů tady — všechno se iteruje z přehledu (registr).
    # Bez přehledu (starší data / selhání registru) se šablona chová jako dřív.
    _wsrc = adv.get("wearable_sources") or {}
    _wsrc_state = {s["key"]: s["state"] for s in _wsrc.get("sources", [])}
    # ⭐ DVA texty pro chybějící obsah (zadání majitele) — z registru, ⛔ ne
    # opsané sem, ať se nerozejdou: „Tato data pacient nesbírá" ⇄ „Data za
    # toto období chybí".
    from services import wearable_source_registry as _wsr_txt
    _wsr_abs_no_data = _wsr_txt.ABSENT_TEXT_NO_DATA
    _wsr_abs_not_collected = _wsr_txt.ABSENT_TEXT_NOT_COLLECTED

    def _has_wear(key: str) -> bool:
        """Pacient zdroj MÁ (používá, nebo má připojený bez dat).
        Bez přehledu → True = staré chování (texty se ukážou jako dřív)."""
        if not _wsrc:
            return True
        return _wsrc_state.get(key) in ("used", "connected_no_data")

    def _has_any_wear(*keys: str) -> bool:
        return any(_has_wear(k) for k in keys)

    _wsrc_label = {s["key"]: s["label"] for s in _wsrc.get("sources", [])}
    _wsrc_noun = {s["key"]: s["device_noun"] for s in _wsrc.get("sources", [])}

    def _wear_hint(key: str, hint: str, *, absent: str = "") -> str:
        """Rada typu „Noste Garmin…" JEN pacientovi, který zdroj má.
        Komu zdroj chybí, dostane ``absent`` (typicky prázdno nebo neutrální
        věta) — ⛔ nikdy výzvu k nošení zařízení, které nevlastní."""
        return hint if _has_wear(key) else absent

    def _wear_reconnect_hint(key: str) -> str:
        """Rada z registru pro stav ⛔ „připojeno, ale data nechodí" (jinak '')."""
        for _s in _wsrc.get("sources", []):
            if _s["key"] == key and _s.get("reconnect_hint"):
                return _s["reconnect_hint"]
        return ""

    def _absence_box(source_keys: tuple, *, what: str = "") -> str:
        """⭐ Zadání majitele (2026-09-09): sekce se ⛔ NEMAŽE — nadpis zůstane a
        pod ním je jeden ze DVOU textů:
          ⚪ „Tato data pacient nesbírá"  — žádný ze zdrojů sekce nemá,
          ⛔ „Data za toto období chybí"  — zdroj má připojený, nic nedorazilo.
        Vrací '' když aspoň jeden zdroj pacient POUŽÍVÁ (sekce si obsah řeší
        sama — „málo dat" je jiná informace) nebo když přehled chybí (staré
        chování). ``what`` = lidsky, o jaká data jde („Body Battery a stres")."""
        from services import wearable_source_registry as _wsr_a
        _ab = _wsr_a.absence_for(source_keys, _wsrc)
        if not _ab:
            return ""
        _dev = ", ".join(_ab.get("devices") or [])
        _what = f' ({what})' if what else ''
        if _ab["kind"] == _wsr_a.ABSENCE_NO_DATA:
            return (
                '<div style="padding:12px 16px;background:#FFF3E0;border-left:4px solid #FF9800;'
                'border-radius:0 6px 6px 0;font-size:12px;color:#E65100">'
                f'&#9888; <b>{_ab["text"]}</b>{_what} &#8212; zařízení je připojené ({_dev}), ale za sledované '
                f'období nedorazila žádná data.'
                + (f' <span style="color:#795548">{_ab["hint"]}</span>' if _ab.get("hint") else '')
                + '</div>'
            )
        return (
            '<div style="padding:12px 16px;background:#FAFAFA;border-left:3px solid #BDBDBD;'
            'border-radius:0 6px 6px 0;font-size:12px;color:#757575">'
            f'&#9898; <b>{_ab["text"]}</b>{_what} &#8212; pacient nepoužívá zařízení, které je měří '
            f'({_dev}). Nejde o výpadek sběru dat.</div>'
        )

    def _absent_section(title_html: str, source_keys: tuple, *, what: str = "",
                        extra_html: str = "") -> str:
        """Celá sekce „nadpis + text" (viz ``_absence_box``); '' = použij staré chování."""
        _box = _absence_box(source_keys, what=what)
        if not _box:
            return ""
        return f'<div class="sec"><div class="st">{title_html}</div>{_box}{extra_html}</div>'
    # M217: Patient target range — read early so all HTML sections can use it
    _up_early = adv.get("user_profile") or {}
    _tir_low_html = float(_up_early.get("target_low") or 3.9)
    _tir_high_html = float(_up_early.get("target_high") or 10.0)
    # FB-R1 2026-07: headline TIR se počítá za PROFILOVÝM cílem (_tir_low..high).
    # Když je cíl užší než ADA 3,9–10, NELZE ho labelovat ADA cílem „≥70 %" (lékař
    # by srovnával úzký rozsah s ADA prahem). Pro nestandardní rozsah ukaž rozsah.
    #
    # ⚠️ OPRAVA 2026-08-27: test se ptal JEN na horní mez, takže cíl typu
    # 3,5–10,0 (dolní mez POD konsenzem) se tvářil jako standardní — dostal
    # nálepku „Cil: ≥ 70%" a poznámka se standardním TIR se vůbec neukázala,
    # přestože TIR za širším rozsahem vychází vyšší než ADA TIR. Teď musí
    # sedět OBĚ meze; jinak se ukáže rozsah + poznámka se standardním TIR.
    # ⭐ R22 (audit 2026-09-23, V3-B): i horní mez OBOUSTRANNĚ — cíl
    # 3,9–13,0 dřív dostal nálepku „Cil: ≥ 70%". V6-Z (PREDAT V3-15): jediná
    # definice = `is_standard_tir_range` (test je behaviorální, render).
    _tir_is_standard = is_standard_tir_range(_tir_low_html, _tir_high_html)
    # ⭐ 18. 9. 2026: rozsah je v popisku VŽDY (dřív u standardního cíle jen
    # „Cil: ≥ 70%"). KPI karta je hlavní číslo TIR a musí u sebe nést meze,
    # ze kterých vzniklo — jinak se nedá odlišit od mezinárodního TIR ve
    # vedlejší poznámce pod gridem (`_tir_std_note`).
    # ⭐ D8-2 (6. 10. 2026, S5-107): KPI „Cil: ≥ 70%" + cit("L4-01") ZA fragmentem.
    _tir_range_lbl = (f'{_cislo_cz_d73(_tir_low_html)}–{_cislo_cz_d73(_tir_high_html)} · Cíl: ≥ 70%' + cit("L4-01")  # BE-4
                      if _tir_is_standard
                      else f'{_cislo_cz_d73(_tir_low_html)}–{_cislo_cz_d73(_tir_high_html)} · vlastní cíl')
    # FB-R1b 2026-07: u nestandardního cíle ukaž i standardní ADA TIR pod exec gridem.
    # 2026-08-27: formulace už netvrdí „užší" — spouští se i u ŠIRŠÍHO cíle
    # (dolní mez pod konsenzem), kde je vlastní TIR naopak vyšší než ADA TIR.
    #
    # ⭐⭐ ZMĚNA 18. 9. 2026 (rozhodnutí majitele) — DVĚ MĚŘÍTKA, OBĚ VŽDY VIDĚT.
    # ------------------------------------------------------------------------
    # HLAVNÍ číslo TIR v reportu = cíl PACIENTA (`data.cgm.tir_percent`,
    # počítané z `user_profiles.target_low/high`). VEDLEJŠÍ = mezinárodní
    # 3,9–10,0 (`advanced["tir_std_pct"]`).
    #
    # ⛔ Poznámka se od teď ukazuje **VŽDYCKY**, ne jen u nestandardního cíle:
    #   * mezinárodní TIR je JEDINÉ číslo srovnatelné s literaturou, s jinými
    #     CGM systémy (LibreView/Clarity) a s vlastní historií pacienta,
    #   * a je to TÉŽ číslo, které krmí GlucoBite Wellness Score — když by
    #     zmizelo, lékařka nemá jak zjistit, proč skóre neodpovídá headline TIR.
    # 🪤 Bez výslovné věty „jsou to dvě různá měřítka" přečte čtenář dvě různá
    # procenta u téhož pojmu jako ROZPOR (nebo jako chybu výpočtu). Proto je
    # to tady napsané, ⛔ ne jen dovozené z popisků.
    # ⚠️ U standardního cíle (3,9–10,0) jsou obě čísla shodná — věta to říká
    # rovnou, ať to nevypadá jako duplicita omylem.
    _tir_std_val = adv.get("tir_std_pct")
    _tir_std_note = build_tir_scale_note(
        tir_patient=tir, tir_low=_tir_low_html, tir_high=_tir_high_html,
        tir_std=_tir_std_val, cgm_readings=data.cgm.total_readings)
    # ⭐⭐ CL-NEW-03 (audit 27. 9., rozhodnutí majitele 28. 9. 2026 — Q-D1 B).
    # ------------------------------------------------------------------------
    # KAŽDÉ hodnocení proti prahu ≥ 70 % („splňuje cíl", „pod cílem", „OK",
    # „výborná/dobrá kompenzace", zelená/oranžová/červená) se dělá JEN
    # z MEZINÁRODNÍHO TIR 3,9–10,0 (`tir_std_pct`). Práh 70 % i citace
    # (Int. Consensus 2019, ADA) platí jen pro mezinárodní rozmezí.
    # Hlavní (velké) číslo zůstává za cílem PACIENTA (rozhodnutí 18. 9.), ale
    # u nestandardního cíle je NEUTRÁLNÍ — bez „splňuje/nesplňuje" a bez barvy.
    #
    # 🪤 CO TU BYLO: pacient s cílem 3,9–13,0 měl TIR 90 %, mezinárodní 50 % —
    # a report 4× napsal „Splnuje cil" a „Vyborna kompenzace: TIR 90 % vyrazne
    # nad cilem 70 %". Zavádějící (uklidňující) směr.
    #
    # * standardní cíl ⇒ hlavní TIR JE mezinárodní TIR (tytéž hodnoty, tytéž
    #   prahy, stejné zaokrouhlení — viz `export_report`, blok M302) ⇒
    #   `_tir_eval = tir` a výstup se ⛔ NEMĚNÍ ani o bajt;
    # * nestandardní cíl + `tir_std_pct` ⇒ hodnotí se mezinárodní číslo
    #   a v textu je VŽDY napsané, které číslo se hodnotí;
    # * nestandardní cíl BEZ `tir_std_pct` (starší uložený report) ⇒
    #   `None` = „nelze hodnotit" — ⛔ NIKDY „splňuje" (DK11: neznalost ≠ OK).
    if _tir_is_standard:
        _tir_eval = tir
    elif _tir_std_val is not None:
        _tir_eval = float(_tir_std_val)
    else:
        _tir_eval = None
    #: Neutrální barva hlavního čísla u vlastního cíle (bez hodnocení).
    _TIR_NEUTRAL_COLOR = "#546E7A"
    # M158: Night/Day stats
    night_s = adv.get("night_stats") or {}
    day_s = adv.get("day_stats") or {}
    night_tir = night_s.get("tir_percent", 0)
    night_tbr1 = night_s.get("tbr1_percent", 0)
    night_tbr2 = night_s.get("tbr2_percent", 0)
    night_tar1 = night_s.get("tar1_percent", 0)
    night_avg = night_s.get("avg_cgm", 0)
    night_n = night_s.get("reading_count", 0)
    # ⭐ R20 (V3-B): noční TBR musí být ZNÁMÉ (chybějící = neznalost, DK11) a < 4 %,
    # jinak se o bazálu nesmí psát nic uklidňujícího.
    _r20_night_known = night_s.get("tbr1_percent") is not None and (night_n or 0) > 0
    # ⭐ D2-1 (3. 10. 2026): cíl z tabulky B20.7 (65+ ⇒ 1 %), ne natvrdo 4.
    _r20_night_ok = _r20_night_known and night_tbr1 < cil_pod_3_9_d21(
        senior=(adv.get("user_profile") or {}).get("age_group") == "senior")
    _r20_night_txt = (f"noční TBR {_cislo_cz_d73(night_tbr1)} %" if _r20_night_known  # BE-4: carka v cs
                      else "noční TBR nelze hodnotit (chybí noční data)")
    day_tir = day_s.get("tir_percent", 0)
    day_tbr1 = day_s.get("tbr1_percent", 0)
    day_tbr2 = day_s.get("tbr2_percent", 0)
    day_tar1 = day_s.get("tar1_percent", 0)
    day_avg = day_s.get("avg_cgm", 0)
    day_n = day_s.get("reading_count", 0)

    # ⭐ B18.4 (2. 10. 2026, M-104): pruhy Noc / Den = POD CÍLEM PACIENTA
    # + v cíli + nad cílem = 100 %. Dřív `tbr1` (< 3,9) + `tir` + `tar1`
    # ⇒ u cíle od 3,8 přes 100 % (4 + 83 + 16 = 103 %). Klinické „pod 3,9"
    # se uvádí zvlášť pod pruhem. Fallback pro data bez pole: doplněk do
    # 100 % (rozklad je přesný), bez dat 0 (pruh se pak nekreslí).
    def _blk_below(_s: dict, _tir: float, _tar: float, _n) -> float:
        _v = _s.get("below_target_percent")
        if _v is not None:
            return float(_v)
        return round(max(0.0, 100.0 - (_tir or 0) - (_tar or 0)), 1) if (_n or 0) > 0 else 0.0
    night_below = _blk_below(night_s, night_tir, night_tar1, night_n)
    day_below = _blk_below(day_s, day_tir, day_tar1, day_n)
    # M169: Night safety
    ns_min = night_s.get("min_cgm")
    ns_late_bolus = night_s.get("post_late_bolus_hypo", 0)
    # ⭐ B20.2: počty epizod, nejdelší a min. glykémie nočních oken se kreslí
    # v tabulce `_b202_ep_table_html` (pozdní večer + noc), ne v dlaždicích.
    ns_has_data = ns_min is not None and night_n > 0
    # M176: Fasting glucose stats
    _fasting = night_s.get("fasting_stats") or {}
    fasting_med = _fasting.get("median_fasting_cgm")
    fasting_avg = _fasting.get("avg_fasting_cgm")  # noqa: F841  # AUD8-037 NÁLEZ: průměrná lačná glykémie se spočítá, ale v reportu se zobrazuje jen medián (fasting_med) — nevyužitá metrika, ne chyba výpočtu. Nemažu ani nedoplňuji do reportu — klinický modul, změna obsahu reportu není lint.
    fasting_cv = _fasting.get("cv_fasting")
    fasting_days = _fasting.get("days_with_fasting_data", 0)
    fasting_stability = _fasting.get("fasting_stability", "insufficient_data")  # noqa: F841  # ⭐ D6-6 d: verdikt Stabilni / Variabilni (CV 20 %) šablona nečte; úklid po 31. 10.
    fasting_iob_threshold = _fasting.get("iob_threshold_used", 0.5)
    fasting_has_data = fasting_days >= 3 and fasting_med is not None
    # ⭐ B20.2 (3. 10. 2026, M-107): pozdní večer 22:00–23:59 jako SAMOSTATNÉ
    # okno vedle noci 00:00–05:59 (`services.denni_okna`). Dřív jedna karta
    # „Noc 22:00–06:00" s vlastní definicí hypo. Starší cache bez klíče ⇒
    # prázdné okno („bez dat", ⛔ ne 0 — DK11).
    late_s = adv.get("late_evening_stats") or {}
    late_tir = late_s.get("tir_percent", 0)
    late_tbr1 = late_s.get("tbr1_percent", 0)
    late_tbr2 = late_s.get("tbr2_percent", 0)
    late_tar1 = late_s.get("tar1_percent", 0)
    late_avg = late_s.get("avg_cgm", 0)
    late_n = late_s.get("reading_count", 0) or 0
    late_below = _blk_below(late_s, late_tir, late_tar1, late_n)
    # M172: Weekday vs Weekend
    _ww = adv.get("weekday_weekend") or {}
    ww_wd = _ww.get("weekday_stats") or {}
    ww_we = _ww.get("weekend_stats") or {}
    ww_diff = _ww.get("weekday_weekend_diff") or {}
    ww_tir_diff = ww_diff.get("tir_diff", 0)
    ww_cgm_diff = ww_diff.get("cgm_diff", 0)
    ww_has_data = ww_wd.get("day_count", 0) >= 2 and ww_we.get("day_count", 0) >= 2
    # ⭐ D7-2 (S5-57): barva rozdílu (≤ 5 zeleně / ≤ 10 oranžově / > 10 červeně,
    # prahy bez zdroje) pryč ⇒ neutrální rámeček D6; rozdíl zůstává jako číslo.
    ww_diff_color = "#607D8B"
    ww_diff_bg = "#ECEFF1"
    # Pre-compute colors for f-string (Python 3.11 compat)
    _ww_wd_tir = ww_wd.get("tir_percent", 0)
    _ww_we_tir = ww_we.get("tir_percent", 0)
    # ⭐ D7-2 (S5-57): TIR pracovní dny / víkend podle jednoho prahu 70 %.
    _ww_wd_color = _tir_barva_d72(_ww_wd_tir)
    _ww_we_color = _tir_barva_d72(_ww_we_tir)
    if not _tir_is_standard:  # ⭐ CL-NEW-03: za cílem pacienta ⇒ bez barvy hodnocení
        _ww_wd_color = _ww_we_color = _TIR_NEUTRAL_COLOR
    # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #15): rám karet „Den" a „Vikend" v šabloně
    # (nadpis #F57F17, rámeček #F9A825, pozadí #fffff0 / #fffff5) byl žlutý =
    # od D7-2 „nesplňuje" bez důvodu ⇒ nadpis #37474F, rámeček #607D8B,
    # pozadí #FAFAFA. Barvy UVNITŘ (pruhy, číslo TIR) beze změny.
    # ⭐ R-1.3 (6. 10. 2026, DO-7): věta o rozdílu víkend × pracovní dny.
    # Dřív vždy „Vikendovy TIR je o 0.0% nizsi … glykemie vyssi o 0.1 mmol/L"
    # + hypotéza „Velky rozdil muze naznacovat vliv rezimu" (obecný výklad bez
    # zdroje, rozhodnutí 8) i při nulovém rozdílu. Teď: |rozdíl| < 0,05 ⇒
    # „beze zmeny"; TIR v p. b. (rozdíl dvou procent); hypotéza pryč.
    # Čísla rozdílu (export_report) beze změny, jen jejich tisk.
    if abs(ww_tir_diff or 0) < 0.05:
        _ww_tir_veta_r13 = "Víkendový TIR je beze změny oproti pracovním dnům."
    else:
        _ww_tir_veta_r13 = (
            ("Víkendový TIR je vyšší o" if ww_tir_diff > 0 else "Víkendový TIR je nižší o")
            + f" <b>{_cislo_cz_d73(abs(ww_tir_diff))} p. b.</b> oproti pracovním dnům.")
    if abs(ww_cgm_diff or 0) < 0.05:
        _ww_cgm_veta_r13 = "Průměrná glykemie o víkendu beze změny."
    else:
        _ww_cgm_veta_r13 = (
            ("Průměrná glykemie o víkendu vyšší o" if ww_cgm_diff > 0
             else "Průměrná glykemie o víkendu nižší o")
            + f" <b>{_cislo_cz_d73(abs(ww_cgm_diff))}</b> mmol/L.")
    # M195: Eating window
    _ew = adv.get("eating_window") or {}
    _ew_days = _ew.get("days_with_data", 0)
    _ew_has_data = _ew_days >= 5
    _ew_avg_first = _ew.get("avg_first_meal_hour")   # float hours
    _ew_avg_last = _ew.get("avg_last_meal_hour")
    _ew_avg_window = _ew.get("avg_window_hours")
    _ew_late_days = _ew.get("late_eating_days", 0)
    # ⭐ B25.6: `early_eating_days` (dny ≤ 17:00) se nečte — cíl je z profilu.
    _ew_hyper_pct = _ew.get("late_meal_night_hyper_pct")  # noqa: F841  # ⭐ D8-6: box čte `_d86` (práh 9,0); pole zůstává, úklid po 31. 10.
    # ⭐ D8-6 (6. 10. 2026, rozhodnutí 4, S5-50): noční hyperglykémie po
    # pozdním jídle od průměru noci > 10,0 (L4-01, `STD_TIR_HIGH`) místo
    # > 9,0 bez zdroje — nové pole `late_meal_night_hyper_pct_d86`
    # (`export_report._calc_eating_window`; staré pole s 9,0 se nemění).
    # Maximum > 11,0, „pozdní" = po 19:00 a práh > 50 % nocí = pravidlo
    # GlucoBite (štítek). Data bez nového pole (cache před D8-6) ⇒ box se
    # nekreslí (⛔ nevykreslovat starý práh 9,0 pod novým textem).
    _ew_hyper_pct_d86 = _ew.get("late_meal_night_hyper_pct_d86")
    # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #2): box byl oranžový (#FFF3E0 / #E65100 /
    # #BF360C) — práh je pravidlo GlucoBite se štítkem, barva nic nepřidává ⇒ neutrální.
    _ew_pozdni_box_d86 = (
        f'<div style="padding:10px 14px;background:{NEUTRALNI_POZADI_D73};border-left:4px solid {NEUTRALNI_RAMECEK_D73};border-radius:0 6px 6px 0;font-size:12px;margin-bottom:8px;color:{NEUTRALNI_TEXT_D73}">'
        f'&#9888; <b>{_ew_late_days}&times; pozdní jídlo</b> (po 19:00). V <b>{_ew_hyper_pct_d86:.0f}%</b> '
        f'těchto nocí následovala noční hyperglykemie (průměr nocí nad {_cislo_cz_d73(STD_TIR_HIGH)} mmol/L'
        + cit("L4-01")
        # ⭐ RUN8 B4 (R-1.3, 5. 11. 2026): „Casovani vecere probrat s lekarem." pryč —
        # pod boxem stojí obecná věta `_ew_probrat_html_r13` (dřív dvě podobné věty).
        + f' nebo maximum nad {_cislo_cz_d73(POZDNI_JIDLO_MAX_D86)} mmol/L).'
        + prah_gb_d86(f'&gt;&#160;{POZDNI_JIDLO_NOCI_PCT_D86} % nocí; maximum a čas pozdního jídla')
        + '</div>'
    ) if (_ew_late_days > 0 and isinstance(_ew_hyper_pct_d86, (int, float))
          and _ew_hyper_pct_d86 > POZDNI_JIDLO_NOCI_PCT_D86) else ''
    _ew_workday_last = _ew.get("workday_last_meal_hour")
    # M269: Korelace last_meal × nocni CGM
    _ew_corr_r = _ew.get("night_cgm_correlation_r")
    _ew_corr_n = _ew.get("night_cgm_correlation_n", 0)
    # ⭐ R13 (audit 2026-09-23, V3-B): popisná síla + SMĚR podle znaménka r.
    # Dřív při |r| > 0,3 vždy „Statisticky vyznamna korelace — pozdejsi jidlo
    # souvisi s VYSSI nocni glykemii" — i pro r = −0,4 (opačný směr) a bez
    # výpočtu významnosti.
    _ew_corr_desc = ""
    _ew_souvislost_r13 = False
    _ew_int_r14 = ""
    if _ew_corr_r is not None:
        try:
            _ew_r_f = float(_ew_corr_r)
        except (TypeError, ValueError):
            _ew_r_f = None
        if _ew_r_f is not None:
            _ew_str = correlation_strength_label(_ew_r_f)
            # ⭐ RUN8 B4 (R-1.4, 5. 11. 2026): 95% interval a síla TÝMŽ pravidlem
            # jako spánek / kroky (`korelace_z_r_n_r14`, ⛔ výpočet r beze změny).
            # Interval přes nulu (nebo blíž nule než 0,3) ⇒ „zatím nejisté",
            # ⛔ věta o směru ani „probrat s lékařem".
            _ew_k_r14 = korelace_z_r_n_r14(_ew_r_f, _ew_corr_n)
            _ew_nejiste_r14 = bool(_ew_k_r14) and _ew_k_r14["sila"] == "zatim_nejiste"
            if _ew_k_r14 and _ew_k_r14.get("ci_low") is not None and _ew_k_r14.get("ci_high") is not None:
                _ew_lo_r14 = _carka_d89(f'{float(_ew_k_r14["ci_low"]):+.2f}')
                _ew_hi_r14 = _carka_d89(f'{float(_ew_k_r14["ci_high"]):+.2f}')
                _ew_int_r14 = f' &#8212; 95% interval {_ew_lo_r14}; {_ew_hi_r14}'
                if not _ew_nejiste_r14:
                    # síla jen podle intervalu (legenda reportu: „Sila souvislosti
                    # jen podle 95% intervalu"), ⛔ už ne podle samotného |r|
                    _ew_str = _B25_SILA_POPIS.get(_ew_k_r14["sila"], _ew_str)
            if _ew_nejiste_r14:
                _ew_corr_desc = ("Zatím nejisté &#8212; 95% interval prochází nulou nebo je blíž "
                                 "nule než 0,3.")
            elif _ew_str == "velmi slaba":
                _ew_corr_desc = "Bez zřetelné souvislosti v tomto období."
            elif _ew_r_f > 0:
                _ew_corr_desc = (f"Kladná souvislost ({_ew_str}): ve dnech s pozdějším posledním jídlem "
                                 "byla noční glykemie v průměru vyšší.")
            else:
                _ew_corr_desc = (f"Záporná souvislost ({_ew_str}): ve dnech s pozdějším posledním jídlem "
                                 "byla noční glykemie v průměru nižší.")
            _ew_corr_desc += " Popis dat, ne důkaz příčiny."
            # ⭐ R-1.3: korelace JE souvislost (ne „velmi slaba") a box korelace
            # se kreslí (≥ 5 dní) ⇒ smí se tisknout „probrat s lekarem" níže.
            _ew_souvislost_r13 = (_ew_str != "velmi slaba" and (_ew_corr_n or 0) >= 5
                                  and not _ew_nejiste_r14)
    # ⭐ R-1.3 (6. 10. 2026, DO-6): „Pozdni jidlo a nocni hyperglykemii probrat
    # s lekarem." dřív VŽDY (i při „bez souvislosti" a 0 nocích s hyperglykémií)
    # ⇒ jen když platí box pozdního jídla D8-6 nebo korelace ukazuje souvislost.
    _ew_probrat_html_r13 = (
        '<div style="font-size:10px;color:#888;font-style:italic">Pozdní jídlo a noční hyperglykemii probrat s lékařem.</div>'
        if (_ew_pozdni_box_d86 or _ew_souvislost_r13) else '')
    _ew_early_night = _ew.get("night_cgm_early_avg")
    _ew_late_night = _ew.get("night_cgm_late_avg")
    _ew_night_corr_count = _ew.get("night_correction_count", 0)
    _ew_weekend_last = _ew.get("weekend_last_meal_hour")
    _ew_excl_first = _ew.get("excluded_days_first", 0)  # M199: dny bez snidane
    _ew_daily = _ew.get("daily_data", [])
    # M196: IF vs. non-IF eating window text
    # AUDIT-FIX 2026-06 v2 (kap. 2.5): personalizace IF narativu — drive byl
    # narativ usity na konkretniho pacienta. Nove:
    # 1) Profil pacienta ma PREDNOST: je-li v profilu vyplneno stravovaci okno
    #    (eating_window_start/end), IF se indikuje jen pri oknu <10 h; okno
    #    >=10 h IF NEindikuje a IF sekce se neutralizuje, i kdyby data
    #    naznacovala kratke okno (mozne chybejici zaznamy jidel).
    # 2) Bez vyplneneho profilu fallback na detekci z dat: prumerne okno <10 h
    #    = IF vzorec (sjednoceno s IF kartou M202/M211; puvodni podminka
    #    `>=14h -> IF` byla obracena — dlouhe STRAVOVACI okno neni IF).
    # Pozn.: explicitni boolean "praktikuje IF" v profilu CHYBI — doporuceno
    # doplnit do UserProfile; okno start/end je nejblizsi dostupny udaj.
    _up_ew_start_prof = _up_early.get("eating_window_start")
    _up_ew_end_prof = _up_early.get("eating_window_end")
    _prof_window_h = (
        _up_ew_end_prof - _up_ew_start_prof
        if (_up_ew_start_prof is not None and _up_ew_end_prof is not None
            and _up_ew_end_prof > _up_ew_start_prof) else None
    )
    if _prof_window_h is not None:
        _if_indicated = _prof_window_h < IF_OKNO_H_D86
    else:
        _if_indicated = _ew_avg_window is not None and _ew_avg_window < IF_OKNO_H_D86
    _ew_is_IF = _if_indicated
    # ⭐ D8-6 (6. 10. 2026, S5-116): definice IF (okno < 10 h) beze změny,
    # v textu se štítkem „pravidlo GlucoBite" (číslo z IF_OKNO_H_D86).
    _ew_if_prah_d86 = prah_gb_d86(f'&lt;&#160;{_cislo_cz(IF_OKNO_H_D86)} h', zjisteni=False)

    def _ew_fmt_hour(h):
        """Convert float hour (e.g. 16.75) to HH:MM string."""
        if h is None:
            return "—"
        hh = int(h)
        mm = round((h - hh) * 60)
        return f"{hh:02d}:{mm:02d}"

    # ⭐ B25.6 (3. 10. 2026, M-132): JEDEN cíl posledního jídla — konec
    # stravovacího okna z PROFILU pacienta (`eating_window_end`, mobil Profil).
    # 🪤 Dřív tři různé: text „≤ 17:00 (výchozí — upravte v nastavení)" (žádné
    # takové nastavení nebylo), graf „Cíl 20:00" a čára „Riziko 21:00" (bez
    # zdroje), zelená karta podle 17:00 a věta „do 20:00 dodrženo" počítaná
    # z dnů ≤ 17:00. Bez vyplněného profilu ⇒ ŽÁDNÝ cíl (nic se nevymýšlí).
    try:
        _ew_cil = (float(_up_ew_end_prof)
                   if _up_ew_end_prof is not None and 0 < float(_up_ew_end_prof) <= 24 else None)
    except (TypeError, ValueError):
        _ew_cil = None
    _ew_cil_str = _ew_fmt_hour(_ew_cil) if _ew_cil is not None else None
    _ew_cil_veta = (
        f'Váš nastavený cíl posledního jídla (konec stravovacího okna v profilu): {_ew_cil_str}.'
        if _ew_cil_str else
        'Konec stravovacího okna není v profilu nastavený &#8212; report proto neukazuje žádný cíl posledního jídla.'
    )
    _ew_se_text = (
        'Krátké stravovací okno' + _ew_if_prah_d86 + ' odpovídající vzorci přerušovaného půstu (IF). '
        'Analýza času prvniho/posledniho jídla a korelace s noční hyperglykemií. '
        + _ew_cil_veta
    ) if _ew_is_IF else (
        'Analýza času posledního jídla a korelace s noční hyperglykemií. '
        + _ew_cil_veta
    )
    _ew_cil_js = f"{_ew_cil:.2f}" if _ew_cil is not None else "null"
    _ew_cil_lbl = f"Váš cíl {_ew_cil_str}" if _ew_cil_str else ""
    _ew_po_cili = (_ew_cil is not None and _ew_avg_last is not None
                   and _ew_avg_last > _ew_cil)
    _ew_last_bg = "fff3e0" if _ew_po_cili else "f5f5f5"
    _ew_last_col = "E65100" if _ew_po_cili else "455A64"
    _ew_dny_do_cile = (sum(1 for _d in (_ew_daily or [])
                           if isinstance(_d.get("last_meal_hour"), (int, float))
                           and _d["last_meal_hour"] <= _ew_cil)
                       if _ew_cil is not None else 0)
    _ew_legenda = (
        f'&#x25A0; <span style="color:#E65100">Oranžová</span> = poslední jídlo po vašem nastaveném cíli {_ew_cil_str} '
        f'&nbsp;&#x25A0; <span style="color:#78909C">Šedá</span> = do cíle.'
        if _ew_cil_str else
        'Sloupce bez hodnocení &#8212; konec stravovacího okna není v profilu nastavený.'
    )
    # ⭐ R-1.7 (6. 10. 2026, N-8): „✓ … 0 z 14 dní" vypadalo jako splněno ⇒
    # při 0 bez „✓" (jen popis počtu); při > 0 beze změny.
    # ⭐ R-2 b (majitel 3. 11. 2026): při 0 dnech ⛔ zelená (vypadala jako
    # splněno) ⇒ neutrální šedá; při > 0 zelená beze změny.
    _ew_dodrzeno_barvy = (
        "background:#E8F5E9;border-left:4px solid #2E7D32;border-radius:0 6px 6px 0;font-size:12px;margin-bottom:8px;color:#1B5E20"
        if _ew_dny_do_cile > 0 else
        "background:#f5f5f5;border-left:4px solid #9E9E9E;border-radius:0 6px 6px 0;font-size:12px;margin-bottom:8px;color:#455A64"
    )
    _ew_dodrzeno_html = (
        f'<div style="padding:10px 14px;{_ew_dodrzeno_barvy}">{"&#10003; " if _ew_dny_do_cile > 0 else ""}Poslední jídlo do vašeho nastaveného cíle {_ew_cil_str}: <b>{_ew_dny_do_cile}</b> z {_ew_days} dní.</div>'
        if _ew_cil_str and _ew_days > 0 else '')

    _ew_first_str = _ew_fmt_hour(_ew_avg_first)
    _ew_last_str = _ew_fmt_hour(_ew_avg_last)
    _ew_workday_str = _ew_fmt_hour(_ew_workday_last)
    _ew_weekend_str = _ew_fmt_hour(_ew_weekend_last)
    _ew_daily_json = json.dumps(_ew_daily) if _ew_daily else "[]"

    # M173: PPG stats
    _ppg = adv.get("ppg_stats") or {}
    ppg_avg_peak = _ppg.get("avg_peak_cgm", 0.0)
    ppg_pct_in_range = _ppg.get("pct_meals_in_range_2h", 0.0)
    ppg_avg_time = _ppg.get("avg_time_to_peak_min", 0.0)
    ppg_count = _ppg.get("meal_count_analyzed", 0)
    ppg_pct_above_10 = _ppg.get("pct_meals_above_10", 0.0)
    ppg_has_data = ppg_count >= 3
    # M171: Engagement (zaznamenávání dat)
    # ⭐ R07 (audit 2026-09-23, rozhodnutí sekce 5, V3-B): „riziko burnoutu"
    # ⛔ PRYČ — metrika počítá dávky z pera podle času PODÁNÍ, ne NFC načtení,
    # a pro predikci burnoutu není validovaná. Nový název „dny se zaznamenanou
    # dávkou z pera". Čtou se NOVÉ klíče z V3-A. `burnout_risk` se ⛔ nečte
    # vůbec (starý renderer kreslil prázdný červený box).
    # ⭐ P4 / V3-6 (⚖️ O154): aliasy V3-A přežily jednu nasazenou verzi (B2)
    # ⇒ renderer čte JEN nové klíče (záloha na staré pryč spolu s aliasy).
    _eng = adv.get("engagement_stats") or {}
    eng_nfc = _eng.get("avg_recorded_pen_doses_per_day", 0) or 0
    eng_cgm = _eng.get("avg_cgm_coverage_pct", 0)
    eng_meals = _eng.get("avg_meal_logs_per_day", 0)
    eng_zero_nfc = _eng.get("days_without_recorded_pen_dose", 0) or 0
    # None = starší data bez nového klíče (pak se počítá z „dnů bez").
    _eng_days_pen = _eng.get("days_with_recorded_pen_dose")
    eng_zero_meals = _eng.get("days_with_zero_meals", 0)
    eng_trend = _eng.get("engagement_trend", "insufficient_data")
    eng_trend_arrow = {"improving": "&#8593;", "stable": "&#8594;", "declining": "&#8595;", "insufficient_data": "—"}
    eng_ta = eng_trend_arrow.get(eng_trend, "—")
    # M162: Heatmap data — pre-build HTML
    hm_data = adv.get("heatmap_data") or {}
    hm_grid = hm_data.get("grid", [])
    # P3b (28. 9. 2026): zkratky dnů podle jazyka reportu (cs beze změny).
    _wd_short = translator(locale)("report.weekdays_short").split(",")
    hm_labels = hm_data.get("weekday_labels", _wd_short)
    hm_filled = sum(1 for g in hm_grid if g.get("count", 0) > 0)
    hm_grid_json = json.dumps(hm_grid)
    hm_labels_json = json.dumps(hm_labels)
    # M237: Patient-specific TAR threshold from hm_data (set by _calc_heatmap, fallback to _tir_high_html)
    _hm_tir_high = float(hm_data.get("tir_high", _tir_high_html))
    # M206: 30-day rolling window metadata
    hm_window_days = hm_data.get("window_days", data.period_days)
    hm_window_from = hm_data.get("window_from", "")
    hm_window_to = hm_data.get("window_to", "")
    _hm_extended = hm_window_days > data.period_days
    # ⛔⭐ KOLIK BUNĚK MĚLO DOST DAT (oprava 2026-08-27).
    #
    # `_calc_heatmap_patterns` i `_detect_tar_clusters` uvažují jen buňky
    # s >= 3 čteními. Když jich je málo, vrátí PRÁZDNÝ seznam — a report pak
    # napsal ZELENĚ „✓ Zadne vyznamne opakovane vzorce nebyly detekovany
    # v poslednich 30 dnech." To ale není negativní nález; detektor neměl
    # na čem běžet. Rozlišujeme proto „nic jsme nenašli" od „nebylo kde hledat".
    #
    # PROČ 24: detektor hlásí vzorec, až když je hodina obsazená ve >= 2 dnech
    # týdne. Pod ~24 buňkami (ze 168, tj. jeden den v týdnu kompletně) na to
    # v mřížce prakticky není místo a prázdný výsledek nic nedokazuje.
    _HM_MIN_CELLS = 24
    _hm_cells_ok = hm_data.get(
        "cells_with_data",
        # ⚠️ Starší cache/snapshoty klíč nemají → dopočítat z gridu.
        sum(1 for g in hm_grid if (g.get("count") or 0) >= 3),
    )
    _hm_cells_total = hm_data.get("cells_total", len(hm_grid) or 168)
    _hm_evaluable = _hm_cells_ok >= _HM_MIN_CELLS
    # Jednotný šedý text pro obě „nic nenalezeno" větve.
    _hm_nodata_html = (
        f'<div style="color:#9E9E9E;font-size:12px;padding:8px 0">'
        f'&#8212; <b>Nelze hodnotit.</b> Dostatek dat (&#8805;3 měření) má jen '
        f'<b>{_hm_cells_ok}</b> z {_hm_cells_total} hodinových buněk heatmapy '
        f'(potřeba &#8805;{_HM_MIN_CELLS}). Detektor vzorců neměl na čem běžet '
        f'&#8212; &#8222;žádný vzorec&#8220; by tu znamenalo &#8222;nebylo kde '
        f'hledat&#8220;, ne &#8222;nic se neopakuje&#8220;.</div>'
    )
    # M182: Heatmap patterns
    heatmap_patterns = adv.get("heatmap_patterns", [])
    tar_clusters = adv.get("tar_clusters", [])  # M231
    exercise_tar = adv.get("exercise_tar", {})  # M238
    # M174: Pre-build legend HTML (avoids nested quotes in f-string)
    # ⭐ D7-5 (S5-106 / S5-58, T-03): pásma průměru jen podle L4-01 + cit,
    # legenda SD jen čísla odstínů (dřív 3.9–5.5 / 5.5–7.8 / 7.8–mez a
    # „SD<0.5 stabilni … SD>2.0 vysoka" zeleně → červeně).
    _hm_leg_avg = hm_legenda_prumer_d75()
    _hm_leg_sd = hm_legenda_sd_d75()
    # JS škála SD z týchž konstant (žádná kopie čísel v šabloně).
    _hm_js_sd_d75 = "".join(
        f'if(v<{h})return"{c}";' for h, c in zip(HM_SD_HRANICE_D75, HM_SD_BARVY_D75)
    ) + f'return"{HM_SD_BARVY_D75[-1]}";'
    _hm_sd_bily_od_d75 = HM_SD_HRANICE_D75[HM_SD_BILY_TEXT_OD_D75 - 1]
    _hm_html = ""
    if hm_filled >= 50:
        # ⭐ D7-5: (nepoužívaný) serverový náhled heatmapy má tatáž pásma L4-01.
        _hm_color = hm_prumer_barva_d75
        # Build lookup
        _hm_lookup = {}
        for g in hm_grid:
            _hm_lookup[(g["weekday"], g["hour"])] = g
        # Header row
        _hm_html = '<div style="overflow-x:auto"><table style="border-collapse:collapse;font-size:9px;text-align:center"><thead><tr><th style="padding:2px 6px;font-size:10px"></th>'
        for h in range(24):
            _hm_html += f'<th style="padding:2px 4px;color:#666;font-weight:400">{h}</th>'
        _hm_html += '</tr></thead><tbody>'
        for wd in range(7):
            _hm_html += f'<tr><td style="padding:2px 6px;font-weight:600;color:#1A237E;text-align:right">{hm_labels[wd]}</td>'
            for h in range(24):
                cell = _hm_lookup.get((wd, h), {"avg_cgm": None, "count": 0})
                avg = cell.get("avg_cgm")
                cnt = cell.get("count", 0)
                bg = _hm_color(avg)
                txt = f'{_cislo_cz_d73(avg)}' if avg is not None and cnt >= 3 else ""
                fc = "#fff" if avg is not None and (avg < 3.9 or avg > 13.9) else "#333" if avg else "#999"
                tip = f'{hm_labels[wd]} {h}h: avg {_cislo_cz_raw_be4(avg)} mmol/L (N={cnt})' if avg is not None else f'{hm_labels[wd]} {h}h: bez dat'
                _hm_html += f'<td style="width:28px;height:28px;background:{bg};color:{fc};font-weight:600;border:1px solid #fff;border-radius:3px" title="{tip}">{txt}</td>'
            _hm_html += '</tr>'
        _hm_html += '</tbody></table></div>'
        # Legend
        _hm_html += '<div style="display:flex;gap:8px;margin-top:8px;font-size:9px;flex-wrap:wrap;color:#666">'
        _hm_html += _hm_leg_avg
        _hm_html += '</div>'

    # M168: Basal/Bolus ratio + correction bolus
    _bb = adv.get("basal_bolus") or {}
    bb_basal_r = _bb.get("basal_ratio", 0)
    bb_bolus_r = _bb.get("bolus_ratio", 0)
    bb_status = _bb.get("status", "ok")  # noqa: F841  # ⭐ D6-6 c: šablona stav nečte (jedno znění bez barvy); úklid po 31. 10.
    bb_meal_cnt = _bb.get("meal_bolus_count", 0)
    bb_corr_cnt = _bb.get("correction_bolus_count", 0)
    bb_corr_ratio = _bb.get("correction_ratio", 0)
    bb_corr_avg = _bb.get("correction_avg_u", 0)  # noqa: F841  # AUD8-037 NÁLEZ: průměrná korekční dávka (U) se vytáhne, ale do HTML se nikde nevypisuje. Nemažu ani nedoplňuji do reportu — klinický modul, změna obsahu reportu není lint.
    bb_corr_success = _bb.get("correction_success_rate", 0)
    bb_corr_excl = _bb.get("correction_excluded_due_to_meal", 0)
    bb_corr_overshoot = _bb.get("correction_overshoot_count", 0)
    # ⭐ D8-5 (6. 10. 2026, S5-123 / T-29): popisek karty „Uspesnost korekci
    # (CGM v cili za 2-3h)" → definice podle výpočtu `vyhodnot_korekce_b241`:
    # konec (poslední měření) v 3,9–10,0 za 30 min – 3 h po korekci (okno
    # z KOREKCE_OKNO_OD / _DO, pásmo z STD_TIR_*; výpočet beze změny). S5-97:
    # „N× korekce vedla k hypoglykemii — hodnocena jako neuspesna" (červeně)
    # → popis dat „Hypo nasledovalo po N korekcich." neutrálně. S5-32 „Vynechani
    # bolusu zpusobuje postprandialni hyperglykemii" a úvod Bolus timing „Bolus
    # podany pred jidlem zacne pusobit drive…" (obecné výklady bez zdroje) pryč;
    # S5-101 „Dynamicky prahovani snizuje bias…" pryč; úvod heatmapy „Odhaluje
    # opakujici se vzorce — napr. …" pryč; S5-43 „Hypoteza: … vycerpany
    # organismus…" pryč (vše šablona níž, rozhodnutí 8).
    from routers.export_report import KOREKCE_OKNO_OD as _ko_od, KOREKCE_OKNO_DO as _ko_do
    _korekce_uspesnost_popis_d85 = (
        'Úspěšnost korekcí (konec v '
        f'{_cislo_cz_d73(STD_TIR_LOW)}&#8211;{_cislo_cz_d73(STD_TIR_HIGH)} mmol/L; okno '
        f'{int(_ko_od.total_seconds() // 60)} min &#8211; {int(_ko_do.total_seconds() // 3600)} '
        'h po korekci)'
    )
    # ⭐ D6-6 c (5. 10. 2026, S5-12): dřív podle `bb_status` červeně „Bazalni
    # inzulin tvori pouze X % (typicke rozmezi 30-50%)", zeleně „Bazal/Bolus
    # ratio v doporucenem rozmezi" a oranžově „typicke rozmezi do 50%". Teď
    # JEDNO znění (bazal_podil_veta_d66 + cit L1-18) a neutrální barva pro
    # všechny stavy. `bb_status` v datech zůstává (šablona ho tu nečte).
    # DK11: chybějící podíl ≠ 0 % ⇒ vlastní věta.
    bb_status_color = "#607D8B"
    bb_status_bg = "#ECEFF1"
    _bazal_veta_d66 = (
        bazal_podil_veta_d66(bb_basal_r) + "."
        if _bb.get("basal_ratio") is not None else
        "Bazální inzulin: podíl v celkové denní dávce nelze spočítat (chybí data o dávkách)."
    )
    bb_status_text = "&#8505; " + _bazal_veta_d66
    # ⭐ D6-4a (5. 10. 2026, S5-31): box „Vysoky podil korekcnich bolusu (x %) muze
    # naznacovat neoptimalni jidelni bolusy nebo bazalni davku" (rada k davce)
    # ze sekce bolusu smazan.
    # ⭐ D7-4 (S5-59): podíl korekčních bolusů (dřív > 30 % červeně / > 15 %
    # oranžově) a úspěšnost korekcí (≥ 70 % zeleně / jinak oranžově) neutrálně.
    bb_corr_color = NEUTRALNI_TEXT_D73
    bb_corr_success_color = NEUTRALNI_TEXT_D73
    _bazal_text = "Nezaznamenán" if data.insulin.avg_slow_daily == 0 else f"{_cislo_cz_d73(data.insulin.avg_slow_daily)} U/den"

    # M160: Missed bolus data
    mb_data = adv.get("missed_bolus") or {}
    mb_total_meals = mb_data.get("total_meals", 0)
    mb_missed = mb_data.get("missed_count", 0)
    mb_pct = mb_data.get("missed_pct", 0)
    mb_events_list = mb_data.get("events", [])
    # ⭐ D7-4 (S5-60): vynechané bolusy (dřív ≤ 10 % zeleně / ≤ 25 % oranžově /
    # > 25 % červeně) neutrálně; rámeček boxu NEUTRALNI_RAMECEK_D73.
    mb_color = NEUTRALNI_TEXT_D73
    # Pre-build missed bolus table rows
    _mb_rows = ""
    for e in mb_events_list:
        cgm_txt = f'+ {_cislo_cz_d73(e["cgm_rise"])} mmol/L' if e.get("cgm_rise") else "—"
        # ⭐ D7-3 (S5-117): „Vynechan" a nárůst CGM neutrálně (dřív červeně
        # s výstražným symbolem).
        _mb_rows += (f'<tr><td>{e["timestamp"]}</td><td>{_esc(e["meal_name"])}</td>'
                     f'<td style="color:{NEUTRALNI_TEXT_D73}">{cgm_txt}</td>'
                     f'<td style="color:{NEUTRALNI_TEXT_D73}">Vynechán</td></tr>')
    _mb_table_html = f'<table><thead><tr><th>Čas</th><th>Jídlo</th><th>Nárůst CGM</th><th>Status</th></tr></thead><tbody>{_mb_rows}</tbody></table>' if _mb_rows else ""
    # M213: User profile — TDD/kg, age, HbA1c, insulin type
    _up = adv.get("user_profile") or {}
    _up_weight = _up.get("weight_kg")
    _up_age = _up.get("age")
    _up_tdd_kg = _up.get("tdd_per_kg")
    # ⭐ D6-6 b: `tdd_per_kg_interp` (verdikt podle 0,5 / 0,7) šablona nečte.
    _up_lab_hba1c = _up.get("lab_hba1c")
    _up_lab_hba1c_date = _up.get("lab_hba1c_date")
    _up_iob_params = _up.get("iob_params") or {"dia": 300, "peak": 75}
    _up_insulin_subtype = _up.get("insulin_subtype_detected") or "novorapid"  # M236b: dominant
    _up_subtype_source = _up.get("insulin_subtype_source") or "default"       # M236b: source
    _pen_subtypes_html = _up.get("pen_subtypes") or {}                        # M236b: per-pero dict
    # M236b: Pre-build per-pen IOB footnote text
    _SUBTYPE_LABEL_MAP = {
        "fiasp": "Fiasp", "novorapid": "NovoRapid", "humalog": "Humalog",
        "apidra": "Apidra", "lyumjev": "Lyumjev", "other": "Rapid",
    }
    # ⭐ B7 (2. 10. 2026): parametry aktivního inzulinu UŽIVATELE z dat reportu
    # (`user_profile.iob_params_by_subtype`); starší snímky bez pole ⇒ hodnoty
    # před B7 (s těmi tehdy server počítal).
    _SUBTYPE_IOB_PARAMS = _up.get("iob_params_by_subtype") or {
        "fiasp":     {"dia": 240, "peak": 55}, "novorapid": {"dia": 300, "peak": 75},
        "humalog":   {"dia": 270, "peak": 65}, "apidra":    {"dia": 255, "peak": 60},
        "lyumjev":   {"dia": 240, "peak": 50}, "other":     {"dia": 300, "peak": 75},
    }
    _nr_iob = _SUBTYPE_IOB_PARAMS.get("novorapid", {"dia": 300, "peak": 75})
    if _pen_subtypes_html:
        _by_subtype_html: dict = {}
        for _pname, _pst in _pen_subtypes_html.items():
            # ⭐ R15 (audit 2026-09-23, V3-B): název pera je UŽIVATELSKÝ text
            # (`pens.py` ho ukládá z cesty) ⇒ escapovat PŘED join; report pro
            # /report/ má CSP s 'unsafe-inline'.
            _by_subtype_html.setdefault(_pst, []).append(_esc(_pname))
        if len(_by_subtype_html) == 1:
            _st0 = list(_by_subtype_html.keys())[0]
            _prms0 = _SUBTYPE_IOB_PARAMS.get(_st0, {"dia": 300, "peak": 75})
            # ⭐ R-1.6 (6. 10. 2026, N-7): interní označení pera (název /
            # sériové číslo z appky) se do lékařské zprávy netiskne — jen typ
            # inzulinu a parametry.
            _iob_pen_footnote = (
                f'{_SUBTYPE_LABEL_MAP.get(_st0, "Rapid")}'
                f' \u2014 DIA={_prms0["dia"]} min, peak={_prms0["peak"]} min'
            )
        else:
            _iob_per_parts = []
            for _st_k in sorted(_by_subtype_html.keys()):
                _prms_k = _SUBTYPE_IOB_PARAMS.get(_st_k, {"dia": 300, "peak": 75})
                _iob_per_parts.append(  # ⭐ R-1.6 (N-7): bez označení per
                    f'{_SUBTYPE_LABEL_MAP.get(_st_k, "Rapid")}'
                    f': DIA={_prms_k["dia"]} min'
                )
            _iob_pen_footnote = " | ".join(_iob_per_parts)
    else:
        _iob_pen_footnote = (
            f"DIA={_nr_iob['dia']} min, peak={_nr_iob['peak']} min "
            # ⭐ R-1.7 (6. 10. 2026, N-4): „Nastavte typ inzulínu…" (rada
            # pacientovi) → popis chybějícího údaje (klíč report.r1.typ_inzulinu_chybi).
            "(v\u00fdchoz\xed NovoRapid). "
            "Typ inzul\xednu u per nen\xed v aplikaci nastaven\xfd."
        )
    # ⭐ D8-4 (6. 10. 2026, S5-113 / T-19): popis modelu IOB podle toho, co kód
    # skutečně počítá — `services/iob_service._iob_fraction_biexp` = JEDNA
    # exponenciála oref0 (ověřeno čtením 6. 10.; ⛔ v modelu nic neměněno).
    # Dřív „biexponencialni model (Walsh 2014 / OpenAPS oref0)" (3 místa: profil
    # IOB × CGM, sekce stacking 2×). Walsh 2014 jen u délky účinku (DIA) s L2-23.
    # Značky cit() MIMO české fragmenty (report.d8.iob_*).
    _iob_model_popis_d84 = (
        'exponenciální křivka účinku podle OpenAPS oref0' + cit("L2-35")
        + '; k délce účinku (DIA) viz Walsh 2014' + cit("L2-23")
    )
    # \u2b50 B7.4 \u201eReport pro l\u00e9ka\u0159e": \u201eAktivn\u00ed inzulin: Fiasp 6 h / vrchol 55 min
    # (v\u00fdchoz\u00ed)" nebo \u201e\u2026 (nastaveno u\u017eivatelem 12. 10. 2026)". Fragmenty pro
    # anglick\u00fd report: `report.b7.*` v locales.
    _iob_akt = _up.get("iob_aktivni_inzulin") or None
    if _iob_akt:
        _h_akt = (_iob_akt.get("dia_min") or 0) / 60
        _h_akt_txt = (f"{_h_akt:.0f}" if _h_akt == int(_h_akt)
                      else _carka_d89(f"{_h_akt:.2f}".rstrip("0")))  # D8-9
        _zdroj_akt = _iob_akt.get("zdroj") or ""
        if _zdroj_akt.startswith("vychozi") or _zdroj_akt == "sablona":
            _pozn_akt = "(v\u00fdchoz\xed)"
        elif _zdroj_akt == "migrace":
            # ⭐ R-1.6 (6. 10. 2026, DO-11): „(převzato z dřívější verze)" je
            # interní řeč (migrace 0101 = výchozí hodnoty před B7) ⇒ lidsky
            # „(zdroj: výchozí nastavení)". `services/iob_parametry.py` beze změny.
            _pozn_akt = "(zdroj: v\u00fdchoz\xed nastaven\xed)"
        else:
            _kdy_akt = ""
            try:
                _d_akt = datetime.fromisoformat(_iob_akt.get("platne_od") or "")
                _kdy_akt = f" {_d_akt.day}. {_d_akt.month}. {_d_akt.year}"
            except (TypeError, ValueError):
                _kdy_akt = ""
            _pozn_akt = ("(nastaveno u\u017eivatelem" if _zdroj_akt == "uzivatel"
                         else "(nastaveno spr\xe1vcem") + _kdy_akt + ")"
        _iob_pen_footnote += (
            f" \u2014 Aktivn\xed inzulin: {_esc(_iob_akt.get('nazev') or '')} "
            f"{_h_akt_txt} h / vrchol {int(_iob_akt.get('peak_min') or 0)} min {_pozn_akt}"
        )
    _up_age_str = f"{_up_age} let" if _up_age else ""
    # M226: height, weight, BMI
    _up_height_cm = _up.get("height_cm")
    if _up_weight and _up_height_cm and _up_height_cm > 0:
        _bmi_val = round(_up_weight / (_up_height_cm / 100.0) ** 2, 1)
        # ⭐ D6-8 (S5-114, rozhodnutí 4): jen číslo BMI — kategorie (_bmi_who)
        # a „(WHO)" bez zdroje v registru se nezobrazují (dřív AUDIT-FIX 2026-07).
        # ⭐ D8-8 (rozhodnutí 6, varianta A): kategorie WHO zpět JEN při
        # < 18,5 / ≥ 25 / ≥ 30 s citací LX5-03, bez barvy; 18,5–< 25 bez štítku.
        # ⭐ O-1.5 (6. 10. 2026, K-D78-4): hranice BMI WHO (LX5-03) platí pro
        # dospělé ⇒ u pediatrie jen číslo (⛔ dětské percentily nedomýšlet).
        _bmi_kat_d88 = (_bmi_kategorie_d88(_bmi_val)
                        if _up.get("age_group") != "pediatrie" else "")
        _bmi_str = (f'<span>BMI&nbsp;{_cislo_cz_raw_be4(_bmi_val)}&nbsp;&#8212; {_bmi_kat_d88}'
                    + cit("LX5-03") + '</span>' if _bmi_kat_d88
                    else f'<span>BMI&nbsp;{_cislo_cz_raw_be4(_bmi_val)}</span>')
    else:
        _bmi_val = None
        _bmi_str = ""
    _up_anthro_parts = []
    if _up_weight: _up_anthro_parts.append(f"{int(_up_weight)}&nbsp;kg")
    if _up_height_cm: _up_anthro_parts.append(f"{int(_up_height_cm)}&nbsp;cm")
    _up_anthro_str = "&nbsp;/&nbsp;".join(_up_anthro_parts)
    if _up_anthro_str and _bmi_str:
        _up_anthro_str += f"&nbsp;&middot;&nbsp;{_bmi_str}"
    # M234: DM1 duration — append to anthro string for header + doctor summary
    _dm1_years = _up.get("dm1_years")
    # ⭐ B25.5 (3. 10. 2026): `dm1_unawareness_risk` se v šabloně nečte.
    _dm1_onset_date_str = _up.get("diabetes_onset_date") or ""
    _dm1_onset_year = _dm1_onset_date_str[:4] if _dm1_onset_date_str else ""
    if _dm1_years is not None:
        # ⭐ R-1.7 (6. 10. 2026, DO-16): „DM1 1 let" → 1 rok / 2–4 roky / 5 let.
        _dm1_roky_r17 = sklonuj_r17(_dm1_years, "&nbsp;rok", "&nbsp;roky", "&nbsp;let")
        _dm1_anthro_str = f"DM1&nbsp;{_dm1_years}{_dm1_roky_r17}"
        if _up_anthro_str:
            _up_anthro_str += f"&nbsp;&middot;&nbsp;{_dm1_anthro_str}"
        else:
            _up_anthro_str = _dm1_anthro_str
    # ⭐ D6-6 b (5. 10. 2026, S5-16, rozhodnutí 2): dřív barva a verdikt
    # „Nízká potřeba / Normální rozmezí / Vysoká potřeba" podle pásma 0,5–0,7
    # (AUDIT-FIX 2026-07, kap. 4.3) a „Typicky 0,5–0,7 U/kg/den". Teď jen číslo
    # „X,XX U/kg/den" bez barvy a věta s rozmezím ADA 2026 (L1-18) z konstanty
    # TDD_KG_ADA_D66 — stejná věta i v kartě TDD a v tabulce Inzulinova analyza.
    _up_tdd_kg_str = (_carka_d89(f"{_up_tdd_kg:.2f}") + " U/kg/den") if _up_tdd_kg else ""
    _tdd_kg_ada_veta_d66 = (
        "ADA 2026 uvádí běžně " + _rozmezi_cz_d66(*TDD_KG_ADA_D66, 1)
        + " U/kg/den" + cit("L1-18")
    )
    # ⭐⭐ NOC-REP-05 (3. 10. 2026, dodělávka B19.1): brána „GMI až od 10 dní
    # s ≥ 70 % dat" platí VŠUDE, kde report GMI ukazuje — i řádek „GMI vs. lab
    # HbA1c" s verdiktem, sekce 🧪, šipka „vs predchozi mesic" a srovnání
    # s předchozím obdobím (měsíční trend a snapshot hlídá export_report).
    # Dřív: 7 dní ⇒ karta „—", ale o řádek níž „GMI 6,8 % vs HbA1c 7,4 % —
    # GMI podhodnocuje". JEDNA funkce brány `gs.gmi_stav` (B19.1, stejná jako
    # appka `/cgm-stats`); `None` (data bez B21.2) ⇒ "ok" (beze změny).
    _gmi_dny = getattr(data.quality, "days_with_data", None)
    _gmi_stav = gs.gmi_stav(_gmi_dny)
    _gmi_ma_cislo = _gmi_stav != "malo_dat"
    # HbA1c vs GMI glycation gap (legacy — kept for key-metrics card)
    _up_hba1c_delta = None
    _up_hba1c_delta_str = ""
    _up_hba1c_delta_color = "#555"
    if _up_lab_hba1c and data.cgm.gmi_percent:
        _up_hba1c_delta = round(data.cgm.gmi_percent - _up_lab_hba1c, 1)
        _sign = "+" if _up_hba1c_delta >= 0 else ""
        _up_hba1c_delta_str = f"{_sign}{_cislo_cz_d73(_up_hba1c_delta)}%"
        _up_hba1c_delta_color = "#F57F17" if abs(_up_hba1c_delta) > 0.5 else "#2E7D32"
    # M218: Rich GMI vs. lab HbA1c delta from backend (glycation gap)
    _gd = adv.get("gmi_hba1c_delta")  # None if no lab data
    # ⭐ R-1.7 (6. 10. 2026, N-3): řádek „GMI vs. lab HbA1c" bere HbA1c ze
    # STEJNÉHO zdroje jako sekce „GMI vs. laboratorní HbA1c" — `gmi_lab_hba1c`
    # (export už vybral nejnovější záznam HbA1c, jinak profil). Dřív jen profil
    # (`gmi_hba1c_delta`) ⇒ HbA1c v záznamech, ale ne v profilu = řádek „Zadejte
    # poslední HbA1c…" vedle sekce s HbA1c. Jen volba pole, ⛔ výpočet beze změny;
    # když `gmi_lab_hba1c` chybí ⇒ dál profil.
    _gl_r17 = adv.get("gmi_lab_hba1c") or {}
    _gd_profil_r17 = _gd or {}
    if _gl_r17.get("lab_hba1c_pct") is not None:
        # pole, která starší `gmi_lab_hba1c` nemá, ze stejného odběru v profilu
        _gd = {
            "gmi_pct": _gl_r17.get("gmi_pct"),
            "lab_hba1c": _gl_r17.get("lab_hba1c_pct"),
            "delta": _gl_r17.get("delta_pct"),
            "lab_date": _gl_r17.get("lab_date") or "&#8212;",
            "days_since_lab": _gl_r17.get("days_since_lab",
                                          _gd_profil_r17.get("days_since_lab", 0)) or 0,
            "reliable": (not _gl_r17["stale"]) if "stale" in _gl_r17
                        else _gd_profil_r17.get("reliable", True),
        }
    _gd_reliable = _gd.get("reliable", False) if _gd else False
    _gd_gmi = _gd.get("gmi_pct") if _gd else None
    _gd_lab = _gd.get("lab_hba1c") if _gd else None
    _gd_delta = _gd.get("delta") if _gd else None
    _gd_lab_date = _gd.get("lab_date", "&#8212;") if _gd else "&#8212;"
    _gd_days = _gd.get("days_since_lab", 0) if _gd else 0
    _gd_interp = _gd.get("interpretation", "") if _gd else ""
    # Delta color: gray = OK, orange = GMI overestimates, blue = GMI underestimates
    if _gd and _gd_delta is not None:
        _gd_delta_color = "#6B7280" if abs(_gd_delta) <= 0.3 else "#D97706" if _gd_delta > 0.3 else "#2563EB"
    else:
        _gd_delta_color = "#6B7280"
    _gd_sign = "+" if (_gd_delta is not None and _gd_delta >= 0) else ""
    # Pre-build GMI vs HbA1c table rows (always shown — 3 cases)
    # ⭐ Z-1 D7-D8 (úklid run6, 3. 11. 2026): odznak „Exploratorni“ JEDNOU
    # barvou — žlutě jako `.badge-exploratory` a `_eff_badge` (zelená v reportu
    # znamená „v pořádku“, ⛔ ne „průzkumné“). Jen barva odznaku, text beze změny.
    _badge_expl = '<span style="background:#FFF9C4;color:#F57F17;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:600">&#9685; Exploratorní</span>'
    if _gd and not _gmi_ma_cislo:
        # ⭐ NOC-REP-05: GMI se pod 10 dní nepočítá ⇒ ani srovnání s labem,
        # ⛔ žádný verdikt „nadhodnocuje / podhodnocuje" (DK11: řekne proč).
        _gmi_hba1c_rows_html = (
            '<tr><td>GMI vs. lab HbA1c</td>'
            '<td colspan="2" style="color:#6B7280;font-style:italic">'
            'Srovnání s laboratorním HbA1c se neukazuje &#8212; GMI se nepočítá '
            '(méně než 10 dní s &#8805;70&#160;% dat).</td></tr>'
        )
    elif _gd and _gd_reliable:
        # ⭐ D6-2 a (5. 10. 2026, S5-65): jen „Rozdil GMI − HbA1c: ±X procentniho
        # bodu" — ⛔ verdikt („Dobra shoda / GMI nadhodnocuje / podhodnocuje",
        # `_gd_interp`) a ⛔ barva podle prahu 0,3. 🪤 Dřív „Delta > 0,3 % může
        # naznačovat … glycation gap. Ref: Bergenstal 2018" — přitom tentýž zdroj
        # (L4-04) uvádí rozdíl ≥ 0,3 u 51 % a ≥ 0,5 u 28 % lidí. Pole
        # `interpretation` v datech zůstává (úklid po 31. 10.), šablona ho nečte.
        _gmi_hba1c_rows_html = (
            f'<tr><td>GMI vs. lab HbA1c&nbsp;{_badge_expl}</td>'
            f'<td colspan="2">'
            f'GMI&nbsp;{_cislo_cz_d73(_gd_gmi)}%&nbsp;vs.&nbsp;HbA1c&nbsp;{_cislo_cz_d73(_gd_lab)}%'
            f'<br><small>Rozdíl GMI &minus; HbA1c: <b>{_gd_sign}{_cislo_cz_d73(_gd_delta)}</b> procentního bodu</small></td></tr>'
            f'<tr class="dr"><td colspan="3">'
            f'Lab HbA1c ze dne {_gd_lab_date}. '
            + _GMI_HBA1C_STUDIE_D62 + cit("L4-04") + '</td></tr>'
        )
    elif _gd and not _gd_reliable:
        # FB-R4 2026-07: i u staršího labu ukázat GMI vs HbA1c deltu (paradox viditelný)
        _gd_cmp = (
            f'GMI&nbsp;{_cislo_cz_d73(_gd_gmi)}%&nbsp;vs.&nbsp;HbA1c&nbsp;{_cislo_cz_d73(_gd_lab)}% '
            f'(delta:&nbsp;<b>{_gd_sign}{_cislo_cz_d73(_gd_delta)}%</b>)<br>'
            if (_gd_gmi is not None and _gd_lab is not None and _gd_delta is not None) else ''
        )
        _gmi_hba1c_rows_html = (
            f'<tr><td>GMI vs. lab HbA1c</td>'
            f'<td colspan="2" style="color:#9CA3AF;font-style:italic">'
            f'{_gd_cmp}'
            # ⭐ D8-6 (6. 10. 2026, S5-115): „(>4 mesice)" → práh `reliable`
            # (> 120 dní, beze změny) z konstanty + štítek „pravidlo GlucoBite".
            f'Lab ze dne {_gd_lab_date} ({_gd_days}&nbsp;dn&#237;) &#8212; star&#253; z&#225;znam'
            + prah_gb_d86(f'&gt;&#160;{LAB_STARY_DNI_D86} dní', zjisteni=False)
            # ⭐ R-1.7 (6. 10. 2026, N-3 / N-4): bez pokynu pacientovi
            # („, aktualizujte v Profilu" pryč; klíč report.r1.lab_k_diskusi).
            + '; k diskusi s l&#233;ka&#345;em.</td></tr>'
        )
    else:
        # ⭐ R-1.7 (6. 10. 2026, N-3 / N-4): „Zadejte poslední HbA1c v Nastavení
        # → Profil pacienta…" (pokyn pacientovi) → popis chybějícího údaje.
        _gmi_hba1c_rows_html = (
            f'<tr><td>GMI vs. lab HbA1c</td>'
            f'<td colspan="2" style="color:#6B7280;font-style:italic">'
            f'Chyb&#237; data: laboratorn&#237; HbA1c nen&#237; v z&#225;znamech ani v profilu.'
            f'</td></tr>'
        )
    # M218: Age-based TIR/TBR goals (ADA Standards 2025)
    # ⭐ R10 / Q18 B2 (rozhodnutí majitele, V3-B): cíl TIR je VŽDY 70 % — i od
    # 65 let (ADA váže ≥ 50 % na křehké/komplikované pacienty, ne na věk sám).
    # Přísnější hypo cíl TBR < 1 % od 65 let (věk ≥ 65 včetně, D3-1:
    # `export_report.vekova_skupina` → `age_group`) zůstává. ⛔ `tir_goal` z dat se
    # nečte (starší data nesla 50) — zvýraznění „TIR < cíl" pak platí i seniorům.
    _tir_goal = 70
    # ⭐ D2-1 (3. 10. 2026, K-D1-1): cíl pod 3,9 z JEDINÉ tabulky
    # `export_report.SEMAFOR_PRAHY_B207` (dřív vlastní kopie čísel 1 / 4).
    _tbr1_senior = _up.get("age_group") == "senior"
    _tbr1_goal_pct = cil_pod_3_9_d21(senior=_tbr1_senior)
    _tbr1_goal_n = _fmt_cil_d21(_tbr1_goal_pct)
    _tbr1_goal_min = round(_tbr1_goal_pct / 100 * 1440)  # 4 % ⇒ 58 min/den
    #: texty cíle pro KPI / banner / pruh / insight / pravidlo (cs; en přes locales)
    _cil39_txt = cil_pod_3_9_text_d21(senior=_tbr1_senior)
    _cil39_velke = cil_pod_3_9_text_d21(senior=_tbr1_senior, velke=True)
    _cil39_zav = cil_pod_3_9_text_d21(senior=_tbr1_senior, v_zavorce=True)
    # ⭐ B19.5 (M-134): kde se cíl od 65 let přepne, je u čísla vidět „(65+)".
    _tbr1_goal_str = (f"&lt;{_tbr1_goal_n}% (65+)" if _tbr1_senior
                      else f"&lt;{_tbr1_goal_n}% (&lt;{_tbr1_goal_min}&nbsp;min/den)")
    _age_group = _up.get("age_group", "dospeli")
    # ⭐ O-1.5 (6. 10. 2026, K-D78-4): cíle D8-8 (LX5-01 až LX5-04, L4-21) platí
    # pro dospělé ⇒ u pediatrie žádná věta, štítek ani čára D8-8. ⛔ Dětské cíle
    # (ISPAD HbA1c, BMI percentily) se nedomýšlejí — nejsou v ZDROJE.md.
    _cile_d88_o15 = _age_group != "pediatrie"
    # Senior info box (inserted after TIR row)
    # ⭐⭐ B19.5 (2. 10. 2026, M-134): pravidlo majitele Q18 (TBR < 1 % od
    # 65 let) zůstává, ale VYSVĚTLENÉ, ne tiše počítané a ⛔ ne připsané ADA:
    # mezinárodní doporučení váže přísnější cíl na zdravotní stav, ne na věk
    # [L4-21 13.7a/b]. Dřív „(ADA Standards 2025)" — chybná atribuce.
    if _age_group == "senior":
        _senior_tir_box_html = (
            '<tr class="dr"><td colspan="3">'
            '<div style="margin:4px 0;padding:8px 12px;background:#EDE7F6;'
            'border-left:3px solid #7B1FA2;border-radius:0 6px 6px 0;font-size:11px;color:#4A148C;line-height:1.6">'
            '&#8505;&#65039; Od 65 let používá GlucoBite přísnější cíl pro čas pod 3,9: &lt; 1 % místo &lt; 4 % '
            '(rozhodnutí provozovatele appky). Mezinárodní doporučení váže přísnější cíle na zdravotní stav, '
            'ne na věk; zdravý senior má standardní cíl &lt; 4 %'
            + cit("L4-21")
            + '. Volba cíle patří lékaři.'
            '</div></td></tr>'
        )
        _tir_age_footnote = 'Od 65 let: TBR &lt;1% (65+, rozhodnutí provozovatele appky).'
    elif _age_group == "pediatrie":
        _senior_tir_box_html = ""
        # D2-1: cislo z tabulky B20.7 (pediatrie beze zmeny = 4 %).
        # ⭐ D6-9 (grep): ruční ADA 2025 → cit(L4-01).
        # ⭐ D8-2 (6. 10. 2026, S5-108 / T-11): pediatrie cituje ISPAD 2022
        # (L3-44: TIR > 70 %, TBR < 4 %) místo L4-01.
        _tir_age_footnote = f'Pediatrie (&lt;18 let): TIR \u226570%, TBR &lt;{_tbr1_goal_n}%' + cit("L3-44") + '.'
    else:
        _senior_tir_box_html = ""
        # ⭐ D4-4 (5. 10. 2026, K-D3-3): věkové rozpětí z konstant D3-1
        # (jeden zdroj): dospělí = VEK_DOSPELY_OD až VEK_SENIOR_OD − 1
        # (od D3 je senior už od 65 VČETNĚ ⇒ „18–64"). Čísla stojí MIMO
        # české fragmenty katalogu ⇒ EN „(18–64 years)".
        from routers import export_report as _er_d44
        _tir_age_footnote = "" if _up_age else (
            # ⭐ D6-9 (grep): bez ruční ADA 2025.
            'C&#237;le pro dosp&#283;l&#233; ('
            f'{_er_d44.VEK_DOSPELY_OD}&#8211;{_er_d44.VEK_SENIOR_OD - 1}'
            # ⭐ R-1.7 (6. 10. 2026, N-4): „Zadejte datum narození…" (pokyn
            # pacientovi) → popis chybějícího údaje (report.r1.datum_narozeni_chybi).
            ' let). '
            'Datum narozen&#237; v profilu chyb&#237; &#8212; c&#237;le bez v&#283;kov&#233;ho p&#345;izp&#367;soben&#237;.'
        )

    # ⭐⭐ B21.5 (2. 10. 2026, M-111): Wilsonův interval z POČTU ČTENÍ pryč
    # (závorky u TIR / TBR i obě věty „interval spolehlivosti" / „Dostatečný
    # počet měření pro spolehlivý odhad TIR"). Hodnoty senzoru na sobě závisí ⇒
    # přesnost roste s počtem DNÍ [LX3-04]. Nově rámeček „Jak přesná jsou
    # procenta času?" s ± podle dní s daty (B21.2, ≥ 70 % dne) — tabulka
    # `gs.nejistota_tir_body` (jen hodnoty ze zdroje, mezi řádky horší).
    _nej_dny = data.quality.days_with_data
    if _nej_dny is None:  # starší data bez B21.2 ⇒ dny s ≥ 1 čtením
        _nej_dny = data.quality.valid_days
    _nej_x = gs.nejistota_tir_body(_nej_dny)
    if _nej_x is not None:
        _nej_x_txt = f"{_cislo_cz_d73(_nej_x)}"
        _nej_veta_dny = (
            f'Tento report má {_nej_dny} '
            f'dní dat. Čas v rozmezí (kolem 70&#160;%) je z tolika dní přesný zhruba na '
            f'<b>&#177;&#160;{_nej_x_txt} procentních bodů</b>{cit("LX3-04", "LX3-05")}.<br>'
            f'<b>Co to znamená v praxi:</b> '
            f'když se čas v rozmezí mezi dvěma reporty změní o méně než {_nej_x_txt} '
            f'bodů (např. ze 72 na 69&#160;%), nemusí jít o skutečnou změnu &#8212; může to být náhoda (jiné dny, jídla, pohyb). Delší období nejistotu zmenšuje.<br>'
        )
    else:
        _nej_veta_dny = (
            f'Tento report má {_nej_dny} '
            f'dní dat &#8212; méně než 7 dní, od kterých zdroj přesnost uvádí. Odhad je ještě nejistější než &#177;&#160;7.2 procentních bodů.<br>'
        )
    _ci_footnote_row = (
        '<tr><td colspan="3" style="padding:6px 0">'
        '<div style="padding:10px 12px;background:#E3F2FD;border-left:4px solid #1565C0;'
        'border-radius:0 6px 6px 0;font-size:11px;color:#333;line-height:1.5">'
        '&#8505;&#65039; <b>Jak přesná jsou procenta času?</b><br>'
        'Senzor neměří nezávislé vzorky &#8212; hodnota teď je skoro stejná jako před 5 minutami. Proto přesnost nezáleží na počtu měření, ale na počtu dní: 4 000 nebo 20 000 měření za 14 dní dá stejně přesný odhad.<br>'
        + _nej_veta_dny
        # ⭐ D8-2 (6. 10. 2026, S5-109): + cit("LX3-04") ZA větou (klíč
        # report.b21.precision_tbr beze změny).
        + 'U času pod 3,9 (kolem 5&#160;%) je to za 14 dní zhruba &#177;&#160;2 body.'
        + cit("LX3-04") + '<br>'
        '<span style="color:#666">Hodnoty jsou orientační z modelové studie; u konkrétního člověka se mohou lišit.</span>'
        '</div></td></tr>'
    )

    # M234: Pre-build DM1 duration rows for CGM statistics table
    _dm1_cgm_rows_html = ""
    if _dm1_years is not None:
        _dm1_onset_suffix = f" (od {_dm1_onset_year})" if _dm1_onset_year else ""
        # ⭐ B25.5 (3. 10. 2026, M-131): jen údaj (roky nemoci). ⛔ Věta
        # „delší trvání zvyšuje riziko unawareness" i výzva k nastavení alertů
        # pryč — z let nemoci se nic nevyvozuje (diagnóza ⇒ lékař).
        # `dm1_unawareness_risk` z dat (export) se dál NEČTE.
        _dm1_cgm_rows_html = (
            # ⭐ R-1.7 (DO-16): tvar „rok / roky / let" podle čísla.
            f'<tr><td>Trvání DM1</td><td>{_dm1_years}{_dm1_roky_r17}{_dm1_onset_suffix}</td><td>&#8212;</td></tr>'
        )

    # ⛔ B21.6 (2. 10. 2026, M-110): MAGE z reportu odstraněno (bez vyhlazení
    # dávalo u minutového Libre 0,00). Kolísání ukazují CV a SD.
    modd = adv.get("modd", 0)
    lbgi = adv.get("lbgi", 0)
    hbgi = adv.get("hbgi", 0)
    # AUDIT-FIX 2026-07 (kap. 3): nové ADRR (Kovatchev 2006) — hodnota může
    # být None/0 při nedostatku dní; n_days pro poznámku o validitě (<14 dní).
    adrr = adv.get("adrr") or 0
    _adrr_n_days = adv.get("adrr_n_days", 0)
    # M188: CONGA(n)
    _conga = adv.get("conga", {})
    conga_1 = _conga.get("conga_1")
    conga_2 = _conga.get("conga_2")
    conga_4 = _conga.get("conga_4")
    # ⭐ B19.4: barvy / „Nizka–Vysoka" / výklady CONGA pryč (prahy bez zdroje).
    hypo_count = adv.get("hypo_count", 0)
    hypo_nocturnal = adv.get("hypo_nocturnal", 0)
    hypo_level2 = adv.get("hypo_level2", 0)
    hypo_events = adv.get("hypo_events", [])
    # ⭐ B20.8 (3. 10. 2026, B18.3 / M-103): UDÁLOSTI pod 3,0 (≥ 15 min souvisle,
    # `export_report.detect_hypo_events_uroven2`) — každá s datem, časem,
    # délkou a nejnižší hodnotou, bez ohledu na procenta. `hypo_level2` = jejich
    # počet. Starý payload (cache) bez klíče ⇒ seznam se nevypíše (⛔ „žádná").
    _udalosti_l2 = adv.get("hypo_events_l2")
    if isinstance(_udalosti_l2, list):
        hypo_night_l2 = sum(1 for e in _udalosti_l2 if isinstance(e, dict) and e.get("nocturnal"))
    else:
        hypo_night_l2 = sum(1 for e in hypo_events if e.get("nocturnal") and e.get("level") == 2)
    if not isinstance(_udalosti_l2, list):
        _b208_udalosti_html = ""
    elif not _udalosti_l2:
        _b208_udalosti_html = (
            '<div style="margin:4px 0 10px;font-size:11px;color:#555">'
            'Události pod 3,0 (alespoň 15 min souvisle): žádná.</div>')
    else:
        _b208_radky = "".join(
            '<tr>'
            f'<td style="font-size:11px;white-space:nowrap">{_esc(_u.get("start_date_local", ""))}</td>'
            f'<td style="white-space:nowrap">{_esc(_u.get("start_local", ""))}</td>'
            f'<td>{hypo_duration_label(_u)}</td>'
            f'<td style="font-weight:700">{_esc(_cislo_cz_raw_be4(_u.get("nadir", "")))}</td>'
            f'<td>{_hypo_okno_label(_u)[3:]}</td>'
            '</tr>'
            for _u in _udalosti_l2 if isinstance(_u, dict))
        _b208_udalosti_html = (
            '<div style="margin:6px 0 10px">'
            f'<div style="font-size:12px;font-weight:700;margin-bottom:4px">'
            f'Události pod 3,0 (alespoň 15 min souvisle): {len(_udalosti_l2)}&#215;</div>'
            '<table><thead><tr><th>Datum</th><th>Čas</th><th>Délka</th>'
            '<th>Nejnižší (mmol/L)</th><th>Časové okno</th></tr></thead><tbody>'
            + _b208_radky + '</tbody></table>'
            '<div style="font-size:10px;color:#777;margin-top:3px">'
            'Událost = CGM pod 3,0 mmol/L alespoň 15 min souvisle, konec po 15 min souvisle na/nad 3,0. '
            'Uvádí se každá bez ohledu na procenta. Počet &#8222;Závažné (L2)&#8220; = počet těchto událostí; '
            'jedna hypo příhoda pod 3,9 jich může obsahovat víc (v tabulce příhod je pak oznacena L2 jednou).'
            f'{cit("L4-03", "L4-23")}</div></div>')
    # ⭐ B20.2: epizody pozdního večera (22:00–23:59, podle začátku) zvlášť vedle nočních.
    hypo_late_evening = sum(1 for e in hypo_events if e.get("pozdni_vecer"))
    # M220: Normalized hypo rate
    _hypo_stats = adv.get("hypo_stats", {})
    # ⭐ B20.4 (M-109, 2. 10. 2026): frekvence = epizody ÷ ZMĚŘENÝ čas × 7
    # („za tyden mereni", s pokrytím senzorem). Cíle „ADA 2026 < 1/týden"
    # a „L2 < 0,1/týden" SMAZÁNY bez náhrady ⇒ bez barev / fajfek / verdiktu.
    # Pod 70 % pokrytí štítek „orientacni". None = nic nezměřeno ⇒ „&#8212;".
    _hypo_rate_pw = _hypo_stats.get("rate_per_week")
    _hypo_l2_rate_pw = _hypo_stats.get("l2_rate_per_week")
    _hypo_rate_cov = _hypo_stats.get("coverage_pct")
    if _hypo_rate_cov is None:
        _hypo_rate_cov = float(getattr(data.cgm, "sensor_active_percent", 0) or 0)
    _hypo_rate_orient = bool(_hypo_stats.get("orientacni", _hypo_rate_cov < 70))
    # ⭐ NOC-REP-07 (3. 10. 2026): pod minimem dat (72 h měření nebo 20 %
    # pokrytí, zdůvodnění u `export_report.HYPO_FREKVENCE_MIN_*`) se frekvence
    # neukazuje — „— (malo dat …)" s důvodem. Dřív 5 % pokrytí ⇒ „10,0 za
    # tyden". Starší data (cache bez klíče `malo_dat`) se dopočítají tou samou
    # funkcí z `measured_weeks` (chybí-li i to, beze změny).
    from routers.export_report import (
        HYPO_FREKVENCE_MIN_HODIN as _HF_MIN_H,
        HYPO_FREKVENCE_MIN_POKRYTI_PCT as _HF_MIN_POK,
        hypo_frekvence_malo_dat as _hf_malo_dat,
    )
    _hypo_meas_h = _hypo_stats.get("measured_hours")
    if _hypo_meas_h is None and isinstance(_hypo_stats.get("measured_weeks"), (int, float)):
        _hypo_meas_h = float(_hypo_stats["measured_weeks"]) * 7.0 * 24.0
    if "malo_dat" in _hypo_stats:
        _hypo_rate_malo = bool(_hypo_stats.get("malo_dat"))
    elif _hypo_meas_h is not None:
        _hypo_rate_malo = _hf_malo_dat(_hypo_meas_h, _hypo_rate_cov)
    else:
        _hypo_rate_malo = False
    if _hypo_rate_malo:
        _hypo_rate_pw = _hypo_l2_rate_pw = None
    # ⭐ NOC-REP-07: desetinná čárka jen v češtině; EN report desetinnou tečku
    # (dřív „2,0 per week" i v angličtině).
    _hypo_carka = str(locale or "cs").lower().startswith("cs")

    def _hypo_rate_fmt(_v):
        if _v is None:
            return "&#8212;"
        _s = f"{_v:.1f}"
        return _s.replace(".", ",") if _hypo_carka else _s

    if _hypo_rate_malo:
        # i18n: „(malo dat: … senzor meril" je JEDEN fragment katalogu
        # (report.rep.hf_malo_dat) i s čísly minim — změna minim ⇒ změnit
        # i locales (hlídá test NOC-REP-07).
        _hypo_rate_txt = (
            f'&#8212; za týden měření (málo dat: frekvence se uvádí od '
            f'{_HF_MIN_H:.0f} h měření a {_HF_MIN_POK:.0f} % pokrytí; senzor měřil '
            f'{_hypo_rate_fmt(_hypo_meas_h or 0.0)} h, pokrytí senzorem '
            f'{_hypo_rate_cov:.0f} %)'
        )
    else:
        _hypo_rate_txt = (
            f'{_hypo_rate_fmt(_hypo_rate_pw)} za týden měření '
            f'(pokrytí senzorem {_hypo_rate_cov:.0f} %)'
            + (' &#8212; orientační' if _hypo_rate_orient else '')
        )
    # M177: rate-of-fall stats
    hypo_fall_stats = adv.get("hypo_fall_stats", {})
    rapid_fall_count = hypo_fall_stats.get("rapid_fall_count", 0)
    # M180: stacking risk
    stacking_stats = adv.get("stacking_stats", {})
    stacking_has_data = stacking_stats.get("has_data", False)
    stacking_pct = stacking_stats.get("stacking_pct", 0.0)
    stacking_total = stacking_stats.get("total_stacking_events", 0)
    # ⭐ D1-4 (3. 10. 2026, B24.6 / N3-B24-1): procento je ze dávek se ZNÁMÝM
    # aktivním inzulinem ⇒ report vždy řekne, z kolika dávek a u kolika IOB
    # neznámý (DK11). Starší payload bez klíče ⇒ věta se nevypíše.
    stacking_jmenovatel_txt = stacking_jmenovatel_text(stacking_stats)
    # ⭐ D2-2 (3. 10. 2026, K-D1-2): procento, insight a pravidlo jen od
    # STACKING_MIN_ZNAMYCH_DAVEK dávek se známým IOB; jinak „málo dat".
    stacking_dost_dat = stacking_dost_dat_d22(stacking_stats)
    stacking_avg_iob = stacking_stats.get("avg_iob_at_stacking", 0.0)
    stacking_max_iob = stacking_stats.get("max_combined_iob", 0.0)
    stacking_events_list = stacking_stats.get("stacking_events", [])
    stacking_events_shown = stacking_stats.get("stacking_events_shown", len(stacking_events_list))  # noqa: F841  # AUD8-037 NÁLEZ: kolik stacking událostí je REÁLNĚ zobrazeno (seznam je oříznutý) — hodnota se nikde nepoužije, takže se uživateli neřekne, že vidí jen výřez. Nemažu ani nedoplňuji do reportu — klinický modul, změna obsahu reportu není lint.
    stacking_threshold_used = stacking_stats.get("threshold_used", 1.5)
    # M183: Hypo recovery stats
    _hrecov = adv.get("hypo_recovery_stats") or {}
    # ⭐ D1-1 (3. 10. 2026, N3-B20.6-2): doba zotavení v CELÉM reportu z jedné
    # definice `zotaveni_min` (B20.6: začátek epizody → potvrzený konec).
    # Payload bez značky `zotaveni_definice` (cache / starší verze: průměr ze
    # staré `recovery_time_min` od nadiru) ⇒ ⛔ nečíst, spočítat z příhod.
    if _hrecov.get("zotaveni_definice") != "b206":
        from routers.export_report import statistika_zotaveni_d1
        _hrecov = statistika_zotaveni_d1(adv.get("hypo_events") or [])
    hypo_avg_recovery = _hrecov.get("avg_recovery_min")
    # ⭐ D1-1: epizody „bez konce v datech" (výpadek / konec CGM dat) do
    # průměru nepatří — počet se uvádí zvlášť (jako rozložení B20.6).
    # 🪤 Dřív: „N× doba zotavení neznámá — mezera > 20 min" ze staré metriky.
    # (`nezname` = payload ze starší verze bez obou údajů ⇒ řádek u rozložení.)
    _hrecov_unknown = int(_hrecov.get("bez_konce") or 0)
    _hrecov_unknown_html = (
        f' <span style="color:#757575">Bez konce v datech: <b>{_hrecov_unknown}</b> '
        f'(do průměru se nepočítá).</span>'
        if _hrecov_unknown else ''
    )
    hypo_max_recovery = _hrecov.get("max_recovery_min")  # noqa: F841  # AUD8-037 NÁLEZ: nejdelší doba zotavení z hypo se spočítá, ale zobrazuje se jen průměr. Nemažu ani nedoplňuji do reportu — klinický modul, změna obsahu reportu není lint.
    # ⭐ D1-1 (b): `slow_recoveries` (> 45 min) report ⛔ nečte — bez hodnocení.
    dawn = adv.get("dawn", {})
    # M222: Dawn × Deep sleep correlation
    _dsc = adv.get("dawn_sleep_corr", {})
    _dsc_has_data = _dsc.get("has_enough_data", False)
    _dsc_r = _dsc.get("r")
    _dsc_n = _dsc.get("n_pairs", 0)
    _dsc_avg_rise = _dsc.get("avg_dawn_rise")
    # ⭐ B25.2: `interpretation` (síla) se vypisuje přes korelace_s_intervalem_text.
    # M239: Visual separator — Lekarska / Lifestyle-Experimental boundary
    _lifestyle_sep_html = (
        '<div style="margin:28px 0 16px;text-align:center;color:#7c3aed;'
        'font-size:11px;font-weight:600;letter-spacing:1.5px;'
        'border-top:2px solid #EDE7F6;padding-top:14px">'
        '&#9135;&#9135;&#9135; Lifestyle &amp; Experimentální analýzy &#9135;&#9135;&#9135;'
        '</div>'
    )

    # M150i:
    stress_cgm = adv.get("stress_cgm", {})
    stress_r = stress_cgm.get("r")
    stress_n = stress_cgm.get("n", 0)
    stress_interp = stress_cgm.get("interpretation", "")
    stress_pairs = stress_cgm.get("pairs", [])
    wellness = adv.get("wellness_scores", [])
    red_flag_count = adv.get("red_flag_count", 0)
    red_flag_days = adv.get("red_flag_days", [])
    # 🔴 PÁD REPORTU (nález 2026-08-27): sekce „Unikatni GlucoBite analyza"
    # se vykresluje při `stress_r is not None OR wellness`, ale průměr
    # Wellness Score se počítal BEZPODMÍNEČNĚ přes `pystats.mean(...)`.
    # Uživatel se stresem z hodinek a bez CGM (→ `wellness == []`) tedy
    # shodil CELÝ report na `StatisticsError: mean requires at least one
    # data point`. ⛔ Prázdno se vypisuje jako „—", ne jako nula.
    # ⭐ CL-NEW-04: průměr jen z VYHODNOCENÝCH dnů (pokrytí CGM ≥ 70 % dne).
    # Den bez hodnocení (`score None`) ⛔ není nula a ⛔ nevstupuje do průměru;
    # žádný vyhodnocený den ⇒ „—".
    _wl_evaluated = [w for w in wellness if w.get("score") is not None]
    _wl_unevaluated = [w for w in wellness if w.get("score") is None]
    _wellness_avg_str = (
        str(round(pystats.mean(w["score"] for w in _wl_evaluated)))
        if _wl_evaluated else "&#8212;"
    )
    _wl_unev_hypo = [w for w in _wl_unevaluated if w.get("severe_hypo_in_data")]
    _wl_unev_html = ""
    if _wl_unevaluated:
        _wl_unev_html = (
            f'<br>&#9898; Dny bez hodnocení: <b>{len(_wl_unevaluated)}</b> '
            f'({", ".join(w["date"][5:] for w in _wl_unevaluated[:7])}'
            f'{", …" if len(_wl_unevaluated) > 7 else ""}) '
            '&#8212; pokrytí CGM pod 70 % dne, skóre se nepočítá '
            '(šedý sloupec; mimo průměr i mimo ukazatel Inzulin ve dnech s nižším Wellness skóre).'
        )
        if _wl_unev_hypo:
            _wl_unev_html += (
                f'<br><span style="color:#C62828">&#9888; V nevyhodnocených dnech '
                f'({", ".join(w["date"][5:] for w in _wl_unev_hypo[:7])}) '
                # ⭐ D7-6 (S5-21): „vede se jako Red Flag" → označené dny
                # (interní ukazatel). Červená zůstává — hodnota pod 3,0 (hypo).
                'je v datech hodnota pod 3,0 mmol/L &#8212; počítá se mezi označené dny '
                '(interní ukazatel); probrat s lékařem.</span>'
            )
    stress_pairs_json = json.dumps(stress_pairs) if stress_pairs else "[]"
    wellness_json = json.dumps(wellness) if wellness else "[]"
    # M302: GlucoBite Wellness Score
    _gw = adv.get("gbite_wellness") or {}
    _gw_score = _gw.get("score", 0)
    # ⭐ D6-7 a (S5-15, rozhodnutí 5): slovní verdikt („Vyborny / Dobry /
    # Prumerny / Nizky — zvazte konzultaci s lekarem") se v reportu nezobrazuje;
    # pole `interpretation` v datech zůstává, šablona ho nečte. Barvy až v D7.
    _gw_comps = _gw.get("components") or {}
    # ⭐ D7-6 (S5-15, rozhodnutí 2): barva boxu, čísla, pruhů a boxu „Co zlepsit"
    # dřív podle 80 / 60 / 40 (zelená / modrá / oranžová / červená, bez zdroje)
    # ⇒ jedna neutrální barva D6; číslo a INTERNI_STITEK zůstávají.
    _gw_color = NEUTRALNI_RAMECEK_D73
    _gw_bg = NEUTRALNI_POZADI_D73

    def _gw_bar(label: str, contrib: int | None, weight: int, icon: str,
                *, included: bool = True, why: str = "", note: str = "") -> str:
        # ⭐ 2026-09-09: vynechaná složka (contribution None / included False)
        # se ⛔ NEKRESLÍ jako sloupec — šedý řádek „nehodnoceno" + proč.
        # ⭐ 2026-09-23: `note` = doplněk pod sloupcem (u „Bez hypo": z kolika
        # dnů se počítalo). Klinické číslo, které vidí lékař, MUSÍ říct svůj základ.
        _note_html = (f'<div style="font-size:10px;color:#757575;margin:-1px 0 3px 96px">{note}</div>'
                      if note else "")
        if contrib is None or not included:
            return (f'<div style="display:flex;align-items:center;gap:6px;font-size:11px;margin:3px 0;color:#9E9E9E">'
                    f'<span style="width:90px">{icon} {label}</span>'
                    f'<span style="flex:1;font-style:italic">&#8212; nehodnoceno{(" (" + why + ")") if why else ""}</span>'
                    f'<span style="width:45px;text-align:right;font-size:10px">&#8212;/{weight}</span></div>'
                    + _note_html)
        pct = round(contrib / weight * 100) if weight > 0 else 0
        return (f'<div style="display:flex;align-items:center;gap:6px;font-size:11px;margin:3px 0">'
                f'<span style="width:90px;color:#555">{icon} {label}</span>'
                f'<div style="flex:1;height:10px;background:#e0e0e0;border-radius:5px;overflow:hidden">'
                f'<div style="width:{pct}%;height:100%;background:{_gw_color};border-radius:5px"></div></div>'
                f'<span style="width:45px;text-align:right;color:#888;font-size:10px">{contrib}/{weight}</span></div>'
                + _note_html)

    _wellness_box_html = ""
    # ⭐ R03 (audit 2026-09-23, rozhodnutí sekce 5, V3-B): skóre se vydá jen při
    # pokrytí senzorem ≥ 70 % (brána v `export_report._calc_gbite_wellness`, V3-A).
    # Při `unavailable` se ⛔ nekreslí číslo ani složky — a box ⛔ nezmizí potichu
    # (DK11): šedý řádek „nevyhodnoceno" + proč. `no_cgm` (žádné čtení) zůstává
    # skryté jako dřív — report nad nulou dat nekreslí žádná čísla.
    _gw_unavail = bool(_gw.get("unavailable"))
    if _gw_unavail and _gw.get("unavailable_reason") == "low_coverage":
        _gw_cov = _gw.get("coverage") or {}

        def _gw_num(v, fmt="{:.0f}"):
            return fmt.format(v) if isinstance(v, (int, float)) else "&#8212;"
        _wellness_box_html = (
            '<div style="background:#FAFAFA;border-radius:10px;padding:10px 18px;margin:12px 0;'
            'border:1px dashed #BDBDBD;color:#757575;font-size:12px">'
            '&#127942; <b>GlucoBite Wellness Score: nevyhodnoceno</b> &#8212; senzor pokryl '
            f'{_gw_num(_gw_cov.get("coverage_pct"))} % období '
            f'(potřeba &#8805; {_gw_num(_gw_cov.get("min_coverage_pct", 70.0))} %), '
            f'změřeno {_gw_num(_gw_cov.get("measured_days"))} z '
            f'{_gw_num(_gw_cov.get("period_days", data.period_days))} dnů '
            f'(potřeba &#8805; {_gw_num(_gw_cov.get("min_measured_days"))}). '
            'Z tak neúplných dat by skóre vypadalo lépe nebo hůře, než odpovídá skutečnosti.'
            '</div>'
        )
    if _gw_score > 0 and not _gw_unavail:
        _c_tir = _gw_comps.get("tir", {})
        _c_hypo = _gw_comps.get("hypo_free", {})
        _c_rd = _gw_comps.get("readiness", {})
        _c_sl = _gw_comps.get("sleep", {})
        _c_hrv = _gw_comps.get("hrv_trend", {})
        # ⭐⭐ 2026-09-09 (zadání majitele): INDIVIDUÁLNÍ 100 %. Skóre se počítá
        # ze SESTAVY pacienta (CGM, + prsten Oura jen když ho má). Šablona
        # VŽDY říká, z čeho se počítalo, a že se nedá srovnávat mezi pacienty
        # (jinak skok po koupi prstenu vypadá jako změna zdraví). Starší JSON
        # bez `expected` = plná sestava (všech 5 složek) — chování jako dřív.
        _gw_from = _gw.get("computed_from") or {}
        _gw_n_inc = _gw_from.get("n_included", 5)
        _gw_n_tot = _gw_from.get("n_total", 5)
        _gw_w_tot = _gw_from.get("weight_total", 100)
        _gw_expected = _gw_from.get("expected")
        if _gw_expected is None:  # starý JSON → sestava = vše
            _gw_expected = ["tir", "hypo_free", "readiness", "sleep", "hrv_trend"]
        _gw_n_exp = len(_gw_expected)
        _gw_missing = list(_gw_from.get("missing_data") or [])
        _gw_not_coll = list(_gw_from.get("not_collected") or [])
        _gw_unknown = list(_gw_from.get("unknown") or [])
        _gw_partial = bool(_gw.get("partial")) or bool(_gw_missing or _gw_unknown)
        _gw_sources = list(_gw_from.get("sources") or (["CGM", "Oura Ring"] if _gw_n_inc == 5 else ["CGM"]))
        _oura_state_gw = _wsrc_state.get("oura")

        _gw_names = {"tir": "TIR", "hypo_free": "Bez hypo", "readiness": "Recovery",
                     "sleep": "Spánek", "hrv_trend": "HRV trend"}
        _gw_src_of = {"tir": "CGM", "hypo_free": "CGM", "readiness": "prsten Oura",
                      "sleep": "prsten Oura", "hrv_trend": "prsten Oura"}

        def _inc(c: dict) -> bool:
            return c.get("included", c.get("contribution") is not None)

        def _why(c: dict, key: str) -> str:
            """⭐ DVA texty (zadání majitele): nesbírá ⇄ data chybí. ⛔ Nezaměňovat."""
            _st = c.get("status")
            if _st is None:  # starý JSON bez `status`
                _st = "included" if _inc(c) else ("not_collected" if _oura_state_gw == "not_used"
                                                  else "missing_data" if _oura_state_gw else "unknown")
            if _st == "not_collected":
                return "tato data pacient nesbírá (nepoužívá prsten Oura)"
            if _st == "missing_data":
                if key == "hrv_trend" and _oura_state_gw == "used":
                    return "data za toto období chybí (trend HRV potřebuje &#8805;5 dní)"
                return "data za toto období chybí (prsten Oura připojen, nic nedorazilo)"
            return "nehodnoceno (bez dat z prstenu)"

        # ⭐⭐ 2026-09-23 (rozhodnutí majitele): „Bez hypo" se počítá JEN ze
        # ZMĚŘENÝCH dnů a lékař to MUSÍ vidět — u ukazatele je vždy napsáno,
        # z kolika dnů období se počítal. Bez změřeného dne je ukazatel
        # ❔ „nevíme" (⛔ ne 0, ⛔ ne 100 %). Starý JSON bez `measured_days`
        # ⇒ jmenovatel byl `total` (dny období) — píše se tedy poctivě to.
        _hy_total = _c_hypo.get("total")
        _hy_meas = _c_hypo.get("measured_days")
        if _hy_meas is None:
            _hy_meas = _hy_total
        _hy_days = _c_hypo.get("days")
        if _hy_meas is not None and _hy_total is not None and _hy_meas <= 0:
            _hy_note = (f'&#10067; žádný změřený den z {_hy_total} dnů období &#8212; '
                        f'nelze určit (den bez CGM není den bez hypoglykemie)')
            _hy_why = "žádný změřený den v období"
        elif _hy_meas is not None and _hy_total is not None:
            _hy_note = (f'{_hy_days if _hy_days is not None else "&#8212;"} bez hypo z '
                        f'<b>{_hy_meas} změřených dnů</b> ({_hy_meas} z {_hy_total} dnů období se změřilo)')
            _hy_why = ""
        else:
            _hy_note, _hy_why = "", ""

        _gw_setup_txt = " + ".join(_gw_sources) if _gw_sources else "CGM"
        _gw_exp_names = ", ".join(_gw_names.get(k, k) for k in _gw_expected)
        _gw_miss_names = ", ".join(_gw_names.get(k, k) for k in _gw_missing)
        _gw_nc_names = ", ".join(_gw_names.get(k, k) for k in _gw_not_coll)
        # ⭐ Věta o základu skóre se ukazuje VŽDY (i u plné sestavy).
        _gw_basis_html = (
            f'<div style="font-size:10px;color:#616161;margin-top:8px;padding:6px 8px;background:rgba(255,255,255,.6);border-radius:4px;line-height:1.5">'
            f'&#8505; <b>Skóre se u tohoto pacienta počítá z: {_gw_setup_txt}</b> '
            f'(složky {_gw_exp_names}; {_gw_w_tot} bodů přepočítáno na 100). '
            f'<b>100 = nejlepší možný výsledek pro tuto sestavu zdrojů.</b> '
            + (f'Složky {_gw_nc_names} pacient nesbírá (nepoužívá prsten Oura) a do skóre nevstupují. '
               if _gw_nc_names else '')
            + (f'<span style="color:#E65100">&#9888; Složky {_gw_miss_names}: data za toto období chybí &#8212; '
               f'skóre je z {_gw_n_inc} z {_gw_n_exp} složek jeho sestavy.</span> ' if _gw_miss_names else '')
            + 'Chybějící složky se <b>nedosazují</b> žádnou náhradní hodnotou. '
            '<b>&#9940; Skóre nelze srovnávat mezi pacienty</b> &#8212; 100 znamená u každého něco jiného; '
            'po připojení nebo odpojení zařízení se změní i bez změny zdravotního stavu.</div>'
        )
        _gw_setup_badge = (
            f'<span style="font-size:10px;font-weight:600;color:#616161"> (sestava: {_gw_setup_txt}'
            + (f'; {_gw_n_inc} z {_gw_n_exp} složek' if _gw_partial else '') + ')</span>'
        )
        _wellness_box_html = (
            f'<div style="background:{_gw_bg};border-radius:10px;padding:14px 18px;margin:12px 0;'
            f'border:1px solid {_gw_color}40;box-shadow:0 2px 8px rgba(0,0,0,.04)">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">'
            # ⭐ B19.7: vlastní metrika GlucoBite ⇒ štítek místo citace.
            f'<div style="font-size:13px;font-weight:700;color:{_gw_color}">&#127942; GlucoBite Wellness Score{_gw_setup_badge} {INTERNI_STITEK}</div>'
            f'<div style="font-size:28px;font-weight:800;color:{_gw_color}">{_gw_score}<span style="font-size:14px;color:#888">/100</span></div></div>'
            + _gw_bar("TIR", _c_tir.get("contribution", 0), 30, "&#127919;", included=_inc(_c_tir))
            + _gw_bar("Bez hypo", _c_hypo.get("contribution", 0), 20, "&#10003;", included=_inc(_c_hypo),
                      why=_hy_why, note=_hy_note)
            + _gw_bar("Recovery", _c_rd.get("contribution"), 20, "&#128170;", included=_inc(_c_rd), why=_why(_c_rd, "readiness"))
            + _gw_bar("Spánek", _c_sl.get("contribution"), 15, "&#128564;", included=_inc(_c_sl), why=_why(_c_sl, "sleep"))
            + _gw_bar("HRV trend", _c_hrv.get("contribution"), 15, "&#128156;", included=_inc(_c_hrv), why=_why(_c_hrv, "hrv_trend"))
            + _gw_basis_html
            + f'</div>'
        )
        # M302: Disclaimer — co skore je, jak je slozene, proc ty vahy.
        # Vahy odpovidaji _calc_gbite_wellness: TIR 30, Bez hypo 20, Recovery 20,
        # Spanek 15, HRV trend 15 (soucet 100). Recovery/Spanek/HRV cerpaji z Oura.
        # ⛔ 2026-09-09: sestava je individuální — bez prstenu je 100 % = CGM
        # složky; žádná „neutralni nahrada" (ta davala 26,5 bodu z niceho).
        _wellness_box_html += (
            '<div class="se" style="margin-top:6px">'
            '<b>Co je GlucoBite Wellness Score?</b> Kompozitní orientační ukazatel '
            'celkové pohody na škále 0&#8211;100. Jde o <b>vlastní experimentální metriku '
            'GlucoBite</b> &#8212; <b>není klinicky validovaná</b> a slouží jen pro orientaci, '
            'nikoli k diagnostice či úpravě léčby.<br>'
            'Skládá se až z 5 vážených částí (max. body): '
            # ⭐ 18. 9. 2026 (rozhodnutí majitele): sestava MUSÍ napsat, že
            # složka TIR je za MEZINÁRODNÍM pásmem, ne za cílem pacienta.
            # Bez téhle věty čte lékařka skóre postavené na čísle, které
            # nesouhlasí s headline TIR nad ním — a nemá jak zjistit proč.
            # ⛔ Nemazat ani „nesjednocovat" s headline; viz docstring
            # `export_report._calc_gbite_wellness` a
            # `tests/test_wellness_tir_scale_2026_09_18.py`.
            # ⭐ D8-5 (6. 10. 2026, S5-110 / T-22): popis vah zůstává, hodnocení
            # „glykemicka kontrola je nejdulezitejsi" pryč (interní váhy, bez zdroje).
            '<b>TIR 30</b> = největší váha; '
            # ⭐ 2026-09-23: podíl je ze ZMĚŘENÝCH dnů — lékař to musí číst.
            '<b>Bez hypo 20</b> = bezpečnost (podíl dní bez hypoglykemie '
            '<b>ze dnů, kdy senzor měřil</b>; den bez CGM dat se nepočítá jako den bez '
            'hypoglykemie); '
            '<b>Recovery 20</b> + <b>Spánek 15</b> + <b>HRV trend 15</b> = celková regenerace '
            'z prstenu Oura.<br>'
            # ⭐ B25.1 (3. 10. 2026, M-124): jak se počítá trend HRV.
            '<b>HRV trend</b> = průměr posledních 3 nocí proti 7dennímu průměru (&#177;15&#160;%); '
            'méně než 5 nocí s HRV = nehodnoceno (málo dat).<br>'
            '<span style="color:#888">Sestava je <b>individuální</b>: části Recovery, Spánek a HRV trend '
            'jsou ve skóre jen u pacienta, který prsten Oura používá; ostatním tvoří 100 % jen '
            'glykemické části (váhy přepočítané na 100). Chybějící část se nikdy nenahrazuje odhadem '
            'a skóre dvou pacientů s jinou sestavou <b>nelze porovnávat</b>.</span><br>'
            # ⭐ D8-2 (6. 10. 2026, S5-107): ruční „ADA/ATTD" → cit("L4-01").
            '<span style="color:#888">Část <b>TIR</b> používá <b>mezinárodní</b> cílové '
            f'rozmezí (cíl &#8805;{TIR_CIL_PCT_D72} % času v pásmu'
            + cit("L4-01")
            + '), <b>ne</b> cílové rozmezí '
            'nastavené pacientem. Je to záměr: normalizace skóre je navázaná právě na '
            'ten práh, a díky tomu se skóre <b>nezmění jen tím, že si pacient cíl '
            'přenastaví</b> (jinak by změna měřítka vypadala jako změna zdravotního '
            'stavu a hodnoty v čase by nešly porovnat). Hlavní (headline) TIR v přehledu '
            'je proto za cílem pacienta a <b>s touto částí skóre se shoduje jen tehdy, '
            'když má pacient nastavené mezinárodní rozmezí</b>.</span>'
            '</div>'
        )
        # M302: Dynamicky box "Co zlepsit" — vybere 1–2 nejslabsi casti podle
        # pomeru contribution/weight a ukaze cileny tip. Recovery/Spanek/HRV se
        # do doporuceni zaradi jen kdyz jsou skutecne zmerene (jinak by slo o
        # chybejici wearable data, ne o realne slaby vysledek — misto toho tip
        # na pripojeni hodinek).
        _wk_has_wear = (
            _c_rd.get("value") is not None
            or _c_sl.get("value") is not None
            or bool(_c_hrv.get("value"))
        )
        # ⭐ D8-5 (6. 10. 2026, S5-70 / S5-71, rozhodnutí 8): box ukáže JEN,
        # které složky skóre jsou nejslabší — bez rad (⛔ spánková hygiena,
        # „Regeneraci podpori…", „HRV klesa — casto znamka stresu… Zvazte
        # snizeni zateze", „lecbu … probrat s lekarem"). Výběr (1–2 složky pod
        # 85 % maxima, seřazené podle podílu bodů) beze změny.
        _wk_jmena_d85 = {
            "tir": "<b>TIR (čas v cíli)</b>",
            "hypo_free": "<b>Bez hypo</b>",
            "readiness": "<b>Recovery (regenerace)</b>",
            "sleep": "<b>Spánek</b>",
            "hrv_trend": "<b>HRV trend</b>",
        }
        # Kandidati na "nejslabsi" — wearable casti jen kdyz jsou zmerene.
        _wk_cands = [
            ("tir", _c_tir.get("contribution", 0), 30),
        ]
        # ⭐ 2026-09-23: „Bez hypo" může být ❔ nevíme (contribution None —
        # žádný změřený den). Nevíme ⛔ není „nejslabší složka".
        if _c_hypo.get("contribution") is not None:
            _wk_cands.append(("hypo_free", _c_hypo.get("contribution", 0), 20))
        if _c_rd.get("value") is not None:
            _wk_cands.append(("readiness", _c_rd.get("contribution", 0), 20))
        if _c_sl.get("value") is not None:
            _wk_cands.append(("sleep", _c_sl.get("contribution", 0), 15))
        if _c_hrv.get("value"):
            _wk_cands.append(("hrv_trend", _c_hrv.get("contribution", 0), 15))
        # Seradit dle pomeru dosazenych bodu k maximu (nejnizsi = nejslabsi).
        _wk_cands.sort(key=lambda c: (c[1] / c[2]) if c[2] else 1.0)
        # Vzit 1–2 nejslabsi, ale jen ty, ktere nejsou uz temer plne (< 85 % maxima).
        _wk_pick = [c for c in _wk_cands if (c[1] / c[2] if c[2] else 1.0) < 0.85][:2]
        _wk_items = "".join(
            f'<li style="margin:4px 0">{_wk_jmena_d85[k]}</li>' for k, _, _ in _wk_pick
        )
        if _wk_items:
            # ⭐ 2026-09-09: bez prstenu se NEVYZÝVÁ k pořízení — jen se řekne,
            # co se nehodnotilo (⚪), nebo že připojený prsten neposlal data (⛔).
            if _wk_has_wear:
                _wk_wear_note = ''
            elif _wsrc and _wsrc_state.get("oura") == "connected_no_data":
                _wk_wear_note = (
                    '<div style="font-size:10px;color:#888;margin-top:6px">Regenerace (Recovery, '
                    'Spánek, HRV): data za toto období chybí &#8212; prsten Oura je připojený, ale '
                    'neposlal data.</div>'
                )
            elif _wsrc:
                _wk_wear_note = (
                    '<div style="font-size:10px;color:#888;margin-top:6px">Regenerace (Recovery, '
                    'Spánek, HRV): tato data pacient nesbírá (nepoužívá prsten Oura) &#8212; '
                    'nejsou součástí jeho sestavy.</div>'
                )
            else:
                _wk_wear_note = (
                    '<div style="font-size:10px;color:#888;margin-top:6px">Regenerace (Recovery, '
                    'Spánek, HRV) se nehodnotila &#8212; bez dat z prstenu Oura.</div>'
                )
            _wellness_box_html += (
                f'<div style="background:#fff;border:1px solid {_gw_color}40;border-left:4px solid '
                f'{_gw_color};border-radius:0 8px 8px 0;padding:12px 16px;margin:8px 0 16px">'
                f'<div style="font-size:12px;font-weight:700;color:{_gw_color};margin-bottom:6px">'
                f'Nejslabší složky skóre</div>'  # ⭐ D8-5: dřív „💡 Co zlepsit"
                f'<div style="font-size:10px;color:#888;margin-bottom:4px">Podle podílu dosažených bodů z maxima složky; bez doporučení.</div>'
                f'<ul style="margin:0;padding-left:18px;font-size:11px;color:#555;line-height:1.6">'
                f'{_wk_items}</ul>{_wk_wear_note}</div>'
            )

    # 2026-07: Box "Vzorce v tvých datech" — programově detekované vzorce (viz
    # _detect_patterns v export_report). Renderuje se hned pod wellness (append
    # do _wellness_box_html → stejné místo emitace). Nezávislé na wellness score;
    # když žádný vzorec nevyšel, box se vůbec neukáže.
    # ⭐ B25.2 (3. 10. 2026, M-126): korelace se ZATÍM NEJISTOU silou (interval
    # přes nulu / bližší mez < 0,3 / n < 30) ⛔ nejdou do hlavního boxu, ale do
    # 🔬 „Sledujeme — zatím nejisté" s r, 95% intervalem a n (nic nezmizí).
    _patterns_all = adv.get("patterns") or []
    _patterns = [p for p in _patterns_all if not p.get("sledujeme")]
    _sledujeme_html = _korelace_sledujeme_html(
        [p for p in _patterns_all if p.get("sledujeme")])
    if _patterns:
        # ⭐ D7-1 (6. 10. 2026, T-06): tóny watch (dřív oranžová #c47f2a) a good
        # (dřív zelená #2e7d5b) bez zdroje pro hodnocení ⇒ všechny tóny jednou
        # neutrální barvou D6 (rámeček #607D8B, nadpis #37474F), i info (dřív
        # modrá #3b6ea5). Pořadí, ikony a texty karet beze změny.
        _tone_col = {"info": "#607D8B", "watch": "#607D8B", "good": "#607D8B"}
        _pat_items = ""
        # ⭐ R-1.7 (6. 10. 2026, N-12): karta „Bazál a noční hypoglykémie" nese
        # noční TBR celým číslem z exportu („4 % času — cíl <4 %" při 4,5 %) ⇒
        # v šabloně totéž číslo `basal_nocturnal.noc_tbr` s 1 desetinným místem
        # (`tbr_bazal_text_r17`). ⛔ export_report, práh i výpočet beze změny.
        _bazal_tituly_r17 = {translator(_l)("report.pattern.basal_hypo.title") for _l in ("cs", "en")}
        _noc_tbr_r17 = (adv.get("basal_nocturnal") or {}).get("noc_tbr")
        for _p in _patterns[:10]:
            _pc = _tone_col.get(_p.get("tone"), "#607D8B")
            _p_text_r17 = _p.get("text", "")
            if _p.get("title") in _bazal_tituly_r17:
                _p_text_r17 = tbr_bazal_text_r17(_p_text_r17, _noc_tbr_r17)
            _pat_items += (
                f'<div style="background:#fff;border:1px solid {_pc}40;border-left:4px solid '
                f'{_pc};border-radius:0 8px 8px 0;padding:10px 14px;margin:8px 0">'
                f'<div style="font-size:12px;font-weight:700;color:#37474F;margin-bottom:3px">'
                f'{_p.get("icon", "")} {_p.get("title", "")}</div>'
                f'<div style="font-size:11px;color:#555;line-height:1.55">{_p_text_r17}</div>'
                '</div>'
            )
        _wellness_box_html += (
            '<div class="se" style="margin-top:10px">'
            '<b>&#128270; Vzorce ve vašich datech</b><br>'
            '<span style="font-size:11px;color:#888">Automaticky nalezené opakující se '
            'vzorce &#8212; popisné vysvětlení, ne diagnóza.</span>'
            f'{_pat_items}</div>'
        )
    _wellness_box_html += _sledujeme_html
    # M309a: Nutrition sources section
    _ns = adv.get("nutrition_sources") or {}
    _ns_total = _ns.get("total_meals", 0)
    _ns_with = _ns.get("with_carbs", 0)
    _ns_without = _ns.get("without_carbs", 0)
    _ns_pct = _ns.get("carbs_pct", 0)
    _nutri_sources_html = ""
    if _ns_total > 0:
        _ns_color = "#2E7D32" if _ns_pct >= 70 else "#E65100" if _ns_pct >= 30 else "#C62828"
        _nutri_sources_html = (
            f'<div class="sec"><div class="st">&#127860; Nutriční zdroje (ICR podpora)</div>'
            f'<div class="se">Jídla s údaji o sacharidech umožňují přesnější ICR výpočet bolusu. '
            f'Data z Open Food Facts (ODbL) a USDA (public domain).</div>'
            f'<div style="display:flex;gap:12px;margin:12px 0;flex-wrap:wrap">'
            f'<div style="padding:10px 16px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">'
            f'<div style="font-size:24px;font-weight:700;color:{_ns_color}">{_ns_pct:.0f}%</div>'
            f'<div style="font-size:10px;color:#666">jídel se sacharidy</div></div>'
            f'<div style="flex:1;padding:10px;background:#f8f9ff;border-radius:8px;border:1px solid #e8eaf6;display:flex;align-items:center"><div>'
            f'<b>{_ns_with}</b> z {_ns_total} jídel má údaje o sacharidech.<br>'
            # ⭐ R-1.7 (6. 10. 2026, N-4): „— doplnte pres skenovani…" (pokyn
            # pacientovi) pryč ⇒ jen popis chybějícího údaje.
            + (f'<span style="color:#C62828;font-size:11px"><b>{_ns_without}</b> jídel bez údaje o sacharidech (chybí data).</span>'
               if _ns_without > 0 else '<span style="color:#2E7D32;font-size:11px">Všechna jídla mají nutriční data.</span>')
            + f'</div></div></div>'
            f'<div style="font-size:10px;color:#888;font-style:italic">'
            f'Nutriční data: Open Food Facts (openfoodfacts.org, licence ODbL), '
            f'USDA FoodData Central (public domain).</div>'
            f'</div>'
        )

    # M164: IR modifier (M181: updated for AUC normalization)
    # ⭐ B24.5 (3. 10. 2026, M-125, varianta B): „Inzulin ve dnech s nizsim
    # Wellness skore" — 🔬 průzkumné (souvislost, ne příčina) + interní
    # ukazatel GlucoBite (B24.0 b). ⛔ „potreboval jste", ⛔ „Mozna pricina".
    # Skupina < 5 dní ⇒ „malo dat" místo čísla (build: `IR_MIN_DNI_B245`).
    _ir = adv.get("ir_modifier_data") or {}
    ir_mod = _ir.get("ir_modifier")
    ir_note = _ir.get("ir_modifier_note")
    ir_method = _ir.get("ir_method")
    _ir_n1 = _ir.get("bad_days_used") if _ir.get("bad_days_used") is not None else _ir.get("bad_days_count", 0)
    _ir_n2 = _ir.get("good_days_used") if _ir.get("good_days_used") is not None else _ir.get("good_days_count", 0)
    _ir_min = int(_ir.get("min_dni") or 5)
    # Starší cache bez B24.5 (min. 3 dny) ⇒ číslo jen při ≥ 5 dnech v obou skupinách.
    _ir_ok = (ir_mod is not None and (_ir_n1 or 0) >= _ir_min and (_ir_n2 or 0) >= _ir_min)
    _ir_head = (f'<b>&#128300; Inzulin ve dnech s nižším Wellness skóre</b> '
                f'<span style="font-size:10px;color:#5E35B1">&#128300; průzkumné &#8212; souvislost, ne příčina</span> '
                f'{INTERNI_STITEK}<br>')
    _ir_box = ('<div style="margin-top:12px;padding:12px 16px;background:#F3E5F5;border-left:4px solid #7E57C2;'
               'border-radius:0 8px 8px 0;font-size:12px;line-height:1.7">')
    if _ir_ok:
        _ir_vic = "vyšší" if ir_mod >= 0 else "nižší"
        _ir_pct = _cislo_cz(abs(ir_mod))
        if ir_method == "tdd_per_meal_auc":
            ir_text = (f'Ve dnech s Wellness &lt; 60 byla denní dávka na jednotku AUC jídel o {_ir_pct} % '
                       f'{_ir_vic} než ve dnech &#8805; 60 (dní: {_ir_n1} &#215; {_ir_n2}).')
        else:
            ir_text = (f'Ve dnech s Wellness &lt; 60 byla denní dávka o {_ir_pct} % '
                       f'{_ir_vic} než ve dnech &#8805; 60 (dní: {_ir_n1} &#215; {_ir_n2}; AUC jídel nebylo k dispozici).')
        _ir_html = (
            _ir_box + _ir_head + ir_text
            + '<br><span style="color:#555;font-size:11px"><b>Souvislost, ne příčina:</b> vyšší glykemie sama '
              'snižuje skóre a zároveň vede k víc korekcím.</span></div>'
        )
    elif ir_note or (_ir and ir_mod is not None):
        _ir_html = (_ir_box + _ir_head
                    + f'<span style="color:#777">Málo dat &#8212; potřeba aspoň {_ir_min} dní v každé skupině '
                      f'(dní: {_ir_n1} &#215; {_ir_n2}).</span></div>')
    else:
        _ir_html = ""
    meal_auc = adv.get("meal_auc_ranking", [])
    # ⭐ V2b-11 (V3-B): JSON s UŽIVATELSKÝMI texty (názvy jídel) jde do <script>
    # ⇒ `<` jako \u003c (obrana do hloubky: `</script>` v názvu nesmí ukončit skript).
    meal_auc_json = json_for_script(meal_auc) if meal_auc else "[]"
    # ⭐ D7-4 (S5-53): skupiny bodů v mapě jídel podle pásma AUC (pole
    # `icr_quality` z export_report: good < 200, moderate 200–500, poor > 500),
    # dřív „Dobra kompenzace / Stredni / Spatna". Bez češtiny, čísla z konstanty.
    _sc_l_good_d74 = f"AUC < {AUC_PASMA_D74[0]}"
    _sc_l_mod_d74 = f"AUC {AUC_PASMA_D74[0]}-{AUC_PASMA_D74[1]}"
    _sc_l_poor_d74 = f"AUC > {AUC_PASMA_D74[1]}"
    _auc_pasma_d74 = auc_pasma_text_d74()
    from services.meal_auc_service import MIN_POKRYTI_SROVNANI_PCT as _MPS_D74
    _min_pokryti_d74 = f"{_MPS_D74:.0f}"
    # Sprint 12: average rapid dose per meal category
    meal_dose_by_category = adv.get("meal_dose_by_category", []) or []

    def _category_row(c):
        return (
            f'<tr>'
            f'<td>{_esc(c.get("category", "Ostatn\u00ED"))}</td>'
            f'<td style="text-align:center">{c.get("meal_count", 0)}\u00D7</td>'
            f'<td style="text-align:center;font-weight:700">{_cislo_cz_d73(c.get("avg_dose", 0))} U</td>'
            f'<td style="text-align:center;color:#666">{_cislo_cz_d73(c.get("min_dose", 0))} U</td>'
            f'<td style="text-align:center;color:#666">{_cislo_cz_d73(c.get("max_dose", 0))} U</td>'
            f'<td style="text-align:right;color:#444">{_cislo_cz_d73(c.get("total_insulin", 0))} U</td>'
            f'</tr>'
        )

    if meal_dose_by_category:
        _meal_dose_category_html = (
            '<div class="st" style="margin-top:20px">Pr\u016Fm\u011Brn\u00E9 d\u00E1vkov\u00E1n\u00ED dle typu j\u00EDdla</div>'
            '<table><thead><tr>'
            '<th>Kategorie</th>'
            '<th style="text-align:center">Po\u010Det j\u00EDdel</th>'
            '<th style="text-align:center">Pr\u016Fm\u011Br d\u00E1vky</th>'
            '<th style="text-align:center">Min</th>'
            '<th style="text-align:center">Max</th>'
            '<th style="text-align:right">Celkem</th>'
            '</tr></thead><tbody>'
            + "".join(_category_row(c) for c in meal_dose_by_category)
            + "</tbody></table>"
            '<p style="font-size:10px;color:#777;margin-top:6px">'
            # ⭐ R-1.6 (6. 10. 2026, DO-11): „(Sprint 10 párování)" pryč (interní název).
            # ⭐ R-1.7 (6. 10. 2026, DO-16): překlep „nespačrované bolusů" →
            # „nespárované bolusy" (klíč report.r1.rapid_k_jidlu_r17).
            'Pouze rapid insulin p\u0159i\u0159azen\u00FD k j\u00EDdlu. '
            'Korek\u010Dn\u00ED d\u00E1vky a nesp\u00E1rovan\u00E9 bolusy se nepo\u010D\u00EDtaj\u00ED.'
            '</p>'
        )
    else:
        _meal_dose_category_html = ""
    # M175: Meal aggregates — 90-day historical per meal_name
    meal_agg = adv.get("meal_aggregates", [])
    meal_agg_has_data = len(meal_agg) >= 2
    # ⭐ V3-1 (V3-B Předat 1, V5-C): kolik jídel vypadlo ze srovnání kvůli
    # pokrytí senzorem (DK11 — nic nezmizí potichu; dřív jen obecná věta).
    _meal_rank_excl_note = vynechana_jidla_pokryti_html(
        adv.get("meal_auc_ranking_excluded_low_coverage"))
    _meal_agg_excl_note = vynechana_jidla_pokryti_html(
        adv.get("meal_aggregates_excluded_low_coverage"))
    # M230: TAR episodes
    tar_episodes = adv.get("tar_episodes", [])
    # Pre-build aggregate table rows
    def _agg_row(a):
        trend = a.get("trend", "stable")
        # ⭐ D7-4 (S5-61): trend jen směr AUC, bez „zlepseni / zhorseni" a bez
        # barvy (dřív zeleně „AUC klesa — lepsi kompenzace", červeně „horsi").
        # Hodnoty pole `trend` (improving / worsening) v datech beze změny.
        if trend == "improving":
            tarrow = f'<span style="color:{NEUTRALNI_TEXT_D73}">&#8595; AUC klesá</span>'
        elif trend == "worsening":
            tarrow = f'<span style="color:{NEUTRALNI_TEXT_D73}">&#8593; AUC roste</span>'
        else:
            tarrow = '<span style="color:#888">&#8594; stabilní</span>'
        # ⭐ D7-4 (S5-51 / S5-61): AUC bez barvy (dřív > 500 červeně / > 200 oranžově / zeleně).
        auc_color = NEUTRALNI_TEXT_D73
        peak_txt = f'{_cislo_cz_d73(a["avg_peak"])} mmol/L' if a.get("avg_peak") else "—"
        cnt_txt = f'{a["occurrence_count"]}x'
        # M223: success rate column
        _sr = a.get("success_rate_pct")
        _sc = a.get("success_count", 0)
        _st = a.get("success_total", 0)
        if _sr is None or _st == 0:
            success_txt = '<span style="color:#999">—</span>'
        else:
            # ⭐ D7-4 (S5-62): úspěšnost jídla bez barvy (dřív ≥ 80 / ≥ 60 / jinak).
            _sr_color = NEUTRALNI_TEXT_D73
            success_txt = f'<span style="color:{_sr_color};font-weight:700">{_sc}/{_st} ({_sr:.0f}%)</span>'
        # M229: TAR rate column
        _tr_pct = a.get("tar_rate_pct")
        _tr_cnt = a.get("tar_count", 0)
        _tr_tot = a.get("tar_total", 0)
        _tr_contrib = a.get("tar_contribution_pct", 0.0)
        if _tr_pct is None or _tr_tot == 0:
            tar_rate_txt = '<span style="color:#999">—</span>'
        else:
            # ⭐ D7-4 (S5-62): TAR rate bez barvy (dřív > 50 / ≥ 20 / jinak).
            _tr_color = NEUTRALNI_TEXT_D73
            _tr_tooltip = (f"% výskytů kde CGM &gt; {_cislo_cz_d73(_tir_high_html)} mmol/L kdykoli po jídle. "
                           f"TAR Contribution: {_tr_contrib:.0f}% celkového času v hyperglykemii.")
            tar_rate_txt = (f'<span style="color:{_tr_color};font-weight:700" title="{_tr_tooltip}">'
                            f'{_tr_cnt}/{_tr_tot} ({_tr_pct:.0f}%)</span>')
        return (f'<tr><td style="font-weight:600">{_esc(a["meal_name"])}</td>'
                f'<td style="text-align:center">{cnt_txt}</td>'
                f'<td style="text-align:center;color:{auc_color};font-weight:600">{a["avg_auc"]:.0f} / {a["median_auc"]:.0f}</td>'
                f'<td style="text-align:center">{peak_txt}</td>'
                f'<td style="text-align:center;font-size:11px">{tarrow}</td>'
                f'<td style="text-align:center;font-size:11px">{success_txt}</td>'
                f'<td style="text-align:center;font-size:11px">{tar_rate_txt}</td></tr>')
    _agg_rows_html = "".join(_agg_row(a) for a in meal_agg) if meal_agg_has_data else ""
    # M223: overall success rate summary
    _all_sc = sum(a.get("success_count", 0) for a in meal_agg)
    _all_st = sum(a.get("success_total", 0) for a in meal_agg)
    _all_sr = round(_all_sc / _all_st * 100, 1) if _all_st > 0 else None
    # ⭐ D7-4 (S5-62): celková úspěšnost bez barvy (dřív ≥ 80 / ≥ 60 / jinak).
    _all_sr_color = NEUTRALNI_TEXT_D73
    # M229: biggest TAR contributor note
    _tar_contributors = [a for a in meal_agg if (a.get("tar_contribution_pct") or 0) > 20 and a.get("tar_count", 0) > 0]
    _top_tar_contributor = max(_tar_contributors, key=lambda x: x.get("tar_contribution_pct", 0), default=None)
    _top_tar_html = ""
    if _top_tar_contributor:
        _ttc_name = _esc(_top_tar_contributor["meal_name"])  # B8: escape do <b>...</b>
        _ttc_pct = _top_tar_contributor.get("tar_contribution_pct", 0)
        # ⭐ D7-4: box „Nejvetsi podil na case nad rozmezim" neutrálně (dřív
        # oranžový #FFF3E0 / #E65100 / #BF360C); práh spuštění (> 20 %) beze změny (D8-6).
        _top_tar_html = (
            f'<div style="margin-top:8px;padding:8px 12px;background:{NEUTRALNI_POZADI_D73};border-left:3px solid {NEUTRALNI_RAMECEK_D73};'
            f'border-radius:0 6px 6px 0;font-size:12px;color:#37474F">'
            # ⭐ D6-4a (5. 10. 2026, S5-63): ⛔ „Nejvetsi prispevatel k TAR … — bolus
            # a jeho nacasovani k tomuto jidlu probrat s lekarem" (jmenuje davku).
            # Popis dat + obecne „probrat s lekarem"; TAR rate jidla je v tabulce.
            # Prah spusteni (> 20 %) a barva boxu beze zmeny (D7 / D8).
            f'&#9651; <b>Největší podíl na čase nad rozmezím:</b> <b>{_ttc_name}</b> '
            f'({_ttc_pct:.0f} %). '
            f'<span style="font-size:10px;color:#888">Probrat s lékařem.</span>'
            f'</div>'
        )
    # M156: Pre-compute best/worst ICR meals for interpretation box
    # AUDIT-FIX 2026-06 2.3: ranking prepsan —
    #  1) metrika = inzulin na porci (insulin_per_portion = bolus_u /
    #     portion_value); VYSSI = vice inzulinu = HURE kompenzovatelne.
    #     Drive kod vybiral min() z INVERZNI metriky (porce/U) jako
    #     "nejlepsi" → ukazoval over-bolusovana jidla jako nejlepsi.
    #  2) prah: jidlo musi mit >= 3 vyskyty s validni metrikou (bolus_u > 0
    #     — nulove/chybejici bolusy jsou None uz v export_report).
    #  3) porovnava se PRUMER metriky per jidlo, ne jednotlive vyskyty.
    #  Pokud po filtru nezbydou >= 2 ruzna jidla, box se nahradi disclaimerem.
    _MIN_ICR_OCCURRENCES = 3
    _icr_by_meal: dict = {}
    for _m in meal_auc:
        _ipp = _m.get("insulin_per_portion", _m.get("effective_icr"))
        if _ipp is not None and _m.get("meal_name"):
            _icr_by_meal.setdefault(_m["meal_name"], []).append(
                (float(_ipp), float(_m.get("auc_value") or 0))
            )
    _icr_candidates = []
    for _mn, _vals in _icr_by_meal.items():
        if len(_vals) >= _MIN_ICR_OCCURRENCES:
            _icr_candidates.append({
                "meal_name": _mn,
                "avg_ipp": sum(v for v, _ in _vals) / len(_vals),
                "avg_auc": sum(a for _, a in _vals) / len(_vals),
                "n": len(_vals),
            })
    if len(_icr_candidates) >= 2:
        _best_icr = min(_icr_candidates, key=lambda x: x["avg_ipp"])
        _worst_icr = max(_icr_candidates, key=lambda x: x["avg_ipp"])
        _icr_box_html = (
            f'<div style="margin-top:12px;padding:12px 16px;background:#f8f9ff;border-radius:8px;border:1px solid #e8eaf6;font-size:12px;line-height:1.8">'
            # ⭐ R12 (audit 2026-09-23, V3-B): ⛔ žádné hodnocení („nejlépe/nejhůře
            # kompenzovatelné", 🏆/⚠️) — porce různých jídel nejsou srovnatelná
            # sacharidová zátěž; metrika jen popisuje inzulin na porci.
            f'<div>&#9656; <strong>Nejméně inzulinu na porci</strong>: {_esc(_best_icr["meal_name"])} '
            f'(MIDI={_cislo_cz_d73(_best_icr["avg_ipp"], 2)} U/porce, prům. AUC={_best_icr["avg_auc"]:.0f}, n={_best_icr["n"]})</div>'
            f'<div>&#9656; <strong>Nejvíce inzulinu na porci</strong>: {_esc(_worst_icr["meal_name"])} '
            f'(MIDI={_cislo_cz_d73(_worst_icr["avg_ipp"], 2)} U/porce, prům. AUC={_worst_icr["avg_auc"]:.0f}, n={_worst_icr["n"]})</div>'
            f'<div style="font-size:10px;color:#888;margin-top:4px">Pouze jídla s &ge;{_MIN_ICR_OCCURRENCES} výskyty s přiřazeným bolusem; porovnává se průměrné MIDI (U/porce). '
            f'Popis dat, ne hodnocení: porce různých jídel nejsou stejná sacharidová zátěž.</div>'
            f'</div>')
    else:
        _icr_box_html = (
            f'<div style="margin-top:12px;padding:8px 12px;background:#f8f9fc;border-radius:6px;border:1px dashed #c5cae9;font-size:11px;color:#777">'
            f'Přehled jídel s nejméně/nejvíce inzulinu na porci vynechán — '
            f'žádná 2 různá jídla nemají &ge;{_MIN_ICR_OCCURRENCES} výskyty s přiřazeným bolusem.</div>')

    # M214: BVI — Bolus Variability Index per meal (from meal_auc fingerprint data)
    # Groups meal occurrences by name, computes CV(bolus_u) for meals with >=3 occurrences
    _bvi_by_meal: dict = {}
    for _bm in meal_auc:
        _mn = _bm.get("meal_name", "")
        _bu = _bm.get("bolus_u")
        if _mn and _bu is not None and _bu > 0:
            _bvi_by_meal.setdefault(_mn, []).append(float(_bu))
    _bvi_results = []
    for _mn, _doses in _bvi_by_meal.items():
        if len(_doses) >= 3:
            _bvi_mean = sum(_doses) / len(_doses)
            _bvi_sd = pystats.stdev(_doses)
            _bvi_cv = round(_bvi_sd / _bvi_mean * 100, 0) if _bvi_mean > 0 else 0
            _bvi_results.append({"meal": _mn, "cv": _bvi_cv, "mean": round(_bvi_mean, 1),
                                  "sd": round(_bvi_sd, 1), "n": len(_doses)})
    _bvi_results.sort(key=lambda x: x["cv"], reverse=True)
    _bvi_top3 = _bvi_results[:3]
    if _bvi_top3:
        def _bvi_row(b: dict) -> str:
            # ⭐ R11 (audit 2026-09-23, V3-B): popis rozptylu, ⛔ žádná rada —
            # CV absolutních dávek nezohledňuje porci, sacharidy, IOB ani glykémii.
            # ⭐ D7-4 (S5-64): dřív ≥ 50 % oranžově „Velky rozptyl…" / jinak
            # zeleně „Mensi rozptyl davek." ⇒ jeden popis „Rozptyl davek u
            # stejneho nazvu jidla: X %" bez barvy a bez stupně (práh 50 pryč).
            _dose_range = f'{_cislo_cz_d73(b["mean"] - b["sd"])}U / {_cislo_cz_d73(b["mean"] + b["sd"])}U'
            return (f'<div style="display:flex;align-items:baseline;gap:6px;font-size:12px;margin:4px 0">'
                    f'<span style="color:{NEUTRALNI_TEXT_D73};font-size:14px">&#9656;</span>'
                    f'<span><b>{_esc(b["meal"])}</b>: {_dose_range} <span style="color:#888">(BVI={b["cv"]:.0f}%)</span>'
                    f'<br><span style="font-size:10px;color:{NEUTRALNI_TEXT_D73};margin-left:16px">'
                    f'Rozptyl dávek u stejného názvu jídla: {b["cv"]:.0f} %</span></span>'
                    f'</div>')
        _bvi_rows_html = "".join(_bvi_row(b) for b in _bvi_top3)
        _bvi_html = (
            f'<div class="st" style="margin-top:16px">Bolus Variability Index (BVI) '
            # ⭐ D7-4: štítek „Experimentalni" neutrálně (dřív zelený #E8F5E9 / #2E7D32).
            f'<span style="background:{NEUTRALNI_POZADI_D73};color:{NEUTRALNI_TEXT_D73};border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">&#9685; Experimentální</span></div>'
            f'<div style="font-size:12px;color:#555;margin-bottom:6px">Variabilita bolus dávek per jídlo (na základě jídelního fingerprintu):</div>'
            f'{_bvi_rows_html}'
            # ⭐ D8-5 (6. 10. 2026, rozhodnutí 8): hypotéza „Rozptyl davek muze byt
            # dan velikosti porce, sacharidy nebo glykemii…" smazána (obecný výklad
            # bez zdroje); co BVI nezohledňuje, říká patička níž.
            f'<div style="font-size:10px;color:#888;font-style:italic;margin-top:8px;padding:6px 10px;background:#f5f5f5;border-radius:4px">'
            # B31.4 (2. 10. 2026, M-155, B34): pryč zastaralá věta, že NovoPen
            # nepřenáší data z kalkulátoru (appka návrhy ukládá).
            f'&#8505; Bolus Variability Index je experimentální metrika z podaných dávek '
            f'(nezávislá na návrzích kalkulačky). BVI popisuje rozptyl absolutních dávek u stejného názvu jídla; '
            f'nezohledňuje velikost porce, sacharidy, aktivní inzulin ani glykemii před jídlem. Data: alespoň 3 výskyty jídla v fingerprintu.</div>')
    else:
        _bvi_html = (
            f'<div class="st" style="margin-top:16px">Bolus Variability Index (BVI) '
            f'<span style="background:{NEUTRALNI_POZADI_D73};color:{NEUTRALNI_TEXT_D73};border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">&#9685; Experimentální</span></div>'
            f'<div style="padding:8px 12px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">'
            # ⭐ R-1.7 (6. 10. 2026, N-4): „Logujte jidla konzistentne…" → co chybí.
            f'&#9888; <b>Málo dat</b> \u2014 pro analýzu chybí &#8805;3 výskyty stejného jídla (stejný název) v jídelním fingerprintu.</div>')

    daily_profs = adv.get("daily_profiles", [])
    daily_profs_json = json.dumps(daily_profs) if daily_profs else "[]"
    # ⭐ D8-5 (6. 10. 2026, S5-55 / T-24): denní karta (JS níž) „⚠ Bolus x U
    # hh:mm → hypo hh:mm" (oranžově) → „Bolus x U hh:mm; hypo hh:mm (souvislost,
    # ne pricina)" bez šipky, neutrálně. Pole `m249_warning` beze změny.
    # AUDIT-FIX 2026-07 (kap. 4.2): brana validity dat — konsenzus ATTD/ADA
    # doporucuje >=14 dni dat a >=70 % aktivniho senzoru pro spolehlive CGM
    # metriky (TIR/GMI/CV). Metriky NECHAVAME, jen je nahore oznacime.
    # daily_profiles obsahuji jen dny s >=1 CGM merenim -> pocet dni s daty.
    # ⭐⭐ B21.2 (2. 10. 2026, M-117): JEDEN banner místo dvou (dřív tenhle
    # „≥ 14 dní" a oranžový „doporučujeme alespoň 10 dní" pro 5–9denní období).
    # Den s daty = ≥ 70 % dne pokryto CGM (`quality.days_with_data`); starší
    # data bez B21.2 ⇒ dny s ≥ 1 čtením (dřívější definice).
    # Banner se nezobrazí, když platí doporučení: ≥ 14 dní s daty, nebo
    # ≥ 10 dní při celkovém pokrytí ≥ 80 %; a celkové pokrytí ≥ 70 %.
    _gate_days_with_data = data.quality.days_with_data
    if _gate_days_with_data is None:
        _gate_days_with_data = len(daily_profs)
    _gate_sensor_pct = data.cgm.sensor_active_percent
    _gate_ok_days = (_gate_days_with_data >= 14
                     or (_gate_days_with_data >= 10 and _gate_sensor_pct >= 80))
    _gate_reasons = []
    if _gate_sensor_pct < 70:
        _gate_reasons.append(f"pokrytí senzoru {_gate_sensor_pct:.0f} %")
    if not _gate_ok_days:
        _gate_reasons.append(f"{_gate_days_with_data} dní s &#8805;70&#160;% dat")
    if _gate_reasons:
        _data_gate_html = (
            f'<div style="background:#FFEBEE;border-bottom:3px solid #C62828;padding:12px 32px;'
            f'font-size:13px;color:#B71C1C;display:flex;align-items:center;gap:10px">'
            f'<span style="font-size:20px">&#9888;&#65039;</span>'
            f'<span><strong>Metriky mohou být nespolehlivé</strong> ({"; ".join(_gate_reasons)}). '
            f'Mezinárodní doporučení: aspoň 14 dní s &#8805;&#160;70&#160;% dat; při 80&#8211;100&#160;% dat stačí 10 dní.{cit("L4-01", "L4-03", "L4-19")}</span></div>'
        )
    else:
        _data_gate_html = ""
    # M282: Aggregate prediction accuracy across all days
    # ⭐ R-1.6 (6. 10. 2026, N-7): „Zpětná validace 30min predikce … lineární
    # model" z lékařské zprávy PRYČ — neklinická interní metrika (přesnost
    # vlastní predikce appky), lékaři nic neříká. Data (`prediction_accuracy`)
    # se dál počítají v exportu, report je jen netiskne.
    _pred_accuracy_html = ""
    # M249: Night bolus → hypo pattern
    _nbhp = adv.get("night_bolus_hypo_pattern", {})
    _nbhp_count = _nbhp.get("pattern_count", 0)
    _nbhp_warning = _nbhp.get("warning", False)
    _nbhp_occurrences = _nbhp.get("occurrences", [])
    # M159: Average IOB hourly
    avg_iob_hourly = adv.get("avg_iob_hourly", [])
    avg_iob_hourly_json = json.dumps(avg_iob_hourly) if avg_iob_hourly else "[]"
    # M236b: Pre-build avg IOB chart section with per-pen dynamic footnote
    _avg_iob_chart_html = (
        f'<div class="sec"><div class="st">IOB \u00D7 CGM profil (24h)</div>'
        # ⭐ D8-4 (S5-113): popis modelu IOB z `_iob_model_popis_d84`.
        f'<div class="se">Průměrný aktivní inzulin (IOB, oranžové sloupce) a průměrná glykemie (CGM, zelená čára) v průběhu dne. '
        f'IOB: {_iob_model_popis_d84} — {_iob_pen_footnote}</div>'
        f'<div style="height:200px"><canvas id="avgIobChart"></canvas></div></div>'
    ) if avg_iob_hourly else ""
    # M150m: Pre-extract sleep data to avoid unhashable dict in f-string
    sleep_data = adv.get("sleep_cgm") or {}
    sleep_avail = sleep_data.get("available", False)
    sleep_r = sleep_data.get("r", None)
    sleep_n_val = sleep_data.get("n", 0)
    sleep_interp_txt = sleep_data.get("interpretation", "")
    sleep_avg_h = sleep_data.get("avg_sleep", "—")
    sleep_pairs_list = sleep_data.get("pairs", [])
    sleep_pairs_json = json.dumps(sleep_pairs_list)
    # ⭐ D7-6 (S5-73): r < −0,3 zeleně / r > 0,3 červeně (bez intervalu, B25.2
    # jinak) ⇒ neutrálně jako stres; síla jen podle textu s intervalem.
    sleep_r_color = NEUTRALNI_TEXT_D73
    # ⭐ R-1.4 (6. 10. 2026, DO-4): text spánek × ranní glykémie jedním
    # pravidlem 95% intervalu (dřív `interpretation` z exportu podle znaménka
    # r). Věty o směru = fragmenty report.d6.spanek_nizsi / _vyssi.
    _r14_spanek_k = korelace_z_r_n_r14(sleep_r, sleep_n_val)
    _r14_spanek_html = (korelace_veta_r14(
        _r14_spanek_k, jednotka="nocí s daty",
        veta_nizsi="Ve dnech s delším spánkem bývá ranní glykemie ve vašich datech nižší (souvislost, ne příčina).",
        veta_vyssi="Ve dnech s delším spánkem bývá ranní glykemie ve vašich datech vyšší (souvislost, ne příčina).")
        if _r14_spanek_k else f'<b>{sleep_interp_txt}</b>')
    # M216b: Pre-extract sleep phases
    _sp = adv.get("sleep_phases") or {}
    _sp_ok = _sp.get("has_enough_data", False)
    _sp_nights = _sp.get("nights_with_phases", 0)
    _sp_deep = _sp.get("avg_deep_pct")
    _sp_rem = _sp.get("avg_rem_pct")
    _sp_light = _sp.get("avg_light_pct")
    _sp_hours = _sp.get("avg_sleep_hours")
    # Build stacked bar & phase interpretation
    if _sp_ok and _sp_deep is not None and _sp_rem is not None and _sp_light is not None:
        _sp_other = max(0.0, round(100 - _sp_deep - _sp_rem - _sp_light, 1))
        def _phase_bar_seg(color, pct, label):
            if pct <= 0:
                return ""
            return (f'<div style="width:{pct}%;background:{color};height:100%;display:flex;'
                    f'align-items:center;justify-content:center;font-size:9px;color:#fff;'
                    f'font-weight:600;overflow:hidden;white-space:nowrap">{label}&#160;{pct}%</div>')
        _sp_bar = (
            '<div style="display:flex;height:28px;border-radius:6px;overflow:hidden;border:1px solid #ccc;margin:8px 0">'
            # ⭐ R-1.5 (6. 10. 2026, N-11): popisky fází česky (hluboky / REM /
            # lehky), zbytek do 100 % = „bdeni / ostatni" (dřív „?"); barvy beze změny.
            + _phase_bar_seg("#1A237E", _sp_deep, "hluboký")
            + _phase_bar_seg("#7B1FA2", _sp_rem, "REM")
            + _phase_bar_seg("#90CAF9", _sp_light, "lehký")
            + (_phase_bar_seg("#ccc", _sp_other, "bdění / ostatní") if _sp_other >= 1 else "")
            + '</div>')
        # ⭐ D6-8 (5. 10. 2026, S5-13, S5-72, rozhodnutí 4): procenta fází jsou
        # jen popis dat. Pryč (bez zdroje v registru): reference AASM 2023
        # („ref 13–23 % / 20–25 % / 47–60 % / 7–9 h", „— ref. AASM 2023"),
        # ✓ / ⚠ u fází, oranžový box „Deep / REM spánek pod referencí AASM"
        # i věta „REM je klíčový pro paměťové konsolidace…".
        _sp_detail = (
            f'<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:6px">'
            f'<div style="padding:6px 12px;background:#E8EAF6;border-radius:6px;text-align:center;min-width:80px">'
            f'<div style="font-size:18px;font-weight:700;color:#1A237E">{_sp_deep}%</div>'
            f'<div style="font-size:9px;color:#555">hluboký</div></div>'
            f'<div style="padding:6px 12px;background:#F3E5F5;border-radius:6px;text-align:center;min-width:80px">'
            f'<div style="font-size:18px;font-weight:700;color:#7B1FA2">{_sp_rem}%</div>'
            f'<div style="font-size:9px;color:#555">REM</div></div>'
            f'<div style="padding:6px 12px;background:#E3F2FD;border-radius:6px;text-align:center;min-width:80px">'
            f'<div style="font-size:18px;font-weight:700;color:#1565C0">{_sp_light}%</div>'
            f'<div style="font-size:9px;color:#555">lehký</div></div>'
            + (f'<div style="padding:6px 12px;background:#f8f9fa;border-radius:6px;text-align:center;min-width:80px">'
               f'<div style="font-size:18px;font-weight:700;color:#1565C0">{_sp_hours}h</div>'
               f'<div style="font-size:9px;color:#555">Pr&#367;m. d&#233;lka</div></div>' if _sp_hours else "")
            + f'</div>'
        )
        _sp_interp_box = ""
        _sleep_phases_html = (
            f'<div style="margin-bottom:14px">'
            f'<div style="font-weight:600;font-size:12px;color:#333;margin-bottom:4px">Slo&#382;en&#237; sp&#225;nku ({_sp_nights}\u00a0noc&#237;) '
            f'</div>'
            f'{_sp_bar}{_sp_detail}{_sp_interp_box}'
            f'</div>'
        )
    else:
        # ⭐ B31.4 (2. 10. 2026, M-155, B34): popis dat místo zastaralé věty
        # „Garmin nepřenáší fázová data … Sync Garmin přes Health Connect";
        # zdroj = VŠECHNY zdroje, ze kterých noci v období pocházejí.
        _sp_src_labels = [str(x) for x in (_sp.get("source_labels") or []) if x]
        _sp_src_txt = _esc(", ".join(_sp_src_labels)) if _sp_src_labels else "&#8212;"
        _sp_disc = (f"Fáze spánku: {_sp_nights} nocí (potřeba &#8805; 3). "
                    f"Zdroj: {_sp_src_txt}.")
        _sleep_phases_html = (
            f'<div style="margin-bottom:12px;padding:8px 12px;background:#F8F9FA;'
            f'border-left:3px solid #90CAF9;border-radius:0 6px 6px 0;font-size:11px;color:#555">'
            f'<strong>Slo&#382;en&#237; sp&#225;nku (hluboký / REM / lehký):</strong> {_sp_disc}</div>'
        )
    # M150n: Pre-extract bolus timing data
    bt_data = adv.get("bolus_timing") or {}
    bt_json = json.dumps(bt_data.get("buckets", {}))
    bt_avg = bt_data.get("avg_min")
    bt_count = bt_data.get("count", 0)
    # ⭐ B25.4: místo „optimal_pct" (⛔ hodnocení) jen podíl bolusů PŘED jídlem.
    bt_pred = bt_data.get("pred_jidlem_pct")
    # ⭐ D8-4 (6. 10. 2026, S5-35 / T-17): sekce Bolus timing (s daty i „málo
    # dat") — „Prandialni inzulin se podle konsenzu podava asi 15 min pred
    # jidlem" + cit("L1-19"); číslo z konstanty MIMO fragment. ⛔ „Novorapid
    # ~15 min, Fiasp ~5 min", „byva spojen s vyssim postprandialnim spikem",
    # „ovlivnuje vysku postprandialniho peaku" (L1-56 v registru není ⇒ věta
    # o bolusu po jídle bez citace pryč; v sekci zůstává jen popis dat).
    _bolus_timing_veta_d84 = (
        f'Prandiální inzulin se podle konsenzu podává asi {BOLUS_PRED_JIDLEM_MIN_D84} '
        f'min před jídlem{cit("L1-19")}.'
    )
    # M150o: Pre-extract BB × Hypo data
    bb_hypo = adv.get("bb_hypo") or {}
    bb_timeline = adv.get("bb_timeline") or []
    bb_timeline_json = json.dumps(bb_timeline)
    bb_hypo_data = bb_hypo.get("bb_before_hypo", [])
    bb_hypo_json = json.dumps(bb_hypo_data)  # noqa: F841  # AUD8-037 NÁLEZ: serializovaná data Body Battery před hypo pro graf — graf se z nich nikde nekreslí. Nemažu ani nedoplňuji do reportu — klinický modul, změna obsahu reportu není lint.
    bb_avail = bb_hypo.get("available", False)
    bb_low_pct = bb_hypo.get("low_bb_hypo_pct", 0)
    bb_total = bb_hypo.get("total_hypos_with_bb", 0)
    # M286: Oura Ring data
    _oura = adv.get("oura") or {}
    _oura_avail = _oura.get("available", False)
    _oura_days = _oura.get("days", 0)
    _oura_daily = _oura.get("daily", [])
    _oura_daily_json = json.dumps(_oura_daily) if _oura_daily else "[]"
    # M299: Morning Strain Score data for Oura section
    _ms_data = adv.get("morning_strain") or {}
    _ms_avail = _ms_data.get("available", False)
    _ms_avg = _ms_data.get("avg_score", 0)
    _ms_high = _ms_data.get("high_risk_days", 0)
    _ms_total = _ms_data.get("total_days", 0)
    _ms_daily = _ms_data.get("daily", [])
    # ⭐ V4-19 (V5-C): u kolika dní skóre stojí na neúplných datech (INT10:
    # chybějící složka = neznámo, ⛔ ne „0 = bez rizika").
    try:
        _ms_unknown = int(_ms_data.get("days_with_unknown_components") or 0)
    except (TypeError, ValueError):
        _ms_unknown = 0
    _ms_daily_json = json.dumps(_ms_daily) if _ms_daily else "[]"
    # ⭐ D7-6 (S5-74, rozhodnutí 2): „Vysoke / Zvysene / Mirne / Nizke riziko"
    # (≥ 75 / ≥ 50 / ≥ 25, barvy bez zdroje) a „Dny s vysokym rizikem (≥50)"
    # ⇒ „Prumerne skore X" + INTERNI_STITEK, „Dny se skore ≥ 50", neutrálně.
    _ms_color = NEUTRALNI_RAMECEK_D73
    _ms_html = ""
    if _ms_avail and _ms_total >= 3:
        _ms_html = (
            f'<div style="margin:16px 0 8px;padding:12px 16px;background:#f8f9fc;border-radius:8px;border-left:4px solid {_ms_color}">'
            f'<div style="font-size:12px;font-weight:600;color:#1A237E;margin-bottom:8px">&#127777; Ranní Metabolic Strain Score {INTERNI_STITEK}</div>'
            f'<div style="display:flex;gap:16px;flex-wrap:wrap;align-items:center">'
            f'<div style="text-align:center">'
            f'<div style="font-size:28px;font-weight:700;color:{NEUTRALNI_TEXT_D73}">{_ms_avg}</div>'
            f'<div style="font-size:10px;color:#666">průměr / 100</div></div>'
            f'<div style="font-size:11px;color:#555;flex:1">'
            # ⭐ B25.5 (3. 10. 2026, M-131): ⛔ „predikovaná kvalita glykemické
            # kontroly" — interní ukazatel zátěže, ne předpověď.
            f'<b style="color:{NEUTRALNI_TEXT_D73}">Průměrné skóre {_ms_avg}</b> &#8212; &#128300; interní ukazatel GlucoBite '
            f'(zátěž podle teploty, HRV, spánku, klidového tepu a readiness), ne předpověď.<br>'
            f'Dny se skóre &#8805;&#160;{STRAIN_PRAH_D76}: <b>{_ms_high}</b> z {_ms_total}.<br>'
            f'<span style="color:#999">Váhové skóre: teplota 30% + HRV 25% + spánek 25% + RHR 15% + readiness 5%</span>'
            # Oranžová = kvalita dat (rozhodnutí 3); „bez rizika" → „nulova zatez".
            + (f'<br><span style="color:#E65100">&#9888; {_ms_unknown} z {_ms_total} dní '
               f's chybějící složkou (teplota, HRV, spánek, klidový tep nebo readiness) '
               f'&#8212; skóre z neúplných dat, chybějící složka se nepočítá jako nulová zátěž.</span>'
               if _ms_unknown > 0 else '')
            + '</div></div>'
            + (f'<div style="height:120px;margin-top:8px"><canvas id="strainChart"></canvas></div>' if len(_ms_daily) >= 5 else '')
            + f'</div>'
        )
    # M286: Build Oura section HTML
    if _oura_avail and _oura_days >= 3:
        _o_score = _oura.get("avg_sleep_score")
        _o_hrv = _oura.get("avg_hrv")
        _o_rhr = _oura.get("avg_rhr")
        _o_temp = _oura.get("avg_temperature_deviation")
        _o_spo2 = _oura.get("avg_spo2")
        _o_readiness = _oura.get("avg_readiness")
        _o_alerts = _oura.get("temperature_alerts", [])
        _o_alerts_html = ""
        if _o_alerts:
            # ⭐ D7-6 (S5-75): „⚠ Teplotni anomalie: … (N dni nad +0,5 °C)"
            # červeně ⇒ popis dat neutrálně „Dny s odchylkou teploty nad
            # +0,5 °C: N (data)". Práh = export_report `temperature_alerts`.
            _o_alerts_html = (
                f'<div style="margin-top:8px;padding:8px 12px;background:{NEUTRALNI_POZADI_D73};'
                f'border-left:3px solid {NEUTRALNI_RAMECEK_D73};'
                f'border-radius:0 6px 6px 0;font-size:11px;color:{NEUTRALNI_TEXT_D73}">'
                f'<b>Dny s odchylkou teploty nad +{_cislo_cz_d73(OURA_TEPLOTA_PRAH_D76)}&#176;C:</b> '
                f'{len(_o_alerts)} ('
                + ", ".join(f'{d}' for d in _o_alerts[:5])
                + f'{", …" if len(_o_alerts) > 5 else ""}). '
                f'Ve dnech se zvýšenou teplotou může být glykemie ve vašich datech jiná než v ostatních dnech &#8212; souvislost ve vašich datech, ne příčina.</div>'  # D2-5 (a): popis dat, ne pricina
            )
        # M300a: HRV trend data
        _hrv_t = _oura.get("hrv_trend") or {}
        _hrv_trend_lbl = _hrv_t.get("trend", "")
        _hrv_arrow = "\u2193" if _hrv_trend_lbl == "klesajici" else "\u2191" if _hrv_trend_lbl == "stoupajici" else "\u2192"
        # ⭐ D7-6 (S5-75): HRV klesá červeně / stoupá zeleně ⇒ jen směr, neutrálně.
        _hrv_trend_color = NEUTRALNI_TEXT_D73
        _hrv_cv = _hrv_t.get("cv_7d", 0)
        _hrv_sub = f'{_hrv_arrow} {_hrv_trend_lbl} (CV {_hrv_cv}%)' if _hrv_trend_lbl else "RMSSD průměr"

        # M301a: SpO2 screening data
        _spo2_scr = _oura.get("spo2_screening") or {}
        _spo2_cls = _spo2_scr.get("classification", "normal")
        # ⭐ D7-6 (S5-76): SpO2 < 93 červeně / < 95 oranžově / jinak zeleně
        # (prahy bez zdroje) ⇒ neutrálně; popis „n z N noci pod 95 %" zůstává.
        _spo2_color = NEUTRALNI_RAMECEK_D73
        _spo2_low_n = _spo2_scr.get("low_nights", 0)
        _spo2_crit_n = _spo2_scr.get("critical_nights", 0)
        _spo2_total_n = _spo2_scr.get("total_nights", 0)
        _spo2_osa = _spo2_scr.get("osa_flag", False)
        # ⭐ D6-2 d (5. 10. 2026, S5-76): „SNIZENA — n/N noci <95%" → popis dat
        # „n z N noci pod 95 %" (⛔ verdikt; barva zůstává do D7). „n z N" v EN
        # řeší i18n (_DIGIT_Z_DIGIT), fragment report.d6.spo2_noci_pod_95.
        _spo2_sub = f'noční průměr' if _spo2_cls == "normal" else f'{_spo2_low_n} z {_spo2_total_n} nocí pod 95 %'

        # M301 → ⭐ B25.5 (3. 10. 2026, M-131): POPIS dat se zdrojem, ⛔ diagnóza.
        # 🪤 Dřív „může souviset se spánkovou apnoe, OSA … Neléčená OSA zhoršuje
        # glykemickou kontrolu a zvyšuje inzulinovou rezistenci" — z prstenu,
        # který není určen k diagnostice (posunutý prsten = 3 noci 92 %).
        # Informační věta o četnosti apnoe u DM1 (metaanalýza [L4-29]) čeká,
        # až bude L4-29 v registru `report_zdroje.ZDROJE` (NOC-PRESKOCENO).
        _osa_html = ""
        if _spo2_osa:
            _osa_html = (
                f'<div style="margin-top:8px;padding:8px 12px;background:#F5F5F5;border-left:3px solid #78909C;'
                f'border-radius:0 6px 6px 0;font-size:11px;color:#455A64">'
                f'&#9432; <b>SpO2 pod 93&#160;%:</b> {_spo2_crit_n} z {_spo2_total_n} '
                f'nocí (Oura &#8212; prsten není určen k diagnostice). '
                f'Prsten spánkovou apnoe potvrdit neumí &#8212; pokud vás to zajímá, probrat s lékařem.</div>'
            )

        # M300b: Correlations section
        _mm_correlations = _oura.get("correlations") or []
        _corr_html = ""
        if _mm_correlations:
            _corr_rows = ""
            for _cc in _mm_correlations:
                _cr = _cc["r"]
                _cn = _cc["n"]
                # ⭐ R13 (V3-B): směr podle znaménka, neutrální barva — ⛔ žádná
                # zelená ✓ „statisticky významná". ⭐ B25.2 (3. 10. 2026,
                # M-126): síla JEN podle 95% intervalu (`korelace_s_nejistotou`);
                # starší data bez intervalu ⇒ „zatím nejisté".
                _c_color = "#455A64"
                _c_lo, _c_hi = _cc.get("ci_low"), _cc.get("ci_high")
                _c_int = (f'; 95% interval {_cislo_cz_znam_be4(float(_c_lo), 2)}; {_cislo_cz_znam_be4(float(_c_hi), 2)}'
                          if isinstance(_c_lo, (int, float)) and isinstance(_c_hi, (int, float)) else '')
                _c_sila = _B25_SILA_POPIS.get(_cc.get("sila") or "zatim_nejiste", "zatím nejisté")
                _c_desc = f'{correlation_direction_label(_cr)}, {_c_sila}{_c_int}'
                _corr_rows += (
                    f'<tr><td style="font-size:11px">{_cc["icon"]} {_cc["label"]}</td>'
                    f'<td style="font-weight:600;color:{_c_color}">r = {_cislo_cz_d73(_cr, 2)} '
                    f'<span style="font-weight:400;color:#777">({_c_desc})</span></td>'
                    f'<td style="color:#888">{_cn} dní</td></tr>'
                )
            _corr_html = (
                f'<div style="margin:16px 0 8px;padding:12px 16px;background:#f8f9fc;border-radius:8px;border-left:4px solid #5C6BC0">'
                f'<div style="font-size:12px;font-weight:600;color:#1A237E;margin-bottom:8px">&#128202; Multimodální korelace — Oura \u00D7 CGM ({_oura_days} dní)</div>'
                f'<table class="mt" style="font-size:11px"><tr><th>Metrika</th><th>Korelace</th><th>Data</th></tr>'
                + _corr_rows
                + f'</table>'
                f'<div style="font-size:10px;color:#999;margin-top:6px">&#128300; Průzkumné &#8212; souvislost, ne příčina. '
                f'Síla souvislosti jen podle 95% intervalu (bližší mez k nule): zatím nejisté = interval prochází nulou '
                # ⭐ D8-5 (S5-121 / T-26): definice síly zůstává + štítek.
                f'nebo je blíž nule než 0,3; slabá 0,3&#8211;0,5; střední 0,5&#8211;0,7; silná od 0,7 '
                f'({PRAVIDLO_GB_D8}). '
                f'kladná = obě hodnoty rostou spolu, záporná = jedna roste, druhá klesá. '
                f'Čas v rozmezí je mezinárodní 3,9&#8211;10 mmol/L, jen dny s aspoň 70 % dat. '
                f'Souvislost (r), zobrazeny všechny korelace s N&ge;7.</div>'
                f'</div>'
            )
        elif _oura_days < 7:
            _corr_html = (
                f'<div style="margin:8px 0;padding:8px 12px;background:#f8f9fc;border-radius:6px;font-size:11px;color:#999">'
                f'&#128202; Multimodální korelace: nedostatek dat ({_oura_days} dní, potřeba &ge;7).</div>'
            )

        _oura_section_html = (
            f'<div class="sec"><div class="st">&#128995; Oura Ring &#8212; noční recovery ({_oura_days} dní) '
            f'<span style="background:#EDE7F6;color:#4527A0;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">EXPERIMENTÁLNÍ</span></div>'
            f'<div class="se">Oura Ring měří noční biometriky: spánek, HRV, teplota, SpO2. '
            f'Data jsou doplňková — nejsou klinicky validovaná.</div>'
            f'<div class="mg">'
            + (f'<div class="mc blue"><div class="ml">Sleep Score</div><div class="mv">{_o_score:.0f}</div><div class="ms">průměr / 100</div></div>' if _o_score else '')
            + (f'<div class="mc purple"><div class="ml">HRV</div><div class="mv" style="color:{_hrv_trend_color}">{_o_hrv:.0f} ms</div><div class="ms">{_hrv_sub}</div></div>' if _o_hrv else '')
            # ⭐ D7-6 (S5-75): karta teploty dřív > +0,3 °C červená, jinak zelená ⇒ neutrální.
            + (f'<div class="mc neutral"><div class="ml">Teplota</div>'
               f'<div class="mv">{_cislo_cz_znam_be4(_o_temp, 2)}&#176;C</div><div class="ms">odchylka od baseline</div></div>' if _o_temp is not None else '')
            + (f'<div class="mc" style="border-left:3px solid {_spo2_color}"><div class="ml">SpO2</div>'
               f'<div class="mv" style="color:{_spo2_color}">{_cislo_cz_d73(_o_spo2)}%</div><div class="ms">{_spo2_sub}</div></div>' if _o_spo2 else '')
            + f'</div>'
            + (f'<div style="height:180px;margin:12px 0"><canvas id="ouraChart"></canvas></div>' if len(_oura_daily) >= 5 else '')
            + _o_alerts_html
            + _osa_html
            # M299: Morning Strain Score section
            + _ms_html
            # M300b: Multimodal correlations
            + _corr_html
            + f'<div style="margin-top:8px;font-size:10px;color:#888;font-style:italic">'
            f'Zdroj: Oura Ring API V2. HRV = variabilita srdeční frekvence (RMSSD). '
            f'Teplota = odchylka od osobního baseline (ne absolutní). '
            f'Data nejsou náhradou za klinické měření.</div>'
            f'</div>'
        )
    else:
        # ⭐ 2026-09-09 (zadání majitele): sekce se ⛔ NEMAŽE. Nadpis zůstane a
        # pod ním ⚪ „Tato data pacient nesbírá" / ⛔ „Data za toto období
        # chybí". Bez přehledu (starý JSON) se sekce jako dřív nekreslí.
        # ⚠️ Oura s daty, ale < 3 dny → sekce si o obsahu rozhoduje sama
        # (absence_for vrací None pro `used`) → tady se nekreslí jako dřív.
        _oura_section_html = _absent_section(
            '&#128995; Oura Ring &#8212; noční recovery', ("oura",),
            what="spánek, HRV, teplota, SpO2 z prstenu")

    # ── Dech a saturace (migrace 0078, 2026-08-27) ─────────────────────
    # ⚠️ ZÁMĚRNĚ MALÝ BLOK, NE SEKCE. Doktorka má na report minuty. Kalorie,
    # patra, vzdálenost ani aktivní minuty se sem NEDÁVAJÍ — z hlediska léčby
    # diabetu neříkají nic navíc proti krokům. Zůstávají v dashboardu a
    # v datech pro model.
    # ⭐ U KAŽDÉHO ČÍSLA JE ZDROJ A ZPŮSOB VÝPOČTU. Bez toho nejde vysvětlit
    # skok v řadě při výměně náramku a report by opakoval chybu nálezu B2
    # (číslo, u kterého není poznat, jak vzniklo).
    _breath = adv.get("breathing") or {}
    _breath_html = ""
    if _breath.get("available"):
        _rsp = _breath.get("respiration") or {}
        _sp2 = _breath.get("spo2") or {}

        def _src_txt(sources: dict) -> str:
            # ⭐ 2026-09-09: názvy z registru (⛔ ne vlastní mapa zdrojů tady).
            from services import wearable_source_registry as _wsr_b
            if not sources:
                return ""
            return " + ".join(f'{_wsr_b.label_for(k)} ({v} dní)'
                              for k, v in sorted(sources.items()))

        _cards = ""
        if _rsp:
            # ⚠️ `elevated_vs_baseline` může být None = „nedá se rozhodnout"
            # (krátká řada, baseline by se překrývala s porovnávanými dny).
            # ⛔ None se NESMÍ obarvit zeleně jako „v pořádku".
            _rsp_elev = _rsp.get("elevated_vs_baseline")
            # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #3): vyšší / v pořádku bylo oranžově /
            # zeleně (#E65100 / #2E7D32) proti vlastní baseline bez zdroje ⇒
            # neutrálně. Šedá #9E9E9E pro „nedá se rozhodnout" zůstává.
            _rsp_color = ("#9E9E9E" if _rsp_elev is None else NEUTRALNI_TEXT_D73)
            if _rsp.get("baseline") is not None and _rsp.get("recent_3d") is not None:
                _rsp_sub = (f'baseline {_cislo_cz_d73(_rsp["baseline"])} &#8594; posl. 3 dny '
                            f'{_cislo_cz_d73(_rsp["recent_3d"])}')
            else:
                _rsp_sub = (f'{_rsp.get("days", 0)} dní &#8212; na porovnání '
                            f's vlastní baseline je řada zatím krátká')
            _cards += (
                f'<div class="mc" style="border-left:3px solid {_rsp_color}">'
                f'<div class="ml">Klidový dech</div>'
                f'<div class="mv" style="color:{_rsp_color}">{_cislo_cz_d73(_rsp["resting_avg"])}</div>'
                f'<div class="ms">dechu/min &middot; {_rsp_sub}</div></div>'
            )
        if _sp2:
            # ⭐ D7-6 (S5-76): < 93 červeně / < 95 oranžově / jinak zeleně ⇒ neutrálně.
            _sp2_color = NEUTRALNI_RAMECEK_D73
            # ⭐ POČET MĚŘENÍ JE VIDĚT VŽDY — průměr SpO2 bez n je nečitelný.
            _n_txt = (f'{_sp2["measurements"]} měření'
                      if _sp2.get("measurements") else f'{_sp2["days"]} nocí')
            _low_txt = (f' &middot; {_sp2["lowest"]:.0f} % nejnižší'
                        if _sp2.get("lowest") is not None else "")
            _cards += (
                f'<div class="mc" style="border-left:3px solid {_sp2_color}">'
                f'<div class="ml">Saturace SpO2</div>'
                f'<div class="mv" style="color:{_sp2_color}">{_cislo_cz_d73(_sp2["avg"])}%</div>'
                f'<div class="ms">{_n_txt}{_low_txt}</div></div>'
            )
        _note = ""
        if _rsp and _rsp.get("elevated_vs_baseline") is None:
            # ⭐ POZITIVNÍ DETEKCE: „nedá se rozhodnout" je jiná informace než
            # „je to v pořádku". Bez tohohle řádku by chybějící varování
            # vypadalo jako negativní nález.
            _note += (
                '<div style="padding:6px 10px;background:#FAFAFA;'
                'border-left:3px solid #BDBDBD;border-radius:0 4px 4px 0;'
                'font-size:11px;color:#616161;margin-top:8px">'
                '&#8212; Porovnání s vlastní baseline zatím nelze udělat '
                f'(baseline má {_rsp.get("baseline_days", 0)} dní, potřeba '
                '&#8805;3 dny PŘED posledními třemi). '
                'Vzestup dechové frekvence tedy není ani potvrzen, ani vyloučen.</div>'
            )
        if _rsp.get("elevated_vs_baseline"):
            # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #4): box byl oranžový (#FFF3E0 /
            # #FF9800 / #E65100) bez zdroje prahu ⇒ neutrální.
            _note += (
                f'<div style="padding:6px 10px;background:{NEUTRALNI_POZADI_D73};'
                f'border-left:3px solid {NEUTRALNI_RAMECEK_D73};border-radius:0 4px 4px 0;'
                f'font-size:11px;color:{NEUTRALNI_TEXT_D73};margin-top:8px">'
                # ⭐ D6-4a (5. 10. 2026, S5-14): ⛔ „Byva to casny znak infekce,
                # ktera zvysuje potrebu inzulinu." — zustava jen popis dat.
                '&#9888; Klidová dechová frekvence je v posledních dnech '
                'vyšší než vlastní baseline pacienta. '
                '<b>Je to popis dat, ne diagnóza.</b></div>'
            )
        _srcs = _src_txt(_rsp.get("sources") or _sp2.get("sources") or {})
        _breath_html = (
            f'<div class="sec"><div class="st">&#129729; Dech a saturace</div>'
            f'<div class="se">Z náramku. Doplňkové údaje — nejsou klinicky '
            f'validované a nenahrazují měření.</div>'
            f'<div class="mg">{_cards}</div>'
            + _note
            + f'<div style="margin-top:8px;font-size:10px;color:#888;font-style:italic">'
            f'Zdroj: {_srcs or "naramek"}. Klidový dech = nejnižší denní '
            f'hodnota (blíží se hodnotě ve spánku); saturace = průměr měření '
            f'za den. Číslo bez počtu měření by bylo zavádějící, proto je '
            f'počet uveden.</div></div>'
        )
    elif (_breath.get("spo2_insufficient") or {}).get("measurements"):
        # ⭐ POZITIVNÍ DETEKCE: „málo měření" je jiná informace než „nic".
        _bi = _breath["spo2_insufficient"]
        _breath_html = (
            f'<div class="sec"><div class="st">&#129729; Dech a saturace</div>'
            f'<div style="padding:8px 12px;background:#FFF9C4;'
            f'border-left:4px solid #F9A825;border-radius:0 6px 6px 0;'
            f'font-size:12px;color:#555">&#9888; Saturace se měřila jen '
            f'{_bi["measurements"]}x za období (potřeba &#8805;{_bi["required"]}). '
            f'Průměr z tak malá měření by byl zavádějící, proto se '
            f'nezobrazuje.</div></div>'
        )
    else:
        # ⭐ 2026-09-09: nadpis zůstává + ⚪/⛔ text (zdroje dechu/saturace =
        # Garmin a Oura dle registru priorit). Bez přehledu → nic (jako dřív).
        _breath_html = _absent_section(
            '&#129729; Dech a saturace', ("garmin", "oura"),
            what="dechová frekvence a saturace")

    # ── ⭐ Klidový tep podle priority zdrojů (rozhodnutí majitele 23. 9. 2026) ──
    # Do téhle změny se klidový tep v reportu NEKRESLIL vůbec (`avg_rhr` z
    # Oury byl jen v JSONu) a kdo měl jen Garmin, neměl nic. Blok
    # `advanced["resting_hr"]` (viz `export_report._calc_resting_hr_block`)
    # nese STAV + ZDROJ; tady se jen vykreslí — ⛔ šablona nerozhoduje, kdo
    # vyhrál, a nemá vlastní seznam zdrojů (klíče chodí v bloku).
    #
    # ⭐⭐ Lékař MUSÍ vidět, ze kterého zdroje číslo je: Oura = nejnižší tep
    # v noci, Garmin = 7denní klouzavý průměr — dvě různé veličiny. Proto je
    # zdroj v kartě (ne jen v patičce), přepnutí zdroje uprostřed období je
    # přiznané oranžovým rámečkem a zlom Garminovy metody 27. 8. 2026 taky.
    _rhr = adv.get("resting_hr") or {}
    _rhr_html = ""
    _rhr_title = '<div class="st">&#10084;&#65039; Klidov&#253; tep</div>'
    _rhr_state = _rhr.get("state")
    if _rhr_state == "data" and _rhr.get("avg") is not None:
        _rhr_src_lbl = _rhr.get("source_label") or _rhr.get("source") or "?"
        _rhr_days = _rhr.get("source_days") or _rhr.get("days") or 0
        _rhr_card = (
            f'<div class="mc" style="border-left:3px solid #AD1457">'
            f'<div class="ml">Klidov&#253; tep &middot; zdroj: <b>{_rhr_src_lbl}</b></div>'
            f'<div class="mv" style="color:#AD1457">{_rhr["avg"]:.0f}</div>'
            f'<div class="ms">tep&#367;/min &middot; {_rhr_src_lbl} &middot; {_rhr_days} dní'
            + (f' &middot; rozsah {_rhr["min"]:.0f}&#8211;{_rhr["max"]:.0f}'
               if _rhr.get("min") is not None and _rhr.get("max") is not None else '')
            + '</div></div>'
        )
        _rhr_note = ""
        if _rhr.get("mixed"):
            # ⭐ PŘIZNANÉ PŘEPNUTÍ ZDROJE — ⛔ nikdy tiše.
            _segs = _rhr.get("segments") or []
            _seg_txt = "; ".join(
                f'{s.get("source_label") or s.get("source")} '
                f'{s["from"][8:10].lstrip("0")}.{s["from"][5:7].lstrip("0")}.'
                f'&#8211;{s["to"][8:10].lstrip("0")}.{s["to"][5:7].lstrip("0")}. '
                f'({s["days"]} dní)'
                for s in _segs)
            _per = _rhr.get("per_source") or {}
            _per_txt = ", ".join(
                f'{v.get("label", k)} {v["avg"]:.0f}/min ({v["days"]} dní)'
                for k, v in sorted(_per.items()))
            _rhr_note += (
                '<div style="padding:6px 10px;background:#FFF3E0;'
                'border-left:3px solid #FF9800;border-radius:0 4px 4px 0;'
                'font-size:11px;color:#E65100;margin-top:8px">'
                '&#9888; <b>Zdroj klidov&#233;ho tepu se v obdob&#237; m&#283;nil</b> '
                f'({_rhr.get("switches", 0)}&times; p&#345;epnut&#237;): {_seg_txt}. '
                f'Hlavn&#237; &#269;&#237;slo v&#253;&#353;e je JEN z: {_rhr_src_lbl}. '
                f'Pr&#367;m&#283;ry po zdroj&#237;ch: {_per_txt}. '
                'Oura (nejni&#382;&#353;&#237; tep v noci) a Garmin (7denn&#237; klouzav&#253; pr&#367;m&#283;r) '
                'm&#283;&#345;&#237; jinou veli&#269;inu &#8212; hodnoty nelze srovn&#225;vat mezi sebou.</div>'
            )
        _gmc = _rhr.get("garmin_method_change")
        if _gmc:
            # ⚠️ Zlom Garminovy řady 27. 8. 2026 (wearable_source_priority).
            _rhr_note += (
                '<div style="padding:6px 10px;background:#FFF8E1;'
                'border-left:3px solid #F9A825;border-radius:0 4px 4px 0;'
                'font-size:11px;color:#795548;margin-top:8px">'
                '&#9888; <b>Garmin: zm&#283;na zp&#367;sobu m&#283;&#345;en&#237; 27. 8. 2026.</b> '
                f'Dny do 27. 8. ({_gmc.get("days_before", 0)} dní) = denn&#237; minimum tepu (chybn&#253; dopo&#269;et), '
                f'dny od 28. 8. ({_gmc.get("days_after", 0)} dní) = Garmin&#367;v sedmidenn&#237; klouzav&#253; pr&#367;m&#283;r. '
                'Skok v &#345;ad&#283; kolem toho data NENÍ zm&#283;na u pacienta.</div>'
            )
        _rhr_srcs = " + ".join(
            f'{(_rhr.get("per_source") or {}).get(k, {}).get("label", k)} ({v} dní)'
            for k, v in sorted((_rhr.get("sources") or {}).items()))
        _rhr_html = (
            f'<div class="sec">{_rhr_title}'
            f'<div class="se">Z náramku, podle priority zdrojů a toho, co pacient skutečně nosí. '
            f'Doplňkový údaj &#8212; není klinicky validovaný.</div>'
            f'<div class="mg">{_rhr_card}</div>'
            + _rhr_note
            + f'<div style="margin-top:8px;font-size:10px;color:#888;font-style:italic">'
            f'Zdroj: {_rhr_srcs or _rhr_src_lbl}. Způsob: {_rhr.get("aggregation", "")}.</div></div>'
        )
    elif _rhr_state == "fallback":
        # ⭐ FAIL-SAFE PŘIZNANÝ: priorita se neurčila, chová se to jako dřív.
        _fb_val = ""
        if _rhr.get("avg") is not None:
            _fb_val = (f' Uveden je jen údaj z prstenu Oura jako dříve: '
                       f'<b>{_rhr["avg"]:.0f} tepu/min</b> (zdroj: {_rhr.get("source_label") or "Oura"}, '
                       f'průměrný tep ve spánku, {_rhr.get("days", 0)} dní).')
        else:
            _fb_val = ' Žádný údaj z prstenu Oura k dispozici není.'
        _rhr_html = (
            f'<div class="sec">{_rhr_title}'
            '<div style="padding:8px 12px;background:#FFF9C4;border-left:4px solid #F9A825;'
            'border-radius:0 6px 6px 0;font-size:12px;color:#555">&#9888; '
            '<b>Prioritu zdrojů klidového tepu se nepodařilo určit</b> (technická chyba, '
            f'ne chybějící data).{_fb_val}</div></div>'
        )
    elif _rhr_state == "expected_no_data":
        # 🔴 zdroj pacient MÁ, ale mlčí — ⛔ ne prázdno.
        _exp = ", ".join(_rhr.get("expected_sources") or []) or "naramek"
        _rhr_html = (
            f'<div class="sec">{_rhr_title}'
            '<div style="padding:12px 16px;background:#FFF3E0;border-left:4px solid #FF9800;'
            'border-radius:0 6px 6px 0;font-size:12px;color:#E65100">'
            '&#9888; <b>Data za toto období chybí</b> (klidový tep) &#8212; zařízení je připojené '
            f'({_exp}), ale za sledované období klidový tep nedorazil.</div></div>'
        )
    elif _rhr_state in ("not_collected", "unknown"):
        # ❔ nevíme / zdroj není — ⛔ ne prázdno, ⛔ ne nula.
        if _rhr_state == "not_collected":
            _rhr_txt = ('&#9898; <b>Tato data pacient nesbírá</b> (klidový tep) &#8212; '
                        'žádný zdroj klidového tepu (prsten, hodinky ani telefon) pacient nepoužívá. '
                        'Nejde o výpadek sběru dat.')
        else:
            _rhr_txt = ('&#10067; <b>Klidový tep: zdroj nelze určit</b> &#8212; přehled zdrojů '
                        'pacienta není k dispozici a žádná data klidového tepu za období nejsou. '
                        'Nevíme, zda pacient zařízení má.')
        _rhr_html = (
            f'<div class="sec">{_rhr_title}'
            '<div style="padding:12px 16px;background:#FAFAFA;border-left:3px solid #BDBDBD;'
            f'border-radius:0 6px 6px 0;font-size:12px;color:#757575">{_rhr_txt}</div></div>'
        )
    # bez bloku (starý JSON / cache před touto změnou) → sekce se nekreslí (jako dřív)

    # ── M297 helpers: must be defined BEFORE BP section uses them ──
    def _src_label(metric_key: str) -> str:
        """M297c: Small gray source label for a section."""
        _e = _dsu.get(metric_key)
        if not _e or not _e.get("available"):
            return ""
        _u = _e.get("unit", "d")
        # ⭐ R2-b (7. 10. 2026): noci skloňované „14 nocí" (EN „14 nights"),
        # dřív „14 noci" i v EN. „mereni" / „dni" beze změny.
        if _u == "noci":
            return (f'<div style="font-size:10px;color:#999;margin-top:-4px;margin-bottom:8px">'
                    f'(zdroj: {_e["source_label"]}, {_e["days"]}{_noci_r2b(_e["days"])}</div>')
        _ulab = "měření" if _u == "x" else "dní"
        return (f'<div style="font-size:10px;color:#999;margin-top:-4px;margin-bottom:8px">'
                f'(zdroj: {_e["source_label"]}, {_e["days"]} {_ulab})</div>')

    def _low_data_warn(metric_key: str, label: str, min_d: int = 3) -> str:
        """M297d: Orange warning when data exists but is very limited."""
        _e = _dsu.get(metric_key)
        if not _e or not _e.get("available"):
            return ""
        d = _e.get("days", 0)
        if 0 < d < min_d:
            return (f'<div style="padding:6px 10px;background:#FFF3E0;border-left:3px solid #FF9800;'
                    f'border-radius:0 4px 4px 0;font-size:11px;color:#E65100;margin-bottom:8px">'
                    f'&#9888; {label}: pouze {d} dní dat — výsledky jsou orientační.</div>')
        return ""
    # ── /M297 helpers ─────────────────────────────────────────────

    # ── M296: Blood Pressure section ──────────────────────────────
    _bp_data = adv.get("blood_pressure") or {}
    _bp_avail = _bp_data.get("available", False) and _bp_data.get("count", 0) >= 1
    _bp_section_html = ""
    _bp_readings_json = "[]"
    if _bp_avail:
        _bp_count = _bp_data["count"]
        _bp_avg_sys = _bp_data.get("avg_systolic", 0)
        _bp_avg_dia = _bp_data.get("avg_diastolic", 0)
        _bp_avg_pulse = _bp_data.get("avg_pulse")
        _bp_max_sys = _bp_data.get("max_systolic")
        _bp_min_sys = _bp_data.get("min_systolic")
        _bp_trend = _bp_data.get("trend", "")
        _bp_readings = _bp_data.get("readings", [])
        _bp_readings_json = json.dumps(_bp_readings)

        # ⭐ D7-6 (zbytek D6-8): karta a hodnota průměrného TK dřív obarvené
        # podle kategorie ACC/AHA (normal zeleně … st. 2 červeně, mapa
        # `_bp_cls_colors`) — kategorie D6-8 z textu smazal ⇒ barva neutrálně.
        # Pole `classification` v datech zůstává (šablona ho nečte).
        _bp_cls_color = NEUTRALNI_RAMECEK_D73

        # Trend label
        # ⭐ B31.1 (2. 10. 2026, M-151): server vrací "rising"/"falling"/"stable"
        # (dřív šablona znala jen improving/worsening ⇒ syrové anglické slovo).
        # Report popisuje data (B25.5) ⇒ neutrální popis bez „zlepšuje /
        # zhoršuje" a bez semaforu; práh `> 5 mmHg` (majitel B33).
        _bp_trend_labels = {
            "rising": ("&#8599;", "Stoupá"),
            "falling": ("&#8600;", "Klesá"),
            "stable": ("&#8594;", "Stabilní"),
        }
        _bp_trend_color = "#1565C0"
        _bp_delta = _bp_data.get("trend_delta_systolic")
        if _bp_count < 4:
            # DK11: z méně než 4 měření se trend nepočítá ⇒ ne „stabilní".
            _bp_trend_arrow, _bp_trend_label = "&#8212;", "nelze určit (méně než 4 měření)"
            _bp_trend_color = "#666"
        else:
            _bp_trend_arrow, _bp_trend_label = _bp_trend_labels.get(
                _bp_trend, ("&#8212;", "nelze určit (méně než 4 měření)"))
            if isinstance(_bp_delta, (int, float)) and _bp_trend in ("rising", "falling"):
                _bp_trend_label += f' ({_bp_delta_txt(_bp_delta, _bp_trend, locale)} mmHg)'

        # B31.1 (M-151): tabulka = POSLEDNÍCH 20 měření, od nejnovějšího.
        # `_bp_readings` jsou vzestupně (graf TK je musí mít vzestupně) ⇒
        # obrací se JEN pro tabulku.
        _bp_table_src = list(reversed(_bp_readings))[:20]
        _bp_table_caption = (
            f'Posledních {len(_bp_table_src)} z {_bp_count} měření, od nejnovějšího.'
            if _bp_count > len(_bp_table_src)
            else f'Všech {_bp_count} měření, od nejnovějšího.')
        _bp_table_rows = ""
        for _bpr in _bp_table_src:
            _bpr_date = _bpr["date"][:16].replace("T", " ")
            _bp_table_rows += (
                f'<tr><td style="font-size:11px">{_bpr_date}</td>'
                f'<td style="font-weight:600">{_bpr["systolic"]}/{_bpr["diastolic"]}</td>'
                f'<td>{_bpr.get("pulse") or "—"}</td></tr>'
            )

        _bp_section_html = (
            f'<div class="sec"><div class="st">&#128147; Krevní tlak ({_bp_count} měření)</div>'
            + _src_label("blood_pressure")
            # ⭐ D6-8 (S5-68, rozhodnutí 4): cíl „&lt;130/80 (ADA 2025)", věta
            # „klíčové pro prevenci…", kategorie ACC/AHA (Normalni / Zvyseny /
            # Hypertenze st. 1 / 2) a „Doporuceni: merit…" bez zdroje pryč.
            # Pole `classification` v datech a `export_report._classify_bp` zůstávají.
            + f'<div class="se">Přehled měření krevního tlaku za sledované období.</div>'
            # ⭐ D8-8 (rozhodnutí 5 + 6 A): cíl TK PŘI LÉČBĚ podle LX5-02 zpět
            # s citací; ⛔ kategorie TK a ⛔ obarvení podle kategorie.
            + (f'<div class="se">{tk_cil_veta_d88()}</div>'
               if _cile_d88_o15 else '')  # ⭐ O-1.5: pediatrie bez cíle TK
            + f'<div class="mg">'
            f'<div class="mc" style="border-left:4px solid {_bp_cls_color}">'
            f'<div class="ml">Průměrný TK</div>'
            f'<div class="mv" style="color:{_bp_cls_color}">{_bp_avg_sys:.0f}/{_bp_avg_dia:.0f}</div>'
            f'<div class="ms">mmHg</div></div>'
            + (f'<div class="mc blue"><div class="ml">Puls</div>'
               f'<div class="mv">{_bp_avg_pulse:.0f}</div>'
               f'<div class="ms">BPM průměr</div></div>' if _bp_avg_pulse else '')
            + (f'<div class="mc"><div class="ml">Rozsah systoly</div>'
               f'<div class="mv">{_bp_min_sys}–{_bp_max_sys}</div>'
               f'<div class="ms">mmHg (min–max)</div></div>' if _bp_min_sys is not None and _bp_max_sys is not None else '')
            + f'<div class="mc" style="border-left:4px solid {_bp_trend_color}">'
            f'<div class="ml">Trend</div>'
            f'<div class="mv" style="color:{_bp_trend_color}">{_bp_trend_arrow} {_bp_trend_label}</div>'
            # ⭐ R-1.7 (6. 10. 2026, N-9): popisek je definice trendu, ne údaj
            # („Stabilni" + „rozdil … > 5 mmHg" se četlo jako rozdíl > 5).
            f'<div class="ms">(trend = systolický tlak, rozdíl průměru první a druhé poloviny měření &gt; 5 mmHg)</div></div>'
            f'</div>'
            # Chart canvas
            + (f'<div style="height:200px;margin:12px 0"><canvas id="bpTrendChart"></canvas></div>'
               if len(_bp_readings) >= 3 else '')
            # Readings table
            + f'<div style="font-size:11px;color:#666;margin-top:8px">{_bp_table_caption}</div>'
            + f'<div style="overflow-x:auto;margin-top:4px"><table class="mt">'
            f'<tr><th>Datum</th><th>TK (mmHg)</th><th>Puls</th></tr>'
            + _bp_table_rows
            + f'</table></div>'
            f'</div>'
        )
    # ── /M296 ─────────────────────────────────────────────────────

    # ── M321: Historical HbA1c + weight/BMI trend section (additive) ──
    # Mirrors the M296 BP block: metric cards + Chart.js line charts +
    # compact readings table. Rendered only when >=1 reading exists.
    _h1c_data = adv.get("hba1c_trend") or {}
    # ⭐ D8-8: věková skupina pro cíl HbA1c (L4-21 od 65 let, jinak LX5-01).
    _hba1c_senior_d88 = _age_group == "senior"
    _hba1c_cara_d88, _hba1c_cara_lbl_d88 = hba1c_cara_d88(_hba1c_senior_d88)
    # ⭐ D8-8: popisky neutrálních čar v grafech TK (LX5-02) a BMI (LX5-03).
    _tk_cara_lbl_d88 = "cíl ADA při léčbě"
    _bmi_cara_lbl_d88 = "nadváha (WHO)"
    # ⭐ O-1.5 (K-D78-4): čáry D8-8 v JS grafech (TK 130/80, HbA1c 7 / 7,5,
    # BMI 25) jen mimo pediatrii; u pediatrie prázdné `annotations:{}`.
    _tk_anot_o15 = (
        f"tkSysD88:{{type:'line',yMin:{TK_CIL_LECBA_SYS_D88},yMax:{TK_CIL_LECBA_SYS_D88},borderColor:'rgba(96,125,139,0.6)',borderWidth:1.5,borderDash:[5,4],label:{{display:true,content:'{TK_CIL_LECBA_SYS_D88} {_tk_cara_lbl_d88}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'{NEUTRALNI_RAMECEK_D73}',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}"
        f",tkDiaD88:{{type:'line',yMin:{TK_CIL_LECBA_DIA_D88},yMax:{TK_CIL_LECBA_DIA_D88},borderColor:'rgba(96,125,139,0.6)',borderWidth:1.5,borderDash:[5,4],label:{{display:true,content:'{TK_CIL_LECBA_DIA_D88} {_tk_cara_lbl_d88}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'{NEUTRALNI_RAMECEK_D73}',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}"
        if _cile_d88_o15 else "")
    _hba1c_anot_o15 = (
        f"hba1cCilD88:{{type:'line',yMin:{_hba1c_cara_d88},yMax:{_hba1c_cara_d88},borderColor:'rgba(96,125,139,0.6)',borderWidth:1.5,borderDash:[5,4],label:{{display:true,content:'{_hba1c_cara_lbl_d88}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'{NEUTRALNI_RAMECEK_D73}',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}"
        if _cile_d88_o15 else "")
    _bmi_anot_o15 = (
        f"bmiWhoD88:{{type:'line',yMin:{BMI_NADVAHA_OD_D88:.0f},yMax:{BMI_NADVAHA_OD_D88:.0f},borderColor:'rgba(96,125,139,0.6)',borderWidth:1.5,borderDash:[5,4],label:{{display:true,content:'{BMI_NADVAHA_OD_D88:.0f} {_bmi_cara_lbl_d88}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'{NEUTRALNI_RAMECEK_D73}',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}"
        if _cile_d88_o15 else "")
    _wt_data = adv.get("weight_trend") or {}
    _bmi_data = adv.get("bmi_trend") or {}
    _h1c_avail = _h1c_data.get("available", False) and _h1c_data.get("count", 0) >= 1
    _wt_avail = _wt_data.get("available", False) and _wt_data.get("count", 0) >= 1
    _bmi_avail = _bmi_data.get("available", False) and _bmi_data.get("count", 0) >= 1
    _hw_section_html = ""
    _hba1c_readings_json = "[]"
    _weight_readings_json = "[]"
    _bmi_readings_json = "[]"
    if _h1c_avail or _wt_avail:
        _h1c_readings = _h1c_data.get("readings", []) if _h1c_avail else []
        _wt_readings = _wt_data.get("readings", []) if _wt_avail else []
        _bmi_readings = _bmi_data.get("readings", []) if _bmi_avail else []
        _hba1c_readings_json = json.dumps(_h1c_readings)
        _weight_readings_json = json.dumps(_wt_readings)
        _bmi_readings_json = json.dumps(_bmi_readings)

        # Trend arrow/label/color. For HbA1c/weight/BMI, "falling" = zlepseni
        # (nizsi je lepsi), "rising" = zhorseni. "stable" neutral.
        _hw_trend_map = {
            "falling": ("&#8600;", "Klesá", "#2E7D32"),
            "rising": ("&#8599;", "Stoupá", "#C62828"),
            "stable": ("&#8594;", "Stabilní", "#1565C0"),
        }

        def _hw_arrow(_t):
            return _hw_trend_map.get(_t, ("", _t or "&#8212;", "#666"))

        # ⭐ D6-8 (S5-114, rozhodnutí 4): kategorie BMI podle WHO (Podvaha /
        # Normalni / Nadvaha / Obezita) pryč — zdroj v registru není; jen číslo.

        # Metric cards
        _hw_cards = ""
        if _h1c_avail:
            _h1c_a = _hw_arrow(_h1c_data.get("trend", "stable"))
            _hw_cards += (
                f'<div class="mc" style="border-left:4px solid #7B1FA2">'
                f'<div class="ml">Poslední HbA1c</div>'
                f'<div class="mv" style="color:#7B1FA2">{_cislo_cz_d73(_h1c_data.get("latest", 0))}%</div>'
                f'<div class="ms">{_h1c_a[0]} {_h1c_a[1]} ({_h1c_data.get("count", 0)}&times;)</div></div>'
            )
        if _wt_avail:
            _wt_a = _hw_arrow(_wt_data.get("trend", "stable"))
            _hw_cards += (
                f'<div class="mc blue"><div class="ml">Poslední hmotnost</div>'
                f'<div class="mv">{_cislo_cz_d73(_wt_data.get("latest", 0))}</div>'
                f'<div class="ms">kg &#8212; {_wt_a[0]} {_wt_a[1]} ({_wt_data.get("count", 0)}&times;)</div></div>'
            )
        if _bmi_avail:
            _bmi_a = _hw_arrow(_bmi_data.get("trend", "stable"))
            _bmi_latest = _bmi_data.get("latest", 0)
            # ⭐ D8-8 (rozhodnutí 6 A): kategorie WHO (LX5-03) jen < 18,5 /
            # ≥ 25 / ≥ 30, text bez barvy; 18,5–< 25 bez štítku.
            # ⭐ O-1.5 (K-D78-4): u pediatrie bez štítku WHO — jen číslo.
            _bmi_kat_karta_d88 = (_bmi_kategorie_d88(_bmi_latest)
                                  if _cile_d88_o15 else "")
            _bmi_kat_ms_d88 = (f'{_bmi_kat_karta_d88}{cit("LX5-03")} &#8212; '
                               if _bmi_kat_karta_d88 else '')
            _hw_cards += (
                f'<div class="mc"><div class="ml">Poslední BMI</div>'
                f'<div class="mv">{_cislo_cz_d73(_bmi_latest)}</div>'
                f'<div class="ms">{_bmi_kat_ms_d88}{_bmi_a[0]} {_bmi_a[1]}</div></div>'
            )

        # Charts (one per metric, only when >=2 readings so a line is meaningful)
        _hw_charts = ""
        if _h1c_avail and len(_h1c_readings) >= 2:
            _hw_charts += (
                f'<div style="margin:8px 0"><div style="font-size:12px;font-weight:600;'
                f'color:#7B1FA2;margin-bottom:4px">HbA1c (%) v čase</div>'
                f'<div style="height:160px"><canvas id="hba1cTrendChart"></canvas></div></div>'
            )
        if _wt_avail and len(_wt_readings) >= 2:
            _hw_charts += (
                f'<div style="margin:8px 0"><div style="font-size:12px;font-weight:600;'
                f'color:#1565C0;margin-bottom:4px">Hmotnost (kg) v čase</div>'
                f'<div style="height:160px"><canvas id="weightTrendChart"></canvas></div></div>'
            )
        if _bmi_avail and len(_bmi_readings) >= 2:
            _hw_charts += (
                f'<div style="margin:8px 0"><div style="font-size:12px;font-weight:600;'
                f'color:#00695C;margin-bottom:4px">BMI (kg/m&sup2;) v čase</div>'
                f'<div style="height:160px"><canvas id="bmiTrendChart"></canvas></div></div>'
            )

        # Compact readings table: union of HbA1c + weight rows (max 20 each), newest first
        _hw_rows = ""
        for _hr in list(reversed(_h1c_readings))[:20]:
            _hr_date = _hr["date"][:10]
            _hw_rows += (
                f'<tr><td style="font-size:11px">{_hr_date}</td>'
                f'<td style="font-size:11px;color:#7B1FA2">HbA1c</td>'
                f'<td style="font-weight:600">{_cislo_cz_d73(_hr["value"])}%</td></tr>'
            )
        for _wr in list(reversed(_wt_readings))[:20]:
            _wr_date = _wr["date"][:10]
            _hw_rows += (
                f'<tr><td style="font-size:11px">{_wr_date}</td>'
                f'<td style="font-size:11px;color:#1565C0">Hmotnost</td>'
                f'<td style="font-weight:600">{_cislo_cz_d73(_wr["value"])} kg</td></tr>'
            )

        _hw_title_n = (_h1c_data.get("count", 0) if _h1c_avail else 0) + (_wt_data.get("count", 0) if _wt_avail else 0)
        # FB-R3c 2026-07: titulek dle skutečně dostupných dat (často jen váha, bez HbA1c)
        _hw_title = " &amp; ".join(
            (["HbA1c"] if _h1c_avail else []) + (["tělesná hmotnost"] if _wt_avail else [])
        ) or "HbA1c &amp; tělesná hmotnost"
        _hw_section_html = (
            f'<div class="sec"><div class="st">&#129514; {_hw_title} &#8212; vývoj ({_hw_title_n} měření)</div>'
            f'<div class="se">Historický přehled ručně zadaných laboratorních HbA1c a hmotnosti za '
            # ⭐ D6-8 (S5-67): „(cil DM1: &lt;7,0 %, ADA 2025)" bez zdroje v registru pryč.
            f'sledované období. HbA1c je dlouhodobý ukazatel kompenzace; '
            # ⭐ D8-5 (6. 10. 2026, S5-66 / T-22): „Klesajici HbA1c ↓ = zlepseni
            # kompenzace" pryč (hodnocení bez zdroje; při hypoglykémiích neplatí).
            f'BMI je dopocitano z hmotnosti a výšky z profilu pacienta.</div>'
            # ⭐ D8-8 (rozhodnutí 5): cíl HbA1c s citací — dospělí LX5-01,
            # od 65 let L4-21 (`age_group == "senior"`). Bez barvy.
            + (f'<div class="se">{hba1c_cil_veta_d88(_hba1c_senior_d88)}</div>'
               if _h1c_avail and _cile_d88_o15 else '')  # ⭐ O-1.5: pediatrie bez věty
            + f'<div class="mg">'
            + _hw_cards
            + f'</div>'
            + _hw_charts
            + (f'<div style="overflow-x:auto;margin-top:8px"><table class="mt">'
               f'<tr><th>Datum</th><th>Metrika</th><th>Hodnota</th></tr>'
               + _hw_rows
               + f'</table></div>'
               # ⭐ R-1.7 (N-10): každá řada max. 20 nejnovějších ⇒ poznámka, když je víc.
               + oriznuto_r17(20, len(_h1c_readings), 'HbA1c: ')
               + oriznuto_r17(20, len(_wt_readings), 'Hmotnost: ') if _hw_rows else '')
            + f'<div style="margin-top:8px;font-size:10px;color:#888;font-style:italic">'
            # ⭐ D6-8 (S5-67, S5-114): cíl HbA1c (ADA 2025) a „BMI kategorie dle WHO" pryč.
            f'Zdroj: ruční záznamy v aplikaci.</div>'
            f'</div>'
        )
    # ── /M321 ─────────────────────────────────────────────────────

    # ── 2026-07 (FB-R4 + Karta pacienta): GMI vs. laboratorní HbA1c + Labs ──
    # Obě sekce jsou ADITIVNÍ: když data chybí (advanced klíč None), proměnná
    # zůstane "" a sekce se v reportu vůbec neobjeví (žádná chyba, žádný
    # placeholder). České texty níže jsou zdrojové fragmenty i18n katalogu
    # (locales/cs.py REPORT_TEXTS, klíče report.gmi_lab.* / report.labs.*) —
    # cs render se nemění (fast-path), en vzniká náhradou fragmentů.
    _gmi_lab = adv.get("gmi_lab_hba1c") or {}
    _gmi_lab_section_html = ""
    if (_gmi_lab and _gmi_lab.get("lab_hba1c_pct") is not None
            and not _gmi_ma_cislo):
        # ⭐ NOC-REP-05 (3. 10. 2026): GMI pod 10 dní s ≥ 70 % dat se nepočítá
        # ⇒ sekce ukáže jen laboratorní HbA1c a proč srovnání chybí
        # (⛔ GMI číslo, rozdíl ani verdikt shody). DK11: nic nezmizí potiše.
        _gl_lab = _gmi_lab.get("lab_hba1c_pct") or 0
        _gl_date = _gmi_lab.get("lab_date") or "&#8212;"
        _gmi_lab_section_html = (
            f'<div class="sec"><div class="st">&#129514; GMI (odhad z CGM) vs. '
            f'laboratorní HbA1c {_badge_expl}</div>'
            f'<div class="mg">'
            f'<div class="mc blue"><div class="ml">GMI (odhad z CGM)</div>'
            f'<div class="mv">&#8212;</div></div>'
            f'<div class="mc" style="border-left:4px solid #7B1FA2">'
            f'<div class="ml">Laboratorní HbA1c</div>'
            f'<div class="mv" style="color:#7B1FA2">{_cislo_cz_d73(_gl_lab)}%</div>'
            f'<div class="ms">Odběr: {_gl_date}</div></div>'
            f'</div>'
            f'<div style="margin-top:8px;font-size:11px;color:#555">'
            f'Srovnání s laboratorním HbA1c se neukazuje &#8212; GMI se nepočítá '
            f'(méně než 10 dní s &#8805;70&#160;% dat).</div>'
            f'</div>'
        )
    elif _gmi_lab and _gmi_lab.get("lab_hba1c_pct") is not None:
        _gl_gmi = _gmi_lab.get("gmi_pct") or 0
        _gl_mmol = _gmi_lab.get("gmi_mmolmol") or 0
        _gl_lab = _gmi_lab.get("lab_hba1c_pct") or 0
        _gl_delta = _gmi_lab.get("delta_pct") or 0
        _gl_date = _gmi_lab.get("lab_date") or "&#8212;"
        # ⭐ D6-2 a (5. 10. 2026, S5-65): ⛔ verdikt shody a ⛔ barva podle
        # `agreement` (pole v datech zůstává, úklid po 31. 10.) — rozdíl jen
        # číslem v procentních bodech, neutrálně.
        _gl_delta_color = "#6B7280"
        _gl_sign = "+" if _gl_delta >= 0 else ""
        _gl_stale_html = ""
        if _gmi_lab.get("stale"):
            _gl_stale_html = (
                '<div style="margin-top:8px;padding:8px 12px;background:#FFF3E0;'
                'border-left:3px solid #FF9800;border-radius:0 6px 6px 0;'
                'font-size:11px;color:#E65100">&#9888; '
                'Laboratorní odběr je starší než 4 měsíce — porovnání s GMI za '
                'aktuální období je pouze orientační.'
                # ⭐ D8-6 (6. 10. 2026, S5-115): práh `stale` (> 120 dní) beze
                # změny, štítek „pravidlo GlucoBite".
                + prah_gb_d86(f'&gt;&#160;{LAB_STARY_DNI_D86} dní', zjisteni=False)
                + '</div>'
            )
        _gl_conv_html = ""
        if _gmi_lab.get("converted_from_mmolmol"):
            _gl_conv_html = (
                '<div style="margin-top:6px;font-size:10px;color:#888">'
                'Hodnota HbA1c převedena z mmol/mol (IFCC) na % (DCCT).</div>'
            )
        _gmi_lab_section_html = (
            f'<div class="sec"><div class="st">&#129514; GMI (odhad z CGM) vs. '
            f'laboratorní HbA1c {_badge_expl}</div>'
            f'<div class="se">Porovnání GMI (Glucose Management Indicator — odhad HbA1c '
            f'vypočtený z průměrné CGM glykémie za sledované období) s posledním '
            f'laboratorně měřeným HbA1c zadaným v aplikaci. '
            # ⭐ D6-2 a: „do ±0,3 % je běžná shoda; větší rozdíl může odrážet…
            # Ref: Bergenstal 2018" → věta ze zdroje L4-04 + číslovaná citace.
            + _GMI_HBA1C_STUDIE_D62_CS + cit("L4-04") + '</div>'
            f'<div class="mg">'
            f'<div class="mc blue"><div class="ml">GMI (odhad z CGM)</div>'
            f'<div class="mv">{_cislo_cz_d73(_gl_gmi)}%</div>'
            f'<div class="ms">{_gl_mmol:.0f} mmol/mol &middot; za sledované období</div></div>'
            f'<div class="mc" style="border-left:4px solid #7B1FA2">'
            f'<div class="ml">Laboratorní HbA1c</div>'
            f'<div class="mv" style="color:#7B1FA2">{_cislo_cz_d73(_gl_lab)}%</div>'
            f'<div class="ms">Odběr: {_gl_date}</div></div>'
            f'<div class="mc" style="border-left:4px solid {_gl_delta_color}">'
            f'<div class="ml">Rozdíl (GMI &minus; HbA1c)</div>'
            f'<div class="mv" style="color:{_gl_delta_color}">{_gl_sign}{_cislo_cz_d73(_gl_delta)}</div>'
            f'<div class="ms">procentního bodu</div></div>'  # ⭐ D6-2 a: bez verdiktu
            f'</div>'
            f'{_gl_stale_html}{_gl_conv_html}'
            f'<div style="margin-top:8px;font-size:10px;color:#888;font-style:italic">'
            f'Rozdíl GMI vs. HbA1c je běžný jev a sám o sobě nic nediagnostikuje — '
            f'k diskusi s lékařem. Zdroj HbA1c: ručně zadané hodnoty v aplikaci.</div>'
            f'</div>'
        )

    # Labs — poslední naměřené hodnoty per marker (lab_results, Karta pacienta).
    _labs_data = adv.get("labs_latest") or {}
    _labs_markers = _labs_data.get("markers") or []
    _labs_section_html = ""
    if _labs_markers:
        def _lm_fmt(_v, _dec):
            # Známý marker → počet desetinných míst z katalogu; neznámý → :g
            # (přirozený zápis), ale nikdy vědecká notace (1.5e+06 nemá v
            # lékařském dokumentu co dělat) → fallback na celé číslo.
            if isinstance(_dec, int):
                return f'{_v:.{_dec}f}'
            _t = f'{_v:g}'
            return f'{_v:.0f}' if ('e' in _t or 'E' in _t) else _t

        _labs_rows_html = ""
        for _lm in _labs_markers:
            _lm_dec = _lm.get("decimals")
            _lm_val = _lm.get("value") or 0
            _lm_val_txt = _lm_fmt(_lm_val, _lm_dec)
            _lm_unit = _esc(_lm.get("unit") or "")
            _lm_join = "&nbsp;" if _lm_unit else ""
            _lm_flag = _lm.get("flag")
            # ⭐ D7-6 (S5-69, T-04): červeně + šipka směru JEN mimo rozmezí,
            # které přišlo s výsledkem (konvence lab výsledkových listů).
            # Výchozí rozmezí aplikace (`ref_source` "catalog") ⇒ bez barvy
            # a šipky + poznámka u rozmezí (dřív obarveno stejně jako lab).
            _lm_src = _lm.get("ref_source")
            _lm_val_cell = lab_hodnota_bunka_d76(
                _lm_val_txt, _lm_join, _lm_unit, _lm_flag, _lm_src)
            _lm_lo = _lm.get("ref_low")
            _lm_hi = _lm.get("ref_high")
            if _lm_lo is not None and _lm_hi is not None:
                _lm_ref_txt = f'{_lm_fmt(_lm_lo, _lm_dec)}&#8211;{_lm_fmt(_lm_hi, _lm_dec)}'
            elif _lm_hi is not None:
                _lm_ref_txt = f'&lt;&nbsp;{_lm_fmt(_lm_hi, _lm_dec)}'
            elif _lm_lo is not None:
                _lm_ref_txt = f'&gt;&nbsp;{_lm_fmt(_lm_lo, _lm_dec)}'
            else:
                _lm_ref_txt = '&#8212;'
            if _lm_src == "catalog":
                _lm_ref_txt += ('<br><span style="font-size:9px;color:#888">'
                                'výchozí rozmezí aplikace &#8212; laboratoř rozmezí neuvedla</span>')
            _labs_rows_html += (
                f'<tr><td>{_esc(_lm.get("label") or _lm.get("code") or "")}</td>'
                f'<td>{_lm_val_cell}</td>'
                f'<td style="color:#666">{_lm_ref_txt}</td>'
                f'<td style="font-size:11px">{_lm.get("date") or ""}</td></tr>'
            )
        _labs_section_html = (
            f'<div class="sec"><div class="st">&#128300; Laboratorní výsledky — '
            f'poslední hodnoty</div>'
            f'<div class="se">Poslední naměřená hodnota každého sledovaného laboratorního '
            f'markeru, jak byla zadána v aplikaci (Karta pacienta). Zvýrazněny jsou jen hodnoty '
            f'mimo rozmezí, které uvedla laboratoř. Referenční rozmezí se mohou lišit podle laboratoře.</div>'
            f'<table><thead><tr><th>Marker</th><th>Poslední hodnota</th>'
            f'<th>Referenční rozmezí</th><th>Datum odběru</th></tr></thead>'
            f'<tbody>{_labs_rows_html}</tbody></table>'
            f'<div style="margin-top:8px;font-size:10px;color:#888;font-style:italic">'
            f'&#8593; nad referenčním rozmezím &nbsp;&middot;&nbsp; '
            f'&#8595; pod referenčním rozmezím. '
            f'Zdroj: ručně zadané laboratorní hodnoty v aplikaci; u hodnot bez rozmezí '
            f'od laboratoře je ve sloupci výchozí rozmezí aplikace, bez zvýraznění.</div>'
            f'</div>'
        )
    # ── /FB-R4 + Labs ─────────────────────────────────────────────

    # ── M297: Data sources summary table + helpers ────────────────
    _dsu_icons = {
        "cgm": "&#128225;", "insulin": "&#128137;", "meals": "&#127860;",
        "sleep": "&#128564;", "heart_rate": "&#10084;&#65039;", "stress": "&#128560;",
        "body_battery": "&#128267;", "steps": "&#128095;",
        "oura_hrv": "&#128156;", "oura_temperature": "&#127777;&#65039;", "oura_spo2": "&#129723;",
        "blood_pressure": "&#129657;",
    }
    _dsu_labels = {
        "cgm": "CGM", "insulin": "Inzulin", "meals": "Jídla",
        "sleep": "Spánek", "heart_rate": "Tepová frekv.", "stress": "Stres",
        "body_battery": "Body Battery", "steps": "Kroky",
        "oura_hrv": "HRV", "oura_temperature": "Teplota", "oura_spo2": "SpO2",
        "blood_pressure": "Krevní tlak",
    }

    def _dsu_dot_color(entry: dict) -> str:
        # ⭐ 2026-09-09: `available is False` = ⛔ zdroj má, data chybí → ORANŽOVÁ
        # („chybí"), ne červená („porucha sběru"). ⚪ `None` se sem nedostane —
        # řádek se vynechá dřív.
        if not entry.get("available"):
            return "#FF9800"
        d = entry.get("days", 0)
        return "#4CAF50" if d >= 5 else "#FF9800"

    # ── ⭐ 2026-09-09: SEKCE „ZDROJE DAT" NA ZAČÁTKU REPORTU — PŘEPRACOVÁNÍ ──
    # Zadání majitele: „Ať se do reportu propisují jen věci, které daný uživatel
    # reálně má nebo nemá, a na začátku reportu se to zmíní." Sekce už existovala
    # (M297 tabulka), ale svítila červeně „Není k dispozici" u zdrojů, které
    # pacient nikdy neměl. Teď:
    #   1. věta pro lékařku: co pacient používá / nepoužívá (z registru),
    #   2. per wearable: ✅ používá (N dní) · ⚪ nepoužívá · ⛔ připojeno bez dat (+ rada),
    #   3. „Co v reportu proto není" — z registru, ⛔ ne z natvrdo psaného seznamu,
    #   4. tabulka řádků: ⚪ řádky (available None) se VYNECHAJÍ; ⛔ řádky oranžově.
    _dsu_table_html = ""
    if _dsu:
        _dsu_cells = ""
        for _dk in ["cgm", "insulin", "meals", "sleep", "heart_rate", "steps",
                     "stress", "body_battery", "oura_hrv", "oura_temperature", "oura_spo2", "blood_pressure"]:
            _de = _dsu.get(_dk)
            if not _de:
                continue
            if _de.get("available") is None:
                # ⚪ pacient žádný zdroj téhle metriky nepoužívá → mlčet.
                continue
            _dc = _dsu_dot_color(_de)
            _icon = _dsu_icons.get(_dk, "")
            _label = _dsu_labels.get(_dk, _dk)
            _unit = _de.get("unit", "d")
            if _de.get("available"):
                # ⭐ R2-b (7. 10. 2026, KONTROLA-ZAPIS-1.37.7 oddíl 3): noci
                # s mezerou a skloňováním („(14 nocí)", EN „(14 nights)"), dřív
                # „(14noci)" v CZ i EN. Jednotky „d" a „x" beze změny (inv03).
                _src_txt = (f'{_de["source_label"]} ({_de["days"]}{_noci_r2b(_de["days"])}'
                            if _unit == "noci" else
                            f'{_de["source_label"]} ({_de["days"]}{_unit})')
            else:
                _src_txt = '<span style="color:#E65100">data chybí</span>'
            _dsu_cells += (
                f'<div style="display:flex;align-items:center;gap:6px;font-size:11px;color:#555;padding:3px 0">'
                f'<span style="width:8px;height:8px;border-radius:50%;background:{_dc};flex-shrink:0"></span>'
                f'<span>{_icon} {_label}</span>'
                f'<span style="margin-left:auto;color:#888;text-align:right">{_src_txt}</span></div>'
            )

        # Wearables pacienta — z registru (přehled). Bez přehledu se blok nekreslí
        # a zůstává jen tabulka (staré chování).
        _wsrc_rows = ""
        _wsrc_absent_html = ""
        _wsrc_summary_html = ""
        _wdq_html = ""
        if _wsrc:
            _wsrc_summary_html = (
                f'<div style="font-size:12px;color:#333;margin-bottom:8px;line-height:1.5">{_wsrc.get("summary", "")}</div>'
            )
            # ⭐⭐ Kvalita dat per zdroj — individuální 100 % = nejlepší den
            # pacienta (zadání majitele). Zdroj, který nemá, řádek nemá.
            _wdq_src = {q["key"]: q for q in (adv.get("wearable_data_quality") or {}).get("sources", [])}
            for _s in _wsrc.get("sources", []):
                _st = _s.get("state")
                _q = _wdq_src.get(_s.get("key"))
                if _st == "used":
                    # ⭐ R-1.9 (N-2 / DO-2): zobrazený počet jen za uzavřené dny období
                    # (`days_closed_r19` z export_report; starší data ⇒ `days`).
                    _ico, _col, _txt = "&#9989;", "#2E7D32", f'používá &#8212; {_s.get("days_closed_r19", _s.get("days", 0))} dní s daty'
                    if _q and _q.get("quality_pct") is not None:
                        _qp = float(_q["quality_pct"])
                        _qc = "#2E7D32" if _qp >= 80 else "#E65100" if _qp >= 50 else "#C62828"
                        _txt += (f' &middot; kvalita dat <b style="color:{_qc}">{_qp:.0f}&nbsp;%</b>'
                                 f' <span style="color:#888">(100&nbsp;% = jeho nejlepší den'
                                 # ⭐ R-1.7 (N-5): „2 vzorků tepu" → „2 vzorky tepu" (`objem_dne_r17`)
                                 + (f' {_q["best_day"][8:10]}.{_q["best_day"][5:7]}., {objem_dne_r17(_q["best_day_volume"], _q.get("volume_unit", ""))}'
                                    if _q.get("best_day") else '')
                                 + ')</span>')
                elif _st == "connected_no_data":
                    _ico, _col = "&#9888;&#65039;", "#E65100"
                    _txt = f'připojeno, ale <b>{_wsr_abs_no_data}</b> &middot; kvalita dat <b>0&nbsp;%</b>'
                elif _s.get("excluded_by_patient") is True:
                    # ⭐ 2026-09-09: pacient zdroj z TÉHLE zprávy vynechal — ⛔ nesmí
                    # tu stát „nesbírá" (data má); věta v `summary` výš říká totéž.
                    _ico, _col = "&#9898;", "#9E9E9E"
                    _txt = (f'<b>na přání pacienta vynecháno z této zprávy</b> '
                            f'&#8212; {_s.get("days", 0)} dní s daty v období')
                else:
                    _ico, _col, _txt = "&#9898;", "#9E9E9E", "nepoužívá &#8212; tato data pacient nesbírá"
                _hint = _s.get("reconnect_hint") or ""
                _wsrc_rows += (
                    f'<div style="font-size:11px;color:{_col};padding:2px 0">{_ico} <b>{_s.get("device_noun", _s.get("label", ""))}</b> &#8212; {_txt}'
                    + (f'<div style="font-size:10px;color:#795548;margin:2px 0 0 18px">{_hint}</div>' if _hint else '')
                    + '</div>'
                )
            _absent = _wsrc.get("absent_items") or []
            if _absent:
                _wsrc_absent_html = (
                    f'<div style="font-size:10px;color:#757575;margin-top:6px;line-height:1.5">'
                    f'<b>Co v reportu proto není:</b> {", ".join(_absent)}. '
                    f'Nejde o výpadek sběru &#8212; tyto údaje se u pacienta neměří.</div>'
                )
            _wdq_all = adv.get("wearable_data_quality") or {}
            if _wdq_all.get("overall_pct") is not None:
                _wq = float(_wdq_all["overall_pct"])
                _wqc = "#2E7D32" if _wq >= 80 else "#E65100" if _wq >= 50 else "#C62828"
                _wdq_html = (
                    f'<div style="margin:8px 0 4px;padding:8px 10px;background:#fff;border:1px solid #E1BEE7;border-radius:6px;font-size:11px;color:#333;line-height:1.5">'
                    f'&#128202; <b>Kvalita dat z nositelné elektroniky: <span style="color:{_wqc}">{_wq:.0f}&nbsp;%</span></b> '
                    f'(průměr přes {" + ".join(_wdq_all.get("basis") or [])}). '
                    f'<span style="color:#616161">{_wdq_all.get("disclaimer", "")}</span> '
                    f'<span style="color:#616161">Nižší číslo znamená, že zařízení bylo část dní sundané nebo mimo dosah '
                    f'&#8212; ne že by pacient byl na tom hůř.</span></div>'
                )
        _dsu_table_html = (
            f'<div style="background:#f8f9fc;border-radius:8px;padding:12px 16px;margin:16px 0 8px;border-left:4px solid #7B1FA2">'
            f'<div style="font-size:11px;font-weight:600;color:#7B1FA2;margin-bottom:8px;text-transform:uppercase;letter-spacing:.5px">&#128202; Zdroje dat v tomto reportu</div>'
            + _wsrc_summary_html
            + (f'<div style="display:grid;grid-template-columns:repeat(2,1fr);gap:2px 24px;margin-bottom:8px">{_wsrc_rows}</div>' if _wsrc_rows else '')
            + _wdq_html
            + f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:4px 24px">{_dsu_cells}</div>'
            + _wsrc_absent_html
            + f'</div>'
        )

    # ── /M297 table ────────────────────────────────────────────────

    # ── D4 (2026-08): Porovnani dvou CGM zdroju, ktere bezely SOUCASNE ──────
    # Cely vypocet zije v services/cgm_source_comparison.py; tady se jen
    # vykresluje. Kdyz nebezely dva senzory naraz, `available` je False a sekce
    # se vubec neobjevi (zadny prazdny box). Prah "rozpor" NEVZNIKA tady — vozi
    # se v datech z cgm_source_priority (1,7 mmol/L / 15 % z nizsi hodnoty).
    _cgm_cmp = adv.get("cgm_source_comparison") or {}
    _cgm_compare_html = ""
    if _cgm_cmp.get("available") and _cgm_cmp.get("pairs"):
        def _cmp_num(value) -> str:
            """Tisice oddelene mezerou. POZOR: formatuj JEN cislo, nikdy cely
            kus HTML — carky jsou i v CSS (napr. `repeat(4,1fr)`).
            ⭐ R-1.8 (7. 10. 2026, DO-3): přes `_tisice_r18` — CZ mezera
            beze změny, EN čárka (dřív mezera i v angličtině)."""
            return _tisice_r18(int(value))

        _cmp_src_rows = ""
        for _s in (_cgm_cmp.get("sources") or []):
            _s_rate = (f'~{_s["readings_per_day"]:.0f}/den'
                       if _s.get("readings_per_day") else "&#8212;")
            _cmp_src_rows += (
                f'<div style="display:flex;gap:8px;font-size:11px;padding:3px 0;'
                f'border-bottom:1px solid #eef">'
                f'<span style="font-weight:600;min-width:150px">'
                f'{html.escape(str(_s.get("label", "")))}</span>'
                f'<span style="color:#555">{_cmp_num(_s.get("readings", 0))} měření</span>'
                f'<span style="margin-left:auto;color:#888">{_s_rate}</span></div>'
            )
        _cmp_pair_blocks = ""
        for _p in _cgm_cmp["pairs"]:
            _pa = html.escape(str(_p["a"]["label"]))
            _pb = html.escape(str(_p["b"]["label"]))
            _bias = _p["mean_diff"]
            _bias_dir = (f"{_pa} čte výš" if _bias > 0
                         else f"{_pb} čte výš" if _bias < 0 else "bez posunu")
            # ⭐ D7-6 (S5-119): dřív ≥ 10 % červeně / ≥ 2 % oranžově / jinak
            # zeleně („jen vizualni", čtenář to ale neviděl) ⇒ neutrálně.
            _disc_col = NEUTRALNI_RAMECEK_D73
            _rel = (f'{_cislo_cz_d73(_p["rel_diff_pct"])} %'
                    if _p.get("rel_diff_pct") is not None else "&#8212;")
            _cmp_pair_blocks += (
                f'<div style="margin-top:10px">'
                f'<div style="font-size:11px;font-weight:600;color:#333;margin-bottom:6px">'
                f'{_pa} vs. {_pb} &#8212; {_cmp_num(_p["n_pairs"])} porovnaných okamžiku '
                f'({_p["analyzed_hours"]:.0f} h souběhu)</div>'
                f'<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px">'
                f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:6px;'
                f'padding:8px;text-align:center">'
                f'<div style="font-size:18px;font-weight:700;color:#333">{_cislo_cz_znam_be4(_bias, 2)}</div>'
                f'<div style="font-size:9px;color:#666">průměrný rozdíl mmol/L'
                f'<br>({_bias_dir})</div></div>'
                f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:6px;'
                f'padding:8px;text-align:center">'
                f'<div style="font-size:18px;font-weight:700;color:#333">&#177;{_cislo_cz_d73(_p["sd_diff"], 2)}</div>'
                f'<div style="font-size:9px;color:#666">SD rozdílu (rozptyl)</div></div>'
                f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:6px;'
                f'padding:8px;text-align:center">'
                f'<div style="font-size:18px;font-weight:700;color:#333">{_cislo_cz_d73(_p["median_abs_diff"], 2)}</div>'
                f'<div style="font-size:9px;color:#666">medián |rozdílu|'
                f'<br>(90. perc. {_cislo_cz_d73(_p["p90_abs_diff"], 2)})</div></div>'
                f'<div style="background:#fff;border:1px solid {_disc_col}55;border-radius:6px;'
                f'padding:8px;text-align:center">'
                f'<div style="font-size:18px;font-weight:700;color:{_disc_col}">'
                f'{_cislo_cz_d73(_p["discordant_pct"])} %</div>'
                f'<div style="font-size:9px;color:#666">rozpor &#8805; '
                f'{_cislo_cz_d73(_p["threshold_floor_mmol"])} mmol/L<br>({_p["discordant"]}&#215;)</div></div>'
                f'</div>'
                f'<div style="font-size:10px;color:#777;margin-top:6px;line-height:1.5">'
                f'Neshoda v hypoglykemii (jeden zdroj pod 3,9 mmol/L, druhý ne): '
                f'<b>{_p["hypo_disagreement"]}&#215;</b> ({_cislo_cz_d73(_p["hypo_disagreement_pct"])} %). '
                f'Průměrný relativní rozdíl mezi senzory: {_rel} (NENÍ to MARD &#8212; ta se '
                f'měří proti laboratorní referenci, ne proti druhému senzoru).'
                f'</div></div>'
            )
        _cmp_first = _cgm_cmp["pairs"][0]
        _cmp_win_min = _cmp_first["pair_window_s"] / 60.0
        _cmp_capped = (
            f' Analyzovano posledních {_cgm_cmp["window_capped_days"]} dní souběhu.'
            if _cgm_cmp.get("window_capped_days") else ''
        )
        _cgm_compare_html = (
            f'<div class="sec"><div class="st">&#128260; Porovnání dvou CGM senzorů</div>'
            f'<div class="se">V tomto období běžely dva senzory současně. Čísla níže '
            f'popisují, jak moc se navzájem liší &#8212; <b>neurčují, který má pravdu</b> '
            f'(k tomu je potřeba laboratorní reference).</div>'
            f'<div style="background:#f8f9fc;border-radius:8px;padding:12px 16px;margin:12px 0;'
            f'border-left:4px solid #00838F">'
            f'<div style="font-size:11px;font-weight:600;color:#00838F;margin-bottom:8px;'
            f'text-transform:uppercase;letter-spacing:.5px">Pokrytí podle zdroje</div>'
            f'{_cmp_src_rows}{_cmp_pair_blocks}</div>'
            f'<div style="font-size:10px;color:#888;font-style:italic;line-height:1.6">'
            f'<b>Jak se to počítá:</b> dvojice se párují metodou nejbližšího souseda v okně '
            f'&#177;{_cislo_cz_d73(_cmp_win_min)} min, kotvou je řidší zdroj, takže se žádné měření '
            f'nepoužije víckrát (medián časového rozdílu dvojice: '
            f'{_cmp_first["median_pair_gap_s"]} s). Za &#8222;rozpor&#8220; se považuje rozdíl '
            f'nad max({_cislo_cz_d73(_cmp_first["threshold_floor_mmol"])} mmol/L; '
            f'{_cmp_first["threshold_relative_pct"]:.0f} % z nižší hodnoty) &#8212; stejná '
            # ⭐ D8-5 (6. 10. 2026, S5-77): „Rozdil 0,5–1,5 mmol/L mezi dvema CGM je
            # bezny provoz, ne porucha" pryč (uklidňující výklad bez zdroje).
            f'definice, jakou používá aplikace pro upozornění v reálném čase. Počítáno jen '
            f'ze senzorových hodnot, které prošly kontrolou kvality (stejný filtr jako '
            f'zbytek reportu).{_cmp_capped}'
            f'</div></div>'
        )

    # M150o: Pre-extract Activity × CGM data
    activity_cgm = adv.get("activity_cgm") or {}
    act_pairs_json = json.dumps(activity_cgm.get("pairs", []))
    act_avail = activity_cgm.get("available", False)
    act_r = activity_cgm.get("r")
    act_n = activity_cgm.get("n", 0)
    act_interp = activity_cgm.get("interpretation", "")
    # ⭐ R-1.4 (6. 10. 2026, DO-5): kroky × glykémie stejným pravidlem 95%
    # intervalu (dřív „Bez vyznamne korelace" / směr podle |r| > 0,3).
    # Věty o směru = fragmenty report.p3b.more_steps_*.
    _r14_kroky_k = korelace_z_r_n_r14(act_r, act_n)
    _r14_kroky_html = (korelace_veta_r14(
        _r14_kroky_k, jednotka="dní s daty",
        veta_nizsi="Ve dnech s více kroky bývá glykemie ve vašich datech nižší (souvislost, ne příčina)",
        veta_vyssi="Ve dnech s více kroky bývá glykemie ve vašich datech vyšší (souvislost, ne příčina)")
        if _r14_kroky_k else f'<strong>{act_interp}</strong>')
    act_avg_steps = activity_cgm.get("avg_steps", 0)

    # M190: Data quality dashboard pre-compute
    _period_days_safe = max(1, data.period_days)
    _dq_cgm_pct = round(eng_cgm, 1)
    # ⭐ R07 (V3-B): odznak „dny se zaznamenanou dávkou z pera" (dřív „NFC %").
    if _eng_days_pen is not None:
        _dq_nfc_pct = round(_eng_days_pen / _period_days_safe * 100, 1)
    else:
        _dq_nfc_pct = round((data.period_days - eng_zero_nfc) / _period_days_safe * 100, 1)
    _dq_meals_pct = round((data.period_days - eng_zero_meals) / _period_days_safe * 100, 1)
    # M235/M251: Meal data quality — 4-level system (critical/low/acceptable/good)
    _meal_quality_adv = adv.get("meal_quality", {})
    _meal_quality_low = _meal_quality_adv.get("meal_quality_low", _dq_meals_pct < 60.0)
    _meal_quality_level = _meal_quality_adv.get("quality_level",
        "critical" if _dq_meals_pct < 50 else
        "low" if _dq_meals_pct < 60 else
        "acceptable" if _dq_meals_pct < 80 else
        "good"
    )
    # M196: Sleep from health_connect_daily.
    # ⭐ 18. 9. 2026: kroky UŽ NEJSOU z `garmin_realtime_readings` — jdou přes
    # `wearable_source_priority.resolve_daily` (Garmin → Health Connect),
    # stejně jako korelace kroky × glykémie. Do té opravy měl report DVĚ různé
    # definice „dne s kroky" a odznak pokrytí uměl ukázat 0 % vedle grafu
    # s třiceti body. ⚠️ Číslo je proto nově VYŠŠÍ — je to oprava, ⛔ ne chyba.
    _dq_steps_days = adv.get("dq_steps_days", act_n)  # fallback to act_n for backwards compat
    _dq_sleep_nights = adv.get("dq_sleep_nights", sleep_n_val)  # fallback to sleep_n_val
    _dq_steps_pct = round(_dq_steps_days / _period_days_safe * 100, 1)
    _dq_sleep_pct = round(_dq_sleep_nights / _period_days_safe * 100, 1)
    # M194: HR and Stress coverage badges
    _dq_hr_pct = adv.get("dq_hr_days_pct", 0)
    _dq_stress_pct = adv.get("dq_stress_days_pct", 0)

    def _dq_badge(label: str, pct: float) -> str:
        if pct >= 80:
            color, bg, icon = "#28a745", "#d4edda", "&#9989;"
        elif pct >= 50:
            color, bg, icon = "#856404", "#fff3cd", "&#9888;"
        else:
            color, bg, icon = "#dc3545", "#f8d7da", "&#10060;"
        return (f'<div style="display:inline-flex;align-items:center;gap:4px;padding:4px 10px;'
                f'background:{bg};border-radius:20px;font-size:11px;font-weight:600;color:{color}">'
                f'{icon} {label} {pct:.0f}%</div>')

    # ⭐ 2026-09-09: odznak pro metriku z wearables se kreslí JEN pacientovi,
    # který má aspoň jeden zdroj té metriky (dle registru priorit) — jinak
    # svítilo „❌ Kroky 0 % / Spanek 0 % / HR 0 % / Stres 0 %" komukoli bez
    # náramku a lékařka to četla jako nedodržený sběr. Zdroje metriky se berou
    # z registru, ⛔ ne ze seznamu tady.
    def _metric_has_source(metric: str) -> bool:
        if not _wsrc:
            return True  # bez přehledu = staré chování
        from services import wearable_source_registry as _wsr_h
        return bool(_wsr_h.metric_has_source(metric, _wsrc))

    _dq_show_steps = _metric_has_source("steps")
    _dq_show_sleep = _metric_has_source("sleep_duration")
    # HR odznak měří HC tep (health_connect_hr_readings) → zdroj = Health Connect.
    _dq_show_hr = _has_wear("health_connect")
    _dq_show_stress = _metric_has_source("stress")
    _dq_badges_html = (
        _dq_badge("CGM", _dq_cgm_pct) + " " +
        _dq_badge("Dny s dávkou z pera", _dq_nfc_pct) + " " +
        _dq_badge("Jídla", _dq_meals_pct)
        + ((" " + _dq_badge("Kroky", _dq_steps_pct)) if _dq_show_steps else "")
        + ((" " + _dq_badge(f"Spánek ({data.period_days}\u00a0uzav.\u00a0dní)", _dq_sleep_pct)) if _dq_show_sleep else "")
        + ((" " + _dq_badge("HR", _dq_hr_pct)) if _dq_show_hr else "")
        + ((" " + _dq_badge("Stres", _dq_stress_pct)) if _dq_show_stress else "")
    )
    if _wsrc and not (_dq_show_steps or _dq_show_sleep or _dq_show_hr or _dq_show_stress):
        _dq_badges_html += (
            ' <div style="display:inline-flex;align-items:center;gap:4px;padding:4px 10px;'
            'background:#f5f5f5;border-radius:20px;font-size:11px;font-weight:600;color:#9E9E9E">'
            '&#9898; Nositelná elektronika: nepoužívá (kroky, spánek, tep a stres se nehodnotí)</div>'
        )
    # M215: yesterday sleep missing
    _dq_yesterday_sleep_missing = adv.get("dq_yesterday_sleep_missing", False)
    _dq_warn = ""
    _dq_steps_low = _dq_show_steps and _dq_steps_pct < 50
    _dq_hr_low = _dq_show_hr and _dq_hr_pct < 50
    if _dq_meals_pct < 80 or _dq_steps_low or _dq_hr_low:
        _dq_warn_parts = []
        if _dq_meals_pct < 80:
            _dq_warn_parts.append(f"jídel ({_dq_meals_pct:.0f}%)")
        if _dq_steps_low:
            _dq_warn_parts.append(f"aktivity ({_dq_steps_pct:.0f}%)")
        if _dq_hr_low:
            _dq_warn_parts.append(f"HR dat ({_dq_hr_pct:.0f}%) — omezuje detekci fyzické zátěže")
        _dq_warn = (f'<div style="color:#856404;font-size:11px;margin-top:8px">'
                    f'&#9888; Neúplná data {" a ".join(_dq_warn_parts)} snižují přesnost root cause analýzy a MIDI metrik.'
                    f'</div>')
    if _dq_yesterday_sleep_missing and _dq_show_sleep:
        # ⭐ Rada podle toho, co pacient MÁ (Garmin → Garmin Connect; jinak obecně).
        _dq_sleep_hint = (
            "synchronizujte Garmin hodinky přes Garmin Connect." if _has_wear("garmin")
            else "synchronizujte zařízení, které spánek měří (prsten / telefon)."
        )
        _dq_warn += ('<div style="color:#6a1b9a;font-size:11px;margin-top:6px;padding:4px 8px;'
                     'background:#f3e5f5;border-left:3px solid #7b1fa2;border-radius:0 4px 4px 0">'
                     f'&#9201; <b>Spánek za včerejší noc: data nedostupná</b> — {_dq_sleep_hint}'
                     '</div>')
    # ⭐⭐ 2026-09-09: kvalita dat z wearables — INDIVIDUÁLNÍ 100 % (nejlepší
    # den pacienta v období, per zdroj, který má). Odznaky výš měří „dny
    # s daty" per metrika; tohle měří „kolik z JEHO normálu dorazilo" — a
    # disclaimer je u čísla, ne pod čarou (zadání majitele).
    _wdq_box = adv.get("wearable_data_quality") or {}
    if _wdq_box.get("overall_pct") is not None:
        _wdq_pct = float(_wdq_box["overall_pct"])
        _wdq_col = "#2E7D32" if _wdq_pct >= 80 else "#E65100" if _wdq_pct >= 50 else "#C62828"
        _wdq_parts = "; ".join(
            f'{q["device_noun"]} {float(q["quality_pct"]):.0f}&nbsp;%'
            # ⭐ R-1.7 (N-5): „2 vzorků tepu" → „2 vzorky tepu" (`objem_dne_r17`)
            + (f' (nejlepší den {objem_dne_r17(q["best_day_volume"], q.get("volume_unit", ""))})' if q.get("best_day") else '')
            for q in _wdq_box.get("sources", []))
        _dq_warn += (
            f'<div style="font-size:11px;margin-top:8px;padding:6px 8px;background:#fff;border-left:3px solid {_wdq_col};border-radius:0 4px 4px 0;color:#333">'
            f'&#128202; <b>Kvalita dat z nositelné elektroniky: <span style="color:{_wdq_col}">{_wdq_pct:.0f}&nbsp;%</span></b> &#8212; {_wdq_parts}. '
            f'<span style="color:#616161">{_wdq_box.get("disclaimer", "")}</span></div>'
        )

    # M190: Hypo risk blocks
    _hrb = adv.get("hypo_risk_blocks", [])
    _trb = adv.get("tar_risk_blocks", [])   # M228: TAR semafory
    # ⛔⭐ „nodata" = ŠEDÝ semafor (2026-08-27). Blok bez dostatku CGM dat
    # nesmí svítit zeleně; zelená a fajfka jsou v tomhle reportu vyhrazené
    # POTVRZENÝM nálezům. ⭐ B20.7: „málo dat" = čas se senzorem < 70 % času
    # bloku za období (`export_report.SEMAFOR_MIN_POKRYTI_PCT`).
    # ⭐ B20.7: jen dva stavy + šedá (žádný mezistupeň „medium"); klíč
    # „medium" zůstává jen jako obrana pro starý payload.
    _hrb_risk_cfg = {
        "low": ("&#128994;", "#d4edda", "#28a745"),
        "medium": ("&#128993;", "#fff3cd", "#856404"),
        "high": ("&#128308;", "#f8d7da", "#dc3545"),
        "nodata": ("&#9898;", "#f5f5f5", "#9E9E9E"),
    }

    # M228: TAR risk config (same icons, different bg shades — orange/amber for hyper)
    _trb_risk_cfg = {
        "low":    ("&#128994;", "#d4edda", "#28a745"),   # green
        "medium": ("&#128993;", "#fff3cd", "#856404"),   # amber (jen starý payload)
        "high":   ("&#128308;", "#f8d7da", "#dc3545"),   # red
        "nodata": ("&#9898;", "#f5f5f5", "#9E9E9E"),     # sedy = nehodnoceno
    }
    # Kolik čtení blok potřeboval (starý payload bez pokrytí) a jednotná
    # tabulka prahů B20.7. ⚠️ Import je LAZY — `export_report` importuje zpět
    # tenhle modul (viz poznámka u `_report_zone`), na úrovni modulu cyklus.
    try:
        from routers.export_report import (
            RISK_BLOCK_MIN_READINGS as _risk_block_min_n,
            SEMAFOR_MIN_POKRYTI_PCT as _b207_min_pokryti,
            hyper_semafor_b207 as _hyper_sem_b207,
            hypo_semafor_b207 as _hypo_sem_b207,
        )
    except Exception:  # pragma: no cover — obrana, report nesmí spadnout
        _risk_block_min_n, _b207_min_pokryti = 12, 70.0
        _hypo_sem_b207 = _hyper_sem_b207 = None

    def _blk_nodata_html(blk: dict, what: str) -> str:
        """Šedý řádek místo textu, když blok nemá dost dat (⭐ B20.7: důvod)."""
        n = int(blk.get("n", 0) or 0)
        _duvod = blk.get("duvod_nodata")
        _p = blk.get("pokryti_pct")
        if _duvod == "pokryti" and _p is not None:
            _proc = (f'&#8212; <b>Nelze hodnotit</b> (málo dat) &#8212; senzor pokryl jen '
                     f'{float(_p):.0f} % času bloku za období (potřeba &#8805; '
                     f'{_b207_min_pokryti:.0f} %). ')
        elif _duvod == "chybi_udaj":
            _proc = ('&#8212; <b>Nelze hodnotit</b> &#8212; chybí údaj pod 3,0 / nad 13,9 '
                     '(data ze starší verze reportu). ')
        else:
            _proc = (f'&#8212; <b>Nelze hodnotit</b> — v tomto bloku '
                     f'{"je" if n == 1 else "jsou"} jen {n} '
                     f'CGM {"čtení" if n == 1 else "měření"} '
                     f'(potřeba &#8805;{_risk_block_min_n}). ')
        return ('<div style="margin-top:8px;padding:8px 12px;background:#FAFAFA;'
                'border-left:3px solid #BDBDBD;border-radius:0 6px 6px 0;'
                'font-size:11px;color:#616161;line-height:1.6">'
                + _proc +
                f'&#8222;{what} 0 %&#8220; by tu znamenalo, že se neměřilo — '
                'ne že bylo vše v pořádku.</div>')

    # ⭐ B18.1 (2. 10. 2026, M-102): semafory bloků dne se hodnotí proti
    # MEZINÁRODNÍMU > 10,0 (`tar_std_pct`), ⛔ ne proti horní mezi pacienta
    # (`tar1_pct`). Starší data bez pole: při horní mezi 10,0 je to totéž
    # číslo; jinak `None` ⇒ „—" (DK11, ne 0).
    def _blk_tar_std(_blk: dict):
        _v = _blk.get("tar_std_pct")
        if _v is not None:
            return float(_v)
        if abs(float(_blk.get("tir_high", 10.0) or 10.0) - STD_TIR_HIGH) < 0.05:
            return float(_blk.get("tar1_pct", 0) or 0)
        return None

    # ⭐ B20.7 (3. 10. 2026, M-133): starý payload (cache, bez `porusene`) ⇒
    # přehodnotit STEJNOU tabulkou prahů — semafor a text nikdy podle dvou
    # pravidel. Chybějící údaj (pod 3,0 / nad 13,9) ⇒ zelenou nejde potvrdit.
    def _b207_hypo_norm(_b: dict) -> dict:
        if "porusene" in _b or _hypo_sem_b207 is None:
            return _b
        return dict(_b, **_hypo_sem_b207(_b.get("tbr_pct"), _b.get("tbr2_pct"),
                                         _b.get("pokryti_pct"),
                                         senior=bool(_b.get("senior")), n=_b.get("n")))

    def _b207_hyper_norm(_b: dict) -> dict:
        if "porusene" in _b or _hyper_sem_b207 is None:
            return _b
        return dict(_b, **_hyper_sem_b207(_blk_tar_std(_b), _b.get("tar2_pct"),
                                          _b.get("pokryti_pct"), n=_b.get("n")))

    _hrb = [_b207_hypo_norm(_b) for _b in _hrb if isinstance(_b, dict)]
    _trb = [_b207_hyper_norm(_b) for _b in _trb if isinstance(_b, dict)]

    _B207_NAZEV = {"pod_3_0": "pod 3,0", "pod_3_9": "pod 3,9",
                   "nad_13_9": "nad 13,9", "nad_10_0": "nad 10,0"}

    def _b207_cast(_m: str, _h, _cil, _senior: bool = False) -> str:
        """„pod 3,9: 6.0 % (cil < 4 %)" — číslo + cíl z JEDNÉ tabulky B20.7."""
        _s65 = " (65+)" if _senior and _m == "pod_3_9" else ""
        return f'{_B207_NAZEV[_m]}: {_cislo_cz_d73(float(_h))} % (cíl &lt; {float(_cil):g} %{_s65})'

    def _b207_div(_barva: str, _obsah: str) -> str:
        _cfg = {"red": ("#FFEBEE", "#C62828", "#B71C1C"),
                "green": ("#E8F5E9", "#28a745", "#1B5E20")}[_barva]
        return (f'<div style="margin-top:8px;padding:8px 12px;background:{_cfg[0]};'
                f'border-left:3px solid {_cfg[1]};border-radius:0 6px 6px 0;'
                f'font-size:11px;color:{_cfg[2]};line-height:1.6">' + _obsah + '</div>')

    # ⭐ B20.7: nápověda = jedna tabulka prahů + ⚖️ praxe, ne konsenzus
    # (konsenzus [L4-01] dává cíle pro CELÝ den).
    _b207_senior = any(_b.get("senior") for _b in _hrb)
    _b207_legenda_spolecna = (
        'Šedá = málo dat (senzor pokryl &lt; 70 % času bloku za období). '
        'Procenta jsou z času (vážené), ne z počtu čtení. '
        f'Konsenzus dává tyto cíle pro celý den{cit("L4-01")}; stejné prahy pro bloky dne '
        'jsou praxe GlucoBite (aby si semafor a text neodporovaly), ne konsenzus. ')
    _b207_legenda_hypo = (
        'Červená = pod 3,0 &#8805; 1 % nebo pod 3,9 &#8805; 4 % času bloku'
        + (' (65+: pod 3,9 &#8805; 1 %)' if _b207_senior else '')
        + '. Zelená = všechny podmínky splněné. ' + _b207_legenda_spolecna)
    _b207_legenda_hyper = (
        'Červená = nad 13,9 &#8805; 5 % nebo nad 10,0 &#8805; 25 % času bloku. '
        'Zelená = obě podmínky splněné. ' + _b207_legenda_spolecna)

    # M202 → ⭐ B20.7: text bloku = TÁŽ tabulka prahů jako semafor, vždy s čísly.
    # _hrb order (⭐ B20.2, `services.denni_okna.BLOKY_DNE`): Noc (00-06),
    # Rano (06-12), Odpoledne (12-18), Vecer (18-22), Pozdni vecer (22-24).
    # 🪤 Dřív vlastní prahy textu (ráno 5 % / 10 %, noc 2 % / 5 %) jiné než
    # barva semaforu (5 % / 2 %) a „✓ Nocni profil v norme" i při 2 % pod 3,0.
    def _hrb_rec_text(blk: dict) -> str:
        """Text hypo bloku: 🔴 porušené podmínky s cíli + souvislosti a
        „probrat s lékařem"; 🟢 „v cili" s čísly; ⚪ „nelze hodnotit"."""
        label = blk.get("label", "")
        risk = blk.get("risk")
        if risk == "nodata" or risk not in ("low", "high"):
            return _blk_nodata_html(blk, "TBR")
        tbr = float(blk.get("tbr_pct", 0.0) or 0.0)
        tbr2 = blk.get("tbr2_pct")
        if risk == "low":
            return _b207_div("green",
                             f'&#10003; {label}: v cíli ({_B207_NAZEV["pod_3_9"]}: {_cislo_cz_d73(tbr)} %, '
                             f'{_B207_NAZEV["pod_3_0"]}: {_cislo_cz_d73(float(tbr2 or 0.0))} %)')
        _casti = "; ".join(_b207_cast(p["metrika"], p["hodnota"], p["cil"],
                                      bool(blk.get("senior")))
                           for p in (blk.get("porusene") or []))
        # ⭐ D6-4a (5. 10. 2026, S5-11 + S5-78): ⛔ hypotezy („Mozne souvislosti:
        # (1) Tail efekt snidanoveho bolusu (2) Prodlouzene lacneni…", poradi podle
        # IF) a ⛔ jmenovani davky („Vecerni davkovani a bazal…", „Obedovy bolus…",
        # „Probrat ranni davkovani inzulinu…"). Jen popis dat, ktera blok uz ma
        # (porusene podminky s cili; u Rana prumerne prvni jidlo, kdyz je znamo),
        # a obecne „Tuto cast dne probrat s lekarem." `_if_indicated` dal cte
        # karta IF (M195) — tady uz nic neradi.
        _kontext = 'Tuto část dne probrat s lékařem.'
        if _blok_dne_je(blk, "rano") and _ew_has_data and _ew_avg_first is not None:
            _kontext = f'Průměrné první jídlo dne: {_ew_first_str}.<br>' + _kontext
        return _b207_div("red", f'&#9888; <b>{label}: {_casti}</b><br>' + _kontext)

    # ⭐ B25.4 (3. 10. 2026, M-129): věta „po snídani" z dat (medián vrcholu,
    # medián času vrcholu, počet dní). Bez dat ⇒ prázdná (blok pak napíše jen
    # „probrat s lékařem"). „Bývá vysoko" jen když medián vrcholu > 10,0.
    def _po_snidani_veta() -> str:
        _ps = adv.get("po_snidani") or {}
        _ps_n = int(_ps.get("dni") or 0)
        _ps_v = _ps.get("median_vrchol")
        _ps_m = _ps.get("median_min")
        if _ps_n < 1 or not isinstance(_ps_v, (int, float)):
            return ''
        _uvod = ('Po snídani bývá vysoko &#8212; medián vrcholu:' if _ps_v > 10.0
                 else 'Po snídani &#8212; medián vrcholu:')
        _cas = (f' medián času vrcholu: {int(_ps_m)}&#160;min po jídle;'
                if isinstance(_ps_m, (int, float)) else '')
        # ⭐ D8-2 (6. 10. 2026, S5-118): „vysoko" = medián vrcholu nad 10,0
        # (STD_TIR_HIGH, L4-01) ⇒ práh viditelně + cit("L4-01"); práh beze změny.
        # ⭐ D8-9: 10,0 v CZ (dřív 10.0 s tečkou), 10.0 v EN.
        _prah = (f' (nad {_cislo_cz_d73(STD_TIR_HIGH)}' + cit("L4-01") + ')'
                 if _ps_v > STD_TIR_HIGH else '')
        return f'{_uvod} {_cislo_cz_d73(_ps_v)}&#160;mmol/L{_prah};{_cas} počet dní: {_ps_n}.<br>'

    # M228 → ⭐ B20.7: text TAR bloku z téže tabulky (nad 13,9 ≥ 5 % nebo
    # nad 10,0 ≥ 25 %), vždy s čísly; mezistupeň „střední riziko" pryč.
    def _trb_rec_text(blk: dict) -> str:
        label = blk.get("label", "")
        risk = blk.get("risk")
        if risk == "nodata" or risk not in ("low", "high"):
            return _blk_nodata_html(blk, "TAR")
        tar_std = _blk_tar_std(blk)
        tar2 = float(blk.get("tar2_pct", 0.0) or 0.0)
        if risk == "low":
            return _b207_div("green",
                             f'&#10003; {label}: v cíli ({_B207_NAZEV["nad_10_0"]}: '
                             f'{_cislo_cz_d73(float(tar_std or 0.0))} %, {_B207_NAZEV["nad_13_9"]}: {_cislo_cz_d73(tar2)} %)')
        _casti = "; ".join(_b207_cast(p["metrika"], p["hodnota"], p["cil"])
                           for p in (blk.get("porusene") or []))
        # ⭐ P4 / V5-9 (AUDIT-FIX 2.5): popis dat + „probrat s lékařem".
        # ⭐ D6-4a (5. 10. 2026, S5-78): ⛔ jmenovani davky („Bolus ke snidani
        # a bazal…", „Nocni a vecerni davkovani…", „Obedovy bolus…", „Davkovani
        # k veceri…") a ⛔ vyklad („Kratky postprandialni spike je fyziologicky…",
        # „…se muze prenest do noci"). Popis dat (porusene podminky; u Rana veta
        # „po snidani" z dat B25.4) + obecne „Tuto cast dne probrat s lekarem."
        _kontext = 'Tuto část dne probrat s lékařem.'
        if _blok_dne_je(blk, "rano"):
            _kontext = _po_snidani_veta() + _kontext
        return _b207_div("red", f'&#9651; <b>{label}: {_casti}</b><br>' + _kontext)

    # M150q: Trend data
    trend = adv.get("trend") or {}
    monthly = trend.get("monthly", [])
    has_historical = trend.get("has_historical", False)
    monthly_json = json.dumps(monthly)
    # ⭐ 18. 9. 2026: měřítko TIR v 12měsíčním trendu. ⛔ NENÍ to cíl pacienta —
    # trend je řada v čase a musí mít NEMĚNNÉ měřítko, jinak by přenastavení
    # cíle přepsalo celou historii a vypadalo jako změna zdravotního stavu
    # (viz `export_report.get_historical_trend`, komentář u `tir_val`).
    # 🪤 Do 18. 9. 2026 byl rozsah v popisku napsaný NATVRDO („3,9–10 mmol/L")
    # a nedalo se poznat, jestli odpovídá výpočtu, nebo se jen nikdo neobtěžoval.
    # Teď jde měřítko z dat; fallback drží starší uložené reporty beze změny.
    _trend_scale = trend.get("tir_scale") or {}
    _trend_tir_low = float(_trend_scale.get("low", 3.9))
    _trend_tir_high = float(_trend_scale.get("high", 10.0))
    # Popisek přesně v tomhle tvaru se testuje (`test_report_labels.py`):
    # ⛔ nesmí zmizet a ⛔ nesmí se rozejít s `_trend_tir_*`.
    _trend_tir_lbl = _carka_d89(  # D8-9
        f'{_cislo_cz_d73(_trend_tir_low)}&#8211;{_cislo_cz_d73(_trend_tir_high)} mmol/L')
    # Previous month comparison
    prev_tir = prev_gmi = prev_cv = prev_tdd = None
    if len(monthly) >= 2:
        curr_m = next((m for m in reversed(monthly) if m.get("has_data")), None)
        prev_m = next((m for m in reversed(monthly[:-1]) if m.get("has_data")), None)
        if curr_m and prev_m:
            prev_tir = prev_m["tir"]
            prev_gmi = prev_m["gmi"]
            prev_cv = prev_m["cv"]
            prev_tdd = prev_m["tdd"]

    def _trend_arrow(current, previous, higher_is_better=True, unit="%", cz_cislo=False):
        # PRESENTATION FIX 2026-07 (item 2): append a unit to the delta so it reads
        # e.g. "↓ -6,9 %" / "↑ +1,3 U" instead of a bare number. Numbers unchanged.
        if previous is None:
            return "", "#666"
        diff = current - previous
        if abs(diff) < 0.5:
            return "→", "#666"
        _u = f" {unit}" if unit else ""
        # ⭐ D7-2 (6. 10. 2026, S5-26): jen směr ↑ / ↓ neutrálně. Dřív zelená =
        # „lepší" (nižší TDD, nižší GMI) — u TDD a GMI se směr hodnotit nedá.
        # Parametr higher_is_better zůstává kvůli volajícím, barvu už neovlivní.
        _ = higher_is_better
        # ⭐ R-1.2: nové číslo šipky TIR v CZ desetinnou čárkou (EN tečka, D8-9).
        _d = _cislo_cz_d73(diff) if cz_cislo else f"{_cislo_cz_d73(diff)}"
        if diff > 0:
            return f"↑ +{_d}{_u}", SIPKA_NEUTRALNI_BARVA_D72
        return f"↓ {_d}{_u}", SIPKA_NEUTRALNI_BARVA_D72

    # ⭐ R-1.2 (6. 10. 2026, N-1 P2 + DO-15): šipka TIR STEJNÝM měřítkem.
    # `prev_tir` je z 12měsíčního trendu = VŽDY mezinárodní 3,9–10,0
    # (`export_report.get_historical_trend`, rozhodnutí 18. 9.), kdežto `tir`
    # je za cílem PACIENTA ⇒ u vlastního cíle (3,6–9,0) šipka ukazovala
    # „↓ -15.9 %", i když se mezinárodní TIR skoro nezměnil. Teď:
    # * srovnává se mezinárodní TIR období (`_tir_eval`; u standardu = `tir`,
    #   tytéž hodnoty ⇒ stejné číslo) s `prev_tir`;
    # * vlastní cíl bez `_tir_eval` (starší uložený report) ⇒ BEZ šipky
    #   (DK11: neznámé ≠ „beze změny");
    # * jednotka p. b. (rozdíl dvou procent) a pojmenovaný základ srovnání
    #   „vs predchozi kalendarni mesic" (+ „(mezinarodni)" u vlastního cíle);
    # * DO-15: GMI / CV / TDD mají stejný základ (kalendářní měsíc), aby se
    #   nepletly s „vs. predchozi obdobi" (M204). Čísla, prahy, barvy beze změny.
    if _tir_eval is not None:
        tir_ta, tir_tc = _trend_arrow(_tir_eval, prev_tir, True, unit="p. b.", cz_cislo=True)
    else:
        tir_ta, tir_tc = "", "#666"
    _r12_tir_zaklad = ("vs předchozí kalendářní měsíc" if _tir_is_standard
                       else "vs předchozí kalendářní měsíc (mezinárodní)")
    # ⭐ NOC-REP-05: šipka GMI jen když GMI tohoto reportu prošlo bránou
    # (≥ 10 dní) a předchozí měsíc má GMI (export_report ho pod 10 dní dává None).
    if _gmi_ma_cislo and isinstance(prev_gmi, (int, float)):
        gmi_ta, gmi_tc = _trend_arrow(data.cgm.gmi_percent, prev_gmi, False, unit="%")
    else:
        gmi_ta, gmi_tc = "", "#666"
    cv_ta, cv_tc = _trend_arrow(data.cgm.cv_percent, prev_cv, False, unit="%")
    tdd_ta, tdd_tc = _trend_arrow(data.insulin.avg_tdd, prev_tdd, False, unit="U")

    # M204: Report-to-report diff pre-compute
    _prev_diff = adv.get("prev_period_diff", {})
    _prev_available = _prev_diff.get("available", False)
    _prev_from_str = (_prev_diff.get("period_from") or "")[:10] or "—"
    _prev_to_str = (_prev_diff.get("period_to") or "")[:10] or "—"
    _prev_coverage = _prev_diff.get("coverage_pct", 0)
    _prev_reason = _prev_diff.get("reason", "")

    # ⭐ R2-a (7. 10. 2026, KONTROLA-ZAPIS-1.37.7 oddíl 6): TIR / TBR / GMI jsou
    # procenta ⇒ jejich rozdíl je v p. b. (EN „pp", stejně jako R-1.2), ne „%"
    # (dřív „+2.3%"). `cz_cislo` ⇒ číslo přes `_cislo_cz_d73` (CZ čárka, EN
    # tečka). Hypa (bez jednotky) a TDD („U") beze změny. Práh 0,5 i výpočet
    # rozdílu beze změny.
    def _diff_delta(current, previous, higher_better=True, threshold=0.5, suffix="%", dec=1,
                    cz_cislo=False):
        if previous is None:
            return "—", "#888"
        delta = current - previous
        if abs(delta) < threshold:
            return "<span style='color:#888'>&#8594; beze změny</span>", "#888"
        arrow = "&#11014;" if delta > 0 else "&#11015;"
        # ⭐ D7-2 (S5-26): „vs. predchozi obdobi" jen směr, bez zelené /
        # červené podle „lepší" (higher_better už barvu neovlivní).
        _ = higher_better
        color = SIPKA_NEUTRALNI_BARVA_D72
        sign = "+" if delta > 0 else ""
        fmt = f"{sign}{_cislo_cz_d73(delta, dec)}" if cz_cislo else f"{sign}{delta:.{dec}f}"
        return f'<span style="color:{color};font-weight:600">{arrow} {fmt}{suffix}</span>', color

    # ⭐ R09 (audit 2026-09-23, V3-B): odečítat se smí jen SOUMĚŘITELNÁ čísla.
    # V3-A počítá předchozí období v mezích pacienta (`tir_scale`) a TBR
    # kumulativně < 3,9 (`tbr1_definition`). Starší data tyhle klíče nemají
    # (TIR 3,9–10,0 natvrdo, TBR 3,0–3,9) ⇒ rozdíl by byl falešný trend ⇒
    # „— (jine meritko)". Stejně tak, když se meze liší od hlavního TIR.
    _pd_scale = _prev_diff.get("tir_scale") or {}
    _pd_tir_ok = (
        isinstance(_pd_scale.get("low"), (int, float))
        and isinstance(_pd_scale.get("high"), (int, float))
        and abs(float(_pd_scale["low"]) - _tir_low_html) < 0.05
        and abs(float(_pd_scale["high"]) - _tir_high_html) < 0.05
    )
    _pd_tbr_ok = _prev_diff.get("tbr1_definition") == "lt_3_9_cumulative"
    _pd_nc = "<span style='color:#888'>&#8212; (jiné měřítko, nelze srovnat)</span>"
    _pd_scale_lbl = (_carka_d89(f'{_tir_low_html:.1f}&#8211;{_tir_high_html:.1f}')  # D8-9
                     if _pd_tir_ok else '')
    if _prev_available:
        if _pd_tir_ok:
            _pd_tir, _ = _diff_delta(tir, _prev_diff.get("tir_pct"), True,
                                     suffix=" p. b.", cz_cislo=True)  # R2-a
        else:
            _pd_tir = _pd_nc
        if _pd_tbr_ok:
            _pd_tbr, _ = _diff_delta(tbr1, _prev_diff.get("tbr1_pct"), False,
                                     suffix=" p. b.", cz_cislo=True)  # R2-a
        else:
            _pd_tbr = _pd_nc
        # ⭐ NOC-REP-05: GMI se srovnává jen když prošlo bránou v OBOU obdobích
        # (předchozí období pod 10 dní ⇒ export_report dá `gmi_pct` None).
        if _gmi_ma_cislo and isinstance(_prev_diff.get("gmi_pct"), (int, float)):
            _pd_gmi, _ = _diff_delta(data.cgm.gmi_percent, _prev_diff.get("gmi_pct"), False,
                                     suffix=" p. b.", cz_cislo=True)  # R2-a
        else:
            _pd_gmi = "&#8212; (méně než 10 dní dat)"
        _pd_hypo, _ = _diff_delta(hypo_count, _prev_diff.get("hypo_count"), False, threshold=1, suffix="", dec=0)
        _pd_tdd, _ = _diff_delta(data.insulin.avg_tdd, _prev_diff.get("tdd"), False, threshold=1.0, suffix="U",
                                 cz_cislo=True)  # BE-4 (Z7): jen čárka
        _prev_diff_html = (
            # ⭐ D7-2 (S5-26): řádek srovnání období v neutrálním rámečku D6
            # (dřív světle zelený #f1f8e9 / #7CB342), šipky jen směr.
            f'<div style="margin-top:10px;padding:8px 14px;background:#ECEFF1;border-radius:6px;'
            f'border-left:3px solid #607D8B;font-size:11px;line-height:1.8">'
            f'<span style="font-weight:600;color:#555">vs. předchozí období ({_prev_from_str}&nbsp;&#8211;&nbsp;{_prev_to_str}):</span> '
            f'&nbsp;TIR{(" (" + _pd_scale_lbl + ")") if _pd_scale_lbl else ""} {_pd_tir} &nbsp;|&nbsp; TBR (&lt;{_cislo_cz_d73(STD_TIR_LOW)}) {_pd_tbr} &nbsp;|&nbsp; GMI {_pd_gmi} '
            f'&nbsp;|&nbsp; Hypo {_pd_hypo} &nbsp;|&nbsp; TDD {_pd_tdd}'
            f'</div>')
    elif not _prev_diff:
        # No prev period data at all — first report
        _prev_diff_html = (
            '<div style="margin-top:10px;padding:8px 14px;background:#FFF9C4;border-radius:6px;'
            'border-left:3px solid #F9A825;font-size:11px;color:#555">'
            '&#9888; První report — porovnání s předchozím obdobím bude dostupné od dalšího reportu.</div>')
    elif _prev_reason == "insufficient_data":
        _prev_diff_html = (
            f'<div style="margin-top:10px;padding:8px 14px;background:#FFF9C4;border-radius:6px;'
            f'border-left:3px solid #F9A825;font-size:11px;color:#555">'
            f'&#9888; Porovnání není dostupné — nedostatek CGM dat v předchozím období '
            f'({_prev_from_str}&nbsp;&#8211;&nbsp;{_prev_to_str}).</div>')
    else:
        _prev_diff_html = (
            f'<div style="margin-top:10px;padding:8px 14px;background:#FFF9C4;border-radius:6px;'
            f'border-left:3px solid #F9A825;font-size:11px;color:#555">'
            f'&#9888; Porovnání není dostupné — nedostatek CGM dat v předchozím období '
            f'({_prev_from_str}&nbsp;&#8211;&nbsp;{_prev_to_str}, pokrytí: {_prev_coverage:.0f}%).</div>')

    # Build trend section HTML
    # M150r-fix: first CGM date for placeholder
    first_cgm_date = data.quality.data_from[:10] if data.quality.data_from else "—"
    cgm_months = max(1, data.period_days // 30) if data.period_days else 1

    trend_section_html = ""
    if has_historical:
        trend_rows = ""
        for m in monthly:
            if not m.get("has_data"):
                trend_rows += f'<tr style="color:#aaa"><td>{m["month_label"]}</td><td colspan="6" style="color:#aaa;font-style:italic">Nedostatek dat</td></tr>'
            else:
                lc = m.get("low_coverage", False)
                # ⭐ D7-2 (S5-130): TIR podle jednoho prahu 70 % (pod ním žlutě,
                # dřív červeně); CV ≤ 36 % beze změny (L4-08); počet hyp BEZ
                # barvy (dřív > 0 červeně / 0 zeleně — L4-01 připouští čas
                # pod 3,9 do 4 %, „jakékoli hypo = červená" nemá zdroj).
                t_col = "#9E9E9E" if lc else _tir_barva_d72(m["tir"])
                g_col = "#9E9E9E" if lc else "#333"  # ⭐ B19.1: GMI bez hodnocení
                c_col = "#9E9E9E" if lc else "#2E7D32" if m["cv"] <= 36 else CV_NESPLNUJE_BARVA_O1  # ⭐ O-1.2 (dřív #C62828)
                h_col = "#9E9E9E" if lc else "#333"
                lc_style = ' style="opacity:0.4"' if lc else ''
                cov_note = f' <span style="font-size:9px;color:#999">({m.get("coverage_pct",0):.0f}%)</span>' if lc else ''
                hypo_txt = str(m.get("hypo_count", "—")) if m.get("has_data") else "—"
                # ⭐ NOC-REP-05: měsíc pod 10 dní s ≥ 70 % dat ⇒ GMI None ⇒ „—"
                g_txt = (f'{_cislo_cz_raw_be4(m["gmi"])}%' if isinstance(m.get("gmi"), (int, float))
                         else '&#8212;')
                trend_rows += (f'<tr{lc_style}><td>{m["month_label"]}{cov_note}</td>'
                               f'<td style="color:{t_col};font-weight:600">{_cislo_cz_raw_be4(m["tir"])}%</td>'
                               f'<td style="color:{g_col}">{g_txt}</td>'
                               f'<td style="color:{c_col}">{_cislo_cz_raw_be4(m["cv"])}%</td>'
                               f'<td>{_cislo_cz_raw_be4(m["avg_glucose"])}</td><td>{_cislo_cz_raw_be4(m["tdd"])}U</td>'
                               f'<td style="color:{h_col}">{hypo_txt}</td></tr>')
        trend_section_html = (
            '<div class="sec"><div class="st">&#128200; Dlouhodobý trend — 12 měsíců</div>'
            '<div class="se">Graf zobrazuje vývoj klíčových metrik za posledních 12 měsíců. '
            # B31.4 (2. 10. 2026, M-155): dvě různé věci, dvě věty (dřív „šedé
            # = < 100 měření", ale šedá/průhledná je i pokrytí < 70 %).
            # ⭐ D6-3 (5. 10. 2026, S5-27): věta „Trend je nejdulezitejsi … klesajici
            # GMI jsou cilem lecby" pryč (B19.1: GMI bez cíle).
            'Bez dat = měsíc s méně než 100 CGM měření. Průhledné (šedé) = pokrytí senzorem &lt; 70 %.</div>'
            f'<div style="font-size:12px;font-weight:600;color:#1A237E;margin-bottom:6px">'
            # ⭐ D8-2 (6. 10. 2026, S5-87): „ideal ≥ 70 %" → „cil ≥ 70 %" + cit.
            f'TIR trend (% času v pásmu {_trend_tir_lbl}, cíl &ge;{TIR_CIL_PCT_D72} %'
            f'{cit("L4-01", "L4-20")})</div>'
            f'<div style="font-size:10px;color:#666;margin-bottom:6px;padding:5px 10px;'
            f'background:#f3f6ff;border-radius:5px;border-left:3px solid #90CAF9">'
            f'&#8505; <b>Jiné měřítko než hlavní TIR v přehledu.</b> Tenhle graf i tabulka '
            f'níže používají <b>mezinárodní</b> pásmo {_trend_tir_lbl} pro všech 12 měsíců '
            f'&#8212; záměrně: cílové rozmezí pacienta lze kdykoli přenastavit a celá '
            f'historie by se tím přepočítala, takže změna měřítka by v sestavě vypadala '
            f'jako změna zdravotního stavu. Hlavní (headline) TIR v přehledu je za cílem '
            f'pacienta {_cislo_cz_d73(_tir_low_html)}&#8211;{_cislo_cz_d73(_tir_high_html)} mmol/L.</div>'
            '<div style="height:200px;margin-bottom:20px"><canvas id="trendTirChart"></canvas></div>'
            '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:16px">'
            '<div><div style="font-size:12px;font-weight:600;color:#1A237E;margin-bottom:6px">GMI trend (odh. HbA1c)</div>'
            '<div style="height:120px"><canvas id="trendGmiChart"></canvas></div></div>'
            '<div><div style="font-size:12px;font-weight:600;color:#1A237E;margin-bottom:6px">CV trend (variabilita)</div>'
            '<div style="height:120px"><canvas id="trendCvChart"></canvas></div></div></div>'
            '<table><thead><tr><th>Měsíc</th><th>TIR %</th><th>GMI %</th><th>CV %</th>'
            '<th>Průměr mmol/L</th><th>TDD U/den</th><th>Hypo</th></tr></thead><tbody>'
            f'{trend_rows}</tbody></table>'
            '<div style="font-size:10px;color:#888;margin-top:4px">'
            'Hypo = počet příhod pod 3,9 mmol/L po dobu &ge;15 min v daném měsíci. '
            'Bez dat = &lt; 100 měření. Průhledné = pokrytí &lt; 70 %.</div></div>')
    else:
        trend_section_html = (
            '<div class="sec"><div class="st">&#128200; Dlouhodobý trend — 12 měsíců</div>'
            # ⭐ D6-3 (5. 10. 2026, S5-27): věta o „cíli léčby" pryč (viz výše).
            '<div class="se">Graf zobrazuje vývoj TIR, GMI a CV za posledních 12 měsíců.</div>'
            '<div style="padding:24px;text-align:center;background:#f8f9fc;border-radius:8px;border:1px dashed #90CAF9">'
            '<div style="font-size:32px;margin-bottom:8px">&#128202;</div>'
            '<div style="font-weight:600;color:#1A237E;margin-bottom:8px">Nedostatek historických dat</div>'
            '<div style="font-size:12px;color:#666;line-height:1.6">'
            f'Tato sekce se zobrazí automaticky po nashromazdeni dat za <strong>minimálně 2 měsíce</strong>.<br>'
            f'Aktuálně: data od {first_cgm_date} ({cgm_months} mesic/e).<br><br>'
            '<strong>Co bude zobrazeno:</strong><br>'
            '• Měsíční TIR trend (bar chart)<br>• GMI vývoj v čase (line chart)<br>'
            '• CV (variabilita) trend<br>• Srovnání s předchozím obdobím ↑↓<br>'
            '• Tabulka měsíčních hodnot</div></div></div>')

    # M320 (Uloha 5.2): trend metrik ze snapshotu reportu (skryto pri <2)
    snapshot_trend_html = _build_snapshot_trend_section(snapshots or [])

    # Helpers
    def _meal_row(m):
        auc = m.get("auc_value", 0)
        bt = m.get("bolus_timing_min")
        # ⭐ D7-4 (S5-51; T-07): AUC (dřív > 500 červeně / > 200 oranžově /
        # zeleně) a načasování bolusu (dřív < −5 min zeleně, > +15 min červeně)
        # bez barvy.
        auc_color = NEUTRALNI_TEXT_D73
        bt_color = NEUTRALNI_TEXT_D73
        bt_text = f"{bt:+d}m" if bt is not None else "—"
        # M156: bolus + ICR columns
        bu = m.get("bolus_u")
        icr = m.get("effective_icr")
        shared = m.get("shared_bolus", False)
        bu_text = f"{_cislo_cz_d73(bu)}" if bu is not None else "—"
        # ⭐ D6-4a (5. 10. 2026, S5-09 / S5-19): ⛔ cervena tucna davka pri AUC > 500
        # a bolusu < 2 U (skryta rada k davce) a ⛔ barva „U na porci" podle
        # `icr_quality` (zelena / oranzova / cervena z AUC). Pole `icr_quality`
        # v datech zustava (uklid po 31. 10.), sablona ho pro barvu necte.
        bu_style = ''
        icr_color = "#333"
        # M179: if bolus was claimed by a closer meal, show note instead of "—"
        if shared and icr is None:
            icr_text = '<span style="font-size:9px;color:#888;font-style:italic" title="Bolus přiřazen bližšímu jídlu">Sdílený bolus</span>'
        else:
            icr_text = f'<span style="color:{icr_color}">{_cislo_cz_d73(icr, 2)}</span>' if icr is not None else "—"
        # M229: TAR indicator for fingerprint (per-occurrence binary)
        _fp_peak = m.get("peak_value")
        # ⭐ D7-4: TAR? ve fingerprintu bez barvy (dřív △ červeně / ✓ zeleně);
        # symboly a texty beze změny.
        if _fp_peak is None:
            _fp_tar_txt = '<span style="color:#999">—</span>'
        elif _fp_peak > _tir_high_html:
            _fp_tar_txt = f'<span style="color:{NEUTRALNI_TEXT_D73};font-weight:700" title="Peak {_cislo_cz_d73(_fp_peak)} mmol/L překročil cíl {_cislo_cz_d73(_tir_high_html)}">&#9651; TAR</span>'
        else:
            _fp_tar_txt = f'<span style="color:{NEUTRALNI_TEXT_D73}" title="Peak {_cislo_cz_d73(_fp_peak)} mmol/L v cíli">&#10003; OK</span>'
        # Sprint 10 E: full dose chain (8U fiasp pre-bolus 10min + 12U +60min)
        doses_text = m.get("doses_text", "—") or "—"
        return (f'<tr><td>{_esc(m["meal_name"])}</td>'
                f'<td style="font-weight:600;color:{auc_color}">{auc:.0f}</td>'
                f'<td>{_cislo_cz_raw_be4(m.get("peak_value", "—"))} mmol/L</td>'
                f'<td>{m.get("peak_time_min", "—")}m</td>'
                f'<td style="color:{bt_color}">{bt_text}</td>'
                f'<td style="{bu_style}">{bu_text}</td>'
                f'<td style="font-size:11px;color:#444">{_text_cz_be4(doses_text)}</td>'
                f'<td>{icr_text}</td>'
                f'<td style="text-align:center;font-size:11px">{_fp_tar_txt}</td>'
                f'<td style="color:#666">{m.get("timestamp", "")}</td></tr>')

    def tip(t):
        return f'<span style="display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;border-radius:50%;background:#E3F2FD;color:#1565C0;font-size:10px;font-weight:700;cursor:help;margin-left:4px;border:1px solid #90CAF9;position:relative;vertical-align:middle" title="{t}">?</span>'

    # M167: Exploratory badge. ⛔ B21.6 (2. 10. 2026, M-110): štítek
    # „✓ Validováno" (VB) odstraněn VŠUDE — nahradí ho číslované zdroje (B19.7).
    EB = '<span style="font-size:9px;padding:2px 6px;border-radius:10px;background:#dbeafe;color:#1e40af;font-weight:700;margin-left:6px;vertical-align:middle">&#9684; Exploratorní</span>'
    EN = '<div style="font-size:10px;color:#999;margin-top:6px;font-style:italic">Tato analýza nemá klinickou validaci — slouží jako signalizační metrika pro sledování trendu.</div>'

    # Doctor notes
    notes = []
    # ⭐ CL-NEW-03: hodnocení jen z mezinárodního TIR (`_tir_eval`).
    # ⭐ D8-2 (6. 10. 2026, S5-87): cíl ≥ 70 % s citací (značka ZA fragmentem).
    _c_cil70_d82 = cit("L4-01", "L4-20")
    # ⭐ D8-3 (doplněk D7-2, 6. 10. 2026): „TIR X % — pod cilem" dřív červeně
    # (.note.bad #C62828) ⇒ žlutá „nesplňuje" (třída tirmiss, TIR_NESPLNUJE_BARVA_D72)
    # jako `_tir_barva_d72`. Jen TIR věty; nízká glykémie a bazál zůstávají bad.
    if _tir_is_standard:
        if tir >= 70:
            notes.append(("good", f"TIR {_cislo_cz_d73(tir)}% — splňuje cíl (>=70%)" + _c_cil70_d82))  # 1432
        else:
            notes.append(("tirmiss", f"TIR {_cislo_cz_d73(tir)}% — pod cílem"))  # 1432
    elif _tir_eval is None:
        notes.append(("", "Mezinárodní TIR (3,9-10,0) není k dispozici — TIR nelze hodnotit proti cíli (>=70%)." + _c_cil70_d82))
    elif _tir_eval >= 70:
        notes.append(("good", f"Mezinárodní TIR (3,9-10,0) {_cislo_cz_d73(_tir_eval)}% — splňuje cíl (>=70%)" + _c_cil70_d82))  # 1432
    else:
        notes.append(("tirmiss", f"Mezinárodní TIR (3,9-10,0) {_cislo_cz_d73(_tir_eval)}% — pod cílem (>=70%)" + _c_cil70_d82))  # 1432
    # ⭐ D2-1 (3. 10. 2026): cíl z tabulky B20.7 (65+ ⇒ 1 %), dřív natvrdo ≥ 4.
    if tbr1 >= _tbr1_goal_pct:
        notes.append(("bad", f"Nízká glykem. {_cislo_cz_d73(tbr1)}% — nad cílem ({_cil39_zav})"))  # 1432
    # ⭐ B19.1 (M-113): poznámka „GMI … — vyborna kompenzace" pryč — GMI nemá
    # mezinárodní cíl; hodnotí se jen TIR / TBR / TAR.
    # ⭐ O-1.4 (6. 10. 2026): chybějící záznam bazálu = kvalita dat, ne klinický
    # nález ⇒ třída `dq` (#BF360C jako banner kvality dat) místo `bad` (#C62828);
    # překlep „nezaznamnan" opraven (klíč report.o1.bazal_nezaznamenan, starý
    # report.p3b.basal_insulin_not_recorded zůstává). Nízká glykémie dál `bad`.
    if data.insulin.avg_slow_daily == 0:
        notes.append(("dq", "Bazální inzulin nezaznamenán"))

    notes_html = "\n".join(f'<div class="note {cls}">{txt}</div>' for cls, txt in notes)

    # Warnings
    # ⭐ D8-2 (6. 10. 2026, S5-122): „CGM aktivita X % (cil > 70 %)" + cit("L4-01")
    # jen v HTML — text varování v datech (export_report, i pro mobil) beze změny.
    # Varování přichází už přeložené ⇒ porovnání s cs i en podobou katalogu.
    _sap_d82 = data.cgm.sensor_active_percent
    _cgm_warn_d82 = ({translator(_l)("report.quality.cgm", percent=_sap_d82) for _l in ("cs", "en")}
                     if isinstance(_sap_d82, (int, float)) else set())
    # ⭐ R-1.7 (6. 10. 2026, N-4): varování „IOB data nejsou k dispozici.
    # Naskenujte pero." (pokyn pacientovi) se v lékařské zprávě tiskne jako
    # popis chybějících dat. Text v datech (export_report, i pro mobil) beze změny.
    _no_iob_r17 = {translator(_l)("report.quality.no_iob") for _l in ("cs", "en")}
    warn_html = "\n".join(
        f'<div class="warn">{"Chyb&#237; data aktivn&#237;ho inzulinu (IOB)." if w in _no_iob_r17 else w}'
        f'{cit("L4-01") if w in _cgm_warn_d82 else ""}</div>'
        # ⭐ R-2 c (majitel 3. 11. 2026): report bere varování s jídly jen za
        # uzavřené dny (`report_warnings`); starší cache ⇒ dosavadní `warnings`.
        for w in (data.quality.report_warnings
                  if data.quality.report_warnings is not None
                  else data.quality.warnings))

    # 2026-08-04 (pravidlo pozitivni detekce, docs/KB-PRAVIDLO-pozitivni-detekce):
    # kdyz nepovinna sekce SELHALA vyjimkou, dosud o tom report MLCEL — udaj v
    # nem proste nebyl a ctenar nemel jak poznat rozdil mezi "tahle data
    # neexistuji" a "vypocet spadl". Degradovane sekce se proto vypisuji primo v
    # Kvalite dat. Obsah je sanitizovany uz na zdroji (`_record_degraded`:
    # "<sekce>: <TridaVyjimky>", zadne PHI), presto escapujeme.
    _degraded = list(getattr(data.quality, "degraded_sections", None) or [])
    degraded_html = ""
    if _degraded:
        _items = "".join(f"<li>{_esc(_d)}</li>" for _d in _degraded[:20])
        degraded_html = (
            '<div class="warn" style="border-left:4px solid #C62828">'
            '<b>&#9888;&#65039; Část reportu se nepodařilo spočítat</b><br>'
            '<span style="font-size:11px">Následující volitelné sekce skončily '
            'chybou, takže v reportu CHYBÍ (nejde o "žádná data"). Prosím nahlaste '
            'to — jde o chybu aplikace, ne o vaše data.</span>'
            f'<ul style="margin:6px 0 0 18px;font-size:11px">{_items}</ul></div>'
        )

    # ISF rows — M189: smart hide pokud < 3 vzorky na blok
    bl = {"rano": "Ráno (6-12h)", "odpoledne": "Odpoledne (12-18h)", "vecer": "Večer (18-24h)", "noc": "Noc (0-6h)"}
    isf_html = ""
    # ⭐ B24.3 (3. 10. 2026, M-120): řádky = odhad `isf_service` (build plní
    # `insulin.isf_estimates` z `isf_z_odhadu_b243`); spolehlivost podle počtu
    # KOREKCÍ (blok použitelný od `isf_service.MIN_KOREKCI_BLOK`), ⛔ ne podle
    # počtu denních snímků.
    for e in data.insulin.isf_estimates:
        _isf_samples = e.get("samples", 0) or 0
        if e.get("isf_value") is None:
            continue
        _isf_ok = e.get("confidence") == "high"
        c = "#4CAF50" if _isf_ok else "#888"
        _isf_spol = ("dostatek korekcí" if _isf_ok else "málo korekcí &#8212; orientační")
        isf_html += (f'<tr><td>{bl.get(e.get("time_block",""),"")}</td><td>{_cislo_cz_d73(e.get("isf_value",0), 2)}</td>'
                     f'<td style="color:{c}">{_isf_spol}</td><td>{_isf_samples}</td></tr>')

    # M163: ISF timeline pre-extraction
    isf_tl = adv.get("isf_timeline") or {}
    isf_blocks = isf_tl.get("by_block", [])
    isf_blocks_json = json.dumps(isf_blocks) if isf_blocks else "[]"
    isf_overall = isf_tl.get("overall_avg")
    # ⭐ B24.3 (3. 10. 2026): `isf_timeline` je z `isf_service` (build,
    # `isf_z_odhadu_b243`) — stav `ok` / `malo_korekci` / `nepodarilo_se`.
    # Starší cache bez `stav` (průměry snímků) ⇒ bere se jako „nepodarilo_se"
    # (⛔ čísla ze snímků se už neukazují).
    _isf_stav = isf_tl.get("stav") if isf_tl.get("zdroj") == "isf_service" else "nepodarilo_se"
    if _isf_stav == "nepodarilo_se":
        isf_blocks, isf_overall = [], None
        isf_blocks_json = "[]"
    _isf_any_with_samples = bool(isf_blocks) or isf_overall is not None
    isf_has_data = bool(isf_blocks)
    # ISF variability ratio for insight — jen bloky, které splňují minimum korekcí
    _isf_avgs = [b["avg_isf"] for b in isf_blocks
                 if b.get("avg_isf") and b.get("confidence") == "high"]
    isf_ratio = round(max(_isf_avgs) / min(_isf_avgs), 1) if len(_isf_avgs) >= 2 and min(_isf_avgs) > 0 else 0
    # M191: počet KOREKCÍ (celý den, `isf_service`) pro poznámku u souvislostí hyp
    _isf_total_samples = int(isf_tl.get("pocet_korekci") or 0)
    # ⭐⭐ V2c-7 (audit 2026-09-23, V3-B): report ukazuje TENTÝŽ ISF, se kterým
    # počítá návrh dávky — `isf_service.odhad_isf` (medián čistých korekcí
    # K5-1, každá korekce jednou, bloky 0–6/6–12/12–18/18–24 v MÍSTNÍM čase,
    # počet RŮZNÝCH korekcí). Dřív se četly denní snímky `isf_estimates`
    # (UTC bloky, průměry, zdvojené vzorky — C10) ⇒ lékař mohl vidět jiné
    # číslo, než s jakým appka počítá. Staré snímky jen jako HISTORIE.
    # `adv["isf_odhad"]` plní `_build_report_artifact` (viz `isf_odhad_pro_report`);
    # bez něj (starší data / testy) zůstává původní vykreslení.
    _isf_od = adv.get("isf_odhad") if isinstance(adv.get("isf_odhad"), dict) else None
    if _isf_od is not None:
        _isf_od_bloky = [b for b in (_isf_od.get("bloky") or []) if isinstance(b, dict)]
        _isf_od_den = _isf_od.get("den") or {}
        isf_blocks = [
            {"block": ISF_BLOK_POPISKY.get(b.get("blok"), b.get("blok")),
             "hour_start": b.get("od"), "hour_end": b.get("do"),
             "avg_isf": b.get("isf"),
             "min_isf": (b.get("rozsah") or [None, None])[0],
             "max_isf": (b.get("rozsah") or [None, None])[1],
             "sample_count": b.get("pocet_korekci", 0),
             "confidence": "high" if b.get("pouzitelny") else "low"}
            for b in _isf_od_bloky if b.get("isf") is not None
        ]
        isf_blocks_json = json_for_script(isf_blocks) if isf_blocks else "[]"
        isf_overall = _isf_od_den.get("isf")
        _isf_any_with_samples = bool(isf_blocks) or isf_overall is not None
        isf_has_data = bool(isf_blocks)
        # poměr jen z bloků, které splňují minimum (≥ 5 korekcí)
        _isf_avgs = [b.get("isf") for b in _isf_od_bloky
                     if b.get("pouzitelny") and isinstance(b.get("isf"), (int, float)) and b.get("isf") > 0]
        isf_ratio = round(max(_isf_avgs) / min(_isf_avgs), 1) if len(_isf_avgs) >= 2 else 0
        _isf_total_samples = int(_isf_od_den.get("pocet_korekci") or 0)
        _isf_stav = "ok" if _isf_any_with_samples else "malo_korekci"  # ⭐ B24.3
    # M191/M194: Phantom meals (updated thresholds)
    _phantom = adv.get("phantom_meals") or {}
    phantom_count = _phantom.get("count", 0)
    phantom_high = _phantom.get("high_confidence", 0)
    phantom_medium = _phantom.get("medium_confidence", 0)
    phantom_low = _phantom.get("low_confidence", 0)
    phantom_low_delayed = _phantom.get("low_delayed_confidence", 0)
    # Corrected correction ratio after removing phantom meals
    _phantom_corr_pct = 0.0
    if phantom_count > 0 and bb_corr_cnt + bb_meal_cnt > 0:
        _adj_corr = max(0, bb_corr_cnt - phantom_count)
        _adj_total = bb_corr_cnt + bb_meal_cnt
        _phantom_corr_pct = round(_adj_corr / _adj_total * 100, 1) if _adj_total > 0 else 0.0
    # ⭐ D6-2 b (5. 10. 2026, S5-129; štítek opraven v D7-7): text boxu „nezaznamenaná jídla" sedí
    # s detekcí `export_report._detect_phantom_meals`: minimální dávka u VŠECH
    # čtyř úrovní z `PHANTOM_MIN_DAVKA_U` (5 U; dřív text „> 3U" u střední,
    # nízké a opožděné), vzestup CGM v okně PŘED dávkou (45 / 60 / 90 min),
    # opožděná 90–180 min po dávce. Věta „Skutečný podíl … je pravděpodobně X %,
    # nikoliv Y %" → „Bez těchto N kandidátů by podíl … byl X % (se všemi Y %)."
    # Box se předpočítá zde (dřív vnořený f-string v šabloně).
    from routers.export_report import PHANTOM_MIN_DAVKA_U as _pm_min_u
    _pm_u = _carka_d89(f"{float(_pm_min_u):g}")  # D8-9
    _phantom_box_html_d62 = ""
    # ⭐ D8-4 (6. 10. 2026, S5-33 / T-16): box opožděné absorpce — jen obecná
    # věta + cit("L3-04"). ⛔ „90–180 min misto obvyklych 45–60 min", „Riziko:
    # korekce v okne 2–4h vytvari stacking", „Hypo 3–6h … pozdni tail efekt"
    # (čísla bez zdroje). Okno detekce 90–180 min zůstává jen jako DEFINICE
    # kritéria v boxu výše (`_phantom_box_html_d62`, „narust +1,5 za 90–180 min").
    _opozdena_absorpce_veta_d84 = (
        'Tuk a bílkoviny mohou způsobit pozdní vzestup glykemie po jídle' + cit("L3-04") + '.'
    )
    if phantom_count > 0:
        _phantom_box_html_d62 = (
            '<div style="margin-top:10px;padding:10px 14px;background:#E3F2FD;border-left:4px solid #1565C0;'
            'border-radius:0 6px 6px 0;font-size:12px;color:#0D47A1">'
            f'&#128269; Detekováno <b>{phantom_count}</b> pravděpodobně nezaznamenaných jídel — jistota: '
            f'<b>{phantom_high}&times; vysoká</b> (&gt;{_pm_u}'
            'U + CGM +2,5 za 45 min před bolusem), '
            f'<b>{phantom_medium}&times; střední</b> (&gt;{_pm_u}'
            'U + CGM +1,5 za 60 min před bolusem), '
            f'<b>{phantom_low}&times; nízká</b> (&gt;{_pm_u}'
            'U + CGM +1,0 za 90 min před bolusem)'
            + ((f', <b>{phantom_low_delayed}&times; opožděná absorpce</b> (&gt;{_pm_u}'
                'U, CGM stabilní před bolusem, nárůst +1,5 za 90–180 min po bolusu — tuky/bilkoviny)')
               if phantom_low_delayed > 0 else '')
            # ⭐ D7-7 (6. 10. 2026, K-D6-2, S5-129): výpočet kandidáty NEpřevádí ven,
            # počítá je jako jídelní bolusy (jmenovatel beze změny) ⇒ dřív „Bez techto
            # N kandidatu by podil … byl X % (se vsemi Y %)" → „Kdyby techto N
            # kandidatu byly jidelni bolusy, podil … by byl X % (ted Y %)".
            + f'. Kdyby těchto <b>{phantom_count}</b> kandidátů byly jídelní bolusy, podíl korekčních bolusů by byl '
            f'<b>{_phantom_corr_pct:.0f}%</b> (teď {bb_corr_ratio:.0f}%).</div>'
        )

    # C9 (2026-08-26): `data_from`/`data_to` jsou UTC INSTANTY, ne lokální dny —
    # dřív se z nich ukrajovalo `[:10]`, takže se UTC den vydával za den
    # pacienta (v Praze posun o jeden den; detail viz `_local_day_iso`).
    # `data_to` je EXKLUZIVNÍ konec okna (lokální půlnoc dneška) → poslední
    # ZAHRNUTÝ den je o den dřív (offset -1). Pro pražského uživatele se tím
    # `pto` NEMĚNÍ (dosud vycházelo správně jen náhodou přes posun UTC).
    pfrom = _local_day_iso(data.quality.data_from)
    pto = _local_day_iso(data.quality.data_to, offset_days=-1)
    # C9 (2026-08-26) — OPRAVA AUD8-037: razítko hlavičky bylo v zóně SERVERU
    # (naivní datetime.now() = v Dockeru UTC), zatímco všechny ostatní časy
    # v reportu jdou přes to_local() = zóna pacienta. Report vygenerovaný
    # ve 22:30 pražského letního času tak ukazoval VČEREJŠÍ datum.
    # `now_str` i `today_disp` se počítají z JEDNOHO okamžiku — dřív to byla
    # dvě nezávislá volání now(), která mohla přeskočit půlnoc mezi sebou.
    _now_local = _report_now_local()
    now_str = _now_local.strftime("%d.%m.%Y %H:%M")
    # M215: human-readable Czech date format DD.MM.YYYY
    def _fmt_date_cz(iso_str: str) -> str:
        if not iso_str or len(iso_str) < 10:
            return iso_str
        p = iso_str[:10].split('-')
        return f"{p[2]}.{p[1]}.{p[0]}" if len(p) == 3 else iso_str
    pfrom_disp = _fmt_date_cz(pfrom)
    pto_disp = _fmt_date_cz(pto)
    # M215: today = not in report. C9: tentýž lokální okamžik jako `now_str`
    # (report končí LOKÁLNÍ půlnocí, takže „dnes" musí být lokální den pacienta).
    today_disp = _now_local.strftime("%d.%m.%Y")

    # M150p+M297: Sources icons with day counts
    _badge_s = 'display:inline-flex;align-items:center;gap:4px;background:rgba(255,255,255,0.15);padding:4px 10px;border-radius:20px;font-size:11px'
    sources_html = ""
    if data.quality.has_insulin_data:
        sources_html += f'<span style="{_badge_s}">&#128137; NovoPen 6 NFC</span>'
    # ⭐ 2026-09-09: název CGM z dat reportu (Libre / Dexcom / řetězec přechodu),
    # ⛔ ne natvrdo „FreeStyle Libre 2+" pacientovi s Dexcomem. Jen popisek —
    # do CGM matematiky se nesahá.
    _cgm_hdr_label = (_dsu.get("cgm") or {}).get("source_label") or "FreeStyle Libre 2+"
    sources_html += f'<span style="{_badge_s}">&#128225; {_cgm_hdr_label}</span>'
    if data.quality.has_garmin_data:
        _g_d = max(_dsu.get("stress", {}).get("days", 0), _dsu.get("steps", {}).get("days", 0))
        sources_html += f'<span style="{_badge_s}">&#8986; Garmin CIQ ({_g_d}d)</span>'
    if _dsu.get("heart_rate", {}).get("available"):
        sources_html += f'<span style="{_badge_s}">&#128241; Health Connect ({_dsu["heart_rate"]["days"]}d)</span>'
    if _oura_avail and _oura_days > 0:
        # ⭐ R-1.9 (N-2 / DO-2): počet dní jen za uzavřené dny (řádek „Zdroje"
        # `oura_hrv`); `_oura_days` = n Oura analýzy (okno do dneška) beze změny.
        _oura_zdroje_d_r19 = (_dsu.get("oura_hrv") or {}).get("days", _oura_days)
        sources_html += f'<span style="{_badge_s}">&#128995; Oura Ring ({_oura_zdroje_d_r19}d)</span>'
    if _bp_avail:
        sources_html += f'<span style="{_badge_s}">&#128147; TK ({_bp_data.get("count", 0)}x)</span>'

    # M150p+M166: Overall rating with TBR priority (ADA 2024)
    # ⭐ B18.3 (2. 10. 2026, M-103): nadpis podle KONSENZU — pod 3,0 ≥ 1 %
    # nebo pod 3,9 ≥ 4 % (od 65 let podle Q18 ≥ 1 %, `_tbr1_goal_pct`).
    # Dřív stačilo JEDNO měření pod 3,0 (TBR2 > 0) — 2 měření ze 4 032
    # (0,05 %) dala „Zvýšené hypoglykemické riziko" i při TIR 90 %.
    # Větev „(Dobry TIR, ale) hypo zatez nad cilem" (tbr1 > 4) je tím
    # pohlcená (pod 3,9 ≥ 4 % už je „Zvýšené riziko") ⇒ odstraněna.
    # ⭐ D6-5 a (5. 10. 2026, S5-01, rozhodnutí 1): hlavička bez slovního
    # hodnocení kompenzace. 🪤 Dřív „Vyborna / Dobra / Prijatelna kompenzace"
    # z GMI (< 6,5 / < 7,0) a prahů 85 / 50 % — bez zdroje (GMI se podle B19.1
    # nehodnotí). Teď jen: hypo větev (beze změny podmínky, + cit L4-01),
    # „málo dat" (beze změny), jinak „Cas v rozmezi X % (3,9–10,0) — cil ≥ 70 %
    # splnen / nesplnen" + cit("L4-01"); dvě barvy. Pásmo z konstant STD_TIR_*
    # (strážní test), značka citace MIMO fragment katalogu.
    _std_pasmo_d65 = _carka_d89(f'{STD_TIR_LOW:.1f}&#8211;{STD_TIR_HIGH:.1f}')  # D8-9
    if data.cgm.tbr2_percent >= 1 or tbr1 >= _tbr1_goal_pct:
        overall_rating = "&#9888;&#65039; Zvýšené hypoglykemické riziko" + cit("L4-01")
        overall_color = "#FFCDD2"
    elif _tir_eval is None:
        # ⭐ CL-NEW-03: vlastní cíl bez mezinárodního TIR ⇒ ⛔ žádné „kompenzace".
        overall_rating = "&#9898; Kompenzaci podle TIR nelze hodnotit (chybí mezinárodní TIR)"
        overall_color = "#E0E0E0"
    elif _tir_eval >= 70:
        overall_rating = (f'&#9989; Čas v rozmezí {_cislo_cz_d73(_tir_eval)} % ({_std_pasmo_d65}) '
                          '&#8212; cíl &#8805;&#160;70 % splněn' + cit("L4-01"))
        overall_color = "#C8E6C9"
    else:
        overall_rating = (f'&#10071; Čas v rozmezí {_cislo_cz_d73(_tir_eval)} % ({_std_pasmo_d65}) '
                          '&#8212; cíl &#8805;&#160;70 % nesplněn' + cit("L4-01"))
        overall_color = "#FFE082"

    fmt_from = pfrom
    fmt_to = pto

    def mc(val, lo, hi):
        return "green" if lo <= val <= hi else "orange" if abs(val - (lo + hi) / 2) < hi else "red"

    # ⭐ CL-NEW-03: vlastní cíl ⇒ neutrální modrá (bez hodnocení).
    # ⭐ D7-2 (S5-25): pod 70 % žlutá karta (třída `yellow`, dřív `red`).
    tir_cls = ("green" if tir >= 70 else "yellow") if _tir_is_standard else "blue"
    gmi_cls = "blue"  # ⭐ B19.1: GMI bez hodnocení (dřív zelená < 7 / oranžová < 8 / červená)
    cv_cls = "green" if data.cgm.cv_percent <= 36 else "yellow"  # ⭐ O-1.2 (K-D78-3): dřív "red"
    sens_cls = "green" if data.cgm.sensor_active_percent >= 70 else "orange"
    # ⭐ B21.2 (2. 10. 2026, M-117): pokrytí se měří ČASEM ⇒ noc jen z 15min
    # historie se počítá jako pokrytá. ⛔ Nic nezmizí potichu — kolik času je
    # jen z ŘÍDKÝCH dat (čtení po 10 a více min), report řekne zvlášť.
    _sparse_pct = data.cgm.sparse_time_percent
    _sparse_html = (
        f'<br>Z toho čas jen z řídkých dat (čtení po 10 a více min): {_sparse_pct:.0f} %'
        if _sparse_pct is not None and _sparse_pct >= 0.5 else ''
    )

    # ⭐ O-1.6 (6. 10. 2026, CL-NEW-03): denní TIR je za cílem PACIENTA
    # (export_report daily_tir / daily_profiles počítá s tir_low/tir_high
    # profilu). Práh 70 % (ADA) platí jen pro mezinárodní 3,9–10,0 ⇒ při
    # vlastním cíli jedna neutrální barva (#607D8B), bez hodnocení. Šedá
    # „neúplná data" zůstává. Standardní cíl: výstup beze změny (bajt po bajtu).
    if _tir_is_standard:
        _o16_karta_tc_js = (f"d.tir_percent>={TIR_CIL_PCT_D72}?'#4CAF50'"
                            f":'{TIR_NESPLNUJE_BARVA_D72}'")
        _o16_graf_tir_js = (f"x.tir_percent>={TIR_CIL_PCT_D72}?'rgba(56,142,60,.8)'"
                            f":'rgba(249,168,37,.8)'")
    else:
        _o16_karta_tc_js = f"'{NEUTRALNI_RAMECEK_D73}'"
        _o16_graf_tir_js = "'rgba(96,125,139,.8)'"  # = NEUTRALNI_RAMECEK_D73 #607D8B
    # ⭐ O-1.6: legenda „Jak cist denni kartu" (vzorová karta + řádek o pruhu)
    # musí odpovídat barvě pruhu — při vlastním cíli bez „zelena / zluta".
    if _tir_is_standard:
        _o16_pruh_vzor_barva = "#4CAF50"
        _o16_pruh_legenda = (
            '<span style="display:inline-block;width:30px;height:4px;background:linear-gradient(to right,#4CAF50,#4CAF50);vertical-align:middle;margin-right:4px"></span>'
            f' Barevný pruh = TIR vizuálně: zelená = cíl &#8805;&#160;{TIR_CIL_PCT_D72} % splněn, žlutá = nesplněn')
    else:
        _o16_pruh_vzor_barva = NEUTRALNI_RAMECEK_D73
        _o16_pruh_legenda = (
            f'<span style="display:inline-block;width:30px;height:4px;background:{NEUTRALNI_RAMECEK_D73};vertical-align:middle;margin-right:4px"></span>'
            ' Barevný pruh = TIR vizuálně, jedna barva: vlastní cíl, bez normy')
    # ⭐ R-1.5 (6. 10. 2026, DO-8): legenda „Denni profily CGM" — lékařská
    # zpráva: „hranice ciloveho rozmezi pacienta" (dřív „VASEHO"); při vlastním
    # cíli bez slov „zelena / cervena / oranzova" (barvy čar a pásma v grafu
    # beze změny — jen text legendy).
    if _tir_is_standard:
        _r15_dp_uvod = (
            'Každý ctvereček zobrazuje průběh glykem. za jeden den (00:00-24:00). Zelená zóna = cílové rozmezí '
            f'{_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)}')
        _r15_dp_cary = (
            'Průběh glykem. 00:00-24:00. Vodorovné čáry = hranice cílového rozmezí pacienta: dolní '
            f'<strong>{_cislo_cz_d73(_tir_low_html)}</strong> (červená) a horní <strong>{_cislo_cz_d73(_tir_high_html)}</strong> '
            'mmol/L (oranžová). Stejné hodnoty se používají pro výpočet TIR v záhlaví karty.')
    else:
        _r15_dp_uvod = (
            'Každý ctvereček zobrazuje průběh glykem. za jeden den (00:00-24:00). Cílové rozmezí pacienta '
            f'{_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)}')
        _r15_dp_cary = (
            'Průběh glykem. 00:00-24:00. Vodorovné čáry = hranice cílového rozmezí pacienta (dolní / horní): '
            f'<strong>{_cislo_cz_d73(_tir_low_html)}</strong> / <strong>{_cislo_cz_d73(_tir_high_html)}</strong> '
            'mmol/L. Stejné hodnoty se používají pro výpočet TIR v záhlaví karty.')

    # #192: self-host Chart.js když je vendorováno (jinak CDN fallback — bez regrese).
    chart_lib_tags = _chart_lib_script_tags()
    # ⭐ R2-11 (29. 10. 2026): JS denních karet — čísla do VIDITELNÉHO textu
    # (Ø glykémie, TIR %, bolus „4,0U", popisky os) podle jazyka reportu;
    # data grafu, CSS šířky a geometrie dál s tečkou. Jen formát.
    _r211_nc_js = ("const nc=v=>v==null?'':String(v).replace('.',',');"
                   if _DESETINNA_CARKA_D89.get() else "const nc=v=>v==null?'':String(v);")
    chart_script = "" if for_pdf else f"""
{chart_lib_tags}
<script>
// Register annotation plugin FIRST
if(window.ChartAnnotation){{Chart.register(window.ChartAnnotation);}}
// AGP
(function(){{const d={agp_json};if(!d||!d.length)return;const l=d.map(x=>{{const h=Math.floor(x.hour_minute);return h%3===0&&(x.hour_minute-h)<0.02?h+':00':''}});const ha={{}};d.forEach((x,i)=>{{if(x.p5!=null&&x.p5<3.9){{ha['hypo_'+i]={{type:'point',xValue:i,yValue:x.p5,radius:2,backgroundColor:'rgba(198,40,40,0.7)',borderColor:'#C62828',borderWidth:1}}}}}});ha['hypo_line']={{type:'line',yMin:3.9,yMax:3.9,borderColor:'rgba(198,40,40,0.4)',borderWidth:1,borderDash:[4,4],label:{{display:true,content:'3.9',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'#C62828',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'start'}}}};new Chart(document.getElementById('agp'),{{type:'line',data:{{labels:l,datasets:[{{label:'5-95%',data:d.map(x=>x.p95),borderColor:'transparent',backgroundColor:'rgba(187,222,251,0.4)',fill:'+1',pointRadius:0,tension:.4}},{{label:'_p5',data:d.map(x=>x.p5),borderColor:'transparent',fill:false,pointRadius:0,tension:.4}},{{label:'25-75%',data:d.map(x=>x.p75),borderColor:'transparent',backgroundColor:'rgba(25,118,210,0.3)',fill:'+1',pointRadius:0,tension:.4}},{{label:'_p25',data:d.map(x=>x.p25),borderColor:'transparent',fill:false,pointRadius:0,tension:.4}},{{label:'Median (50%)',data:d.map(x=>x.p50),borderColor:'#0D47A1',borderWidth:2.5,pointRadius:0,tension:.4,fill:false}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{labels:{{filter:i=>!i.text.startsWith('_')}}}},annotation:{{annotations:ha}}}},scales:{{x:{{ticks:{{maxTicksLimit:8,font:{{size:10}}}}}},y:{{min:2,max:16,title:{{display:true,text:'mmol/L'}},ticks:{{stepSize:2}}}}}}}}}});}})();
// TIR
(function(){{const d={dtir_json};if(!d||!d.length)return;new Chart(document.getElementById('tir'),{{type:'bar',data:{{labels:d.map(x=>x.date.substring(5)),datasets:[{{data:d.map(x=>x.tir_percent),backgroundColor:d.map(x=>{_o16_graf_tir_js}),borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{min:0,max:100,ticks:{{callback:v=>v+'%'}}}}}}}}}});}})();
// TDD
(function(){{const d={dtdd_json};if(!d||!d.length)return;new Chart(document.getElementById('tdd'),{{type:'bar',data:{{labels:d.map(x=>x.date.substring(5)),datasets:[{{data:d.map(x=>x.tdd),backgroundColor:'rgba(106,27,154,.7)',borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{ticks:{{callback:v=>v+'U'}}}}}}}}}});}})();
// M150i: Stress scatter
(function(){{const p={stress_pairs_json};if(!p||p.length<5)return;const c=document.getElementById('stressChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'scatter',data:{{datasets:[{{data:p.map(x=>({{x:x.stress,y:(x.tir!==undefined?x.tir:x.cgm)}})),backgroundColor:'rgba(84,110,122,.6)',pointRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{x:{{min:0,max:100,title:{{display:true,text:'Stres (Garmin), denní průměr'}}}},y:{{min:0,max:100,title:{{display:true,text:'% času v mezinárodním rozmezí'}}}}}}}}}});}})();
// M150i: Wellness
(function(){{const w={wellness_json};if(!w||!w.length)return;const c=document.getElementById('wellnessChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'bar',data:{{labels:w.map(x=>x.date.substring(5)),datasets:[{{data:w.map(x=>x.score==null?[0,100]:x.score),backgroundColor:w.map(x=>x.score==null?(x.is_red_flag?'{WL_SLOUPEC_BEZ_HODNOCENI_HYPO_D76}':'{WL_SLOUPEC_BEZ_HODNOCENI_D76}'):x.is_red_flag?'{WL_SLOUPEC_OZNACENY_D76}':'{WL_SLOUPEC_D76}'),borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:ctx=>{{const d=w[ctx.dataIndex];return d.score==null?('Bez hodnocení (pokrytí CGM '+(d.coverage_pct==null?'?':d.coverage_pct)+' %)'+(d.severe_hypo_in_data?' — hodnota pod 3,0 mmol/L':'')):String(d.score)}}}}}}}},scales:{{y:{{min:0,max:100}}}}}}}});}})();
// M150m: Sleep scatter
(function(){{const p={sleep_pairs_json};if(!p||p.length<3)return;const c=document.getElementById('sleepChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'scatter',data:{{datasets:[{{data:p.map(x=>({{x:x.sleep_hours,y:x.morning_cgm}})),backgroundColor:'rgba(25,118,210,.5)',pointRadius:6}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:ctx=>`${{ctx.parsed.x}}h spánku → ${{ctx.parsed.y}} mmol/L`}}}}}},scales:{{x:{{min:3,max:12,title:{{display:true,text:'Délka spánku (h)'}}}},y:{{min:3,max:12,title:{{display:true,text:'Ranní glykem. (mmol/L)'}}}}}}}}}});}})();
// M150n: Bolus timing histogram
(function(){{const bt={bt_json};if(!bt)return;const c=document.getElementById('bolusTimingChart');if(!c)return;const labels=['< -30 min','-30 až -15 min','-15 až 0 min','0 až +10 min','+10 až +30 min','> +30 min'];const values=[bt.very_early||0,bt.early||0,bt.optimal||0,bt.with_meal||0,bt.late||0,bt.very_late||0];const colors='rgba(84,110,122,0.7)';new Chart(c.getContext('2d'),{{type:'bar',data:{{labels:labels,datasets:[{{label:'Počet jídel',data:values,backgroundColor:colors,borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{beginAtZero:true,ticks:{{stepSize:1,font:{{size:10}}}},title:{{display:true,text:'Počet jídel',font:{{size:11}}}}}},x:{{ticks:{{font:{{size:9}}}}}}}}}}}});}})();
// M150o: BB Timeline
(function(){{const bb={bb_timeline_json};if(!bb||bb.length<3)return;const c=document.getElementById('bbTimelineChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'line',data:{{labels:bb.map(d=>d.ts.substring(5,13)),datasets:[{{label:'Body Battery %',data:bb.map(d=>d.bb),borderColor:'#1565C0',backgroundColor:'rgba(21,101,192,0.1)',fill:true,borderWidth:1.5,pointRadius:0,tension:0.3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},annotation:{{annotations:{{lowBB:{{type:'line',yMin:{BB_NIZKY_PRAH_D76},yMax:{BB_NIZKY_PRAH_D76},borderColor:'rgba(96,125,139,0.5)',borderWidth:1,borderDash:[4,4],label:{{display:true,content:'BB < {BB_NIZKY_PRAH_D76}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'{NEUTRALNI_RAMECEK_D73}',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}}}}}}},scales:{{y:{{min:0,max:100,title:{{display:true,text:'Body Battery %',font:{{size:11}}}},ticks:{{font:{{size:10}}}}}},x:{{ticks:{{maxTicksLimit:14,font:{{size:9}}}}}}}}}}}});}})();
// M286: Oura HRV + temperature trend chart
(function(){{const od={_oura_daily_json};if(!od||od.length<5)return;const c=document.getElementById('ouraChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'line',data:{{labels:od.map(d=>d.date.substring(5)),datasets:[{{label:'HRV (ms)',data:od.map(d=>d.hrv),borderColor:'#5C6BC0',backgroundColor:'rgba(92,107,192,0.1)',fill:true,borderWidth:2,pointRadius:2,tension:.3,yAxisID:'y'}},{{label:'Teplota (°C)',data:od.map(d=>d.temp_dev),borderColor:'#E53935',backgroundColor:'rgba(229,57,53,0.08)',fill:true,borderWidth:2,pointRadius:2,tension:.3,yAxisID:'y1'}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:true,position:'top',labels:{{font:{{size:10}},usePointStyle:true}}}},annotation:{{annotations:{{}}}}}},scales:{{y:{{position:'left',title:{{display:true,text:'HRV (ms)',font:{{size:10}},color:'#5C6BC0'}},ticks:{{font:{{size:9}},color:'#5C6BC0'}}}},y1:{{position:'right',title:{{display:true,text:'Teplota (°C)',font:{{size:10}},color:'#E53935'}},ticks:{{font:{{size:9}},color:'#E53935'}},grid:{{display:false}}}},x:{{ticks:{{font:{{size:9}}}}}}}}}}}});}})();
// M299: Morning Strain Score bar chart
(function(){{const ms={_ms_daily_json};if(!ms||ms.length<5)return;const c=document.getElementById('strainChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'bar',data:{{labels:ms.map(d=>d.date.substring(5)),datasets:[{{label:'Strain Score',data:ms.map(d=>d.score),backgroundColor:'rgba(96,125,139,0.7)',borderRadius:3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},annotation:{{annotations:{{prah:{{type:'line',yMin:{STRAIN_PRAH_D76},yMax:{STRAIN_PRAH_D76},borderColor:'rgba(96,125,139,0.5)',borderWidth:1,borderDash:[4,4],label:{{display:true,content:'{STRAIN_PRAH_D76}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'{NEUTRALNI_RAMECEK_D73}',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}}}}}}},scales:{{y:{{min:0,max:100,ticks:{{font:{{size:9}}}},title:{{display:true,text:'Strain Score',font:{{size:10}}}}}},x:{{ticks:{{font:{{size:9}}}}}}}}}}}});}})();
// M296: Blood Pressure trend chart (systolic + diastolic with ADA threshold)
(function(){{const bp={_bp_readings_json};if(!bp||bp.length<3)return;const c=document.getElementById('bpTrendChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'line',data:{{labels:bp.map(d=>d.date.substring(5,10)),datasets:[{{label:'Systolický (mmHg)',data:bp.map(d=>d.systolic),borderColor:'#C62828',backgroundColor:'rgba(198,40,40,0.08)',fill:false,borderWidth:2,pointRadius:3,pointBackgroundColor:'#C62828',tension:.3}},{{label:'Diastolický (mmHg)',data:bp.map(d=>d.diastolic),borderColor:'#1565C0',backgroundColor:'rgba(21,101,192,0.08)',fill:false,borderWidth:2,pointRadius:3,pointBackgroundColor:'#1565C0',tension:.3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:true,position:'top',labels:{{font:{{size:10}},usePointStyle:true}}}},annotation:{{annotations:{{{_tk_anot_o15}}}}}}},scales:{{y:{{title:{{display:true,text:'mmHg',font:{{size:10}}}},ticks:{{font:{{size:9}}}},suggestedMin:50,suggestedMax:160}},x:{{ticks:{{font:{{size:9}},maxTicksLimit:12}}}}}}}}}});}})();
// M321: HbA1c trend chart (line, ADA <7% target)
(function(){{const d={_hba1c_readings_json};if(!d||d.length<2)return;const c=document.getElementById('hba1cTrendChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'line',data:{{labels:d.map(x=>x.date.substring(0,10)),datasets:[{{label:'HbA1c (%)',data:d.map(x=>x.value),borderColor:'#7B1FA2',backgroundColor:'rgba(123,31,162,0.08)',fill:true,borderWidth:2,pointRadius:3,pointBackgroundColor:'#7B1FA2',tension:.3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},annotation:{{annotations:{{{_hba1c_anot_o15}}}}}}},scales:{{y:{{title:{{display:true,text:'%',font:{{size:10}}}},ticks:{{font:{{size:9}}}},suggestedMin:5,suggestedMax:9}},x:{{ticks:{{font:{{size:9}},maxTicksLimit:12}}}}}}}}}});}})();
// M321: Weight trend chart (line, kg)
(function(){{const d={_weight_readings_json};if(!d||d.length<2)return;const c=document.getElementById('weightTrendChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'line',data:{{labels:d.map(x=>x.date.substring(0,10)),datasets:[{{label:'Hmotnost (kg)',data:d.map(x=>x.value),borderColor:'#1565C0',backgroundColor:'rgba(21,101,192,0.08)',fill:true,borderWidth:2,pointRadius:3,pointBackgroundColor:'#1565C0',tension:.3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{title:{{display:true,text:'kg',font:{{size:10}}}},ticks:{{font:{{size:9}}}}}},x:{{ticks:{{font:{{size:9}},maxTicksLimit:12}}}}}}}}}});}})();
// M321: BMI trend chart (line, kg/m2 with WHO 25 line)
(function(){{const d={_bmi_readings_json};if(!d||d.length<2)return;const c=document.getElementById('bmiTrendChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'line',data:{{labels:d.map(x=>x.date.substring(0,10)),datasets:[{{label:'BMI',data:d.map(x=>x.value),borderColor:'#00695C',backgroundColor:'rgba(0,105,92,0.08)',fill:true,borderWidth:2,pointRadius:3,pointBackgroundColor:'#00695C',tension:.3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},annotation:{{annotations:{{{_bmi_anot_o15}}}}}}},scales:{{y:{{title:{{display:true,text:'kg/m2',font:{{size:10}}}},ticks:{{font:{{size:9}}}}}},x:{{ticks:{{font:{{size:9}},maxTicksLimit:12}}}}}}}}}});}})();
// M150o: Activity × CGM scatter
(function(){{const pairs={act_pairs_json};if(!pairs||pairs.length<3)return;const c=document.getElementById('activityChart');if(!c)return;new Chart(c.getContext('2d'),{{type:'scatter',data:{{datasets:[{{label:'Kroky x CGM',data:pairs.map(p=>({{x:p.steps,y:p.avg_cgm}})),backgroundColor:'rgba(56,142,60,0.5)',pointRadius:6}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:ctx=>`${{ctx.parsed.x.toLocaleString()}} kroků → ${{ctx.parsed.y}} mmol/L`}}}}}},scales:{{x:{{title:{{display:true,text:'Počet kroků za den',font:{{size:11}}}},ticks:{{font:{{size:10}},callback:v=>v>=1000?(v/1000).toFixed(0)+'k':v}}}},y:{{min:3,max:12,title:{{display:true,text:'Průměrná glykem. (mmol/L)',font:{{size:11}}}},ticks:{{font:{{size:10}}}}}}}}}}}});}})();
// M150q: Trend analysis
(function(){{const m={monthly_json};if(!m||m.length===0)return;const wd=m.filter(x=>x.has_data);if(wd.length<2)return;const lb=m.map(x=>x.month_label);
const tc=document.getElementById('trendTirChart');if(tc){{new Chart(tc.getContext('2d'),{{type:'bar',data:{{labels:lb,datasets:[{{label:'TIR %',data:m.map(x=>x.has_data?x.tir:null),backgroundColor:m.map(x=>!x.has_data?'rgba(200,200,200,0.3)':x.low_coverage?'rgba(158,158,158,0.3)':x.tir>={TIR_CIL_PCT_D72}?'rgba(56,142,60,0.7)':'rgba(249,168,37,0.8)'),borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:ctx=>{{const d=m[ctx.dataIndex];if(!d.has_data)return'Bez dat';const cov=d.coverage_pct?` (pokrytí: ${{d.coverage_pct}}%)`:'';return d.low_coverage?`TIR: ${{d.tir}}% — nedostatek dat${{cov}}`:`TIR: ${{d.tir}}%${{cov}}`}}}}}},annotation:{{annotations:{{target:{{type:'line',yMin:70,yMax:70,borderColor:'#4CAF50',borderWidth:1.5,borderDash:[5,5],label:{{display:true,content:'Cíl 70%',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'#2E7D32',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'end'}}}}}}}}}},scales:{{y:{{min:0,max:100,ticks:{{callback:v=>v+'%',font:{{size:10}}}}}},x:{{ticks:{{font:{{size:10}}}}}}}}}}}});}}
const gc=document.getElementById('trendGmiChart');if(gc){{new Chart(gc.getContext('2d'),{{type:'line',data:{{labels:lb,datasets:[{{data:m.map(x=>x.has_data?x.gmi:null),borderColor:'#7B1FA2',backgroundColor:'rgba(123,31,162,0.1)',fill:true,borderWidth:2,pointRadius:4,tension:.3,spanGaps:false}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{ticks:{{callback:v=>v+'%',font:{{size:9}}}}}},x:{{ticks:{{font:{{size:9}}}}}}}}}}}});}}
const cc=document.getElementById('trendCvChart');if(cc){{new Chart(cc.getContext('2d'),{{type:'line',data:{{labels:lb,datasets:[{{data:m.map(x=>x.has_data?x.cv:null),borderColor:'#E65100',backgroundColor:'rgba(230,81,0,0.1)',fill:true,borderWidth:2,pointRadius:4,tension:.3,spanGaps:false}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},annotation:{{annotations:{{target:{{type:'line',yMin:36,yMax:36,borderColor:'rgba(198,40,40,0.5)',borderWidth:1,borderDash:[4,4]}}}}}}}},scales:{{y:{{ticks:{{callback:v=>v+'%',font:{{size:9}}}}}},x:{{ticks:{{font:{{size:9}}}}}}}}}}}});}}
}})();
// M150l+M150r: Daily profiles with dose annotations
(function(){{const ps={daily_profs_json};if(!ps||!ps.length)return;const g=document.getElementById('dailyGrid');if(!g)return;{_r211_nc_js}ps.forEach((d,i)=>{{const c=document.createElement('div');c.className='dc'+(d.low_coverage?' lowcov':'')+(d.has_severe_hypo?' shypo':d.has_hypo?' hypo':'');const rf=d.has_severe_hypo&&!d.low_coverage;const tc=d.low_coverage?'#9E9E9E':{_o16_karta_tc_js};const rc=d.coverage_pct>=70?'#2E7D32':d.coverage_pct>=35?'#FF9800':'#F44336';c.innerHTML=`<div class="dch${{rf?' rf':''}}"><span style="font-weight:700">${{d.day_name}} ${{d.date_label}}</span><span title="TIR = čas v cílovém rozmezí {_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)} mmol/L">TIR: <strong style="color:${{d.low_coverage?'#9E9E9E':tc}}">${{nc(d.tir_percent)}}%${{d.low_coverage?'*':''}}</strong></span></div><div class="dcw"><canvas id="dp${{i}}"></canvas></div><div style="padding:3px 6px;font-size:9px;color:#555;background:#f8f9fc;border-top:1px solid #eee;display:flex;justify-content:space-between"><span title="Průměrná glykemie za tento den">Ø <strong>${{nc(d.avg_glucose)}}</strong> mmol/L</span><span title="Počet CGM měření za den (maximum = ${{d.expected_readings}} = 100% pokrytí senzoru)" style="color:${{rc}}">&#128225; ${{d.reading_count}}/${{d.expected_readings}}</span></div><div style="padding:2px 6px 3px;font-size:8px;color:#888;display:flex;gap:6px;border-top:1px solid #f0f0f0">${{d.has_hypo?'<span style="color:#C62828">&#9888;&#65039; hypo</span>':d.low_without_episode?'<span style="color:#F57F17">krátce pod 3,9 (bez epizody)</span>':(d.low_coverage?'<span style="color:#9E9E9E">neúplná data &#8212; hypo nelze vyloučit</span>':'<span style="color:{NEUTRALNI_TEXT_D73}">&#10003; bez hypo</span>')}}${{d.dose_points.length>0?`<span>&#128137; ${{d.dose_points.length}} dávek</span>`:''}}</div>${{d.m249_warning?`<div style="padding:2px 6px;font-size:7px;color:{NEUTRALNI_TEXT_D73};background:{NEUTRALNI_POZADI_D73};border-top:1px solid {NEUTRALNI_RAMECEK_D73}">Bolus ${{nc(d.m249_warning.bolus_amount)}}U ${{d.m249_warning.bolus_time}}; hypo ${{d.m249_warning.hypo_time}} (souvislost, ne příčina)</div>`:''}}<div class="dtb"><div class="dtf" style="width:${{d.tir_percent}}%;background:${{tc}}"></div></div>${{d.low_coverage?('<div style="padding:2px 6px 3px;font-size:8px;color:#9E9E9E;background:#FAFAFA;border-top:1px dashed #e0e0e0">* Neúplná data ('+d.reading_count+'/'+d.expected_readings+')</div>'):''}}`;g.appendChild(c);const cv=document.getElementById('dp'+i);if(!cv||!d.cgm_points.length)return;const da={{}};if(d.dose_points&&d.dose_points.length){{d.dose_points.forEach((dp,di)=>{{da['dose_'+di]={{type:'line',xMin:dp.x,xMax:dp.x,borderColor:dp.type==='rapid'?'rgba(255,152,0,0.9)':'rgba(156,39,176,0.7)',borderWidth:1.5,label:{{display:dp.amount>=4,content:nc(dp.amount)+'U',font:{{size:7}},color:'#E65100',position:'start',backgroundColor:'rgba(255,255,255,0.8)',padding:2}}}}}});}};const ds=[{{data:d.cgm_points.map(p=>({{x:p.x,y:p.y}})),borderColor:'#1565C0',borderWidth:1.5,pointRadius:0,tension:.3,fill:false,yAxisID:'y'}}];const sc={{x:{{type:'linear',min:0,max:1440,display:true,ticks:{{stepSize:360,font:{{size:7}},color:'#aaa',callback:v=>{{const h=Math.floor(v/60);return h%6===0?h+'h':''}}}},grid:{{display:false}},border:{{display:false}}}},y:{{min:2,max:14,display:true,position:'left',afterBuildTicks:a=>{{a.ticks=[{{value:{_tir_low_html:.1f}}},{{value:{_tir_high_html:.1f}}}]}},ticks:{{font:{{size:7}},color:'#aaa',callback:v=>nc(v.toFixed(1))}},grid:{{display:true,color:ctx=>ctx.tick.value<={_tir_low_html:.1f}?'rgba(239,83,80,0.3)':'rgba(251,140,0,0.2)'}},border:{{display:false}}}}}};if(d.iob_points&&d.iob_points.length>=3){{const mx=Math.max(...d.iob_points.map(p=>p.y))+0.5;ds.push({{data:d.iob_points.map(p=>({{x:p.x,y:p.y}})),borderColor:'rgba(249,115,22,0.7)',borderWidth:1,borderDash:[3,3],pointRadius:0,tension:.3,fill:false,yAxisID:'y1'}});sc.y1={{min:0,max:mx,display:true,position:'right',ticks:{{font:{{size:6}},color:'#F97316',callback:v=>nc(v.toFixed(1))}},grid:{{display:false}},border:{{display:false}}}}}};new Chart(cv.getContext('2d'),{{type:'line',data:{{datasets:ds}},options:{{responsive:false,animation:false,plugins:{{legend:{{display:false}},tooltip:{{enabled:false}},annotation:{{annotations:da}}}},scales:sc}}}});}});}})();
// M159/M250: IOB × CGM dual-axis chart (bar IOB + line CGM)
(function(){{const ib={avg_iob_hourly_json};if(!ib||ib.length<3)return;const cv=document.getElementById('avgIobChart');if(!cv)return;const ds=[{{type:'bar',label:'IOB (U)',data:ib.map(d=>d.avg_iob),backgroundColor:'rgba(249,115,22,0.6)',borderRadius:3,yAxisID:'y',order:2}}];const hasCgm=ib.some(d=>d.avg_cgm!=null);if(hasCgm){{ds.push({{type:'line',label:'CGM (mmol/L)',data:ib.map(d=>d.avg_cgm),borderColor:'#2E7D32',backgroundColor:'rgba(46,125,50,0.08)',borderWidth:2,pointRadius:3,pointBackgroundColor:'#2E7D32',tension:.3,fill:true,yAxisID:'y1',order:1}});}};const sc={{y:{{beginAtZero:true,position:'left',title:{{display:true,text:'IOB (U)',font:{{size:10}},color:'#E65100'}},ticks:{{font:{{size:9}},color:'#E65100'}},grid:{{display:true,color:'rgba(0,0,0,0.04)'}}}},x:{{ticks:{{font:{{size:9}}}}}}}};if(hasCgm){{sc.y1={{position:'right',min:3,max:14,title:{{display:true,text:'CGM (mmol/L)',font:{{size:10}},color:'#2E7D32'}},ticks:{{font:{{size:9}},color:'#2E7D32'}},grid:{{display:false}}}}}};new Chart(cv.getContext('2d'),{{type:'bar',data:{{labels:ib.map(d=>d.hour+'h'),datasets:ds}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:hasCgm,position:'top',labels:{{font:{{size:10}},usePointStyle:true,padding:8}}}},tooltip:{{callbacks:{{label:ctx=>{{const d=ib[ctx.dataIndex];if(ctx.dataset.label.startsWith('IOB'))return'IOB: '+d.avg_iob+' U';if(ctx.dataset.label.startsWith('CGM'))return d.avg_cgm!=null?'CGM: '+d.avg_cgm+' mmol/L':'—';return ctx.formattedValue}}}}}}}},scales:sc}}}});}})();
// M163: ISF bar chart
(function(){{const ib={isf_blocks_json};if(!ib||!ib.length)return;const cv=document.getElementById('isfBarChart');if(!cv)return;const cc={{"high":"#4CAF50","medium":"#FF9800","low":"#9E9E9E"}};new Chart(cv.getContext('2d'),{{type:'bar',data:{{labels:ib.map(b=>b.block),datasets:[{{label:'ISF (mmol/L/U)',data:ib.map(b=>b.avg_isf),backgroundColor:ib.map(b=>cc[b.confidence]||'#9E9E9E'),borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:ctx=>{{const b=ib[ctx.dataIndex];return[`ISF: ${{b.avg_isf}} mmol/L/U`,`Rozsah: ${{b.min_isf}} — ${{b.max_isf}}`,`Vzorků: ${{b.sample_count}} (${{b.confidence}})`]}}}}}}}},scales:{{y:{{beginAtZero:true,title:{{display:true,text:'ISF (mmol/L / U)',font:{{size:10}}}},ticks:{{font:{{size:9}}}}}},x:{{ticks:{{font:{{size:10}}}}}}}}}}}});}})();
// M195: Eating window bar chart
(function(){{const d={_ew_daily_json};const cv=document.getElementById('ewChart');if(!cv||!d||!d.length)return;const lh=d.map(x=>x.last_meal_hour);const cil={_ew_cil_js};const bg=lh.map(h=>(cil!==null&&h>cil)?'rgba(230,81,0,0.75)':'rgba(120,144,156,0.75)');new Chart(cv.getContext('2d'),{{type:'bar',data:{{labels:d.map(x=>x.date),datasets:[{{label:'Poslední jídlo',data:lh,backgroundColor:bg,borderRadius:3}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}},annotation:{{annotations:(cil===null?{{}}:{{goal:{{type:'line',yMin:cil,yMax:cil,borderColor:'rgba(230,81,0,0.8)',borderWidth:2,borderDash:[5,4],label:{{display:true,content:'{_ew_cil_lbl}',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'#E65100',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'start'}}}}}})}}}},scales:{{y:{{min:10,max:24,title:{{display:true,text:'Hodina',font:{{size:10}}}},ticks:{{stepSize:2,font:{{size:9}},callback:v=>v+':00'}}}},x:{{ticks:{{maxTicksLimit:14,font:{{size:9}},maxRotation:60,minRotation:45,autoSkip:true}}}}}}}}}});}})();
// M161: Meal fingerprint scatter plot (D6-4a S5-19: one neutral colour, groups by point style; D7-4 S5-53: groups named by AUC band, no grading)
(function(){{const ma={meal_auc_json};if(!ma||ma.length<3)return;const cv=document.getElementById('mealScatter');if(!cv)return;const ds=[{{label:'{_sc_l_good_d74}',data:ma.filter(m=>m.icr_quality==='good').map(m=>({{x:m.auc_value,y:m.peak_value||0}})),backgroundColor:'#5C6BC0',pointStyle:'circle',pointRadius:ma.filter(m=>m.icr_quality==='good').map(m=>m.bolus_u?Math.min(15,Math.max(5,m.bolus_u*2)):8)}},{{label:'{_sc_l_mod_d74}',data:ma.filter(m=>m.icr_quality==='moderate').map(m=>({{x:m.auc_value,y:m.peak_value||0}})),backgroundColor:'#5C6BC0',pointStyle:'triangle',pointRadius:ma.filter(m=>m.icr_quality==='moderate').map(m=>m.bolus_u?Math.min(15,Math.max(5,m.bolus_u*2)):8)}},{{label:'{_sc_l_poor_d74}',data:ma.filter(m=>m.icr_quality==='poor').map(m=>({{x:m.auc_value,y:m.peak_value||0}})),backgroundColor:'#5C6BC0',pointStyle:'rect',pointRadius:ma.filter(m=>m.icr_quality==='poor').map(m=>m.bolus_u?Math.min(15,Math.max(5,m.bolus_u*2)):8)}},{{label:'Bez dat bolusu',data:ma.filter(m=>!m.icr_quality).map(m=>({{x:m.auc_value,y:m.peak_value||0}})),backgroundColor:'#94a3b8',pointRadius:8}}];const nn=ma.map(m=>m.meal_name);new Chart(cv.getContext('2d'),{{type:'scatter',data:{{datasets:ds.filter(d=>d.data.length>0)}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:true,position:'bottom',labels:{{font:{{size:10}},usePointStyle:true}}}},tooltip:{{callbacks:{{label:ctx=>{{const i=ctx.dataIndex;const q=ctx.dataset.label;const d=ctx.dataset.data[i];const src=ma.filter(m=>{{const qm=m.icr_quality||(q==='Bez dat bolusu'?null:'x');return(q==='{_sc_l_good_d74}'&&m.icr_quality==='good')||(q==='{_sc_l_mod_d74}'&&m.icr_quality==='moderate')||(q==='{_sc_l_poor_d74}'&&m.icr_quality==='poor')||(q==='Bez dat bolusu'&&!m.icr_quality)}})[i];if(!src)return`AUC:${{d.x}} Peak:${{d.y}}`;return[src.meal_name,`AUC: ${{src.auc_value}}`,`Peak: ${{src.peak_value}} mmol/L`,src.bolus_u?`Bolus: ${{src.bolus_u}}U`:'Bez bolusu',src.effective_icr?`ICR: ${{src.effective_icr}}`:''];}}}}}},annotation:{{annotations:{{auc200:{{type:'line',xMin:200,xMax:200,borderColor:'rgba(150,150,150,0.5)',borderWidth:1,borderDash:[4,4],label:{{display:true,content:'AUC 200',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'#555',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'start'}}}},auc500:{{type:'line',xMin:500,xMax:500,borderColor:'rgba(150,150,150,0.5)',borderWidth:1,borderDash:[4,4],label:{{display:true,content:'AUC 500',font:{{size:11,weight:'bold'}},color:'#fff',backgroundColor:'#555',padding:{{top:2,bottom:2,left:5,right:5}},borderRadius:3,position:'start'}}}}}}}}}},scales:{{x:{{title:{{display:true,text:'AUC (plocha pod křivkou)',font:{{size:11}}}},ticks:{{font:{{size:10}}}}}},y:{{title:{{display:true,text:'Peak glykemie (mmol/L)',font:{{size:11}}}},ticks:{{font:{{size:10}}}}}}}}}}}});}})();
</script>"""

    # M186/M189: Root cause summary counts from hypo events
    _rc_counts: dict = {}
    for _hev in hypo_events[:10]:
        _rc = _hev.get("root_cause", "Nezjistena")
        _rc_counts[_rc] = _rc_counts.get(_rc, 0) + 1
    stacking_caused_hypo_count = _rc_counts.get("Stacking", 0)
    _nezjistena_count = _rc_counts.get("Nezjistena", 0)
    _overcorrection_count = _rc_counts.get("Overcorrection", 0)
    _fyzicka_count = _rc_counts.get("Fyzicka zatez", 0)
    _if_lacneni_count = _rc_counts.get("Prodlouzene lacneni (IF)", 0)  # M214
    _m241_tail_count = _rc_counts.get("Pravdepodobne tail efekt (nezaznam. jidlo)", 0)  # M241
    _m241_corr_count = _rc_counts.get("Pravdepodobne korekce bez zaznamu jidla", 0)  # M241
    # ⭐ B24.4 (3. 10. 2026, M-122): souhrn = SOUVISLOSTI (co se v datech
    # stalo), ⛔ ne „Priciny". Krátké popisky z `HYPO_SOUVISLOST_KRATCE`.
    _rc_summary_text = (
        '<b>Souvislosti u hyp (ne příčiny):</b> '
        + ", ".join(f'{HYPO_SOUVISLOST_KRATCE.get(_k, _esc(_k))} {_n}\xd7'
                    for _k, _n in sorted(_rc_counts.items(), key=lambda kv: -kv[1]))
        + '.'
    ) if hypo_events else ""

    # M235/M251: Pre-build root cause note for low/critical meal data quality
    _meal_dq_rc_note_html = (
        f'<div style="margin-top:6px;padding:8px 12px;background:#E3F2FD;border-left:3px solid #1565C0;'
        f'border-radius:0 6px 6px 0;font-size:11px;color:#0D47A1">'
        # ⭐ D8-5 (6. 10. 2026, S5-23 / T-21): „pravdepodobne zpusobeno" →
        # „muze souviset"; věta „Zlepseni logovani na >80% dni vyznamne
        # zpresni…" pryč (⛔ „významně", ⛔ „> 80 % dní").
        f'&#8505; {_nezjistena_count} {sklonuj_r17(_nezjistena_count, "příhoda", "příhody", "příhod")} bez zjištěné souvislosti v datech &#8212; '  # ⭐ R-1.7 (N-5)
        f'může souviset s chybějícími záznamy jídel ({_dq_meals_pct:.0f}% dní se záznamem).</div>'
    ) if (_meal_quality_level in ("critical", "low") and _nezjistena_count > 0) else ""

    # M247: "Nedostatek dat" disclaimer — always show if _nezjistena_count > 0
    _m247_disclaimer_html = (
        f'<div style="margin-top:6px;padding:8px 12px;background:#E3F2FD;border-left:3px solid #1565C0;'
        f'border-radius:0 6px 6px 0;font-size:11px;color:#0D47A1">'
        # ⭐ D8-5 (6. 10. 2026, S5-23 / T-21): „pravdepodobne zpusobeno" →
        # „muze souviset"; věta „Zlepseni logovani na >80% dni vyznamne
        # zpresni…" pryč (⛔ „významně", ⛔ „> 80 % dní").
        f'&#8505; {_nezjistena_count} {sklonuj_r17(_nezjistena_count, "příhoda", "příhody", "příhod")} bez zjištěné souvislosti v datech &#8212; '  # ⭐ R-1.7 (N-5)
        f'může souviset s chybějícími záznamy jídel ({_dq_meals_pct:.0f}% dní se záznamem).</div>'
    ) if _nezjistena_count > 0 else ""

    # M156: Executive Summary — Actionable Insights
    _insights = []
    # Priority: red (1) > orange (2) > green (3)
    if hypo_level2 > 0:
        # ⭐ D8-5 (6. 10. 2026, zbytek D6-4a): ⛔ „Bezpecnostni priorita —
        # davkovani a nacasovani inzulinu" (jmenuje dávkování) → jen „probrat".
        _insights.append((1, f'&#128308; <strong>Závažné hypoglykemie:</strong> {hypo_level2}x pod 3,0 mmol/L. Probrat s lékařem.'))  # ⭐ P4 / V5-9
    # ⭐ D2-1 (3. 10. 2026): `tbr1 >= cíl` z tabulky B20.7 (dřív `> 4`).
    if tbr1 >= _tbr1_goal_pct:
        # AUDIT-FIX 2026-06 v2 (kap. 2.5): neutralni formulace (bez pokynu k uprave davky)
        _insights.append((1, f'&#9888;&#65039; <strong>Nízká glykemie:</strong> {_cislo_cz_d73(tbr1)}% času pod 3,9 mmol/L — nad cílem ({_cil39_zav}). Vzorec k diskusi s lékařem.'))  # ⭐ D8-5: ⛔ „(davkovani a nacasovani inzulinu)"
    # ⭐ D8-6 (6. 10. 2026, rozhodnutí 4; S5-105 / S5-21 / S5-22): prahy
    # zjištění beze změny, z konstant `*_D86`; za větou štítek `prah_gb_d86`.
    if bt_avg is not None and bt_avg > BOLUS_TIMING_PRAH_MIN_D86:
        _insights.append((2, f'&#9201;&#65039; <strong>Bolus timing:</strong> průměr +{bt_avg:.0f} min po jídle. Načasování bolusu vůči jídlu probrat s lékařem.'  # ⭐ V3-4 (V5-C); B25.4: ⛔ „% ideálních"
                             + prah_gb_d86(f'&gt;&#160;+{BOLUS_TIMING_PRAH_MIN_D86} min')))
    if red_flag_count > OZNACENE_DNY_PRAH_D86:
        rf_dates_str = ", ".join(red_flag_days[:5])
        # ⭐ D7-6 (S5-21, rozhodnutí 2): „🚩 Red Flag dny: N dnu se skore <50"
        # → „Oznacene dny (interni ukazatel): N". „Skore < 50" neodpovídalo
        # výpočtu (`is_red_flag` = TIR < 50 % / hypo > 5 % / BB < 25 % dne).
        # ⭐ D8-5 (S5-21 / T-20): ⛔ „Sledujte vzorec"; práh > 3 dny ⇒ D8-6.
        _insights.append((2, f'&#128300; <strong>Označené dny (interní ukazatel):</strong> {red_flag_count} ({rf_dates_str}).'
                             + prah_gb_d86(f'&gt;&#160;{OZNACENE_DNY_PRAH_D86}')))
    if mb_pct > VYNECHANE_PRAH_PCT_D86:
        _insights.append((2, f'&#128137; <strong>Vynechané bolusy:</strong> {mb_pct:.0f}% jídel bez inzulinu ({mb_missed}x za {data.period_days} dní). Zkontrolujte návyk skenování pera pred/po jídle.'
                             + prah_gb_d86(f'&gt;&#160;{VYNECHANE_PRAH_PCT_D86} %')))
    if isf_ratio > 1.5:
        # V2c-7 (V3-B): poměr z bloků odhadu (≥ 5 korekcí); AUDIT-FIX kap. 2.5 — jen popis + lékař.
        _insights.append((2, f'&#9888; <strong>ISF variabilita:</strong> citlivost na inzulin se liší až {_cislo_cz_d73(isf_ratio)}x v průběhu dne. Pozorování k diskusi s lékařem.'))
    if _ir_ok and abs(ir_mod) > 15:
        # ⭐ P4 / V5-9: popis podaného inzulinu, ⛔ „potřebujete o X % víc".
        # ⭐ B24.5 (3. 10. 2026): jen při ≥ 5 dnech v obou skupinách, 🔬
        # průzkumné, souvislost ne příčina (⛔ „mozna mene jidla").
        _insights.append((2, f'&#128300; <strong>Inzulin ve dnech s nižším Wellness skóre:</strong> '
                             f'denní dávka o {_cislo_cz(abs(ir_mod))} % {"vyšší" if ir_mod > 0 else "nižší"} '
                             f'(dní: {_ir_n1} &#215; {_ir_n2}). Průzkumná souvislost, ne příčina &#8212; probrat s lékařem.'))
    if bb_basal_r > 0 and bb_basal_r < BAZAL_KARTA_POD_PCT_D87:  # ⭐ D8-7: = 30, beze změny
        # AUDIT-FIX 2026-06 v2 (kap. 2.5): neutralni formulace — pozorovani, ne doporuceni
        # ⭐ D6-6 c (S5-12): jedno znění podílu bazálu + cit L1-18 (⛔ „pouze",
        # „typicke rozmezi"); práh spuštění < 30 % beze změny.
        # ⭐ D8-7 (rozhodnutí 3 A): za větou štítek „(prah zjisteni < 30 % — pravidlo GlucoBite)".
        _insights.append((2, '&#8505; <strong>' + bazal_podil_veta_d66(bb_basal_r).replace(
            "Bazální inzulin:", "Bazální inzulin:</strong>", 1)
            + prah_gb_d86(f'&lt;&#160;{BAZAL_KARTA_POD_PCT_D87} %') + '. Probrat s lékařem.'))
    if ns_late_bolus > 0:
        # ⭐ V3-4 (V5-C): popis dat + „probrat s lékařem" (⛔ rada o dávce).
        _insights.append((1, f'&#128308; <strong>Noční hypo po večerním bolusu:</strong> {ns_late_bolus}x. Souvislost probrat s lékařem.'))
    # ⭐ R07 (V3-B): insight „Riziko burnoutu" odstraněn (rozhodnutí sekce 5).
    if rapid_fall_count > 2:
        _insights.append((1, f'&#9660; <strong>Rychlý pokles glykem.:</strong> {rapid_fall_count}x hypo s rychlým poklesem (&gt;0,1 mmol/L/min za 30 min). Vzorec probrat s lékařem.'))  # ⭐ V3-4 (V5-C): ⛔ rada
    # ⭐ D2-2 (3. 10. 2026): insight jen při ≥ 20 dávkách se známým IOB
    # (STACKING_MIN_ZNAMYCH_DAVEK) a VŽDY s větou „k z n … (u m …)".
    # Práh > 20 % beze změny (zadání D2-2).
    if stacking_has_data and stacking_dost_dat and stacking_pct > 20:
        # ⭐ D1-4 (B24.6): + z kolika dávek (známý IOB) a u kolika neznámý.
        _insights.append((2, f'&#9650; <strong>Stacking inzulinu:</strong> {stacking_pct:.0f}% bolusů podáno s IOB &gt;{_cislo_cz_d73(stacking_threshold_used)}U (dyn. práh). Riziko hypoglykemie ze součtu aktivního inzulinu — konzultujte načasování s lékařem.'
                         f' &#8212; {stacking_jmenovatel_txt}.'))
    if stacking_caused_hypo_count >= 3:
        _insights.append((2, f'&#9888; <strong>Hypo při vysokém aktivním inzulinu a další dávce:</strong> {stacking_caused_hypo_count}\xd7. Souvislost, ne příčina &#8212; odstup mezi dávkami probrat s lékařem.'))  # B24.4  # ⭐ P4 / V5-9
    # M182: Hypo cluster pattern insight
    _hypo_pattern = next((p for p in heatmap_patterns if p.get("type") == "hypo_cluster" and p.get("severity") == "high"), None)
    if _hypo_pattern:
        _insights.append((1, f'&#9888; <strong>Opakovaný hypo vzorec:</strong> {_text_cz_be4(_hypo_pattern["description"])}. Toto časové okno probrat s lékařem.'))  # ⭐ P4 / V5-9; ⭐ D7-3 (S5-86): ⛔ jmenování dávky
    if ww_has_data and abs(ww_tir_diff) > 10:
        _dir = "lepší" if ww_tir_diff > 0 else "horší"
        _insights.append((2, f'&#9888; <strong>Víkendový vzorec:</strong> TIR o víkendu {_dir} o {abs(ww_tir_diff):.0f} p. b. oproti pracovním dnům.'))  # ⭐ D8-5 (T-20): ⛔ „Sledujte rezim o vikendu"; ⭐ R-2 (17. 11. 2026, R-1.3): rozdíl TIR v p. b., ⛔ „%"
    if ppg_has_data and ppg_pct_above_10 > SPIKE_PRAH_PCT_D86:
        _insights.append((2, f'&#9201; <strong>Postprandiální spike:</strong> {ppg_pct_above_10:.0f}% jídel s CGM > 10,0 za 2h. Načasování bolusu vůči jídlu probrat s lékařem.'  # ⭐ P4 / V5-9
                             + prah_gb_d86(f'&gt;&#160;{SPIKE_PRAH_PCT_D86} %')))  # ⭐ D8-6 (S5-105)
    if data.cgm.cv_percent > 36:
        # ⭐ D6-3 (5. 10. 2026, S5-04): „Nestabilni glykemie zvysuje kardiovaskularni
        # riziko." pryč (B19.2 to jinde smazal); cíl CV ≤ 36 % s citací MIMO fragment.
        _insights.append((2, f'&#128202; <strong>Vysoká variabilita:</strong> CV {_cislo_cz_d73(data.cgm.cv_percent)}% (cíl ≤36%)' + cit("L4-08", "L4-02") + '.'))
    # ⭐ CL-NEW-03: jen z mezinárodního TIR; u vlastního cíle se číslo jmenuje.
    _tir_eval_name = "TIR" if _tir_is_standard else "mezinárodní TIR (3,9-10,0)"
    # ⭐ D6-5 b (5. 10. 2026, S5-20): „Vyborna kompenzace … vyrazne nad cilem"
    # (TIR ≥ 90, práh bez zdroje) a „Dobra kompenzace" → jedno zjištění
    # „TIR X % splnuje cil ≥ 70 %" + cit("L4-01") (značka MIMO fragment).
    if _tir_eval is not None and _tir_eval >= 70:
        _insights.append((3, f'&#9989; {_tir_eval_name} {_cislo_cz_d73(_tir_eval)} % splňuje cíl &#8805;&#160;70 %' + cit("L4-01") + '.'))
    # ⭐ B20.4 (2. 10. 2026): zjištění M233 „Frekvence hypoglykemii nad cílem
    # ADA < 1/týden" SMAZÁNO — cíl v počtu epizod za týden ADA nemá (má cíle
    # v % času). Hypo se hodnotí z % času (TBR) a epizody pod 3,0 jsou vidět
    # jako události (B18.3).
    _insights.sort(key=lambda x: x[0])
    exec_insights = _insights[:3]
    exec_insights_html = "".join(f'<div style="padding:6px 0;font-size:12px;line-height:1.6;border-bottom:1px solid #f0f0f0">{ins[1]}</div>' for ins in exec_insights) if exec_insights else '<div style="padding:6px 0;font-size:12px;color:#999">Nedostatek dat pro generování doporučení.</div>'

    # ⛔⭐ FAJFKA „SPLŇUJE CÍL" NAD NEDOSTATEČNÝM POKRYTÍM (oprava 2026-08-27).
    #
    # TIR / GMI / CV / TITR / TBR se počítají z toho, co senzor naměřil.
    # Když senzor běžel pár procent času, jsou to pořád platná procenta —
    # ale NE platné klinické tvrzení: konsenzus ATTD/Battelino 2019 chce
    # ≥ 70 % pokrytí ze 14 dnů, aby se TIR směl interpretovat. Report přitom
    # u TIR 72 % ze dvou dnů napsal „✓ Splnuje cil" a obarvil to zeleně.
    # Číslo tam zůstává (a pokrytí je vedle v kartě „Aktivita senzoru"),
    # ale fajfka „splňuje cíl" se pod prahem mění na neutrální „nehodnotitelné".
    #
    # ⚠️ Práh je ZÁMĚRNĚ nižší než ATTD (50 %, ne 70 %) — report je průběžný
    # dokument, ne studijní endpoint, a při 60 % pokrytí je TIR pořád užitečný.
    # Pod 50 % už jedna vypadlá noc mění výsledek o desítky procentních bodů.
    _KPI_MIN_COVERAGE = 50.0
    _kpi_cov = float(getattr(data.cgm, "sensor_active_percent", 0) or 0)
    _kpi_thin = _kpi_cov < _KPI_MIN_COVERAGE
    _kpi_thin_badge = (
        f'&#8212; nehodnotitelné (pokrytí {_kpi_cov:.0f}%)' if _kpi_thin else ""
    )
    # Jednotná věta pro „hypoglykémie nebyly nalezeny" — se stejným rozlišením
    # „nula" vs. „neměřilo se" jako v lékařském souhrnu.
    # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #8): „Zadne hypo prihody." bylo zeleně
    # (#4CAF50) — D7-3 počet hyp neobarvuje ⇒ neutrální text. Totéž v JS
    # denních karet „✓ bez hypo" (6🅱️ #7, `daily_profs_json` níž).
    _hypo_none_line_html = (
        f'<p style="color:{NEUTRALNI_TEXT_D73}">Žádné hypo příhody.</p>' if not _kpi_thin else
        f'<p style="color:#9E9E9E">Žádná hypoglykemie nebyla zachycena, ale senzor '
        f'měřil jen {_kpi_cov:.0f} % období &#8212; nelze je vyloučit.</p>'
    )

    # KPI status helpers
    # ⭐ D7-2 (S5-25): jeden práh 70 % — „Splnuje / Nesplnuje cil ≥ 70 %"
    # (dřív třetí stupeň „⚠ Pod cilem" 50–70 a „✗ Nesplnuje cil" < 50).
    tir_status = _tir_stitek_d72(tir)
    if tir >= 70 and _kpi_thin:
        tir_status = _kpi_thin_badge
    # ⭐ CL-NEW-03: u vlastního cíle se pod hlavním číslem hodnotí JEN
    # mezinárodní TIR a je to v textu napsané (hlavní číslo zůstává bez verdiktu).
    if not _tir_is_standard:
        if _tir_eval is None:
            tir_status = "Bez hodnocení (chybí mezinárodní TIR)"
        else:
            _st = _tir_stitek_d72(_tir_eval)  # ⭐ D7-2: jeden práh 70 %
            if _tir_eval >= 70 and _kpi_thin:
                _st = _kpi_thin_badge
            tir_status = f"Mezinár. TIR {_cislo_cz_d73(_tir_eval)}%: {_st}"  # BE-4
    tir_kpi_cls = "good" if tir >= 70 else "warn"  # noqa: F841  # ⭐ D7-2: bez stupně 50 %  # AUD8-037 NÁLEZ: CSS třída (good/warn/bad) pro KPI kartu TIR — karta ji nepoužívá, barví se jinak. Nemažu ani nedoplňuji do reportu — klinický modul, změna obsahu reportu není lint.
    gmi_val = data.cgm.gmi_percent
    # ⭐⭐ B19.1 (2. 10. 2026, M-113, M-136): GMI BEZ HODNOCENÍ. Pro GMI není
    # mezinárodní cíl [L4-03, L4-20] — dřív exec karta „✓ Splnuje cil" jen
    # pod 6,5, karta „Cil < 7 %", tabulka „Vyborne / Dobre / Prijatelne",
    # poznámka „vyborna kompenzace" a barvy. Nově jedna neutrální věta
    # „odhad HbA1c z CGM; porovnej s cílem HbA1c od lékaře" [L4-04].
    # Kolik dat: ≥ 14 dní s ≥ 70 % dat normálně, 10–13 „orientační",
    # < 10 „—" s vysvětlením (DK11: ⛔ ne tichá nula). Dny = `quality.
    # days_with_data` (B21.2); `None` (data bez B21.2) ⇒ beze změny (jako AGP).
    # mmol/mol je ze ZAOKROUHLENÉHO % (export_report, stejně jako appka).
    # `_gmi_dny` / `_gmi_stav` / `_gmi_ma_cislo` se počítají JEDNOU výš
    # (NOC-REP-05, u „GMI vs. lab HbA1c") — jedna brána pro celý report.
    _gmi_val_html = f"{_cislo_cz_d73(gmi_val)}%" if _gmi_ma_cislo else "&#8212;"
    _gmi_mmol_html = (f"{data.cgm.gmi_mmolmol:.0f} mmol/mol" if _gmi_ma_cislo
                      else "&#8212;")
    _gmi_cell_html = (f"{_cislo_cz_d73(gmi_val)}% / {data.cgm.gmi_mmolmol:.0f} mmol/mol"
                      if _gmi_ma_cislo else "&#8212;")
    _c_gmi = cit("L4-04")
    if _gmi_stav == "ok":
        gmi_status = "odhad HbA1c z CGM"
    elif _gmi_stav == "orientacni":
        gmi_status = "orientační (méně než 14 dní)"
    else:
        gmi_status = "nedostatek dat (méně než 10 dní)"
    if _gmi_ma_cislo:
        _gmi_veta_html = (
            f"GMI {_cislo_cz_d73(gmi_val)} % ({data.cgm.gmi_mmolmol:.0f} mmol/mol) "
            f"&#8212; odhad HbA1c z CGM; porovnejte s cílem HbA1c od lékaře.{_c_gmi}"
            + (" Orientační (méně než 14 dní s &#8805;70&#160;% dat)."
               if _gmi_stav == "orientacni" else "")
        )
    else:
        _gmi_veta_html = (
            f"GMI se nepočítá: jen {_gmi_dny} "
            f"dní s &#8805;70&#160;% dat (potřeba aspoň 10; plný odhad od 14 dní).{_c_gmi}"
        )
    cv_val = data.cgm.cv_percent
    # ⭐⭐ B19.2 (2. 10. 2026, M-114): JEDEN štítek CV — ≤ 36 % „stabilní",
    # nad 36 % „vyšší kolísání" [L4-08, L4-02]; „pod 33 % = velmi stabilní"
    # jen jako poznámka bez barvy. Dřív exec karta tři stupně (33 / 36 %)
    # a „Nestabilni" + „kardiovaskulární riziko" (nedoložené).
    _c_cv = cit("L4-08", "L4-02")
    # ⭐ D8-2 (6. 10. 2026, S5-133): „Pod 33 % = velmi stabilni" → „Poznamka
    # konsenzu: < 33 %" + cit("L4-01") (karta CV i tabulka CGM statistik).
    _c_cv_pozn_d82 = cit("L4-01")
    cv_status = ("&#10003; Stabilní (&le;36 %)" if cv_val <= 36
                 else "&#9888; Vyšší kolísání (&gt;36 %)")
    if cv_val <= 36 and _kpi_thin:
        cv_status = _kpi_thin_badge
    _cv_card_status = ("Stabilní (&le;36 %)" if cv_val <= 36
                       else "Vyšší kolísání (&gt;36 %)")
    if cv_val <= 36 and _kpi_thin:
        _cv_card_status = _kpi_thin_badge
    _tir_card_status = _tir_stitek_d72(tir, ikona=False)  # ⭐ D7-2 (dřív „Pod cilem")
    if tir >= 70 and _kpi_thin:
        _tir_card_status = _kpi_thin_badge
    # ⭐ CL-NEW-03: karta „Cas v rozmezi" u vlastního cíle — verdikt jen
    # nad mezinárodním číslem, bez citace normy u vlastního rozmezí.
    if _tir_is_standard:
        # ⭐ D8-2 (6. 10. 2026, S5-107): cíl karty a věta „podle konsenzu" s cit L4-01
        # (5 % TIR = klinicky významné, ZDROJE.md L4-01); značky ZA fragmenty.
        _tir_card_goal = "Cíl: >= 70%" + cit("L4-01")
        _tir_card_note = (f"Čas v cílovém rozmezí {_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)} mmol/L. "
                          "Cíl >=70%" + cit("L4-01") + ". Zlepšení TIR o 5 % je podle konsenzu klinicky významné."
                          + cit("L4-01"))
        # ⭐ D6-9 (grep): ruční ADA 2024 → cit(L4-01); prokazatelně snižuje riziko komplikací zmírněno (S5-14x).
    else:
        if _tir_eval is None:
            _tir_card_status = "Bez hodnocení (chybí mezinárodní TIR)"
        else:
            _st = _tir_stitek_d72(_tir_eval, ikona=False)  # ⭐ D7-2
            if _tir_eval >= 70 and _kpi_thin:
                _st = _kpi_thin_badge
            _tir_card_status = f"Mezinár. TIR {_cislo_cz_d73(_tir_eval)}%: {_st}"  # BE-4
        _tir_card_goal = "Cíl >= 70% platí jen pro mezinárodní TIR" + cit("L4-01")  # ⭐ D8-2 (S5-107)
        _tir_card_note = (f"Čas ve vlastním cílovém rozmezí pacienta {_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)} mmol/L"
                          " (vlastní cíl, bez normy). Práh >=70%" + cit("L4-01") + " se vztahuje jen na mezinárodní rozmezí 3,9-10,0 mmol/L.")
        # ⭐ D6-9 (grep): ruční (ADA 2024) → cit(L4-01).
    # M157: GRI + TITR
    gri_val = data.cgm.gri
    titr_val = data.cgm.titr_percent
    # AUDIT-FIX 2026-07 (kap. 4.1): TITR jako KPI karta v Executive Summary.
    # ⭐⭐ B19.3 (2. 10. 2026, M-115): TITR BEZ HODNOCENÍ — uznávaný klinický
    # cíl zatím není [L4-03 „navrhovaný", L4-22 bez cíle]. Dřív „Cil ≥ 50 %
    # dle Battelino 2023" + „✓ Splnuje cil" + zelená/oranžová.
    titr_status = "doplňková metrika"
    _c_titr = cit("L4-03")
    # ⭐⭐ B19.7 (2. 10. 2026): citace k číslům s cílem / prahem / vzorcem
    # z literatury. `cit()` vrací značku, čísla [n] přidělí `ocisluj` až nad
    # hotovým dokumentem (pořadí prvního výskytu) a vloží oddíl „Zdroje".
    # ⛔ Jen klíče z docs/audit-medicinsky-2026-10/ZDROJE.md (registr
    # `services/report_zdroje.py`); co tam není (CONGA), se necituje.
    _c_cile = cit("L4-01", "L4-20")      # cíle TIR / TBR / TAR, ≥ 70 % dat
    _c_epizoda = cit("L4-03", "L4-23")   # epizoda ≥ 15 min, úroveň 2 pod 3,0
    _c_gri = cit("L4-06")
    _c_lbgi = cit("L4-09", "L4-10")
    _c_adrr = cit("L4-11")
    _c_modd = cit("L4-14")
    _c_agp = cit("L4-16", "L4-17")
    # ⭐ D6-8 (S5-29): „Pod 70 % snižuje spolehlivost metrik" + cit L4-01;
    # „Doporuceno: >= 85 % casu" bez zdroje pryč.
    _c_pokryti_d68 = cit("L4-01")
    # ⭐ D8-8 (rozhodnutí 5 a 7): PPG — kapilární cíl ADA jako přibližné
    # srovnání (LX5-01, ⛔ „cil" u CGM karty); spánek — věta AASM (LX5-04).
    _ppg_ada_d88 = ppg_ada_veta_d88()
    _spanek_aasm_d88 = spanek_aasm_veta_d88()
    # ⭐ O-1.5 (K-D78-4): LX5-01 / LX5-04 platí pro dospělé ⇒ u pediatrie
    # věta PPG ani AASM (včetně odřádkování) není. Dospělí a 65+ beze změny.
    _ppg_ada_html_o15 = f'<br>{_ppg_ada_d88}' if _cile_d88_o15 else ''
    _spanek_aasm_html_o15 = (f'<br><small style="color:#666">{_spanek_aasm_d88}</small>'
                             if _cile_d88_o15 else '')
    gri_zone = data.cgm.gri_zone
    # ⭐ D7-6 (S5-93, T-05): barva zóny (zelená → tmavě červená) pryč — zóna
    # A–E zůstává jako text, číslo i rámeček karty neutrálně. Řádek výkladu
    # GRI v tabulce metrik už nedostává oranžové zvýraznění `dr w` při GRI > 40
    # (= od zóny C, hranice zón bez barvy).
    gri_color = NEUTRALNI_TEXT_D73
    # ⭐ D6-5 c (5. 10. 2026, S5-93): slovní zóny „Vyborna / Dobra / Prijatelna /
    # Spatna / Velmi spatna" → zóny A–E (A 0–20 … E 81–100) podle GRI (L4-06).
    # Hranice zón počítá `gs.gri_zone` (≤ 20 / 40 / 60 / 80) — beze změny;
    # barva zóny beze změny (D7).
    gri_labels = {"green": "zóna A", "yellow": "zóna B", "orange": "zóna C", "red": "zóna D", "dark_red": "zóna E"}
    gri_label = gri_labels.get(gri_zone, "—")
    # ⭐ D8-2 (6. 10. 2026, K-D6-4 / T-05): čísla zón A 0–20 … E 81–100 jsou
    # z L4-07 (DTS web), L4-06 je popisuje jako kvintily ⇒ zóny cit L4-06 + L4-07,
    # vzorec GRI dál jen L4-06 (`_c_gri`).
    _c_gri_zony_d82 = cit("L4-06", "L4-07")
    _c_gri_karta = _c_gri_zony_d82 if gri_zone in gri_labels else ""
    # ⛔ 2026-08-28: GRI zustalo pri oprave „fajfka nad nedostatecnym pokrytim"
    # (27. 8.) opomenute. Bez CGM dat je GRI = 0 → zona „green" → report
    # ZELENE tvrdil „GRI: Vyborna" nad obdobim, kde senzor nemeril vubec.
    # Cislo zustava (je to pravdive 0 z 0 ctení), zelena nalepka ne — stejny
    # vzor jako _kpi_thin_badge u TIR/GMI/CV/TITR.
    if _kpi_thin:
        gri_color = "#9E9E9E"
        gri_label = f"nehodnotitelné (pokrytí {_kpi_cov:.0f}%)"
        _c_gri_karta = ""

    # M176: Fasting format strings — must precede _fasting_interp which references them
    _fmt_fasting_med_1f = _cislo_cz_d73(fasting_med) if fasting_med is not None else "—"
    _fmt_fasting_cv_1f = _cislo_cz_d73(fasting_cv) if fasting_cv is not None else "—"
    # M176: Fasting colors + interpretation
    # ⭐ D6-6 d (5. 10. 2026, S5-05, rozhodnutí 2): sekce BEZ barvy a bez zeleného
    # ✓. Dřív červeně „nizka (<4,5)", oranžově „zvysena … mozne souvislosti:
    # bazalni inzulin, dawn fenomen" (> 7,0), zeleně „✓ v rozmezi 4,5–7,0" a
    # „Stabilni / Variabilni" (CV 20 % bez zdroje). Teď popis dat: medián + věta
    # s cílem ADA 2026 před jídlem (NALACNO_ROZMEZI_D66, cit L4-20), kolísání
    # mezi dny jako CV bez verdiktu. ⭐ R20 platí dál: noční TBR ≥ cíl nebo
    # neznámé ⇒ ⚠ věta o nočních hypo (nic zeleného není nikde).
    _fasting_color = "#333"
    _fasting_stab_color = "#555"
    _fasting_stab_lbl = (f"kolísání mezi dny: CV {_fmt_fasting_cv_1f} %" if fasting_cv is not None
                         else "kolísání mezi dny: nedostatek dat")
    from routers.export_report import NALACNO_OKNO_HOD as _nal_okno_d77
    _nal_okno_txt_d77 = f"{int(_nal_okno_d77[0]):02d}&#8211;{int(_nal_okno_d77[1]):02d}"
    if fasting_med is not None:
        _fasting_r20_d66 = (
            f' Noční TBR {_cislo_cz_d73(night_tbr1)} %. Popis dat &#8212; probrat s lékařem.'
            if _r20_night_ok else
            # ⭐ R20: noční TBR ≥ cíl (nebo neznámé) ⇒ ⛔ nic uklidňujícího.
            f'<br>&#9888; {_r20_night_txt} &#8212; noční hypoglykemie probrat s lékařem.'
        )
        _fasting_interp = (
            '<p style="color:#37474F;font-size:11px;margin-top:8px;background:#ECEFF1;padding:8px 10px;border-radius:6px">'
            # ⭐ D7-7 (6. 10. 2026, K-D6-3): číslo je medián CGM v okně 02–05 h, ne
            # glykémie „před jídlem" ⇒ okno v textu, hodiny z export_report.NALACNO_OKNO_HOD
            # (dřív „Ranni glykemie nalacno (median): X").
            f'Ranní glykemie nalačno ({_nal_okno_txt_d77} h, median): {_fmt_fasting_med_1f} mmol/L. ADA 2026 uvádí cíl před jídlem '
            + _rozmezi_cz_d66(*NALACNO_ROZMEZI_D66, 1) + ' mmol/L' + cit("L4-20") + '.'
            + _fasting_r20_d66 + '</p>'
        )
    else:
        _fasting_interp = ""
    # M173: PPG colors
    # ⭐ D6-4a (5. 10. 2026, S5-08): prumerny peak bez hodnotici barvy (dřív
    # < 8 zelene / < 10 oranzove / jinak cervene) — popis dat, ne verdikt.
    _ppg_peak_color = "#1A237E"
    # ⭐ D7-4 (K-D6-5): podíl jídel pod 10,0 za 2 h bez barvy (dřív > 70 %
    # zeleně / ≥ 50 % oranžově / jinak červeně) a bez slova „v cili".
    _ppg_range_color = NEUTRALNI_TEXT_D73
    _ppg_prah_txt_d74 = _cislo_cz_d73(STD_TIR_HIGH)  # L4-01 horní mez 10,0 (stejná jako výpočet podílu)
    # Python 3.11 compat: pre-compute ALL ternary colors used in f-strings
    # (placed here so all source variables are already assigned)
    _titr_color = _TIR_NEUTRAL_COLOR  # ⭐ B19.3: bez hodnocení ⇒ neutrální
    # ⭐ D7-2 (S5-25): karty Noc / Den / Pozdni vecer — jeden práh 70 % (zelená /
    # žlutá), dřív oranžová 50–70 a červená < 50.
    _night_tir_color = _tir_barva_d72(night_tir)
    if not _tir_is_standard:  # ⭐ CL-NEW-03: noc/den je za cílem pacienta ⇒ bez barvy hodnocení
        _night_tir_color = _TIR_NEUTRAL_COLOR
    # ⭐ D1-2 (3. 10. 2026, N3-B20.7-1 / B18-2): barvy PROCENT pod 3,9 / pod
    # 3,0 na kartách Noc / Den / Pozdní večer z JEDNÉ tabulky
    # `export_report.SEMAFOR_PRAHY_B207` (pod 3,0 ≥ 1 %, pod 3,9 ≥ 4 %, 65+
    # ≥ 1 %), jinak bez varovné barvy. 🪤 Dřív pod 3,0 červeně už od > 0 %
    # a pod 3,9 od 4 % i u 65+ ⇒ číslo na kartě odporovalo semaforu bloku.
    _d12_senior = _age_group == "senior"

    def _d12_col(_m: str, _v) -> tuple:
        _r = procento_pod_prahem_cervene_b207(_m, _v, senior=_d12_senior)
        return ("#C62828", "700") if _r else ("#333", "400")

    _night_tbr1_color, _night_tbr1_fw = _d12_col("pod_3_9", night_tbr1)
    _night_tbr2_color, _night_tbr2_fw = _d12_col("pod_3_0", night_tbr2)
    _day_tir_color = _tir_barva_d72(day_tir)  # ⭐ D7-2
    if not _tir_is_standard:  # ⭐ CL-NEW-03
        _day_tir_color = _TIR_NEUTRAL_COLOR
    _day_tbr1_color, _day_tbr1_fw = _d12_col("pod_3_9", day_tbr1)  # ⭐ D1-2
    _day_tbr2_color, _day_tbr2_fw = _d12_col("pod_3_0", day_tbr2)  # ⭐ D1-2
    # ⭐ B20.2 (3. 10. 2026, M-107): karta „Pozdni vecer 22:00–23:59" (stejné
    # značky jako noční karta) + tabulka epizod obou nočních oken. Epizody =
    # `services.cgm_epizody` (B20.1) přes `detect_hypo_events`, okno podle
    # ZAČÁTKU epizody (přes půlnoc ⇒ okno začátku, „pres pulnoc").
    _late_tir_color = _tir_barva_d72(late_tir)  # ⭐ D7-2
    if not _tir_is_standard:  # ⭐ CL-NEW-03: za cílem pacienta bez barvy hodnocení
        _late_tir_color = _TIR_NEUTRAL_COLOR
    _late_tbr1_color, _late_tbr1_fw = _d12_col("pod_3_9", late_tbr1)  # ⭐ D1-2
    _late_tbr2_color, _late_tbr2_fw = _d12_col("pod_3_0", late_tbr2)  # ⭐ D1-2
    # ⭐ R-1.1 (6. 10. 2026, DO-1): „z toho pod 3,9" jen když je pod 3,9
    # PODMNOŽINOU „pod cílem" = dolní mez pacienta ≥ 3,9. Při dolní mezi < 3,9
    # (např. 3,6) je to naopak (pod 3,9 ⊇ pod 3,6) ⇒ „z toho" bylo větší než
    # celek. Pak samostatný údaj „pod 3,9 (mezinarodne)" a u „Pod cilem" mez
    # pacienta. Jen popisek — čísla, barvy (D1-2 / D7) a výpočty beze změny.
    _r11_samostatne = _tir_low_html < STD_TIR_LOW
    if _r11_samostatne:
        _r11_pod_cilem_lbl = f'Pod cílem (&lt;{_carka_d89(f"{_tir_low_html:.1f}")})'
        _r11_pod_3_9_lbl = 'pod 3,9 (mezinárodně):'
    else:
        _r11_pod_cilem_lbl = 'Pod cílem'
        _r11_pod_3_9_lbl = 'z toho pod 3,9:'
    if late_n > 0:
        _late_card_body_html = (
            '<div style="height:18px;display:flex;border-radius:4px;overflow:hidden;margin-bottom:8px">'
            + (f'<div style="flex:{max(1, round(late_below))};background:#EF5350"></div>'
               if late_below > 1 else '')
            + f'<div style="flex:{max(1, round(late_tir))};background:#388E3C"></div>'
            + (f'<div style="flex:{max(1, round(late_tar1))};background:#FB8C00"></div>'
               if late_tar1 > 1 else '')
            + '</div>'
            f'<div style="font-size:28px;font-weight:800;color:{_late_tir_color}">{_cislo_cz_d73(late_tir)}% '
            '<span style="font-size:12px;font-weight:400;color:#666">TIR</span></div>'
            f'<div style="font-size:11px;color:#666;margin-top:4px">{_r11_pod_cilem_lbl} {_cislo_cz_d73(late_below)}% &#183; '
            f'{_r11_pod_3_9_lbl} <span style="color:{_late_tbr1_color};font-weight:{_late_tbr1_fw}">'
            f'{_cislo_cz_d73(late_tbr1)}%</span> | pod 3,0: <span style="color:{_late_tbr2_color};'
            f'font-weight:{_late_tbr2_fw}">{_cislo_cz_d73(late_tbr2)}%</span></div>'
            f'<div style="font-size:11px;color:#666;margin-top:2px">Průměr: <b>{_cislo_cz_d73(late_avg)}</b> '
            f'mmol/L | {late_n} měření</div>')
    else:
        # ⛔ DK11: bez čtení se neukazuje „0,0 %" (neměřilo se ≠ nic nebylo).
        _late_card_body_html = ('<div style="font-size:12px;color:#9E9E9E">&#8212; '
                                'bez dat</div>')

    def _b202_ep_row(_nazev: str, _s: dict, _n) -> str:
        """Řádek tabulky epizod jednoho nočního okna (B20.2)."""
        _td = 'style="padding:4px 8px;text-align:center"'
        if not (_n or 0) > 0 or _s.get("min_cgm") is None:
            return (f'<tr><td style="padding:4px 8px;font-weight:700">{_nazev}</td>'
                    f'<td colspan="5" {_td}>&#8212; bez dat</td></tr>')
        _mn = _s.get("min_cgm")
        _k = _s.get("hypo_clusters", 0) or 0
        _l2 = _s.get("hypo_l2", 0) or 0
        _pp = _s.get("hypo_pres_pulnoc", 0) or 0
        _dur = _s.get("max_hypo_duration_min", 0) or 0
        _lb = _s.get("post_late_bolus_hypo", 0) or 0
        _mn_col = "#C62828" if _mn < 3.0 else "#F57F17" if _mn < 3.9 else "#2E7D32"
        # ⭐ D7-3 (S5-134): počet hypo epizod neutrálně (dřív > 0 červeně,
        # 0 zeleně). Minimum CGM pod 3,0 / 3,9 (L4-01) barvu drží.
        _k_col = NEUTRALNI_TEXT_D73
        _pp_txt = f' ({_pp}&#215; přes půlnoc)' if _pp else ''
        return (f'<tr><td style="padding:4px 8px;font-weight:700">{_nazev}</td>'
                f'<td {_td}><b style="color:{_mn_col}">{_cislo_cz_d73(_mn)}</b></td>'
                f'<td {_td}><b style="color:{_k_col}">{_k}&#215;</b>{_pp_txt}</td>'
                f'<td {_td}>{_l2}&#215;</td>'
                f'<td {_td}>{_dur} min</td>'
                f'<td {_td}>{_lb}&#215;</td></tr>')

    _b202_ep_table_html = (
        '<table style="width:100%;font-size:11px;margin-bottom:8px">'
        '<thead><tr><th>Časové okno</th><th>Min glykem. (mmol/L)</th>'
        '<th>Hypo epizody</th><th>z toho úroveň 2 (pod 3,0)</th>'
        '<th>Nejdelší hypo</th><th>Po pozdním bolusu</th></tr></thead><tbody>'
        + _b202_ep_row('&#127750; Pozdní večer 22:00&#8211;23:59', late_s, late_n)
        + _b202_ep_row('&#127769; Noc 00:00&#8211;05:59', night_s, night_n)
        + '</tbody></table>')
    _b202_veta_html = (
        '<div style="font-size:11px;color:#555;margin-bottom:10px">'
        # ⭐ D8-2 (6. 10. 2026, S5-91 / T-15): + cit("L4-02") (časové bloky
        # spánku 00:00–06:00), značka mezi dvěma fragmenty katalogu.
        'Noc = 00:00&#8211;05:59 podle mezinárodního konsenzu'
        + cit("L4-02")
        + '. Pozdní večer ukazujeme '
        'zvlášť, protože sem padají hypa po večeři a večerní dávce.'
        ' Hypo epizoda přes půlnoc se počítá do okna, kde začala.</div>')
    # ⭐ B18.3 (2. 10. 2026, M-103): noční věta jen při nočním pod 3,0 ≥ 1 %
    # (cíl < 1 %), s číslem. Dřív „TBR2 > 0 % v noci vyžaduje okamžitou
    # konzultaci" — i při jediném měření pod 3,0.
    _night_tbr2_sentence_html = (
        '<div class="se" style="color:#C62828;font-weight:600">'
        f'Noční hodnoty pod 3,0: {_cislo_cz_d73(night_tbr2)} % &#8212; probrat s lékařem.</div>'
        if (night_n or 0) > 0 and night_tbr2 >= 1 else ''
    )
    _hnl2_color = "#C62828" if hypo_night_l2 > 0 else "#333"
    # ⭐ B25.3 (3. 10. 2026, M-127): ranní vzestup POPISNĚ — jedno okno
    # 3:00 → probuzení (nejpozději 10:00), jinak do prvního jídla / dávky
    # (nejpozději 7:00), jen dny bez jídla, rychlé dávky, záchrany a nočního
    # hypa. ⛔ „Dawn phenomenon detekován" ze snídaně, ⛔ barvy jako verdikt.
    _dawn_bg = "#F5F7FA"
    _dawn_border = "#78909C"
    _dawn_dni = dawn.get("dni") if dawn else None
    _dawn_med = dawn.get("median") if dawn else None
    if isinstance(_dawn_dni, int) and _dawn_dni > 0 and isinstance(_dawn_med, (int, float)):
        _dawn_title = (f'Ranní vzestup (3:00 &#8594; probuzení): medián {_cislo_cz_znam_be4(_dawn_med)}&#160;mmol/L, '
                       f'dní bez jídla: {_dawn_dni}')
        _dawn_detail = f'(min {_cislo_cz_znam_be4(float(dawn.get("min") or 0))}, max {_cislo_cz_znam_be4(float(dawn.get("max") or 0))})'
        _ko = dawn.get("konec_okna") or {}
        _dawn_detail += (f'; konec okna: probuzení {int(_ko.get("probuzeni", 0))}&#215;, '
                         f'první jídlo nebo dávka {int(_ko.get("jidlo_davka", 0))}&#215;, '
                         f'nejpozději 7:00 {int(_ko.get("limit", 0))}&#215;.')
        _op = dawn.get("od_probuzeni") or {}
        if isinstance(_op.get("median"), (int, float)) and int(_op.get("dni") or 0) > 0:
            _dawn_detail += (f'<br>&#128300; Od probuzení do prvního jídla: medián {_cislo_cz_znam_be4(float(_op["median"]))}&#160;mmol/L; '
                             f'počet dní: {int(_op["dni"])} (popis, bez výkladu).')
    elif isinstance(_dawn_dni, int):
        _dawn_title = 'Ranní vzestup (3:00 &#8594; probuzení): žádný den bez jídla, dávky a nočního hypa v okně.'
        _dawn_detail = ''
    else:
        _dawn_title = 'Ranní vzestup: data nejsou k dispozici.'
        _dawn_detail = ''
    _dawn_detail += ('<br><span style="font-size:10px;color:#777">Okno od 3:00 do probuzení (prsten Oura; nejpozději 10:00), '
                     'jinak do prvního jídla nebo dávky, nejpozději 7:00. Počítají se jen dny bez jídla, rychlé dávky '
                     'a záchranných sacharidů v okně a bez nočního hypa 0:00&#8211;4:00; okno kratší než 2 h se nepočítá.</span>')
    # M222: dawn × deep sleep correlation HTML block (pre-built)
    if _dsc_has_data and _dsc_r is not None:
        # ⭐ B25.2 + B25.3 (3. 10. 2026): r s 95% intervalem a silou podle
        # intervalu, vzestup z TÉHOŽ okna jako ranní vzestup (3:00 → probuzení,
        # dny bez jídla). ⛔ „Minimální / mírný / výrazný dawn fenomén",
        # ⛔ „víc hlubokého spánku zkracuje vzestup" (příčina), ⛔ barvy jako verdikt.
        _dsc_k_txt = korelace_s_intervalem_text(
            {"r": _dsc_r, "n": _dsc_n, "ci_low": _dsc.get("ci_low"),
             "ci_high": _dsc.get("ci_high"), "sila": _dsc.get("sila")})
        _dsc_rise_txt = (f'{_cislo_cz_znam_be4(_dsc_avg_rise)} mmol/L' if _dsc_avg_rise is not None else "—")
        _dawn_sleep_html = (
            f'<div style="margin-top:10px;padding:10px 14px;background:#F5F5F5;border-left:4px solid #78909C;border-radius:0 6px 6px 0;font-size:12px;color:#333">'
            f'<b>&#128300; Hluboký spánek a ranní vzestup</b> '
            f'<span style="font-size:10px;color:#5E35B1">průzkumné &#8212; souvislost, ne příčina</span><br>'
            f'{_dsc_k_txt}<br>'
            f'Průměrný ranní vzestup ve spárovaných dnech: {_dsc_rise_txt}'
            f'<br><span style="font-size:10px;color:#777">Souvislost (r): hluboký spánek (%) proti rannímu vzestupu ve stejném okně jako výše (3:00 &#8594; probuzení, dny bez jídla).</span>'
            f'</div>'
        )
    elif _wsrc and not _metric_has_source("sleep_duration"):
        # ⭐ 2026-09-09 (B-19): pacient nemá ŽÁDNÉ zařízení měřící spánek →
        # ⚪ tichá šedá věta, ⛔ ne oranžová výzva „Noste Garmin pres noc".
        _dawn_sleep_html = (
            f'<div style="margin-top:10px;padding:8px 14px;background:#FAFAFA;border-left:3px solid #BDBDBD;border-radius:0 6px 6px 0;font-size:11px;color:#757575">'
            f'&#8212; Korelace hlubokého spánku a dawn fenoménu se nehodnotí: pacient nepoužívá zařízení, které měří fáze spánku (hodinky / prsten).'
            f'</div>'
        )
    else:
        # Rada podle toho, co pacient MÁ (Garmin / Oura / HC) — ⛔ ne vždy Garmin.
        _dsc_hint = (
            # ⭐ R-1.7 (6. 10. 2026, N-4): pokyn pacientovi → popis chybějících dat.
            "Chybí data o fázích spánku z hodinek Garmin." if _has_wear("garmin")
            else "Chybí data o fázích spánku z prstenu Oura." if _has_wear("oura")
            else "Chybí data o spánku z Health Connect."
        )
        _dsc_warning = (
            f'<div style="margin-top:10px;padding:10px 14px;background:#FFF3E0;border-left:4px solid #FF9800;border-radius:0 6px 6px 0;font-size:12px;color:#555">'
            f'&#9888; Nedostatek dat pro korelaci hlubokého spánku a dawn fenoménu. '
            f'Aktuálně: {_dsc_n} nocí (potřeba &#8805;5). '
            f'{_dsc_hint}'
            f'</div>'
        )
        _dawn_sleep_html = _dsc_warning
    # ⭐ B25.2 (3. 10. 2026, M-126): stres × glykémie PO DNECH (denní průměr
    # stresu × denní čas v rozmezí 3,9–10 z dnů s daty), r s 95% intervalem,
    # síla jen podle intervalu; neutrální barva (⛔ červená/zelená podle |r|).
    _stress_r_color = "#455A64"
    _stress_r_txt = _carka_d89(f"{stress_r:.2f}") if stress_r is not None else "—"  # 1423
    _stress_k_txt = korelace_s_intervalem_text(stress_cgm, jednotka="days")
    # ⛔⭐ „To je pozitivní zjištění" ODSTRANĚNO (2026-08-27): nepřítomnost
    # lineárního vztahu není důkaz nepřítomnosti vztahu. 🪤 Do B25.2 se
    # párovaly sousední body ±7,5 min (tisíce „párování", která nejsou
    # nezávislá a jejich počet rostl s hustotou stresu) — teď n = DNY.
    _stress_note_html = (
        (_stress_k_txt + '. ' if _stress_k_txt else '')
        + 'Denní průměr stresu (Garmin) proti dennímu času v mezinárodním rozmezí 3,9&#8211;10 mmol/L, '
        'jen dny s aspoň 70 % dat CGM. Souvislost, ne příčina. '
        '&#9888; <b>To NEznamená, že vztah není</b>, když souvislost vyjde slabá nebo nejistá '
        '&#8212; stres může působit s odstupem a denní průměr takový efekt nezachytí. '
        'Po sobě jdoucí dny nejsou nezávislá pozorování (spolu souvisí), proto je interval jen orientační.'
    )
    # ⭐ B25.4 (3. 10. 2026, M-129): načasování bolusu = jen POPIS v časových
    # koších. ⛔ „Optimum", „X % ideálních", zelená/červená podle času —
    # hodnocení načasování patří lékaři (záleží na typu inzulinu).
    _bt_avg_color = "#455A64"
    # ⭐ R-1.7 (6. 10. 2026, DO-16): průměr v (−0,5; 0,5) se tiskl „-0 min" /
    # „+0 min" ⇒ „0 min" (jen zobrazení, ⛔ průměr beze změny).
    _bt_avg_txt = (("0 min" if round(bt_avg) == 0 else f"{bt_avg:+.0f} min")
                   if bt_avg is not None else "—")
    _bt_pred_txt = f"{bt_pred:.0f}%" if isinstance(bt_pred, (int, float)) else "&#8212;"
    # ⭐ D7-6 (S5-43): podíl hyp po nízké BB > 50 červeně / > 25 oranžově /
    # jinak zeleně (bez zdroje) ⇒ neutrálně.
    _bb_low_color = NEUTRALNI_TEXT_D73
    # ⛔⭐ ZÁVĚR Z JEDNÉ PŘÍHODY (oprava 2026-08-27).
    #
    # Do téhle opravy stálo v reportu zeleně „✓ Nizka Body Battery nepredikuje
    # hypo prihody ve vasem pripade spolehlive." pokaždé, když `bb_low_pct`
    # nepřelezlo 50 % — tedy i při JEDNÉ hypoglykémii v celém období.
    # Tvrzení o (ne)existenci vztahu z n = 1 je nepodložené a doktorku uklidní.
    #
    # ⚠️ A i s dost velkým n je „X % hypo příhod předcházela nízká BB" údaj
    # BEZ ZÁKLADNÍ MÍRY: když má pacient BB < 40 většinu času, je 55 %
    # hypo po nízké BB výsledek POD náhodou. Bez base rate se z toho
    # predikce udělat nedá — text to proto říká nahlas.
    #
    # ⛔ Z textu zmizel pokyn „nižší dávka inzulinu". Úprava dávky je jediná
    # věc, kterou tenhle report navrhovat nesmí (AUDIT-FIX 2026-06 v2,
    # kap. 2.5) — a už vůbec ne na podkladě takhle slabé statistiky.
    _bb_total = bb_hypo.get("total_hypos_with_bb", 0) if bb_hypo else 0
    _BB_MIN_EVENTS = 5
    if _bb_total < _BB_MIN_EVENTS:
        _bb_interp_html = (
            f'&#8212; <b>Závěr nelze udělat.</b> V období je jen {_bb_total} '
            f'{"hypoglykemie" if _bb_total == 1 else "hypoglykemii"} '
            f's dostupným údajem o Body Battery (potřeba &#8805;{_BB_MIN_EVENTS}). '
            f'Číslo vlevo je popis těchto {_bb_total} příhod, '
            f'<b>ne tvrzení o predikci</b>.'
        )
    elif bb_low_pct > 50:
        _bb_interp_html = (
            '&#9888;&#65039; Více než polovina hypo příhod nastala po období '
            'nízké Body Battery. <b>Pozorování, ne predikce:</b> chybí '
            'srovnání se základní mírou (jak často je BB &lt;40 i bez hypo), '
            'takže z toho nelze usuzovat na příčinnou souvislost. '
            'K diskusi s lékařem.'
        )
    else:
        _bb_interp_html = (
            f'&#8212; U {_bb_total} hypo příhod s dostupnou Body Battery '
            f'předcházela nízká BB (&lt;40) v {bb_low_pct} % případů. '
            f'To je popis dat; <b>nepřítomnost vztahu se z tohoto počtu '
            f'prokázat nedá</b> (chybí i základní míra, jak často je BB '
            f'&lt;40 bez hypoglykemie).'
        )
    # ⭐ D7-6 (S5-41): r < −0,3 zeleně („víc kroků = níž" jako dobré) ⇒
    # neutrálně jako stres (B25.2).
    _act_r_color = NEUTRALNI_TEXT_D73
    _act_r_txt = _carka_d89(f"{act_r:.3f}") if act_r is not None else "—"  # 1423
    _eng_cgm_color = "#2E7D32" if eng_cgm >= 70 else "#F57F17"
    # Executive Summary KPI card colors
    _tir_kpi_color = _tir_barva_d72(tir)  # ⭐ D7-2 (S5-25): exec KPI i lékařský souhrn
    if not _tir_is_standard:  # ⭐ CL-NEW-03: hlavní číslo za vlastním cílem je neutrální
        _tir_kpi_color = _TIR_NEUTRAL_COLOR
    _gmi_kpi_color = _TIR_NEUTRAL_COLOR  # ⭐ B19.1: GMI bez hodnocení ⇒ neutrální
    _cv_kpi_color = "#2E7D32" if cv_val <= 36 else CV_NESPLNUJE_BARVA_O1  # ⭐ B19.2: jedna mez 36 %; ⭐ O-1.2: dřív #E65100
    # ⭐⭐ CL-NEW-03 (Q-D1 B): tabulka „CGM Statistiky" — u VLASTNÍHO cíle
    # DVA řádky: vlastní rozmezí (bez normy, bez citace, bez zvýraznění)
    # a mezinárodní 3,9–10,0 (norma ≥ 70 %, citace Int. Consensus 2019,
    # zvýraznění „pod cílem"). U standardního cíle beze změny jeden řádek.
    # ⭐ OPR-1 bod 8 (NOC-REP-06): věta podle zdroje [L4-01] (ZDROJE.md):
    # +10 % TIR ≈ −0,5 % HbA1c (dřív „5 % ... ~0,5 % GMI" — zdroj to neříká).
    _tir_cit_row = ("Čas v cílovém rozmezí. +10 % TIR ≈ −0,5 % HbA1c. Standard: Int. Consensus 2019."
                    + _c_cile  # ⭐ B19.7
                    + (f' {_tir_age_footnote}' if _tir_age_footnote else ''))
    # ⭐ O-1.1 (K-D78-1, rozhodnutí 1A): řádek TIR pod cílem ŽLUTĚ jako
    # hlavička / KPI / karta (dřív oranžové `.hl` + `.dr.w`). Třídy
    # `tgtmiss` (hlavní řádek) a `dr tgtmiss` (popisný řádek) = obecné
    # „nesplňuje cíl" (použije i CV, O-1.2); `.hl` a `.dr.w` dál TBR / TAR / Senzor.
    # ⭐ BE-4 (29. 10. 2026): čísla tabulky „CGM Statistiky" přes `_cislo_cz_d73`
    # (cs čárka, en tečka) — jen formát, hodnoty i zaokrouhlení beze změny.
    if _tir_is_standard:
        _tir_hl_attr = 'class="tgtmiss"' if tir < _tir_goal else ''
        _tir_dr_w = ' tgtmiss' if tir < _tir_goal else ''
        _tir_table_rows_html = (
            f'<tr {_tir_hl_attr}><td>TIR ({_cislo_cz_d73(_tir_low_html)}–{_cislo_cz_d73(_tir_high_html)})</td>'
            f'<td>{_cislo_cz_d73(tir)}%</td><td>>= {_tir_goal}%</td></tr>\n'
            f'<tr class="dr{_tir_dr_w}"><td colspan="3">{_tir_cit_row}</td></tr>'
        )
    else:
        _tir_std_lo_hi = f'{_cislo_cz_d73(STD_TIR_LOW)}–{_cislo_cz_d73(STD_TIR_HIGH)}'
        _tir_own_rows = (
            f'<tr><td>TIR vlastní cíl ({_cislo_cz_d73(_tir_low_html)}–{_cislo_cz_d73(_tir_high_html)})</td>'
            f'<td>{_cislo_cz_d73(tir)}%</td><td>&#8212; (bez normy)</td></tr>\n'
            '<tr class="dr"><td colspan="3">Čas ve vlastním cílovém rozmezí pacienta. '
            'Práh &gt;= 70% ani citace normy se na něj nevztahují &#8212; '
            'hodnotí se jen mezinárodní TIR na dalším řádku.</td></tr>\n'
        )
        if _tir_eval is None:
            _tir_std_rows = (
                f'<tr><td>TIR mezinárodní ({_tir_std_lo_hi})</td><td>&#8212;</td><td>>= {_tir_goal}%</td></tr>\n'
                '<tr class="dr"><td colspan="3">Mezinárodní TIR není v tomto reportu k dispozici '
                '&#8212; hodnocení proti cíli nelze provést.</td></tr>'
            )
        else:
            _tir_hl_attr = 'class="tgtmiss"' if _tir_eval < _tir_goal else ''  # ⭐ O-1.1
            _tir_dr_w = ' tgtmiss' if _tir_eval < _tir_goal else ''
            _tir_std_rows = (
                f'<tr {_tir_hl_attr}><td>TIR mezinárodní ({_tir_std_lo_hi})</td>'
                f'<td>{_cislo_cz_d73(_tir_eval)}%</td><td>>= {_tir_goal}%</td></tr>\n'
                f'<tr class="dr{_tir_dr_w}"><td colspan="3">{_tir_cit_row}</td></tr>'
            )
        _tir_table_rows_html = _tir_own_rows + _tir_std_rows

    # ⭐⭐ B18.2 (2. 10. 2026, M-101): „Pod 3,9 celkem" + rozpad. Dřív řádek
    # „TBR1 (3.0-3.9)" ukazoval KUMULATIVNÍ < 3,9 (vč. < 3,0) a lékař sčítal
    # TBR1 + TBR2 (3,5 + 1,5 = 5 % místo 3,5 %). U pod 3,0 jeden cíl < 1 %
    # („Cil: 0%" pryč). Hypo hranice 3,9 / 3,0 jsou VŽDY mezinárodní —
    # „tvoje pásmo" se pro TBR nezavádí (runbook B18, společné pravidlo).
    _sub = "&nbsp;&nbsp;&#8627; "

    def _b18_hl(flag: bool) -> str:
        return 'class="hl"' if flag else ''
    _tbr2_v = data.cgm.tbr2_percent
    _tbr_l1_v = max(0.0, round(tbr1 - _tbr2_v, 1))
    _tbr1_hl = tbr1 >= _tbr1_goal_pct
    _tbr2_hl = _tbr2_v >= 1
    # ⭐ D8-3 (6. 10. 2026, S5-90 / T-14): popisy pásem jen jako definice
    # (L4-01); ⛔ „pocení, třes, hlad", „riziko ztráty vědomí — absolutní
    # priorita", „poškozuje cévy…", „riziko DKA". U úrovně 2 „vyžaduje
    # okamžitou akci" + cit("L4-20"). Čísla z konstant MIMO český fragment.
    _l2_d83 = _cislo_cz_d73(HYPO_L2_POD_D83)
    _hypo_def_d83 = (f'Hypoglykemie úroveň 1 = {_l2_d83}&#8211;{_cislo_cz_d73(HYPO_L1_DO_D83)} '
                     f'mmol/L, úroveň 2 = pod {_l2_d83} mmol/L')
    _tar2_d83 = _cislo_cz_d73(TAR2_PRAH_D73)
    _tbr_rows_html = (
        f'<tr {_b18_hl(_tbr1_hl)}><td>Pod 3,9 celkem (vč. &lt;3,0)</td>'
        f'<td>{_cislo_cz_d73(tbr1)}%</td><td>{_tbr1_goal_str}</td></tr>\n'
        f'<tr class="dr{" w" if _tbr1_hl else ""}"><td colspan="3">{_hypo_def_d83}. '
        + ('Od 65 let cíl &lt;1 % (65+) &#8212; rozhodnutí provozovatele appky, viz poznámka výše.'
           if _age_group == 'senior' else f'Cíl: méně než {_tbr1_goal_min} min/den.')  # ⭐ D2-1
        + f'{_c_cile}</td></tr>\n'
        f'<tr><td>{_sub}z toho 3,0&#8211;3,8</td><td>{_cislo_cz_d73(_tbr_l1_v)}%</td><td>&#8212;</td></tr>\n'
        f'<tr {_b18_hl(_tbr2_hl)}><td>{_sub}z toho pod 3,0</td>'
        f'<td>{_cislo_cz_d73(_tbr2_v)}%</td><td>&lt; 1%</td></tr>\n'
        f'<tr class="dr{" w" if _tbr2_hl else ""}"><td colspan="3">Hypoglykemie úroveň 2 = pod {_l2_d83} mmol/L'
        + cit("L4-01") + ' &#8212; vyžaduje okamžitou akci' + cit("L4-20") + '.</td></tr>'
    )

    # ⭐⭐ B18.1 + B18.3 (M-102, M-103): „nad cílem" dvěma měřítky. Dřív
    # řádek „TAR1 (10-13.9)" s cílem < 25 % ukazoval podíl nad HORNÍ MEZÍ
    # PACIENTA (u 3,8–7,8 tedy nad 7,8 — 30 % červeně, i když nad 10,0 bylo
    # 10 %) a „TAR2" mělo cíl „0% (idealne)" se zvýrazněním už při 0,1 %.
    # Nově: „Nad tvým cílem" bez normy (neutrálně) + „Nad 10,0" (cíl < 25 %)
    # s rozpadem 10,1–13,9 a nad 13,9 (cíl < 5 %, zvýraznění od 5 %).
    # Při horní mezi 10,0 se obě měřítka neliší ⇒ jen mezinárodní sada.
    _tar_high_std = abs(float(_tir_high_html) - STD_TIR_HIGH) < 0.05
    _tar2_v = data.cgm.tar2_percent
    if tar_std is None and _tar_high_std:
        tar_std = tar1  # při horní mezi 10,0 je to totéž číslo
    if tar_std_l1 is None and tar_std is not None:
        tar_std_l1 = max(0.0, round(tar_std - _tar2_v, 1))
    _tar_std_hl = tar_std is not None and tar_std >= 25
    _tar2_hl = _tar2_v >= 5
    _tar_own_rows = "" if _tar_high_std else (
        f'<tr><td>Nad vaším cílem (&gt;{_cislo_cz_d73(_tir_high_html)})</td><td>{_cislo_cz_d73(tar1)}%</td>'
        '<td>vlastní cíl &#8212; bez normy</td></tr>\n'
        '<tr class="dr"><td colspan="3">Čas nad horní mezí vlastního cílového rozmezí pacienta. '
        'Norma &lt;25 % se na něj nevztahuje &#8212; hodnotí se jen řádek Nad 10,0 (mezinárodně).</td></tr>\n'
    )
    _tar_rows_html = (
        _tar_own_rows
        + f'<tr {_b18_hl(_tar_std_hl)}><td>Nad 10,0 (mezinárodně)</td>'
        + f'<td>{"&#8212;" if tar_std is None else f"{_cislo_cz_d73(tar_std)}%"}</td><td>&lt; 25%</td></tr>\n'
        # ⭐ D8-3 (S5-90): definice pásem (L4-01) místo „poškozuje cévy…".
        + f'<tr class="dr{" w" if _tar_std_hl else ""}"><td colspan="3">Hyperglykemie úroveň 1 = '
        + f'{_cislo_cz_d73(HYPER_L1_OD_D83)}&#8211;{_tar2_d83} mmol/L, úroveň 2 = nad {_tar2_d83} mmol/L.'
        + f'{_c_cile}</td></tr>\n'
        + f'<tr><td>{_sub}z toho 10,1&#8211;13,9</td>'
        + f'<td>{"&#8212;" if tar_std_l1 is None else f"{_cislo_cz_d73(tar_std_l1)}%"}</td><td>&#8212;</td></tr>\n'
        + f'<tr {_b18_hl(_tar2_hl)}><td>{_sub}z toho nad 13,9</td>'
        + f'<td>{_cislo_cz_d73(_tar2_v)}%</td><td>&lt; 5%</td></tr>\n'
        # ⭐ D8-3 (S5-90): „riziko DKA" pryč ⇒ definice úrovně 2 (L4-01).
        + f'<tr class="dr{" w" if _tar2_hl else ""}"><td colspan="3">Hyperglykemie úroveň 2 = nad {_tar2_d83} mmol/L'
        + cit("L4-01") + '.</td></tr>'
    )
    # Pre-build BB hypo table rows (avoid ternary in f-string list comp)
    _bb_hypo_rows = ""
    # ⭐ D7-6 (S5-43): BB před hypem dřív červeně / zeleně, sloupec „Nizky BB?"
    # „⚠ Ano / ✓ Ne" ⇒ „BB < 40?" a „Ano / Ne" prostým textem (jako rebound
    # v D7-3; EN přes `<td>Ne</td>`). Nadir hypa červeně zůstává (hypo, L4-01).
    for _bx in bb_hypo_data[:8]:
        _bx_label = "Ano" if _bx.get("low_bb") else "Ne"
        # ⭐ R-1.7 (6. 10. 2026, DO-16): Body Battery je škála 0–100, ne procento ⇒ bez „%".
        _bb_hypo_rows += f'<tr><td>{_bx["hypo_time"]}</td><td style="color:#C62828;font-weight:600">{_cislo_cz_raw_be4(_bx["hypo_nadir"])}</td><td style="color:{NEUTRALNI_TEXT_D73};font-weight:600">{_cislo_cz_raw_be4(_bx["bb_before"])}</td><td>{_bx_label}</td></tr>'
    _bb_hypo_table = f'<table style="margin-top:8px"><thead><tr><th>Čas hypo</th><th>Nadir (mmol/L)</th><th>Prům. BB 2h před</th><th>BB &lt; {BB_NIZKY_PRAH_D76}?</th></tr></thead><tbody>{_bb_hypo_rows}</tbody></table>' if _bb_hypo_rows else ""

    # Pre-format all numeric values for Python 3.11 f-string compatibility
    # ⭐ BE-4 (29. 10. 2026): desetinná místa přes `_cislo_cz_d73` ⇒ český
    # report čárka („6,0 %“), anglický tečka. Dřív `f"{x:.1f}"` ⇒ na jednom
    # řádku „&lt;3,9 … 6.0%“ a dlaždice TIR s tečkou. Jen ZOBRAZENÍ — hodnoty,
    # zaokrouhlení (stejné `.Nf`) i výpočty beze změny; ⛔ nikdy do CSS / JS.
    _fmt__ww_wd_tir_1f = _cislo_cz_d73(_ww_wd_tir)
    _fmt__ww_we_tir_1f = _cislo_cz_d73(_ww_we_tir)
    # ⭐ R-1.3: rozdíl víkend × pracovní dny tiskne `_ww_*_veta_r13`.
    _fmt_bb_basal_r_0f = f"{bb_basal_r:.0f}"
    _fmt_bb_bolus_r_0f = f"{bb_bolus_r:.0f}"
    _fmt_bb_corr_ratio_0f = f"{bb_corr_ratio:.0f}"
    _fmt_bb_corr_success_0f = f"{bb_corr_success:.0f}"
    _fmt_cv_val_1f = _cislo_cz_d73(cv_val)
    # ⭐ D6-8 (S5-28): cíl SD ≤ průměr × 0,33 bez zdroje — sloupec Cíl u SD je „—".
    _fmt_data_cgm_avg_glucose_1f = _cislo_cz_d73(data.cgm.avg_glucose)
    _fmt_data_cgm_cv_percent_1f = _cislo_cz_d73(data.cgm.cv_percent)
    _fmt_data_cgm_sd_glucose_1f = _cislo_cz_d73(data.cgm.sd_glucose)
    _fmt_data_cgm_sensor_active_percent_0f = f"{data.cgm.sensor_active_percent:.0f}"
    _cgm_expected_per_day = data.cgm.expected_readings_per_day
    _fmt_data_cgm_tbr2_percent_1f = _cislo_cz_d73(data.cgm.tbr2_percent)
    _fmt_data_insulin_avg_rapid_daily_1f = _cislo_cz_d73(data.insulin.avg_rapid_daily)
    _fmt_data_insulin_avg_slow_daily_1f = _cislo_cz_d73(data.insulin.avg_slow_daily)
    _fmt_data_insulin_avg_tdd_1f = _cislo_cz_d73(data.insulin.avg_tdd)
    _fmt_data_quality_cgm_coverage_pct_0f = f"{data.quality.cgm_coverage_pct:.0f}"
    # ⭐ R-2 c (majitel 3. 11. 2026): kompletnost s jídly jen za uzavřené dny.
    _fmt_data_quality_completeness_pct_0f = f"{(data.quality.report_completeness_pct if data.quality.report_completeness_pct is not None else data.quality.completeness_pct):.0f}"
    # ⭐ B25.3: „Baseline 02-04h → Dawn 04-08h" pryč (okno 3:00 → probuzení).
    _fmt_day_avg_1f = _cislo_cz_d73(day_avg)
    _fmt_day_tbr1_1f = _cislo_cz_d73(day_tbr1)
    _fmt_day_tbr2_1f = _cislo_cz_d73(day_tbr2)
    _fmt_day_tir_1f = _cislo_cz_d73(day_tir)
    _fmt_eng_cgm_0f = f"{eng_cgm:.0f}"
    _fmt_eng_meals_1f = _cislo_cz_d73(eng_meals)
    _fmt_eng_nfc_1f = _cislo_cz_d73(eng_nfc)
    _fmt_gri_val_0f = f"{gri_val:.0f}"
    _fmt_gri_val_1f = _cislo_cz_d73(gri_val)
    _fmt_isf_overall_2f = _cislo_cz_d73(isf_overall, 2) if isf_overall is not None else "—"
    _fmt_mb_pct_1f = _cislo_cz_d73(mb_pct)
    _fmt_night_avg_1f = _cislo_cz_d73(night_avg)
    _fmt_night_tbr1_1f = _cislo_cz_d73(night_tbr1)
    _fmt_night_below_1f = _cislo_cz_d73(night_below)  # B18.4
    _fmt_day_below_1f = _cislo_cz_d73(day_below)  # B18.4
    _fmt_night_tbr2_1f = _cislo_cz_d73(night_tbr2)
    _fmt_night_tir_1f = _cislo_cz_d73(night_tir)
    _fmt_sleep_r_3f = _carka_d89(f"{sleep_r:.3f}") if sleep_r is not None else "—"  # 1423
    _fmt_tar1_0f = f"{tar1:.0f}"
    _fmt_tar1_1f = _cislo_cz_d73(tar1)
    _fmt_tar2_1f = _cislo_cz_d73(data.cgm.tar2_percent)
    _fmt_tbr1_0f = f"{tbr1:.0f}"
    _fmt_tbr1_1f = _cislo_cz_d73(tbr1)
    # ⭐ 2026-08-27: pod cílem pacienta (pruh „Cas v rozmezich" = rozklad).
    _fmt_below_0f = f"{below_t:.0f}"
    _fmt_below_1f = _cislo_cz_d73(below_t)
    # ── Popisky pruhu „Cas v rozmezich" ────────────────────────────────────
    # ⛔ Pruh je ROZDĚLENÍ CELKU, takže musí být z jedné sady prahů — prahů
    # PACIENTA (pod cílem / v cíli / nad cílem). Dokud se v něm místo „pod
    # cílem" tisklo klinické TBR (fixní 3,9), sečetla se čísla u pacienta
    # s cílem začínajícím pod 3,9 na víc než 100 % (17 + 88 + 0 = 105 %).
    # Klinické „pod 3,9" se proto uvádí VEDLE pruhu jako samostatný údaj —
    # a jen když se od prahu pacienta liší (u výchozích 3,9 by to byla
    # tatáž hodnota dvakrát).
    _bands_low_lbl = f"Pod cílem (&lt;{_cislo_cz_d73(_tir_low_html)})"  # 1432
    _bands_high_lbl = f"Nad cílem (&gt;{_cislo_cz_d73(_tir_high_html)})"  # 1432
    # ⭐ R-1.1 (DO-1): při dolní mezi < 3,9 je klinická hypo NADMNOŽINOU
    # „pod cílem" ⇒ ne „z toho", ale „samostatne" (číslo beze změny).
    _bands_hypo_note = (
        "" if abs(_tir_low_html - 3.9) < 0.05 else
        f" &#183; samostatně klinická hypo &lt;3,9 mmol/L (TBR1): <b>{_fmt_tbr1_1f}%</b>"
        if _r11_samostatne else
        f" &#183; z toho klinická hypo &lt;3,9 mmol/L (TBR1): <b>{_fmt_tbr1_1f}%</b>"
    )
    _fmt_tir_0f = f"{tir:.0f}"
    _fmt_tir_1f = _cislo_cz_d73(tir)
    _fmt_titr_val_1f = _cislo_cz_d73(titr_val)
    _fmt_ww_wd_get__avg_cgm__0__1f = _cislo_cz_d73(ww_wd.get("avg_cgm",0))
    _fmt_ww_wd_get__avg_tdd__0__1f = _cislo_cz_d73(ww_wd.get("avg_tdd",0))
    _fmt_ww_wd_get__cv_percent__0__1f = _cislo_cz_d73(ww_wd.get("cv_percent",0))
    _fmt_ww_we_get__avg_cgm__0__1f = _cislo_cz_d73(ww_we.get("avg_cgm",0))
    _fmt_ww_we_get__avg_tdd__0__1f = _cislo_cz_d73(ww_we.get("avg_tdd",0))
    _fmt_ww_we_get__cv_percent__0__1f = _cislo_cz_d73(ww_we.get("cv_percent",0))
    _fmt_meal_bolus_pct = f"{100-bb_corr_ratio:.0f}"
    _fmt_ppg_avg_peak_1f = _cislo_cz_d73(ppg_avg_peak)
    _fmt_ppg_pct_in_range_0f = f"{ppg_pct_in_range:.0f}"
    _fmt_ppg_avg_time_0f = f"{ppg_avg_time:.0f}"
    _fmt_ppg_pct_above_10_0f = f"{ppg_pct_above_10:.0f}"

    # M181: pre-compute hypo table rows with rate_of_fall column (SG, numeric value)
    def _fall_cell(e: dict) -> str:
        ft = e.get("fall_type")
        rofv = e.get("rate_of_fall")
        if rofv is None:
            return '<td style="color:#888">—</td>'
        # ⭐ D7-3 (S5-99): bez barvy podle rychlosti (dřív rapid červeně,
        # moderate oranžově). Popisek zůstává (❔ D8: práh bez zdroje).
        color = NEUTRALNI_TEXT_D73
        label = "Rychlý" if ft == "rapid" else "Střední" if ft == "moderate" else "Pomalý"
        return f'<td style="color:{color}">{label} ({_cislo_cz_znam_be4(rofv, 2)}/min)</td>'

    def _iob_hypo_cell(e: dict) -> str:
        # ⭐ B24.4 (3. 10. 2026): hlavní = aktivní inzulin PŘI ZAČÁTKU hypa,
        # pod ním 2 h před (doplněk). Starší data bez klíče ⇒ jen 2 h před.
        v2 = e.get("iob_2h_before")
        _doplnek = (f'<br><span style="font-size:9px;color:#777">2 h před: {_cislo_cz_d73(v2)} U</span>'
                    if v2 is not None and "iob_pri_zacatku" in e else '')
        v = e.get("iob_pri_zacatku") if "iob_pri_zacatku" in e else v2
        if v is None:
            return f'<td style="color:#888">—{_doplnek}</td>'
        # ⭐ D7-3 (S5-34): bez hodnotící barvy (dřív > 2,0 U červeně tučně,
        # > 1,0 oranžově, jinak zeleně — prahy bez zdroje; jako D3-4 u stackingu).
        return f'<td style="color:{NEUTRALNI_TEXT_D73};font-weight:400">{_cislo_cz_d73(v)} U{_doplnek}</td>'

    _cause_colors = {
        "Stacking": "#C62828",
        "Velky bolus": "#E65100",
        "Bazalni preucinek": "#1565C0",
        "Tail efekt": "#F57F17",
        "Overcorrection": "#BF360C",
        "Fyzicka zatez": "#7b1fa2",
        "Prodlouzene lacneni (IF)": "#00796B",  # M214
        "Pravdepodobne tail efekt (nezaznam. jidlo)": "#FF8F00",  # M241
        "Pravdepodobne korekce bez zaznamu jidla": "#6D4C41",  # M241
        "Nezjistena": "#888888",
    }
    # ⭐ D7-3 (S5-99): kategorie souvislostí bez barvy (dřív Stacking červeně,
    # Velky bolus oranžově …). Klíče slovníku zůstávají (počty, legenda).
    _cause_colors = {k: NEUTRALNI_TEXT_D73 for k in _cause_colors}
    # ⭐ B24.4 (3. 10. 2026, M-122): popisky = SOUVISLOST (co se v datech
    # stalo), ⛔ ne příčina. Klíče `root_cause` beze změny (barvy, počty).
    _cause_labels = HYPO_SOUVISLOST_KRATCE

    def _cause_cell(e: dict) -> str:
        cause = e.get("root_cause", "Nezjistena")
        color = _cause_colors.get(cause, "#888888")
        label = _cause_labels.get(cause, _esc(cause))
        # ⭐ B24.4: místo „jistota: vysoka" (M241) údaje z dat
        _det = hypo_souvislost_detail(e)
        _det_html = (f'<br><span style="font-size:9px;color:#666;font-weight:400">{_det}</span>'
                     if _det else '')
        return f'<td style="color:{color};font-size:11px;font-weight:600">{label}{_det_html}</td>'

    # M230: TAR root cause colors + labels
    # ⭐ B20.5 + B31.2 (3. 10. 2026, M-123 / M-153): kategorie jsou SOUVISLOSTI
    # (co se v datech stalo před epizodou), ⛔ ne verdikt o příčině. Zmizely
    # „Mala davka" (bez ohledu na porci), „Rebound", „Opozdeny peak (tucne
    # jidlo)" bez pizza příznaku a „vysoky GI" (jídlo GI údaj nemá).
    _tar_cause_colors = {
        "Bez zapsane davky": "#C62828",
        "Davka po jidle": "#E65100",
        "Mensi davka nez obvykle": "#F57F17",
        "Nizky IOB pri jidle": "#AD1457",              # pravidlo 8 (30–120 min)
        "Pozdni vzestup (pizza priznak)": "#4E342E",   # pravidlo 9 (B31.2)
        "Rychly vzestup po jidle": "#FF6F00",
        "Po jidle": "#6D4C41",
        "Po hypu": "#7B1FA2",
        "Stres (Garmin)": "#1565C0",
        "Ranni vzestup": "#F9A825",
        "Nezjistena": "#888888",
    }
    # ⭐ D7-3 (S5-99): kategorie TAR bez barvy (dřív Bez zapsane davky
    # červeně …). Klíče zůstávají — `_tar_cause_key` z nich bere známé kategorie.
    _tar_cause_colors = {k: NEUTRALNI_TEXT_D73 for k in _tar_cause_colors}
    _tar_cause_labels = {
        "Bez zapsane davky": "Bez zapsané dávky",
        "Davka po jidle": "Dávka po jídle",
        "Mensi davka nez obvykle": "Menší dávka na 10 g",
        "Nizky IOB pri jidle": "Nízký IOB při jídle",
        "Pozdni vzestup (pizza priznak)": "Pozdní vzestup (pizza)",
        "Rychly vzestup po jidle": "Rychlý vzestup po jídle",
        "Po jidle": "Po jídle",
        "Po hypu": "Po hypu",
        "Stres (Garmin)": "Stres (Garmin)",
        "Ranni vzestup": "Ranní vzestup",
        "Nezjistena": "Bez zjištěné souvislosti",
    }

    def _tar_cause_key(cause) -> str:
        return cause if cause in _tar_cause_colors else "Nezjistena"

    def _tar_cislo(x, des: int = 1) -> str:
        """Číslo česky: desetinná čárka, bez „,0" (2,0 → 2; 2,5 → 2,5)."""
        _s = f"{float(x):.{des}f}"
        if "." in _s:
            _s = _s.rstrip("0").rstrip(".")
        return _carka_d89(_s)  # D8-9

    def _tar_souvislost_text(e: dict) -> str:
        """⭐ B20.5 + B31.2: popis souvislosti epizody (data, ⛔ ne příčina).
        Např. „2 h po jidle Obed &#8212; 30 g sacharidu, davka 2 U"."""
        sv = e.get("souvislost") or {}
        casti = []
        if sv.get("jidlo_h_pred") is not None:
            _t = (f'{_tar_cislo(sv["jidlo_h_pred"])} h po jídle '
                  f'{_esc(sv.get("jidlo_nazev") or "")}')
            if sv.get("pizza"):
                _t += ' (pizza příznak)'
            _det = []
            if sv.get("sacharidy_g") is not None:
                _det.append(f'{_tar_cislo(sv["sacharidy_g"], 0)} g sacharidů')
            if sv.get("davka_u") is not None:
                _det.append(f'dávka {_tar_cislo(sv["davka_u"])} U')
            elif sv.get("bez_davky"):
                _det.append('bez zapsané dávky (&#177;90 min)')
            if _det:
                _t += ' &#8212; ' + ', '.join(_det)
            casti.append(_t)
            if sv.get("davka_po_jidle_min") is not None:
                casti.append(f'první dávka +{int(sv["davka_po_jidle_min"])} min po jídle')
            if sv.get("u_na_10g") is not None and sv.get("obvykle_u_na_10g") is not None:
                casti.append(f'dávka {_tar_cislo(sv["u_na_10g"], 2)} U na 10 g, '
                             f'obvykle {_tar_cislo(sv["obvykle_u_na_10g"], 2)} U na 10 g')
            if sv.get("iob_pri_jidle") is not None:
                casti.append(f'aktivní inzulin při jídle {_tar_cislo(sv["iob_pri_jidle"], 2)} U')
            if sv.get("vzestup_30min") is not None:
                casti.append(f'vzestup o {_tar_cislo(sv["vzestup_30min"])} mmol/l za 30 min po jídle')
        elif sv:
            casti.append('bez zapsaného jídla 4 h před epizodou')
            if sv.get("stres_prumer") is not None:
                casti.append(f'Garmin stres v hodině před: průměr {int(sv["stres_prumer"])}')
            if sv.get("rano"):
                casti.append('ráno 04&#8211;08 h, ranní vzestup v období zjištěn')
        if sv.get("po_hypu_cas"):
            casti.append(f'po hypu v {_esc(sv["po_hypu_cas"])}')
        return '; '.join(casti)

    def _tar_cause_cell(e: dict) -> str:
        _tc = _tar_cause_key(e.get("root_cause", "Nezjistena"))
        color = _tar_cause_colors.get(_tc, "#888888")
        label = _tar_cause_labels.get(_tc, _tc)
        _popis = _tar_souvislost_text(e)
        _popis_html = (f'<br><span style="font-size:10px;color:#555;font-weight:400">{_popis}</span>'
                       if _popis else '')
        return f'<td style="color:{color};font-size:11px;font-weight:600">{label}{_popis_html}</td>'

    # M193: Rescue data pre-compute
    # ⭐ V3-4 (V5-C, AUDIT-FIX 2.5): z boxu léčby hypo zmizelo kauzální „Léčba
    # zkracuje recovery!" i „Doporučení léčby hypo (orientační): 5–10 g /
    # 10–15 g / 15–20 g" (gramová rada = terapie). Zůstává popis dat
    # (průměrné doby zotavení) + „probrat s lékařem".
    _rescue_stats = adv.get("rescue_stats", {})
    _rescue_total = _rescue_stats.get("total_rescue_events", 0)
    _rescue_paired = _rescue_stats.get("paired_with_hypo", 0)
    _rescue_with_min = _rescue_stats.get("avg_recovery_with_rescue_min")
    _rescue_without_min = _rescue_stats.get("avg_recovery_without_rescue_min")

    # M233: Rescue motivational card — prominent visual comparison (pre-built before template)
    _rescue_motivace_html = ""
    if _rescue_paired >= 1 and _rescue_with_min is not None and _rescue_without_min is not None:
        _rescue_diff_233 = max(0, round(_rescue_without_min - _rescue_with_min))
        _rescue_ratio_233 = round(_rescue_without_min / _rescue_with_min, 1) if _rescue_with_min > 0 else 0.0
        _rescue_ratio_txt_233 = (f" (poměr {_cislo_cz_d73(_rescue_ratio_233)}&#215;)"
                                  if _rescue_ratio_233 >= 1.5 else "")
        _rescue_motivace_html = (
            # ⭐ D2-3 (3. 10. 2026, K-D1-3): obě čísla STEJNOU neutrální barvou,
            # ⛔ 🟢/🔴, ⛔ zelené / červené pozadí (dřív „S léčbou" zeleně,
            # „Bez léčby" červeně = barevné hodnocení). Texty zůstávají.
            f'<div style="margin-top:14px;margin-bottom:6px;border:1px solid #CFD8DC;border-radius:10px;overflow:hidden">'
            f'<div style="background:#ECEFF1;color:#37474F;padding:8px 14px;font-size:12px;font-weight:700">'
            # ⭐ D6-3 (5. 10. 2026, S5-98): „Vliv zaznamenane lecby na dobu
            # zotaveni" → popis (D2-3: doba zotavení bez hodnocení vlivu).
            f'&#9889; Doba zotavení se zapsanou léčbou a bez ní</div>'
            f'<div style="display:flex">'
            f'<div style="flex:1;padding:14px 16px;background:#FAFAFA;text-align:center;border-right:1px solid #CFD8DC">'
            f'<div style="font-size:11px;color:#455A64;font-weight:600;margin-bottom:4px">S léčbou</div>'
            f'<div style="font-size:34px;font-weight:800;color:#37474F">{_rescue_with_min:.0f}</div>'
            f'<div style="font-size:11px;color:#607D8B">minut</div>'
            f'</div>'
            f'<div style="flex:1;padding:14px 16px;background:#FAFAFA;text-align:center">'
            f'<div style="font-size:11px;color:#455A64;font-weight:600;margin-bottom:4px">Bez léčby</div>'
            f'<div style="font-size:34px;font-weight:800;color:#37474F">{_rescue_without_min:.0f}</div>'
            f'<div style="font-size:11px;color:#607D8B">minut</div>'
            f'</div>'
            f'</div>'
            f'<div style="padding:10px 14px;background:#F5F5F5;border-top:1px solid #CFD8DC;'
            f'font-size:12px;color:#455A64;text-align:center">'
            # ⭐ V3-4 (V5-C, M233): POPIS rozdílu, ⛔ kauzální tvrzení „léčba
            # zkracuje" — záznamy léčby nejsou úplné a skupiny nejsou srovnatelné.
            f'&#8594; Se zaznamenanou léčbou trvalo zotavení v průměru o <b>{_rescue_diff_233} min</b> '
            f'kratší{_rescue_ratio_txt_233} (popis dat, ne důkaz účinku; probrat s lékařem).<br>'
            f'<span style="font-size:10px;color:#555">'
            # ⭐ P4 / V5-9 (M233): ⛔ „15 g sacharidů okamžitě" (gramová rada).
            f'Zaznamenaná léčba: {_rescue_paired}/{hypo_count} příhod.</span>'
            f'</div>'
            f'</div>'
        )

    # M203: Post-hypo Rebound Rate pre-compute
    #
    # 🔴 23. 9. 2026 (`GB-REP-REBOUND`): jmenovatel = jen HODNOTITELNÉ příhody
    # (s CGM čtením do 120 min po konci hypo) — `rebound_evaluable` z
    # `_calc_rebound_rate`. Příhoda bez dat v okně je ❔ nehodnotitelná,
    # ⛔ ne „bez reboundu". Mění klinické číslo u pacientů s výpadkem
    # senzoru ⇒ ukazatel VŽDY píše, z kolika příhod se počítal a kolik
    # zůstalo bez dat. 🪤 Starší snapshoty / testovací slovníky klíč
    # `rebound_evaluable` nemají ⇒ fallback na `total_hypos` (staré chování).
    _rebound_data = adv.get("rebound_rate", {})
    _rebound_count = _rebound_data.get("rebound_count", 0)
    _rebound_all = _rebound_data.get("total_hypos", 0)
    _rebound_total = _rebound_data.get("rebound_evaluable")
    if _rebound_total is None:
        _rebound_total = _rebound_all
    _rebound_unevaluable = _rebound_data.get("rebound_unevaluable")
    if _rebound_unevaluable is None:
        _rebound_unevaluable = max(0, _rebound_all - _rebound_total)
    _rebound_pct = _rebound_data.get("rebound_rate_pct")
    # ⭐ D6-4a (5. 10. 2026, S5-06): ⛔ verdikt „Vysoke / Stredni / Nizke riziko
    # rebound hyperglykemie" a ⛔ jeho barva (prahy 20 / 50 % bez zdroje). Jen
    # popis dat: „Vzestup nad 10,0 mmol/L nasledoval po N z M hypo epizod (X %)."
    # Prah = `threshold_mmol` z `_calc_rebound_rate` (mezinarodni > 10,0; starsi
    # payload bez klice ⇒ STD_TIR_HIGH, tataz hodnota), cisla MIMO cesky
    # fragment (`report.d6.rebound_*`).
    _rebound_color = "#455A64"
    _rebound_thr_d64 = _rebound_data.get("threshold_mmol")
    if not isinstance(_rebound_thr_d64, (int, float)):
        _rebound_thr_d64 = STD_TIR_HIGH
    if _rebound_pct is not None:
        _rebound_interp = (
            f'Vzestup nad {_carka_d89(f"{float(_rebound_thr_d64):.1f}")}'  # D8-9
            f' mmol/L následoval po <b>{_rebound_count}</b> z <b>{_rebound_total}</b>'
            f' hypo epizod ({_rebound_pct:.0f} %).')
    else:
        _rebound_interp = "Nedostatek dat"
    # ⭐ „N z M hodnotitelnych prihod" + kolik zustalo bez dat — ⛔ nikdy jen
    # holé procento: lékařka musí vidět, z čeho se počítalo.
    _rebound_unev_str = (f' &#183; {_rebound_unevaluable} bez CGM dat v okně (nehodnoceno)'
                         if _rebound_unevaluable > 0 else '')
    _rebound_val_str = (f'{_rebound_pct:.0f}% ({_rebound_count} z {_rebound_total} hodnotitelných příhod{_rebound_unev_str})'
                        if _rebound_pct is not None
                        else (f'&#8212; ({_rebound_unevaluable} příhod, žádná s CGM daty v okně)'
                              if _rebound_unevaluable > 0 else '—'))
    # ⭐ 23. 9. 2026 (rozhodnutí majitele): DVĚ MĚŘÍTKA jako u TIR — hlavní
    # číslo výš je za 10,0 (verdikt `_rebound_interp` je JEN z něj), vedlejší
    # za horní mezí pacienta se připojí pod něj (`build_rebound_scale_note`).
    _rebound_val_str += build_rebound_scale_note(_rebound_data)
    # M205 → ⭐ B20.6 (3. 10. 2026, M-128): ROZLOŽENÍ doby zotavení z hypa —
    # jen popis dat, ⛔ bez hodnocení. Zotavení = od ZAČÁTKU epizody B20.1 do
    # POTVRZENÉHO konce (15 min souvisle na/nad 3,9), `cgm_epizody` ⇒
    # `export_report.zotaveni_min_b206`. Epizody „konec nepozorován" (výpadek /
    # konec dat) do pásem ⛔ nepatří — řádek „Bez konce v datech: N" zvlášť.
    # 🪤 CO TU BYLO: od NADIRU ke 2 čtením ≥ 4,0 (konec závisel na senzoru),
    # barvy zelená → červená, „≤ 15 min = ideální (ADA pravidlo 15-15)",
    # „> 60 min = kritická — pravděpodobně opožděná léčba" a červené varování
    # „možná příčina: … opožděná léčba". Pravidlo 15-15 říká, KDY zkontrolovat
    # glykémii, ne jak dlouho má zotavení trvat [L5-17 — citace čeká na
    # položku v `report_zdroje.ZDROJE`, NOC-PRESKOCENO B20.6].
    _rz = _hrecov.get("rozlozeni_b206")
    if not isinstance(_rz, dict):
        # Payload ze starší verze (cache reportu) — spočítat z příhod.
        from routers.export_report import rozlozeni_zotaveni_b206
        _rz = rozlozeni_zotaveni_b206(hypo_events)
    _rhist_total = int(_rz.get("s_koncem") or 0)
    _rz_bez_konce = int(_rz.get("bez_konce") or 0)
    _rz_nezname = int(_rz.get("nezname") or 0)
    _rz_extra_html = (
        (f'<div style="font-size:10px;color:#757575;margin:2px 0">'
         f'Bez konce v datech: <b>{_rz_bez_konce}</b> '
         f'(konec epizody nepozorován &#8212; výpadek nebo konec CGM dat); v rozložení nejsou.</div>'
         if (_rz_bez_konce or _rhist_total or _rz_nezname) else '')
        + (f'<div style="font-size:10px;color:#757575;margin:2px 0">'
           f'{_rz_nezname}&#215; bez údaje o době zotavení (data z předchozí verze reportu); '
           f'v rozložení nejsou.</div>' if _rz_nezname else '')
    )
    _rz_1515_html = (
        '<div style="font-size:10px;color:#777;margin-top:5px">'
        '&#8505; Pravidlo 15-15: snězte 15 g rychlých sacharidů a za 15 min zkontrolujte glykemii; '
        'když je pořád pod 3,9, zopakujte.' + cit("L1-19")  # ⭐ D6-6 e (S5-07)
        + ' Není to cíl pro dobu zotavení.</div>'
    )

    def _rbar(n, total, label):
        # ⭐ B20.6: jedna neutrální barva pro všechna pásma (⛔ dobře / špatně).
        pct = round(n / total * 100) if total > 0 else 0
        bar_w = f"{pct}%" if n > 0 else "0%"
        min_w = "4px" if n > 0 else "0"
        count_html = f'<b>{n}</b> ({pct}%)' if n > 0 else '0 (0%)'
        return (f'<div style="display:flex;align-items:center;gap:8px;margin:3px 0">'
                f'<div style="width:88px;font-size:11px;color:#555;text-align:right;flex-shrink:0">{label}</div>'
                f'<div style="flex:1;background:#f0f0f0;border-radius:3px;height:18px;position:relative;overflow:hidden">'
                f'<div style="width:{bar_w};min-width:{min_w};background:#78909C;height:100%;border-radius:3px"></div>'
                f'</div>'
                f'<div style="width:84px;font-size:11px;color:#333;flex-shrink:0">{count_html}</div>'
                f'</div>')

    if _rhist_total >= 3:
        _recovery_hist_html = (
            f'<div style="margin-top:10px;padding:10px 14px;background:#f8f9fc;border-radius:6px;'
            f'border:1px solid #e0e4f0">'
            f'<div style="font-size:11px;font-weight:600;color:#1A237E;margin-bottom:4px">'
            f'&#128200; Rozložení doby zotavení z hypa ({_rhist_total} epizod s potvrzeným koncem)</div>'
            '<div style="font-size:10px;color:#757575;margin:0 0 6px">'
            'Doba zotavení = od začátku hypo epizody (15 min pod 3,9) do potvrzeného konce '
            '(15 min souvisle na/nad 3,9). Jen popis dat, bez hodnocení.</div>'
            + _rbar(_rz.get("0_15", 0), _rhist_total, "0&#8211;15 min")
            + _rbar(_rz.get("16_30", 0), _rhist_total, "16&#8211;30 min")
            + _rbar(_rz.get("31_60", 0), _rhist_total, "31&#8211;60 min")
            + _rbar(_rz.get("nad_60", 0), _rhist_total, "&gt;60 min")
            + _rz_extra_html
            + _rz_1515_html
            + '</div>'
        )
    else:
        _recovery_hist_html = (
            f'<div style="margin-top:10px;padding:8px 14px;background:#f5f5f5;border-radius:6px;'
            f'border-left:3px solid #9E9E9E;font-size:11px;color:#555">'
            f'&#8505; Málo dat &#8212; rozložení doby zotavení se ukazuje od 3 hypo epizod '
            f's potvrzeným koncem. Aktuálně: {_rhist_total}.'
            f'{_rz_extra_html}</div>'
        )

    # M212: Rescue Carbs Efficacy — pre-compute scatter section
    _rescue_eff = adv.get("rescue_efficacy", {})
    _eff_scatter = _rescue_eff.get("scatter", [])
    _eff_count = _rescue_eff.get("count", 0)
    _eff_sufficient = _rescue_eff.get("has_sufficient_data", False)
    _eff_badge = '<span style="background:#FFF9C4;color:#F57F17;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">&#9685; Exploratorní</span>'

    if _eff_sufficient:
        _eff_svg_w, _eff_svg_h = 500, 200
        _eff_lm, _eff_rm, _eff_tm, _eff_bm = 42, 14, 12, 28
        _eff_pw = _eff_svg_w - _eff_lm - _eff_rm
        _eff_ph = _eff_svg_h - _eff_tm - _eff_bm
        # 0071: osa X je v GRAMECH, kdyz gramaz zna kazdy bod (x_unit="g").
        # Jinak zustava v kusech — michat gramy a kusy na jedne ose nelze,
        # "2 kusy" muze byt 2 g (bonbon) i 10 g (kostky).
        _eff_x_unit = _rescue_eff.get("x_unit", "j")
        _eff_in_grams = _eff_x_unit == "g"
        _eff_x_max_v = _rescue_eff.get("x_max", 30.0 if _eff_in_grams else 3.0)
        _eff_y_max_v = _rescue_eff.get("y_max", 60)
        _eff_x_range = (max(float(_eff_x_max_v) + 5.0, 30.0) if _eff_in_grams
                        else max(float(_eff_x_max_v) + 0.5, 3.0))
        _eff_y_range = max(float(_eff_y_max_v) + 15, 60)
        _eff_x_axis_label = ("Množstv\xed rescue (g sacharidů)"
                             if _eff_in_grams
                             else "Množstv\xed rescue (pseudojednotky)")
        _eff_x_axis_desc = ("množstv\xed rescue v GRAMECH sacharidů"
                            if _eff_in_grams
                            else "množstv\xed rescue (pseudojednotky)")

        def _eff_px(amt): return _eff_lm + (amt / _eff_x_range) * _eff_pw
        def _eff_py(rec): return _eff_tm + (1.0 - min(rec, _eff_y_range) / _eff_y_range) * _eff_ph
        # ⭐ B20.6 (3. 10. 2026, M-128): body jednou neutrální barvou — dřív
        # zelená < 30 / oranžová ≤ 60 / červená = hodnocení podle „cílové zóny".
        def _eff_col(rec): return "#5C6BC0"

        _eff_slope = _rescue_eff.get("slope") or 0.0
        _eff_intercept = _rescue_eff.get("intercept") or 0.0
        _eff_tl_y1 = _eff_slope * 0.0 + _eff_intercept
        _eff_tl_y2 = _eff_slope * _eff_x_range + _eff_intercept

        _eff_grid = "".join(
            f'<line x1="{_eff_lm}" y1="{_eff_py(v):.1f}" x2="{_eff_svg_w - _eff_rm}" y2="{_eff_py(v):.1f}" stroke="#eee" stroke-width="1"/>'
            for v in [15, 30, 45, 60, 90] if v <= _eff_y_range
        )
        # ⭐ B20.6: ⛔ „Zóna cíl: zotavení do 30 min" (zelená přerušovaná čára)
        # pryč — doba zotavení nemá cíl (pravidlo 15-15 = kdy zkontrolovat).
        _eff_ref30 = ''
        _eff_trendline = (
            f'<line x1="{_eff_px(0.0):.1f}" y1="{_eff_py(max(0, _eff_tl_y1)):.1f}" '
            f'x2="{_eff_px(_eff_x_range):.1f}" y2="{_eff_py(max(0, _eff_tl_y2)):.1f}" '
            f'stroke="#78909C" stroke-width="1.5" stroke-dasharray="5,3" opacity="0.7"/>'
        )
        # B8: `unit_type` je od 0071 volny popisek z uzivatelskeho katalogu
        # (drive whitelist kostky/lzicky) \u2192 MUSI se escapovat, jde do title="".
        #
        # \u26a0\ufe0f `p.get("x", p["amount"])` NENI opatrnictvi navic. Jadro reportu se
        # CACHUJE na disk (_core_cache_dump) a klic cache obsahuje otisk DAT,
        # NE verzi kodu \u2014 takze hned po nasazeni umi novy template dostat
        # payload postaveny STARYM kodem, ve kterem klic "x" jeste neni.
        # Bez fallbacku by to bylo KeyError = 500 na reportu. Stejny duvod ma
        # `x_unit` default "j": stary payload se pak vykresli presne jako driv.
        _eff_circles = "".join(
            f'<circle cx="{_eff_px(p.get("x", p["amount"])):.1f}" cy="{_eff_py(p["recovery_from_rescue_min"]):.1f}" '
            f'r="5" fill="{_eff_col(p["recovery_from_rescue_min"])}" stroke="white" stroke-width="1.2" opacity="0.88">'
            f'<title>{_cislo_cz_d73(p["amount"])} {_esc(p["unit_type"])}'
            # \u2b50 R2-11 (29. 10. 2026): gramy a nadir s \u010d\u00e1rkou v cs (jen form\u00e1t)
            + (f' (~{_cislo_cz_raw_be4(format(p["grams"], "g"))} g)' if p.get("grams") is not None else '')
            + f' \u2192 {p["recovery_from_rescue_min"]} min od podání léčby (nadir {_cislo_cz_raw_be4(p["nadir"])} mmol/L)</title>'  # D2-3
            f'</circle>'
            for p in _eff_scatter
        )
        _eff_x_ticks = "".join(
            f'<text x="{_eff_px(v):.1f}" y="{_eff_svg_h - 6}" font-size="9" text-anchor="middle" fill="#999">'
            f'{v:.0f}</text>' if _eff_in_grams else
            f'<text x="{_eff_px(v):.1f}" y="{_eff_svg_h - 6}" font-size="9" text-anchor="middle" fill="#999">'
            f'{_cislo_cz_d73(v)}</text>'
            for v in ([5.0, 10.0, 15.0, 20.0, 25.0, 30.0] if _eff_in_grams
                      else [0.5, 1.0, 1.5, 2.0, 2.5, 3.0])
            if v <= _eff_x_range
        )
        _eff_y_ticks = "".join(
            f'<text x="{_eff_lm - 4}" y="{_eff_py(v) + 3:.1f}" font-size="9" text-anchor="end" fill="#999">{v}</text>'
            for v in [0, 15, 30, 45, 60, 90] if v <= _eff_y_range
        )
        # ⭐ R05 (V3-B): optimum se nečte (V3-A ho vrací vždy None).
        _eff_excluded_after = int(_rescue_eff.get("excluded_after_recovery") or 0)
        _eff_bucket_avgs = _rescue_eff.get("bucket_avgs", {})
        # B8/R15: klíč bucketu může nést jednotku z uživatelského katalogu ⇒ escapovat.
        _eff_bucket_text = " | ".join(f'{_esc(k)}: {_esc(v)} min' for k, v in _eff_bucket_avgs.items()) if _eff_bucket_avgs else ""

        _rescue_efficacy_html = (
            # ⭐ D6-3 (5. 10. 2026, S5-98): „Rescue Carbs — efektivita léčby" → popis.
            f'<div class="st" style="margin-top:16px">Z\u00e1chrann\u00e9 sacharidy \u2014 zapsan\u00e1 l\u00e9\u010dba a doba zotaven\u00ed {_eff_badge}</div>'
            f'<div class="se">Scatter plot: {_eff_x_axis_desc} vs. \u010das zotaven\xed od pod\xe1n\xed l\xe9\u010dby. '
            f'Ka\u017ed\xfd bod = jedna hypoglykemick\xe1 p\u0159\xedhoda. Trendov\xe1 linie ukazuje obecn\xfd vztah.'
            # ⭐ RUN8 B4 (R-1.3, 5. 11. 2026): „Postup léčby hypa probrat s lékařem."
            # + L1-19 jen JEDNOU — pod grafem (dřív i tady ⇒ 2× v sekci s daty).
            '</div>'
            f'<svg width="100%" viewBox="0 0 {_eff_svg_w} {_eff_svg_h}" style="max-width:{_eff_svg_w}px;display:block;margin:8px 0">'
            f'{_eff_grid}'
            f'{_eff_ref30}'
            f'<rect x="{_eff_lm}" y="{_eff_tm}" width="{_eff_pw}" height="{_eff_ph}" fill="none" stroke="#ddd" stroke-width="1"/>'
            f'{_eff_trendline}'
            f'{_eff_circles}'
            f'{_eff_x_ticks}'
            f'{_eff_y_ticks}'
            f'<text x="{_eff_lm + _eff_pw // 2}" y="{_eff_svg_h}" font-size="9" text-anchor="middle" fill="#777">{_eff_x_axis_label}</text>'
            f'<text x="10" y="{_eff_tm + _eff_ph // 2}" font-size="9" text-anchor="middle" fill="#777" transform="rotate(-90 10 {_eff_tm + _eff_ph // 2})">Doba od podání léčby (min)</text>'  # D2-3
            f'</svg>'
            # \u2b50 D1-1 (3. 10. 2026): legenda bez hodnocen\u00ed \u2014 body jsou od B20.6
            # jednou neutr\u00e1ln\u00ed barvou, \u26d4 \u201e< 30 zelen\u011b / > 60 \u010derven\u011b" a \u201ec\u00edl
            # 30 min" (zbytek c\u00edlov\u00e9 z\u00f3ny) pry\u010d.
            f'<div style="display:flex;gap:14px;font-size:10px;color:#555;margin:0 0 6px">'
            f'<span style="color:#78909C">\u2014\u2014 trend</span>'
            f'</div>'
            f'<div style="font-size:10px;color:#757575;margin:0 0 6px">'
            f'Doba od podání léčby = doba zotavení (od začátku hypo epizody do potvrzeného konce) '
            f'minus čas podání od začátku epizody. Epizody bez konce v datech v grafu nejsou.</div>'
            # ⭐ R05 (audit 2026-09-23, V3-B): ⛔ žádné „Nejlepší zotavení" /
            # „optimální dávka" — body se liší hloubkou hypa, IOB i časem podání;
            # nejkratší bod nic neříká o „správné" dávce (AUDIT-FIX 2026-06
            # kap. 2.5: jen popis dat). Místo toho průměry podle množství
            # (`bucket_avgs`) a počet léčeb podaných až po zotavení (vyřazeny).
            + (f'<div style="padding:8px 12px;background:#F5F5F5;border-radius:6px;border-left:3px solid #90A4AE;font-size:11px;color:#455A64;margin-bottom:4px">'
               f'Pr\u016fm\u011brn\xe1 doba od pod\xe1n\xed l\xe9\u010dby k zotaven\xed podle mno\u017estv\xed: {_eff_bucket_text}. '
               f'Popis zaznamenan\xfdch dat, ne doporu\u010den\xe1 d\xe1vka &#8212; p\u0159\xedpadn\xe9 z\xe1v\u011bry probrat s l\xe9ka\u0159em.'
               + '</div>'
               if _eff_bucket_text else '')
            + (f'<div style="font-size:10px;color:#757575;margin-bottom:4px">'
               f'{_eff_excluded_after} l\xe9\u010db podan\xfdch a\u017e po zotaven\xed &#8212; do grafu nezahrnuto.</div>'
               if _eff_excluded_after > 0 else '')
            + f'<div style="font-size:10px;color:#888;font-style:italic">Graf popisuje zaznamenan\xe1 data, ne doporu\u010denou d\xe1vku. Postup l\xe9\u010dby hypa probrat s l\xe9ka\u0159em.' + cit("L1-19") + '</div>'
        )
    else:
        # REPORT-FIX 2026-07 (FIX3): _eff_count je pocet PAROVATELNYCH dvojic
        # (hypo + rescue s meritelnym zotavenim), NE celkovy pocet zaznamu lecby.
        # Drive text "Aktualne: N zaznamu lecby" vypadal, jako by pacient temer
        # nic nezaznamenal, i kdyz rescue_events existuji (viz sekce "Lecba
        # hypoglykemie" nize). Zde proto rozlisujeme celkovy pocet vs. parovatelne.
        # _rescue_total = rescue_stats.total_rescue_events (definovano vyse, r. ~2643).
        _rescue_total_recorded = _rescue_total
        _rescue_efficacy_html = (
            # ⭐ D6-3 (5. 10. 2026, S5-98): nadpis a „Nedostatek dat pro analýzu
            # efektivity léčby" → popis (porovnání doby zotavení).
            f'<div class="st" style="margin-top:16px">Z\u00e1chrann\u00e9 sacharidy \u2014 zapsan\u00e1 l\u00e9\u010dba a doba zotaven\u00ed {_eff_badge}</div>'
            f'<div style="padding:12px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555;margin-bottom:6px">'
            f'&#9888; <b>Nedostatek dat pro porovn\u00e1n\u00ed doby zotaven\u00ed.</b><br>'
            + (f'Zaznamenan\xfdch l\xe9\u010deb hypoglykemie: <b>{_rescue_total_recorded}</b> '
               f'(p\u0159ehled n\xed\u017ee v sekci &#129657; <em>L\xe9\u010dba hypoglykemie</em>). '
               if _rescue_total_recorded > 0 else '')
            + f'Pro tento scatter je pot\u0159eba <b>&#8805;3</b> l\xe9\u010dby p\xe1rovateln\xe9 s hypoglykemi\xed a zm\u011b\u0159en\xfdm zotaven\xedm '
            f'(0\u201360 min po za\u010d\xe1tku hypo); aktu\xe1ln\u011b takov\xfdch: <b>{_eff_count}</b>.<br>'
            f'<br><b>Co tato anal\xfdza uk\xe1\u017ee a\u017e bude dostatek dat:</b><br>'
            f'&#8226; Graf: mno\u017estv\xed rescue \u2192 d\xe9lka zotaven\xed<br>'
            f'&#8226; Pr\u016fm\u011brn\xe1 doba zotaven\xed podle mno\u017estv\xed l\xe9\u010dby (popis dat)<br>'
            f'&#8226; Srovn\xe1n\xed: s rescue vs. bez rescue<br>'
            # B31.4 (2. 10. 2026, M-155): l\u00e9\u010dba hypa se zapisuje polo\u017ekou
            # z katalogu nebo v gramech (stary text o cukru v kusech pryc).
            # ⭐ R-1.7 (6. 10. 2026, N-4): „Pro aktivaci: Používejte … Zaznamenávejte …"
            # (pokyn pacientovi) → co chybí (klíč report.r1.lecba_hypa_chybi).
            f'<br><b>Chyb\xed data:</b> z\xe1pisy l\xe9\u010dby hypa v aplikaci (tla\u010d\xedtko &#129657; <em>L\xe9\u010dba hypo</em> &#8212; polo\u017eka z katalogu nebo gramy).'
            f'</div>'
            # \u2b50 R-1.3 (6. 10. 2026): \u26d4 \u201eGraf popisuje zaznamenana data \u2026 Postup
            # lecby hypa probrat s lekarem." u sekce BEZ dat (graf tu nen\u00ed,
            # v\u011bta bez vazby na data). V\u011btev s daty beze zm\u011bny.
        )

    # AUDIT-FIX 2026-07 (kap. 5.1): samostatna sekce "Lecba hypoglykemie" —
    # souhrn rescue_events za obdobi (pocet, odhad g, rozlozeni dne, rebound
    # rate) + tabulka udalosti. Pri 0 udalostech se sekce skryva.
    _rsec = adv.get("rescue_section") or {}
    _rescue_section_html = ""
    if _rsec.get("count", 0) > 0:
        _rs_count = _rsec.get("count", 0)
        _rs_tod = _rsec.get("time_of_day") or {}
        _rs_events = _rsec.get("events") or []
        _rs_total_g = _rsec.get("total_g_est")
        _rs_avg_g = _rsec.get("avg_g_est")
        _rs_reb_pct = _rsec.get("rebound_rate_pct")
        _rs_reb_n = _rsec.get("rebound_count", 0)
        _rs_reb_eval = _rsec.get("rebound_evaluable", 0)
        # ⭐ D6-4a (5. 10. 2026, S5-06): karta bez hodnotici barvy (dřív < 30
        # zelene / < 50 oranzove / jinak cervene — prahy bez zdroje).
        _rs_reb_color = "#888" if _rs_reb_pct is None else "#455A64"
        _rs_total_g_str = f"~{_rs_total_g:g} g" if _rs_total_g is not None else "&#8212;"
        _rs_avg_g_str = f"~{_rs_avg_g:g} g" if _rs_avg_g is not None else "&#8212;"
        _rs_reb_str = (f"{_rs_reb_pct:.0f}&#160;%" if _rs_reb_pct is not None else "&#8212;")

        def _rs_card(label, value, color="#1565C0", note=""):
            return (f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {color}">'
                    f'<div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">{label}</div>'
                    f'<div style="font-size:20px;font-weight:800;color:{color};margin:2px 0">{value}</div>'
                    f'<div style="font-size:9px;color:#999">{note}</div></div>')

        # 0071: kolik gramazi je ODHAD. Lekar musi videt, jak moc cislu verit.
        _rs_n_grams = _rsec.get("n_with_grams", 0)
        _rs_n_est = _rsec.get("n_estimated", 0)
        _rs_ctypes = _rsec.get("carb_type_counts") or {}
        _rs_rows = ""
        for _re in nejnovejsi_r17(_rs_events, 15):  # ⭐ R-1.7 (N-10): posledních 15
            if _re.get("amount") is not None:
                # B8: `unit_type` je od 0071 volny popisek z uzivatelskeho
                # katalogu (drive whitelist kostky/lzicky) → escapovat.
                _re_amt = f'{_re["amount"]:g}' + (
                    f' {_esc(_re["unit_type"])}' if _re.get("unit_type") else "")
            else:
                _re_amt = "&#8212;"
            if _re.get("grams_est") is not None:
                # Vlnovka jen u ODHADU. Deklarovanou gramaz (opsanou z obalu)
                # nesmi report shodit na uroven dopoctu.
                _re_g = (f'~{_re["grams_est"]:g}&#160;g'
                         if _re.get("grams_is_estimate", True)
                         else f'<b>{_re["grams_est"]:g}&#160;g</b>')
            else:
                _re_g = "&#8212;"
            _re_ct = _esc(_re.get("carb_type_label") or "") or "&#8212;"
            _re_cgm = f'{_cislo_cz_d73(_re["cgm_before"])}' if _re.get("cgm_before") is not None else "&#8212;"
            _re_meal = "Ano" if _re.get("after_meal_2h") else "Ne"
            # ⭐ D7-3 (zbytek D6): „ano / ne" neutrálně (dřív ⚠ Ano červeně,
            # ✓ Ne zeleně). Prostý text jako sloupec „Po jidle" vedle.
            if _re.get("rebound") is True:
                _re_reb = 'Ano'
            elif _re.get("rebound") is False:
                _re_reb = 'Ne'
            else:
                _re_reb = '<span style="color:#888">&#8212;</span>'
            _rs_rows += (f'<tr><td style="white-space:nowrap">{_re["datetime_local"]}</td>'
                         f'<td>{_re_amt}</td><td>{_re_g}</td><td>{_re_ct}</td><td>{_re_cgm}</td>'
                         f'<td>{_re_meal}</td><td>{_re_reb}</td></tr>')
        # ⭐ R-1.7 (N-10): tabulka ukazuje posledních 15 (dřív prvních) ⇒ poznámka
        # jednotně `oriznuto_r17` („Zobrazeno 15 z N (nejnovejsi).").
        _rs_more = oriznuto_r17(15, int(_rs_count or 0))
        _rs_tod_str = (f'Noc (00&#8211;06): <b>{_rs_tod.get("noc", 0)}&#215;</b> &nbsp;|&nbsp; '
                       f'Ráno (06&#8211;12): <b>{_rs_tod.get("rano", 0)}&#215;</b> &nbsp;|&nbsp; '
                       f'Odpoledne (12&#8211;18): <b>{_rs_tod.get("odpoledne", 0)}&#215;</b> &nbsp;|&nbsp; '
                       f'Večer (18&#8211;24): <b>{_rs_tod.get("vecer", 0)}&#215;</b>')
        # Typ sacharidu = RYCHLOST NASTUPU (glukoza se vstrebava primo,
        # sacharozu musi telo nejdriv rozstepit) — proto je to v souhrnu.
        _rs_ctype_str = (" &nbsp;|&nbsp; ".join(
            f'{_esc(_RS_CTYPE_LABELS.get(k, k))}: <b>{v}&#215;</b>'
            for k, v in sorted(_rs_ctypes.items(), key=lambda kv: -kv[1])
        ) if _rs_ctypes else "")
        _rs_est_note = (
            f'{_rs_n_est} z {_rs_n_grams} gramáží je <b>odhad</b> '
            f'(dopočet z pseudojednotky nebo neověřená položka katalogu).'
            if _rs_n_grams and _rs_n_est else
            (f'Všech {_rs_n_grams} gramáží uživatel potvrdil z obalu.'
             if _rs_n_grams else '')
        )
        _rescue_section_html = (
            f'<div class="sec"><div class="st">&#129657; Léčba hypoglykemie (rescue) {EB}</div>'
            f'<div class="se">Souhrn zaznamenaných léčb hypoglykemie za {data.period_days} dní (tlačítko &#129657; v aplikaci). '
            # ⭐ D6-6 e (S5-92): „~5 g dle ADA 15-15" smazáno — zdroj pro gramy na
            # pseudojednotku není (výpočet odhadu beze změny).
            f'Sacharidy jsou v <b>gramech</b>; <b>~</b> před hodnotou = ODHAD (dopočet z pseudojednotky, '
            f'nebo neověřená gramáž položky katalogu), tučně = uživatel gramáž potvrdil z obalu. '
            # ⭐ D8-5 (6. 10. 2026, S5-95): „Typ cukru nese rychlost nastupu…" pryč
            # (obecný výklad bez zdroje, rozhodnutí 8).
            f'<b>Rebound</b> = glykemie &gt;10,0 mmol/L do 2&#160;h po léčbě (přestřelení do TAR). Časy: Europe/Prague.</div>'
            f'<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:10px 0">'
            + _rs_card("Epizod léčby", f"{_rs_count}&#215;", "#1565C0", f"za {data.period_days} dní")
            + _rs_card("Celkem sacharidů", _rs_total_g_str, "#1565C0",
                       f"z {_rs_n_grams} událostí s gramáží")
            + _rs_card("Průměr na epizodu", _rs_avg_g_str, "#1565C0", "zaznamenané gramy")  # ⭐ P4 / V5-9
            + _rs_card("Rebound rate", _rs_reb_str, _rs_reb_color,
                       f"{_rs_reb_n} z {_rs_reb_eval} hodnotitelných")
            + f'</div>'
            f'<div style="font-size:11px;color:#555;padding:6px 10px;background:#f8f9ff;border-radius:6px;margin-bottom:8px">'
            f'<b>Rozložení dne:</b> {_rs_tod_str}'
            + (f'<br><b>Typ sacharidu:</b> {_rs_ctype_str}' if _rs_ctype_str else '')
            + (f'<br><span style="color:#777">{_rs_est_note}</span>' if _rs_est_note else '')
            + '</div>'
            f'<table><thead><tr><th>Datum / čas</th><th>Množství</th><th>Sacharidy</th><th>Typ cukru</th>'
            f'<th>CGM před (mmol/L)</th><th>Po jídle &#177;2h</th><th>Rebound &gt;10 do 2h</th></tr></thead>'
            f'<tbody>{_rs_rows}</tbody></table>'
            + _rs_more
            + f'<div style="font-size:10px;color:#888;font-style:italic;margin-top:6px">'
            # ⭐ D6-4a (S5-06): ⛔ „Vysoky rebound rate (>30 %) naznacuje prekorigovani".
            f'CGM před = poslední senzorové čtení max 20 min před podáním. '
            f'Události bez CGM dat v následném 2h okně se do rebound rate nepočítají.</div>'
            f'</div>'
        )

    # ⭐ 2026-08-26 / rozsireno 2026-08-27: "Glykemie behem aktivity a po ni"
    # (widget v2 / migrace 0076).
    #
    # ⭐⭐ SEKCE JE STAVENA TAK, ABY SE DALA PRECIST ZA MINUTU.
    #    Lekarka nema cas listovat vypisem treninku. Nahore jsou proto CTYRI
    #    karty (kolik aktivit, kolikrat hypo behem, kolikrat POZDNI hypo, z toho
    #    v noci) a jednoradkovy rozpad podle typu zateze. Tabulka pod tim je az
    #    doklad k tem cislum, ne hlavni sdeleni.
    #
    # ⛔ ZAMERNE ZADNE PRUMERY A ZADNE SROVNANI PODLE TYPU SPORTU. Karty jsou
    #    prosty POCET ("3 ze 7"), ne statistika. Research: na srovnani typu je
    #    potreba ~20 aktivit v KAZDE kategorii (mesice dat). Do te doby by to
    #    byl sum vydavany za zjisteni.
    # ⛔ A uz vubec zadne doporuceni k davkovani.
    #
    # ⭐ POCET CGM BODU JE V TABULCE VZDY. Krivka, ktera vypada plynule, ale
    #    stoji na trech bodech, je horsi nez zadna — a Libre ma diry (KB).
    # ⭐ "bez dat" u pozdniho okna NENI totez co "hypo nebylo". Sloupec to
    #    rozlisuje, protoze je to rozdil mezi "nic se nestalo" a "nemerili jsme".
    #
    # Vypocet je cely v services/activity_glucose_service.py; tady je jen
    # vykresleni.
    _ag = adv.get("activity_glucose") or {}
    # ⭐ D8-3 (6. 10. 2026, S5-89 / S5-132 / S5-37, T-12 / T-13): JEDNA podoba
    # vět o noční hypoglykémii a zátěži (sekce aktivit, pravidlo, noční profil,
    # sekce příhod). ⛔ „pacient je nevnima", „bezpecnostni priorita c.1",
    # „Ref: ADA Standards 2025", „typicky ve spanku", „nejnebezpecnejsi".
    # Značky MIMO české fragmenty. Stojí ZA `_ag = …`: testy sekce aktivit
    # exekuují blok od `_ag` po „M208".
    _c_nocni_hypo_d83 = cit("L5-46")
    _veta_nocni_hypo_d83 = (
        'Noční hypoglykemie bývá bez příznaku' + _c_nocni_hypo_d83
        + '; po intenzivní zátěži je riziko opožděné hypoglykemie' + cit("L4-22b") + '. '
    )
    _sport_glucose_html = ""
    if (not _ag.get("available")) and _ag.get("watch_active"):
        # ⭐ POZITIVNI DETEKCE (pravidlo z KB): hodinky v obdobi neco poslaly,
        #    ale ani jedna dokoncena aktivita nedorazila. Mlceni sekce by tady
        #    bylo dvojznacne — "nesportoval" vs. "sber aktivit se tise rozbil".
        #    Jeden radek to rozhodne. Kdyz hodinky neposlaly NIC, sekce se
        #    nezobrazi vubec (uzivatel proste Garmin nema).
        _sport_glucose_html = (
            f'<div class="sec"><div class="st">&#127939; Glykemie během aktivity a po ní {EB}</div>'
            f'<div class="se">Hodinky Garmin v tomto období data odesílaly, ale '
            f'<b>nedorazila žádná dokončená aktivita</b>. Buď se v období netrénovalo, '
            f'nebo se aktivita neuložila jako sportovní záznam (např. jen kroky). '
            f'Sekce se vypíše, jakmile přijde první aktivita.</div></div>'
        )
    elif _ag.get("available") and _ag.get("count", 0) > 0:
        def _num(v, unit="", nd=1):
            return f'{v:.{nd}f}{unit}' if isinstance(v, (int, float)) else "&#8212;"

        def _ag_card(label, value, color="#1565C0", note=""):
            return (f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {color}">'
                    f'<div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">{label}</div>'
                    f'<div style="font-size:20px;font-weight:800;color:{color};margin:2px 0">{value}</div>'
                    f'<div style="font-size:10px;color:#888">{note}</div></div>')

        # Barvy typu zateze. Aerobni vs. anaerobni musi jit rozeznat na prvni
        # pohled — pusobi na glykemii OPACNE, to je cely duvod toho sloupce.
        _AG_LOAD_COLOR = {"aerobic": "#1565C0", "anaerobic": "#EF6C00",
                          "mixed": "#6A1B9A", "rest": "#757575",
                          "unknown": "#9E9E9E"}
        _ag_n = _ag.get("count", 0)
        _ag_thr = _ag.get("hypo_threshold", 3.9)
        _ag_late_from_h = int(_ag.get("late_from_min", 240) // 60)
        _ag_late_h = int(_ag.get("late_min", 720) // 60)
        _ag_post_h = int(_ag.get("post_min", 360) // 60)
        _ag_eval = _ag.get("late_evaluable_count", 0)

        _ag_rows = ""
        # ⭐ R-1.7 (N-10): aktivity beze změny — prvních 20 s pravdivou poznámkou
        # „Zobrazeno prvnich 20 z N aktivit." už tu byla; blok se v testech
        # (`test_garmin_activities_2026_08._render_activity_section`) spouští
        # samostatně ⇒ ⛔ bez závislosti na helperech modulu.
        for _a in (_ag.get("activities") or [])[:20]:
            _ag_delta = _a.get("delta")
            if isinstance(_ag_delta, (int, float)):
                # ⭐ D7-6 (S5-38): vzestup červeně / pokles zeleně ⇒ neutrálně
                # (#455A64 natvrdo: blok spouští `exec` v test_garmin_activities).
                _ag_dtxt = f'<span style="color:#455A64;font-weight:700">{_cislo_cz_znam_be4(_ag_delta)}</span>'
            else:
                _ag_dtxt = "&#8212;"
            # Vzdalenost je u glykemie druhoradá — vejde se k nazvu aktivity,
            # aby v tabulce zbylo misto na to podstatne (hypo, IOB, sacharidy).
            _ag_dist = (f' <span style="color:#999;font-size:10px">&#183; {_cislo_cz_d73(_a["distance_m"] / 1000)}&#160;km</span>'
                        if isinstance(_a.get("distance_m"), (int, float)) else "")
            _ag_lt = _a.get("load", "unknown")
            _ag_load_cell = (
                f'<span style="background:{_AG_LOAD_COLOR.get(_ag_lt, "#9E9E9E")}1A;'
                f'color:{_AG_LOAD_COLOR.get(_ag_lt, "#9E9E9E")};border-radius:4px;'
                f'padding:1px 6px;font-size:10px;font-weight:700;white-space:nowrap">'
                f'{_esc(_a.get("load_label", "neurčeno"))}</span>'
            )
            _ag_hr = (f'{_a["hr_avg"]:.0f}' if isinstance(_a.get("hr_avg"), (int, float))
                      else "&#8212;")
            _ag_hr_n = _a.get("hr_samples", 0) or 0
            # Pocet vzorku tepu VEDLE prumeru, ne schovany: "110 bpm z 2 vzorku"
            # je uplne jina informace nez "110 bpm z 40 vzorku".
            _ag_hr_cell = (f'{_ag_hr} <span style="color:#999;font-size:10px">'
                           f'({_ag_hr_n}&#215;)</span>' if _ag_hr_n else "&#8212;")
            _ag_pts = _a.get("cgm_points_during", 0)
            _ag_pts_cell = (f'<span style="color:#C62828;font-weight:700">{_ag_pts}</span>'
                            if _a.get("low_confidence") else f'{_ag_pts}')
            _ag_pts_all = (f'{_ag_pts_cell}&#160;/&#160;{_a.get("cgm_points_after", 0)}'
                           f'&#160;/&#160;{_a.get("cgm_points_late", 0)}')
            # Minimum behem aktivity — cerveny, kdyz to byla hypoglykemie.
            _ag_min_d = (f'<span style="color:#C62828;font-weight:700">{_num(_a.get("min_during"))}</span>'
                         if _a.get("hypo_during") else _num(_a.get("min_during")))
            _ag_min_a = (f'<span style="color:#C62828;font-weight:700">{_num(_a.get("min_after"))}</span>'
                         if _a.get("hypo_after") else _num(_a.get("min_after")))
            # ⭐ Pozdni hypo — hlavni sloupec teto sekce.
            if not _a.get("late_evaluable"):
                _ag_late_cell = '<span style="color:#bbb;font-size:11px">bez dat</span>'
            elif _a.get("hypo_late"):
                _ag_moon = (' <span title="lokální noc 00:00-05:59">&#127769;</span>'
                            if _a.get("hypo_late_nocturnal") else '')
                _ag_late_cell = (f'<span style="color:#C62828;font-weight:800">'
                                 f'{_num(_a.get("hypo_late_min"))}</span>{_ag_moon}'
                                 f'<br><span style="font-size:10px;color:#888">'
                                 f'{_esc(_a.get("hypo_late_at_local") or "")}</span>')
            else:
                # ⭐ D7-3 (S5-134): „ne" neutrálně (dřív zeleně).
                _ag_late_cell = '<span style="color:#455A64">ne</span>'
            # Sacharidy (jidlo) a rescue ZVLAST — rescue je lecba, ne svacina.
            _ag_carb_n = _a.get("carbs_around_n", 0) or 0
            _ag_carb_g = _a.get("carbs_around_g")
            if not _ag_carb_n:
                _ag_carb_txt = "&#8212;"
            elif isinstance(_ag_carb_g, (int, float)):
                _ag_carb_txt = f'{_ag_carb_g:g}&#160;g'
                if _a.get("carbs_unknown_n"):
                    _ag_carb_txt += f' <span style="color:#F9A825;font-size:10px">+{_a["carbs_unknown_n"]}&#215;?</span>'
            else:
                _ag_carb_txt = f'<span style="color:#F9A825">?&#160;g</span> <span style="color:#999;font-size:10px">({_ag_carb_n}&#215; jídlo)</span>'
            if _a.get("rescue_n"):
                _ag_resc_g = _a.get("rescue_g")
                _ag_resc = (f'{_ag_resc_g:g}&#160;g' if isinstance(_ag_resc_g, (int, float))
                            else f'{_a["rescue_n"]}&#215;')
                _ag_carb_txt += (f'<br><span style="color:#C62828;font-size:10px">'
                                 f'&#129657; rescue {_ag_resc}</span>')
            _ag_rows += (
                f'<tr><td style="white-space:nowrap">{_esc(_a.get("date_local", ""))} '
                f'{_esc(_a.get("time_local", ""))}&#8211;{_esc(_a.get("end_time_local", ""))}</td>'
                f'<td>{_esc(_a.get("label", ""))}{_ag_dist}</td>'
                f'<td>{_ag_load_cell}</td>'
                f'<td>{_a.get("duration_min", 0)}&#160;min</td>'
                f'<td>{_num(_a.get("iob_start"), nd=1)}</td>'
                f'<td style="white-space:nowrap">{_num(_a.get("cgm_start"))} &#8594; '
                f'{_num(_a.get("cgm_end"))} &nbsp;{_ag_dtxt}</td>'
                f'<td>{_ag_min_d}</td>'
                f'<td>{_ag_min_a}</td>'
                f'<td style="white-space:nowrap">{_ag_late_cell}</td>'
                f'<td style="white-space:nowrap">{_ag_carb_txt}</td>'
                f'<td>{_ag_pts_all}</td>'
                f'<td>{_ag_hr_cell}</td></tr>'
            )
        # ── karty: co ma lekarka videt driv, nez zacne cist tabulku ─────────
        _ag_hypo_d = _ag.get("hypo_during_count", 0)
        _ag_hypo_l = _ag.get("hypo_late_count", 0)
        _ag_hypo_ln = _ag.get("hypo_late_nocturnal_count", 0)
        # ⛔⭐ ZELENÁ NULA NAD NULOU DAT (oprava 2026-08-27).
        #
        # Karty svítily ZELENĚ vždy, když počet vyšel 0 — i tehdy, když CGM
        # během ani jedné aktivity neměřilo. U sportu je to běžné (senzor pod
        # pásem, ztráta Bluetooth při běhu, konec životnosti). „0× hypo během
        # zátěže" zeleně a „nikdy jsme se během zátěže nedívali" jsou dvě
        # opačná zjištění a doktorka je z karty nerozliší.
        # Nula bez hodnotitelných aktivit → ŠEDÉ „—".
        _ag_eval_d = _ag.get("during_evaluable_count", _ag_n)
        _ag_hypo_d_val = f"{_ag_hypo_d}&#215;" if _ag_eval_d else "&#8212;"
        # ⭐ D7-3 (S5-134): počty hyp u aktivit neutrálně (dřív > 0 červeně,
        # 0 zeleně); „—" bez hodnotitelných aktivit zůstává šedé. #455A64 =
        # NEUTRALNI_TEXT_D73 natvrdo: test_garmin_activities blok spouští
        # izolovaně (exec) bez konstant modulu.
        _ag_hypo_d_col = "#455A64" if _ag_eval_d else "#9E9E9E"
        _ag_hypo_d_note = (f"z {_ag_eval_d} hodnotitelných aktivit" if _ag_eval_d
                           else f"CGM neměřilo ani u 1 z {_ag_n} aktivit")
        _ag_hypo_l_val = f"{_ag_hypo_l}&#215;" if _ag_eval else "&#8212;"
        _ag_hypo_l_col = "#455A64" if _ag_eval else "#9E9E9E"  # ⭐ D7-3
        _ag_hypo_l_note = (f"hodnotitelných {_ag_eval} z {_ag_n}" if _ag_eval
                           else f"v poznim okně neměřilo CGM (0 z {_ag_n})")
        _ag_hypo_ln_val = f"{_ag_hypo_ln}&#215;" if _ag_eval else "&#8212;"
        _ag_cards = (
            '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:10px 0">'
            + _ag_card("Aktivit v období", f"{_ag_n}&#215;", "#1565C0",
                       f"za {data.period_days} dní")
            + _ag_card("Hypo během zátěže", _ag_hypo_d_val,
                       _ag_hypo_d_col, _ag_hypo_d_note)
            + _ag_card(f"Pozdní hypo ({_ag_late_from_h}&#8211;{_ag_late_h}&#160;h po)",
                       _ag_hypo_l_val, _ag_hypo_l_col, _ag_hypo_l_note)
            + _ag_card("Z toho v noci", _ag_hypo_ln_val,
                       "#455A64", "lokálně 00:00&#8211;05:59")  # ⭐ B20.2: noc = denni_okna.NOC; ⭐ D7-3 bez červené
            + '</div>'
        )
        # Rozpad podle typu zateze — jeden radek, prosty pocet.
        _ag_by_load = _ag.get("by_load") or {}
        _ag_load_line = " &nbsp;|&nbsp; ".join(
            f'<span style="color:{_AG_LOAD_COLOR.get(_k, "#9E9E9E")};font-weight:700">'
            f'{_esc(_v.get("label") or _k)}</span>: <b>{_v["n"]}&#215;</b>'
            + (f' <span style="color:#C62828">(pozdní hypo {_v["hypo_late"]}&#215;)</span>'
               if _v.get("hypo_late") else '')
            for _k, _v in _ag_by_load.items()
        )
        _ag_load_box = (
            f'<div style="font-size:11px;color:#555;padding:6px 10px;background:#f8f9ff;'
            f'border-radius:6px;margin-bottom:8px"><b>Podle typu zátěže:</b> {_ag_load_line}'
            # ⭐ RUN8 B4 (R-1.5, 5. 11. 2026): obecná věta „Aerobni zatez glykemii
            # typicky srazi …, anaerobni ji naopak zveda" + L4-27 pryč — ZDROJE.md
            # u L4-27 má ověřený jen abstrakt (stejná slabina jako smazaný box DO-10).
            # Zůstává jen poctivé upozornění na hrubé zařazení (+ mezera „oboji. Slouzi").
            f'<br><span style="color:#777">&#9888; Zařazení je <b>hrubé zjednodušení</b> podle druhu sportu &#8212; '
            f'rozhoduje intenzita, a totéž kolo může být obojí. Slouží k řazení dat.</span></div>'
            if _ag_load_line else ''
        )
        _ag_low = _ag.get("low_confidence_count", 0)
        _ag_low_note = (
            f'<div style="font-size:11px;color:#C62828;margin-top:6px">&#9888; '
            f'{_ag_low} z {_ag_n} aktivit má pod 3 CGM body uvnitř intervalu '
            f'&#8212; u nich se z glykemie během zátěže nic vyčíst nedá '
            f'(červeně ve sloupci CGM bodů).</div>'
            if _ag_low else ''
        )
        _ag_eval_note = (
            f'<div style="font-size:11px;color:#F9A825;margin-top:4px">&#9888; '
            f'U {_ag_n - _ag_eval} z {_ag_n} aktivit nejsou v okně '
            f'{_ag_late_from_h}&#8211;{_ag_late_h}&#160;h po skončení žádná CGM data '
            f'&#8212; pozdní hypoglykemii u nich nelze ani potvrdit, ani vyloučit '
            f'(&#8222;bez dat&#8220; ve sloupci).</div>'
            if _ag_eval < _ag_n else ''
        )
        _ag_more = (f'<div style="font-size:10px;color:#888;margin-top:4px">'
                    f'Zobrazeno prvních 20 z {_ag_n} aktivit.</div>'
                    if _ag_n > 20 else "")
        _sport_glucose_html = (
            f'<div class="sec"><div class="st">&#127939; Glykemie během aktivity a po ní {EB}</div>'
            f'<div class="se">Dokončené aktivity zaznamenané hodinkami Garmin (Connect IQ), '
            # ⭐ D8-3 (6. 10. 2026, S5-37 / T-13): ⛔ „nejnebezpecnejsi", „4–12 h",
            # „typicky v noci, ve spanku" ⇒ dvě věty jako v pravidle (S5-132)
            # s cit("L5-46") a cit("L4-22b"). Okno 4–12 h zůstává jen jako
            # definice počítání („Pozdni hypo = …" níž).
            f'položené na CGM křivku. <b>Proč to tu je:</b> '
            + _veta_nocni_hypo_d83
            + 'Z holé CGM křivky není vidět, kdy se cvičilo.<br>'
            f'<b>IOB</b> = aktivní inzulin na startu aktivity (U). '
            f'<b>CGM start &#8594; konec</b> = glykemie na začátku a na konci zátěže, za tím změna. '
            f'<b>Min. po</b> = nejnižší hodnota do {_ag_post_h}&#160;h po skončení. '
            f'<b>Pozdní hypo</b> = hodnota pod {_cislo_cz_d73(_ag_thr)}&#160;mmol/L v okně '
            f'{_ag_late_from_h}&#8211;{_ag_late_h}&#160;h po skončení (&#127769; = lokální noc); '
            f'&#8222;bez dat&#8220; znamená, že CGM tou dobou neměřilo &#8212; '
            f'to <b>není</b> totéž co &#8222;hypo nebylo&#8220;. '
            f'<b>Sacharidy</b> = jídlo hodinu před až hodinu po aktivitě; '
            f'&#129657; rescue (léčba hypoglykemie) se vede zvlášť, protože to není svačina. '
            f'<b>CGM body</b> = kolik měření křivka během&#160;/&#160;po&#160;/&#160;v pozdním okně '
            f'opravdu má &#8212; číslo pod 3 znamená, že křivka je dojem, ne měření. '
            f'<b>Tep</b> = průměr z vlastních vzorků hodinek, v závorce jejich počet.<br>'
            f'<span style="color:#777">Za hypoglykemii se považují <b>aspoň dvě po sobě jdoucí</b> '
            f'čtení pod {_cislo_cz_d73(_ag_thr)}&#160;mmol/L (stejná hranice jako v TIR výše) &#8212; jeden '
            f'osamocený bod bývá kompresní artefakt. Počítáno jen ze senzorových CGM hodnot, '
            f'které prošly kontrolou kvality (stejný filtr jako zbytek reportu). Zobrazují se '
            f'JEDNOTLIVÉ aktivity a prostý POČET událostí, ne průměry &#8212; na závěry typu '
            f'&#8222;po kole klesáš víc než po běhu&#8220; je potřeba řádově desítky aktivit '
            f'v každé kategorii, a ty zatím nejsou.</span></div>'
            + _ag_cards + _ag_load_box
            + f'<table><thead><tr><th>Datum / čas</th><th>Aktivita</th><th>Typ zátěže</th>'
            f'<th>Trvání</th><th>IOB start</th><th>CGM start &#8594; konec</th>'
            f'<th>Min. během</th><th>Min. po ({_ag_post_h}&#160;h)</th>'
            f'<th>Pozdní hypo ({_ag_late_from_h}&#8211;{_ag_late_h}&#160;h)</th>'
            f'<th>Sacharidy</th><th>CGM body</th><th>Tep &#216;</th></tr></thead>'
            f'<tbody>{_ag_rows}</tbody></table>'
            + _ag_more + _ag_low_note + _ag_eval_note
            + f'<div style="font-size:10px;color:#888;font-style:italic;margin-top:6px">'
            f'Sekce popisuje, co se stalo. &#8212; Neobsahuje a nesmí obsahovat doporučení, '
            f'jak upravit dávku před sportem; to patří výhradně osetrujicimu lékaři. '
            f'Zařazení podle typu zátěže slouží k řazení dat a samo o sobě nesmí ovlivnit '
            f'dávkování.</div>'
            f'</div>'
        )

    # M208: ISF always visible — pre-compute as own sub-section (3 states)
    # ⭐ B24.3 (3. 10. 2026, M-120, M-129 bod 1): ISF jen z `isf_service`;
    # texty podle SKUTEČNÉHO výpočtu (konstanty `isf_service`, K5-1), ⛔ bez
    # obecného „ráno bývá ISF nižší" a ⛔ bez výzvy „Pro aktivaci: Podávejte
    # korekční bolusy…" (člověk s ISF ~1 by „kvůli aktivaci" dal korekci ⇒
    # riziko hypa). Stavy: ok / malo_korekci / nepodarilo_se (bez čísel).
    # ⭐ Z-1 D7-D8 (3. 11. 2026): žlutě jako ostatní odznaky „Exploratorni“.
    _isf_badge ='<span style="background:#FFF9C4;color:#F57F17;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">&#9685; Exploratorní</span>'
    _isf_heading = f'<div class="st" style="margin-top:16px">ISF odhad (Insulin Sensitivity Factor) {_isf_badge}</div>'
    _isf_se = f'<div class="se">{isf_vysvetleni_b243()}<br>Nikdy neměňte dávkování bez konzultace s lékařem.</div>'
    _isf_never = ('<div style="border:2px solid #C62828;border-radius:8px;padding:10px 14px;margin-top:10px;background:#FFF5F5">'
                  '<span style="color:#C62828;font-weight:700;font-size:12px">&#9888; UPOZORNĚNÍ:</span>'
                  ' <span style="font-size:11px;color:#C62828">ISF hodnoty jsou orientační vypočtené z historických dat.'
                  ' NIKDY neměňte dávkování bez konzultace s lékařem.</span></div>')
    _isf_box = ('<div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;'
                'border-radius:0 6px 6px 0;font-size:12px;color:#555;margin-bottom:6px">&#9888; ')
    if _isf_stav == "nepodarilo_se":
        _isf_section_html = (
            _isf_heading
            + _isf_box + ISF_TEXT_NEPODARILO_B243 + '</div>'
            + _isf_se
            + _isf_never
        )
    elif not _isf_any_with_samples:
        _isf_section_html = (
            _isf_heading
            + _isf_box + ISF_TEXT_MALO_KOREKCI_B243 + '</div>'
            + _isf_se
            + _isf_never
        )
    else:
        _isf_barchart = (
            '<div class="st" style="margin-top:12px">ISF podle denní doby</div>'
            '<div style="height:180px"><canvas id="isfBarChart"></canvas></div>'
            '<div class="se">Medián ISF po blocích dne; zelená = blok splňuje minimum pro návrh dávky '
            '(&#8805;&#160;5 korekcí), šedá = méně korekcí. ORIENTAČNÍ &#8212; probrat s lékařem.</div>'
        ) if isf_has_data else ''
        _isf_section_html = (
            _isf_heading
            + f'<table><thead><tr><th>Blok</th><th>ISF</th><th>Spolehlivost</th><th>Počet korekcí</th></tr></thead><tbody>{isf_html}</tbody></table>'
            + (f'<div style="font-size:12px;margin:6px 0">Celý den: <b>{_fmt_isf_overall_2f} mmol/L/U</b></div>'
               if isf_overall is not None else '')
            + _isf_se
            + _isf_barchart
            + _isf_never
        )

    # ⭐⭐ V2c-7 (V3-B): sekce ISF z `isf_service.odhad_isf` (= návrh dávky).
    if _isf_od is not None:
        _isf_od_k = str(_isf_od.get("k_okamziku") or "")
        _isf_od_k_lbl = _local_day_iso(_isf_od_k) if _isf_od_k else ""
        try:
            _isf_od_k_lbl = datetime.fromisoformat(_isf_od_k_lbl).strftime("%d.%m.%Y")
        except (TypeError, ValueError):
            pass

        def _isf_num(v) -> str:
            return _carka_d89(f'{float(v):.2f}') if isinstance(v, (int, float)) else '&#8212;'  # D8-9

        def _isf_od_row(label: str, u: dict, minimum: int) -> str:
            _n = int(u.get("pocet_korekci") or 0)
            _rz = u.get("rozsah") or None
            _rz_txt = (f'{_isf_num(_rz[0])}&#8211;{_isf_num(_rz[1])}'
                       if isinstance(_rz, (list, tuple)) and len(_rz) == 2 else '&#8212;')
            _ok = bool(u.get("pouzitelny"))
            _use = ('<span style="color:#2E7D32">ano (&#8805;&#160;' + str(minimum) + ' korekcí)</span>' if _ok
                    else f'<span style="color:#757575">ne &#8212; málo korekcí ({_n} z {minimum})</span>')
            _val_style = '' if _ok else ' style="color:#9E9E9E"'
            return (f'<tr><td>{label}</td><td{_val_style}>{_isf_num(u.get("isf"))}</td>'
                    f'<td style="color:#777">{_rz_txt}</td><td>{_n}</td><td>{_use}</td></tr>')

        _isf_od_rows = "".join(
            _isf_od_row(ISF_BLOK_POPISKY.get(b.get("blok"), _esc(b.get("blok"))), b,
                        int(_isf_od.get("min_blok") or 5))
            for b in _isf_od_bloky
        ) + _isf_od_row('<b>Celý den</b>', _isf_od_den, int(_isf_od.get("min_den") or 10))
        # ⭐ B24.3 (3. 10. 2026): historie starých snímků se už nevypisuje —
        # `insulin.isf_estimates` je nově z téhož odhadu (`isf_service`), ne
        # ze snímků. Bez jediné hodnoty ⇒ věta „ISF zatim nelze odhadnout…".
        _isf_hist_html = ('' if _isf_any_with_samples else
                          '<div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;'
                          'border-radius:0 6px 6px 0;font-size:12px;color:#555;margin-top:6px">&#9888; '
                          + ISF_TEXT_MALO_KOREKCI_B243 + '</div>')
        _isf_section_html = (
            _isf_heading
            + '<div class="se">ISF k ' + (_isf_od_k_lbl or 'konci období') + ' z <b>čistých korekcí</b> za posledních '
            + f'{int(_isf_od.get("okno_dni") or 90)} dní &#8212; <b>stejná data a stejná pravidla, ze kterých počítá '
            'návrh dávky v aplikaci</b>: medián, každá korekce jednou, bloky dne v místním čase pacienta '
            '(0&#8211;6, 6&#8211;12, 12&#8211;18, 18&#8211;24 h).</div>'
            + '<table><thead><tr><th>Blok</th><th>ISF (median, mmol/L/U)</th><th>Rozsah</th>'
              '<th>Počet korekcí</th><th>Splňuje minimum pro návrh</th></tr></thead>'
            + f'<tbody>{_isf_od_rows}</tbody></table>'
            + '<div style="font-size:10px;color:#777;margin-top:4px">Pořadí v návrhu dávky: ISF části dne '
              '(&#8805;&#160;5 korekcí) &#8594; celodenní (&#8805;&#160;10) &#8594; ruční ISF (je-li zadán) '
              '&#8594; 100/TDD. Noční blok (0&#8211;6 h) se porovná s další použitelnou úrovní '
              '(celodenní, jinak ruční, jinak 100/TDD) a použije se ten ISF, se kterým vyjde menší dávka: '
              'nad cílem větší ISF (menší korekce), pod cílem menší ISF (větší odečet) &#8212; '
              'v noci tak výsledná dávka nikdy nevyjde vyšší než s další úrovní. '
              # V3-OPRAVY (26. 9. 2026, V3-REVIZE L6): text přesně podle
              # `bolus_calculator_service.vyber_isf` (K4-1 B + V2c-OPRAVY).
              # Dřív „nocni blok smi davku jen snizit proti celodennimu".
              # ⛔ Jen popis — výpočet se tu nemění.
              'Čistá korekce = okno 3 h bez jídla a záchranných sacharidů, jídlo &#8805;&#160;3 h před korekcí, '
              'pokrytí CGM &#8805;&#160;80 %.</div>'
            + ('<div class="st" style="margin-top:12px">ISF podle denní doby</div>'
               '<div style="height:180px"><canvas id="isfBarChart"></canvas></div>'
               '<div class="se">Medián ISF po blocích dne; zelená = blok splňuje minimum pro návrh dávky '
               '(&#8805;&#160;5 korekcí), šedá = méně korekcí. ORIENTAČNÍ &#8212; probrat s lékařem.</div>'
               if isf_has_data else '')
            + _isf_hist_html
            + _isf_never
        )

    def _rescue_cell(e: dict) -> str:
        if not e.get("has_rescue"):
            return '<td style="color:#bbb;font-size:11px">\u2014</td>'
        delta = e.get("rescue_delta_min")
        amount = e.get("rescue_amount") or ""
        note = e.get("rescue_note")
        delta_str = f'+{delta}min' if delta is not None and delta >= 0 else (f'{delta}min' if delta is not None else '')
        # ⭐ D7-3 (S5-36): jeden neutrální symbol a barva (dřív zaškrtnutí
        # zeleně < 15 / < 45 min, varování oranžově jinak — prahy bez zdroje).
        # Minuty od začátku hypa zůstávají jako údaj.
        bg = NEUTRALNI_POZADI_D73
        icon = "&#129657;"
        # B8 (2026-07): rescue note = user text v ATRIBUTU title → MUSÍ se
        # HTML-escapovat (sanitize_text uvozovky nechává). Bez toho stored-XSS.
        note_html = (f'<span title="{_esc(note[:80])}" style="cursor:help">\U0001f4ac</span>' if note else '')
        # B8 + 0071: `rescue_amount` obsahuje `unit_type`, což je od migrace
        # 0071 VOLNÝ popisek z uživatelského katalogu (dřív whitelist
        # kostky/lzicky). Bez escapu = stored-XSS ze jména vlastní položky.
        # Gramy vedle toho: počet kusů už není napříč položkami srovnatelný.
        _grams = e.get("rescue_grams")
        amount_str = (f' {_esc(amount)}' if amount else '')
        if _grams is not None:
            amount_str += f' ({_grams:g}&#160;g)'
        return (f'<td style="background:{bg};font-size:11px;white-space:nowrap">'
                f'{icon}{amount_str} {delta_str}{note_html}</td>')

    _hypo_rows_html = "".join(
        f'<tr>'
        f'<td style="font-size:11px;color:#666">{e.get("start_date_local", "")}</td>'
        f'<td>{e.get("start_local", e["start"][11:16])}</td>'
        f'<td>{hypo_duration_label(e)}</td>'
        f'<td style="color:#C62828"><b>{_cislo_cz_raw_be4(e["nadir"])}</b></td>'
        f'<td>{_hypo_okno_label(e)}</td>'  # ⭐ B20.2: noc / pozdní večer / den
        + _fall_cell(e)
        + _iob_hypo_cell(e)
        # ⭐ D1-1 (3. 10. 2026): sloupec zotavení = `zotaveni_min` (B20.6),
        # ⛔ bez červeného prahu „> 45 min" (bez hodnocení).
        + f'<td{_zotaveni_bunka_styl(e)}>{zotaveni_bunka_text(e)}</td>'
        + _rescue_cell(e)
        + _cause_cell(e)
        + f'</tr>'
        for e in hypo_events[:10]
    )

    # M180/M211: pre-compute stacking section HTML — top 5 newest + JS toggle
    if stacking_has_data:
        # ⭐ D2-2 (3. 10. 2026, K-D1-2): procento BEZ BARVY (#333, prahy
        # 20 / 30 % neměly zdroj) a jen při ≥ STACKING_MIN_ZNAMYCH_DAVEK
        # dávkách se známým IOB; jinak místo procenta „málo dat: n … (potřeba ≥ 20)".
        if stacking_dost_dat:
            _stacking_pct_cell = (
                f'<div style="font-size:28px;font-weight:700;color:#333">{stacking_pct:.0f}%</div>'
                f'<div style="font-size:11px;color:#666">bolusů se stackingem</div>'
                # ⭐ D1-4 (B24.6): jmenovatel procenta = dávky se známým IOB.
                f'<div style="font-size:10px;color:#757575;margin-top:2px">{stacking_jmenovatel_txt}</div>'
            )
        else:
            _stacking_pct_cell = (
                f'<div style="font-size:13px;font-weight:600;color:#333;padding:6px 0">'
                f'{stacking_malo_dat_text_d22(stacking_stats)}</div>'
                f'<div style="font-size:11px;color:#666">bolusů se stackingem</div>'
            )

        def _stacking_row(ev: dict) -> str:
            # ⭐ D3-4 (4. 10. 2026, K-D2-4): IOB a komb. IOB bez hodnoticí
            # barvy a zvýraznění (#333; ⛔ #E65100 / #C62828 tučně — bez zdroje prahu).
            return (
                f'<tr>'
                f'<td style="padding:7px 10px;font-size:12px;border-bottom:1px solid #eee">{ev.get("ts_local", ev["timestamp"][11:16] if len(ev["timestamp"]) > 11 else ev["timestamp"])}</td>'
                f'<td style="padding:7px 10px;font-size:12px;border-bottom:1px solid #eee;color:#333">{_cislo_cz_d73(ev["iob_at_injection"])} U</td>'
                f'<td style="padding:7px 10px;font-size:12px;border-bottom:1px solid #eee">{_cislo_cz_d73(ev["dose_u"])} U</td>'
                f'<td style="padding:7px 10px;font-size:12px;border-bottom:1px solid #eee;color:#333">{_cislo_cz_d73(ev["combined_iob"])} U</td>'
                f'</tr>'
            )

        # Newest 5 events (list is chronological → last 5, displayed newest-first)
        _stacking_preview_list = list(reversed(stacking_events_list[-5:]))
        _stacking_rest_list = list(reversed(stacking_events_list[:-5])) if len(stacking_events_list) > 5 else []
        _stacking_rows_preview = "".join(_stacking_row(ev) for ev in _stacking_preview_list)
        _stacking_rows_rest = "".join(_stacking_row(ev) for ev in _stacking_rest_list)
        _stacking_rest_count = len(_stacking_rest_list)
        _stacking_toggle_btn = (
            f'<button onclick="var e=document.getElementById(\'stacking-extra\');var b=this;if(e.style.display===\'none\'){{e.style.display=\'table-row-group\';b.textContent=\'▲ Skrýt\';}}else{{e.style.display=\'none\';b.textContent=\'▼ Zobrazit vše ({_stacking_rest_count} dalších příhod)\';}} " '
            f'style="margin-top:6px;padding:4px 12px;font-size:11px;background:#f0f4ff;border:1px solid #c5cae9;border-radius:4px;cursor:pointer;color:#3949AB">'
            f'&#9660; Zobrazit vše ({_stacking_rest_count} dalších příhod)</button>'
            if _stacking_rest_count > 0 else ''
        )
        _stacking_rest_tbody = (
            f'<tbody id="stacking-extra" style="display:none">{_stacking_rows_rest}</tbody>'
            if _stacking_rest_count > 0 else ''
        )

        # M236b: Dynamic IOB footnote — per-pero subtypes z insulin_pen_subtypes tabulky
        _iob_model_footnote = (
            f"IOB model: {_iob_model_popis_d84} — {_iob_pen_footnote}"  # ⭐ D8-4 (S5-113)
        )
        # ⭐ D8-2 (6. 10. 2026, S5-131 / T-18): „Muze vest k kumulativni
        # hypoglykemii." + cit("L2-23") (ZA větou, klíč katalogu beze změny);
        # popis modelu IOB řeší D8-4.
        _stacking_html = (
            f'<div class="sec"><div class="st">Stacking inzulinu <span style="background:#EDE7F6;color:#4527A0;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">EXPERIMENTÁLNÍ</span></div>'
            # ⭐ R-1.6 (6. 10. 2026, N-7 / DO-11): definice lidskou větou
            # (`stacking_definice_r16`), „Data z iob_timeline tabulky" pryč.
            f'<div class="se">{stacking_definice_r16(stacking_threshold_used)}{cit("L2-23")} {_iob_model_footnote}</div>'
            f'<div style="display:flex;gap:12px;margin-bottom:16px">'
            f'<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">'
            f'{_stacking_pct_cell}'
            f'</div>'
            f'<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">'
            f'<div style="font-size:28px;font-weight:700;color:#333">{stacking_total}</div>'
            f'<div style="font-size:11px;color:#666">stacking příhod</div></div>'
            f'<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">'
            # ⭐ D3-4 (4. 10. 2026, K-D2-4): karty IOB bez hodnoticí barvy (#333).
            f'<div style="font-size:28px;font-weight:700;color:#333">{_cislo_cz_d73(stacking_avg_iob)} U</div>'
            f'<div style="font-size:11px;color:#666">průměr IOB při inj.</div></div>'
            f'<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">'
            f'<div style="font-size:28px;font-weight:700;color:#333">{_cislo_cz_d73(stacking_max_iob)} U</div>'
            f'<div style="font-size:11px;color:#666">max komb. IOB</div></div>'
            f'</div>'
            + (
                f'<div style="font-size:11px;color:#666;margin-bottom:4px">Stacking příhody — nejnovější ({min(5, stacking_total)} z {stacking_total} celkem):</div>'
                f'<div style="margin:0;padding:0;width:100%"><table style="width:100%;border-collapse:collapse;margin:0;table-layout:fixed">'
                f'<thead><tr>'
                f'<th style="padding:8px 10px;text-align:left;background:#f0f4ff;font-weight:600;font-size:12px;border-bottom:2px solid #dde3f0">Čas</th>'
                f'<th style="padding:8px 10px;text-align:left;background:#f0f4ff;font-weight:600;font-size:12px;border-bottom:2px solid #dde3f0">IOB při inj.</th>'
                f'<th style="padding:8px 10px;text-align:left;background:#f0f4ff;font-weight:600;font-size:12px;border-bottom:2px solid #dde3f0">Dávka</th>'
                f'<th style="padding:8px 10px;text-align:left;background:#f0f4ff;font-weight:600;font-size:12px;border-bottom:2px solid #dde3f0">Komb. IOB</th>'
                f'</tr></thead>'
                f'<tbody>{_stacking_rows_preview}</tbody>'
                f'{_stacking_rest_tbody}'
                f'</table></div>'
                f'{_stacking_toggle_btn}'
                if stacking_events_list else ''
            ) +
            f'<div style="font-size:10px;color:#999;font-style:italic;margin-top:8px">Aktivní inzulin při začátku hypa = vypočtený aktivní inzulin v okamžiku začátku příhody; pod ním hodnota 2 h před začátkem. Pomlčka = chybějící data.</div>'  # ⭐ R-1.6 (DO-11): bez „iob_timeline"
            f'<p style="font-size:11px;color:#6c757d;font-style:italic;margin-top:4px">'
            f'Komb. IOB = IOB při injekci (z předchozích dávek) + nová dávka. Příklad: IOB 17,3U + dávka 16,0U = 33,3U celkového aktivního inzulinu bezprostředně po aplikaci.'
            f'</p>'
            f'</div>'
        )
        # M275: Stacking × hypo connection
        _stacking_iob_hypo_count = sum(
            1 for _hev275 in hypo_events[:10]
            if (_hev275.get("iob_2h_before") or 0) > stacking_threshold_used
        ) if hypo_events else 0
        if stacking_caused_hypo_count > 0 or _stacking_iob_hypo_count > 0:
            _stacking_html += (
                f'<div style="margin-top:10px;padding:10px 14px;background:#FFEBEE;border-left:4px solid #C62828;'
                f'border-radius:0 6px 6px 0;font-size:12px;color:#B71C1C;line-height:1.6">'
                f'<b>Propojení stacking &#8594; hypoglykemie:</b> '
                f'Z {hypo_count} hypoglykemických příhod bylo '
                f'<b>{stacking_caused_hypo_count}</b> se souvislosti &#8222;vysoký aktivní inzulin + další dávka&#8220;'
                + (f'. Dalších <b>{_stacking_iob_hypo_count - stacking_caused_hypo_count}</b> příhod '
                   f'mělo IOB &gt; {_cislo_cz_d73(stacking_threshold_used)}&#160;U před hypo &#8212; '
                   f'(souvislost, ne příčina).'
                   if _stacking_iob_hypo_count > stacking_caused_hypo_count else '')
                + f'</div>'
            )
    elif stacking_jen_nezname_d33(stacking_stats):
        # ⭐ D3-3 (4. 10. 2026, K-D2-2): rychlé dávky jsou, ale u žádné není
        # známý aktivní inzulin ⇒ sekce se ukáže s „málo dat: 0 …" (DK11:
        # „nevíme" ≠ „nic tam není"). ⛔ procento, karty IOB, tabulka,
        # insight, pravidlo i box „Propojení" (B24.4) — není z čeho.
        # ⭐ D8-2 (S5-131): + cit("L2-23") jako výše.
        _stacking_html = (
            f'<div class="sec"><div class="st">Stacking inzulinu <span style="background:#EDE7F6;color:#4527A0;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">EXPERIMENTÁLNÍ</span></div>'
            # ⭐ R-1.6 (N-7 / DO-11): jako výše.
            f'<div class="se">{stacking_definice_r16(stacking_threshold_used)}{cit("L2-23")} '
            # ⭐ D8-4 (S5-113): popis modelu IOB z `_iob_model_popis_d84`.
            f'IOB model: {_iob_model_popis_d84} — {_iob_pen_footnote}</div>'
            f'<div style="display:flex;gap:12px;margin-bottom:16px">'
            f'<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">'
            f'<div style="font-size:13px;font-weight:600;color:#333;padding:6px 0">'
            f'{stacking_malo_dat_text_d22(stacking_stats)}</div>'
            f'<div style="font-size:11px;color:#666">bolusů se stackingem</div>'
            f'</div></div></div>'
        )
    else:
        _stacking_html = ''

    # M182: Pre-compute heatmap pattern cards HTML
    # ⭐ D7-3: jen popisek typu (barvy, barevné ikony a stupně spolehlivosti pryč).
    # ⭐ R-1.5 (6. 10. 2026, DO-9): vzorec „hyper_repeat" má v exportu pevný
    # práh průměr > 9,0 mmol/L (⛔ export beze změny) — to není hyperglykémie
    # (> 10,0) ⇒ popisek podle prahu: horní mez pacienta = 9,0 ⇒ „nad cilem
    # pacienta (> 9,0)", jinak „nad 9,0 mmol/L". Práh 10,0 tu nenastane.
    _r15_hr_prah = 9.0
    _r15_hr_lbl = (
        f'Opakovaně nad cílem pacienta (&gt;&#160;{_cislo_cz_d73(_r15_hr_prah)})'
        if abs(_tir_high_html - _r15_hr_prah) < 0.05 else
        f'Opakovaně průměr nad {_cislo_cz_d73(_r15_hr_prah)} mmol/L')
    _ptype_label = {
        "hypo_cluster": "Hypo cluster",
        "hyper_repeat": _r15_hr_lbl,
        "out_of_range": "Mimo cíl",
        "stable_window": "Stabilní okno",
    }
    _pcards = []
    for _p in heatmap_patterns:
        _plabel = _ptype_label.get(_p["type"], _p["type"])
        _pwd = ", ".join(_p.get("weekdays", []))
        _ph = ", ".join(str(h) + "h" for h in _p.get("hours", []))
        _occ = _p.get("occurrence_count", 0)
        _total = _p.get("total_possible", 7)
        # ⭐ D7-3 (S5-86 / S5-125): karta vzorce = popis dat. Pryč barva typu
        # (hypo červeně, hyper oranžově, mimo cíl žlutě, stabilní zeleně),
        # štítek „Vysoka / Stredni zavaznost" (prahy 3,5 / 9,0 bez zdroje),
        # „Spolehlivy / Pravdepodobny / Predbezny vzorec" a „Pouze N vyskyty —
        # neni dostatecny vzorek". Místo toho „N z 7 dnu tydne". Pole
        # `severity` / `confidence` v datech zůstávají (řazení beze změny).
        _pcards.append(
            f'<div style="padding:12px 16px;background:{NEUTRALNI_POZADI_D73};border-left:4px solid {NEUTRALNI_RAMECEK_D73};border-radius:0 8px 8px 0;margin-bottom:10px">'
            f'<div style="font-weight:700;font-size:13px;color:{NEUTRALNI_TEXT_D73}">{_plabel}'
            f'<span style="margin-left:8px;font-size:10px;font-weight:400;color:{NEUTRALNI_TEXT_D73}">{_occ} z {_total} dnů týdne</span></div>'
            f'<div style="font-size:12px;margin-top:4px">{_text_cz_be4(_p["description"])}</div>'
            f'<div style="font-size:11px;color:#666;margin-top:4px">Dny: {_pwd} | Hodiny: {_ph} | Průměr: {_cislo_cz_d73(_p["avg_cgm"])} mmol/L</div>'
            f'</div>'
        )
    # M231: Pre-compute TAR cluster cards HTML
    _tar_cluster_cards = []
    for _tc in tar_clusters:
        _tc_occ = _tc.get("occurrence_count", 0)
        _tc_avg = _tc.get("avg_cgm", 0.0)
        _tc_sev = _tc.get("severity", "medium")
        _tc_th = _tc.get("tir_high", 10.0)
        _tc_wd = ", ".join(_tc.get("weekdays", []))
        _tc_h = ", ".join(str(h) + "h" for h in _tc.get("hours", []))
        # ⭐ D7-3 (S5-86 / S5-125): bez „Vysoka / Stredni" a bez „Spolehlivy /
        # Pravdepodobny / Predbezny vzorec" — popis dat: průměr nad prahem
        # (13,9 = úroveň 2 podle L4-01, jinak horní mez z dat clusteru)
        # a „N z 7 dnu tydne". Barvy neutrálně (dřív červená / oranžová).
        _tc_prah = TAR2_PRAH_D73 if _tc_sev == "high" else _tc_th
        _tc_sev_txt = f'průměr nad {_cislo_cz_d73(_tc_prah)} mmol/L'
        # ⭐ R-1.5 (DO-9): práh = horní mez pacienta ≠ 10,0 ⇒ „nad cilem
        # pacienta (> X)" (ne hyperglykémie); 10,0 a úroveň 2 (13,9) beze změny.
        if _tc_sev != "high" and abs(_tc_th - 10.0) >= 0.05:
            _tc_sev_txt = f'průměr nad cílem pacienta (&gt;&#160;{_cislo_cz_d73(_tc_th)})'
        _tar_cluster_cards.append(
            f'<div style="padding:12px 16px;background:{NEUTRALNI_POZADI_D73};border-left:4px solid {NEUTRALNI_RAMECEK_D73};border-radius:0 8px 8px 0;margin-bottom:8px">'
            f'<div style="font-weight:700;font-size:13px;color:{NEUTRALNI_TEXT_D73}">&#9651; TAR cluster'
            f'<span style="margin-left:8px;font-size:10px;font-weight:400;color:{NEUTRALNI_TEXT_D73}">{_tc_sev_txt}</span>'
            f'<span style="margin-left:8px;font-size:10px;font-weight:400;color:{NEUTRALNI_TEXT_D73}">{_tc_occ} z 7 dnů týdne</span></div>'
            f'<div style="font-size:12px;margin-top:4px">{_text_cz_be4(_tc["description"])}</div>'
            f'<div style="font-size:11px;color:#666;margin-top:4px">Dny: {_tc_wd} | Hodiny: {_tc_h} | Průměr: {_cislo_cz_d73(_tc_avg)} mmol/L</div>'
            f'</div>'
        )
    # ⭐ D7-3 (S5-86): nadpis podsekce a prázdný stav neutrálně (dřív červený
    # nadpis, zelené „✓ Zadne …"). Texty beze změny.
    # ⭐ R-1.5 (DO-9): clustery se hledají nad horní mezí pacienta — při mezi
    # ≠ 10,0 nadpis a prázdný stav „nad cilem pacienta (> X)" místo
    # „hyperglykemie"; při 10,0 beze změny.
    _r15_tar_jiny_prah = abs(_tir_high_html - 10.0) >= 0.05
    _r15_tc_nadpis = (
        f'&#9651; Vzorce nad cílem pacienta (&gt;&#160;{_cislo_cz_d73(_tir_high_html)}; TAR clustering)'
        if _r15_tar_jiny_prah else '&#9651; Hyperglykemické vzorce (TAR clustering)')
    _r15_tc_zadne = (
        f'&#10003; Žádné opakující se vzorce nad cílem pacienta (&gt;&#160;{_cislo_cz_d73(_tir_high_html)}) detekovány v posledních'
        if _r15_tar_jiny_prah else '&#10003; Žádné opakující se vzorce hyperglykemie detekovány v posledních')
    _tar_clusters_subsec_html = (
        f'<div style="margin-top:16px;margin-bottom:8px;font-weight:700;font-size:13px;color:{NEUTRALNI_TEXT_D73};'
        f'border-bottom:2px solid #CFD8DC;padding-bottom:4px">{_r15_tc_nadpis}</div>'
        + ("".join(_tar_cluster_cards) if _tar_cluster_cards else
           (f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:12px;padding:8px 0">{_r15_tc_zadne} {hm_window_days} dnech '
            f'(hodnoceno {_hm_cells_ok} z {_hm_cells_total} hodinových buněk).</div>'
            if _hm_evaluable else _hm_nodata_html))
    )

    # M238: Pre-build exercise-induced TAR subsection HTML
    _ex_tar_available = exercise_tar.get("available", False)
    _ex_tar_count = exercise_tar.get("exercise_tar_count", 0)
    _ex_tar_day_count = exercise_tar.get("exercise_day_count", 0)
    # ⭐ Hodnotitelné dny = aktivní dny, kdy CGM v oknech po aktivitě MĚŘILO.
    # ⚠️ Starší snapshoty reportu klíč nemají → fallback na počet aktivních
    # dní, tedy chování před opravou (nezhoršíme historii, jen ji neopravíme).
    _ex_tar_eval_days = exercise_tar.get("exercise_evaluable_days",
                                         _ex_tar_day_count)
    _ex_tar_pct = exercise_tar.get("exercise_tar_pct", 0.0)
    _ex_step_days_pct = exercise_tar.get("step_days_pct", 0.0)
    _ex_steps_thresh = exercise_tar.get("steps_threshold", 7500)
    _ex_tir_high = exercise_tar.get("tir_high", _tir_high_html)
    # ⭐ R-1.5 (6. 10. 2026, DO-9): TAR po aktivitě se počítá nad horní mezí
    # pacienta — při mezi ≠ 10,0 to není hyperglykémie ⇒ „nad cilem pacienta
    # (> X)"; při 10,0 texty beze změny.
    _r15_ex_jiny_prah = abs(float(_ex_tir_high) - 10.0) >= 0.05
    _r15_ex_nadpis = (
        f'Po aktivitě nad cílem pacienta (&gt;&#160;{_cislo_cz_d73(_ex_tir_high)})'
        if _r15_ex_jiny_prah else 'Post-cvičení hyperglykemie')
    # M246: new trigger info
    _ex_hr_active = exercise_tar.get("hr_active_days", 0)
    _ex_avg_steps = exercise_tar.get("avg_steps_30d", 0)
    _ex_rel_thresh = exercise_tar.get("relative_threshold", _ex_steps_thresh)
    _ex_delayed_count = exercise_tar.get("delayed_tar_count", 0)
    _ex_tar_details = exercise_tar.get("tar_details", [])
    # Data coverage disclaimer (pokazat kdyz < 50% dni ma krokova data)
    _ex_dq_low = _ex_tar_available and _ex_step_days_pct < 50.0
    _ex_dq_warn_html = (
        f'<div style="margin-top:6px;padding:6px 10px;background:#FFF9C4;border-left:3px solid #F9A825;'
        f'border-radius:0 4px 4px 0;font-size:11px;color:#7B6000">'
        f'&#9888; Kroková data dostupná jen {_ex_step_days_pct:.0f}% dní — detekce post-cvičení TAR může být neúplná.</div>'
    ) if _ex_dq_low else ""
    # M246: trigger info note
    # ⭐ R-1.8 (7. 10. 2026, DO-3): kroky přes `_tisice_r18` (CZ „7 500", EN „7,500").
    _ex_trigger_note = (
        f'<div style="margin-top:6px;font-size:10px;color:#777;padding:5px 8px;background:#f5f5f5;border-radius:4px">'
        f'&#8505; Aktivní den = kroky &gt;{_tisice_r18(_ex_steps_thresh)} NEBO HR &gt;150 bpm po dobu &#8805;15 min '
        f'(&#8805;15 vzorků A rozpětí &#8805;15 min &#8212; aby kritérium nezáviselo na hustotě vzorkování) '
        f'NEBO kroky &gt;130% průměru ({_tisice_r18(_ex_rel_thresh)}). '
        f'HR detekováno: {_ex_hr_active} dní. Průměr kroků 30d: {_tisice_r18(_ex_avg_steps)}.'
        + (f' Delayed TAR (20&#8211;02h): {_ex_delayed_count}&times;.' if _ex_delayed_count > 0 else '')
        + f'</div>'
    ) if _ex_tar_available and _ex_tar_day_count > 0 else ""
    # Build main exercise TAR body
    if not _ex_tar_available:
        _ex_tar_body = (
            f'<div style="color:#9E9E9E;font-size:12px;padding:6px 0">'
            f'&#8212; Post-cvičení TAR nelze hodnotit — kroková data nejsou k dispozici.</div>'
        )
    elif _ex_tar_count > 0:
        # ⭐ D7-3 (S5-99): post-cvičení TAR bez barvy podle podílu (dřív ≥ 50 %
        # červeně, jinak oranžově — práh bez zdroje); karta a štítky spouštěčů
        # (HR / relativni / kroky) neutrálně.
        _ex_tar_rate_color = NEUTRALNI_TEXT_D73
        # M246: build per-day detail rows
        _ex_detail_rows = ""
        _kroky_nad_lbl = f"kroky nad {_tisice_r18(_ex_steps_thresh)}"  # 1431
        for _exd in _ex_tar_details[:10]:
            _trg_tags = " ".join(
                f'<span style="display:inline-block;padding:1px 5px;border-radius:3px;font-size:9px;'
                f'background:#FFFFFF;border:1px solid #CFD8DC;'
                f'color:{NEUTRALNI_TEXT_D73}">'
                # ⭐ R-1.6 (6. 10. 2026, N-7): interní štítek „relativni"
                # (vedle „kroky" se četl „kroky relativni") → lidsky.
                # 1431 (28. 10. 2026): i holý štítek „kroky" s prahem (jen text).
                f'{"kroky nad 130 % průměru" if t == "relativni" else (_kroky_nad_lbl if t == "kroky" else t)}</span>'
                for t in _exd.get("triggers", [])
            )
            _conf_tag = (
                f' <span style="font-size:9px;color:#888;font-style:italic">'
                f'({_exd["confidence"]})</span>'
                if _exd.get("confidence") == "predbezny" else ""
            )
            _ex_detail_rows += (
                f'<div style="font-size:11px;padding:3px 0;border-bottom:1px solid #f0f0f0">'
                f'{_exd["date"]} — okno {_exd["window"]} {_trg_tags}{_conf_tag}</div>'
            )
        _ex_tar_body = (
            f'<div style="padding:10px 14px;background:{NEUTRALNI_POZADI_D73};border-left:4px solid {NEUTRALNI_RAMECEK_D73};'
            f'border-radius:0 8px 8px 0;margin-bottom:6px">'
            f'<div style="font-weight:700;font-size:13px;color:{NEUTRALNI_TEXT_D73}">&#127939; {_r15_ex_nadpis}</div>'
            f'<div style="font-size:12px;margin-top:4px">'
            f'<b style="color:{_ex_tar_rate_color}">{_ex_tar_count}&times;</b> z {_ex_tar_eval_days} '
            f'hodnotitelných aktivních dní (celkem aktivních {_ex_tar_day_count}) '
            f'({_ex_tar_pct:.0f}%) — TAR po fyzické aktivitě '
            f'(TAR &gt;{_cislo_cz_d73(_ex_tir_high)} mmol/L).'
            + (f' Z toho {_ex_delayed_count}&times; delayed (20&#8211;02h).' if _ex_delayed_count > 0 else '')
            + f'</div>'
            + (_ex_detail_rows if _ex_detail_rows else '')
            + f'<div style="font-size:11px;color:#555;margin-top:6px">'
            # ⭐ D8-5 (6. 10. 2026, S5-39): „💡 Mozna pricina: replenishment
            # glykogenu, kortizol" pryč (hypotéza bez zdroje); „probrat" zůstává.
            f'Režim po aktivitě (jídlo, korekce) probrat s lékařem.</div>'  # ⭐ P4 / V5-9
            f'</div>'
            + _ex_trigger_note
            + _ex_dq_warn_html
        )
    elif _ex_tar_day_count == 0:
        # ⛔⭐ NULA AKTIVNICH DNI != NEGATIVNI NALEZ (oprava 2026-08-27).
        #
        # Do teto opravy sem spadl i uzivatel, ktery za cele obdobi nemel
        # ANI JEDEN aktivni den — a report mu zelene potvrdil „zadna
        # post-cviceni hyperglykemie detekovana (0 aktivnich dni)".
        # To je v lekarskem reportu tvrzeni o necem, co se nehodnotilo.
        # (Druha polovina opravy je v `export_report._detect_exercise_tar`:
        # bez krokovych dat uz vraci `available=False` a padne to do vetve
        # vyse, ne sem.)
        #
        # ⚠️ Sedou barvou a slovem „nelze"/„neni co" ZAMERNE — zelena
        # a fajfka jsou v tomhle reportu vyhrazene POTVRZENYM nalezum.
        _ex_tar_body = (
            f'<div style="color:#9E9E9E;font-size:12px;padding:6px 0">'
            f'&#8212; V období nebyl žádný aktivní den '
            f'(kroky &gt;{_tisice_r18(_ex_steps_thresh)} ani HR &gt;150 bpm &gt;15 min) '
            f'&#8212; není co hodnotit. '
            f'Kroková data k dispozici za {_ex_step_days_pct:.0f}% dní.</div>'
        )
    elif _ex_tar_eval_days == 0:
        # ⛔⭐ TŘETÍ STAV, DRUHÁ VRSTVA TÉHOŽ NÁLEZU (2026-08-27).
        #
        # Ranní oprava vyřešila „nula aktivních dní". Zůstal ale případ:
        # aktivní dny JSOU, ale CGM v oknech po aktivitě neměřilo ani jednou.
        # Report o nich dřív napsal ZELENĚ „✓ Zadna post-cviceni hyperglykemie
        # detekovana (5 aktivnich dni hodnoceno)" — a nehodnotil ani jeden
        # z nich. Krokoměr je nezávislý na senzoru, takže tenhle stav vzniká
        # naprosto běžně (senzor dosloužil, telefon mimo dosah).
        _ex_tar_body = (
            f'<div style="color:#9E9E9E;font-size:12px;padding:6px 0">'
            f'&#8212; Post-cvičení TAR nelze hodnotit: aktivních dní '
            f'<b>{_ex_tar_day_count}</b>, ale ani v jednom neměřilo CGM '
            f'v okně po aktivitě (14&#8211;22 h ani 20&#8211;02 h). '
            f'&#8222;Žádná hyperglykemie&#8220; by tu znamenalo, že se '
            f'neměřilo &#8212; ne že nebyla.</div>'
            + _ex_trigger_note
            + _ex_dq_warn_html
        )
    else:
        # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #9): „✓ Zadna post-cviceni hyperglykemie"
        # bylo zeleně (#4CAF50) bez zdroje ⇒ neutrální text (fajfka zůstává).
        # ⭐ R-1.5 (DO-9): při horní mezi ≠ 10,0 „nad cilem pacienta (> X)";
        # definováno AŽ v této větvi (strážní test pořadí větví W27).
        _r15_ex_zadna = (
            f'&#10003; Po aktivitě žádné hodnoty nad cílem pacienta (&gt;&#160;{_cislo_cz_d73(_ex_tir_high)}) detekovány ('
            if _r15_ex_jiny_prah else '&#10003; Žádná post-cvičení hyperglykemie detekována (')
        _ex_tar_body = (
            f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:12px;padding:6px 0">'
            f'{_r15_ex_zadna}'
            f'{_ex_tar_eval_days} z {_ex_tar_day_count} aktivních dní '
            f'hodnoceno &#8212; ve zbytku CGM po aktivitě neměřilo).</div>'
            if _ex_tar_eval_days < _ex_tar_day_count else
            f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:12px;padding:6px 0">'
            f'{_r15_ex_zadna}'
            f'{_ex_tar_day_count} aktivních dní hodnoceno).</div>'
        ) + _ex_trigger_note + _ex_dq_warn_html
    # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #10 a #11): nadpis „Post-cviceni TAR" byl
    # oranžový (#E65100 / linka #FFE0B2) a box „intenzivni / anaerobni zatez"
    # oranžový (#FFF3E0 / #FB8C00 / #7B4700) — bez zdroje ⇒ neutrální.
    _exercise_tar_subsec_html = (
        f'<div style="margin-top:16px;margin-bottom:8px;font-weight:700;font-size:13px;color:#37474F;'
        f'border-bottom:2px solid #CFD8DC;padding-bottom:4px">&#127939; Post-cvičení TAR'
        # ⭐ D4-2 (5. 10. 2026, K-D3-1): ruční „(Riddell 2017)" → cit("L4-27")
        # (značka MIMO český fragment katalogu ⇒ EN dostane stejné číslo).
        + cit("L4-27") + '</div>'
        + _ex_tar_body
        # ⭐ R-1.5 (6. 10. 2026, DO-10, rozhodnutí 8): box „Pozor — ne kazde
        # cviceni glykemii snizuje … anaerobni zatez glykemii ZVYSI (adrenalin,
        # kortizol)" SMAZÁN. `ZDROJE.md` u L4-27 (Riddell 2017) má ověřený jen
        # abstrakt (plný text paywall, NEOVĚŘENO) a report ho smí citovat jen
        # u obecné věty o vyšší citlivosti na inzulin / riziku hypa po zátěži —
        # tvrzení o anaerobní zátěži tam doložené není ⇒ ⛔ nedomýšlet.
    )

    # M265b: Bolus Assistant stats section
    _ba = adv.get("bolus_assistant")
    if _ba and _ba.get("total_suggestions", 0) > 0:
        _ba_total = _ba["total_suggestions"]
        _ba_confirmed = _ba.get("confirmed", 0)
        # ⭐ R17 / R18 (audit 2026-09-23, rozhodnutí sekce 5 / REPORT-FIX FIX4,
        # V3-B): číslo = „úspěšnost VYHODNOCENÝCH jídel v období" (V3-A:
        # úspěšná / vyhodnocená, bez vazby na návrhy asistenta). Nové klíče,
        # staré jen jako alias pro starší data. ⭐ R17: `None` = NEVYHODNOCENO
        # ⇒ šedé „—" (dřív `f"{None:.0f}"` ⇒ TypeError a spadl celý report).
        # ⭐ P4 / V3-6: jen nové klíče (aliasy `protocols_*` / `success_rate_pct` pryč).
        _ba_proto_eval = _ba.get("meals_evaluated", 0) or 0
        _ba_proto_ok = _ba.get("meals_successful", 0) or 0
        _ba_not_assessable = _ba.get("meals_not_assessable") or 0
        _ba_success_pct = _ba.get("meal_success_rate_pct")
        if not isinstance(_ba_success_pct, (int, float)):
            _ba_success_pct = None
        _ba_rate_known = _ba_success_pct is not None
        _ba_override = _ba.get("avg_override")
        _ba_pizza = _ba.get("pizza_meal_count", 0)
        # 2026-08-07: pizza efekt smi byt v reportu podlozeny dvema ruznymi
        # vecmi — MERENIM (CGM krivky + druhe davky z protokolu) nebo VYROKEM
        # PACIENTA. Pro lekare to nejsou zamenitelne udaje, takze se to musi
        # rozlisit i tady. Starsi snapshoty klic nemaji → 0 (tehdy existovalo
        # jen merene).
        _ba_pizza_declared = _ba.get("pizza_meal_count_declared", 0)
        _ba_conf = _ba.get("confidence_breakdown", {})
        # ⭐ R-1.6 (6. 10. 2026, DO-11): „Confidence: high: 8" → „Jistota navrhu
        # kalkulacky: vysoka 8 | stredni 2 | nizka 1" (fragmenty report.r1.jistota_*).
        # Neznámý stupeň se netají (DK11) — vytiskne se escapovaný klíč.
        _r16_jistota = {"high": "vysoká&#160;", "medium": "střední&#160;",
                        "low": "nízká&#160;", "unknown": "neuvedená&#160;"}
        _r16_poradi = ["high", "medium", "low", "unknown"]
        _ba_conf_html = " | ".join(
            f'{_r16_jistota.get(k) or (_esc(str(k)) + "&#160;")}{v}'
            for k, v in sorted(_ba_conf.items(),
                               key=lambda kv: (_r16_poradi.index(kv[0]) if kv[0] in _r16_poradi
                                               else len(_r16_poradi), str(kv[0])))
        ) or "&#8212;"
        # ⭐ D7-4 (S5-54): úspěšnost vyhodnocených jídel bez barvy (dřív ≥ 70 %
        # zeleně / ≥ 50 % oranžově / jinak červeně) — karta `.mc.neutral`.
        # Neznámá úspěšnost dál šedě (DK11).
        _ba_success_color = ("#9E9E9E" if not _ba_rate_known else NEUTRALNI_TEXT_D73)
        _ba_card_cls = ("" if not _ba_rate_known else "neutral")
        _ba_rate_txt = (f'{_ba_success_pct:.0f}%' if _ba_rate_known
                        else '&#8212;')
        _ba_rate_sub = (f'{_ba_proto_ok}/{_ba_proto_eval} vyhodnocených jídel' if _ba_rate_known
                        else 'zatím nevyhodnoceno')
        # ⭐ V2a-3 (M18 / Q9 B): „přijato 6 U, podáno 8 U (+2 U)" — data z V2a-A2
        # (`_bolus_observed_summary`). `observed_missing_count` = přijaté návrhy,
        # u kterých NEVÍME, co bylo podáno ⇒ napsat, ⛔ nikdy jako 0 / shoda.
        _ba_obs_items = [i for i in (_ba.get("observed_items") or []) if isinstance(i, dict)]
        _ba_obs_count = _ba.get("observed_count") or 0
        _ba_obs_missing = _ba.get("observed_missing_count") or 0
        _ba_obs_avg = _ba.get("avg_observed_delta")
        _ba_obs_html = ""
        if _ba_obs_count > 0 or _ba_obs_missing > 0:
            _ba_obs_lines = "".join(
                f'<li>{_esc(str(i.get("created_at") or "")[:10])} &#8212; {_esc(i.get("text") or "")}</li>'
                for i in _ba_obs_items
            )
            _ba_obs_html = (
                '<div style="margin-top:8px;font-size:11px;color:#555;padding:6px 10px;'
                'background:#F5F5F5;border-left:3px solid #90A4AE;border-radius:0 6px 6px 0">'
                '<b>Přijato vs. skutečně podáno</b> (z pera nebo ručně zaznamenané dávky)'
                + (f': průměrný rozdíl podáno &#8722; přijato <b>{_cislo_cz_znam_be4(_ba_obs_avg)} U</b> '
                   f'(z {_ba_obs_count} návrhů).' if isinstance(_ba_obs_avg, (int, float)) else '.')
                + (f'<ul style="margin:4px 0 0 16px;padding:0">{_ba_obs_lines}</ul>' if _ba_obs_lines else '')
                + (f'<div style="margin-top:4px;color:#757575">U <b>{_ba_obs_missing}</b> přijatých návrhů '
                   f'nevíme, co bylo skutečně podáno (chybí záznam dávky).</div>'
                   if _ba_obs_missing > 0 else '')
                + '</div>'
            )
        _bolus_assistant_section_html = (
            f'<div class="sec"><div class="st">Inzulinový asistent — statistiky '
            f'<span style="background:#EDE7F6;color:#4527A0;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">EXPERIMENTÁLNÍ</span></div>'
            # ⭐ R-1.6 (6. 10. 2026, DO-11): „(Faze 1)" pryč (interní etapa vývoje).
            f'<div class="se">Statistiky z automatického bolus kalkulátoru. '
            # ⭐ B25.6 (3. 10. 2026, M-132): podle skutečnosti — appka se
            # z výsledků SAMA neučí (B4/B5 učení základu zatím není zapnuté).
            f'Návrh vychází z historie vašich jídel.</div>'
            f'<div class="mg">'
            # ⭐ R-1.5 (6. 10. 2026, DO-13): dlaždice „Doporuceni" → „Navrhy
            # kalkulacky" (počet návrhů kalkulačky, ne lékařské doporučení).
            f'<div class="mc blue"><div class="ml">Návrhy kalkulačky</div><div class="mv">{_ba_total}</div>'
            f'<div class="ms">potvrzeno: {_ba_confirmed}</div></div>'
            f'<div class="mc {_ba_card_cls}">'
            f'<div class="ml">Úspěšnost vyhodnocených jídel v období</div><div class="mv" style="color:{_ba_success_color}">'
            f'{_ba_rate_txt}</div><div class="ms">{_ba_rate_sub}</div></div>'
            # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #5 v PROMPT-O-1): `mc orange` bez
            # zdroje (override je popis, ne hodnocení) ⇒ `mc neutral`.
            + (f'<div class="mc neutral"><div class="ml">Průměrný override</div>'
               f'<div class="mv">{_cislo_cz_znam_be4(_ba_override)} U</div>'
               f'<div class="ms">actual - suggested</div></div>'
               if _ba_override is not None else '')
            + f'</div>'
            # REPORT-FIX 2026-07 (FIX4): upresneni, CO "uspesnost" znamena — jinak
            # cislo (napr. 45 %) neni jasne (uspech ceho). Cislo/vypocet nemenime.
            + (f'<div style="margin-top:8px;font-size:11px;color:#555;padding:6px 10px;'
               f'background:#F3F4F6;border-left:3px solid {_ba_success_color};border-radius:0 6px 6px 0">'
               f'<b>&#218;sp&#283;&#353;nost vyhodnocen&#253;ch j&#237;del v obdob&#237;: {_ba_proto_ok} z {_ba_proto_eval} '
               f'vyhodnocen&#253;ch j&#237;del skon&#269;ilo v c&#237;li</b> '
               f'(TIR &#8805;&#160;70&#160;%, bez nutnosti rescue, nadir &#8805;&#160;3,9&#160;mmol/L). '
               f'Po&#269;&#237;t&#225; se ze v&#353;ech vyhodnocen&#253;ch j&#237;del v obdob&#237; &#8212; '
               f'<b>nen&#237; v&#225;z&#225;no na n&#225;vrhy asistenta</b> a ne&#345;&#237;k&#225; nic o p&#345;esnosti v&#253;po&#269;tu d&#225;vky.'
               + (f' {_ba_not_assessable} j&#237;del ne&#353;lo posoudit (m&#225;lo dat ze senzoru) &#8212; '
                  f'do &#250;sp&#283;&#353;nosti se nepo&#269;&#237;taj&#237;.' if _ba_not_assessable > 0 else '')
               + '</div>'
               if _ba_rate_known else
               f'<div style="margin-top:8px;font-size:11px;color:#757575;padding:6px 10px;'
               f'background:#FAFAFA;border-left:3px solid #BDBDBD;border-radius:0 6px 6px 0">'
               f'&#218;sp&#283;&#353;nost vyhodnocen&#253;ch j&#237;del v obdob&#237;: <b>zat&#237;m nevyhodnoceno</b> '
               f'&#8212; v obdob&#237; nen&#237; &#382;&#225;dn&#233; vyhodnocen&#233; j&#237;dlo'
               + (f' ({_ba_not_assessable} j&#237;del ne&#353;lo posoudit &#8212; m&#225;lo dat ze senzoru)'
                  if _ba_not_assessable > 0 else '')
               + '.</div>')
            + _ba_obs_html
            + (f'<div style="margin-top:8px;font-size:11px;color:#555">'
               f'&#127829; Pizza efekt u <b>{_ba_pizza}</b> jídel'
               + (f' &#8212; z toho <b>{_ba_pizza_declared}</b> na základě '
                  f'údaje PACIENTA (bez potvrzení z měřených dat), '
                  f'{_ba_pizza - _ba_pizza_declared} z měřených protokolu'
                  if _ba_pizza_declared > 0 else ' (z měřených protokolu)')
               + f'. Jistota návrhu kalkulačky: {_ba_conf_html}.</div>'
               if _ba_pizza > 0 else
               f'<div style="margin-top:8px;font-size:11px;color:#888">'
               f'Jistota návrhu kalkulačky: {_ba_conf_html}.</div>')
            + f'<div style="margin-top:6px;font-size:10px;color:#999;font-style:italic">'
            # ⭐ D8-5 (6. 10. 2026, S5-100 / T-27): „Ref: PERSONA-INSULIN-ASSISTANT.md…"
            # pryč (interní dokument).
            f'Orientační — konzultujte s lékařem.</div>'
            f'</div>'
        )
    else:
        _bolus_assistant_section_html = ""

    # V6-fix (2026-07): starý statický blok "Bolus Override Rate — data o
    # doporučené dávce nejsou dostupná" si protiřečil s vypočteným "Inzulinovy
    # asistent" (renderuje bolus_suggestions). Necháme ho JEN jako fallback,
    # když asistent nemá data (žádné bolus_suggestions v období) — obě sekce se
    # tím vzájemně vylučují a report je vnitřně konzistentní.
    # ⭐ B31.4 (2. 10. 2026, M-155, majitel B34): záložní blok = JEN nadpis
    # + jedna věta. Pryč: zastaralé tvrzení o NovoPen 6 NFC (appka návrhy
    # ukládá), věta o korelaci override rate s kontrolou a citace „Tidepool
    # (2021)" (není v ZDROJE.md) — report popisuje data (B25.5).
    if _bolus_assistant_section_html:
        _bolus_override_fallback_html = ""
    else:
        _bolus_override_fallback_html = (
            '<div class="st" style="margin-top:16px">Bolus Override Rate</div>'
            '<div class="se">V tomto období nejsou návrhy dávky z kalkulačky GlucoBite.</div>'
        )

    # M235/M251: Pre-build meal data quality banner — 4-level system
    if _meal_quality_level == "critical":
        _meal_dq_banner_html = (
            f'<div style="padding:10px 14px;background:#FFEBEE;border-left:4px solid #C62828;'
            f'border-radius:0 6px 6px 0;font-size:12px;color:#B71C1C;margin-bottom:12px">'
            f'&#128308; <b>Kritická kvalita jídelních dat</b> ({_dq_meals_pct:.0f}% dní se záznamem). '
            f'MIDI, TAR rate a bolus success rate jsou nespolehlivé. '
            # ⭐ D8-6 (6. 10. 2026, S5-102 / T-28): „cil: >80% dni" → „prah
            # GlucoBite" (80 % nemá zdroj); číslo z konstanty, barvy zůstávají.
            # ⭐ R-1.7 (N-4): „logujte jidla konzistentne" → co chybí.
            f'Pro přesnější analýzu chybí záznamy jídel ({PRAH_GB_TEXT_D86}: &gt;{JIDLA_DNY_PRAH_PCT_D86}% dní se záznamem).</div>'
        )
    elif _meal_quality_level == "low":
        _meal_dq_banner_html = (
            f'<div style="padding:10px 14px;background:#FFF3E0;border-left:4px solid #FF9800;'
            f'border-radius:0 6px 6px 0;font-size:12px;color:#BF360C;margin-bottom:12px">'
            f'&#9888; <b>Nízká spolehlivost jídelních dat</b> ({_dq_meals_pct:.0f}% dní se záznamem). '
            f'MIDI, TAR rate a bolus success rate mohou být zkreslen chybějícími záznamy jídel. '
            f'Pro přesnější analýzu chybí záznamy jídel ({PRAH_GB_TEXT_D86}: &gt;{JIDLA_DNY_PRAH_PCT_D86}% dní se záznamem).</div>'  # ⭐ D8-6 (S5-102); R-1.7 (N-4)
        )
    elif _meal_quality_level == "acceptable":
        _meal_dq_banner_html = (
            f'<div style="padding:10px 14px;background:#E3F2FD;border-left:4px solid #1565C0;'
            f'border-radius:0 6px 6px 0;font-size:12px;color:#0D47A1;margin-bottom:12px">'
            f'&#8505; <b>Přijatelná kvalita jídelních dat</b> ({_dq_meals_pct:.0f}% dní se záznamem). '
            f'Pro vyšší přesnost analýzy chybí záznamy jídel ({PRAH_GB_TEXT_D86}: &gt;{JIDLA_DNY_PRAH_PCT_D86}% dní se záznamem).</div>'  # ⭐ D8-6 (S5-102); R-1.7 (N-4)
        )
    else:
        _meal_dq_banner_html = ""

    _EXPL = '<span style="background:#EDE7F6;color:#4527A0;border-radius:4px;padding:2px 6px;font-size:10px;font-weight:600">EXPLORATORNÍ</span>'
    _period_days_val = getattr(data, "period_days", 0)
    # M206: 30-day window info for patterns section
    _pattern_window_note = (
        f'<div style="margin-bottom:10px;padding:7px 12px;background:#E3F2FD;border-left:3px solid #1565C0;border-radius:0 4px 4px 0;font-size:11px;color:#0D47A1">'
        f'&#128202; Analýza vzorců používá data z posledních {hm_window_days} dní ({hm_window_from}&#8211;{hm_window_to}) '
        f'pro vyšší spolehlivost. Ostatní sekce reportu zobrazují zvolené období ({fmt_from}&#8211;{fmt_to}).</div>'
    ) if _hm_extended else ""
    if _pcards:
        _patterns_html = (
            f'<div class="sec"><div class="st">Automaticky detekované vzorce {_EXPL}</div>'
            f'<div class="se">Automatická detekce opakujících se vzorců z 7x24 heatmapy. Zobrazeny vzorce které se opakovaly ve stejném časovém okně na více dnech. Tato analýza je exploratorní.</div>'
            + _pattern_window_note
            + "".join(_pcards)
            + _tar_clusters_subsec_html
            + _exercise_tar_subsec_html  # M238
            # ⭐ D7-3 (S5-125): místo stupňů spolehlivosti popis údaje „N z 7 dnu tydne".
            + f'<div style="font-size:10px;color:#888;margin-top:8px">Data z {hm_window_days} dní. Počet dnů týdne = v kolika dnech týdne (ze 7) se vzorec ve stejné hodině objevil; bez hodnocení spolehlivosti.</div>'
            + '</div>'
        )
    else:
        _patterns_html = (
            f'<div class="sec"><div class="st">Automaticky detekované vzorce {_EXPL}</div>'
            + _pattern_window_note
            # ⭐ D7-3 (S5-86): prázdný stav neutrálně (dřív zeleně), text beze změny.
            + (f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:13px;padding:12px 0">&#10003; Žádné významné opakované vzorce nebyly detekovány v posledních {hm_window_days} dnech '
               f'(hodnoceno {_hm_cells_ok} z {_hm_cells_total} hodinových buněk).</div>'
               if _hm_evaluable else _hm_nodata_html)
            + _tar_clusters_subsec_html
            + _exercise_tar_subsec_html  # M238
            + f'</div>'
        )

    # M183: Action rules — rule-based engine for discussion with doctor
    _arules: list[tuple] = []  # (priority_num, icon_html, text)
    # ⭐ D6-6 c (5. 10. 2026, S5-10 / S5-12): všechna pravidla podílu bazálu
    # mají JEDNO znění (bazal_podil_veta_d66 + cit L1-18) a popis nočního
    # profilu + „Probrat s lekarem." — pryč „pouze", „typicke rozmezi 30-50% /
    # do 50%", „(nad 60%)", „Vsak nocni glykemie je stabilni", „interpretace
    # zavisi…". Prahy SPUŠTĚNÍ (< 30 %, > 60 %) beze změny (❔ D8). Rozmezí
    # nalačno v M185 / M196 = NALACNO_ROZMEZI_D66 (dřív 4,5–7,0 a > 7,5).
    _nal_lo_d66, _nal_hi_d66 = NALACNO_ROZMEZI_D66
    _fasting_note = f"nalačno {_cislo_cz_d73(fasting_med)} mmol/L, " if fasting_med is not None else ""
    # ⭐ D8-7 (6. 10. 2026, rozhodnutí 3 A): za větou s ADA 30–50 % štítek
    # prahů spuštění „(prah zjisteni < 30 % / > 60 % — pravidlo GlucoBite)";
    # čísla z konstant `BAZAL_KARTA_*_D87`, prahy / priority / M185 / M196 beze změny.
    _bazal_prah_d87 = prah_gb_d86(f'&lt;&#160;{BAZAL_KARTA_POD_PCT_D87} % / '
                                  f'&gt;&#160;{BAZAL_KARTA_NAD_PCT_D87} %')
    _bazal_rule_txt_d66 = (bazal_podil_veta_d66(bb_basal_r) + _bazal_prah_d87
                           + f". Noční profil: {_fasting_note}noční TIR {night_tir:.0f}%. Probrat s lékařem.")
    #: Příznak pro M232 (poznámka pod kartu pravidla nízkého bazálu v lékařském
    #: souhrnu). Dřív se karta hledala podle textu "Bazalni inzulin tvori pouze".
    _bazal_nizky_rule_txt_d66 = None
    if bb_basal_r > 0 and bb_basal_r < BAZAL_KARTA_POD_PCT_D87:  # ⭐ D8-7: = 30, beze změny
        _bazal_nizky_rule_txt_d66 = _bazal_rule_txt_d66
        # M185: contextual downgrade — if fasting glucose in range and night TIR > 95
        if fasting_med is not None and _nal_lo_d66 <= fasting_med <= _nal_hi_d66 and night_tir > 95:
            _arules.append((2, "&#9888;&#65039;", _bazal_nizky_rule_txt_d66))
        else:
            # AUDIT-FIX 2026-06 v2 (kap. 2.5): neutralni POZOROVANI misto navrhu
            # "navyseni bazalni davky".
            _arules.append((1, "&#9888;&#65039;", _bazal_nizky_rule_txt_d66))
    # M196: High bazal alarm — >60% TDD; upgrade to priority 1 if night profile also bad
    if bb_basal_r > BAZAL_KARTA_NAD_PCT_D87:  # ⭐ D8-7: = 60, beze změny
        if (fasting_med is not None and fasting_med > _nal_hi_d66) or night_tir < 80:
            _arules.append((1, "&#9888;&#65039;", _bazal_rule_txt_d66))  # ⭐ P4 / V5-9
        else:
            # ⭐ D6-4a (S5-10): ⛔ „Nocni glykemie jsou v normalu — sledujte trendy".
            _arules.append((2, "&#9888;&#65039;", _bazal_rule_txt_d66))
    # ⭐ D8-6 (6. 10. 2026, S5-127): práh ≥ 2× beze změny (`ns_late_bolus > 1`,
    # M249 `warning`), za větou štítek „pravidlo GlucoBite".
    _prah_vecerni_bolus_d86 = prah_gb_d86(f'&#8805;&#160;{VECERNI_BOLUS_HYPO_PRAH_D86}&times;')
    if ns_late_bolus >= VECERNI_BOLUS_HYPO_PRAH_D86:
        _arules.append((1, "&#127769;", f"Noční hypoglykemie {ns_late_bolus}&times; předcházelo podání bolusu 1-3h před spaním. Probrat s lékařem."  # ⭐ V3-4 (V5-C); ⭐ D8-5 (zbytek D6-4a): ⛔ „Vecerni davkovani"
                        + _prah_vecerni_bolus_d86))
    # M249: Detailed evening bolus → night hypo pattern
    if _nbhp_warning and _nbhp_count > ns_late_bolus:
        # ⭐ B20.3 (M-108, 3. 10. 2026): minuty z časových razítek, okno hypa
        # (pozdní večer / noc podle B20.2), limit = doba působení rychlého
        # inzulinu z nastavení B7 — a když nastavení chybí, věta to řekne.
        # ⭐ D8-6 (6. 10. 2026, S5-127; jako S5-55 v D8-5): ⛔ šipka
        # „bolus XU hh:mm→hypo hh:mm" (naznačuje příčinu) → „bolus XU hh:mm,
        # hypo hh:mm" a za detailem „(souvislost, ne pricina)".
        _nbhp_details_txt = "; ".join(
            f'{o["date"][-5:]} bolus {_cislo_cz_raw_be4(o["bolus_amount"])}U {o["bolus_time"]}, hypo {o["hypo_time"]}'  # ⭐ R2-11 (29. 10. 2026): „4,0U" v cs
            + (f' ({o["minut_od_davky"]} min, '
               + ("okno: pozdní večer" if o.get("okno") == "pozdni_vecer" else "okno: noc")
               + (", přes půlnoc" if o.get("pres_pulnoc") else "") + ")"
               if o.get("minut_od_davky") is not None else "")
            for o in _nbhp_occurrences[:3]
        )
        _nbhp_limit_txt = _fmt_limit_parovani_b203(
            _nbhp.get("limit_parovani_min_od"), _nbhp.get("limit_parovani_min_do"))
        _nbhp_zdroj = _nbhp.get("limit_zdroj")
        _nbhp_zdroj_txt = (
            "; výchozí hodnota &#8212; nastavení nebylo k dispozici" if _nbhp_zdroj == "vychozi_nedostupne"
            else "; výchozí šablona &#8212; vlastní nastavení chybí" if _nbhp_zdroj == "sablona_bez_nastaveni"
            else "")
        _arules.append((1, "&#127769;", f"Vzorec: {_nbhp_count}&times; večerní bolus (18-22h) předcházel hypo v pozdním večeru nebo v noci, nejvýše o dobu působení rychlého inzulinu ({_nbhp_limit_txt}{_nbhp_zdroj_txt}). Detail: {_nbhp_details_txt} (souvislost, ne příčina). Probrat s lékařem."  # ⭐ V3-4 (V5-C) + B20.3
                        + _prah_vecerni_bolus_d86))
    # ⭐ D2-1 (3. 10. 2026): od cíle z tabulky B20.7 (dřív `> 6` — mezistupeň
    # bez zdroje; pod 65 let se pravidlo teď objeví od 4 %, od 65 let od 1 %).
    if tbr1 >= _tbr1_goal_pct:
        # ⭐ D6-1 a (5. 10. 2026, S5-88): „TBR ma prioritu nad TIR" + cit("L4-01")
        # MIMO český fragment (report.d6.pravidlo_tbr_priorita + report.v10.tbr_pattern).
        _arules.append((1, "&#128205;", f"Čas pod 3,9 mmol/L je {_cislo_cz_d73(tbr1)}% ({_cil39_zav}). TBR má prioritu nad TIR" + cit("L4-01") + " — vzorec nízkých hodnot probrat s lékařem."))  # ⭐ P4 / V5-9
    # ⭐ D2-2 (3. 10. 2026): jen při ≥ 20 dávkách se známým IOB a VŽDY
    # s jmenovatelem „k z n … (u m …)" (dřív bez něj a bez minima).
    if stacking_has_data and stacking_dost_dat and stacking_pct > 20:
        _arules.append((2, "&#128137;", f"Časté korekce při vysokém IOB ({stacking_pct:.0f}% dávek). Odstup mezi korekcemi probrat s lékařem. &#8212; {stacking_jmenovatel_txt}."))  # ⭐ P4 / V5-9
    if bt_avg is not None and bt_avg > BOLUS_TIMING_PRAH_MIN_D86:
        _arules.append((2, "&#9200;&#65039;", f"Průměrný bolus podán +{bt_avg:.0f} min po jídle. Načasování bolusu vůči jídlu probrat s lékařem."  # ⭐ V3-4 (V5-C)
                        + prah_gb_d86(f'&gt;&#160;+{BOLUS_TIMING_PRAH_MIN_D86} min')))  # ⭐ D8-6 (S5-105)
    # ⭐ D6-6 d (5. 10. 2026, S5-05): práh z NALACNO_ROZMEZI_D66 (ADA 2026 sek. 6,
    # L4-20) — dřív nad 7,5 / pod 4,5. ⛔ „(mozne souvislosti: bazalni inzulin,
    # dawn fenomen)" a „(nocni bazal)" — jen popis dat.
    if fasting_med is not None:
        if fasting_med > _nal_hi_d66:
            _arules.append((2, "&#127749;", f"Ranní glykemie nalačno {_cislo_cz_d73(fasting_med)} mmol/L je nad {_cislo_cz(_nal_hi_d66)} mmol/L — probrat s lékařem." + cit("L4-20")))  # ⭐ P4 / V5-9
        elif fasting_med < _nal_lo_d66:
            # AUDIT-FIX 2026-06 v2 (kap. 2.5): neutralni formulace
            _arules.append((2, "&#127769;", f"Ranní glykemie nalačno {_cislo_cz_d73(fasting_med)} mmol/L je pod {_cislo_cz(_nal_lo_d66)} mmol/L — nález k diskusi s lékařem." + cit("L4-20")))
    # M189: doba zotavení z hypa — ⭐ D1-1 (3. 10. 2026, N3-B20.6-2, rozhodnutí
    # majitele b): pravidlo ODSTRANĚNO. Doba zotavení nemá cíl (pravidlo 15-15
    # říká, kdy zkontrolovat glykémii), takže insight „Průměrná doba zotavení
    # … je X min (N× > 45 min)" byl hodnocení bez zdroje. Průměr zůstává jen
    # jako popis dat v sekci hyp.
    # M193: Rescue carbs recording — low coverage warning
    # ⭐ D2-3 (3. 10. 2026, K-D1-4): JEN výzva k zápisu léčby — aspoň 1 hypo
    # a méně než polovina se záznamem léčby. ⛔ práh „průměr bez léčby > 60 min"
    # (bez zdroje; po D1 by se objevoval častěji), ⛔ doba zotavení a ⛔ „…proč
    # recovery trvá tak dlouho" ve větě. Priorita (2) beze změny.
    if hypo_count > 0 and _rescue_paired < hypo_count * 0.5:
        _arules.append((2, "&#129657;", f"M\xe9n\u011b ne\u017e polovina hypoglyk\xe9mi\xed m\xe1 zaznamenanou l\xe9\u010dbu ({_rescue_paired}/{hypo_count}). Chyb\xed data: u ostatn\xedch p\u0159\xedhod l\xe9\u010dba nen\xed zapsan\xe1 &#8212; popis doby zotaven\xed je proto ne\xfapln\xfd."))  # ⭐ R-1.7 (N-4)
    # M230: TAR episode recommendations
    # ⭐ B20.5 (3. 10. 2026, M-123): počty z MEZINÁRODNÍ sady (> 10,0 ≥ 15 min);
    # „nejčastější souvislost" = popis dat, ⛔ ne příčina ani verdikt o dávce.
    _tar_ep_count = len(tar_episodes)
    if _tar_ep_count > 3:
        _tar_nocturnal_count = sum(1 for e in tar_episodes if e.get("nocturnal"))
        _tar_l2_count = sum(1 for e in tar_episodes if e.get("level") == "TAR2")
        _tar_cause_freq = {}
        for e in tar_episodes:
            _k = _tar_cause_key(e.get("root_cause", "Nezjistena"))
            _tar_cause_freq[_k] = _tar_cause_freq.get(_k, 0) + 1
        _tar_top_cause = max(_tar_cause_freq, key=_tar_cause_freq.get) if _tar_cause_freq else "Nezjistena"
        _tar_top_label = _tar_cause_labels.get(_tar_top_cause, _tar_top_cause)
        _tar_rec_txt = (
            f"Detekováno {_tar_ep_count} hyperglykemických epizod nad 10,0 mmol/L "
            f"({_tar_nocturnal_count} noc. | {_tar_l2_count}x TAR2 nad 13,9 mmol/L). "
            f"Nejčastější souvislost: <b>{_tar_top_label}</b> (popis dat, ne příčina). "
        )
        if _tar_top_cause == "Bez zapsane davky":
            _tar_rec_txt += "Zkontrolovat registraci bolusu před jídlem — chybí záznamy rapid inzulinu."
        elif _tar_top_cause == "Davka po jidle":
            # ⭐ V3-4 (V5-C, AUDIT-FIX 2.5): popis dat + „probrat s lékařem".
            _tar_rec_txt += "Bolus často až po začátku jídla — načasování probrat s lékařem."
        elif _tar_top_cause == "Mensi davka nez obvykle":
            # ⭐ R16 (audit 2026-09-23, rozhodnutí sekce 5, V3-B): ⛔ bez SMĚRU změny
            # ICR — ICR je v g/U, „navýšit ICR" = MENŠÍ dávka (opak zamýšleného).
            # ⭐ B20.5: jen u dávky přepočtené na 10 g sacharidů.
            _tar_rec_txt += ("U opakujících se jídel s hyperglykemií probrat s lékařem "
                             "poměr sacharidy/inzulin (g/U).")
        elif _tar_top_cause == "Ranni vzestup":
            _tar_rec_txt += "Opakovaný ranní vzestup (3:00 &#8594; probuzení, dny bez jídla) — probrat s lékařem."  # ⭐ V3-4; B25.3
        elif _tar_top_cause == "Po hypu":
            # ⭐ R19 (audit 2026-09-23, rozhodnutí sekce 5, V3-B): ⛔ ne „neopakovat" —
            # pravidlo 15-15: kontrola za 15 min, opakovat při trvající nízké hodnotě.
            # ⭐ B20.5: „po hypu" místo „rebound" (souvislost, ne verdikt).
            # ⭐ D6-6 e (S5-07): pravidlo 15-15 s citací L1-19 (Holt 2021).
            _tar_rec_txt += ("Vysoká glykemie po hypu — při léčbě hypa kontrola za 15 min, "
                             "opakovat při trvající nízké hodnotě" + cit("L1-19")
                             + "; probrat s lékařem.")
        elif _tar_top_cause == "Stres (Garmin)":
            _tar_rec_txt += "Vysoká glykemie při zaznamenaném stresu (Garmin) — probrat s lékařem."  # ⭐ V3-4, B20.5
        _arules.append((2, "&#9651;", _tar_rec_txt))
    # ⭐⭐ NOVÉ PRAVIDLO (2026-08-27): POZDNÍ NOČNÍ HYPOGLYKÉMIE PO AEROBNÍ ZÁTĚŽI
    #
    # PROČ zrovna tohle a proč do pravidel, a ne jen do tabulky sportu:
    #   * u sportujícího DM1 to je ta nejnebezpečnější kombinace — pokles
    #     přichází 4–12 h po tréninku, tedy ve spánku, kdy ho pacient nevnímá;
    #   * z holé CGM křivky se to nepozná, protože v ní není vidět, kdy se
    #     cvičilo — a to je přesně ta informace, kterou report nově má;
    #   * a hlavně: MĚNÍ ROZHODOVÁNÍ. Redukce bazálu / večerního bolusu
    #     v tréninkové dny je standardní postup (Riddell 2017) a lékařka
    #     ho nemůže zvážit, když o té souvislosti neví.
    #
    # ⛔ Je to POČET, ne statistika, ne průměr, ⛔ a žádná dávka. Formulace je
    #    neutrální (AUDIT-FIX 2026-06 v2, kap. 2.5) — pojmenuje vzorec
    #    a pošle ho k diskusi.
    # ⛔ Podmínka `late_evaluable_count > 0` je povinná: bez ní by pravidlo
    #    mlčelo stejně u „nic se nestalo" i u „senzor tou dobou neměřil",
    #    a mlčení pravidel se čte jako „nic k řešení".
    _ag_rule = adv.get("activity_glucose") or {}
    if (_ag_rule.get("available")
            and _ag_rule.get("late_evaluable_count", 0) > 0
            and _ag_rule.get("hypo_late_nocturnal_count", 0) > 0):
        _agr_n = _ag_rule["hypo_late_nocturnal_count"]
        _agr_tot = _ag_rule.get("hypo_late_count", _agr_n)
        _agr_eval = _ag_rule["late_evaluable_count"]
        # Kolik z nich bylo po aerobní/smíšené zátěži — u anaerobní je
        # mechanismus jiný a tvrdit totéž by bylo zavádějící.
        _agr_aero = sum(
            v.get("hypo_late", 0)
            for k, v in (_ag_rule.get("by_load") or {}).items()
            if k in ("aerobic", "mixed")
        )
        # ⭐ D3-2 (4. 10. 2026): ⛔ tvrzení „aerobní zátěž zvyšuje citlivost";
        # věta o literatuře s citací L4-27 (značka MIMO český fragment katalogu).
        _agr_aero_txt = (
            f" Z pozdních hypoglykemií jich {_agr_aero} následovalo po "
            f"aerobní nebo smíšené zátěži (literatura popisuje vyšší citlivost "
            f"na inzulin ještě hodiny po aerobní zátěži" + cit("L4-27") + ")."
            if _agr_aero else ""
        )
        _arules.append((
            1, "&#127769;",
            f"<b>Noční hypoglykemie po fyzické zátěži: {_agr_n}&times;</b> "
            f"(z celkem {_agr_tot} pozdních hypoglykemií v okně 4&#8211;12 h "
            f"po aktivitě; hodnoceno {_agr_eval} aktivit)."
            f"{_agr_aero_txt} "
            # ⭐ D8-3 (6. 10. 2026, S5-132 / T-12): ⛔ „Pokles po treninku prichazi
            # typicky ve spanku, kdy ho pacient nevnima…" ⇒ dvě věty s cit("L5-46")
            # a cit("L4-22b") (stejné jako v sekci aktivit, `_veta_nocni_hypo_d83`).
            + _veta_nocni_hypo_d83
            + "K diskusi s lékařem &#8212; režim v tréninkové dny"
            # ⭐ D4-2 (5. 10. 2026, K-D3-1): ruční „(Riddell MC, Lancet Diabetes
            # Endocrinol 2017)" → cit("L4-27"), MIMO český fragment katalogu.
            # V pravidle jen JEDNA citace: když věta o aerobní zátěži (s L4-27)
            # je, druhá značka na konci by zdvojila totéž [n].
            + ("" if _agr_aero_txt else cit("L4-27")) + "."
        ))

    _arules.sort(key=lambda r: r[0])
    _arules = _arules[:6]
    if _arules:
        # ⭐ D7-1 (6. 10. 2026, rozhodnutí 2): priorita karty bez zdroje pro
        # „riziko" ⇒ neutrální barva D6 pro obě priority (dřív 1 = červená
        # #FFEBEE/#C62828, 2 = oranžová #FFF3E0/#E65100). Štítek „Vysoka /
        # Stredni priorita", pořadí a priority (1 / 2) beze změny.
        _rule_cards = "".join(
            f'<div style="display:flex;gap:12px;align-items:flex-start;padding:10px 14px;'
            f'background:#ECEFF1;'
            f'border-left:4px solid #607D8B;'
            f'border-radius:0 6px 6px 0;margin-bottom:8px">'
            f'<span style="font-size:18px;min-width:24px">{icon}</span>'
            f'<span style="font-size:12px;line-height:1.6">'
            f'<b style="color:#37474F">{"Vysoká priorita" if p == 1 else "Střední priorita"}</b><br>{txt}</span></div>'
            for p, icon, txt in _arules
        )
        _actions_html = (
            # ⭐ R-1.5 (DO-13): nadpis „Body k diskusi s lekarem" (barvy rámečku beze změny).
            f'<div class="sec"><div class="st">Body k diskusi s lékařem</div>'
            f'<div style="background:#FFEBEE;border:2px solid #C62828;border-radius:8px;padding:12px 16px;margin-bottom:16px">'
            f'<span style="color:#C62828;font-weight:700;font-size:13px">&#9888; POUZE ORIENTAČNÍ SIGNÁLY</span><br>'
            # ⭐ D6-7 b (S5-48): věta o zdravotnickém prostředku pryč, zbytek zůstává.
            f'<span style="font-size:11px;color:#C62828">Nejedná se o lékařská doporučení. Všechny úpravy léčby konzultujte s endokrinologem.</span>'
            f'</div>'
            + _rule_cards
            + f'</div>'
        )
    else:
        _actions_html = (
            # ⭐ R-1.5 (DO-13): nadpis „Body k diskusi s lekarem" (barvy rámečku beze změny).
            f'<div class="sec"><div class="st">Body k diskusi s lékařem</div>'
            f'<div style="background:#FFEBEE;border:2px solid #C62828;border-radius:8px;padding:12px 16px;margin-bottom:16px">'
            f'<span style="color:#C62828;font-weight:700;font-size:13px">&#9888; POUZE ORIENTAČNÍ SIGNÁLY</span><br>'
            f'<span style="font-size:11px;color:#C62828">Nejedná se o lékařská doporučení. Všechny úpravy léčby konzultujte s endokrinologem.</span>'
            f'</div>'
            # ⭐ D7-7 (6. 10. 2026, T-08, S5-47): dřív ZELENĚ „✓ Na zaklade dat …
            # nebyly detekovany vyznamne signaly k diskusi. Pokracujte v pravidelnych
            # kontrolach s lekarem." (uklidňující hodnocení bez zdroje) ⇒ neutrální popis.
            + (f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:13px">Žádné pravidlo se nespustilo.</div>'
               if not _kpi_thin else
               # ⛔⭐ Prázdný výstup pravidel při 8% pokrytí senzoru není
               # „vše v pořádku" — pravidla se nemají o co opřít (2026-08-27).
               f'<div style="color:#9E9E9E;font-size:13px">&#8212; <b>Nelze hodnotit.</b> '
               f'Pokrytí CGM je jen {_kpi_cov:.0f} % období — pravidla se nemají '
               f'o co opřít. Prázdný seznam tedy <b>neznamená</b>, že nic k řešení není.</div>')
            + f'</div>'
        )

    # M202/M211: IF karta — pre-compute insight block with visual CSS timeline
    _if_karta_html = ""
    if _ew_has_data and _ew_avg_window is not None:
        _ew_win_fmt = f"{_cislo_cz_d73(_ew_avg_window)}"
        _ew_morning_tbr = 0.0
        _ew_morning_risk = "nodata"  # ⭐ B20.7: barva a text z semaforu bloku
        for _blk in _hrb:
            if _blok_dne_je(_blk, "rano"):
                _ew_morning_tbr = _blk.get("tbr_pct", 0.0)
                _ew_morning_risk = _blk.get("risk", "nodata")
                break

        # M211: CSS horizontal 24h timeline bar
        _tl_fast_before = max(0.0, _ew_avg_first / 24.0 * 100)
        _tl_eating = max(0.0, _ew_avg_window / 24.0 * 100)
        _tl_fast_after = max(0.0, (24.0 - _ew_avg_last) / 24.0 * 100)
        _tl_fast_before = round(_tl_fast_before, 1)
        _tl_eating = round(_tl_eating, 1)
        _tl_fast_after = round(100.0 - _tl_fast_before - _tl_eating, 1)  # avoid float rounding gap
        # ⭐ B20.7 (3. 10. 2026, M-133): barva i věta podle TÉHOŽ semaforu bloku
        # „Rano" (jedna tabulka prahů) — dřív vlastní prahy 5 % / 2 % a „> 2 %".
        _tl_morning_tbr_color = {"high": "#C62828", "low": "#2E7D32"}.get(_ew_morning_risk, "#9E9E9E")
        _tl_html = (
            f'<div style="margin:10px 0 4px">'
            f'<div style="font-size:10px;color:#888;margin-bottom:3px">24h stravovací okno — průměr za období</div>'
            f'<div style="display:flex;height:22px;border-radius:4px;overflow:hidden;width:100%">'
            f'<div style="width:{_tl_fast_before}%;background:#CFD8DC;display:flex;align-items:center;justify-content:center" title="Půst: 00:00–{_ew_first_str}"></div>'
            f'<div style="width:{_tl_eating}%;background:#1565C0;display:flex;align-items:center;justify-content:center;color:#fff;font-size:10px;font-weight:700;letter-spacing:0.3px" title="Stravovací okno: {_ew_first_str}–{_ew_last_str}">{_ew_first_str}–{_ew_last_str}</div>'
            f'<div style="width:{_tl_fast_after}%;background:#CFD8DC" title="Půst: {_ew_last_str}–24:00"></div>'
            f'</div>'
            f'<div style="display:flex;justify-content:space-between;font-size:9px;color:#aaa;margin-top:2px">'
            f'<span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span>'
            f'</div>'
            f'</div>'
        )

        # AUDIT-FIX 2026-06 v2 (kap. 2.5): IF karta podminena profilem pacienta
        # (_if_indicated) — kdyz profil IF neindikuje, zobrazi se neutralni
        # karta misto IF narativu (kratke okno v datech muze odrazet jen
        # nekompletni zaznamy jidel). Bez vyplneneho profilu rozhoduji data.
        if _ew_avg_window < IF_OKNO_H_D86 and _if_indicated:
            # Podminka A: IF pattern (eating window < 10h)
            # ⭐ D8-6 (S5-116): „(<10h)" → štítek `_ew_if_prah_d86`.
            _if_karta_html = (
                f'<div style="margin-top:12px;padding:12px 16px;background:#E3F2FD;border-left:4px solid #1565C0;'
                f'border-radius:0 8px 8px 0;font-size:12px;line-height:1.7">'
                f'<div style="font-weight:700;color:#1A237E;margin-bottom:4px">&#128202; Detekován vzorec přerušovaného půstu (Intermittent Fasting)</div>'
                f'<div style="color:#1565C0">Stravovací okno <b>{_ew_win_fmt}h</b> — krátké stravovací okno odpovídá IF vzorci{_ew_if_prah_d86}.</div>'
                + _tl_html +
                f'<div style="color:#333;margin-top:4px">Ranní TBR (blok 06\u201312h): <b style="color:{_tl_morning_tbr_color}">{_cislo_cz_d73(_ew_morning_tbr)}%</b>'
                # ⭐ D8-5 (6. 10. 2026, S5-49 / T-23): ⛔ hypotéza „moze souviset
                # s prodlouzenym lacnenim od …" (u high jen číslo TBR; okno níž).
                f'{"" if _ew_morning_risk == "high" else (" — ranní blok v cíli i při IF." if _ew_morning_risk == "low" else " — ranní blok nelze hodnotit (málo dat).")}</div>'
                f'<div style="color:#555;margin-top:4px;font-size:11px">'
                f'&#9888; Režim IF probrat s endokrinologem. '  # ⭐ P4 / V5-9; ⭐ D8-5 (zbytek D6-4a): ⛔ „a davkovani"
                f'Průměrný začátek stravování: <b>{_ew_first_str}</b>, konec: <b>{_ew_last_str}</b>.</div>'
                # ⭐ D8-5 (S5-49 / T-23): „Ref: Zaharieva … 2020. Rinaldi … 2021."
                # pryč (nejsou v ZDROJE.md). Stejně v šabloně patička sekce
                # Stravovací okno „Ref: IF u DM1 — Zaharieva … individualni
                # vzorce, konzultujte" → „Pozdni jidlo a nocni hyperglykemii
                # probrat s lekarem."
                f'</div>'
            )
        elif _ew_avg_window < IF_OKNO_H_D86 and not _if_indicated:
            # AUDIT-FIX 2026-06 v2 (kap. 2.5): data ukazuji kratke okno, ale
            # profil pacienta IF neindikuje → neutralni pozorovani bez IF narativu.
            _if_karta_html = (
                f'<div style="margin-top:12px;padding:10px 14px;background:#f8f9fc;border-left:3px solid #90CAF9;'
                f'border-radius:0 6px 6px 0;font-size:11px;color:#555;line-height:1.6">'
                f'&#9432; Stravovací okno dle zaznamenaných jídel <b>{_ew_win_fmt}h</b>. '
                f'Profil pacienta krátké stravovací okno (IF) neindikuje — krátké okno v datech '
                f'může odrážet nekompletní záznamy jídel. Interpretujte opatrně.'
                + _tl_html +
                f'</div>'
            )
        elif _ew_avg_window < 14.0:
            # Podminka B: standardni vzorec (10-14h)
            _if_karta_html = (
                f'<div style="margin-top:12px;padding:10px 14px;background:#f8f9fc;border-left:3px solid #90CAF9;'
                f'border-radius:0 6px 6px 0;font-size:11px;color:#555;line-height:1.6">'
                # ⭐ D8-5 (6. 10. 2026, S5-104 / T-20): ⛔ „Sledujte korelaci…" →
                # popis dat (ranní TBR téhož bloku).
                f'&#9432; Stravovací okno <b>{_ew_win_fmt}h</b> — standardní vzorec. '
                f'Ranní TBR (blok 06\u201312h): {_cislo_cz_d73(_ew_morning_tbr)}%.'
                + _tl_html +
                f'</div>'
            )
        # Podminka C: >= 14h nebo nedostatek dat → _if_karta_html = "" (nezobrazit)

    def _b207_nd_sub(_b: dict) -> str:
        """⭐ B20.7: podtitul šedé karty — pokrytí času (nové), jinak počet čtení."""
        _p = _b.get("pokryti_pct")
        if _b.get("duvod_nodata") == "pokryti" and _p is not None:
            return f'{float(_p):.0f} % času se senzorem'
        return f'{_b.get("n", 0)} CGM čtení'

    # M201: Lekarsky souhrn — pre-compute variables
    # Semafory (hypo risk blocks) for page 1
    # M225 fix: _calc_hypo_risk_blocks returns "label" and "tbr_pct" (not "block_name"/"tbr_percent")
    _doc_hrb_html = ""
    for _hrb_blk in _hrb:
        _blk_risk = _hrb_blk.get("risk", "low")
        _blk_icon, _blk_bg, _blk_col = _hrb_risk_cfg.get(_blk_risk, ("\u26aa", "#f5f5f5", "#666"))
        _blk_name = _hrb_blk.get("label", _hrb_blk.get("block_name", ""))   # M225: correct key
        _blk_hours = _hrb_blk.get("hours", "")
        _blk_tbr = _hrb_blk.get("tbr_pct", _hrb_blk.get("tbr_percent", 0))  # M225: correct key
        _blk_hypo = _hrb_blk.get("hypo_count", 0)
        # ⛔ Nehodnotitelný blok NEUKAZUJE „TBR 0,0 %" — to je číslo, které
        # doktorka přečte jako naměřený výsledek (oprava 2026-08-27).
        _blk_nd = _blk_risk == "nodata"
        _blk_n_val = _hrb_blk.get("n", 0)
        _blk_tbr_cell = ('&#8212; bez dat' if _blk_nd else f'TBR {_cislo_cz_d73(_blk_tbr)}%')
        _blk_sub_cell = (_b207_nd_sub(_hrb_blk) if _blk_nd
                         else f'Hypo úseky {_blk_hypo}x')
        _doc_hrb_html += (
            f'<div style="flex:1;padding:10px;background:{_blk_bg};border-radius:8px;text-align:center;'
            f'border:1px solid {_blk_col};min-width:0">'
            f'<div style="font-size:20px;line-height:1">{_blk_icon}</div>'
            f'<div style="font-size:11px;font-weight:700;color:#333;margin:4px 0">{_blk_name}</div>'
            f'<div style="font-size:9px;color:#888;margin-bottom:3px">{_blk_hours}h</div>'
            f'<div style="font-size:11px;color:{_blk_col};font-weight:700">{_blk_tbr_cell}</div>'
            f'<div style="font-size:10px;color:#666">{_blk_sub_cell}</div>'
            f'</div>'
        )

    # M228: TAR semafory for doctor summary (compact, similar to _doc_hrb_html)
    _doc_trb_html = ""
    for _trb_blk in _trb:
        _tblk_risk = _trb_blk.get("risk", "low")
        _tblk_icon, _tblk_bg, _tblk_col = _trb_risk_cfg.get(_tblk_risk, ("\u26aa", "#f5f5f5", "#666"))
        _tblk_name = _trb_blk.get("label", "")
        _tblk_hours = _trb_blk.get("hours", "")
        _tblk_tar1 = _blk_tar_std(_trb_blk)  # B18.1: > 10,0 mezinárodně
        _tblk_ep = _trb_blk.get("tar_episode_count", 0)
        _tblk_th = _trb_blk.get("tir_high", 10.0)
        _tblk_nd = _tblk_risk == "nodata"
        _tblk_n_val = _trb_blk.get("n", 0)
        _tblk_tar_cell = ('&#8212; bez dat' if _tblk_nd
                          else 'TAR &#8212;' if _tblk_tar1 is None
                          else f'TAR {_cislo_cz_d73(_tblk_tar1)}%')
        _tblk_sub_cell = (_b207_nd_sub(_trb_blk) if _tblk_nd else f'Hyper {_tblk_ep}x')
        _doc_trb_html += (
            f'<div style="flex:1;padding:10px;background:{_tblk_bg};border-radius:8px;text-align:center;'
            f'border:1px solid {_tblk_col};min-width:0">'
            f'<div style="font-size:20px;line-height:1">{_tblk_icon}</div>'
            f'<div style="font-size:11px;font-weight:700;color:#333;margin:4px 0">{_tblk_name}</div>'
            f'<div style="font-size:9px;color:#888;margin-bottom:3px">{_tblk_hours}h</div>'
            f'<div style="font-size:11px;color:{_tblk_col};font-weight:700">{_tblk_tar_cell}</div>'
            f'<div style="font-size:10px;color:#666">{_tblk_sub_cell}</div>'
            f'</div>'
        )

    # ── Hlavní report: karty „Riziko hypoglykemie podle denni doby" ─────────
    # Předpočítáno tady (ne v obřím f-stringu níž), aby šlo rozlišit
    # nehodnotitelný blok. ⛔ Šedá karta místo zelené s „0,0 %".
    _hrb_cards_html = ""
    _hrb_recs_html = ""
    for _mb in _hrb:
        _mb_risk = _mb.get("risk", "low")
        _mb_ic, _mb_bg, _mb_co = _hrb_risk_cfg.get(_mb_risk, ("⚪", "#f5f5f5", "#666"))
        _mb_nd = _mb_risk == "nodata"
        _mb_n = _mb.get("n", 0)
        _mb_val = '&#8212;' if _mb_nd else f'{_cislo_cz_d73(_mb.get("tbr_pct", 0.0))}%'
        # ⭐ B20.7: šedá karta uvádí pokrytí času bloku; hodnocená i pod 3,0.
        _mb_tbr2 = _mb.get("tbr2_pct")
        _mb_val_sub = ((_b207_nd_sub(_mb) if _mb.get("duvod_nodata") == "pokryti"
                        else f'jen {_mb_n} CGM čtení v tomto bloku')
                       if _mb_nd else 'TBR (&lt;3,9 mmol/L)'
                       + (f' &#183; pod 3,0: {_cislo_cz_d73(float(_mb_tbr2))} %' if _mb_tbr2 is not None else ''))
        _mb_cnt = ('&#8212;' if _mb_nd else f'{_mb.get("hypo_count", 0)}\xd7')
        _mb_cnt_sub = ('nehodnoceno' if _mb_nd else 'hypo příhod')
        _hrb_cards_html += (
            f'<div style="flex:1;min-width:140px;padding:14px 16px;background:{_mb_bg};'
            f'border-radius:10px;border-left:4px solid {_mb_co};border-top:1px solid {_mb_co}22">'
            f'<div style="font-size:14px;font-weight:700;color:{_mb_co}">{_mb_ic} {_mb.get("label", "")}</div>'
            f'<div style="font-size:11px;color:#666;margin-bottom:8px">{_mb.get("hours", "")}</div>'
            f'<div style="font-size:20px;font-weight:800;color:{_mb_co}">{_mb_val}</div>'
            f'<div style="font-size:10px;color:#888">{_mb_val_sub}</div>'
            f'<div style="font-size:13px;font-weight:700;color:#333;margin-top:6px">{_mb_cnt}</div>'
            f'<div style="font-size:10px;color:#888">{_mb_cnt_sub}</div></div>'
        )
        _hrb_recs_html += (
            f'<div style="margin-bottom:6px"><span style="font-size:11px;font-weight:700;color:#555">'
            f'{_mb.get("label", "")} ({_mb.get("hours", "")})</span>'
            + _hrb_rec_text(_mb)  # ⭐ B20.7: táž tabulka prahů jako semafor
            + '</div>'
        )

    # 7-col hypo table rows for page 2 (without Pokles/IOB columns)
    _doc_hypo_rows = ""
    # ⭐ R-1.7 (N-10): posledních 20 + poznámka „Zobrazeno 20 z N" (`oriznuto_r17`).
    for _de in nejnovejsi_r17(hypo_events, 20):
        _dl = _hypo_okno_label(_de)  # ⭐ B20.2: noc / pozdní večer / den
        # \u2b50 D1-1 (3. 10. 2026): `zotaveni_min` (B20.6), \u26d4 \u010derven\u011b > 45 min.
        _dr = zotaveni_bunka_text(_de)
        _dr_style = "" if _de.get("zotaveni_min") is not None else "color:#888"
        _dc = _de.get("root_cause", "Nezjistena")
        _dcc = _cause_colors.get(_dc, "#888")
        _dcl = _cause_labels.get(_dc, _esc(_dc))
        # ⭐ B24.4: místo „~jistota" (M241) údaje z dat
        _dc_det = hypo_souvislost_detail(_de)
        _dc_conf_html = (f'<br><span style="font-size:8px;color:#666">{_dc_det}</span>'
                         if _dc_det else '')
        _doc_hypo_rows += (
            f'<tr><td style="font-size:11px;white-space:nowrap">{_de.get("start_date_local", "")}</td>'
            f'<td style="white-space:nowrap">{_de.get("start_local", _de["start"][11:16])}</td>'
            f'<td>{hypo_duration_label(_de)}</td>'
            f'<td style="color:#C62828;font-weight:600">{_cislo_cz_raw_be4(_de["nadir"])}</td>'
            f'<td style="white-space:nowrap">{_dl}</td>'
            f'<td style="{_dr_style}">{_dr}</td>'
            f'<td style="color:{_dcc};font-size:11px;font-weight:600">{_dcl}{_dc_conf_html}</td></tr>'
        )

    _doc_avg_rec = f"{hypo_avg_recovery:.0f} min" if hypo_avg_recovery is not None else "\u2014"

    # M297e: Compact data sources for doctor header (pipe-separated with day counts)
    _doc_parts = []
    if data.quality.has_insulin_data:
        _doc_parts.append("&#128137; NovoPen 6")
    # ⭐ 2026-09-09: název CGM z dat, ne natvrdo „Libre 2+" (jen popisek).
    _doc_parts.append(f"&#128225; {(_dsu.get('cgm') or {}).get('source_label') or 'Libre 2+'}")
    if _dsu.get("stress", {}).get("available") or _dsu.get("steps", {}).get("available"):
        _garmin_max_d = max(_dsu.get("stress", {}).get("days", 0), _dsu.get("steps", {}).get("days", 0))
        _doc_parts.append(f"&#8986; Garmin: {_garmin_max_d}d")
    if _dsu.get("heart_rate", {}).get("available"):
        _doc_parts.append(f"&#128241; HC: {_dsu['heart_rate']['days']}d")
    if _oura_avail and _oura_days > 0:
        # ⭐ R-1.9: zobrazený počet jen za uzavřené dny (jako hlavička výš)
        _doc_parts.append(f"&#128995; Oura: {(_dsu.get('oura_hrv') or {}).get('days', _oura_days)}d")
    if _bp_avail and _bp_data.get("count", 0) > 0:
        _doc_parts.append(f"&#128147; TK: {_bp_data['count']}x")
    # M301b: SpO2 badge in doctor summary
    if _oura_avail:
        _spo2_scr_doc = (_oura.get("spo2_screening") or {})
        if _spo2_scr_doc.get("osa_flag"):
            # ⭐ B25.5 (3. 10. 2026, M-131): popis dat, ⛔ štítek „OSA" (diagnóza).
            _doc_parts.append(
                f"&#129723; SpO2 pod 93&#160;%: {_spo2_scr_doc.get('critical_nights', 0)}"
                f" z {_spo2_scr_doc.get('total_nights', 0)} nocí (Oura)")
        elif _spo2_scr_doc.get("avg"):
            _doc_parts.append(f"&#129723; SpO2: {_cislo_cz_d73(_spo2_scr_doc['avg'])}%")
    # M302: Wellness badge
    if _gw_unavail and _gw.get("unavailable_reason") == "low_coverage":
        # ⭐ R03 (V3-B): nevydané skóre ⛔ nezmizí potichu (DK11).
        _doc_parts.append("&#127942; Wellness: nevyhodnoceno (pokrytí senzorem &lt; 70 %)")
    if _gw_score > 0 and not _gw_unavail:
        # ⭐ U čísla VŽDY sestava (zadání majitele): „Wellness: 100/100 (CGM)"
        # ≠ „(CGM + Oura Ring)" — jinak skok po koupi prstenu vypadá jako zdraví.
        _doc_parts.append(f"&#127942; Wellness: {_gw_score}/100 ({_gw_setup_txt}"
                          + (f"; {_gw_n_inc} z {_gw_n_exp} složek" if _gw_partial else "") + ")")
    # ⭐ Kvalita dat z wearables — individuální 100 % (nejlepší den pacienta).
    _wdq = adv.get("wearable_data_quality") or {}
    if _wdq.get("overall_pct") is not None:
        _doc_parts.append(f"&#128202; Kvalita dat wearables: {_wdq['overall_pct']:.0f}% "
                          f"({' + '.join(_wdq.get('basis') or [])}; 100 % = jeho nejlepší den)")
    _doc_src = " &nbsp;| ".join(_doc_parts)

    # ⭐ 2026-09-09: „Zdroje:" v disclaimerech (patička + lékařský souhrn) se
    # SKLÁDAJÍ z toho, co pacient reálně má — dřív natvrdo „FreeStyle Libre 2
    # Plus, NovoPen 6 NFC, Garmin CIQ, Health Connect" i pacientovi s Dexcomem
    # a Ourou bez Garminu. Wearables se iterují z přehledu (registr).
    _disc_src_parts = [(_dsu.get("cgm") or {}).get("source_label") or "FreeStyle Libre 2 Plus"]
    if data.quality.has_insulin_data:
        _disc_src_parts.append("NovoPen 6 NFC")
    if _wsrc:
        _disc_src_parts += [s["label"] for s in _wsrc.get("sources", []) if s.get("state") == "used"]
    else:
        # bez přehledu: staré chování podle dat
        if data.quality.has_garmin_data:
            _disc_src_parts.append("Garmin CIQ")
        if _dsu.get("heart_rate", {}).get("available"):
            _disc_src_parts.append("Health Connect")
        if _oura_avail and _oura_days > 0:
            _disc_src_parts.append("Oura Ring")
    _disc_sources_txt = ", ".join(_disc_src_parts)

    # DQ compact for doctor header
    def _doc_dq_col(pct: float) -> str:
        return "#28a745" if pct >= 80 else "#856404" if pct >= 50 else "#dc3545"
    _doc_dq_html = (
        f'<span style="color:{_doc_dq_col(_dq_cgm_pct)};font-weight:600;margin-right:6px">CGM {_dq_cgm_pct:.0f}%</span>'
        f'<span style="color:{_doc_dq_col(_dq_nfc_pct)};font-weight:600;margin-right:6px">Dny s dávkou z pera {_dq_nfc_pct:.0f}%</span>'
        f'<span style="color:{_doc_dq_col(_dq_meals_pct)};font-weight:600">Jídla {_dq_meals_pct:.0f}%</span>'
    )

    # KPI cards row for doctor summary
    # ⭐ D2-1 (3. 10. 2026, K-D1-1): KPI TBR1 z tabulky B20.7 — červeně
    # „ZVYSENO" při ≥ cíl (65+ ⇒ 1 %), jinak zeleně „OK". ⛔ Oranžová od 2 %.
    _tbr1_nad_cilem = procento_pod_prahem_cervene_b207("pod_3_9", tbr1, senior=_tbr1_senior)
    _tbr1_kpi_col_doc = "#C62828" if _tbr1_nad_cilem else "#2E7D32"
    # ⭐ D1-2 (3. 10. 2026, B18-2): KPI pod 3,0 z `SEMAFOR_PRAHY_B207` —
    # červeně ≥ 1 %, jinak zeleně „V normě" (🟢 v cíli). ⛔ Oranžový mezistupeň
    # „> 0 %" pryč. Událost pod 3,0 hlásí banner (počet, B20.8), ne barva %.
    _tbr2_cervene = procento_pod_prahem_cervene_b207("pod_3_0", data.cgm.tbr2_percent)
    _tbr2_kpi_col = "#C62828" if _tbr2_cervene else "#2E7D32"
    _tbr2_status_doc = "Zvýšeno!" if _tbr2_cervene else "V normě"
    # AUDIT-FIX 2026-06 v2 (kap. 2.5): poradi KPI zmeneno \u2014 TBR1/TBR2 (hypo)
    # PRED TIR. Hypoglykemie je u tohoto reportu primarni bezpecnostni
    # metrika a nesmi byt zastinena dobrym TIR.
    # ⭐ CL-NEW-03: verdikt v lékařském souhrnu jen z mezinárodního TIR.
    # ⭐ D7-2 (S5-25): štítek „Splnuje / Nesplnuje cil ≥ 70 %" jako v celém
    # reportu (dřív „OK" / „POD CILEM").
    if _tir_is_standard:
        _doc_tir_verdict = _tir_stitek_d72(tir, ikona=False)
    elif _tir_eval is None:
        _doc_tir_verdict = "BEZ HODNOCENÍ"
    else:
        _doc_tir_verdict = f"MEZINÁR. {_cislo_cz_d73(_tir_eval)}%: " + _tir_stitek_d72(_tir_eval, ikona=False)
    # ⛔ Bez falešného uklidnění: při málo datech senzoru „Splnuje cil" nesmí
    # zaznít (stejná pojistka jako exec KPI a karta TIR — `_kpi_thin_badge`).
    _doc_tir_eval = tir if _tir_is_standard else _tir_eval
    if _kpi_thin and _doc_tir_eval is not None and _doc_tir_eval >= TIR_CIL_PCT_D72:
        _doc_tir_verdict = _kpi_thin_badge
    _doc_kpi_row = (
        f'<div style="display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin:10px 0">'
        f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {_tbr1_kpi_col_doc}">'
        f'<div style="font-size:10px;color:#666;text-transform:uppercase">TBR1</div>'
        f'<div style="font-size:22px;font-weight:800;color:{_tbr1_kpi_col_doc};margin:2px 0">{_fmt_tbr1_1f}%</div>'
        f'<div style="font-size:9px;color:{_tbr1_kpi_col_doc};font-weight:700">{"ZVÝŠENO" if _tbr1_nad_cilem else "OK"}</div>'
        f'<div style="font-size:8px;color:#aaa">{_cil39_velke}</div></div>'
        f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {_tbr2_kpi_col}">'
        f'<div style="font-size:10px;color:#666;text-transform:uppercase">TBR2</div>'
        f'<div style="font-size:22px;font-weight:800;color:{_tbr2_kpi_col};margin:2px 0">{_fmt_data_cgm_tbr2_percent_1f}%</div>'
        f'<div style="font-size:9px;color:{_tbr2_kpi_col};font-weight:700">{_tbr2_status_doc}</div>'
        f'<div style="font-size:8px;color:#aaa">Cíl &lt;1%</div></div>'
        f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {_tir_kpi_color}">'
        f'<div style="font-size:10px;color:#666;text-transform:uppercase">TIR</div>'
        f'<div style="font-size:22px;font-weight:800;color:{_tir_kpi_color};margin:2px 0">{_fmt_tir_1f}%</div>'
        f'<div style="font-size:9px;color:{_tir_kpi_color};font-weight:700">{_doc_tir_verdict}</div>'
        f'<div style="font-size:8px;color:#aaa">{_tir_range_lbl}</div></div>'
        f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {_gmi_kpi_color}">'
        f'<div style="font-size:10px;color:#666;text-transform:uppercase">GMI</div>'
        f'<div style="font-size:22px;font-weight:800;color:{_gmi_kpi_color};margin:2px 0">{_gmi_val_html}</div>'
        f'<div style="font-size:9px;color:{_gmi_kpi_color};font-weight:700">{gmi_status}</div>'
        f'<div style="font-size:8px;color:#aaa">bez cíle{_c_gmi}</div></div>'
        f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid {_cv_kpi_color}">'
        f'<div style="font-size:10px;color:#666;text-transform:uppercase">CV</div>'
        f'<div style="font-size:22px;font-weight:800;color:{_cv_kpi_color};margin:2px 0">{_fmt_cv_val_1f}%</div>'
        f'<div style="font-size:9px;color:{_cv_kpi_color};font-weight:700">{"STABILNÍ" if cv_val <= 36 else "VYŠŠÍ KOLÍSÁNÍ"}</div>'
        f'<div style="font-size:8px;color:#aaa">Cíl \u226436%{_c_cv}</div></div>'
        f'<div style="background:#f8f9ff;border-radius:8px;padding:10px;text-align:center;border-top:3px solid #1565C0">'
        f'<div style="font-size:10px;color:#666;text-transform:uppercase">TDD</div>'
        f'<div style="font-size:22px;font-weight:800;color:#1565C0;margin:2px 0">{_fmt_data_insulin_avg_tdd_1f}U</div>'
        f'<div style="font-size:9px;color:#666;font-weight:600">R {_fmt_data_insulin_avg_rapid_daily_1f}+B {_fmt_data_insulin_avg_slow_daily_1f}</div>'
        f'<div style="font-size:8px;color:#aaa">/den</div></div>'
        f'</div>'
    )

    # TIR visualization bar for doctor summary
    # \u26d4 2026-08-27: segmenty jdou z ROZKLADU dle prah\u016f pacienta
    # (below_t / tir / tar1 = v\u017edy 100 %), NE z klinick\u00e9ho TBR1 (fixn\u00ed 3,9),
    # kter\u00e9 se s TIR p\u0159ekr\u00fdv\u00e1. Klinick\u00e9 TBR1 m\u00e1 vlastn\u00ed KPI dla\u017edici nad
    # pruhem a nav\u00edc pozn\u00e1mku v legend\u011b, kdy\u017e se prahy li\u0161\u00ed.
    _doc_tir_bar = (
        f'<div style="height:22px;display:flex;border-radius:5px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.12);margin:6px 0">'
        + (f'<div style="flex:{max(1,round(below_t))};background:#EF5350;display:flex;align-items:center;justify-content:center;color:#fff;font-size:9px;font-weight:700">{_fmt_below_0f}%</div>' if below_t > 1 else '')
        + f'<div style="flex:{max(1,round(tir))};background:#388E3C;display:flex;align-items:center;justify-content:center;color:#fff;font-size:11px;font-weight:700">{_fmt_tir_0f}%</div>'
        + (f'<div style="flex:{max(1,round(tar1))};background:#FB8C00;display:flex;align-items:center;justify-content:center;color:#fff;font-size:9px;font-weight:700">{_fmt_tar1_0f}%</div>' if tar1 > 1 else '')
        + f'</div>'
        + f'<div style="display:flex;gap:12px;font-size:9px;color:#666;margin-bottom:10px;flex-wrap:wrap">'
        + f'<span style="color:#EF5350">&#9632; {_bands_low_lbl} {_fmt_below_1f}%</span>'
        + f'<span style="color:#388E3C">&#9632; V cíli {_cislo_cz_d73(_tir_low_html)}\u2013{_cislo_cz_d73(_tir_high_html)} {_fmt_tir_1f}%</span>'
        + f'<span style="color:#FB8C00">&#9632; {_bands_high_lbl} {_fmt_tar1_1f}%</span>'
        + f'<span>= 100 %{_bands_hypo_note}</span>'
        + f'</div>'
    )

    # M232: Pre-build bazal context box for full report (info box in Bazal/Bolus ratio section)
    # ⭐ R20 (V3-B): navíc noční TBR < cíl (a známé) a neutrální text bez „adekvátní".
    # ⭐ D6-6 c+d (5. 10. 2026, S5-30): dřív ZELENÝ box „Klinicky kontext: …
    # Nizky podil bazalu v TDD (x %) muze souviset s velkymi jidelnimi bolusy
    # (IF vzorec…)" — výklad bez zdroje pryč, neutrální barva, zbývá popis dat
    # (nalačno, noční TBR, noční TIR) a obecné „probrat s lekarem". Rozmezí
    # nalačno = NALACNO_ROZMEZI_D66 (dřív 4,5–6,5 v boxu a 4,5–< 7,0 v poznámce).
    # Práh spuštění bazál < 25 % beze změny (❔ D8).
    # ⭐ D8-7 (6. 10. 2026, rozhodnutí 3 A): práh < 25 % beze změny (z konstanty
    # BAZAL_M232_POD_PCT_D87); box i poznámka nesou štítek „pravidlo GlucoBite".
    _m232_podminka_d66 = (bb_basal_r > 0 and bb_basal_r < BAZAL_M232_POD_PCT_D87
                          and fasting_med is not None
                          and _nal_lo_d66 <= fasting_med <= _nal_hi_d66 and _r20_night_ok)
    _m232_prah_d87 = prah_gb_d86(f'&lt;&#160;{BAZAL_M232_POD_PCT_D87} %')
    _bazal_context_box_html = ""
    if _m232_podminka_d66:
        _bazal_context_box_html = (
            f'<div style="margin-top:8px;padding:10px 14px;background:#ECEFF1;border-left:4px solid #607D8B;'
            f'border-radius:0 6px 6px 0;font-size:12px;color:#37474F;margin-bottom:8px">'
            f'&#8505; <b>Klinický kontext:</b> Ranní glykemie nalačno (medián) {_cislo_cz_d73(fasting_med)}&nbsp;mmol/L, '
            f'noční TBR {_cislo_cz_d73(night_tbr1)}&nbsp;%, noční TIR {night_tir:.0f}&nbsp;%. Popis dat &#8212; probrat s lékařem.'
            f'{_m232_prah_d87}</div>'
        )

    # M232: Bazal safety footnote for doctor summary (injected after bazal rule card if fasting OK)
    # ⭐ R20 (audit 2026-09-23, rozhodnutí sekce 5, V3-B): dřív BEZ dolní meze
    # a bez nočního TBR ⇒ medián 3,2 dostal zelené „bazal se jevi jako
    # adekvatni". Teď fasting v NALACNO_ROZMEZI_D66 + noční TBR < cíl a neutrální text.
    # ⭐ D6-6: bez „muze souviset s velkymi jidelnimi bolusy", neutrální barva.
    _bazal_doc_footnote_232 = ""
    if _m232_podminka_d66:
        _bazal_doc_footnote_232 = (
            f'<div style="margin-top:-4px;margin-bottom:8px;padding:6px 12px;background:#ECEFF1;'
            f'border-left:3px solid #607D8B;border-radius:0 5px 5px 0;font-size:10px;color:#37474F">'
            f'&#9432; <b>Pozn.:</b> Ranní glykemie nalačno (medián) {_cislo_cz_d73(fasting_med)}&nbsp;mmol/L (02&#8211;05h), '
            f'noční TBR {_cislo_cz_d73(night_tbr1)}&nbsp;%, noční TIR {night_tir:.0f}&nbsp;%. Popis dat &#8212; probrat s lékařem.'
            f'{_m232_prah_d87}</div>'
        )

    # Action rule cards for doctor summary (compact version, same data as _arules)
    # M232: injects safety footnote after the bazal rule card when fasting is OK
    if _arules:
        _doc_rule_cards_parts = []
        for _ap, _ai, _at in _arules:
            # ⭐ D7-1 (6. 10. 2026, rozhodnutí 2): neutrální barva D6 pro obě
            # priority (dřív červená / oranžová); štítek a pořadí beze změny.
            _doc_rule_cards_parts.append(
                f'<div style="display:flex;gap:8px;align-items:flex-start;padding:7px 10px;'
                f'background:#ECEFF1;'
                f'border-left:3px solid #607D8B;'
                f'border-radius:0 5px 5px 0;margin-bottom:6px">'
                f'<span style="font-size:15px;min-width:18px">{_ai}</span>'
                f'<span style="font-size:11px;line-height:1.5">'
                f'<b style="color:#37474F">{"Vysoká priorita" if _ap == 1 else "Střední priorita"}</b><br>{_at}</span></div>'
            )
            # M232: inject safety footnote immediately after the bazal rule card
            # ⭐ D6-6 c: podle PŘÍZNAKU (text pravidla nízkého bazálu z proměnné),
            # ne podle hledání textu "Bazalni inzulin tvori pouze" v kartě.
            if (_bazal_nizky_rule_txt_d66 is not None and _at == _bazal_nizky_rule_txt_d66
                    and _bazal_doc_footnote_232):
                _doc_rule_cards_parts.append(_bazal_doc_footnote_232)
        _doc_rule_cards = "".join(_doc_rule_cards_parts)
    else:
        _doc_rule_cards = (
            # ⭐ D7-7 (T-08, S5-47): dřív zeleně „✓ Zadne vyznamne signaly k diskusi."
            f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:12px">Žádné pravidlo se nespustilo.</div>'
            if not _kpi_thin else
            f'<div style="color:#9E9E9E;font-size:12px">&#8212; Nelze hodnotit '
            f'(pokrytí CGM {_kpi_cov:.0f} % období).</div>'
        )

    # M243: TAR doporuceni v lekarskem souhrnu — ⭐ B20.7 (3. 10. 2026): jen
    # ČERVENÉ bloky (táž tabulka prahů jako semafor). 🪤 Dřív vlastní práh
    # „TAR1 > 5 %" — souhrn ukazoval text u bloku, který svítil zeleně.
    _doc_tar_rec_parts = []
    for _tb243 in _trb:
        _tar1_243 = _blk_tar_std(_tb243)  # B18.1: > 10,0 mezinárodně
        if _tar1_243 is not None and _tb243.get("risk") == "high":
            _label243 = _tb243.get("label", "")
            _hours243 = _tb243.get("hours", "")
            _rec243 = _trb_rec_text(_tb243)
            if _rec243:
                _doc_tar_rec_parts.append(
                    f'<div style="margin-bottom:6px">'
                    f'<span style="font-size:11px;font-weight:700;color:#E65100">'
                    f'&#9651; TAR {_label243} ({_hours243}) — TAR1 {_cislo_cz_d73(_tar1_243)}%</span>'
                    + _rec243 + '</div>'
                )
    _doc_tar_rec_html = "".join(_doc_tar_rec_parts)

    # M209: AGP miniature for doctor summary (pure SVG, no JS — works in print mode)
    _doc_agp_mini_html = ''
    if agp:
        _svg_w, _svg_h = 560, 110
        _lm, _rm, _tm, _bm = 28, 6, 6, 20
        _pw = _svg_w - _lm - _rm
        _ph = _svg_h - _tm - _bm
        _y_min_agp, _y_max_agp = 2.0, 16.0
        _y_range_agp = _y_max_agp - _y_min_agp

        def _ax(hm): return _lm + (hm / 24.0) * _pw
        def _ay(v):  return _tm + (1.0 - (max(_y_min_agp, min(_y_max_agp, v)) - _y_min_agp) / _y_range_agp) * _ph

        # Downsample na ~30 min pro kompaktní SVG. B21.4: sloty jsou 15min
        # (96 za den) ⇒ každý 2. (dřív 5min sloty ⇒ každý 6.).
        _agp_ds = agp[::2] if len(agp) > 48 else agp

        def _agp_pts(key):
            # B21.4: slot bez dat ze 7 různých dní má `None` ⇒ vynechat.
            return [(float(a["hour_minute"]), float(a[key])) for a in _agp_ds
                    if a.get(key) is not None]

        _ap5  = _agp_pts("p5")
        _ap25 = _agp_pts("p25")
        _ap50 = _agp_pts("p50")
        _ap75 = _agp_pts("p75")
        _ap95 = _agp_pts("p95")

        def _agp_poly(fwd, bwd):
            f = " ".join(f"{_ax(h):.1f},{_ay(v):.1f}" for h, v in fwd)
            b = " ".join(f"{_ax(h):.1f},{_ay(v):.1f}" for h, v in reversed(bwd))
            return f + " " + b

        def _agp_line(pts):
            if not pts: return ""
            return "M " + " L ".join(f"{_ax(h):.1f},{_ay(v):.1f}" for h, v in pts)

        _tz_top_agp = _ay(_tir_high_html)
        _tz_bot_agp = _ay(_tir_low_html)

        _agp_grid = ""
        for _h in [0, 6, 12, 18, 24]:
            _gx = _ax(_h)
            _agp_grid += f'<line x1="{_gx:.1f}" y1="{_tm}" x2="{_gx:.1f}" y2="{_tm + _ph:.1f}" stroke="#eee" stroke-width="0.5"/>'
            _agp_grid += f'<text x="{_gx:.1f}" y="{_svg_h - 3}" text-anchor="middle" font-size="8" fill="#999">{_h}:00</text>'
        for _yv in [4, 7, 10, 13]:
            _gy = _ay(_yv)
            _agp_grid += f'<line x1="{_lm}" y1="{_gy:.1f}" x2="{_svg_w - _rm}" y2="{_gy:.1f}" stroke="#f0f0f0" stroke-width="0.5"/>'
            _agp_grid += f'<text x="{_lm - 2}" y="{_gy + 3:.1f}" text-anchor="end" font-size="7" fill="#999">{_yv}</text>'

        _med_avg = round(sum(v for _, v in _ap50) / len(_ap50), 1) if _ap50 else 0
        _p25_avg = round(sum(v for _, v in _ap25) / len(_ap25), 1) if _ap25 else 0
        _p75_avg = round(sum(v for _, v in _ap75) / len(_ap75), 1) if _ap75 else 0

        _doc_agp_mini_html = (
            f'<div style="margin:8px 0 4px">'
            f'<div style="font-size:10px;font-weight:700;color:#1A237E;margin-bottom:2px">'
            f'AGP ({data.period_days}\u00a0dn\xed) \u2014 medi\xe1n + percentily{_agp_orientacni_html}'  # B21.4
            f'</div>'
            f'<svg viewBox="0 0 {_svg_w} {_svg_h}" style="width:100%;height:{_svg_h}px;display:block">'
            f'<rect x="{_lm}" y="{_tz_top_agp:.1f}" width="{_pw}" height="{_tz_bot_agp - _tz_top_agp:.1f}" fill="rgba(76,175,80,0.07)" stroke="none"/>'
            + _agp_grid
            + (f'<polygon points="{_agp_poly(_ap95, _ap5)}" fill="rgba(187,222,251,0.45)" stroke="none"/>' if _ap5 and _ap95 else '')
            + (f'<polygon points="{_agp_poly(_ap75, _ap25)}" fill="rgba(25,118,210,0.28)" stroke="none"/>' if _ap25 and _ap75 else '')
            + f'<line x1="{_lm}" y1="{_tz_top_agp:.1f}" x2="{_svg_w - _rm}" y2="{_tz_top_agp:.1f}" stroke="rgba(251,140,0,0.4)" stroke-width="0.8" stroke-dasharray="3,2"/>'
            + f'<line x1="{_lm}" y1="{_tz_bot_agp:.1f}" x2="{_svg_w - _rm}" y2="{_tz_bot_agp:.1f}" stroke="rgba(239,83,80,0.35)" stroke-width="0.8" stroke-dasharray="3,2"/>'
            + (f'<path d="{_agp_line(_ap50)}" fill="none" stroke="#0D47A1" stroke-width="1.8" stroke-linejoin="round"/>' if _ap50 else '')
            + f'</svg>'
            + f'<div style="display:flex;gap:10px;font-size:8px;color:#666;margin-top:1px;align-items:center;flex-wrap:wrap">'
            + f'<span><span style="background:rgba(187,222,251,0.8);display:inline-block;width:10px;height:7px;border-radius:1px;vertical-align:middle"></span> 5\u201395%</span>'
            + f'<span><span style="background:rgba(25,118,210,0.5);display:inline-block;width:10px;height:7px;border-radius:1px;vertical-align:middle"></span> 25\u201375%</span>'
            + f'<span><span style="background:#0D47A1;display:inline-block;width:12px;height:2px;vertical-align:middle"></span> Medi\xe1n</span>'
            # BE-4 (Z7 29. 10.): jen zobrazen\u00ed \u2014 \u010d\u00e1rka v \u010de\u0161tin\u011b, hodnota beze zm\u011bny.
            + f'<span style="margin-left:6px"><b>Medi\xe1n: {_cislo_cz_raw_be4(_med_avg)}\u00a0mmol/L</b> &nbsp;|\u00a0 IQR: {_cislo_cz_raw_be4(_p25_avg)}\u2013{_cislo_cz_raw_be4(_p75_avg)}</span>'
            + f'</div>'
            + f'</div>'
        )
    elif _agp_malo_dni:
        # B21.4: < 10 dní s daty ⇒ AGP se nekreslí (a report řekne proč).
        _doc_agp_mini_html = _agp_malo_dni_html
    else:
        _doc_agp_mini_html = (
            '<div style="font-size:11px;color:#888;padding:6px 8px;background:#f5f5f5;border-radius:4px;margin:6px 0">'
            '&#9888; AGP data nejsou dostupná pro toto období.'
            '</div>'
        )

    # M209: TIR day-by-day bar for doctor summary
    _daily_tir_list = data.cgm.daily_tir or []
    if _daily_tir_list:
        _tir_sq = ""
        _has_incomplete = False
        for _d in _daily_tir_list[-14:]:
            _dt_str = (_d.get("date") or "")[:10]
            _dd_label = _dt_str[8:10] + "." + _dt_str[5:7] if len(_dt_str) >= 10 else _dt_str
            _tp = _d.get("tir_percent", 0)
            _lc = _d.get("low_coverage", False)
            if _lc:
                _sq_col = "#9E9E9E"
                _has_incomplete = True
            elif not _tir_is_standard:
                # ⭐ O-1.6 (CL-NEW-03): TIR ve vlastním rozmezí ⇒ bez hodnocení proti 70 %
                _sq_col = NEUTRALNI_RAMECEK_D73
            elif _tp >= TIR_CIL_PCT_D72:
                _sq_col = "#388E3C"
            else:
                # ⭐ D7-2 (S5-25): pod 70 % žlutě (dřív 50–70 oranžově, < 50 červeně).
                _sq_col = TIR_NESPLNUJE_BARVA_D72
            _tir_sq += (
                # R2-11 (Z9 30. 10.): tooltip jen zobrazení — čárka v češtině.
                f'<div style="display:flex;flex-direction:column;align-items:center;gap:1px" title="{_dd_label}: TIR {_cislo_cz_raw_be4(_tp)}%">'
                f'<div style="width:26px;height:26px;background:{_sq_col};border-radius:3px;flex-shrink:0"></div>'
                f'<div style="font-size:7px;color:#555;white-space:nowrap;margin-top:2px">{_dd_label}</div>'
                f'</div>'
            )
        _tir_legend_items = (
            (f'<span><span style="display:inline-block;width:8px;height:8px;background:#388E3C;border-radius:1px;vertical-align:middle"></span> &#8805;{TIR_CIL_PCT_D72}%</span>'
             f' <span><span style="display:inline-block;width:8px;height:8px;background:{TIR_NESPLNUJE_BARVA_D72};border-radius:1px;vertical-align:middle"></span> &lt;{TIR_CIL_PCT_D72}%</span>'
             if _tir_is_standard else
             # ⭐ O-1.6: vlastní cíl ⇒ jedna položka bez „≥ 70 % / < 70 %" (klíč report.o1.tir_vlastni_bez_normy)
             f'<span><span style="display:inline-block;width:8px;height:8px;background:{NEUTRALNI_RAMECEK_D73};border-radius:1px;vertical-align:middle"></span> TIR ve vlastním rozmezí (bez normy)</span>')
            + (f' <span><span style="display:inline-block;width:8px;height:8px;background:#9E9E9E;border-radius:1px;vertical-align:middle"></span> * neúplná data (&lt;70% senzoru)</span>' if _has_incomplete else '')
        )
        _doc_tir_days_html = (
            f'<div style="margin:8px 0 4px">'
            f'<div style="font-size:10px;font-weight:700;color:#1A237E;margin-bottom:4px">TIR den po dni</div>'
            f'<div style="display:flex;gap:3px;align-items:flex-start;padding:6px 8px;background:#f8f9ff;border-radius:6px;flex-wrap:wrap">'
            + _tir_sq
            + f'</div>'
            + f'<div style="display:flex;gap:10px;font-size:8px;color:#666;margin-top:4px;flex-wrap:wrap">'
            + _tir_legend_items
            + f'</div>'
            + f'</div>'
        )
    else:
        _doc_tir_days_html = (
            '<div style="font-size:11px;color:#888;padding:4px 0;margin:6px 0">'
            '&#9888; Denní TIR data nejsou dostupná.'
            '</div>'
        )

    # M224: Simplified 7×6 heatmap for doctor summary (pre-built, no JS needed)
    _BLOCKS_224 = [
        ("Noc\n22-02", [22, 23, 0, 1]),
        ("Ráno\n02-06", [2, 3, 4, 5]),
        ("Ráno\n06-10", [6, 7, 8, 9]),
        ("Dop.\n10-14", [10, 11, 12, 13]),
        ("Odp.\n14-18", [14, 15, 16, 17]),
        ("Več.\n18-22", [18, 19, 20, 21]),
    ]
    _DAY_LABELS_224 = _wd_short

    def _block_tbr_tar_224(weekday: int, hours: list) -> tuple:
        """M227/M237: Return (tbr_pct, tar_pct, total_cnt) per weekday+block from hm_grid.
        tbr_pct = % readings below 3.9 mmol/L (TBR).
        tar_pct = % readings above tir_high (TAR) — patient-specific threshold via _hm_tir_high.
        Uses hypo_count and tar_count fields in hm_grid (tar_count computed at _hm_tir_high).
        Falls back gracefully if tar_count missing (older data).
        """
        total_cnt = 0
        hypo_sum = 0
        tar_sum = 0
        for cell in hm_grid:
            if cell["weekday"] == weekday and cell["hour"] in hours:
                c = cell.get("count", 0)
                if c > 0:
                    total_cnt += c
                    hypo_sum += cell.get("hypo_count", 0)
                    tar_sum += cell.get("tar_count", 0)
        if total_cnt == 0:
            return (None, None, 0)
        tbr_pct = round(hypo_sum / total_cnt * 100, 1)
        tar_pct = round(tar_sum / total_cnt * 100, 1)
        return (tbr_pct, tar_pct, total_cnt)

    def _cell_color_tbr_224(tbr_pct, tar_pct, total_cnt):
        """M227/M237: Color cells by TBR+TAR — dual-risk heatmap.
        Priority: TBR (hypo risk) > TAR (hyper risk) > in-target.
        TBR% directly reflects hypo risk as seen in semafory.
        TAR threshold: _hm_tir_high (patient-specific, stored in hm_data by _calc_heatmap).
        """
        if tbr_pct is None or total_cnt < 3:
            return "#E0E0E0"   # gray = insufficient data
        # ⭐ D6-1 b (5. 10. 2026, S5-03): červená = podíl pod 3,9 v buňce ≥ cíl
        # z JEDINÉ tabulky (SEMAFOR_PRAHY_B207 přes procento_pod_prahem_cervene_b207;
        # 4 %, od 65 let 1 %) — věk stejně jako semafory. ⛔ Oranžový mezistupeň.
        # 🪤 Dřív natvrdo „> 5 %" červeně a „2–5 %" oranžově ⇒ 70letý s 1,5 %
        # zeleně, dospělý s 4,5 % oranžově, a pod tím „Konzistentní se semafory".
        if procento_pod_prahem_cervene_b207("pod_3_9", tbr_pct, senior=_tbr1_senior):
            return "#EF5350"   # red = pod 3,9 ≥ cíl (tabulka B20.7)
        # ⭐ D7-3 (T-02): žlutá = nad 10,0 ≥ 25 % podle SEMAFOR_PRAHY_B207
        # (L4-01) — jen když buňka zná mezinárodní podíl (mez heatmapy = 10,0).
        # Dřív natvrdo ≥ 10 % nad cílem pacienta (práh bez zdroje).
        if heatmapa_rizika_zluta_d73(tar_pct, _hm_tir_high):
            return "#FFD54F"   # yellow = nad 10,0 ≥ cíl z tabulky B20.7
        return "#66BB6A"       # green = pod 3,9 i nad 10,0 pod cílem tabulky

    # Build 7×6 grid HTML (M227: TBR%-based coloring)
    _hm224_cell_size = "28px"
    _hm224_header = (
        '<table style="border-collapse:separate;border-spacing:2px;font-size:10px;margin:6px 0">'
        '<thead><tr><th style="width:28px;text-align:right;padding-right:4px;font-size:9px;color:#666"></th>'
        + "".join(
            f'<th style="text-align:center;font-size:9px;color:#555;width:{_hm224_cell_size};vertical-align:bottom">'
            + label.replace("\n", "<br>") + "</th>"
            for label, _ in _BLOCKS_224
        )
        + "</tr></thead><tbody>"
    )
    _hm224_body = ""
    for wd in range(7):
        _hm224_body += f'<tr><td style="text-align:right;padding-right:4px;font-size:10px;font-weight:600;color:#333;vertical-align:middle">{_DAY_LABELS_224[wd]}</td>'
        for _, hours in _BLOCKS_224:
            tbr_p, tar_p, cnt = _block_tbr_tar_224(wd, hours)
            bg = _cell_color_tbr_224(tbr_p, tar_p, cnt)
            if tbr_p is not None and cnt >= 3:
                # M237: TAR threshold shown in tooltip (patient-specific)
                title_txt = f"TBR: {_cislo_cz_d73(tbr_p)}% (<3,9) | TAR: {_cislo_cz_d73(tar_p)}% (>{_cislo_cz_d73(_hm_tir_high)}) | {cnt} měř."
            else:
                title_txt = f"Málo dat ({cnt} měř.)"
            _hm224_body += (
                f'<td style="width:{_hm224_cell_size};height:{_hm224_cell_size};'
                f'background:{bg};border-radius:3px;cursor:default" title="{title_txt}"></td>'
            )
        _hm224_body += "</tr>"
    # M237: Legend with patient-specific TAR threshold label
    # ⭐ D6-1 b (5. 10. 2026, S5-03): legenda červené z téže funkce jako barva
    # buňky („Pod 3,9 ≥ 4 %", od 65 let „≥ 1 % (od 65 let)"); oranžová pryč.
    from routers.export_report import SEMAFOR_PRAHY_B207 as _sp_b207_d61
    # ⭐ D7-3 (T-02): žlutá jen když buňky znají podíl nad mezinárodní 10,0
    # (mez heatmapy = 10,0); legenda z tabulky B20.7 (dřív „TAR > mez (≥ 10 %)").
    _hm_zluta_mozna_d73 = abs(_hm_tir_high - STD_TIR_HIGH) < 0.05
    _hm_legenda_zluta_d73 = (
        f'TAR nad {_cislo_cz_d73(STD_TIR_HIGH)} &#8805;&#160;'
        f'{_fmt_cil_d21(float(_sp_b207_d61["nad_10_0"]))} %')
    _hm_cil39_d61 = _fmt_cil_d21(cil_pod_3_9_d21(senior=_tbr1_senior))
    _hm_legenda_cervena_d61 = (
        f'Pod 3,9 &#8805;&#160;{_hm_cil39_d61} %'
        + (' (od 65 let)' if _tbr1_senior else ''))
    _hm_poznamka_prah_d61 = (
        'Práh červené = cíl času pod 3,9 z tabulky semaforu ('
        f'{_fmt_cil_d21(float(_sp_b207_d61["pod_3_9"]))}'
        ' %, od 65 let '
        f'{_fmt_cil_d21(float(_sp_b207_d61["pod_3_9_65"]))}'
        ' %).')
    _hm224_legend = (
        '<div style="display:flex;gap:10px;flex-wrap:wrap;font-size:10px;color:#555;margin-top:4px">'
        f'<span><span style="display:inline-block;width:12px;height:12px;background:#EF5350;border-radius:2px;vertical-align:middle;margin-right:3px"></span>{_hm_legenda_cervena_d61}</span>'
        '<span><span style="display:inline-block;width:12px;height:12px;background:#66BB6A;border-radius:2px;vertical-align:middle;margin-right:3px"></span>V cíli</span>'
        + (f'<span><span style="display:inline-block;width:12px;height:12px;background:#FFD54F;border-radius:2px;vertical-align:middle;margin-right:3px"></span>{_hm_legenda_zluta_d73}</span>'
           if _hm_zluta_mozna_d73 else '')
        + '<span><span style="display:inline-block;width:12px;height:12px;background:#E0E0E0;border-radius:2px;vertical-align:middle;margin-right:3px"></span>Málo dat</span>'
        '</div>'
    )
    # M237: Updated title + footnote — dual-risk heatmap (TBR + TAR)
    # ⭐ D7-3 (T-02): u mezinárodní meze práh žluté z tabulky semaforů + citace;
    # u vlastní meze pacienta žlutá není a poznámka říká proč.
    _hm_footnote_237 = (
        f'TBR = % pod 3,9 mmol/L | TAR = % nad {_cislo_cz_d73(_hm_tir_high)} mmol/L (cíl pacienta). '
        + ('Priorita barev: TBR (hypo) > TAR (hyper) > V cíli. ' if _hm_zluta_mozna_d73 else '')
        # ⭐ D6-1 b: „Konzistentni se semafory." → práh červené z tabulky semaforů.
        + _hm_poznamka_prah_d61
        + (' Práh žluté = cíl času nad '
           f'{_cislo_cz_d73(STD_TIR_HIGH)} z tabulky semaforu '
           f'({_fmt_cil_d21(float(_sp_b207_d61["nad_10_0"]))} %)' + cit("L4-01") + '.'
           if _hm_zluta_mozna_d73 else
           ' Žlutá (čas nad mezinárodním prahem) se nekreslí: buňky znají jen podíl nad cílem pacienta.')
    )
    _doc_heatmap_html = (
        '<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:4px">'
        'Heatmapa glykemického rizika — TBR + TAR (tydenny vzorec)</div>'
        + _hm224_header + _hm224_body + '</tbody></table>'
        + _hm224_legend
        + f'<div style="font-size:9px;color:#aaa;margin-top:3px">{_hm_footnote_237}</div>'
    ) if hm_grid else ""

    # M228: TAR risk section HTML pre-built (avoids nested f-string backslash issues in template)
    if _trb:
        _tar_cards = ""
        for _tb in _trb:
            _tb_risk = _tb.get("risk", "low")
            _tb_icon, _tb_bg, _tb_col = _trb_risk_cfg.get(_tb_risk, ("\u26aa", "#f5f5f5", "#666"))
            _tb_name = _tb.get("label", "")
            _tb_hours = _tb.get("hours", "")
            _tb_tar1 = _blk_tar_std(_tb)  # B18.1: > 10,0 mezinárodně
            _tb_tar2 = _tb.get("tar2_pct", 0)
            _tb_ep = _tb.get("tar_episode_count", 0)
            _tb_th = _tb.get("tir_high", 10.0)
            # ⛔ Nehodnotitelný blok: „—", ne „0,0 %" (oprava 2026-08-27).
            _tb_nd = _tb_risk == "nodata"
            _tb_n = _tb.get("n", 0)
            _tb_v1 = '&#8212;' if (_tb_nd or _tb_tar1 is None) else f'{_cislo_cz_d73(_tb_tar1)}%'
            _tb_v1_sub = (f'jen {_tb_n} CGM čtení' if _tb_nd
                          else f'TAR1 (&gt;{_cislo_cz_d73(STD_TIR_HIGH)} mmol/L)')
            _tb_v2 = '&#8212;' if _tb_nd else f'{_cislo_cz_d73(_tb_tar2)}%'
            _tb_v2_sub = 'nehodnoceno' if _tb_nd else 'TAR2 (&gt;13,9 mmol/L)'
            _tb_ep_v = '&#8212;' if _tb_nd else f'{_tb_ep}\xd7'
            _tar_cards += (
                f'<div style="flex:1;min-width:140px;padding:14px 16px;background:{_tb_bg};border-radius:10px;'
                f'border-left:4px solid {_tb_col};border-top:1px solid {_tb_col}22">'
                f'<div style="font-size:14px;font-weight:700;color:{_tb_col}">{_tb_icon} {_tb_name}</div>'
                f'<div style="font-size:11px;color:#666;margin-bottom:8px">{_tb_hours}</div>'
                f'<div style="font-size:20px;font-weight:800;color:{_tb_col}">{_tb_v1}</div>'
                f'<div style="font-size:10px;color:#888">{_tb_v1_sub}</div>'
                # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #12): TAR2 bylo červeně VŽDY (i 0,0 %)
                # ⇒ neutrální; barva karty dál podle semaforu B20.7 (`_tb_col`).
                f'<div style="font-size:13px;font-weight:700;color:#37474F;margin-top:2px">{_tb_v2}</div>'
                f'<div style="font-size:10px;color:#888">{_tb_v2_sub}</div>'
                f'<div style="font-size:13px;font-weight:700;color:#333;margin-top:6px">{_tb_ep_v}</div>'
                f'<div style="font-size:10px;color:#888">hyper epizod</div>'
                f'</div>'
            )
        _tar_rec_parts = ""
        for _tb in _trb:
            _rec = _trb_rec_text(_tb)  # ⭐ B20.7: táž tabulka prahů jako semafor
            if _rec:
                _tar_rec_parts += (
                    f'<div style="margin-bottom:6px">'
                    f'<span style="font-size:11px;font-weight:700;color:#555">'
                    f'{_tb.get("label","")} ({_tb.get("hours","")})</span>'
                    + _rec + '</div>'
                )
        _tar_se = (
            f'<div class="se">TAR1 = čas nad {_cislo_cz_d73(STD_TIR_HIGH)} mmol/L. TAR2 = čas nad 13,9 mmol/L. '
            # ⭐ B20.7: jedna tabulka prahů, bez mezistupně „Stredni".
            + _b207_legenda_hyper +
            # ⭐ B20.5: epizody v blocích = mezinárodní (> 10,0 ≥ 15 min).
            f'Epizoda: CGM nad 10,0 mmol/L alespoň 15 min (mezinárodní definice).{cit("L4-03")}</div>'
        )
        _tar_risk_sec_html = (
            f'<div class="sec"><div class="st">Riziko hyperglykemie podle denní doby</div>'
            f'<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:8px">'
            + _tar_cards + _tar_se + '</div>'
            + ('<div style="margin-top:4px">' + _tar_rec_parts + '</div>' if _tar_rec_parts else '')
            + '</div>'
        )
    else:
        _tar_risk_sec_html = ""

    # M230: TAR episodes section (pre-built)
    # ⭐ B20.5 + B31.2 (3. 10. 2026, M-123 / M-153): DVĚ měřítka —
    # mezinárodní (> 10,0 / > 13,9 ≥ 15 min, hlavní, z ní počty) + doplněk
    # „nad cílem pacienta" (> horní mez ≥ 15 min, BEZ hodnocení; při horní
    # mezi 10,0 se nekreslí). Sloupec „Souvislost" = popis dat, ⛔ ne příčina.
    tar_episodes_cil = adv.get("tar_episodes_cil")
    _tar_cil_hranice = adv.get("tar_episodes_cil_hranice")
    _c_tar_ep = cit("L4-03")

    def _tar_ep_row(_te: dict, *, s_typem: bool) -> str:
        _te_peak = _te.get("peak", 0)
        _te_lev = _te.get("level", "TAR1")
        # ⭐ B20.2: noc 00:00–05:59, pozdní večer 22:00–23:59 zvlášť.
        _te_noc = ("Noc" if _te.get("nocturnal") else
                   "Pozdní večer" if _te.get("pozdni_vecer") else "Den")
        if s_typem:
            _te_lev_style = ("color:#C62828;font-weight:700" if _te_lev == "TAR2"
                             else "color:#E65100;font-weight:600")
            _typ = f'<td><span style="{_te_lev_style}">{_te_lev}</span> {_te_noc}</td>'
        else:
            _typ = f'<td>{_te_noc}</td>'
        return (
            f'<tr>'
            f'<td style="font-size:11px;white-space:nowrap">{_te.get("start_date_local","")}</td>'
            f'<td style="white-space:nowrap">{_te.get("start_local","")}</td>'
            # ⭐ V3-7 (V5-C): epizoda do konce dat ⇒ „≥ N min (konec mimo data)".
            f'<td>{hypo_duration_label(_te)}</td>'
            # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #13): peak oranžově bez zdroje ⇒ neutrálně.
            f'<td style="color:#37474F;font-weight:600">{_cislo_cz_d73(_te_peak)}</td>'
            + _typ + _tar_cause_cell(_te) +
            f'</tr>'
        )

    if tar_episodes or tar_episodes_cil:
        _tep_count = len(tar_episodes)
        _tep_noc = sum(1 for e in tar_episodes if e.get("nocturnal"))
        _tep_l2 = sum(1 for e in tar_episodes if e.get("level") == "TAR2")
        _tep_weeks = max(data.period_days / 7.0, 1.0)
        _tep_rate = round(_tep_count / _tep_weeks, 1)
        # Nejčastější souvislost (popis dat, ne příčina)
        _tep_cfreq: dict = {}
        for _te in tar_episodes:
            _rk = _tar_cause_key(_te.get("root_cause", "Nezjistena"))
            _tep_cfreq[_rk] = _tep_cfreq.get(_rk, 0) + 1
        _tep_top_cause_key = max(_tep_cfreq, key=_tep_cfreq.get) if _tep_cfreq else "Nezjistena"
        _tep_top_cause_label = (_tar_cause_labels.get(_tep_top_cause_key, _tep_top_cause_key)
                                if _tep_cfreq else "&#8212;")
        _tep_top_cause_color = (_tar_cause_colors.get(_tep_top_cause_key, "#888")
                                if _tep_cfreq else "#888")
        # Summary box
        # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #14): počty „epizod celkem" (#E65100) a
        # „TAR2" (#C62828) hodnotily bez zdroje ⇒ rámeček #607D8B, číslo #37474F.
        _tep_summary = (
            f'<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px">'
            f'<div style="flex:1;min-width:100px;padding:12px;background:#fff;border-radius:8px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08);border-top:3px solid {NEUTRALNI_RAMECEK_D73}">'
            f'<div style="font-size:24px;font-weight:800;color:#37474F">{_tep_count}</div>'
            f'<div style="font-size:10px;color:#666">epizod celkem</div></div>'
            f'<div style="flex:1;min-width:100px;padding:12px;background:#fff;border-radius:8px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08);border-top:3px solid #1565C0">'
            f'<div style="font-size:24px;font-weight:800;color:#1565C0">{_tep_noc}</div>'
            f'<div style="font-size:10px;color:#666">nočních</div></div>'
            f'<div style="flex:1;min-width:100px;padding:12px;background:#fff;border-radius:8px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08);border-top:3px solid {NEUTRALNI_RAMECEK_D73}">'
            f'<div style="font-size:24px;font-weight:800;color:#37474F">{_tep_l2}</div>'
            f'<div style="font-size:10px;color:#666">TAR2 (>{_cislo_cz_d73(TAR2_PRAH_D73)})</div></div>'  # D8-9
            f'<div style="flex:1;min-width:120px;padding:12px;background:#fff;border-radius:8px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08);border-top:3px solid {_tep_top_cause_color};display:flex;flex-direction:column;justify-content:center">'
            f'<div style="font-size:14px;font-weight:800;color:{_tep_top_cause_color};line-height:1.2;word-break:keep-all">{_tep_top_cause_label}</div>'
            f'<div style="font-size:10px;color:#666;margin-top:2px">nejčastější souvislost</div></div>'
            f'<div style="flex:1;min-width:100px;padding:12px;background:#fff;border-radius:8px;text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.08);border-top:3px solid #888">'
            f'<div style="font-size:24px;font-weight:800;color:#555">{_cislo_cz_d73(_tep_rate)}</div>'
            f'<div style="font-size:10px;color:#666">epizod/týden</div></div>'
            f'</div>'
        )
        # Table rows — max 20
        if tar_episodes:
            _tep_table = (
                f'<table><thead><tr>'
                f'<th>Datum</th><th>Čas</th><th>Délka</th>'
                f'<th>Peak (mmol/L)</th><th>Typ</th><th>Souvislost (popis dat, ne příčina)</th>'
                f'</tr></thead><tbody>'
                # ⭐ R-1.7 (N-10): posledních 20 + „Zobrazeno 20 z N".
                + "".join(_tar_ep_row(_te, s_typem=True) for _te in nejnovejsi_r17(tar_episodes, 20))
                + '</tbody></table>'
                + oriznuto_r17(20, len(tar_episodes)))
        else:
            _tep_table = ('<p style="font-size:11px;color:#555">Mezinárodně: žádná epizoda '
                          'nad 10,0 mmol/L alespoň 15 min.</p>')
        # ⭐ B20.5: doplněk „nad cílem pacienta" — bez hodnocení, bez úrovně.
        _tep_cil_html = ""
        if tar_episodes_cil is not None and _tar_cil_hranice is not None:
            _tep_cil_rows = "".join(_tar_ep_row(_te, s_typem=False)  # ⭐ R-1.7 (N-10)
                                    for _te in nejnovejsi_r17(tar_episodes_cil, 20))
            _tep_cil_html = (
                f'<div style="margin-top:12px;padding:8px 12px;background:#F5F5F5;border:1px solid #e0e0e0;border-radius:6px">'
                f'<div style="font-weight:700;color:#444;font-size:12px">Doplněk: nad cílem pacienta '
                f'(&gt;{_cislo_cz_d73(float(_tar_cil_hranice))} mmol/L alespoň 15 min) &#8212; bez hodnocení</div>'
                f'<div style="font-size:10px;color:#666;margin:2px 0 6px">'
                f'Epizod nad cílem pacienta: {len(tar_episodes_cil)}. Hodnotí se jen mezinárodní epizody nahoře; '
                f'tahle sada jen ukazuje, kdy byla glykemie nad osobním cílem.</div>'
                + ((f'<table><thead><tr><th>Datum</th><th>Čas</th><th>Délka</th>'
                    f'<th>Peak (mmol/L)</th><th>Část dne</th><th>Souvislost (popis dat, ne příčina)</th>'
                    f'</tr></thead><tbody>' + _tep_cil_rows + '</tbody></table>'
                    + oriznuto_r17(20, len(tar_episodes_cil)))  # ⭐ R-1.7 (N-10)
                   if tar_episodes_cil else '')
                + '</div>'
            )
        _tep_legend = (
            '<div style="display:flex;gap:10px;flex-wrap:wrap;font-size:10px;color:#555;margin-top:6px">'
            + "".join(
                f'<span><span style="display:inline-block;width:10px;height:10px;background:{c};border-radius:2px;vertical-align:middle;margin-right:2px"></span>{_tar_cause_labels.get(k,k)}</span>'
                for k, c in _tar_cause_colors.items()
            ) + '</div>'
        )
        _tar_episodes_sec_html = (
            f'<div class="sec"><div class="st">Hyperglykemické epizody</div>'
            f'<div class="se">Epizoda podle mezinárodní definice: CGM nad 10,0 mmol/L alespoň 15 min '
            f'(TAR1), TAR2 = uvnitř alespoň 15 min nad 13,9 mmol/L; konec = 15 min na/pod hranici.{_c_tar_ep}'
            f' Souvislost = co se v datech stalo před epizodou (jídlo do 4 h, dávka, hypo do 3 h) &#8212; popis, ne příčina.</div>'
            + _tep_summary
            + _tep_table
            + _tep_cil_html
            + _tep_legend
            # PRESENTATION FIX 2026-07 (item 6) → ⭐ B20.5: definice souvislostí.
            + ('<div style="margin-top:8px;padding:8px 12px;background:#FAFAFA;border:1px solid #eee;'
               'border-radius:6px;font-size:10px;color:#555;line-height:1.65">'
               '<div style="font-weight:700;color:#444;margin-bottom:4px">Vysvětlení souvislosti</div>'
               '<b>Bez zapsané dávky</b> &#8212; k jídlu do 4 h před epizodou není zapsána dávka rychlého inzulinu (&#177;90 min). &nbsp;&bull;&nbsp; '
               '<b>Dávka po jídle</b> &#8212; první dávka zapsaná víc než 15 min po jídle. &nbsp;&bull;&nbsp; '
               '<b>Menší dávka na 10 g</b> &#8212; dávka přepočtená na 10 g sacharidů byla menší než 0,8 &#215; medián téhož jídla (jen jídla se sacharidy, aspoň 3). &nbsp;&bull;&nbsp; '
               '<b>Nízký IOB při jídle</b> &#8212; aktivní inzulin při jídle pod 0,5 U a epizoda začala 30&#8211;120 min po jídle. &nbsp;&bull;&nbsp; '
               '<b>Pozdní vzestup (pizza)</b> &#8212; epizoda začala víc než 2 h po jídle s pizza příznakem. &nbsp;&bull;&nbsp; '
               '<b>Rychlý vzestup po jídle</b> &#8212; CGM stoupla o víc než 3,0 mmol/L za 30 min po jídle. &nbsp;&bull;&nbsp; '
               '<b>Po jídle</b> &#8212; jídlo do 4 h před epizodou, jiná souvislost nezjištěna. &nbsp;&bull;&nbsp; '
               '<b>Po hypu</b> &#8212; hypo epizoda skončila do 3 h před začátkem. &nbsp;&bull;&nbsp; '
               '<b>Stres (Garmin)</b> &#8212; průměrný stres z Garminu v hodině před epizodou nad 60. &nbsp;&bull;&nbsp; '
               '<b>Ranní vzestup</b> &#8212; začátek 04&#8211;08 h a v období zjištěn ranní vzestup. &nbsp;&bull;&nbsp; '
               '<b>Bez zjištěné souvislosti</b> &#8212; v datech není jídlo ani jiná souvislost (často chybí záznam jídla).'
               '</div>')
            + f'<p style="font-size:10px;color:#777;margin-top:6px;padding:6px 10px;background:#FFF8E1;border-left:3px solid #F9A825;border-radius:0 4px 4px 0">'
            f'&#9888; Souvislosti jsou popis dat (co epizodě předcházelo), ne určení příčiny. Konzultujte s lékařem.</p>'
            # ⭐ D8-5 (6. 10. 2026, S5-46, rozhodnutí 8): box M271 „Dalsi mozne
            # priciny hyperglykemie mimo dosah automaticke detekce: viroza…,
            # menstruacni cyklus, leky…, stres" smazán (obecný výklad bez zdroje).
            # M235/M251: TAR root cause note for low/critical meal data quality
            + (f'<div style="margin-top:6px;padding:8px 12px;background:#E3F2FD;border-left:3px solid #1565C0;'
               f'border-radius:0 6px 6px 0;font-size:11px;color:#0D47A1">'
               f'&#8505; Epizody bez zjištěné souvislosti mohou souviset s chybějícími záznamy jídel '
               # ⭐ D8-5 (S5-23): věta „Zlepseni logovani na >80% dni…" pryč.
               f'({_dq_meals_pct:.0f}% dní se záznamem).</div>'
               if _meal_quality_level in ("critical", "low") else "")
            + '</div>'
        )
    else:
        _tar_episodes_sec_html = ""

    # AUDIT-FIX 2026-06 v2 (kap. 2.5): TBR/hypo jako PRVNI klinicke sdeleni.
    # Pacient s TIR 88,5 % ale TBR 10,3 % (2,5x nad cilem) — report drive
    # oteviral TIR a uchlacholil lekare. Banner se zobrazi jen pri TBR nad
    # cilem (>4 %) nebo pri vyskytu L2 hypoglykemie (<3,0); u dobre
    # kompenzovanych pacientu se nic nemeni.
    # ⭐ D1-2 (3. 10. 2026, rozhodnutí majitele): banner ZŮSTÁVÁ spouštěn
    # každou UDÁLOSTÍ pod 3,0 (B20.8, ≥ 15 min) — událost úrovně 2 je klinicky
    # významná; barvy PROCENT jsou zvlášť podle `SEMAFOR_PRAHY_B207`.
    # ⭐ D2-1 (3. 10. 2026): `tbr1 >= cíl` z tabulky B20.7 (dřív `> 4.0`).
    _tbr_alert = _tbr1_nad_cilem or hypo_level2 > 0
    _tbr_first_banner_html = ""
    _doc_tbr_strip_html = ""
    # Status pro TBR kartu v Executive Summary KPI gridu (predpocitano kvuli
    # kompatibilite f-stringu — viz pozn. "Python 3.11 compat" vyse)
    # ⭐ D2-1: cíl z tabulky B20.7 (65+ ⇒ 1 %), dřív natvrdo `< 4`.
    _tbr1_exec_status = "&#10007; Nad cílem" if _tbr1_nad_cilem else "&#10003; Splňuje cíl"
    if not _tbr1_nad_cilem and _kpi_thin:
        # ⛔ „TBR pod cílem" z 5 % pokrytí není zjištění — hypoglykémie se
        # nedají vyloučit v čase, kdy senzor neměřil.
        _tbr1_exec_status = _kpi_thin_badge
    _tbr1_exec_color = _tbr1_kpi_col_doc
    # ⭐ D6-1 a (5. 10. 2026, S5-02 / S5-88): věta o TIR v banneru hodnotí jen
    # MEZINÁRODNÍ TIR (`_tir_eval`, 3,9–10,0; cíl 70 % platí jen pro něj —
    # rozhodnutí 18. 9. o dvou měřítkách). 🪤 Dřív: „TIR X % je nad cilem"
    # VŽDY, i při TIR pod cílem (TIR 62 % + TBR 5 % ⇒ nepravda). Ruční
    # „(ADA/ATTD)" → cit("L4-01"), značka MIMO český fragment katalogu.
    # `_tir_eval is None` (vlastní cíl bez mezinárodního TIR) ⇒ jen věta
    # o přednosti času pod cílem (DK11: neznalost ≠ hodnocení).
    # Pásmo z konstant STD_TIR_* (jako `build_tir_scale_note`), MIMO fragment katalogu.
    _std_pasmo_d61 = _carka_d89(f'{STD_TIR_LOW:.1f}&#8211;{STD_TIR_HIGH:.1f}')  # D8-9
    if _tir_eval is None:
        _tbr_banner_tir_veta = 'Čas pod cílem má přednost před TIR'
    elif _tir_eval >= 70:
        _tbr_banner_tir_veta = (
            f'TIR {_cislo_cz_d73(_tir_eval)}% ({_std_pasmo_d61}) '
            'splňuje cíl &#8805;&#160;70 %, ale při zvýšeném čase pod 3,9 nevypovídá '
            'o bezpečnosti &#8212; čas pod cílem má přednost před TIR')
    else:
        _tbr_banner_tir_veta = (
            f'TIR {_cislo_cz_d73(_tir_eval)}% ({_std_pasmo_d61}), '
            'cíl &#8805;&#160;70 %. Čas pod cílem má přednost před TIR')
    if _tbr_alert:
        _tbr_first_banner_html = (
            f'<div style="background:#FFEBEE;border:2px solid #C62828;border-radius:10px;'
            f'padding:14px 18px;margin-bottom:16px">'
            f'<div style="font-size:14px;font-weight:800;color:#B71C1C;margin-bottom:6px">'
            f'&#128308; Hypoglykemie — primární nález tohoto reportu</div>'
            f'<div style="display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:#333;line-height:1.7">'
            f'<span><b>TBR {_cislo_cz_d73(tbr1)}%</b> času &lt;3,9 mmol/L ({_cil39_zav})</span>'  # ⭐ D2-1
            f'<span>&lt;{_cislo_cz_d73(HYPO_L2_POD_D83)} mmol/L: <b>{_cislo_cz_d73(data.cgm.tbr2_percent)}%</b> (cíl &lt;1%)</span>'
            # ⭐ D1-2 (B20.8): počítají se UDÁLOSTI pod 3,0 (≥ 15 min), ne epizody.
            f'<span>Události pod 3,0 (&#8805;&#160;15 min): <b>{hypo_level2}&times;</b> (celkem {hypo_count} hypo, {_hypo_rate_txt})</span>'
            f'<span>Noční TBR: <b>{_cislo_cz_d73(night_tbr1)}%</b> vs. denní: <b>{_cislo_cz_d73(day_tbr1)}%</b></span>'
            f'<span>LBGI: <b>{_cislo_cz_d73(lbgi, 2)}</b></span>'  # ⭐ B19.4: bez kategorie
            f'</div>'
            f'<div style="font-size:10px;color:#B71C1C;margin-top:6px">'
            f'&#8505; {_tbr_banner_tir_veta}' + cit("L4-01") + '.</div>'  # ⭐ D6-1 a
            f'</div>'
        )
        _doc_tbr_strip_html = (
            f'<div style="background:#FFEBEE;border-left:4px solid #C62828;border-radius:0 6px 6px 0;'
            f'padding:7px 12px;margin:0 0 10px;font-size:11px;color:#B71C1C;font-weight:600">'
            f'&#128308; Primární nález: TBR {_cislo_cz_d73(tbr1)}% ({_cil39_zav}) | události pod 3,0 (&#8805;&#160;15 min): {hypo_level2}&times; | '
            f'noční TBR {_cislo_cz_d73(night_tbr1)}% / denní {_cislo_cz_d73(day_tbr1)}% | LBGI {_cislo_cz_d73(lbgi, 2)}'
            f'</div>'
        )

    # Complete doctor summary HTML (pre-built to avoid nested f-string issues)
    # ⭐ D8-2 (6. 10. 2026, S5-87): cíle TAR v lékařském souhrnu z tabulky B20.7.
    from routers.export_report import SEMAFOR_PRAHY_B207 as _sp_d82
    _tar1_cil_d82 = f'{_sp_d82["nad_10_0"]:g}'
    _tar2_cil_d82 = f'{_sp_d82["nad_13_9"]:g}'
    _doc_summary_html = (
        '<div id="doctor-summary" style="display:none;background:#fff;border:3px solid #1A237E;margin:0 0 16px">'
        # Print button (hidden in print via CSS)
        '<div style="padding:8px 28px;background:#1A237E;display:flex;justify-content:space-between;align-items:center" class="doc-noprint">'
        '<span style="color:rgba(255,255,255,.7);font-size:11px">&#127973; Lékařský souhrn — 2 strany A4 | Pro tisk: Ctrl+P</span>'
        '<button onclick="printDocSummary()" style="background:rgba(255,255,255,.2);color:#fff;border:1px solid rgba(255,255,255,.4);border-radius:4px;padding:4px 12px;font-size:11px;cursor:pointer">&#128424;&#65039; Tisknout lékařský souhrn</button>'
        '</div>'
        # ===== PAGE 1 =====
        f'<div style="padding:20px 28px;border-bottom:3px dashed #90CAF9">'
        # Header
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:14px;padding-bottom:10px;border-bottom:2px solid #1A237E">'
        f'<div>'
        f'<div style="font-size:17px;font-weight:800;color:#1A237E">&#127973; Lékařský souhrn — GlucoBite</div>'
        f'<div style="font-size:14px;color:#333;margin-top:3px;font-weight:600">{_esc(data.patient_name)}</div>'
        + (f'<div style="font-size:11px;color:#555;margin-top:1px">{_up_anthro_str}</div>' if _up_anthro_str else '')
        + f'<div style="font-size:11px;color:#666;margin-top:2px">Období: {pfrom_disp} \u2013 {pto_disp} &nbsp;({data.period_days} dní)</div>'
        f'<div style="font-size:10px;color:#888;margin-top:1px">Vygenerováno: {now_str} &nbsp;&#8505; Data do půlnoci {pto_disp}</div>'
        f'</div>'
        f'<div style="text-align:right">'
        f'<div style="display:inline-block;background:{overall_color};color:#1A237E;padding:4px 12px;border-radius:14px;font-size:12px;font-weight:700;margin-bottom:6px">{overall_rating}</div><br>'
        f'<div style="font-size:10px;color:#666;margin-top:2px">Zdroje: {_doc_src}</div>'
        f'<div style="font-size:10px;color:#888;margin-top:3px">Pokrytí dat: {_doc_dq_html}</div>'
        f'</div>'
        f'</div>'
        # AUDIT-FIX 2026-06 v2 (kap. 2.5): TBR/hypo strip jako prvni sdeleni strany 1
        + _doc_tbr_strip_html
        # KPI
        + f'<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:4px">Klíčové metriky</div>'
        + _doc_kpi_row
        # TIR bar
        + f'<div style="font-size:10px;color:#666;margin-bottom:2px;font-weight:600">TIR vizualizace</div>'
        + _doc_tir_bar
        # M209: AGP miniature + TIR day-by-day
        + _doc_agp_mini_html
        + _doc_tir_days_html
        # Key findings
        + f'<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:6px">Klíčová zjištění</div>'
        + f'<div style="border:1px solid #e8eaf6;border-radius:6px;padding:10px 14px;margin-bottom:12px">'
        + exec_insights_html
        + f'</div>'
        # M242: Rescue card — compact (S lecbou / Bez lecby) with title + context
        + (
            # ⭐ D2-3 (3. 10. 2026, K-D1-3): neutrálně, ⛔ 🟢/🔴, ⛔ zelená / červená.
            # ⭐ D6-3 (5. 10. 2026, S5-98): „Vliv lecby na dobu zotaveni" → popis.
            f'<div style="font-size:11px;font-weight:700;color:#37474F;margin-bottom:4px">&#9889; Doba zotavení se zapsanou léčbou a bez ní</div>'
            f'<div style="display:flex;gap:10px;margin-bottom:4px;border:1px solid #CFD8DC;border-radius:6px;overflow:hidden;font-size:11px">'
            f'<div style="flex:1;padding:8px 10px;background:#FAFAFA;text-align:center">'
            f'<div style="font-weight:700;color:#455A64">S léčbou</div>'
            f'<div style="font-size:20px;font-weight:800;color:#37474F">{_rescue_with_min:.0f} min</div>'
            f'</div>'
            f'<div style="flex:1;padding:8px 10px;background:#FAFAFA;text-align:center">'
            f'<div style="font-weight:700;color:#455A64">Bez léčby</div>'
            f'<div style="font-size:20px;font-weight:800;color:#37474F">{_rescue_without_min:.0f} min</div>'
            f'</div>'
            f'</div>'
            f'<div style="font-size:9px;color:#555;margin-bottom:12px">'
            # ⭐ P4 / V5-9 (M233): ⛔ gramová rada; popis rozdílu ≠ důkaz účinku.
            f'Zaznamenaná léčba: {_rescue_paired}/{hypo_count} příhod. '
            f'Popis dat, ne důkaz účinku; postup léčby probrat s lékařem.</div>'
            if _rescue_paired >= 1 and _rescue_with_min is not None and _rescue_without_min is not None
            else (
                # ⭐ R21 (audit 2026-09-23, V3-B): skutečný počet léčeb, ⛔ ne natvrdo
                # „0/N" — když léčby jsou, ale chybí skupina BEZ léčby, řekne se,
                # že srovnání nejde (ne že se neléčilo).
                (f'<div style="padding:6px 10px;background:#F5F5F5;border-left:3px solid #90A4AE;border-radius:0 5px 5px 0;font-size:10px;color:#546E7A;margin-bottom:12px">'
                 f'&#129657; Léčba hypo: {_rescue_paired}/{hypo_count} příhod zaznamenáno. '
                 f'Srovnání doby zotavení s léčbou a bez léčby nelze &#8212; chybí srovnávací skupina '
                 f'(příhody bez zaznamenané léčby nebo s meritelnym zotavením).</div>'
                 if _rescue_paired > 0 else
                 # ⭐ D3-4 (4. 10. 2026, K-D2-4): neutrálně jako vedlejší box
                 # (⛔ žlutá #FFF8E1 / #F9A825 / #F57F17) a výzva jako D2-3
                 # (⛔ „system pak zobrazi analyzu efektivity").
                 f'<div style="padding:6px 10px;background:#F5F5F5;border-left:3px solid #90A4AE;border-radius:0 5px 5px 0;font-size:10px;color:#546E7A;margin-bottom:12px">'
                 f'&#129657; Léčba hypo: 0/{hypo_count} příhod zaznamenáno. '
                 # ⭐ R-1.7 (N-4): „Pouzivejte tlacitko …" → co chybí.
                 f'Chybí data: bez zapsané léčby nelze popsat dobu zotavení s léčbou a bez léčby.</div>')
                if hypo_count > 0 else ''
            )
        )
        # Semafory — hypo
        + f'<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:6px">Hypo riziko per časový blok</div>'
        + (f'<div style="display:flex;gap:8px;margin-bottom:12px">' + _doc_hrb_html + f'</div>'
           if _doc_hrb_html else
           f'<div style="font-size:11px;color:#888;margin-bottom:12px">Nedostatek dat pro semafory.</div>')
        # M228: Semafory — TAR (hyperglykemie)
        + f'<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:6px">Hyper riziko per časový blok</div>'
        + (f'<div style="display:flex;gap:8px;margin-bottom:4px">' + _doc_trb_html + f'</div>'
           if _doc_trb_html else
           f'<div style="font-size:11px;color:#888;margin-bottom:4px">Nedostatek dat pro TAR semafory.</div>')
        # ⭐ D8-2 (6. 10. 2026, S5-87): ruční „ATTD 2019" → cit("L4-01", "L4-20");
        # čísla z SEMAFOR_PRAHY_B207 a TAR2_PRAH_D73 MIMO český fragment.
        + f'<div style="font-size:9px;color:#888;margin-bottom:10px">TAR1 (&gt;{_cislo_cz_d73(STD_TIR_HIGH)} mmol/L): cíl &lt;{_tar1_cil_d82}% &nbsp;|&nbsp; TAR2 (&gt;{_cislo_cz_d73(TAR2_PRAH_D73)} mmol/L): cíl &lt;{_tar2_cil_d82}%{cit("L4-01", "L4-20")}</div>'
        # M224: Simplified heatmap
        + (f'<div style="margin-bottom:12px">{_doc_heatmap_html}</div>' if _doc_heatmap_html else '')
        # Page 1 footer
        # ⭐ R-1.6 (6. 10. 2026, DO-12): „GlucoBite App v1.0 | Report v2.0"
        # (natvrdo, neodpovídalo appce ani serveru) → verze backendu z
        # `build_info.BACKEND_VERSION` (4 místa: 2 patičky souhrnu, patička
        # reportu, „Generovano"). `REPORT_VERSION` zůstává jen v klíči cache.
        + f'<div style="font-size:9px;color:#aaa;border-top:1px solid #eee;padding-top:5px;margin-top:6px">'
        + f'Strana 1/2 &nbsp;|&nbsp; GlucoBite (verze serveru {BACKEND_VERSION}) &nbsp;|&nbsp; {pfrom} \u2013 {pto}'
        + f'</div>'
        + f'</div>'
        # ===== PAGE 2 =====
        + f'<div style="padding:20px 28px">'
        # Hypo table
        + f'<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:8px">Hypoglykemické příhody ({hypo_count} celkem)</div>'
        + (
            f'<table style="width:100%;border-collapse:collapse;font-size:11px;margin-bottom:8px">'
            f'<thead><tr style="background:#E3F2FD">'
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">Datum</th>'
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">Čas</th>'
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">Délka</th>'
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">Nadir</th>'
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">L1/L2</th>'
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">Doba zotavení</th>'  # D2-3
            f'<th style="padding:6px 8px;text-align:left;font-size:10px;color:#1A237E">Souvislost (ne příčina)</th>'
            f'</tr></thead><tbody>'
            + _doc_hypo_rows
            + f'</tbody></table>'
            + oriznuto_r17(20, len(hypo_events))  # ⭐ R-1.7 (N-10)
            if hypo_events else
            # ⛔⭐ „0 hypoglykémií" vs. „hypoglykémie se neměřily" (2026-08-27).
            # Nula příhod je nejlepší možný výsledek — ale jen tehdy, když
            # senzor běžel. Při nízkém pokrytí je to výrok o mezerách v datech.
            # ⭐ O-1.3 (6. 10. 2026, 6🅱️ #8): zeleně (#4CAF50) ⇒ neutrální text.
            (f'<div style="color:{NEUTRALNI_TEXT_D73};font-size:12px;margin-bottom:8px">&#10003; Žádné hypoglykemické příhody v tomto období.</div>'
             if not _kpi_thin else
             f'<div style="color:#9E9E9E;font-size:12px;margin-bottom:8px">&#8212; Žádná hypoglykemie <b>nebyla zachycena</b>, '
             f'ale senzor měřit jen {_kpi_cov:.0f} % období &#8212; hypoglykemie <b>nelze vyloučit</b>.</div>')
        )
        # Summary row
        + (
            f'<div style="background:#f0f4ff;border-radius:6px;padding:8px 12px;font-size:11px;color:#333;margin-bottom:12px;border-left:3px solid #1565C0">'
            f'Celkem: <b>{hypo_count}</b> {sklonuj_r17(hypo_count, "příhoda", "příhody", "příhod")} &nbsp;|&nbsp; Noční: <b>{hypo_nocturnal}</b> &nbsp;|&nbsp; Pozdní večer: <b>{hypo_late_evening}</b> &nbsp;|&nbsp; Závažné L2: <b>{hypo_level2}</b> &nbsp;|&nbsp; Průměrná doba zotavení: <b>{_doc_avg_rec}</b>'  # D2-3
            + (f' &nbsp;|&nbsp; Frekvence: <b>{_hypo_rate_txt}</b>' if hypo_count > 0 else '')
            + f'</div>'
            if hypo_count > 0 else ''
        )
        # M247: Nedostatek dat disclaimer under hypo table in doctor summary
        + _m247_disclaimer_html
        # M248: MIDI edukacni box (rozsireny, nahrazuje M210)
        + '<div style="padding:10px 14px;background:#E3F2FD;border:1px solid #90CAF9;border-left:4px solid #1565C0;border-radius:0 6px 6px 0;font-size:10px;color:#0D47A1;margin-bottom:10px;line-height:1.6">'
        # \u2b50 B25.6 (3. 10. 2026, M-132): dv\u011b chybn\u00e9 v\u011bty pry\u010d \u2014 \u201eGlucoBite
        # nezaznamen\u00e1v\u00e1 gramy sacharid\u016f" (katalog j\u00eddla gramy na porci M\u00c1,
        # nepovinn\u011b \u2014 `Meal.carbs_grams`, kalkula\u010dka je bere p\u0159es ICR) a
        # \u201eMIDI ni\u017e\u0161\u00ed = lep\u0161\u00ed kompenzace" (MIDI je d\u00e1vka na porci; jak j\u00eddlo
        # dopadlo, ukazuje \u00fasp\u011b\u0161nost B22.1).
        + '&#8505; <b>Jídla:</b> Jídla mohou mít v katalogu gramy sacharidů na porci (nepovinné); '
        + 'kalkulačka je pak používá přes ICR. Základ je \u201eporce\u201c konkrétního jídla '
        + '(1 porce Kmotrovky, 2 kousky pizzy\u2026). Systém se učí reakci CGM na každé jídlo zvlášť '
        + '(viz Jídelní fingerprint v plném reportu). <b>MIDI</b> = dávka na porci jídla '
        + '(relativní, interní ukazatel GlucoBite). Neříká, jak jídlo dopadlo &#8212; to ukazuje úspěšnost jídel.'
        + '</div>'
        # Recommendations
        + f'<div style="font-size:12px;font-weight:700;color:#1A237E;margin-bottom:6px">Body k diskusi s lékařem</div>'  # ⭐ R-1.5 (DO-13)
        + f'<div style="background:#FFEBEE;border:1px solid #FFCDD2;border-radius:5px;padding:7px 12px;margin-bottom:8px;font-size:10px;color:#C62828">'
        # ⭐ D6-7 b (S5-48): věta o zdravotnickém prostředku pryč, zbytek zůstává.
        + f'<b>POUZE ORIENTAČNÍ SIGNÁLY</b> \u2014 nenahrazují klinicky úsudek. Všechny úpravy léčby konzultujte s endokrinologem.'
        + f'</div>'
        + _doc_rule_cards
        # M243: TAR doporuceni per blok
        + _doc_tar_rec_html
        # Disclaimer
        + f'<div style="margin-top:10px;padding:7px 10px;background:#f5f5f5;border-radius:5px;font-size:9px;color:#888;line-height:1.5">'
        + f'DISCLAIMER: Tento souhrn je podpůrný nástroj. Nenahrazuje lékařské vyšetření. Data: {_disc_sources_txt}.'
        + f'</div>'
        # Page 2 footer
        + f'<div style="font-size:9px;color:#aaa;border-top:1px solid #eee;padding-top:5px;margin-top:8px">'
        + f'Strana 2/2 &nbsp;|&nbsp; GlucoBite (verze serveru {BACKEND_VERSION}) &nbsp;|&nbsp; {pfrom} \u2013 {pto} &nbsp;|&nbsp; {now_str}'
        + f'</div>'
        + f'</div>'
        + f'</div>'
    )

    # ═══ ⭐ 2026-09-09: TEXTY O WEARABLES PODLE TOHO, CO PACIENT MÁ ═══════
    # Rozbor tří stavů (B-14..B-18): šablona měla 8× „Noste Garmin hodinky"
    # natvrdo — i pacientovi, který Garmin nikdy neměl. Bloky níž se skládají
    # z přehledu wearables (registr): ⚪ nepoužívá → tichá šedá věta nebo nic,
    # ⛔ má a neteče → rada z registru, ✅/málo dat → rada podle JEHO zařízení.
    # ⭐ D8-5 (6. 10. 2026, rozhodnutí 8): box „Pro lekare" pod nadpisem Wellness
    # (šablona níž) končí „(TIR, GMI, TBR)." — věty „Slouzi pro identifikaci
    # spatnych dni … Cil: sledovat trend" (hodnocení + pokyn) pryč.
    _wl_no_wear_days = sum(1 for _w in wellness if _w.get("has_wearable") is False)
    _wl_partial_all = bool(wellness) and _wl_no_wear_days == len(wellness)
    if _wl_partial_all:
        # Ani jeden den s daty z hodinek → skóre je jen z glykémie; ⛔ nepsat
        # „Body Battery z Garmin", když se nic takového nepočítalo.
        _wl_desc_html = (
            '<div class="se">Kompozitní denní skóre 0-100 bodů. <b>U tohoto pacienta se počítá jen z '
            'glykemie</b>: TIR (40b) &#8212; čas v cílovém rozmezí | Absence hypo (30b) &#8212; penalizace za '
            'čas pod 3,9; dostupných 70 bodů je přepočítáno na 100. Složky Body Battery (20b) a Nízký stres (10b) '
            'potřebují hodinky Garmin &#8212; '
            + ('<b>tato data pacient nesbírá</b> (hodinky nepoužívá), proto nejsou součástí jeho sestavy '
               '&#8212; 100 bodů = plný výsledek jen z glykemie.'
               if _wsrc and _wsrc_state.get("garmin") == "not_used"
               else '<b>data za toto období chybí</b> (hodinky má, ale nic nedorazilo), proto se '
                    '<b>vynechávají</b> (žádná náhradní hodnota).')
            # ⭐ D7-6 (S5-21): sloupce neutrálně, „Red Flag" → označené dny.
            # ⭐ D8-6 (S5-21): prahy definice z konstant + štítek „pravidlo GlucoBite".
            + f' Tmavší sloupce = označené dny (interní ukazatel: TIR &lt;{OZNACENY_DEN_TIR_PCT_D86}'
            f'% nebo výrazná hypo; {PRAVIDLO_GB_D8}).<br>'
            '<span style="color:#999;font-size:10px">Vahova schéma je heuristické &#8212; není klinicky validované. '
            'Slouží pro sledování osobního trendu, ne jako medicínský endpoint.</span></div>'
        )
    else:
        _wl_desc_html = (
            '<div class="se">Kompozitní denní skóre 0-100 bodů: TIR (40b) — čas v cílovém rozmezí | Absence hypo (30b) — '
            'penalizace za čas pod 3,9 | Body Battery (20b) — průměrná energetická rezerva z Garmin | Nízký stres (10b). '
            # ⭐ D8-6 (S5-21): prahy definice z konstant + štítek „pravidlo GlucoBite".
            f'Tmavší sloupce = označené dny (interní ukazatel: TIR &lt;{OZNACENY_DEN_TIR_PCT_D86}'
            # ⭐ R-1.7 (DO-16): BB (škála 0–100) bez „%".
            f'% nebo BB &lt;{OZNACENY_DEN_BB_D86} nebo výrazná hypo; {PRAVIDLO_GB_D8}).<br>'
            '<span style="color:#999;font-size:10px">Vahova schéma (TIR 40b / hypo 30b / BB 20b / stres 10b) je heuristické — '
            'není klinicky validované. Slouží pro sledování osobního trendu, ne jako medicínský endpoint.</span>'
            + (f'<br><span style="color:#616161;font-size:10px">&#8505; {_wl_no_wear_days} z {len(wellness)} dní bylo bez dat '
               f'z hodinek (data za tyto dny chybí &#8212; hodinky sundané / mimo dosah) &#8212; v těchto dnech se skóre '
               f'počítá jen z TIR + hypo (70 b přepočítáno na 100), žádná náhradní hodnota se nedosazuje. '
               f'Skóre těchto dnů je tedy z jiné sestavy než ostatní dny a nelze je s nimi přímo srovnávat.</span>'
               if _wl_no_wear_days else '')
            + '</div>'
        )

    # „Nedostatek dat pro unikátní analýzy" (bez CGM stresu i bez denního skóre)
    # ⭐ 2026-09-09: nadpis zůstává + ⚪ „nesbírá" / ⛔ „data chybí" (registr).
    _uniq_absent = _absent_section(
        f'Doplňková analýza {EB}', ("garmin",),
        what="stres &times; glykemie a Body Battery z hodinek Garmin",
        extra_html=_ir_html)
    if _uniq_absent:
        _uniq_nodata_html = _uniq_absent
    else:
        # ⭐ R-1.7 (N-4): výchozí věty bez pokynu („noste …") — jen co chybí.
        _uniq_hint = _wear_reconnect_hint("garmin") or "Chybí data z hodinek Garmin."
        _uniq_nodata_html = (
            f'<div class="sec"><div class="st">Doplňková analýza {EB}</div>'
            '<div style="padding:20px;text-align:center;background:#f8f9fc;border-radius:8px;border:1px dashed #90CAF9">'
            '<div style="font-size:32px;margin-bottom:6px">&#128560;</div>'
            '<div style="font-weight:600;color:#1A237E;margin-bottom:6px">Nedostatek dat pro unikátní analýzy</div>'
            '<div style="font-size:12px;color:#666;line-height:1.8;text-align:left">'
            f'{_uniq_hint}<br>'
            'Analýzy se zapnou automaticky po nahrání prvních dat.<br><br>'
            '<b>Co bude zobrazeno:</b><br>'
            '&#128560; <b>Stres x Glykemie</b> — souvislost (r) Garmin stress score vs CGM<br>'
            # ⭐ R-1.5 (DO-14): druhé skóre = „Denni skore zateze (Garmin)" —
            # jiné než GlucoBite Wellness Score na str. 1 (5 složek).
            '&#127919; <b>Denní skóre zátěže (Garmin)</b> — kompozitní denní skóre 0-100 (TIR + hypo absence + Body Battery + stres), interní ukazatel<br>'
            '&#128300; <b>Inzulin ve dnech s nižším Wellness skóre</b> &#8212; průzkumná souvislost, ne příčina<br><br>'
            '<b>Zdroj dat:</b> Garmin Connect IQ widget (stres, Body Battery)'
            '</div></div>'
            f'{_ir_html}</div>'
        )

    # Spánek × ranní glykémie — blok „Nedostatek dat spanku"
    _sleep_src_e = _dsu.get("sleep") or {}
    _sleep_src_lbl = _sleep_src_e.get("source_label") or "náramek / telefon"
    # ⭐ 2026-09-09: zdroje spánku = z registru priorit (⛔ ne seznam tady).
    from services import wearable_source_priority as _wsp_h
    _sleep_absent = _absent_section(
        f'&#128564; Spánek x Ranní glykem. {EB}',
        tuple(_wsp_h.default_priority("sleep_duration")),
        what="délka spánku")
    if _sleep_absent:
        _sleep_nodata_html = _sleep_absent
    else:
        # Rada podle JEHO zařízení (⛔ ne vždy „Garmin + Health Connect").
        if _has_wear("garmin"):
            # ⭐ R-1.7 (N-4): výchozí věty bez pokynu — jen co chybí.
            _sleep_hint = _wear_reconnect_hint("garmin") or "Chybí data o spánku z hodinek Garmin."
        elif _has_wear("oura"):
            _sleep_hint = _wear_reconnect_hint("oura") or "Chybí data o spánku z prstenu Oura."
        else:
            _sleep_hint = _wear_reconnect_hint("health_connect") or "Chybí data o spánku z Health Connect."
        _sleep_nodata_html = (
            f'<div class="sec"><div class="st">&#128564; Spánek x Ranní glykem. {EB}</div>'
            # ⭐ D1-3 (3. 10. 2026, N3-B25-11): popis dat, ⛔ kauzální tvrzení
            # „spánková deprivace … způsobuje inzulinovou rezistenci" a ⛔
            # chybná citace „Spiegel … Sleep 2005"; ⭐ D2-4: věta o literatuře
            # nese `cit("L4-42")` (J Appl Physiol 2005) přímo v `_D13_SPANEK_POPIS`.
            # ⭐ R-1.6 (6. 10. 2026, N-6): věta o LibreView / Dexcom Clarity pryč
            # (neověřené tvrzení o cizích produktech nepatří do lékařské zprávy).
            f'<div class="se">{_D13_SPANEK_POPIS}</div>'
            f'{_sleep_phases_html}'
            '<div style="padding:20px;text-align:center;background:#f8f9fc;border-radius:8px;border:1px dashed #90CAF9">'
            '<div style="font-size:28px;margin-bottom:6px">&#128564;</div>'
            + (f'<div style="padding:8px 12px;background:#fff3e0;border-left:4px solid #ff9800;border-radius:4px;margin-bottom:10px;text-align:left;font-size:12px;color:#e65100">'
               f'&#9203; <b>{_dq_sleep_nights} nocí s daty</b> (potřeba &ge;5 pro analýzu). {_sleep_hint}</div>'
               if 0 < _dq_sleep_nights < 5 else '')
            + '<div style="font-weight:600;color:#1A237E;margin-bottom:6px">Nedostatek dat spánku</div>'
            '<div style="font-size:12px;color:#666;line-height:1.6">'
            f'Aktuálně: {_dq_sleep_nights} nocí s daty (potřeba &#8805;5). Zdroj: {_sleep_src_lbl}.<br>'
            f'{_sleep_hint}<br><br>'
            '<strong>Co bude zobrazeno:</strong><br>'
            '&bull; Scatter plot: délka spánku vs ranní glykem.<br>'
            '&bull; Souvislost (r) (korelační koeficient)<br>'
            '&bull; Popis souvislosti délky spánku a ranní glykemie (ne příčina)'  # ⭐ D1-3
            '</div></div></div>'
        )

    # Body Battery × hypo — nedostupná větev
    # ⭐ 2026-09-09 (zadání majitele): ⛔ sekce se NEMAŽE (včera „vůbec
    # nekreslit" — nahrazeno). Nadpis zůstane + ⚪ „Tato data pacient nesbírá"
    # / ⛔ „Data za toto období chybí" + rada z registru.
    _bb_absent = _absent_section(
        f'&#128267; {BB_NADPIS_D76} {EB}', ("garmin",),
        what="Body Battery z hodinek Garmin")
    if _bb_absent:
        _bb_nodata_html = _bb_absent
    elif bb_hypo:
        _bb_gap_hint = (
            (" " + (_wear_reconnect_hint("garmin") or "Chybí data z hodinek Garmin."))  # ⭐ R-1.7 (N-4)
            if bb_hypo.get("data_gap", True) else ""
        )
        _bb_nodata_html = (
            f'<div class="sec"><div class="st">&#128267; {BB_NADPIS_D76} {EB}</div>'
            f'<p style="color:#999;font-size:12px">{bb_hypo.get("reason", "Nedostatek dat")}.{_bb_gap_hint}</p></div>'
        )
    else:
        _bb_nodata_html = (
            f'<div class="sec"><div class="st">&#128267; {BB_NADPIS_D76} {EB}</div>'
            '<div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">'
            '&#9888; <b>Žádné Body Battery data</b> v tomto období. '
            f'{_wear_reconnect_hint("garmin") or "Chybí data z hodinek Garmin."} '
            'Data se aktivují automaticky po první synchronizaci.</div></div>'
        )

    # Kroky — rady podle zdroje kroků, který pacient má
    _steps_absent = _absent_section(
        f'&#127939; Fyzická aktivita x Glykemie {EB}',
        tuple(_wsp_h.default_priority("steps")), what="kroky",
        # ⭐ D3-2: tatáž věta o literatuře s citací L4-27 jako v sekci s daty.
        # ⭐ D4-3: jedna konstanta pro všechny varianty bez analýzy.
        extra_html=_D43_POHYB_BEZ_ANALYZY_HTML)
    if _steps_absent:
        _steps_nodata_html = _steps_absent
        _steps_hint = ""
    else:
        _steps_hint = (
            # ⭐ R-1.7 (N-4): výchozí věty bez pokynu — jen co chybí.
            (_wear_reconnect_hint("garmin") or "Chybí data kroků z hodinek Garmin.") if _has_wear("garmin")
            else (_wear_reconnect_hint("health_connect") or "Chybí data kroků z Health Connect.")
        )
        _steps_nodata_html = (
            f'<div class="sec"><div class="st">&#127939; Fyzická aktivita x Glykemie {EB}</div>'
            '<div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">'
            f'&#9888; <b>Žádné data kroků</b> v tomto období ({_period_days_safe} dní). {_steps_hint} Potřeba &#8805;5 dní dat.</div>'
            + _D43_POHYB_BEZ_ANALYZY_HTML  # D3-2: věta s citací L4-27; D4-3: jedna konstanta
            + '</div>'
        )
    if act_avail:
        _adherence_steps_note = ""
    elif _steps_absent:
        _adherence_steps_note = ""  # ⚪/⛔ řeší sekce kroků; v adherenci se o krocích mlčí
    else:
        _adherence_steps_note = (
            '<div style="font-size:11px;color:#888;margin-top:8px;padding:8px 12px;background:#f8f9fc;border-radius:6px;border-left:3px solid #ccc">'
            f'&#127939; Fyzická aktivita: data kroků nejsou k dispozici. {_steps_hint}</div>'
        )
    # ═══ /2026-09-09 ═══════════════════════════════════════════════════════

    # ⭐⭐ B19.4 (2. 10. 2026, M-112): rizikové indexy BEZ KATEGORIÍ.
    # Dřív „Nizke / stredni / vysoke riziko", barvy a cíle (LBGI < 2,5,
    # HBGI < 4,5, ADRR < 20 / 40, MODD < 1 / 2, CONGA < 1,0 / 1,4 / 1,8) —
    # prahy LBGI / ADRR jsou ze SMBG (prstové glukometry), ne z CGM [L4-10,
    # L4-11], CONGA prahy bez zdroje. Nově jen hodnota + jedna věta, co index
    # měří + zdroj vzorce (CONGA bez citace — zdroj vzorce není v ZDROJE.md).
    # Nespočtená hodnota (sentinel 0,0 / None) ⇒ „—" a „nedostatek dat" (DK11).
    # J-index report neukazuje (runbook ho jmenuje — není co měnit).
    def _idx_val(v, spocteno: bool, unit: str = "") -> str:
        if not spocteno or v is None:
            return "&#8212; <span style=\"color:#888\">nedostatek dat</span>"
        return f"{_cislo_cz_d73(v, 2)}{unit}"
    _lbgi_ok = adv.get("lbgi") is not None
    _hbgi_ok = adv.get("hbgi") is not None
    _adrr_ok = bool(adrr) and (_adrr_n_days or 0) > 0
    _indexy_rows_html = (
        f'<tr><td><b>MODD</b></td><td>{_idx_val(modd, bool(modd), " mmol/L")}</td>'
        f'<td>Průměrný rozdíl glykemie ve stejný čas dne mezi po sobě jdoucími dny; vyšší = větší rozdíly mezi dny.{_c_modd}</td></tr>'
        f'<tr><td><b>LBGI</b></td><td>{_idx_val(lbgi, _lbgi_ok)}</td>'
        f'<td>Index rizika nízkých hodnot; vyšší = víc nízkých hodnot.{_c_lbgi}</td></tr>'
        f'<tr><td><b>HBGI</b></td><td>{_idx_val(hbgi, _hbgi_ok)}</td>'
        f'<td>Index rizika vysokých hodnot; vyšší = víc vysokých hodnot.{_c_lbgi}</td></tr>'
        f'<tr><td><b>ADRR</b></td><td>{_idx_val(adrr, _adrr_ok)}</td>'
        f'<td>Průměrný denní rozsah rizika (nejvyšší riziko nízké + vysoké hodnoty za den); vyšší = větší denní výkyvy.{_c_adrr}'
        + (f' Spočteno z {_adrr_n_days} dní (dny s &gt;=3 čteními).' if _adrr_ok else '')
        + (" &#9888; Méně než 14 dní dat &#8212; ADRR je validované pro >=14 dní, hodnotu berte orientačně."
           if _adrr_ok and _adrr_n_days < 14 else "")
        + '</td></tr>'
        f'<tr><td><b>CONGA(1h)</b></td><td>{_idx_val(conga_1, conga_1 is not None, " mmol/L")}</td>'
        f'<td>Směrodatná odchylka změn glykemie za 1 h; vyšší = větší kolísání v tomto horizontu.</td></tr>'
        f'<tr><td><b>CONGA(2h)</b></td><td>{_idx_val(conga_2, conga_2 is not None, " mmol/L")}</td>'
        f'<td>Směrodatná odchylka změn glykemie za 2 h; vyšší = větší kolísání v tomto horizontu.</td></tr>'
        f'<tr><td><b>CONGA(4h)</b></td><td>{_idx_val(conga_4, conga_4 is not None, " mmol/L")}</td>'
        f'<td>Směrodatná odchylka změn glykemie za 4 h; vyšší = větší kolísání v tomto horizontu.</td></tr>'
    )
    html_doc = f"""<!DOCTYPE html><html lang="cs"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GlucoBite Report — Executive Summary</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}html{{scroll-behavior:smooth}}body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#f5f5f5;color:#333;font-size:14px}}.pg{{max-width:900px;margin:0 auto;background:#fff;overflow-x:auto}}
.hd{{background:linear-gradient(135deg,#1A237E,#1565C0);color:#fff;padding:24px 32px;display:flex;justify-content:space-between;align-items:center}}.hd h1{{font-size:28px;font-weight:700}}.hd .sub{{opacity:.8;font-size:13px}}.hd .rt{{text-align:right}}.hd .pt{{font-size:18px;font-weight:600}}.hd .pr{{opacity:.8;font-size:12px;margin-top:4px}}
.sec{{padding:24px 32px;border-bottom:1px solid #eee}}.st{{font-size:16px;font-weight:600;color:#1A237E;margin-bottom:16px;padding-bottom:8px;border-bottom:2px solid #E3F2FD}}
.mg{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:20px}}.mc{{border-left:4px solid #1565C0;background:#f8f9fa;padding:12px 16px;border-radius:0 8px 8px 0;transition:box-shadow .15s ease}}.mc:hover{{box-shadow:0 2px 8px rgba(0,0,0,.08)}}.mc.green{{border-left-color:#2E7D32}}.mc.orange{{border-left-color:#F57F17}}.mc.red{{border-left-color:#C62828}}.mc.yellow{{border-left-color:#F9A825}}.mc.neutral{{border-left-color:#607D8B}}.mc.blue{{border-left-color:#1565C0}}.mc.purple{{border-left-color:#6A1B9A}}.ml{{font-size:11px;color:#666;text-transform:uppercase;letter-spacing:.5px}}.mv{{font-size:32px;font-weight:700;line-height:1.1;margin:4px 0}}.mc.green .mv{{color:#2E7D32}}.mc.orange .mv{{color:#F57F17}}.mc.red .mv{{color:#C62828}}.mc.yellow .mv{{color:#F9A825}}.mc.neutral .mv{{color:#455A64}}.mc.blue .mv{{color:#1565C0}}.mc.purple .mv{{color:#6A1B9A}}.mi{{font-size:12px;font-weight:600}}.mc.green .mi{{color:#2E7D32}}.mc.red .mi{{color:#C62828}}.mc.yellow .mi{{color:#F9A825}}.ms{{font-size:11px;color:#999;margin-top:2px}}
.tb{{height:48px;display:flex;border-radius:6px;overflow:hidden;box-shadow:0 2px 4px rgba(0,0,0,.1)}}.ts{{display:flex;align-items:center;justify-content:center;color:#fff;font-size:12px;font-weight:600;min-width:0}}.tl{{display:flex;justify-content:space-between;margin-top:8px;font-size:11px;color:#666}}.td{{display:flex;align-items:center;gap:4px}}.dot{{width:10px;height:10px;border-radius:50%}}
table{{width:100%;border-collapse:collapse;font-size:13px}}th{{background:#E3F2FD;color:#1A237E;padding:8px 12px;text-align:left;font-weight:600;font-size:12px}}td{{padding:8px 12px;border-bottom:1px solid #f0f0f0}}tr:hover td{{background:#fafafa}}.hl td{{background:#FFF3E0;color:#E65100}}.tgtmiss td{{background:#FFF8E1;color:#37474F}}.tgtmiss td:first-child{{border-left:3px solid {TIR_NESPLNUJE_BARVA_D72}}}.dr.tgtmiss td{{background:#FFFDE7;border-left:3px solid {TIR_NESPLNUJE_BARVA_D72};color:#555}}.desc{{font-size:11px;color:#999;font-style:italic;padding:2px 12px 8px;background:#fafafa;border-bottom:1px solid #f0f0f0}}
.cc{{position:relative;height:220px;margin:12px 0}}.ac{{position:relative;height:280px;margin:12px 0}}
.dn{{background:#E3F2FD;border:1px solid #1565C0;border-radius:8px;padding:16px;margin-top:16px}}.dn h3{{color:#1565C0;font-size:13px;margin-bottom:10px}}.note{{padding:4px 0;font-size:13px}}.note.good{{color:#2E7D32}}.note.bad{{color:#C62828}}.note.dq{{color:#BF360C}}.note.tirmiss{{color:{TIR_NESPLNUJE_BARVA_D72}}}
.warn{{background:#FFF3E0;border-left:4px solid #FF9800;padding:8px 12px;margin:6px 0;font-size:12px;color:#E65100;border-radius:0 4px 4px 0}}
.disc{{background:#f5f5f5;padding:16px 32px;font-size:11px;color:#999;border-top:1px solid #eee;line-height:1.6}}.ft{{background:#1A237E;color:rgba(255,255,255,.6);padding:12px 32px;font-size:11px;display:flex;justify-content:space-between}}
.dg{{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-top:12px}}.dc{{border:1px solid #e8eaf6;border-radius:6px;overflow:hidden;background:#fff;transition:box-shadow .15s ease}}.dc:hover{{box-shadow:0 2px 8px rgba(0,0,0,.1)}}.dc.hypo{{border-color:#FFCDD2}}.dc.shypo{{border-color:#EF9A9A;border-width:2px}}.dc.lowcov{{border-color:#BDBDBD;border-width:2px}}.dch{{padding:4px 6px;background:#E3F2FD;font-size:10px;font-weight:600;color:#1A237E;display:flex;justify-content:space-between}}.dch.rf{{background:#FFEBEE;color:#C62828}}.dcw{{height:160px;position:relative}}.dcf{{padding:3px 6px;font-size:9px;color:#666;border-top:1px solid #f0f0f0;display:flex;justify-content:space-between}}.dtb{{height:4px;background:#eee;border-radius:2px;overflow:hidden}}.dtf{{height:100%;border-radius:2px}}
.mn{{font-size:10px;color:#777;margin-top:5px;padding-top:5px;border-top:1px dashed rgba(0,0,0,.1);line-height:1.5}}.se{{font-size:12px;color:#555;background:#f8f9fc;border-left:3px solid #90CAF9;padding:10px 14px;margin:8px 0 16px;border-radius:0 6px 6px 0;line-height:1.6}}.dr td{{font-size:11px;color:#555;padding:3px 12px 10px 24px;background:#f8f9fc;border-bottom:1px solid #e8eaf6;line-height:1.6}}.dr.w td{{background:#FFF8E1;border-left:3px solid #FF9800;color:#7B4700}}
.section-alt:nth-child(even){{background:#FAFAFA}}.section-alt:nth-child(odd){{background:#fff}}
.unique-badge{{display:inline-block;background:linear-gradient(135deg,#1A237E,#1565C0);color:#fff;font-size:9px;font-weight:700;padding:2px 8px;border-radius:10px;margin-left:8px;vertical-align:middle;letter-spacing:.5px}}
.badge{{display:inline-block;padding:2px 8px;border-radius:12px;font-size:10px;font-weight:600;vertical-align:middle;margin-left:6px}}
.badge-exploratory{{background:#fff8e1;color:#f57f17;border:1px solid #ffe082}}
.badge-experimental{{background:#fce4ec;color:#c62828;border:1px solid #ef9a9a}}
.badge-unique{{background:#e8eaf6;color:#283593;border:1px solid #9fa8da}}
.print-btn{{position:fixed;bottom:24px;right:24px;background:#1565C0;color:#fff;border:none;border-radius:50px;padding:12px 24px;font-size:14px;font-weight:600;cursor:pointer;box-shadow:0 4px 12px rgba(0,0,0,.2);z-index:1000;display:flex;align-items:center;gap:8px}}.print-btn:hover{{background:#0D47A1}}.print-hdr{{display:none}}
#doctor-summary{{display:none}}
.doc-sum-btn{{background:#1A237E;color:#fff;border:none;border-radius:6px;padding:10px 20px;font-size:13px;font-weight:600;cursor:pointer;display:inline-flex;align-items:center;gap:8px;transition:background .15s}}.doc-sum-btn:hover{{background:#283593}}.doc-sum-btn.active{{background:#555}}.doc-noprint{{}}
@media print{{*{{-webkit-print-color-adjust:exact !important;print-color-adjust:exact !important}}body{{background:#fff !important;font-size:10pt}}.pg{{max-width:100%;box-shadow:none;margin:0;overflow:visible}}img.gb-graf-tisk{{page-break-inside:avoid;break-inside:avoid;max-height:340px !important;object-fit:contain;object-position:left center}}div:has(>img.gb-graf-tisk){{height:auto !important;max-height:none !important}}.sec{{page-break-inside:auto;break-inside:auto}}.st{{page-break-after:avoid;break-after:avoid}}.sec-flow{{page-break-inside:auto !important;break-inside:auto !important}}canvas{{page-break-inside:avoid;break-inside:avoid;max-height:220px !important}}table{{page-break-inside:auto;break-inside:auto}}.hd{{padding:12px 24px}}.dg{{grid-template-columns:repeat(5,1fr);page-break-inside:avoid}}.dc{{page-break-inside:avoid;break-inside:avoid}}.cc{{height:160px}}.ac{{height:200px}}.print-btn{{display:none !important}}.doc-sum-btn{{display:none !important}}.doc-noprint{{display:none !important}}.expiry-banner{{display:none !important}}.st{{font-size:13pt}}.mc .mv{{font-size:14pt}}.print-hdr{{display:none !important}}body.doctor-print-mode .pg>*:not(#doctor-summary){{display:none!important}}body.doctor-print-mode .expiry-banner{{display:none!important}}body.doctor-print-mode .print-hdr{{display:none!important}}body.doctor-print-mode #doctor-summary{{display:block!important;border:none!important;margin:0!important}}body.doctor-print-mode #doctor-summary .doc-noprint{{display:none!important}}body:not(.doctor-print-mode) #doctor-summary{{display:none!important}}
/* PRINT-SAFETY 2026-07: keep logical blocks intact across A4 page breaks (print-only, no screen impact) */
.mc,.tb,.tl,.dn,.se,.warn,.mn{{page-break-inside:avoid;break-inside:avoid}}
.cc,.ac,.dcw{{page-break-inside:avoid;break-inside:avoid}}
.mg{{page-break-inside:avoid;break-inside:avoid}}
tr,thead,.dch,.dcf{{page-break-inside:avoid;break-inside:avoid}}
thead{{display:table-header-group}}
.st{{page-break-after:avoid;break-after:avoid}}
h1,h2,h3{{page-break-after:avoid;break-after:avoid}}
/* PRESENTATION FIX 2026-07 (item 7): fit 24h x 7d heatmap to A4 width on print (no horizontal scrollbar on paper) */
#heatmapSec div[style*="overflow-x"]{{overflow-x:visible !important;overflow:visible !important}}
#heatmapSec table{{width:100% !important;table-layout:fixed !important;border-collapse:collapse !important}}
#heatmapSec th,#heatmapSec td{{width:auto !important;height:auto !important;padding:1px !important;font-size:6px !important;line-height:1.05 !important;border:0.5px solid #fff !important;overflow:hidden}}
#heatmapSec td{{border-radius:0 !important}}
</style></head><body><div class="pg">
<div class="print-hdr">GlucoBite Report | {_esc(data.patient_name)} | {pfrom_disp} &#8211; {pto_disp}</div>
<div class="hd"><div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:16px;width:100%"><div><div style="font-size:28px;font-weight:800;letter-spacing:-1px;color:#fff">GlucoBite</div><div style="font-size:13px;opacity:.8;margin-top:2px">CGM &amp; Inzulinový report — {data.period_days} dní</div><div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px">{sources_html}</div></div><div style="text-align:right"><div style="font-size:20px;font-weight:700;color:#fff">{_esc(data.patient_name)}{f" · {_up_age_str}" if _up_age_str else ""}</div>{f'<div style="font-size:12px;opacity:.85;margin-top:2px;color:#fff">{_up_anthro_str}</div>' if _up_anthro_str else ''}<div style="font-size:12px;opacity:.8;margin-top:2px">{pfrom_disp} &#8211; {pto_disp}<br>Vygenerováno: {now_str}</div><div style="font-size:10px;opacity:.65;margin-top:2px">&#8505; Data do půlnoci {pto_disp}. Dnes ({today_disp}) není zahrnuto.</div><div style="margin-top:8px;display:inline-block;background:{overall_color};color:#1A237E;padding:6px 14px;border-radius:20px;font-size:13px;font-weight:700">{overall_rating}</div></div></div></div>
<div class="expiry-banner" style="background:#FFF3E0;border-bottom:2px solid #FF9800;padding:8px 32px;font-size:12px;color:#E65100;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px"><span>&#9200; <strong>Report vyprší:</strong> {expires_str} <span style="color:#888;margin-left:8px">(zbývá: {remaining_str})</span></span><span>&#128424;&#65039; Pro trvalé uložení: <strong>tlačítko Tisknout / Uložit PDF vpravo dole</strong></span></div>
{_data_gate_html}
<div class="sec sec-flow" style="background:linear-gradient(180deg,#f8f9ff,#fff);border-bottom:3px solid #1565C0">
<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px"><div class="st" style="margin-bottom:0;border-bottom:none;padding-bottom:0">&#128203; Executive Summary</div><div style="font-size:10px;color:#90CAF9;font-weight:700;letter-spacing:1px;text-transform:uppercase">1-stránkový přehled pro lékaře</div></div>
{_tbr_first_banner_html}
<div style="display:grid;grid-template-columns:repeat(7,1fr);gap:10px;margin-bottom:20px">
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid {_tbr1_exec_color}"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">TBR</div><div style="font-size:32px;font-weight:800;color:{_tbr1_exec_color};line-height:1.2;margin:4px 0">{_fmt_tbr1_1f}%</div><div style="font-size:10px;font-weight:600;color:{_tbr1_exec_color}">{_tbr1_exec_status}</div><div style="font-size:9px;color:#aaa;margin-top:2px">{_cil39_velke}{_c_cile}</div></div>
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid {_tir_kpi_color}"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">TIR</div><div style="font-size:32px;font-weight:800;color:{_tir_kpi_color};line-height:1.2;margin:4px 0">{_fmt_tir_1f}%</div><div style="font-size:10px;font-weight:600;color:{_tir_kpi_color}">{tir_status}</div><div style="font-size:9px;color:#aaa;margin-top:2px">{_tir_range_lbl}</div></div>
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid {_titr_color}"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">TITR</div><div style="font-size:32px;font-weight:800;color:{_titr_color};line-height:1.2;margin:4px 0">{_fmt_titr_val_1f}%</div><div style="font-size:10px;font-weight:600;color:{_titr_color}">{titr_status}</div><div style="font-size:9px;color:#aaa;margin-top:2px">{_carka_d89('3.9&#8211;7.8')} &middot; bez uznávaného cíle{_c_titr}</div></div>
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid {_gmi_kpi_color}"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">GMI</div><div style="font-size:32px;font-weight:800;color:{_gmi_kpi_color};line-height:1.2;margin:4px 0">{_gmi_val_html}</div><div style="font-size:10px;font-weight:600;color:{_gmi_kpi_color}">{gmi_status}</div><div style="font-size:9px;color:#aaa;margin-top:2px">bez cíle{_c_gmi}</div></div>
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid {_cv_kpi_color}"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">CV</div><div style="font-size:32px;font-weight:800;color:{_cv_kpi_color};line-height:1.2;margin:4px 0">{_fmt_cv_val_1f}%</div><div style="font-size:10px;font-weight:600;color:{_cv_kpi_color}">{cv_status}</div><div style="font-size:9px;color:#aaa;margin-top:2px">Cíl: ≤ 36%{_c_cv}</div></div>
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid {gri_color}"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">GRI</div><div style="font-size:32px;font-weight:800;color:{gri_color};line-height:1.2;margin:4px 0">{_fmt_gri_val_0f}</div><div style="font-size:10px;font-weight:600;color:{gri_color}">{gri_label}{_c_gri_karta}</div><div style="font-size:9px;color:#aaa;margin-top:2px">Škála 0–100</div></div>
<div style="background:#fff;border-radius:10px;padding:14px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.06);border-top:4px solid #1565C0"><div style="font-size:10px;color:#666;text-transform:uppercase;letter-spacing:.5px">TDD</div><div style="font-size:32px;font-weight:800;color:#1565C0;line-height:1.2;margin:4px 0">{_fmt_data_insulin_avg_tdd_1f}U</div><div style="font-size:10px;font-weight:600;color:#666">R {_fmt_data_insulin_avg_rapid_daily_1f} + B {_fmt_data_insulin_avg_slow_daily_1f}</div><div style="font-size:9px;color:#aaa;margin-top:2px">{data.period_days} dní</div></div>
</div>
{_tir_std_note}
{_wellness_box_html}
{f'<div style="margin-top:8px;display:flex;gap:10px;align-items:center;padding:8px 12px;background:#f0f4ff;border-radius:8px;border-left:3px solid #1565C0"><span style="font-size:11px;color:#555;font-weight:600">TDD/kg:</span><span style="font-size:16px;font-weight:800;color:#333">{_up_tdd_kg_str}</span><span style="font-size:10px;color:#666">{_tdd_kg_ada_veta_d66}</span></div>' if _up_tdd_kg else ''}
{_prev_diff_html}
<div style="margin-bottom:16px"><div style="font-size:11px;color:#666;margin-bottom:6px;font-weight:600">Čas v rozmezích (rozdělení celku dle cílového rozmezí pacienta)</div><div style="height:28px;display:flex;border-radius:6px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.1)">{'<div style="flex:'+str(max(1,round(below_t)))+';background:#EF5350;display:flex;align-items:center;justify-content:center;color:#fff;font-size:10px;font-weight:600">'+f'{_fmt_below_0f}%</div>' if below_t>1 else ''}<div style="flex:{max(1,round(tir))};background:#388E3C;display:flex;align-items:center;justify-content:center;color:#fff;font-size:12px;font-weight:700">{_fmt_tir_0f}%</div>{'<div style="flex:'+str(max(1,round(tar1)))+';background:#FB8C00;display:flex;align-items:center;justify-content:center;color:#fff;font-size:10px;font-weight:600">'+f'{_fmt_tar1_0f}%</div>' if tar1>1 else ''}</div><div style="display:flex;gap:12px;font-size:9px;color:#666;margin-top:4px;flex-wrap:wrap"><span style="color:#EF5350">&#9632; {_bands_low_lbl} {_fmt_below_1f}%</span><span style="color:#388E3C">&#9632; V cíli {_cislo_cz_d73(_tir_low_html)}&#8211;{_cislo_cz_d73(_tir_high_html)} {_fmt_tir_1f}%</span><span style="color:#FB8C00">&#9632; {_bands_high_lbl} {_fmt_tar1_1f}%</span><span>= 100 %{_bands_hypo_note}</span></div></div>
<div style="background:#f8f9fa;border-radius:8px;padding:12px 16px;margin:12px 0;border-left:4px solid #6c757d"><div style="font-size:11px;font-weight:600;color:#6c757d;margin-bottom:8px;text-transform:uppercase;letter-spacing:.5px">Kvalita vstupních dat &#8212; přesnost analýz závisí na úplnosti dat</div><div style="display:flex;gap:8px;flex-wrap:wrap">{_dq_badges_html}</div>{_dq_warn}</div>
<div style="background:#fff;border-radius:8px;padding:14px 18px;border:1px solid #e8eaf6"><div style="font-size:13px;font-weight:700;color:#1A237E;margin-bottom:8px">&#128161; Klíčová zjištění</div>{exec_insights_html}</div>
<div style="margin-top:14px;padding-top:12px;border-top:1px solid #e8eaf6;text-align:center">
<button id="doc-toggle-btn" class="doc-sum-btn" onclick="toggleDocSummary()">&#127973; Zobrazit lékařský souhrn (2 strany A4)</button>
<div style="font-size:10px;color:#90CAF9;margin-top:5px">Kompaktní 2-stránkový přehled pro konzultaci s endokrinologem. Lze tisknout nebo uložit jako PDF.</div>
</div>
</div>
<div style="background:#f8f9fa;border-radius:6px;padding:8px 16px;margin:8px 32px 0;font-size:11px;color:#555;border:1px solid #e0e0e0">
<strong>Štítky sekcí:</strong> &nbsp;
<span class="badge badge-exploratory">&#9684; Exploratorní</span> — analytické funkce bez klinické validace &nbsp;|&nbsp;
<span class="badge badge-experimental">Experimentální</span> — beta funkce, interpretovat opatrne
</div>
{_dsu_table_html}
{_cgm_compare_html}
{_doc_summary_html}
<!-- AUDIT-FIX 2026-06 v2 (kap. 2.5): AGP presunut nahoru jako PRIMARNI vizual
     dle konsenzu [L4-16, L4-17] (median + IQR 25-75 + pasmo 5-95 percentil pres 24h).
     Lekarsky souhrn ma navic SVG AGP miniaturu (M209) pro tisk. -->
<div class="sec"><div class="st">AGP — Ambulantní profil{_agp_orientacni_html}</div><p style="font-size:12px;color:#666;margin-bottom:12px">Souhrn CGM za {data.period_days} dní složený na 24h osu. Plná čára = medián (50. percentil), tmavé pásmo = IQR (25.&#8211;75.), světlé pásmo = 5.&#8211;95. percentil. Primární vizuál dle konsenzu.{_c_agp}</p>{_agp_malo_dni_html if _agp_malo_dni else '<div class="ac"><canvas id="agp"></canvas></div>'}</div>
<div class="sec"><div class="st">Klíčové metriky</div><div class="mg">
<div class="mc {tir_cls}"><div class="ml">Čas v rozmezí (TIR)</div><div class="mv">{_fmt_tir_1f}%</div><div class="mi">{_tir_card_status}</div><div class="ms">{_tir_card_goal}</div><div class="mn">{_tir_card_note}{f'<div style="font-size:11px;font-weight:700;color:{tir_tc};margin-top:3px">{tir_ta} {_r12_tir_zaklad}</div>' if tir_ta else ''}</div></div>
<div class="mc {gmi_cls}"><div class="ml">GMI (odh. HbA1c)</div><div class="mv">{_gmi_val_html}</div><div class="mi">{_gmi_mmol_html}</div><div class="ms">{gmi_status}</div><div class="mn">{_gmi_veta_html}{f'<div style="font-size:11px;font-weight:700;color:{gmi_tc};margin-top:3px">{gmi_ta} vs předchozí kalendářní měsíc</div>' if gmi_ta else ''}</div></div>
<div class="mc {cv_cls}"><div class="ml">Variabilita (CV)</div><div class="mv">{_fmt_data_cgm_cv_percent_1f}%</div><div class="mi">{_cv_card_status}</div><div class="ms">Cíl: <= 36%{_c_cv}</div><div class="mn">CV = SD / průměr x 100 %. &le;36 % = stabilní, nad 36 % = vyšší kolísání. Poznámka konsenzu: &lt;{CV_POZNAMKA_PCT_D82}&#160;%{_c_cv_pozn_d82}.{f'<div style="font-size:11px;font-weight:700;color:{cv_tc};margin-top:3px">{cv_ta} vs předchozí kalendářní měsíc</div>' if cv_ta else ''}</div></div>
<div class="mc blue"><div class="ml">Průměrná glykem.</div><div class="mv">{_fmt_data_cgm_avg_glucose_1f}</div><div class="mi">mmol/L</div><div class="ms">SD: {_fmt_data_cgm_sd_glucose_1f} mmol/L</div><div class="mn">Průměr všech CGM měření &#8212; bez uznávaného cíle. Sledujte vždy společně s CV a TBR.<br><b>SD</b> = směrodatná odchylka glykemie (rozptyl měření kolem průměru); nižší = stabilnější glykemie.</div></div>
<div class="mc purple"><div class="ml">Celková denní dávka</div><div class="mv">{_fmt_data_insulin_avg_tdd_1f}U</div><div class="mi">za den</div><div class="ms">Rapid {_fmt_data_insulin_avg_rapid_daily_1f} + Bazál {_fmt_data_insulin_avg_slow_daily_1f}</div><div class="mn">TDD = rychlý + bazální inzulin. {_tdd_kg_ada_veta_d66}. Trend popisuje změnu celkové denní dávky v čase, ne její příčinu.{f'<div style="font-size:11px;font-weight:700;color:{tdd_tc};margin-top:3px">{tdd_ta} vs předchozí kalendářní měsíc</div>' if tdd_ta else ''}</div></div>
<div class="mc {sens_cls}"><div class="ml">Aktivita senzoru</div><div class="mv">{_fmt_data_cgm_sensor_active_percent_0f}%</div><div class="mi">{data.cgm.total_readings} měření</div><div class="ms">Cíl: >= 70%{_c_cile}</div><div class="mn">% času s aktivním CGM měřením. Pod 70% snižuje spolehlivost metrik{_c_pokryti_d68}.{_sparse_html}</div></div>
</div>
<div class="st">Čas v rozmezích</div>
<div class="tb">{'<div class="ts" style="flex:'+str(max(1,round(below_t)))+';background:#EF5350">'+f'{_fmt_below_0f}%</div>' if below_t>1 else ''}<div class="ts" style="flex:{max(1,round(tir))};background:#388E3C;font-size:14px">{_fmt_tir_0f}%</div>{'<div class="ts" style="flex:'+str(max(1,round(tar1)))+';background:#FB8C00">'+f'{_fmt_tar1_0f}%</div>' if tar1>1 else ''}</div>
<div class="tl"><span class="td"><span class="dot" style="background:#EF5350"></span>{_bands_low_lbl} {_fmt_below_1f}%</span><span class="td"><span class="dot" style="background:#388E3C"></span>V cíli {_cislo_cz_d73(_tir_low_html)}&#8211;{_cislo_cz_d73(_tir_high_html)} {_fmt_tir_1f}%</span><span class="td"><span class="dot" style="background:#FB8C00"></span>{_bands_high_lbl} {_fmt_tar1_1f}%</span><span class="td">= 100 %{_bands_hypo_note}</span></div>
<div class="dn"><h3>Automatické shrnutí</h3>{notes_html}</div></div>
{_avg_iob_chart_html}
<div class="sec"><div class="st">CGM Statistiky</div>
<table><thead><tr><th>Metrika</th><th>Hodnota</th><th>Cíl</th></tr></thead><tbody>
<tr><td>Průměr</td><td>{_fmt_data_cgm_avg_glucose_1f} mmol/L</td><td>&#8212; (bez uznávaného cíle)</td></tr>
<tr class="dr"><td colspan="3">Průměr všech CGM měření &#8212; bez uznávaného cíle. Nízký průměr může maskovat hypo příhody.</td></tr>
<tr><td>SD (odchylka)</td><td>{_fmt_data_cgm_sd_glucose_1f} mmol/L</td><td>&#8212; (bez uznávaného cíle)</td></tr>
<tr class="dr"><td colspan="3">Průměrná vzdálenost hodnot od průměru.</td></tr>
<tr {'class="tgtmiss"' if data.cgm.cv_percent>36 else ''}><td>CV (variabilita)</td><td>{_fmt_data_cgm_cv_percent_1f}%</td><td><= 36%</td></tr>
<tr class="dr{' tgtmiss' if data.cgm.cv_percent>36 else ''}"><td colspan="3">CV = SD / průměr x 100 %. &le;36 % = stabilní, nad 36 % = vyšší kolísání. Poznámka konsenzu: &lt;{CV_POZNAMKA_PCT_D82}&#160;%{_c_cv_pozn_d82}.{_c_cv}</td></tr>
<tr><td>GMI (odh. HbA1c)</td><td>{_gmi_cell_html}</td><td>&#8212; (bez cíle)</td></tr>
<tr class="dr"><td colspan="3">{_gmi_veta_html}</td></tr>
{_gmi_hba1c_rows_html}
{_tir_table_rows_html}
{_senior_tir_box_html}
{_tbr_rows_html}
{_ci_footnote_row}
{_tar_rows_html}
<tr><td>Čas v úzkém pásmu 3,9-7,8 (TITR)</td><td>{_fmt_titr_val_1f}%</td><td>&#8212; (bez cíle)</td></tr>
<tr class="dr"><td colspan="3">Doplňková metrika; uznávaný klinický cíl zatím není.{_c_titr}</td></tr>
<tr><td style="font-weight:600">GRI (Glycemia Risk Index)</td><td style="font-weight:700;color:{gri_color}">{_fmt_gri_val_1f}</td><td>zóny A&#8211;E: A 0&#8211;20 &#8230; E 81&#8211;100{_c_gri_zony_d82}</td></tr>
<tr class="dr"><td colspan="3">GRI = {_carka_d89('3.0×VLow + 2.4×Low + 1.6×VHigh + 0.8×High')}{_c_gri}. Škála 0-100. Výsledek: <span style="font-weight:600;color:{gri_color}">{gri_label}</span>. Jediné číslo shrnující celkové glykemické riziko.</td></tr>
<tr {'class="hl"' if data.cgm.sensor_active_percent<70 else ''}><td>Senzor</td><td>{_fmt_data_cgm_sensor_active_percent_0f}%</td><td>>= 70%{_c_cile}</td></tr>
<tr class="dr{' w' if data.cgm.sensor_active_percent<70 else ''}"><td colspan="3">{data.cgm.total_readings} měření. Pod 70% berte metriky s rezervou{_c_pokryti_d68}.{_sparse_html}</td></tr>
{_dm1_cgm_rows_html}
</tbody></table>
<div class="st" style="margin-top:20px">&#127769; Noční vs. denní profil</div>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;margin-bottom:8px">
<div style="background:#f6f0fa;border-radius:10px;padding:16px;border-left:4px solid #6A1B9A">
<div style="font-size:13px;font-weight:700;color:#4A148C;margin-bottom:8px">&#127750; Pozdní večer 22:00&#8211;23:59</div>
{_late_card_body_html}
</div>
<div style="background:#f0f0f8;border-radius:10px;padding:16px;border-left:4px solid #303F9F">
<div style="font-size:13px;font-weight:700;color:#1A237E;margin-bottom:8px">&#127769; Noc 00:00&#8211;05:59 (mezinárodní definice)</div>
<div style="height:18px;display:flex;border-radius:4px;overflow:hidden;margin-bottom:8px">{'<div style="flex:'+str(max(1,round(night_below)))+';background:#EF5350"></div>' if night_below>1 else ''}<div style="flex:{max(1,round(night_tir))};background:#388E3C"></div>{'<div style="flex:'+str(max(1,round(night_tar1)))+';background:#FB8C00"></div>' if night_tar1>1 else ''}</div>
<div style="font-size:28px;font-weight:800;color:{_night_tir_color}">{_fmt_night_tir_1f}% <span style="font-size:12px;font-weight:400;color:#666">TIR</span></div>
<div style="font-size:11px;color:#666;margin-top:4px">{_r11_pod_cilem_lbl} {_fmt_night_below_1f}% &#183; {_r11_pod_3_9_lbl} <span style="color:{_night_tbr1_color};font-weight:{_night_tbr1_fw}">{_fmt_night_tbr1_1f}%</span> | pod 3,0: <span style="color:{_night_tbr2_color};font-weight:{_night_tbr2_fw}">{_fmt_night_tbr2_1f}%</span></div>
<div style="font-size:11px;color:#666;margin-top:2px">Průměr: <b>{_fmt_night_avg_1f}</b> mmol/L | {night_n} měření</div>
</div>
<div style="background:#FAFAFA;border-radius:10px;padding:16px;border-left:4px solid {NEUTRALNI_RAMECEK_D73}">
<div style="font-size:13px;font-weight:700;color:#37474F;margin-bottom:8px">&#9728;&#65039; Den (06:00&#8211;21:59)</div>
<div style="height:18px;display:flex;border-radius:4px;overflow:hidden;margin-bottom:8px">{'<div style="flex:'+str(max(1,round(day_below)))+';background:#EF5350"></div>' if day_below>1 else ''}<div style="flex:{max(1,round(day_tir))};background:#388E3C"></div>{'<div style="flex:'+str(max(1,round(day_tar1)))+';background:#FB8C00"></div>' if day_tar1>1 else ''}</div>
<div style="font-size:28px;font-weight:800;color:{_day_tir_color}">{_fmt_day_tir_1f}% <span style="font-size:12px;font-weight:400;color:#666">TIR</span></div>
<div style="font-size:11px;color:#666;margin-top:4px">{_r11_pod_cilem_lbl} {_fmt_day_below_1f}% &#183; {_r11_pod_3_9_lbl} <span style="color:{_day_tbr1_color};font-weight:{_day_tbr1_fw}">{_fmt_day_tbr1_1f}%</span> | pod 3,0: <span style="color:{_day_tbr2_color};font-weight:{_day_tbr2_fw}">{_fmt_day_tbr2_1f}%</span></div>
<div style="font-size:11px;color:#666;margin-top:2px">Průměr: <b>{_fmt_day_avg_1f}</b> mmol/L | {day_n} měření</div>
</div>
</div>
{_b202_veta_html}
{_b202_ep_table_html}
{'' if ns_has_data else f'<div style="padding:8px 12px;background:#FFF9C4;border-left:3px solid #F9A825;border-radius:4px;font-size:11px;color:#555;margin-bottom:8px">&#9888; Noční statistiky &#8212; nedostatek dat ({night_n} měření). Potřeba alespoň 1 noc s CGM daty v nočním okně (00:00&#8211;05:59).</div>'}
{_night_tbr2_sentence_html}<div class="se">Noční hypoglykemie bývá bez příznaku{_c_nocni_hypo_d83}. Noc 00:00&#8211;05:59.</div>
{f"""<div class="st" style="margin-top:20px">&#9728;&#65039; Ranní glykemie nalačno (02:00&#8211;05:00)</div>
<div style="display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap;margin-bottom:8px">
<div style="padding:14px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6;min-width:130px">
<div style="font-size:32px;font-weight:800;color:{_fasting_color}">{_fmt_fasting_med_1f}</div>
<div style="font-size:10px;color:#888">mmol/L median</div>
<div style="font-size:11px;margin-top:8px;font-weight:600;color:{_fasting_stab_color}">{_fasting_stab_lbl}</div>
<div style="font-size:10px;color:#999;margin-top:2px">{fasting_days} dní s daty</div>
</div>
<div style="flex:1;min-width:200px">
{_fasting_interp}
<p style="font-size:10px;color:#666;margin-top:8px;line-height:1.5">Hodnoty 02:00&#8211;05:00 bez jídla a rychlé dávky v předchozích 2 h &#8212; popis glykemie nalačno před ránem, ne hodnocení bazální dávky. Ranní vzestup je zvlášť v sekci &#8222;Ranní vzestup (3:00 &#8594; probuzení)&#8220;.</p>
<p style="font-size:10px;color:#888;margin-top:4px">&#8505; Bez měření, kdy byl aktivní inzulin &ge; <b>{_cislo_cz_d73(fasting_iob_threshold, 2)} U</b> (práh = 3 % průměrné denní dávky inzulinu, nejméně {_cislo_cz_d73(0.5)} U).</p>
</div></div>""" if fasting_has_data else f'<div style="font-size:11px;color:#888;margin:10px 0 4px;padding:7px 12px;background:#f8f8f8;border-radius:4px">&#9888; Ranní glykemie nalačno (02:00&#8211;05:00) &#8212; nedostatek dat ({fasting_days} dní, potřeba &#8805;3). Chybí noční data CGM.</div>'}
{f"""<div class="st" style="margin-top:20px">Pracovní dny vs. víkend {EB}</div>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:12px">
<div style="background:#f8f9ff;border-radius:10px;padding:16px;border-left:4px solid #1565C0">
<div style="font-size:13px;font-weight:700;color:#1A237E;margin-bottom:8px">&#128188; Pracovní dny (Po&#8211;Pá)</div>
<div style="font-size:24px;font-weight:800;color:{_ww_wd_color}">{_fmt__ww_wd_tir_1f}% <span style="font-size:11px;font-weight:400;color:#666">TIR</span></div>
<div style="font-size:11px;color:#666;margin-top:4px">Průměr: <b>{_fmt_ww_wd_get__avg_cgm__0__1f}</b> mmol/L | CV: {_fmt_ww_wd_get__cv_percent__0__1f}% | TDD: {_fmt_ww_wd_get__avg_tdd__0__1f}U</div>
<div style="font-size:10px;color:#999;margin-top:2px">{ww_wd.get("day_count",0)} dnů</div>
</div>
<div style="background:#FAFAFA;border-radius:10px;padding:16px;border-left:4px solid {NEUTRALNI_RAMECEK_D73}">
<div style="font-size:13px;font-weight:700;color:#37474F;margin-bottom:8px">&#127958; Víkend (So&#8211;Ne)</div>
<div style="font-size:24px;font-weight:800;color:{_ww_we_color}">{_fmt__ww_we_tir_1f}% <span style="font-size:11px;font-weight:400;color:#666">TIR</span></div>
<div style="font-size:11px;color:#666;margin-top:4px">Průměr: <b>{_fmt_ww_we_get__avg_cgm__0__1f}</b> mmol/L | CV: {_fmt_ww_we_get__cv_percent__0__1f}% | TDD: {_fmt_ww_we_get__avg_tdd__0__1f}U</div>
<div style="font-size:10px;color:#999;margin-top:2px">{ww_we.get("day_count",0)} dnů</div>
</div>
</div>
<div style="padding:8px 12px;background:{ww_diff_bg};border-left:4px solid {ww_diff_color};border-radius:0 6px 6px 0;font-size:12px;margin-bottom:8px">
{_ww_tir_veta_r13} {_ww_cgm_veta_r13}
</div>
<div style="font-size:10px;color:#666;margin-top:4px">&#8505; TIR obou sloupců je za <b>cílovým rozmezím pacienta {_cislo_cz_d73(_tir_low_html)}&#8211;{_cislo_cz_d73(_tir_high_html)} mmol/L</b> &#8212; tedy ve stejném měřítku jako hlavní TIR v přehledu.</div>
""" if ww_has_data else f'<div style="font-size:11px;color:#888;margin:10px 0 4px;padding:7px 12px;background:#f8f8f8;border-radius:4px">&#9888; Pracovní dny vs víkend &#8212; nedostatek dat. Potřeba alespoň 2 pracovní dny a 2 dny víkendu v reportu. Aktuálně: {ww_wd.get("day_count",0)} pracovních / {ww_we.get("day_count",0)} víkendových dní.</div>'}
{f"""<div class="st" style="margin-top:20px">&#9680; Stravovací okno &#8212; Exploratorní</div>
<div class="se">{_ew_se_text}</div>
<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px">
<div style="flex:1;min-width:110px;padding:14px 16px;background:#f0f4ff;border-radius:10px;border-left:4px solid #3949AB;text-align:center">
<div style="font-size:10px;color:#666;margin-bottom:4px">Průměrná snídaně</div>
<div style="font-size:22px;font-weight:800;color:#1A237E">{_ew_first_str}</div>
<div style="font-size:10px;color:#999;margin-top:2px">první jídlo</div>
</div>
<div style="flex:1;min-width:110px;padding:14px 16px;background:#{_ew_last_bg};border-radius:10px;border-left:4px solid #{_ew_last_col};text-align:center">
<div style="font-size:10px;color:#666;margin-bottom:4px">Poslední jídlo</div>
<div style="font-size:22px;font-weight:800;color:#{_ew_last_col}">{_ew_last_str}</div>
<div style="font-size:10px;color:#999;margin-top:2px">průměr</div>
</div>
<div style="flex:1;min-width:110px;padding:14px 16px;background:#f5f5f5;border-radius:10px;border-left:4px solid #757575;text-align:center">
<div style="font-size:10px;color:#666;margin-bottom:4px">Stravovací okno</div>
<div style="font-size:22px;font-weight:800;color:#333">{f"{_cislo_cz_d73(_ew_avg_window)}" if _ew_avg_window is not None else "—"}h</div>
<div style="font-size:10px;color:#999;margin-top:2px">{_ew_days} dní s daty</div>
</div>
</div>
{f'<div style="font-size:10px;color:#888;font-style:italic;margin-bottom:6px">&#8505; {_ew_excl_first} {'den' if _ew_excl_first == 1 else 'dny' if _ew_excl_first < 5 else 'dní'} bez záznamu snídaně vyloučeno z průměru prvního jídla.</div>' if _ew_excl_first > 0 else ''}
<div style="height:180px;margin-bottom:8px"><canvas id="ewChart"></canvas></div>
<div style="font-size:11px;color:#666;margin-bottom:8px">{_ew_legenda}</div>
{_ew_pozdni_box_d86}
{_ew_dodrzeno_html}
<div style="font-size:11px;color:#666;margin-bottom:4px">Pracovní dny: poslední jídlo průměrné <b>{_ew_workday_str}</b> &nbsp;|&nbsp; Víkendy: <b>{_ew_weekend_str}</b></div>
{_ew_probrat_html_r13}
{(f'<div style="margin-top:12px;padding:10px 14px;background:#E8EAF6;border-left:4px solid #3949AB;border-radius:0 6px 6px 0;font-size:12px;line-height:1.6">'
f'<b>Korelace: čas posledního jídla &#8594; noční glykemie</b><br>'
f'Souvislost (r) = <b>{_cislo_cz_raw_be4(_ew_corr_r)}</b> ({_ew_corr_n} dní s daty){_ew_int_r14}'
+ (f'<br>Průměrná noční CGM po jídle do 18:00: <b>{_cislo_cz_d73(_ew_early_night)}</b> mmol/L' if _ew_early_night else '')
+ (f'<br>Průměrná noční CGM po jídle po 18:00: <b>{_cislo_cz_d73(_ew_late_night)}</b> mmol/L' if _ew_late_night else '')
+ (f'<br><span style="color:#555">{_ew_corr_desc}</span>' if _ew_corr_desc else '')
+ (f'<br><span style="font-size:9px;color:#888">Nočních korekcí za období: {_ew_night_corr_count} (2h okno po korekci vyloučeno z průměru).</span>' if _ew_night_corr_count > 0 else '')
+ f'</div>'
) if _ew_corr_n >= 5 and _ew_corr_r is not None else
(f'<div style="margin-top:8px;font-size:10px;color:#888;padding:6px 10px;background:#f8f8f8;border-radius:4px">'
 f'&#8505; Nedostatek dat pro korelaci čas jídla × noční CGM ({_ew_corr_n} dní, potřeba >=5).</div>'
) if _ew_has_data else ''}
{_if_karta_html}
""" if _ew_has_data else f'<div style="font-size:11px;color:#888;margin:10px 0 4px;padding:7px 12px;background:#f8f8f8;border-radius:4px">&#9888; Stravovací okno &#8212; nedostatek dat ({_ew_days} dní, potřeba &#8805;5). Chybí záznamy jídel.</div>'}
<div class="st" style="margin-top:20px">TIR trend</div><div class="cc"><canvas id="tir"></canvas></div></div>
{f'<div class="sec"><div class="st">Riziko hypoglykemie podle denní doby</div><div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:8px">' + _hrb_cards_html + '<div class="se">TBR = čas pod 3,9 mmol/L v daném časovém okně. ' + _b207_legenda_hypo + '<b>Šedý blok = nehodnoceno</b>; &#8222;0 %&#8220; by tam znamenalo, že se neměřilo.</div></div>' + '<div style="margin-top:4px">' + _hrb_recs_html + '</div></div>' if _hrb else ''}
{_tar_risk_sec_html}
{_tar_episodes_sec_html}
{f'''<div class="sec" id="heatmapSec"><div class="st">Heatmapa glykemie &#8212; denní vzorce {EB}</div>
<div class="se">Průměrná glykemie / variabilita (SD) podle dne týdne a hodiny.{f" <b>Data z {hm_window_days} dní ({hm_window_from}&#8211;{hm_window_to})</b> pro vyšší spolehlivost vzorců." if _hm_extended else ""}</div>
<div style="display:flex;gap:8px;margin-bottom:12px" class="no-print">
<button id="hmBtnAvg" onclick="hmSwitch('avg')" style="padding:6px 14px;border-radius:6px;border:2px solid #1565C0;background:#1565C0;color:#fff;font-size:12px;font-weight:600;cursor:pointer">Průměr glykemie</button>
<button id="hmBtnSd" onclick="hmSwitch('sd')" style="padding:6px 14px;border-radius:6px;border:2px solid #ccc;background:#fff;color:#555;font-size:12px;font-weight:600;cursor:pointer">Variabilita (SD)</button>
</div>
<div id="hmTableWrap"></div>
<div id="hmLegendAvg" style="display:flex;gap:8px;margin-top:8px;font-size:9px;flex-wrap:wrap;color:#666">{_hm_leg_avg}</div>
<div id="hmLegendSd" style="display:none;gap:8px;margin-top:8px;font-size:9px;flex-wrap:wrap;color:#666">{_hm_leg_sd}</div>
<p id="hmDescSd" style="display:none;font-size:11px;color:{NEUTRALNI_TEXT_D73};margin-top:8px;background:{NEUTRALNI_POZADI_D73};padding:8px 12px;border-radius:6px;border-left:3px solid {NEUTRALNI_RAMECEK_D73}">
<strong>Variabilita (SD)</strong> — tmavší buňka = větší rozptyl hodnot v daném okně (stejný den týdne a hodina v různých týdnech), bez hodnocení.
</p>
<script>
(function(){{
const hmRaw={hm_grid_json};
const hmLabels={hm_labels_json};
function hmColorAvg(v){{if(v===null||v===undefined)return"{HM_BEZ_DAT_BARVA_D75}";if(v<{STD_TIR_LOW})return"{HM_PRUMER_BARVY_D75[0]}";if(v<={STD_TIR_HIGH})return"{HM_PRUMER_BARVY_D75[1]}";if(v<={HM_TAR2_D75})return"{HM_PRUMER_BARVY_D75[2]}";return"{HM_PRUMER_BARVY_D75[3]}";}}
function hmColorSd(v){{if(v===null||v===undefined)return"{HM_BEZ_DAT_BARVA_D75}";{_hm_js_sd_d75}}}
function hmBuild(mode){{
  const lookup={{}};
  hmRaw.forEach(c=>{{lookup[c.weekday+","+c.hour]=c;}});
  let h='<div style="overflow-x:auto"><table style="border-collapse:collapse;font-size:9px;text-align:center"><thead><tr><th style="padding:2px 6px;font-size:10px"></th>';
  for(let hr=0;hr<24;hr++)h+='<th style="padding:2px 4px;color:#666;font-weight:400">'+hr+'</th>';
  h+='</tr></thead><tbody>';
  for(let wd=0;wd<7;wd++){{
    h+='<tr><td style="padding:2px 6px;font-weight:600;color:#1A237E;text-align:right">'+hmLabels[wd]+'</td>';
    for(let hr=0;hr<24;hr++){{
      const c=lookup[wd+","+hr]||{{avg_cgm:null,sd_cgm:null,count:0}};
      const cnt=c.count||0;
      let bg,txt,fc;
      if(mode==='avg'){{
        bg=hmColorAvg(c.avg_cgm);
        txt=(c.avg_cgm!==null&&cnt>=3)?c.avg_cgm.toFixed(1):"";
        fc=(c.avg_cgm!==null&&(c.avg_cgm<{STD_TIR_LOW}||c.avg_cgm>{HM_TAR2_D75}))?"#fff":c.avg_cgm?"#333":"#999";
      }}else{{
        bg=hmColorSd(c.sd_cgm);
        txt=(c.sd_cgm!==null&&cnt>=3)?c.sd_cgm.toFixed(1):"";
        fc=(c.sd_cgm!==null&&c.sd_cgm>={_hm_sd_bily_od_d75})?"#fff":"#333";
      }}
      const tip=mode==='avg'
        ?(c.avg_cgm!==null?hmLabels[wd]+" "+hr+"h: avg "+c.avg_cgm+" mmol/L (N="+cnt+")":hmLabels[wd]+" "+hr+"h: bez dat")
        :(c.sd_cgm!==null?hmLabels[wd]+" "+hr+"h: SD "+c.sd_cgm+" mmol/L (N="+cnt+")":hmLabels[wd]+" "+hr+"h: bez dat/malo dat");
      h+='<td style="width:28px;height:28px;background:'+bg+';color:'+fc+';font-weight:600;border:1px solid #fff;border-radius:3px" title="'+tip+'">'+txt+'</td>';
    }}
    h+='</tr>';
  }}
  h+='</tbody></table></div>';
  document.getElementById('hmTableWrap').innerHTML=h;
}}
window.hmSwitch=function(mode){{
  hmBuild(mode);
  document.getElementById('hmBtnAvg').style.background=mode==='avg'?'#1565C0':'#fff';
  document.getElementById('hmBtnAvg').style.color=mode==='avg'?'#fff':'#555';
  document.getElementById('hmBtnAvg').style.borderColor=mode==='avg'?'#1565C0':'#ccc';
  document.getElementById('hmBtnSd').style.background=mode==='sd'?'{NEUTRALNI_RAMECEK_D73}':'#fff';
  document.getElementById('hmBtnSd').style.color=mode==='sd'?'#fff':'#555';
  document.getElementById('hmBtnSd').style.borderColor=mode==='sd'?'{NEUTRALNI_RAMECEK_D73}':'#ccc';
  document.getElementById('hmLegendAvg').style.display=mode==='avg'?'flex':'none';
  document.getElementById('hmLegendSd').style.display=mode==='sd'?'flex':'none';
  document.getElementById('hmDescSd').style.display=mode==='sd'?'block':'none';
}};
hmBuild('avg');
}})();
</script>
</div>''' if hm_filled >= 50 else f'<div class="sec" id="heatmapSec"><div class="st">Heatmapa glykemie &#8212; denní vzorce {EB}</div><div class="se">Průměrná glykemie / variabilita (SD) podle dne týdne a hodiny.</div><div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">&#9888; <b>Málo dat pro heatmapu</b> &#8212; {hm_filled} buněk z 168 (7&#xD7;24) má data. Potřeba alespoň 50 buněk (typicky 2 týdny CGM). Pro aktivaci: pokračujte v nošení senzoru alespoň 14 dní nepřetržitě.</div></div>'}
{_patterns_html if hm_filled >= 50 else f'<div class="sec"><div class="st">Automaticky detekované vzorce {_EXPL}</div><div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">&#9888; <b>Málo dat pro detekci vzorců</b> &#8212; potřeba alespoň 50 buněk v heatmapě. Aktuálně: {hm_filled} buněk. Pro automatickou detekci vzorců chybí data senzoru (potřeba alespoň 14 dní).</div></div>'}
<div class="sec"><div class="st">Inzulinová analýza</div>
<table><thead><tr><th>Metrika</th><th>Hodnota</th></tr></thead><tbody>
<tr><td>TDD</td><td><b>{_fmt_data_insulin_avg_tdd_1f} U/den</b></td></tr>
<tr class="dr"><td colspan="2">Total Daily Dose = průměrná celková denní dávka inzulinu (rychlý + bazální). {_tdd_kg_ada_veta_d66}.</td></tr>
<tr><td>Rychlý</td><td>{_fmt_data_insulin_avg_rapid_daily_1f} U/den ({data.insulin.total_rapid_doses} dávek)</td></tr>
<tr class="dr"><td colspan="2">Bolusový inzulin podavany k jídlu nebo jako korekce hyperglykemie.</td></tr>
<tr><td>Bazální</td><td>{_bazal_text}</td></tr>
<tr class="dr"><td colspan="2">Bazální inzulin udržuje stabilní glykem. mezi jídly a v noci. {_bazal_veta_d66}</td></tr>
</tbody></table>
<div class="st" style="margin-top:16px">TDD trend</div><div class="cc" style="height:220px;min-height:220px;margin:12px 0 32px;clear:both;overflow:hidden"><canvas id="tdd"></canvas></div>
<div class="st" style="margin-top:24px;clear:both">Bazál/Bolus ratio</div>
<div style="height:24px;display:flex;border-radius:6px;overflow:hidden;margin-bottom:8px">
<div style="flex:{max(1,round(bb_basal_r))};background:#1565C0;display:flex;align-items:center;justify-content:center;color:#fff;font-size:11px;font-weight:600">Bazál {_fmt_bb_basal_r_0f}%</div>
<div style="flex:{max(1,round(bb_bolus_r))};background:#7B1FA2;display:flex;align-items:center;justify-content:center;color:#fff;font-size:11px;font-weight:600">Rapid {_fmt_bb_bolus_r_0f}%</div>
</div>
<div style="padding:8px 12px;background:{bb_status_bg};border-left:4px solid {bb_status_color};border-radius:0 6px 6px 0;font-size:12px;margin-bottom:12px">
{bb_status_text}
</div>
{_bazal_context_box_html}
{f"""<div class="st" style="margin-top:16px">Korekční vs. jídelní bolusy {EB}</div>
<div style="display:flex;gap:16px;margin-bottom:12px;flex-wrap:wrap">
<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:#7B1FA2">{bb_meal_cnt}</div>
<div style="font-size:11px;color:#666">Jídelní bolusy ({_fmt_meal_bolus_pct}%)</div></div>
<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:{bb_corr_color}">{bb_corr_cnt}</div>
<div style="font-size:11px;color:#666">Korekční bolusy ({_fmt_bb_corr_ratio_0f}%)</div></div>
<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:{bb_corr_success_color}">{_fmt_bb_corr_success_0f}%</div>
<div style="font-size:11px;color:#666">{_korekce_uspesnost_popis_d85}</div></div>
</div>
{f'<div style="font-size:10px;color:{NEUTRALNI_TEXT_D73};font-style:italic;margin-bottom:4px">&#9432; Hypo následovalo po {bb_corr_overshoot} korekcích.</div>' if bb_corr_overshoot > 0 else ''}
{f'<div style="font-size:10px;color:#888;font-style:italic;margin-bottom:4px">&#9432; Vyřazeno {bb_corr_excl} korekcí kde následovalo jídlo do 3h (nelze hodnotit úspěšnost).</div>' if bb_corr_excl > 0 else ''}
{f'<div style="padding:8px 12px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;margin-bottom:8px">&#9888; Pozor: {eng_zero_meals} dní bez zaznamenaného jídla ({eng_zero_meals/data.period_days*100:.0f}% periody). Podíl korekčních bolusů ({_fmt_bb_corr_ratio_0f}%) může být nadhodnocen — bolusy bez záznamu jídla jsou automaticky klasifikovány jako korekční.</div>' if data.period_days > 0 and eng_zero_meals / data.period_days > 0.30 else ''}
<div style="font-size:10px;color:#999;font-style:italic">Korekční bolus = rapid dávka bez jídla +-90 min. {EN}</div>
{_phantom_box_html_d62}
{f'<div style="margin-top:6px;padding:6px 12px;background:#E8EAF6;border-left:3px solid #5C6BC0;border-radius:0 4px 4px 0;font-size:11px;color:#3949AB">&#9432; {_opozdena_absorpce_veta_d84}</div>' if phantom_low_delayed > 0 else ''}
""" if bb_corr_cnt + bb_meal_cnt > 0 else ''}
{_isf_section_html}
<div class="st" style="margin-top:16px">Vynechané bolusy</div>
<div style="padding:10px 16px;background:#f8f9ff;border-radius:8px;border-left:4px solid {NEUTRALNI_RAMECEK_D73};margin-bottom:12px;font-size:13px">
<span style="font-weight:700;color:{mb_color}">{mb_missed}</span> z <b>{mb_total_meals}</b> jídel bez bolusu (<span style="font-weight:700;color:{mb_color}">{_fmt_mb_pct_1f}%</span>)
</div>
{_mb_table_html}
<div class="se">Data z NovoPen 6 NFC — párování jídlo +-30 min od dávky.</div>
{_bolus_override_fallback_html}
{_bvi_html}
</div>
{_stacking_html}
{'<div class="sec"><div class="st">Pokročilé CGM metriky</div><table><thead><tr><th>Metrika</th><th>Hodnota</th><th>Co měří</th></tr></thead><tbody>' +
_indexy_rows_html +
(f'<tr><td><b>Post-hypo Rebound Rate</b> <span style="font-size:10px;background:#EDE7F6;color:#6A1B9A;padding:1px 5px;border-radius:10px">Exploratorní</span></td>'
 f'<td style="color:{_rebound_color};font-weight:600">{_rebound_val_str}</td>'
 f'<td style="color:{_rebound_color}">{_rebound_interp}</td></tr>'
 f'<tr class="dr"><td colspan="3">Post-hypo Rebound Rate = % hypoglykemických příhod nasledovanych glykem. &gt;10,0 mmol/L (mezinárodní práh TAR, ne cíl pacienta) do 120 min od ukončení příhody. Jmenovatel = jen příhody, po kterých CGM v tom okně měřil; příhoda bez dat je nehodnotitelná a nepočítá se (od 23. 9. 2026 &#8212; dříve se počítala jako &quot;bez reboundu&quot;, procento tak mohlo být podhodnocené). Exploratorní metrika — není klinicky validovaná. <b>Ukazatel se uvádí ve dvou měřítkách</b> (od 23. 9. 2026, stejně jako TIR): <b>hlavní</b> = mezinárodní práh &gt;10,0 mmol/L (srovnatelně v čase i s literaturou), <b>vedlejší</b> = horní mez pacienta z jeho profilu (tatáž data, tytéž příhody, jen jiný práh). Když pacient vlastní mez nemá, druhé číslo se neuvádí &#8212; nedosazuje se 10,0.</td></tr>'
 if _rebound_all > 0 else '') +
'</tbody></table></div>' if modd > 0 or lbgi > 0 or hbgi > 0 else ''}
{''}
{'<div class="sec"><div class="st">Hypoglykemické příhody</div>' +
'<div class="se">Příhoda = glykem. pod 3,9 mmol/L po dobu >=15 minut.' + _c_epizoda + ' ' + _hypo_def_d83 + cit("L4-01") + '. Úroveň 2 vyžaduje okamžitou akci' + cit("L4-20") + '. ' + 'Noční hypoglykemie bývá bez příznaku' + _c_nocni_hypo_d83 + '.</div>' +
f'<p style="margin:8px 0"><b>{hypo_count}</b> {sklonuj_r17(hypo_count, "příhoda", "příhody", "příhod")} za {data.period_days} dní | Noční: <b>{hypo_nocturnal}</b> | Pozdní večer: <b>{hypo_late_evening}</b> | Závažné (L2): <b>{hypo_level2}</b> | Noční L2: <b style="color:{_hnl2_color}">{hypo_night_l2}</b></p>' +
_b208_udalosti_html +
(f'<div style="margin:6px 0 10px;padding:8px 12px;background:#F3F4F6;border-left:3px solid #90A4AE;border-radius:0 6px 6px 0;font-size:12px">'
 f'<b>Frekvence:</b> <b>{_hypo_rate_txt}</b>'
 f'<br>Z toho závažné L2: <b>{_hypo_rate_fmt(_hypo_l2_rate_pw)} za týden měření</b>'
 f'<div style="color:#888;font-size:10px;margin-top:3px">Frekvence = počet hypo příhod &#247; čas, kdy senzor měřil &#215; 7 dní. Bez cíle &#8212; mezinárodní cíle jsou v % času (TBR), ne v počtu příhod.</div>'
 f'</div>'
 if hypo_count > 0 else '') +
('<table><thead><tr><th>Datum</th><th>Čas</th><th>Délka</th><th>Nadir</th><th>L/N</th><th>Pokles</th><th>Aktivní inzulin při začátku hypa</th><th>Doba zotavení</th><th>Léčba</th><th>Souvislost (ne příčina)</th></tr></thead><tbody>' +
_hypo_rows_html +
'</tbody></table>' +
(f'<div style="margin-top:8px;font-size:11px;color:#555;padding:6px 10px;background:#f8f9ff;border-radius:6px">{_rc_summary_text}</div>' if _rc_summary_text else '') +
_m247_disclaimer_html +
'<div style="font-size:10px;color:#888;font-style:italic;margin-top:4px">Souvislosti u hyp popisují, co se v datech stalo před hypem (aktivní inzulin, jídlo, dávky, tep). Nejsou to příčiny &#8212; příčinu určuje lékař s pacientem.</div>' +
'<div style="font-size:10px;color:#777;margin-top:4px;padding:5px 8px;background:#f5f5f5;border-radius:4px">&#8505; <b>Bez zjištěné souvislosti</b> = v zapsaných datech před hypem nic z pravidel nenastalo (jídlo nebo pohyb nemusely být zaznamenány).</div>' +
f'<div style="font-size:10px;color:#777;margin-top:4px;padding:5px 8px;background:#f5f5f5;border-radius:4px;border-left:3px solid #607D8B">&#8505; <b>Korekce před hypem</b> = aktivní inzulin 2 h před hypem &times; ISF byl větší než odstup glykemie od 3,9 mmol/L. Používá se jen s ISF z čistých korekcí (stejný odhad jako návrh dávky, {_isf_total_samples} korekcí); bez ISF se tato souvislost nevyhodnocuje.</div>' +
'<div style="font-size:10px;color:#777;margin-top:4px;padding:5px 8px;background:#E8EAF6;border-radius:4px;border-left:3px solid #3949AB">&#8505; <b>Tep nad 100 před hypem</b> = tepová frekvence (Health Connect) nad 100 od více než 20 minut před hypem. Bez záznamu tepu se tato souvislost nevyhodnocuje.</div>' +
'<div style="font-size:10px;color:#777;margin-top:4px;padding:5px 8px;background:#E0F2F1;border-radius:4px;border-left:3px solid #00796B">&#8505; <b>Ráno, dlouho od jídla</b> = hypo v ranním bloku (05&#8211;12 h) více než 10 h od posledního zapsaného jídla při nízkém aktivním inzulinu.</div>'
if hypo_events else (_hypo_none_line_html)) +
# ⭐ D1-1 (3. 10. 2026, N3-B20.6-2): průměr z `zotaveni_min` (B20.6), jen
# popis dat — ⛔ „N× > 45 min" červeně a věta „Dlouhá recovery … pomalá
# léčba" pryč (bez hodnocení). Neutrální box; „bez konce v datech" zvlášť.
(f'<div style="margin-top:10px;font-size:12px;color:#555;padding:8px 12px;background:#F5F5F5;border-radius:6px;border-left:3px solid #90A4AE">'
 f'Průměrná doba zotavení z hypo: <b>{hypo_avg_recovery:.0f} min</b> '
 f'(epizod s potvrzeným koncem: <b>{int(_hrecov.get("s_koncem") or 0)}</b>).'
 f'{_hrecov_unknown_html}'
 f'<br><span style="font-size:10px;color:#777">Doba zotavení = od začátku hypo epizody (15 min pod 3,9) do potvrzeného konce (15 min souvisle na/nad 3,9). Jen popis dat, bez hodnocení.</span>'
 f'</div>'
 if hypo_avg_recovery is not None else '') +
_recovery_hist_html +
_rescue_motivace_html +
# ⭐ D2-3 (3. 10. 2026, K-D1-3/K-D1-5): neutrální box a čísla bez barvy,
# „Prumerna recovery" → „Prumerna doba zotaveni".
(f'<div style="margin-top:8px;font-size:11px;padding:8px 12px;background:#F5F5F5;border-radius:6px;border-left:3px solid #90A4AE">'
 f'&#129657; <b>Zaznamenaná léčba:</b> {_rescue_paired}/{hypo_count} příhod'
 + (f'<br>Průměrná doba zotavení se zaznamenanou léčbou: <b>{_rescue_with_min:.0f} min</b>' if _rescue_with_min is not None else '')
 + (f'<br>Průměrná doba zotavení bez záznamu léčby: <b>{_rescue_without_min:.0f} min</b>' if _rescue_without_min is not None else '')
 + (f'<br><span style="color:#555">Rozdíl je popis dat (záznamy léčby nejsou úplné), ne důkaz účinku. '
    f'Postup při léčbě hypoglykemie probrat s lékařem.</span>' if _rescue_with_min is not None and _rescue_without_min is not None else '')
 + f'</div>'
 if _rescue_total > 0 and hypo_count > 0 else
 (f'<div style="margin-top:8px;font-size:11px;padding:8px 12px;background:#E3F2FD;border-radius:6px;border-left:3px solid #1565C0">'
  f'&#129657; <b>Léčba zaznamenána: 0/{hypo_count} příhod.</b> Chybí data: bez zapsané léčby nelze popsat dobu zotavení s léčbou a bez léčby.</div>'  # D2-3: ⛔ zkraceni recovery; ⭐ R-1.7 (N-4)
  if hypo_count > 0 else '')) +
_rescue_efficacy_html +
(f'<div style="margin-top:12px;padding:10px;background:{_dawn_bg};border-left:4px solid {_dawn_border};border-radius:0 4px 4px 0"><b>{_dawn_title}</b><br><small>{_dawn_detail}</small>' +
_dawn_sleep_html +
'</div>' if dawn else '') +
'</div>' if hypo_count > 0 or (dawn and dawn.get("detected")) else ''}
{_rescue_section_html}
{_sport_glucose_html}
{_lifestyle_sep_html}
{f'''<div class="sec"><div class="st">Doplňková analýza {EB}</div>
<h4 style="color:#1A237E;margin:8px 0">&#128560; Stres a čas v rozmezí <span style="font-size:10px;color:#5E35B1">&#128300; průzkumné &#8212; souvislost, ne příčina</span></h4>
{_src_label("stress")}{_low_data_warn("stress", "Stres")}
<div class="se">Graf popisuje, jestli ve dnech s vyšším stresem (Garmin) bývá čas v rozmezí ve vašich datech jiný než v ostatních dnech &#8212; souvislost ve vašich datech, ne příčina. GlucoBite porovnává denní průměr stresu (Garmin) s denním časem v rozmezí a počítá souvislost (r) s 95% intervalem; síla souvislosti jen podle intervalu.</div>
<div style="display:flex;gap:12px;margin-bottom:12px">
<div style="padding:10px 16px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:{_stress_r_color}">r = {_stress_r_txt}</div>
<div style="font-size:10px;color:#666">{stress_n} dní</div></div>
<div style="flex:1;padding:10px;background:#f8f9ff;border-radius:8px;border:1px solid #e8eaf6;display:flex;align-items:center"><div><b>{stress_interp}</b><br><small style="color:#666">{_stress_note_html}</small></div></div></div>
{f'<div style="height:180px"><canvas id="stressChart"></canvas></div>' if len(stress_pairs) >= 5 else ''}
<h4 style="color:#1A237E;margin:16px 0 8px">&#127919; Denní skóre zátěže (Garmin) {INTERNI_STITEK}</h4>
{_wl_desc_html}
<div style="margin:6px 0 8px;padding:7px 10px;background:#EDE7F6;border-left:3px solid #7B1FA2;border-radius:0 5px 5px 0;font-size:11px;color:#4A148C;line-height:1.5">&#128203; <b>Pro l\xe9ka\u0159e:</b> Denn\xed sk\xf3re z\xe1t\u011b\u017ee (Garmin) je experiment\xe1ln\xed kompozitn\xed sk\xf3re pro sledov\xe1n\xed osobn\xedho trendu \u2014 <b>NEN\xcd klinicky validovan\xe1 metrika</b>. Nenahrazuje standardn\xed klinick\xe9 ukazatele (TIR, GMI, TBR).</div>
{f'<div style="height:130px"><canvas id="wellnessChart"></canvas></div>' if wellness else ''}
<div style="font-size:11px;color:#666;margin-top:6px">
Průměrné score: <b>{_wellness_avg_str}</b> | Označené dny (interní ukazatel): <b style="color:{NEUTRALNI_TEXT_D73}">{red_flag_count}</b>
{f" ({', '.join(d[5:] for d in red_flag_days[:5])})" if red_flag_days else ""}{_wl_unev_html}
</div>
{_ir_html}
<div style="margin-top:8px;font-size:10px;color:#666;line-height:1.5">{_D13_WELLNESS_POPIS}</div>
</div>''' if stress_r is not None or wellness else _uniq_nodata_html}
{f'''<div class="sec"><div class="st">&#128564; Spánek x Ranní glykem. {EB}</div>
{_src_label("sleep")}{_low_data_warn("sleep", "Spánek", 5)}
<div class="se">{_D13_SPANEK_POPIS}</div>
{_sleep_phases_html}
<div style="display:flex;gap:12px;margin-bottom:12px">
<div style="padding:10px 16px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:{sleep_r_color}">r = {f"{_fmt_sleep_r_3f}" if sleep_r is not None else "—"}</div>
<div style="font-size:10px;color:#666">souvislost (r), {sleep_n_val} nocí s daty</div></div>
<div style="flex:1;padding:10px;background:#f8f9ff;border-radius:8px;border:1px solid #e8eaf6;display:flex;align-items:center"><div>{_r14_spanek_html}<br><small style="color:#666">Průměrná délka spánku: {_cislo_cz_raw_be4(sleep_avg_h)}h za noc.</small>{_spanek_aasm_html_o15}</div></div></div>
<div style="height:180px"><canvas id="sleepChart"></canvas></div>
</div>''' if sleep_avail else _sleep_nodata_html}
{f'''<div class="sec"><div class="st">Bolus timing — načasování inzulinu</div>
<div class="se">Zobrazuje jak dlouho <strong>před jídlem nebo po jídle</strong> byl podán inzulin. Záporné číslo = inzulin před jídlem. Kladné = inzulin po jídle.<br>Data z párování NovoPen 6 NFC dávek s záznamy jídel (+-60 min).</div>
<div style="display:flex;gap:20px;margin-bottom:16px;flex-wrap:wrap">
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:28px;font-weight:700;color:{_bt_avg_color}">{_bt_avg_txt}</div>
<div style="font-size:11px;color:#666;margin-top:4px">Průměrné načasování ({bt_count} jídel)</div></div>
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:28px;font-weight:700;color:#455A64">{_bt_pred_txt}</div>
<div style="font-size:11px;color:#666;margin-top:4px">Bolusů podaných před jídlem (popis, ne hodnocení)</div></div></div>
<div style="height:180px"><canvas id="bolusTimingChart"></canvas></div>
<p style="font-size:11px;color:#555;margin-top:8px;line-height:1.5">{_bolus_timing_veta_d84}</p>
</div>''' if bt_count > 0 else f'''<div class="sec"><div class="st">&#127994; Čas podání bolusu {EB}</div><div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">&#9888; <b>Málo dat pro analýzu načasování bolusu</b> &#8212; {bt_count} bolusů s párovatelným jídlem. Chybí data: potřeba alespoň 1 jídlo s bolusem ve sledovaném období.</div><div class="se">{_bolus_timing_veta_d84}</div></div>'''}
{f'''<div class="sec"><div class="st">&#127860; Postprandiální glykemie (PPG)</div>
<div class="se">Postprandiální peak = nejvyšší hodnota CGM do 2h po jídle. Analýza z {ppg_count} čistých jídel (min 3h od předchozího).</div>
<div style="display:flex;gap:16px;margin-bottom:16px;flex-wrap:wrap">
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6;min-width:140px">
<div style="font-size:28px;font-weight:700;color:{_ppg_peak_color}">{_fmt_ppg_avg_peak_1f}</div>
<div style="font-size:10px;color:#888">mmol/L</div>
<div style="font-size:11px;color:#666;margin-top:4px">Průměrný PPG peak</div></div>
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6;min-width:140px">
<div style="font-size:28px;font-weight:700;color:{_ppg_range_color}">{_fmt_ppg_pct_in_range_0f}%</div>
<div style="font-size:11px;color:#666;margin-top:14px">Jídel pod&#160;{_ppg_prah_txt_d74}&#160;za 2 h</div></div>
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6;min-width:140px">
<div style="font-size:28px;font-weight:700;color:#1A237E">{_fmt_ppg_avg_time_0f} min</div>
<div style="font-size:11px;color:#666;margin-top:14px">Průměrný čas do peaku</div></div></div>
<p style="font-size:11px;color:#555;line-height:1.6;background:#f8f9ff;padding:10px 14px;border-radius:6px;border-left:3px solid #1565C0">
Data z {ppg_count} čistých jídel za sledované období.{_ppg_ada_html_o15}</p>
</div>''' if ppg_has_data else f'<div class="sec"><div class="st">&#127860; Postprandiální glykemie (PPG)</div><div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">&#9888; <b>Málo dat</b> &#8212; {ppg_count} čistých jídel (potřeba &#8805;3). Čisté jídlo = žádné jídlo 3h před.</div><div class="se">Postprandiální peak = nejvyšší CGM do 2h po jídle.</div></div>'}
{f'''<div class="sec"><div class="st">&#128267; {BB_NADPIS_D76} {EB} {INTERNI_STITEK}</div>
{_src_label("body_battery")}{_low_data_warn("body_battery", "Body Battery")}
<div class="se"><strong>Body Battery</strong> je proprietární metrika Garmin hodinek odhadujici energetickou rezervu organismu (0&#8211;100). Počítá se z: <b>HRV</b> (variabilita srdeční frekvence &#8212; hlavní vstup), <b>stres</b> (odvozený z HRV), <b>kvalita a délka spánku</b>, <b>fyzická aktivita</b> (spotřeba energie). Dobrý spánek a odpočinek BB zvyšují, stres a aktivita ho snižují. <b>NENÍ klinicky validovaná metrika</b> &#8212; slouží jako podpůrný signál.<br><br>Graf zobrazuje průběh BB za celé období s vyznačením hypo příhod (červené značky).</div>
<div style="display:flex;gap:16px;margin-bottom:16px;flex-wrap:wrap">
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:28px;font-weight:700;color:{_bb_low_color}">{bb_low_pct}%</div>
<div style="font-size:11px;color:#666;margin-top:4px">Hypo příhod předcházelo nízké BB (&lt;40) ({bb_total} {sklonuj_r17(bb_total, "příhoda", "příhody", "příhod")})</div></div>
<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;border:1px solid #e8eaf6;font-size:11px;color:#555">{_bb_interp_html}</div></div>
{f'<div style="height:160px;margin-bottom:8px"><canvas id="bbTimelineChart"></canvas></div>' if bb_timeline and hypo_count >= 5 else ""}
{_bb_hypo_table}
</div>''' if bb_avail else _bb_nodata_html}
{_oura_section_html}
{_breath_html}
{_rhr_html}
{_bp_section_html}
{_hw_section_html}{_gmi_lab_section_html}{_labs_section_html}
{f'''<div class="sec"><div class="st">&#127939; Fyzická aktivita x Glykemie {EB}</div>
{_src_label("steps")}{_low_data_warn("steps", "Kroky")}
<div class="se">Korelace mezi denním počtem kroků a průměrnou glykem. za den. {_D32_POHYB_POPIS_DAT} {_D32_POHYB_LITERATURA}<br><em>Data kroků primárně z hodinek Garmin.</em></div>
<div style="display:flex;gap:16px;margin-bottom:16px;flex-wrap:wrap">
<div style="padding:12px 20px;background:#f8f9ff;border-radius:8px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:28px;font-weight:700;color:{_act_r_color}">r = {_act_r_txt}</div>
<div style="font-size:11px;color:#666;margin-top:4px">souvislost (r), {act_n} dní s daty</div></div>
<div style="flex:1;padding:12px;background:#f8f9ff;border-radius:8px;border:1px solid #e8eaf6">{_r14_kroky_html}<br><span style="font-size:11px;color:#666">Průměrný počet kroků za den: {_tisice_r18(act_avg_steps)} kroků.</span></div></div>
<div style="height:180px"><canvas id="activityChart"></canvas></div>
{f'<div style="padding:6px 10px;background:#FFF3E0;border-left:3px solid #FF9800;border-radius:0 4px 4px 0;font-size:11px;color:#E65100;margin-top:8px">&#9203; Analýza z {act_n} dní &#8212; orientační, potřeba &#8805;7 dní pro spolehlivé výsledky.</div>' if act_n < 7 else ''}
</div>''' if act_avail else f'''<div class="sec"><div class="st">&#127939; Fyzická aktivita x Glykemie {EB}</div>
<div style="padding:12px 16px;background:#fff3e0;border-left:4px solid #ff9800;border-radius:0 6px 6px 0;font-size:12px;color:#E65100">
&#9203; <b>Nedostatek dat kroků</b> ({_dq_steps_days} {'den' if _dq_steps_days == 1 else 'dny' if _dq_steps_days < 5 else 'dní'} z {_period_days_safe}). Potřeba ≥5 dní pro analýzu korelace. {_steps_hint}
</div>{_D43_POHYB_BEZ_ANALYZY_HTML}</div>''' if _dq_steps_days > 0 else _steps_nodata_html}
{f'''<div class="sec"><div class="st">Jídla — historický přehled (90 dní) {EB}</div>
<div class="se">Agregovaný přehled za posledních 90 dní. Jídla s &gt;=2 výskyty, seřazená dle průměrné CGM odezvy (AUC). Trend = směr změny AUC v čase, bez hodnocení. MIDI = Meal Insulin Demand Index (relativní, nelze srovnávat mezi pacienty).</div>
{_meal_dq_banner_html}
<table><thead><tr><th>Jídlo</th><th style="text-align:center">Počet</th><th style="text-align:center">Avg / Median AUC</th><th style="text-align:center">Avg Peak</th><th style="text-align:center">Trend</th><th style="text-align:center" title="% výskytů kde CGM zůstalo pod {_cislo_cz_d73(_tir_high_html)} mmol/L za 2h po jídle (vaše horní mez: &lt;{_cislo_cz_d73(_tir_high_html)} mmol/L za 2h)">Úspěšnost {tip(f"% jídel kde CGM zůstalo pod {_cislo_cz_d73(_tir_high_html)} mmol&sol;L za 2h po jídle. Vaše horní mez: &lt;{_cislo_cz_d73(_tir_high_html)} mmol&sol;L postprandiálně.")}</th><th style="text-align:center" title="% výskytů kde CGM presahlo {_cislo_cz_d73(_tir_high_html)} mmol/L po jídle">TAR rate {tip(f"% jídel kde CGM překročilo {_cislo_cz_d73(_tir_high_html)} mmol&sol;L po jídle. TAR Contribution = podíl na celkovém času v hyperglykemii.")}</th></tr></thead><tbody>
{_agg_rows_html}
</tbody></table>
{f'<div style="margin-top:8px;padding:8px 12px;background:#F3F4F6;border-left:3px solid {_all_sr_color};border-radius:0 6px 6px 0;font-size:12px">Celková úspěšnost kompenzace jídel: <b style="color:{_all_sr_color}">{_all_sr:.0f}%</b> ({_all_sc} z {_all_st} jídel v cíli — CGM &lt;{_cislo_cz_d73(_tir_high_html)} mmol/L za 2h)</div>' if _all_sr is not None else ''}
{_top_tar_html}
{_meal_agg_excl_note}
<p style="font-size:10px;color:#777;margin-top:6px">AUC avg/medián: pásma {_auc_pasma_d74} = jen popis velikosti odezvy, bez hodnocení. Trend vypočítán pokud &gt;=3 výskyty; šipka = jen směr změny AUC. Úspěšnost a TAR rate jsou bez barvy. Pokrytí CGM: do AUC a srovnání jídel jen okna s &#8805;&#160;{_min_pokryti_d74}&#160;% času se senzorem.</p>
</div>''' if meal_agg_has_data else f'<div class="sec"><div class="st">Jídla &#8212; historický přehled (90 dní) {EB}</div><div style="padding:10px 14px;background:#FFF9C4;border-left:4px solid #F9A825;border-radius:0 6px 6px 0;font-size:12px;color:#555">&#9888; <b>Málo dat</b> &#8212; pro přehled chybí alespoň 2 různá jídla zaznamenaná opakovaně (stejný název) v posledních 90 dnech.</div>{_meal_agg_excl_note}</div>'}
{f'''<div class="sec"><div class="st">Jídelní fingerprint — CGM odezva {EB}</div>
<p style="font-size:11px;color:#555;margin:4px 0 10px;line-height:1.5">Jídla seřazená podle postprandiální odezvy glykem. (od nejvyšší po nejnižší). <b>AUC</b> = plocha pod křivkou glykem. za 3h po jídle nad výchozí hodnotou. <b>Peak</b> = nejvyšší glykem. po jídle. Pouze "čistá" jídla (min 3h od předchozího) a jen okna, která senzor pokryl z &#8805;&#160;70&#160;% času (jídla s méně daty nejsou ve srovnání).</p>
{_meal_dq_banner_html}
<table><thead><tr><th>Jídlo</th><th>AUC</th><th>Peak</th><th>Peak za</th><th>Bolus čas</th><th>Bolus (U)</th><th title="Všechny dávky přiřazené k tomuto jídlu">Dávky</th><th title="MIDI = Meal Insulin Demand Index = podaný inzulin (U) / pseudojednotka porce. Vyšší = více inzulinu na porci. Relativní metrika, popis dat.">MIDI {tip("MIDI = Meal Insulin Demand Index = podaný inzulin (U) / pseudojednotka porce. Vyšší = u jídla bylo podáno více inzulinu na porci. POZOR: Pseudojednotky nejsou gramy sacharidů — MIDI je relativní pouze pro tohoto pacienta.")}</th><th style="text-align:center" title="Byl peak CGM nad {_cislo_cz_d73(_tir_high_html)} mmol/L?">TAR?</th><th>Datum</th></tr></thead><tbody>
{"".join(_meal_row(m) for m in meal_auc)}
</tbody></table>
<p style="font-size:10px;color:#777;margin-top:6px">AUC: pásma {_auc_pasma_d74} = jen popis velikosti odezvy, bez hodnocení a bez barvy; Bolus čas a TAR? také bez barvy. Bolus (U) = rapid inzulin ±60 min od jídla. TAR? = &#9651; pokud peak překročil {_cislo_cz_d73(_tir_high_html)} mmol/L.</p>
<p style="font-size:10px;color:#555;margin-top:3px;padding:5px 8px;background:#f3e5f5;border-radius:4px;border-left:2px solid #AB47BC"><b>MIDI</b> = podaný inzulin (U) na 1 pseudojednotku porce. Vyšší hodnota = u jídla bylo podáno více inzulinu na porci (popis dat, ne hodnocení). <b>Pseudojednotka</b> = 1 porce konkrétního jídla (ne gramy sacharidů) &mdash; MIDI je relativní metrika platná pouze pro tohoto pacienta; porovnávejte jídla mezi sebou, nelze srovnávat mezi pacienty. Jídla bez přiřazeného bolusu se do MIDI nepočítají.</p>
{_meal_rank_excl_note}
{_icr_box_html}
{_meal_dose_category_html}
{f'<div class="st" style="margin-top:20px">Mapa jídel — AUC vs. Peak glykemie</div><div style="height:260px"><canvas id="mealScatter"></canvas></div><p style="font-size:10px;color:#777;margin-top:6px">Každý bod = jedno jídlo; tvar bodu = pásmo AUC ({_auc_pasma_d74}), popis bez hodnocení. Velikost bodu odpovídá podanemu inzulinu (pokud dostupný).</p>' if len(meal_auc) >= 3 else '<p style="color:#999;font-size:11px;margin-top:12px">Nedostatek dat pro scatter plot (potřeba >=3 jídel).</p>'}
</div>''' if meal_auc else (f'<div class="sec"><div class="st">Jídelní fingerprint — CGM odezva {EB}</div>{_meal_rank_excl_note}</div>' if _meal_rank_excl_note else '')}
{_bolus_assistant_section_html}
{_nutri_sources_html}
{f'''<div class="sec"><div class="st">Denní profily CGM — {data.period_days} dní</div>
<div class="se">{_r15_dp_uvod} mmol/L. Oranžové čárky = inzulinové dávky. Červený rámeček = den s hypoglykem.</div>
<div style="display:flex;gap:16px;margin-bottom:16px;flex-wrap:wrap">
<div style="border:2px dashed #90CAF9;border-radius:6px;overflow:hidden;width:140px;flex-shrink:0">
<div style="padding:4px 6px;background:#E3F2FD;font-size:10px;font-weight:600;color:#1A237E;display:flex;justify-content:space-between"><span>Den datum</span><span>TIR: XX%</span></div>
<div style="height:60px;background:#f5f8ff;display:flex;align-items:center;justify-content:center;font-size:9px;color:#90CAF9;border-bottom:1px solid #eee">CGM křivka</div>
<div style="padding:3px 6px;font-size:9px;color:#555;background:#f8f9fc;display:flex;justify-content:space-between"><span>Ø X.X mmol/L</span><span style="color:#2E7D32">&#128225; XXX/{_cgm_expected_per_day}</span></div>
<div style="padding:2px 6px 3px;font-size:8px;color:#888">&#10003; bez hypo | &#128137; X dávek</div>
<div style="height:4px;background:#eee"><div style="width:75%;height:100%;background:{_o16_pruh_vzor_barva}"></div></div>
</div>
<div style="flex:1;font-size:11px;color:#555;line-height:1.8">
<strong style="color:#1A237E">Jak číst denní kartu:</strong><br>
&#128197; <strong>Záhlaví:</strong> Den v týdnu, datum | TIR% = čas v cílovém rozmezí {_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)} mmol/L<br>
&#128200; <strong>Graf:</strong> {_r15_dp_cary}<br>
&#128202; <strong>Ø X,X mmol/L</strong> = průměrná glykem. za den<br>
&#128225; <strong>XXX/{_cgm_expected_per_day}</strong> = počet CGM měření ({_cgm_expected_per_day} = 100% pokrytí = senzor aktivní celý den)<br>
&#9888;&#65039; <strong>hypo</strong> = glykem. klesla pod 3,9 mmol/L<br>
&#128137; <strong>X dávek</strong> = počet inzulinových dávek za den<br>
{_o16_pruh_legenda}<br>
&#128308; <strong>Červený rámeček</strong> = den s hypoglykemickou příhodou
</div>
</div>
<div class="dg" id="dailyGrid"></div>
<div style="display:flex;gap:14px;margin-top:10px;flex-wrap:wrap;font-size:10px;color:#666;padding:8px;background:#f8f9fc;border-radius:6px">
<span><span style="display:inline-block;width:20px;height:2px;background:#1565C0;vertical-align:middle;margin-right:4px"></span>CGM křivka</span>
<span><span style="display:inline-block;width:10px;height:10px;background:rgba(200,230,201,0.5);border:1px solid #4CAF50;vertical-align:middle;margin-right:4px"></span>Cíl {_cislo_cz_d73(_tir_low_html)}-{_cislo_cz_d73(_tir_high_html)}</span>
<span><span style="display:inline-block;width:2px;height:14px;background:#FF9800;vertical-align:middle;margin-right:4px"></span>Rychlý inzulin</span>
<span><span style="display:inline-block;width:2px;height:14px;background:#7B1FA2;vertical-align:middle;margin-right:4px"></span>Bazální inzulin</span>
<span><span style="display:inline-block;width:14px;height:0;border-top:2px dashed #F97316;vertical-align:middle;margin-right:4px"></span>IOB (U)</span>
<span style="color:#C62828">■ Červený rámeček = hypo den</span>
<span style="color:#9E9E9E">■ Šedý rámeček = neúplná data (&lt;70% senzoru) | TIR%* = nespolehlivý</span>
<span><b>TIR%</b> = čas v cílovém rozmezí</span>
</div>
{_pred_accuracy_html}
</div>''' if daily_profs else ''}
{trend_section_html}
{snapshot_trend_html}
<div class="sec"><div class="st">Kvalita dat</div>
<table><thead><tr><th>Zdroj</th><th>Status</th></tr></thead><tbody>
<tr><td>CGM</td><td>{_fmt_data_quality_cgm_coverage_pct_0f}%</td></tr>
<tr><td>Rychlý inzulin</td><td>{'K dispozici' if data.quality.has_insulin_data else 'Chybí'}</td></tr>
<tr><td>Bazální</td><td>{'K dispozici' if data.quality.has_slow_insulin else 'Nezaznamenán'}</td></tr>
<tr><td>Kompletnost</td><td><b>{_fmt_data_quality_completeness_pct_0f}%</b></td></tr>
</tbody></table>{warn_html}{degraded_html}</div>
<div class="sec"><div class="st">Zaznamenávání dat — dny se zaznamenanou dávkou z pera {EB}</div>
<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:16px">
<div style="background:#fff;border-radius:8px;padding:14px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:#1565C0">{_fmt_eng_nfc_1f}</div>
<div style="font-size:10px;color:#666">Zaznamenané dávky z pera/den <span style="font-size:12px">{eng_ta}</span></div></div>
<div style="background:#fff;border-radius:8px;padding:14px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:{_eng_cgm_color}">{_fmt_eng_cgm_0f}%</div>
<div style="font-size:10px;color:#666">CGM pokrytí</div></div>
<div style="background:#fff;border-radius:8px;padding:14px;text-align:center;border:1px solid #e8eaf6">
<div style="font-size:24px;font-weight:700;color:#7B1FA2">{_fmt_eng_meals_1f}</div>
<div style="font-size:10px;color:#666">Jídla/den</div></div>
</div>
{f'<div style="font-size:11px;color:#666;margin-bottom:8px">Dny se zaznamenanou dávkou z pera: <b>{_eng_days_pen}</b> z {data.period_days} | Dny bez zaznamenané dávky z pera: <b>{eng_zero_nfc}</b> | Dny bez jídla: <b>{eng_zero_meals}</b></div>' if _eng_days_pen is not None else (f'<div style="font-size:11px;color:#666;margin-bottom:8px">Dny bez zaznamenané dávky z pera: <b>{eng_zero_nfc}</b> | Dny bez jídla: <b>{eng_zero_meals}</b></div>' if eng_zero_nfc > 0 or eng_zero_meals > 0 else '')}
<div class="se">Popis zaznamenaných dat: počítá se podle času podání dávky zaznamenané z pera (NovoPen), ne podle počtu načtení pera. Den bez záznamu neznamená den bez inzulinu &#8212; dávka mohla být podaná jiným perem nebo nezaznamenána.</div>
{_adherence_steps_note}
</div>
{_actions_html}
<div style="font-size:10px;color:#888;text-align:center;padding:4px 32px">&#128336; Časy zobrazeny v místním čase (Europe/Prague, CET/CEST).</div>
{ODDIL_ZNACKA}
<div class="disc"><b>DISCLAIMER:</b> Tento report slouží jako podpůrný nástroj. Nenahrazuje lékařské vyšetření. Zdroje: {_disc_sources_txt}.</div>
<div class="ft"><span>GlucoBite (verze serveru {BACKEND_VERSION})</span><span>{data.period_days} dní | {pfrom} – {pto}</span><span>{now_str}</span></div>
</div>
<button class="print-btn" onclick="gbTisk()">&#128424;&#65039; Tisknout / Uložit PDF</button>
<script>
// 2026-12-02 (backend 1.56.8): Chrome on Android prints Chart.js canvases blank.
// Before printing, each drawn canvas is swapped for an image (toDataURL) and
// restored after printing. Android window.print() does not block => restore in afterprint.
var _gbGrafy=[];
function gbGrafyNaObrazky(){{
  if(_gbGrafy.length)return;
  var cs=document.querySelectorAll('canvas');
  var pg=document.querySelector('.pg');var pw=pg?pg.clientWidth:0;
  var plan=[];
  for(var i=0;i<cs.length;i++){{
    var c=cs[i];
    try{{
      var w=c.clientWidth,h=c.clientHeight;
      if(!w||!h||!c.width||!c.height)continue;
      var ch=(window.Chart&&Chart.getChart)?Chart.getChart(c):null;
      plan.push({{c:c,ch:ch,siroky:!!ch&&(w/h)<2&&(!pw||w>=0.8*pw),url:null}});
    }}catch(e){{}}
  }}
  for(var j=0;j<plan.length;j++){{
    if(plan[j].siroky)continue;
    try{{plan[j].url=plan[j].c.toDataURL('image/png');}}catch(e){{}}
  }}
  for(var k=0;k<plan.length;k++){{
    var q=plan[k];
    if(!q.siroky)continue;
    try{{q.ch.resize(1000,340);q.url=q.c.toDataURL('image/png');}}catch(e){{}}
    try{{q.ch.resize();}}catch(e){{}}
  }}
  for(var m=0;m<plan.length;m++){{
    var p=plan[m];
    if(!p.url)continue;
    try{{
      var im=document.createElement('img');
      im.src=p.url;
      im.className='gb-graf-tisk';
      im.alt='';
      im.style.width='100%';im.style.height='auto';im.style.display='block';
      p.c.parentNode.insertBefore(im,p.c);
      p.c.style.display='none';
      _gbGrafy.push([p.c,im]);
    }}catch(e){{}}
  }}
}}
function gbGrafyZpet(){{
  for(var i=0;i<_gbGrafy.length;i++){{
    var p=_gbGrafy[i];
    if(p[1].parentNode)p[1].parentNode.removeChild(p[1]);
    p[0].style.display='';
  }}
  _gbGrafy=[];
}}
window.addEventListener('beforeprint',gbGrafyNaObrazky);
window.addEventListener('afterprint',gbGrafyZpet);
function gbTisk(){{
  gbGrafyNaObrazky();
  setTimeout(function(){{window.print();}},100);
}}
function toggleDocSummary(){{
  var ds=document.getElementById('doctor-summary');
  var btn=document.getElementById('doc-toggle-btn');
  if(!ds)return;
  if(ds.style.display==='none'||ds.style.display===''){{
    ds.style.display='block';
    btn.innerHTML='&#10005; Skrýt lékařský souhrn';
    btn.classList.add('active');
    setTimeout(function(){{ds.scrollIntoView({{behavior:'smooth',block:'start'}});}},50);
  }}else{{
    ds.style.display='none';
    btn.innerHTML='&#127973; Zobrazit lékařský souhrn (2 strany A4)';
    btn.classList.remove('active');
  }}
}}
function printDocSummary(){{
  var ds=document.getElementById('doctor-summary');
  if(!ds)return;
  document.body.classList.add('doctor-print-mode');
  var wasHidden=ds.style.display!=='block';
  if(wasHidden)ds.style.display='block';
  // Android: print() does not block => clean up in afterprint, not right after print().
  var hotovo=false;
  function uklid(){{
    if(hotovo)return;hotovo=true;
    window.removeEventListener('afterprint',uklid);
    if(wasHidden)ds.style.display='none';
    setTimeout(function(){{document.body.classList.remove('doctor-print-mode');}},500);
  }}
  window.addEventListener('afterprint',uklid);
  setTimeout(function(){{gbGrafyNaObrazky();window.print();}},300);
}}
</script>
{chart_script}
<div style="margin:32px;padding:12px 16px;background:#f8f9fc;border-radius:8px;font-size:9px;color:#999;text-align:center">
Generováno: GlucoBite (verze serveru {BACKEND_VERSION}) | Nutriční data částečně z <a href="https://openfoodfacts.org" style="color:#999">Open Food Facts</a> (ODbL) a USDA FoodData Central (public domain).
</div>
</body></html>"""
    # ⭐ B19.7: čísla citací v pořadí prvního výskytu + oddíl „Zdroje"
    # (jen citované položky). PŘED překladem — značky překlad nemění.
    html_doc, _citovano = ocisluj(
        html_doc,
        nadpis="Zdroje &#8212; literatura, o kterou se report opírá",
        uvod=("Čísla v hranatých závorkách u hodnot odkazují na tento seznam: odkud je cíl, "
              "práh nebo vzorec metriky. Vlastní ukazatele GlucoBite (např. Wellness Score) "
              "literární oporu nemají a jsou označené štítkem."),
    )
    return localize_report_html(html_doc, locale)
