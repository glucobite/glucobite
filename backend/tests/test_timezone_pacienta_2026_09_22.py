"""TZ-PACIENT (rozhodnuti majitele 22. 9. 2026): zona PACIENTA na VSE, ne jen report.

Kryje presne ty veci, ktere se 22. 9. menily. Ke kazde je napsano, CO by se
rozbilo, kdyby test zmizel — test bez toho je jen dekorace.

⛔ Zadna DB, zadny PostgreSQL. Cista logika + strukturalni straz nad zdrojaky.

Spusteni bez DB:
    python -m pytest tests/test_timezone_pacienta_2026_09_22.py -q --noconftest

DST Europe/Prague: LETO CEST = UTC+2, ZIMA CET = UTC+1.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import services.glucose_stats as gs
from utils.time_utils import PRAGUE_TZ, safe_zoneinfo, today_prague

BACKEND_ROOT = Path(__file__).resolve().parents[1]

TOKYO = ZoneInfo("Asia/Tokyo")          # UTC+9, bez DST
AUCKLAND = ZoneInfo("Pacific/Auckland")  # UTC+12 (v cervenci NZST)
NEW_YORK = ZoneInfo("America/New_York")  # UTC-4 v lete


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


class _Reading:
    """Minimalni nahrada radku z DB: `.timestamp` (aware UTC) + `.value` (mmol/L)."""

    __slots__ = ("timestamp", "value")

    def __init__(self, ts: datetime, value: float):
        self.timestamp = ts
        self.value = value


def _utc(y, m, d, hh, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


# ═════════════════════════════════════════════════════════════════════════════
# AUD8-037 — vek / roky s DM1 / dny od odberu se pocitaly v zone SERVERU
# ═════════════════════════════════════════════════════════════════════════════
#
# PROC: report pocital vsechno ostatni v zone pacienta, ale `date.today()`
# vracel datum kontejneru (UTC). Mezi pulnoci a 02:00 praskeho casu tak v
# JEDNOM dokumentu pro lekarku stal vek pacienta z jineho dne nez zbytek.
# Mereni (scripts/measure_timezone_day_shift.py): UTC vs Praha = 2 h z 24,
# UTC vs Tokio = 9 h z 24.

_FROZEN_UTC = _utc(2026, 7, 14, 22, 30)   # = 2026-07-15 00:30 v Praze


class _FrozenDatetime(datetime):
    """`datetime` se zamrzlym `now()` — bez nej by test byl zavisly na hodinach."""

    @classmethod
    def now(cls, tz=None):
        return _FROZEN_UTC if tz is None else _FROZEN_UTC.astimezone(tz)


class _ServerDate:
    """Nahrada `datetime.date` s `today()` v zone SERVERU (UTC) — to je ta CHYBA."""

    @staticmethod
    def today():
        return _FROZEN_UTC.date()


@pytest.fixture()
def er(monkeypatch):
    """routers.export_report se zamrzlym casem a UTC `date.today()`."""
    import routers.export_report as _er

    monkeypatch.setattr(_er, "datetime", _FrozenDatetime)
    monkeypatch.setattr(_er, "date", _ServerDate)
    token = _er._report_tz_var.set(_er.REPORT_TZ)
    yield _er
    _er._report_tz_var.reset(token)


def test_aud8_037_dnesek_reportu_je_den_pacienta_ne_serveru(er):
    """00:30 v Praze: server (UTC) je porad 14. 7., pacient uz ma 15. 7.

    ⛔ Kdyby se `_local_today_report()` vratilo na `date.today()`, vyjde 14. 7.
    a pacientovi narozenemu 15. 7. bude v reportu o rok min.
    """
    assert _ServerDate.today().isoformat() == "2026-07-14", "kontrola fixture"
    assert er._local_today_report().isoformat() == "2026-07-15"


def test_aud8_037_vek_na_hranici_narozenin(er):
    """Presne ta klinicky viditelna skoda: vek o rok vedle.

    Replikuje vzorec z `_build_report_data_core` (M217) nad OBEMA definicemi
    dneska. Narozeniny 15. 7. 1990 → v Praze uz 36, podle serveru jeste 35.
    """
    def _age(today, birth):
        return today.year - birth.year - (
            (today.month, today.day) < (birth.month, birth.day))

    birth = datetime(1990, 7, 15).date()
    assert _age(er._local_today_report(), birth) == 36   # den PACIENTA
    assert _age(_ServerDate.today(), birth) == 35        # den SERVERU = chyba


def test_dnesek_reportu_respektuje_zonu_pacienta(er):
    """Jeden okamzik, tri pacienti, tri ruzna "dnes" — a vsechna jsou spravna."""
    cases = {PRAGUE_TZ: "2026-07-15", TOKYO: "2026-07-15",
             AUCKLAND: "2026-07-15", NEW_YORK: "2026-07-14"}
    for tz, expected in cases.items():
        er._report_tz_var.set(tz)
        assert er._local_today_report().isoformat() == expected, tz.key


def test_dnesek_reportu_fail_safe_bez_nastavene_zony(er):
    """Contextvar bez nastaveni (testy, prime volani helperu) = Europe/Prague.

    ⭐ Tohle je ta pojistka, kvuli ktere se soucasnemu praskemu pacientovi
    nezmeni ani jedno cislo.
    """
    assert er._report_tz_var.get() is er.REPORT_TZ
    assert er._local_today_report() == _FROZEN_UTC.astimezone(PRAGUE_TZ).date()


# ═════════════════════════════════════════════════════════════════════════════
# ADRR — metrika definovana PRES DNY, takze hranice dne meni vysledek
# ═════════════════════════════════════════════════════════════════════════════
#
# Kovatchev 2006: ADRR = prumer (max riziko hypo + max riziko hyper) za DEN.
# Dokud se den rezal natvrdo v Praze, mel pacient v Tokiu dny posunute o 7 h.


def _two_group_rows():
    """12 cteni ve dvou skupinach: v Praze JEDEN den, v Tokiu DVA.

    Skupina A: UTC 12:00-12:25  → Praha 14:00 (14. 7.) | Tokio 21:00 (14. 7.)
    Skupina B: UTC 21:00-21:25  → Praha 23:00 (14. 7.) | Tokio 06:00 (15. 7.)
    Hodnoty stridaji hypo a hyper, at ma kazdy den nenulove LR i HR.
    """
    rows = []
    for base_h, vals in ((12, (3.2, 14.0, 3.5, 15.0, 3.8, 13.0)),
                         (21, (3.1, 16.0, 3.4, 12.5, 3.9, 11.0))):
        for i, v in enumerate(vals):
            rows.append(_Reading(_utc(2026, 7, 14, base_h, i * 5), v))
    return rows


def test_adrr_hranice_dne_urcuje_pocet_dnu():
    """Tataz data = 1 den v Praze, 2 dny v Tokiu. ⛔ Neni to chyba, je to definice."""
    rows = _two_group_rows()
    assert gs.adrr(rows, tz=PRAGUE_TZ)["n_days"] == 1
    assert gs.adrr(rows, tz=TOKYO)["n_days"] == 2


def test_adrr_zona_meni_i_samotne_cislo():
    """Kdyz se zmeni rozdeleni do dnu, zmeni se i prumer — to je ten dopad."""
    rows = _two_group_rows()
    praha = gs.adrr(rows, tz=PRAGUE_TZ)["adrr"]
    tokio = gs.adrr(rows, tz=TOKYO)["adrr"]
    assert praha is not None and tokio is not None
    assert praha != tokio


def test_adrr_fail_safe_bez_zony_je_praha():
    """⭐ `tz=None` musi byt BIT-IDENTICKE s dosavadnim chovanim.

    ⛔ Kdyby default spadl na UTC, zmenila by se cisla VSEM pacientum najednou
    a nikdo by nevedel proc.
    """
    rows = _two_group_rows()
    assert gs.adrr(rows) == gs.adrr(rows, tz=PRAGUE_TZ)


def test_adrr_nezavisi_na_naivnim_timestampu():
    """Naivni timestamp se bere jako UTC (chovani se nemeni)."""
    aware = _two_group_rows()
    naive = [_Reading(r.timestamp.replace(tzinfo=None), r.value) for r in aware]
    assert gs.adrr(naive, tz=TOKYO) == gs.adrr(aware, tz=TOKYO)


# ═════════════════════════════════════════════════════════════════════════════
# today_prague(tz) — sdileny helper pro denni okna (wearables, Oura, Garmin)
# ═════════════════════════════════════════════════════════════════════════════


def test_today_prague_fail_safe_bez_zony():
    """Bez argumentu = Praha. Na tom stoji "profil bez zony → beze zmeny"."""
    assert today_prague() == today_prague(PRAGUE_TZ)


def test_today_prague_respektuje_zonu():
    """Auckland je pred Prahou natolik, ze se datum lisi vetsinu dne."""
    praha = today_prague(PRAGUE_TZ)
    auckland = today_prague(AUCKLAND)
    assert (auckland - praha) in (timedelta(0), timedelta(days=1))


def test_safe_zoneinfo_nikdy_nevyhodi_vyjimku():
    """⭐ Zona z profilu je volny text z mobilu. Report se kvuli ni NESMI polozit."""
    for bad in (None, "", "   ", "Mars/Olympus_Mons", "Europe/Praha", 12345):
        assert safe_zoneinfo(bad) is PRAGUE_TZ
    assert safe_zoneinfo("Asia/Tokyo") == TOKYO


def test_prague_date_range_to_utc_respektuje_zonu():
    """Okno pro Oura HR: lokalni pulnoc → UTC. V Tokiu je jina nez v Praze."""
    from utils.time_utils import prague_date_range_to_utc

    d = datetime(2026, 7, 14).date()
    p_start, _ = prague_date_range_to_utc(d, d)
    t_start, _ = prague_date_range_to_utc(d, d, tz=TOKYO)
    assert p_start == _utc(2026, 7, 13, 22)   # CEST = UTC+2
    assert t_start == _utc(2026, 7, 13, 15)   # JST  = UTC+9


# ═════════════════════════════════════════════════════════════════════════════
# STRAZ: mista, ktera se 22. 9. prepojila, uz nesmi rezat den natvrdo v Praze
# ═════════════════════════════════════════════════════════════════════════════
#
# PROC strukturalni test: nasledujici volani jsou uvnitr async funkci, ktere bez
# DB nerozbehnu. Kdyby je nekdo vratil na `today_prague()` bez argumentu, zadny
# jiny test v teto sade by to nechytil — a pacient mimo Prahu by mlcky dostal
# posunuty den. Tohle je levna pojistka presne na tu regresi.

_MUSI_BYT_PER_USER = (
    "routers/health_connect.py",
    "routers/wearables.py",
    "services/sick_day_service.py",
    "services/morning_strain_service.py",
    "services/garmin_service.py",
    "services/oura_sync_service.py",
)


def _code_lines(rel: str) -> list[tuple[int, str]]:
    """Radky souboru BEZ komentaru a BEZ retezcu/docstringu.

    ⚠️ Nutne: docstring `_local_today_report()` sam popisuje, ze se `date.today()`
    uz nepouziva. Cisty textovy grep by tuhle VETU nahlasil jako NALEZ — test by
    padal na vlastni dokumentaci. Proto se zdrojak nejdriv protokenizuje.
    """
    import io
    import tokenize

    src = (BACKEND_ROOT / rel).read_text(encoding="utf-8")
    buckets: dict[int, list[str]] = {}
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type in (tokenize.COMMENT, tokenize.STRING, tokenize.NL,
                        tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
            continue
        buckets.setdefault(tok.start[0], []).append(tok.string)
    return [(ln, "".join(parts)) for ln, parts in sorted(buckets.items())]


@pytest.mark.parametrize("rel", _MUSI_BYT_PER_USER)
def test_zadne_today_prague_bez_zony(rel):
    """`today_prague()` bez argumentu = natvrdo Praha → v techto souborech ⛔."""
    offenders = [f"{rel}:{ln}" for ln, code in _code_lines(rel)
                 if "today_prague()" in code]
    assert not offenders, (
        "today_prague() BEZ zony pacienta: " + ", ".join(offenders)
    )


@pytest.mark.parametrize("rel", _MUSI_BYT_PER_USER)
def test_zona_se_bere_ze_sdileneho_helperu(rel):
    """⭐ Jedno misto, ktere o zone rozhoduje. ⛔ Zadna lokalni kopie pravidla.

    Dva seznamy tehoz se vzdy rozejdou — proto se zona smi brat VYHRADNE z
    `utils.time_utils.resolve_user_timezone`.
    """
    src = (BACKEND_ROOT / rel).read_text(encoding="utf-8")
    assert "resolve_user_timezone" in src
    assert 'ZoneInfo("Europe/Prague")' not in src


def test_export_report_uz_nevola_date_today():
    """AUD8-037 regrese: v reportu nesmi zustat `date.today()` v KODU.

    (Zminky v komentarich a docstringu jsou v poradku — vysvetluji, proc tam
    uz `date.today()` neni. Proto `_code_lines`, ne holy grep.)
    """
    offenders = [f"export_report.py:{ln}"
                 for ln, code in _code_lines("routers/export_report.py")
                 if "date.today()" in code]
    assert not offenders, "zona SERVERU misto zony pacienta: " + ", ".join(offenders)
