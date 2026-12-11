"""C9 (AUD8-037): razítko „Vygenerováno" v reportu musí být v ZÓNĚ PACIENTA.

CO SE DĚLO
----------
``routers/report_html.py`` tisklo hlavičku reportu přes naivní
``datetime.now()`` = zóna PROCESU (v Dockeru UTC), zatímco všechny ostatní časy
v reportu jdou přes ``export_report.to_local()`` = per-user zóna z profilu.
V kódu o tom byla i poznámka „AUD8-037 NÁLEZ (neopravuji)".

Důsledek pro lékařku: report vygenerovaný kolem půlnoci ukázal v záhlaví JINÝ
DEN, než na který sedí data — a nešlo poznat, jestli jsou data aktuální.
Bonusově se ``now_str`` a ``today_disp`` braly ze DVOU nezávislých volání
``now()``, takže mohly padnout na různé strany půlnoci.

CO SE TÍM ZAJIŠŤUJE
-------------------
1. razítko i „dnes (…) není zahrnuto" jsou v zóně PACIENTA, ne serveru,
2. platí to v LETNÍM i ZIMNÍM čase (DST) a pro NEPRAŽSKÉHO uživatele,
3. obě hodnoty pocházejí z JEDNOHO okamžiku,
4. staticky: v celém souboru už nesmí být naivní ``datetime.now()``.

Testy NEVYŽADUJÍ PostgreSQL — ``_build_html`` je čistá funkce nad hotovými daty.

Spuštění (z adresáře backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_report_generated_stamp_tz_2026_08.py -q --noconftest
"""
from __future__ import annotations

import ast
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from routers import export_report as er


def _import_report_html():
    """``routers.report_html`` se na Pythonu < 3.12 nenaimportuje (PEP 701
    f-stringy v šabloně). Server i CI běží na 3.12."""
    try:
        from routers import report_html
    except SyntaxError:  # pragma: no cover — jen starý interpret
        pytest.skip("routers.report_html vyžaduje Python 3.12 (PEP 701 f-stringy)")
    return report_html


# ── override: tenhle modul nepotřebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


def _empty_report_data():
    """Minimální ``ReportDataResponse`` — obsah nás nezajímá, jen hlavička."""
    now = datetime.now(timezone.utc)
    return er.ReportDataResponse(
        period_days=14,
        period_from=now.isoformat(),
        period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(),
        advanced={},
    )


def _fake_datetime_class(instant_utc: datetime, server_tz):
    """Podvržený ``datetime`` s ZAMRZLÝM okamžikem.

    ``now(None)`` schválně vrací NAIVNÍ čas v zóně „serveru" — přesně to, co
    dělal původní (chybný) kód. Kdyby se do reportu takové volání vrátilo,
    testy níž to okamžitě odhalí.
    """

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: D102 — viz docstring výše
            if tz is None:
                return instant_utc.astimezone(server_tz).replace(tzinfo=None)
            return instant_utc.astimezone(tz)

    return _FrozenDatetime


def _header_stamps(instant_utc: datetime, user_tz: str,
                   server_tz=timezone.utc) -> tuple[str, str]:
    """Vrať ``(razítko "Vygenerovano", datum "Dnes (…)")`` z hlavičky reportu."""
    rh = _import_report_html()
    data = _empty_report_data()  # postavit PŘED patchem (používá skutečné now)

    tz_token = er._report_tz_var.set(ZoneInfo(user_tz))
    original_datetime = rh.datetime
    rh.datetime = _fake_datetime_class(instant_utc, server_tz)
    try:
        markup = rh._build_html(
            data, [], expires_str="e", remaining_str="r",
            snapshots=[], locale="cs")
    finally:
        rh.datetime = original_datetime
        er._report_tz_var.reset(tz_token)

    generated = re.search(r"Vygenerováno: (\d\d\.\d\d\.\d{4} \d\d:\d\d)", markup)
    today = re.search(r"Dnes \((\d\d\.\d\d\.\d{4})\)", markup)
    assert generated, "hlavička reportu neobsahuje razítko „Vygenerováno"
    assert today, "hlavička reportu neobsahuje „Dnes (…) není zahrnuto"
    return generated.group(1), today.group(1)


# ═══════════════════════════════════════════════════════════════════════════
# 1) AKCEPTAČNÍ KRITÉRIUM: 22:30 pražského času = DNEŠNÍ datum
# ═══════════════════════════════════════════════════════════════════════════
def test_2230_prague_summer_shows_today() -> None:
    """LETNÍ čas (CEST = UTC+2): 15. 7. 2026 22:30 Praha = 20:30 UTC."""
    instant = datetime(2026, 7, 15, 20, 30, tzinfo=timezone.utc)
    generated, today = _header_stamps(instant, "Europe/Prague")
    assert generated == "15.07.2026 22:30"
    assert today == "15.07.2026"


def test_2230_prague_winter_shows_today() -> None:
    """ZIMNÍ čas (CET = UTC+1): 15. 1. 2026 22:30 Praha = 21:30 UTC."""
    instant = datetime(2026, 1, 15, 21, 30, tzinfo=timezone.utc)
    generated, today = _header_stamps(instant, "Europe/Prague")
    assert generated == "15.01.2026 22:30"
    assert today == "15.01.2026"


# ═══════════════════════════════════════════════════════════════════════════
# 2) SKUTEČNÁ PŮLNOČNÍ PAST (tohle původní kód opravdu pokazil)
# ═══════════════════════════════════════════════════════════════════════════
def test_after_local_midnight_summer_is_not_yesterday_utc() -> None:
    """00:30 pražského LETNÍHO času = ještě VČEREJŠEK v UTC.

    Server v UTC (tak běží kontejner) tiskl 15.07., pacient měl 16.07. —
    přesně ta záměna, kvůli které lékařka nepozná, jestli data sedí na dnešek.
    """
    instant = datetime(2026, 7, 15, 22, 30, tzinfo=timezone.utc)
    generated, today = _header_stamps(instant, "Europe/Prague")
    assert generated == "16.07.2026 00:30"
    assert today == "16.07.2026"


def test_after_local_midnight_winter_is_not_yesterday_utc() -> None:
    """00:30 pražského ZIMNÍHO času = 23:30 UTC předchozího dne."""
    instant = datetime(2026, 1, 15, 23, 30, tzinfo=timezone.utc)
    generated, today = _header_stamps(instant, "Europe/Prague")
    assert generated == "16.01.2026 00:30"
    assert today == "16.01.2026"


# ═══════════════════════════════════════════════════════════════════════════
# 3) ZÓNA SERVERU NESMÍ MÍT VLIV
# ═══════════════════════════════════════════════════════════════════════════
def test_stamp_ignores_server_timezone() -> None:
    """Server v UTC+14 (Kiritimati) — razítko musí zůstat pražské.

    Kdyby se razítko bralo ze zóny procesu, vyšlo by 16.07. 10:30.
    """
    instant = datetime(2026, 7, 15, 20, 30, tzinfo=timezone.utc)
    generated, today = _header_stamps(
        instant, "Europe/Prague", server_tz=ZoneInfo("Pacific/Kiritimati"))
    assert generated == "15.07.2026 22:30"
    assert today == "15.07.2026"


def test_stamp_follows_non_prague_patient_timezone() -> None:
    """P-04: pacient v New Yorku dostane razítko ve SVÉ zóně.

    16. 7. 2026 01:30 Praha = 15. 7. 19:30 New York (EDT, UTC-4).
    """
    instant = datetime(2026, 7, 15, 23, 30, tzinfo=timezone.utc)
    generated, today = _header_stamps(instant, "America/New_York")
    assert generated == "15.07.2026 19:30"
    assert today == "15.07.2026"


# ═══════════════════════════════════════════════════════════════════════════
# 4) OBĚ HODNOTY Z JEDNOHO OKAMŽIKU
# ═══════════════════════════════════════════════════════════════════════════
def test_generated_and_today_come_from_the_same_instant() -> None:
    """Dřív to byla dvě nezávislá volání ``now()`` — mohla přeskočit půlnoc."""
    instant = datetime(2026, 7, 15, 21, 59, 59, tzinfo=timezone.utc)
    generated, today = _header_stamps(instant, "Europe/Prague")
    assert generated.split(" ")[0] == today


# ═══════════════════════════════════════════════════════════════════════════
# 5) STATICKÁ POJISTKA PROTI CELÉ TŘÍDĚ TÉTO CHYBY
# ═══════════════════════════════════════════════════════════════════════════
def test_report_html_has_no_naive_now() -> None:
    """V reportu nesmí být ``datetime.now()`` bez zóny.

    Naivní ``now()`` = zóna procesu; v kontejneru UTC. Každý čas v reportu musí
    být buď tz-aware (UTC pro výpočty), nebo lokální přes ``_report_now_local``.

    Kontroluje se přes AST, ne regexem — jinak by test padal na komentářích
    a docstringu, které tuhle chybu POPISUJÍ.
    """
    source = Path(_import_report_html().__file__).read_text(encoding="utf-8")
    naive = [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "now"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "datetime"
        and not node.args
        and not node.keywords
    ]
    assert not naive, (
        f"report_html.py obsahuje naivni datetime.now() na radcich {naive} "
        "— pouzij _report_now_local() (zóna pacienta)")


def test_report_now_local_is_timezone_aware() -> None:
    """Fail-safe: i bez nastaveného contextvaru vrací AWARE čas (Praha)."""
    rh = _import_report_html()
    moment = rh._report_now_local()
    assert moment.tzinfo is not None
    assert moment.utcoffset() is not None


# ═══════════════════════════════════════════════════════════════════════════
# 6) PLATNOST ODKAZU — třetí lidský časový údaj v reportu
# ═══════════════════════════════════════════════════════════════════════════
def test_expiry_banner_is_in_patient_timezone_not_utc() -> None:
    """Dřív se tisklo natvrdo ``… + " UTC"``; teď zóna pacienta + její zkratka."""
    rh = _import_report_html()
    from types import SimpleNamespace

    # 20:30 UTC v létě = 22:30 Praha (CEST).
    rt = SimpleNamespace(
        expires_at=datetime(2026, 7, 15, 20, 30, tzinfo=timezone.utc))
    expires, _remaining = rh._expiry_strings(
        rt, "cs", tz=ZoneInfo("Europe/Prague"))
    assert expires.startswith("15.07.2026 22:30")
    assert "UTC" not in expires
    assert "CEST" in expires

    # Bez zadané zóny = fail-safe Europe/Prague (nikdy zóna serveru).
    expires_default, _ = rh._expiry_strings(rt, "cs")
    assert expires_default.startswith("15.07.2026 22:30")


# ═══════════════════════════════════════════════════════════════════════════
# 7) ROZSAH OBDOBÍ V ZÁHLAVÍ — třetí nález C9
# ═══════════════════════════════════════════════════════════════════════════
def _period_range(user_tz: str) -> tuple[str, str]:
    """Vrať ``(od, do)`` z řádku „Obdobi: DD.MM.RRRR – DD.MM.RRRR" reportu.

    Okno se staví přesně jako v ``build_report_data``: ``period_to`` = LOKÁLNÍ
    půlnoc dneška převedená do UTC, ``period_from`` = ``prague_period_start``.
    """
    rh = _import_report_html()
    tz = ZoneInfo(user_tz)
    today_local = datetime(2026, 7, 16, 0, 0, tzinfo=tz)
    period_to = today_local.astimezone(timezone.utc)
    period_from = er.prague_period_start(today_local, 14)

    data = _empty_report_data()
    data.quality.data_from = period_from.isoformat()
    data.quality.data_to = period_to.isoformat()

    tz_token = er._report_tz_var.set(tz)
    try:
        markup = rh._build_html(
            data, [], expires_str="e", remaining_str="r",
            snapshots=[], locale="cs")
    finally:
        er._report_tz_var.reset(tz_token)

    found = re.search(
        r'class="print-hdr">GlucoBite Report \| [^|]*\| '
        r"(\d\d\.\d\d\.\d{4}) &#8211; (\d\d\.\d\d\.\d{4})", markup)
    assert found, "v reportu chybí hlavicka s obdobím"
    return found.group(1), found.group(2)


def test_period_range_matches_the_days_actually_included() -> None:
    """14denní report musí v záhlaví ukázat 14 dní, ne 15.

    Okno je ``[02.07 00:00, 16.07 00:00)`` lokálně = dny 2.–15. 7.
    Dřív se z UTC instantu ukrajovalo ``[:10]``, takže Praha (UTC+2) viděla
    začátek ``01.07``.
    """
    start, end = _period_range("Europe/Prague")
    assert (start, end) == ("02.07.2026", "15.07.2026")

    start_dt = datetime.strptime(start, "%d.%m.%Y")
    end_dt = datetime.strptime(end, "%d.%m.%Y")
    assert (end_dt - start_dt).days + 1 == 14


def test_period_range_never_advertises_today() -> None:
    """Pro pacienta v UTC/západněji se jako poslední den ukazoval DNEŠEK —
    přímo vedle věty „Dnes (…) není zahrnuto"."""
    for tz_name in ("UTC", "America/New_York"):
        start, end = _period_range(tz_name)
        assert end == "15.07.2026", f"{tz_name}: konec období = {end}"
        assert start == "02.07.2026", f"{tz_name}: začátek období = {start}"


def test_local_day_iso_is_fail_safe() -> None:
    """Prázdný / nesmyslný vstup nesmí položit hlavičku reportu."""
    rh = _import_report_html()
    assert rh._local_day_iso("") == ""
    assert rh._local_day_iso("nesmysl-není-datum") == "nesmysl-ne"
