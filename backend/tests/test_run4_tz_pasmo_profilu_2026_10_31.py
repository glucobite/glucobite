"""RUN4-TZ (31. 10. 2026) — časové pásmo z telefonu → profil → server.

🗣️ Majitel 30. 10. 2026 doslova: *„ok udelejme to tak ale at na to apka
upozorni -> ono hlavne je velka pravdepodobnost ze telo diky casovemu posunu
bude reagovat uplne jinak a nebude "spravne" zadne ICR... ale to musi
korigovat sam clovek"*.

Co tu hlídáme (podmínky KONTROLA-ZAPIS-RUN4 bod 3):
  * jeden zdroj pravdy = ``user_profiles.timezone`` přes
    ``utils.time_utils.resolve_user_timezone`` (⛔ druhý mechanismus);
  * výchozí pásmo konfigurace = ``Europe/Prague`` ⇒ u majitele beze změny;
  * hranice dne a denní úsek ISF se řídí pásmem PROFILU, i kolem změny času
    (zmrazený ``now`` na 25. 10. 2026 / 28. 3. 2027 v Praze a 1. 11. 2026 /
    14. 3. 2027 v New Yorku — poučení K-DST-1);
  * 🐞 „dnes spadne → po opravě projde": denní přehled wearables
    (``GET /wearables/daily``) skládal okno přehledu zdrojů natvrdo podle Prahy,
    i když řádky tabulky už byly podle dne pacienta ⇒ u pacienta v New Yorku
    se okno lišilo o 5–6 h. Oprava: ``routers/wearables.py`` bere tutéž zónu.

⛔ Výpočet dávky se tu NEMĚNÍ ani netestuje jinak než pozorováním, který
denní úsek ISF se pro daný okamžik vybere (``isf_service.blok_dne``) — ten
výběr podle pásma profilu existuje od NEW07 a P-04.

Bez DB:  python -m pytest tests/test_run4_tz_pasmo_profilu_2026_10_31.py -q -m "not db"
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import utils.time_utils as tu
from services import isf_service

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PRAHA = ZoneInfo("Europe/Prague")
NEW_YORK = ZoneInfo("America/New_York")


def _utc(y, m, d, hh, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


class _ZmrazenyCas(datetime):
    """``datetime`` se zmrazeným ``now`` (jen pro ``utils.time_utils``)."""

    okamzik: datetime = _utc(2026, 10, 25, 0, 30)

    @classmethod
    def now(cls, tz=None):  # noqa: D102
        return cls.okamzik.astimezone(tz) if tz else cls.okamzik


@pytest.fixture
def zmrazit(monkeypatch):
    def _nastav(okamzik: datetime):
        _ZmrazenyCas.okamzik = okamzik
        monkeypatch.setattr(tu, "datetime", _ZmrazenyCas)
    return _nastav


# ═════════════════════════════════════════════════════════════════════════════
# 1) Výchozí pásmo = Praha (u majitele beze změny)
# ═════════════════════════════════════════════════════════════════════════════

def test_vychozi_pasmo_konfigurace_je_praha_2026_10_31():
    """Kdyby zmizel: nová instance (nebo majitel bez ``TZ`` v .env) by mohla
    tiše začít počítat dny v jiném pásmu."""
    from config import Settings

    assert Settings.model_fields["tz"].default == "Europe/Prague"


@pytest.mark.parametrize("hodnota", [None, "", "   ", "Mars/Olympus", "Europe/Prague"])
def test_profil_bez_platneho_pasma_pocita_v_praze_2026_10_31(hodnota):
    """NULL / prázdné / nesmysl v profilu ⇒ Praha (fail-safe, ⛔ výjimka)."""
    assert tu.safe_zoneinfo(hodnota, default=PRAHA) == PRAHA


def test_jediny_zdroj_pravdy_resolve_user_timezone_cte_profil_2026_10_31():
    """Kdyby zmizel: někdo by postavil druhý mechanismus zóny (BACKLOG
    RUN4-TZ: „navázat na resolve_user_timezone, ne stavět druhou")."""
    zdroj = (BACKEND_ROOT / "utils" / "time_utils.py").read_text(encoding="utf-8")
    assert "select(UserProfile.timezone)" in zdroj
    assert "default=safe_zoneinfo(settings.tz)" in zdroj


# ═════════════════════════════════════════════════════════════════════════════
# 2) Modelová situace „Jana v New Yorku" — denní úsek ISF podle pásma profilu
# ═════════════════════════════════════════════════════════════════════════════

def test_jana_v_new_yorku_v_7_rano_dostane_ranni_usek_2026_10_31():
    """Jana snídá v New Yorku v 7:00 (= 13:00 v Praze). S pásmem profilu
    New York je to ranní úsek; kdyby server počítal natvrdo Prahu, vybral by
    odpolední. (Výběr existuje od NEW07; tady se jen hlídá, že platí.)"""
    snidane = datetime(2026, 11, 2, 7, 0, tzinfo=NEW_YORK)
    assert isf_service.blok_dne(snidane, NEW_YORK) == "rano"
    assert isf_service.blok_dne(snidane, PRAHA) == "odpoledne"


@pytest.mark.parametrize(
    ("popis", "okamzik_utc", "pasmo", "cekany_blok"),
    [
        # Praha 25. 10. 2026: 03:00 CEST → 02:00 CET (den má 25 h)
        ("Praha 01:30 CEST před změnou", _utc(2026, 10, 24, 23, 30), PRAHA, "noc"),
        ("Praha 06:30 CET po změně", _utc(2026, 10, 25, 5, 30), PRAHA, "rano"),
        # Praha 28. 3. 2027: 02:00 CET → 03:00 CEST (den má 23 h)
        ("Praha 05:59 CEST po skoku", _utc(2027, 3, 28, 3, 59), PRAHA, "noc"),
        ("Praha 06:00 CEST po skoku", _utc(2027, 3, 28, 4, 0), PRAHA, "rano"),
        # New York 1. 11. 2026: 02:00 EDT → 01:00 EST
        ("NY 05:59 EST po změně", _utc(2026, 11, 1, 10, 59), NEW_YORK, "noc"),
        ("NY 06:00 EST po změně", _utc(2026, 11, 1, 11, 0), NEW_YORK, "rano"),
        # New York 14. 3. 2027: 02:00 EST → 03:00 EDT
        ("NY 06:00 EDT po skoku", _utc(2027, 3, 14, 10, 0), NEW_YORK, "rano"),
    ],
)
def test_usek_dne_kolem_zmeny_casu_podle_mistnich_hodin_2026_10_31(
    popis, okamzik_utc, pasmo, cekany_blok,
):
    """Kdyby zmizel: úsek dne by se kolem změny času řídil pevným posunem
    (UTC+1 / UTC−5) a hodinu by vybíral špatný úsek ISF."""
    assert isf_service.blok_dne(okamzik_utc, pasmo) == cekany_blok, popis


# ═════════════════════════════════════════════════════════════════════════════
# 3) Hranice dne podle pásma profilu, zmrazený `now` kolem změny času
# ═════════════════════════════════════════════════════════════════════════════

def test_dnes_v_new_yorku_kdyz_v_praze_uz_je_zitra_2026_10_31(zmrazit):
    """25. 10. 2026 00:30 UTC = 02:30 CEST v Praze (25. 10.), ale v New Yorku
    teprve 24. 10. 20:30. „Dnes" pacienta v New Yorku je 24. 10."""
    zmrazit(_utc(2026, 10, 25, 0, 30))
    assert tu.today_prague() == date(2026, 10, 25)
    assert tu.today_prague(NEW_YORK) == date(2026, 10, 24)


def test_den_zmeny_casu_v_new_yorku_ma_25_hodin_2026_10_31():
    """1. 11. 2026 v New Yorku: 00:00 EDT (UTC−4) … 23:59:59 EST (UTC−5)."""
    start, konec = tu.prague_date_range_to_utc(
        date(2026, 11, 1), date(2026, 11, 1), tz=NEW_YORK)
    assert start == _utc(2026, 11, 1, 4, 0)
    assert konec == datetime(2026, 11, 2, 4, 59, 59, tzinfo=timezone.utc)
    assert konec - start == timedelta(hours=25) - timedelta(seconds=1)


def test_den_skoku_casu_v_praze_ma_23_hodin_beze_zmeny_2026_10_31():
    """28. 3. 2027 v Praze (bez pásma = výchozí): 00:00 CET … 23:59:59 CEST."""
    start, konec = tu.prague_date_range_to_utc(date(2027, 3, 28), date(2027, 3, 28))
    assert start == _utc(2027, 3, 27, 23, 0)
    assert konec == datetime(2027, 3, 28, 21, 59, 59, tzinfo=timezone.utc)


def test_dnes_v_praze_v_noci_zmeny_casu_2026_10_31(zmrazit):
    """25. 10. 2026 01:30 UTC = 02:30 CET (druhé 02:30 té noci) ⇒ pořád
    25. 10.; výchozí (pražské) chování beze změny."""
    zmrazit(_utc(2026, 10, 25, 1, 30))
    assert tu.today_prague() == date(2026, 10, 25)
    assert tu.today_prague(PRAHA) == date(2026, 10, 25)


# ═════════════════════════════════════════════════════════════════════════════
# 4) 🐞 „dnes spadne → po opravě projde": přehled wearables podle dne pacienta
# ═════════════════════════════════════════════════════════════════════════════

def test_wearables_prehled_zdroju_bez_natvrdo_prahy_2026_10_31():
    """Strukturální stráž: okno přehledu zdrojů v ``/wearables/daily`` se
    skládá z TÉŽE zóny jako řádky (``_user_tz``), ⛔ natvrdo ``Europe/Prague``."""
    zdroj = (BACKEND_ROOT / "routers" / "wearables.py").read_text(encoding="utf-8")
    assert '_Zi("Europe/Prague")' not in zdroj
    assert 'tz_name="Europe/Prague"' not in zdroj
    assert "_tz = _user_tz" in zdroj


async def _profil(db, uid: int, pasmo):
    from models.user_profile import UserProfile

    db.add(UserProfile(user_id=uid, timezone=pasmo))
    await db.flush()


async def _okno_prehledu(client, auth_headers, monkeypatch):
    import routers.wearables as rw

    zachyceno: dict = {}

    async def _zaznam(db, user_id, period_from, period_to, tz_name="?"):
        zachyceno.update(od=period_from, do=period_to, tz=tz_name)
        return {}

    monkeypatch.setattr(rw._wsr, "build_report_overview", _zaznam)
    r = await client.get("/api/v1/wearables/daily?days=3", headers=auth_headers)
    assert r.status_code == 200, r.text
    return zachyceno


@pytest.mark.db
async def test_wearables_okno_prehledu_podle_new_yorku_2026_10_31(
    db, client, test_user, auth_headers, monkeypatch,
):
    """Dnes spadne: okno začínalo pražskou půlnocí (a ``tz_name`` Praha),
    zatímco řádky tabulky byly dny pacienta v New Yorku."""
    await _profil(db, test_user.id, "America/New_York")
    okno = await _okno_prehledu(client, auth_headers, monkeypatch)
    assert okno["tz"] == "America/New_York"
    assert (okno["od"].hour, okno["od"].minute) == (0, 0)
    assert okno["od"].tzinfo == NEW_YORK
    dnes_ny = datetime.now(NEW_YORK).date()
    assert okno["do"].date() == dnes_ny + timedelta(days=1)


@pytest.mark.db
async def test_wearables_okno_prehledu_bez_pasma_beze_zmeny_praha_2026_10_31(
    db, client, test_user, auth_headers, monkeypatch,
):
    """U majitele (profil bez pásma) okno přesně jako dřív: pražská půlnoc."""
    await _profil(db, test_user.id, None)
    okno = await _okno_prehledu(client, auth_headers, monkeypatch)
    assert okno["tz"] == "Europe/Prague"
    assert okno["od"].tzinfo == PRAHA
    assert (okno["od"].hour, okno["od"].minute) == (0, 0)


@pytest.mark.db
async def test_resolve_user_timezone_new_york_a_bez_profilu_2026_10_31(db, test_user):
    """Profil New York ⇒ New York; profil bez pásma ⇒ Praha (výchozí)."""
    assert await tu.resolve_user_timezone(db, test_user.id) == PRAHA  # bez profilu
    await _profil(db, test_user.id, "America/New_York")
    assert await tu.resolve_user_timezone(db, test_user.id) == NEW_YORK


@pytest.mark.db
async def test_blok_dne_pacienta_podle_profilu_kolem_zmeny_casu_2026_10_31(db, test_user):
    """Server vybírá úsek ISF podle pásma PROFILU (NEW07): 1. 11. 2026 11:00 UTC
    = 06:00 EST v New Yorku (ráno), ale 12:00 CET v Praze (odpoledne)."""
    okamzik = _utc(2026, 11, 1, 11, 0)
    assert await isf_service.blok_dne_pacienta(db, test_user.id, okamzik) == "odpoledne"
    await _profil(db, test_user.id, "America/New_York")
    assert await isf_service.blok_dne_pacienta(db, test_user.id, okamzik) == "rano"
