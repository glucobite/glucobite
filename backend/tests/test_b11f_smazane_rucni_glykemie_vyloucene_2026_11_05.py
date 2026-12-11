"""RUN8 B11-F (5. 11. 2026): smazaná ruční glykémie se ⛔ nesmí znovu
objevit v reportu, statistikách ani analýzách (K-U3-2, majitel 3. 11. 2026
*„2 -> A“*: smazané ruční hodnoty se VYLUČUJÍ; filtr u ``cgm_before`` je
z ``9c177df0``).

B11 (``85720ba5``) přidal měkké smazání ruční glykémie (``is_deleted``).
Mazat jde JEN ``source == 'manual'`` ⇒ dotaz, který čte jen senzorové zdroje,
smazanou hodnotu obsahovat nemůže; problém jsou dotazy, které berou
i ruční zadání a ``is_deleted`` nefiltrují.

„Dnes spadne“:
* strážní test — ``export_cgm_csv`` (CSV export glykémií) a
  ``_find_hypo_pairing`` (párování léčby hypa s nízkou hodnotou) filtr nemají;
* CSV export vrací i smazanou ruční hodnotu;
* léčba hypa se spáruje se smazanou (chybnou) ruční hodnotou 3,2.

⛔ Vědomě BEZ změny (viz ``VYJIMKY`` — každá s důvodem): chráněné soubory F9
(``iob_service``), alarmová zóna (skóre rizika hypa, upozornění po jídle),
bitová kopie křivky pro výpis přestavby, dotazy jen na senzorové zdroje.
"""
from __future__ import annotations

import ast
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
UTC = timezone.utc

#: Složky produkčního kódu, které strážce prochází (R8-B3: i ``scripts``).
HLIDANE_SLOZKY = ("routers", "services", "tasks", "repositories", "scripts")

#: Značky filtru „bez smazaných“ v dotazu (přímo nebo přes sdílený pomocník,
#: který ``is_deleted`` obsahuje — ``CGM_SENSOR_ONLY`` / ``_WITH_SUSPECT``
#: v ``export_report``, ``_podminky_realneho_cgm`` v ``meal_protocol_service``,
#: ``senzor_jen`` v ``patient_ops_service``, ``_base`` v
#: ``cgm_source_comparison``).
ZNACKY = ("is_deleted", "CGM_SENSOR_ONLY", "CGM_SENSOR_WITH_SUSPECT",
          "_podminky_realneho_cgm", "senzor_jen", "_base")

#: (soubor, funkce) ⇒ proč dotaz ``is_deleted`` VĚDOMĚ nefiltruje.
#: ⭐ R1 (5. 11. 2026, majitel „ano, R1 -> … neni spravne tu hodnotu dal
#: uvazovat ve vypoctech“): `recalculate_iob_timeline`, `calculate_risk_score`
#: a `_get_latest_cgm` už smazané vylučují ⇒ z výjimek pryč
#: (test_r1_smazane_rucni_glykemie_mimo_vypocty_2026_11_05.py).
VYJIMKY = {
    ("services/meal_protocol_service.py", "_krivka_pizzy_puvodni"):
        "bitová kopie křivky PŘED O94 B jen pro výpis přestavby (DK11), "
        "aplikace ji nečte",
    ("repositories/glucose_reading_repo.py", "get_by_idempotency_key"):
        "deduplikace / úprava / smazání podle klíče — smazaný řádek MUSÍ "
        "najít (409, idempotentní DELETE, ⛔ vzkříšení duplikátem)",
    ("services/model_shadow_service.py", "_load_ingest_times"):
        "jen čas příjmu pro id, která už prošla filtrem `_load_raw_readings`",
    ("services/glucose_service.py", "_priznaky_telefonnich_zdroju"):
        "jen senzorové zdroje (`guard.source_values`) — ruční zadání tam není",
    ("services/admin_dashboard_service.py", "_glucose"):
        "jen senzorové zdroje (čerstvost příjmu v dohledu)",
    ("services/patient_sources_service.py", "_cgm_last"):
        "jen senzorové zdroje (poslední příjem Dexcom / Libre)",
    ("services/donation/cteni.py", "_subjekt"):
        "darování (F9): jen SEZNAM názvů zdrojů v metadatech, ne hodnoty; "
        "smazané řádky jdou do daru jako náhrobky — rozhodne majitel",
}


#: R8-B3: syrové SQL na tabulku glykémií (``text("… glucose_readings …")``).
_SQL_TABULKA = re.compile(r"\bglucose_readings\b", re.IGNORECASE)


def _dotazy_v_kodu(rel: str, src: str):
    """Dotazy na glykémii v jednom souboru: ``(rel, řádek, funkce, segment)``.

    R8-B3 (KONTROLA-RUN8, 6. 11. 2026) — strážce vidí i:
    * ``.select_from(GlucoseReading)`` / ``.join(GlucoseReading)`` (ne jen ``select(GlucoseReading…)``),
    * alias ``G = aliased(GlucoseReading)`` a sloupec v proměnné ``sloupec = GlucoseReading.value``,
    * syrové SQL ``text("… glucose_readings …")``.
    """
    strom = ast.parse(src)
    rodic = {}
    for uzel in ast.walk(strom):
        for dite in ast.iter_child_nodes(uzel):
            rodic[dite] = uzel

    def funkce(n):
        while n in rodic:
            n = rodic[n]
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return n
        return None

    def koren(e):
        while isinstance(e, ast.Attribute):
            e = e.value
        return e.id if isinstance(e, ast.Name) else None

    cache: dict[int, set[str]] = {}

    def jmena(oblast) -> set[str]:
        """GlucoseReading + aliasy + proměnné se sloupcem (v oblasti: funkce / modul)."""
        if id(oblast) not in cache:
            j = {"GlucoseReading"}
            prirazeni = [u for u in ast.walk(oblast) if isinstance(u, ast.Assign)
                         and len(u.targets) == 1 and isinstance(u.targets[0], ast.Name)]
            zmena = True
            while zmena:
                zmena = False
                for u in prirazeni:
                    v, cil = u.value, u.targets[0].id
                    if cil in j:
                        continue
                    if (isinstance(v, ast.Attribute) and koren(v) in j) or (
                            isinstance(v, ast.Call) and getattr(v.func, "id", None) == "aliased"
                            and v.args and isinstance(v.args[0], ast.Name) and v.args[0].id in j):
                        j.add(cil)
                        zmena = True
            cache[id(oblast)] = j
        return cache[id(oblast)]

    modul = jmena(strom)
    for uzel in ast.walk(strom):
        if not isinstance(uzel, ast.Call):
            continue
        fn = funkce(uzel)
        jm = (jmena(fn) | modul) if fn else modul
        trefa = False
        if isinstance(uzel.func, ast.Name) and uzel.func.id == "select":
            trefa = any(isinstance(x, ast.Name) and x.id in jm for a in uzel.args for x in ast.walk(a))
        elif isinstance(uzel.func, ast.Attribute) and uzel.func.attr in ("select_from", "join", "outerjoin"):
            trefa = bool(uzel.args) and any(isinstance(x, ast.Name) and x.id in jm for x in ast.walk(uzel.args[0]))
        elif (isinstance(uzel.func, ast.Name) and uzel.func.id == "text" and uzel.args
              and isinstance(uzel.args[0], ast.Constant) and isinstance(uzel.args[0].value, str)
              and _SQL_TABULKA.search(uzel.args[0].value)):
            yield rel, uzel.lineno, fn.name if fn else "<modul>", uzel.args[0].value
            continue
        if not trefa:
            continue
        vrch = uzel
        while isinstance(rodic.get(vrch), (ast.Call, ast.Attribute)):
            vrch = rodic[vrch]
        yield rel, uzel.lineno, fn.name if fn else "<modul>", ast.get_source_segment(src, vrch) or ""


def _dotazy_na_glykemii():
    for slozka in HLIDANE_SLOZKY:
        for soubor in sorted((BACKEND / slozka).rglob("*.py")):
            src = soubor.read_text(encoding="utf-8")
            if "GlucoseReading" not in src and "glucose_readings" not in src:
                continue
            yield from _dotazy_v_kodu(soubor.relative_to(BACKEND).as_posix(), src)


#: R8-B3: vzorky, které strážce MUSÍ najít (bez filtru) — dřív je neviděl.
_VZORKY_BEZ_FILTRU = {
    "select_from": "def f():\n    return select(func.count()).select_from(GlucoseReading)\n",
    "join": "def f():\n    return select(Meal.id).join(GlucoseReading, GlucoseReading.user_id == Meal.user_id)\n",
    "aliased": "def f():\n    G = aliased(GlucoseReading)\n    return select(G.value)\n",
    "sloupec v promenne": "def f():\n    sloupec = GlucoseReading.value\n    return select(sloupec)\n",
    "syrove SQL": "def f():\n    return text('SELECT value FROM glucose_readings WHERE user_id = :u')\n",
}


@pytest.mark.parametrize("druh", sorted(_VZORKY_BEZ_FILTRU))
def test_r8_b3_strazce_vidi_i_neprime_dotazy_2026_11_06(druh):
    nalezy = [seg for *_, seg in _dotazy_v_kodu("vzor.py", _VZORKY_BEZ_FILTRU[druh])]
    assert nalezy, f"strážce nevidí dotaz typu {druh}"
    assert not any(z in s for s in nalezy for z in ZNACKY), "vzorek má být BEZ filtru"


def test_r8_b3_vzorek_s_filtrem_projde_2026_11_06():
    src = ("def f():\n    G = aliased(GlucoseReading)\n"
           "    return select(G.value).where(G.is_deleted.is_(False))\n")
    nalezy = [seg for *_, seg in _dotazy_v_kodu("vzor.py", src)]
    assert nalezy and all(any(z in s for z in ZNACKY) for s in nalezy)


def test_b11f_kazdy_dotaz_na_glykemii_vylucuje_smazane_2026_11_05():
    chybi = [f"{rel}:{radek} {fn}" for rel, radek, fn, seg in _dotazy_na_glykemii()
             if not any(z in seg for z in ZNACKY) and (rel, fn) not in VYJIMKY]
    assert chybi == [], "dotaz na glykémii bez vyloučení smazaných: " + ", ".join(chybi)


def test_b11f_vyjimky_stale_existuji_2026_11_05():
    """Výjimka bez dotazu = zastaralý seznam; výjimka s filtrem = zbytečná."""
    nalezene = {}
    for rel, _r, fn, seg in _dotazy_na_glykemii():
        nalezene.setdefault((rel, fn), []).append(seg)
    assert set(VYJIMKY) <= set(nalezene), set(VYJIMKY) - set(nalezene)
    zbytecne = [k for k in VYJIMKY
                if all(any(z in s for z in ZNACKY) for s in nalezene[k])]
    assert zbytecne == []


def test_b11f_chranene_soubory_beze_zmeny_2026_11_05():
    """⛔ IOB / výpočet dávky se tu nemění — strážce F9 stále sedí."""
    from tests.test_f9_nesaha_na_matematiku_2026_10_23 import CHRANENE

    assert "services/iob_service.py" in CHRANENE
    assert "services/bolus_calculator_service.py" in CHRANENE


# ── s DB ────────────────────────────────────────────────────────────────────

async def _glykemie(db, user_id, hodnota, kdy, *, zdroj="manual", smazana=False,
                    klic=None):
    from models.glucose_reading import GlucoseReading

    r = GlucoseReading(
        user_id=user_id, value=hodnota, timestamp=kdy, source=zdroj,
        is_calibration=False, is_deleted=smazana,
        idempotency_key=klic or str(uuid.uuid4()),
    )
    db.add(r)
    await db.flush()
    return r


@pytest.mark.db
async def test_b11f_csv_export_bez_smazane_rucni_2026_11_05(client, auth_headers, db, test_user):
    t = datetime.now(UTC) - timedelta(hours=2)
    await _glykemie(db, test_user.id, 12.34, t, smazana=True)
    await _glykemie(db, test_user.id, 6.78, t + timedelta(minutes=10))
    await _glykemie(db, test_user.id, 7.89, t + timedelta(minutes=20), zdroj="dexcom_share")
    resp = await client.get("/api/v1/export/csv/cgm", params={"days": 1},
                            headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert "12.34" not in resp.text, "smazaná ruční hodnota v CSV exportu"
    assert "6.78" in resp.text, "nesmazaná ruční hodnota v exportu zůstává (DK11)"
    assert "7.89" in resp.text


@pytest.mark.db
async def test_b11f_lecba_hypa_nesparuje_smazanou_rucni_2026_11_05(db, test_user):
    from routers.rescue import _find_hypo_pairing

    t = datetime.now(UTC) - timedelta(hours=1)
    await _glykemie(db, test_user.id, 3.2, t - timedelta(minutes=30), smazana=True)
    await _glykemie(db, test_user.id, 6.5, t - timedelta(minutes=20), zdroj="dexcom_share")
    assert await _find_hypo_pairing(db, test_user.id, t) is None, \
        "léčba hypa spárovaná se smazanou (chybnou) ruční hodnotou"
    # nesmazaná nízká ruční hodnota páruje dál (beze změny)
    await _glykemie(db, test_user.id, 3.4, t - timedelta(minutes=10))
    assert await _find_hypo_pairing(db, test_user.id, t) == 1
