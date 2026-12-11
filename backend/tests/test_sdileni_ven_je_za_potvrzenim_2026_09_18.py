"""⚖️🔒 VYDÁNÍ ODKAZU VEN JE ZA POTVRZENÍM — ⛔ a chybějící pole ⛔ NENÍ „ne".

═══════════════════════════════════════════════════════════════════════════
⭐⭐ CO SE TU HLÍDÁ (a proč to ⛔ není jen formalita)
═══════════════════════════════════════════════════════════════════════════

``POST /export/generate`` je **jediné místo v GlucoBite, kde vzniká cesta
k datům VEN**: veřejný odkaz, který po dobu své platnosti (48 h) otevře
kdokoli, kdo ho dostane — ⛔ bez přihlášení. Přesně proto existuje: aby si
lékař zprávu otevřel.

⭐⭐ PRAVIDLO: *Souhlas se zpracováním ⛔ NENÍ souhlas se sdílením.*

⚖️ **18. 9. 2026 — změnil se NÁSTROJ, ⛔ ne to, co se hlídá.**
Do 18. 9. byla branou ``require_consent(ConsentPurpose.REPORT_SHARING)``.
Majitel rozhodl (``docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md``, otázka 5),
že se sdílení potvrzuje **pokaždé znovu** ⇒ ⛔ není to souhlas (trvalý stav),
⭐ je to **potvrzení jednorázového úkonu**. Účel byl odebrán z
``ConsentPurpose``; branou je ``_potvrzeni_sdileni``.

═══════════════════════════════════════════════════════════════════════════
🔴 TŘI STAVY, ⛔ NE DVA — tady je celé jádro
═══════════════════════════════════════════════════════════════════════════

``False`` ⇒ **422, token se ⛔ VŮBEC nezaloží**  (odmítnutí zastaví úkon)
``True``  ⇒ token + ``sharing_acknowledged_at = now``
``None``  ⇒ token + ``sharing_acknowledged_at = NULL`` ❔ (⛔ NEBLOKUJE)

⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
❔ NULL ⛔ NENÍ „nepotvrzeno". Znamená **nevíme**: token vydalo APK
≤ 1.9.0+15, které pole ⛔ neumí poslat.

🔴 PROČ ``None`` NEBLOKUJE — a proč to ⛔ není díra:
v telefonu majitele běží APK 1.9.0+15. Kdyby chybějící pole znamenalo
odmítnutí, **přestalo by dnes nasazené appce fungovat vytvoření zprávy pro
lékaře**. ⇒ V tomhle projektu má stabilita nasazené appky ⭐ vždycky
přednost. ⚠️ ⛔ Nic se tím ale ⛔ nezelená: v DB zůstane ❔ NULL a v logu
WARNING. Překlopit ``None`` na 422 se smí ⛔ teprve až staré APK dožije.

═══════════════════════════════════════════════════════════════════════════
⛔ CO TENHLE SOUBOR ⛔ NEDĚLÁ
═══════════════════════════════════════════════════════════════════════════
⛔ Netvrdí, že potvrzení nejde obejít vlastním HTTP klientem. Klient může
poslat ``true``, aniž by komukoli cokoli ukázal — ⭐ a to je **vlastnost**,
⛔ ne díra: server ⛔ nemá jak ověřit, co se stalo na displeji. Hlídá se
to, co hlídat **jde**: že se server ptá, že odmítnutí respektuje a že po
potvrzení zůstane **doklad**.
"""
import ast
import inspect
from datetime import datetime, timezone
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
_EXPORT = _BACKEND / "routers" / "export_report.py"


# ═══════════════════════════════════════════════════════════════════════════
# A — ⭐ MĚŘIDLO: brána vůbec existuje a je navázaná
# ═══════════════════════════════════════════════════════════════════════════

def _potvrzeni():
    from routers.export_report import _potvrzeni_sdileni

    return _potvrzeni_sdileni


def test_brana_existuje_a_endpoint_ji_vola():
    """🔴🔴 Cesta VEN ⛔ nesmí být bez ptaní — ⛔ ani na okamžik.

    🪤 PAST: „odebrat souhlas" a „zahodit bránu" vypadají v gitu skoro
    stejně. ⇒ Tenhle test měří **navázání**: ⛔ nestačí, že funkce
    existuje — musí se z ``generate_report`` opravdu **volat**.
    """
    strom = ast.parse(_EXPORT.read_text(encoding="utf-8"))
    generate = next(
        (u for u in ast.walk(strom)
         if isinstance(u, (ast.FunctionDef, ast.AsyncFunctionDef))
         and u.name == "generate_report"),
        None,
    )
    assert generate is not None, "⛔ `generate_report` zmizel."
    volana = {
        u.func.id for u in ast.walk(generate)
        if isinstance(u, ast.Call) and isinstance(u.func, ast.Name)
    }
    assert "_potvrzeni_sdileni" in volana, (
        "🔴🔴 `generate_report` ⛔ NEVOLÁ bránu potvrzení. Vydání veřejného "
        "odkazu na zdravotní data by tím bylo ⛔ úplně bez ptaní."
    )


def test_potvrzeni_se_pta_drive_nez_se_sahne_na_databazi():
    """⭐ **Kde** brána stojí, ⛔ ne jen že existuje.

    🪤 Kdyby se ptala až za ``db.add``/``db.execute``, vznikl by při
    odmítnutí řádek, který se pak musí uklízet — ⛔ a 422 by přišlo až po
    zápisu. ⇒ Měří se **pořadí v textu funkce**.
    """
    zdroj = inspect.getsource(
        __import__("routers.export_report", fromlist=["x"]).generate_report
    )
    kde_potvrzeni = zdroj.find("_potvrzeni_sdileni(")
    kde_db = min(
        (i for i in (zdroj.find("db.add"), zdroj.find("db.execute")) if i != -1),
        default=-1,
    )
    assert kde_potvrzeni != -1, "⛔ Brána se v těle funkce ⛔ nevolá."
    assert kde_db != -1, "⛔ Funkce nesahá na DB — měřidlo měří nad ničím."
    assert kde_potvrzeni < kde_db, (
        "🔴 Potvrzení se řeší AŽ ZA prvním dotykem databáze. ⭐ Odmítnutí "
        "musí zastavit úkon DŘÍV, než cokoli vznikne."
    )


# ═══════════════════════════════════════════════════════════════════════════
# B — 🔴 TŘI STAVY
# ═══════════════════════════════════════════════════════════════════════════

class _Telo:
    """Minimální náhrada ``ExportGenerateBody`` — ⛔ jen to, co brána čte."""

    def __init__(self, hodnota):
        self.sharing_acknowledged = hodnota
        self.exclude_sources = []


_NYNI = datetime(2026, 9, 18, 12, 0, tzinfo=timezone.utc)


def test_odmitnuti_zastavi_ukon_a_rekne_proc():
    """🔴 ``False`` ⇒ 422. ⭐ A text musí být srozumitelný člověku.

    ⚠️ Hláška ⛔ nesmí být „chyba validace" — uživatel se má dozvědět, **co
    by vzniklo** a **že to jde vzít zpět**. ⭐ Bez toho je potvrzení jen
    klikátko.
    """
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        _potvrzeni()(_Telo(False), _NYNI)
    assert exc.value.status_code == 422
    detail = str(exc.value.detail)
    assert "veřejný odkaz" in detail, (
        "⛔ Hláška neříká, že vznikne VEŘEJNÝ odkaz — pak uživatel ⛔ neví, "
        "co odmítá."
    )
    # 🔴 HISTORIE TÉHLE ASERCE (⛔ nemazat — je to poučení)
    #
    # do 19. 9.   hláška slibovala „zneplatnit v seznamu vydaných odkazů"
    #             a appka ⛔ žádný seznam neměla ⇒ **lež**.
    # 19. 9. ráno test vynucoval, že slovo „zneplatnit" tam ⛔ NENÍ.
    # 19. 9. odp.  seznam vznikl (`GET /export/tokens` + `VydaneOdkazyPage`)
    #             ⇒ slib je ⭐ pravda a smí se vrátit.
    #
    # ⭐⭐ *Test, který vynucuje nepravdivou větu, je horší než žádný test —
    # a test, který zakazuje pravdivou, je totéž obráceně.*
    assert "vyprší" in detail, (
        "⛔ Hláška neříká, že odkaz sám vyprší ⇒ člověk neví, jak dlouho "
        "data ven svítí."
    )
    assert "zneplatnit" in detail, (
        "⛔ Hláška zamlčuje, že odkaz jde zrušit dřív. ⭐ Od 19. 9. 2026 to "
        "appka UMÍ (Export → Vydané odkazy) ⇒ zamlčet to je zbytečné "
        "strašení."
    )


def test_potvrzeni_zanecha_doklad():
    """⭐⭐ *Potvrzení, po kterém ⛔ nezůstane stopa, ⛔ NENÍ potvrzení.*"""
    assert _potvrzeni()(_Telo(True), _NYNI) == _NYNI


def test_chybejici_pole_je_nevime_a_nezastavi_zpravu_pro_lekare():
    """🔴🔴 STABILITA NASAZENÉ APPKY — ⭐ tenhle test chrání telefon majitele.

    APK 1.9.0+15 pole ⛔ neposílá. ⇒ Kdyby brána chybějící pole brala jako
    odmítnutí, **přestalo by v nasazené appce fungovat vytvoření zprávy pro
    lékaře** — ⛔ a to je ztráta funkčnosti, která má tady vždycky přednost
    před čistotou.

    ⚠️ ⛔ Zelená se tím ale ⛔ nekupuje: vrací se ❔ ``None`` (na tokenu
    NULL = *nevíme*), ⛔ ne čas.
    """
    assert _potvrzeni()(_Telo(None), _NYNI) is None
    assert _potvrzeni()(None, _NYNI) is None, (
        "⛔ Požadavek ÚPLNĚ BEZ těla (dnešní APK) ⛔ nesmí spadnout — "
        "⭐ `exclude_sources` se takhle posílá běžně."
    )


def test_nevime_se_nezapise_jako_potvrzeno():
    """🪤 ⭐ POJISTKA PROTI „ZAOKROUHLENÍ" ❔ NA ✅.

    ⚠️ Nejpravděpodobnější budoucí chyba tady je jednořádková: někdo
    zjednoduší ``if potvrzeno is True`` na ``if potvrzeno``. ⇒ Doklad by pak
    vznikl z **čehokoli pravdivého** — z řetězce, z jedničky, z neprázdného
    seznamu. ⛔ A tvrdil by, že člověk potvrdil.

    ⭐ Proto se sem posílá hodnota, která je **truthy, ⛔ ale ⛔ není `True`**.
    ⚠️ ⛔ Netvrdí se tím, že takovou hodnotu někdo pošle — Pydantic by ji na
    vstupu zamítl. ⭐ Tvrdí se, že brána rozhoduje **totožností**, ⛔ ne
    pravdivostí. 🪤 Bez tohohle případu by mutace `is True` ➜ `` prošla.

    ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
    """
    assert _potvrzeni()(_Telo(None), _NYNI) is None
    assert _potvrzeni()(_Telo("ano"), _NYNI) is None, (
        "🔴 Brána bere za potvrzení cokoli pravdivého (`if potvrzeno`). "
        "⭐ Potvrzeno je ⛔ JEN `True` — všechno ostatní je ❔ *nevíme*."
    )
    assert _potvrzeni()(_Telo(1), _NYNI) is None


# ═══════════════════════════════════════════════════════════════════════════
# C — ⭐ ŘETĚZ AŽ K DOKLADU: schéma, model, migrace
# ═══════════════════════════════════════════════════════════════════════════

def test_schema_umi_vsechny_tri_stavy():
    """⛔ ``bool`` (dvě hodnoty) by ❔ *nevím* ⛔ neuměl vyjádřit."""
    from schemas.export import ExportGenerateBody

    assert ExportGenerateBody().sharing_acknowledged is None, (
        "🔴 Výchozí hodnota ⛔ není `None` ⇒ starší APK by se tvářilo, že "
        "něco potvrdilo (nebo odmítlo). ❔ Výchozí stav je *nevíme*."
    )
    assert ExportGenerateBody(sharing_acknowledged=True).sharing_acknowledged is True
    assert ExportGenerateBody(sharing_acknowledged=False).sharing_acknowledged is False


def test_telo_snese_neznama_pole_i_nadale():
    """⭐ ``extra="ignore"`` ⛔ nesmí zmizet — jinak budoucí APK shodí report.

    ⚠️ Tohle tělo je na cestě k vytvoření zprávy pro lékaře. Kdyby nové APK
    přidalo pole dřív, než ho server zná, ⛔ nesmí kvůli tomu spadnout
    generování reportu **všem**.
    """
    from schemas.export import ExportGenerateBody

    telo = ExportGenerateBody(sharing_acknowledged=True, nezname_pole="cokoli")
    assert telo.sharing_acknowledged is True


def test_model_ma_sloupec_pro_doklad():
    from models.report_token import ReportToken

    sloupec = ReportToken.__table__.columns["sharing_acknowledged_at"]
    assert sloupec.nullable is True, (
        "🔴 Sloupec je NOT NULL ⇒ token vydaný starším APK by ⛔ nešel "
        "založit. ❔ NULL musí zůstat možné — je to *nevíme*."
    )
    assert sloupec.default is None and sloupec.server_default is None, (
        "🔴🔴 Sloupec má DEFAULT ⇒ ❔ *nevíme* by se tiše změnilo v ✅ "
        "*potvrzeno* u KAŽDÉHO tokenu. ⛔ To je falešný doklad."
    )


def test_migrace_je_additivni_a_nullable():
    """⭐ Migrace ⛔ nesmí být zámek na existující data.

    ⚠️ ``NOT NULL`` nebo ``DEFAULT`` by z historických tokenů udělaly
    doklady, které ⛔ nikdo nedal.
    """
    zdroj = (
        _BACKEND / "migrations" / "versions" / "0084_report_token_sharing_ack.py"
    ).read_text(encoding="utf-8")
    assert "nullable=True" in zdroj
    assert "server_default" not in zdroj, (
        "🔴 Migrace dává sloupci server_default ⇒ vyrobila by doklad o "
        "potvrzení tam, kde ⛔ žádné nebylo."
    )
    assert "op.drop_table" not in zdroj and "op.drop_column(TABLE, COLUMN)" in zdroj


# ═══════════════════════════════════════════════════════════════════════════
# D — 🔒 CO SE ⛔ NESMÍ VRÁTIT
# ═══════════════════════════════════════════════════════════════════════════

def test_prohlizeni_reportu_zustava_bez_zamku():
    """⭐⭐ *Cestu, kterou už člověk vědomě rozdal, ⛔ nezamykej zpětně.*

    ⚠️ Lékař může mít odkaz v ruce a otevřít ho uprostřed konzultace.
    ⇒ ``/report/{token}`` ⛔ nesmí chtít potvrzení ⛔ ani souhlas. Rušit se
    dá **jmenovitě** přes ``POST /export/tokens/{id}/revoke``.
    """
    html = (_BACKEND / "routers" / "report_html.py").read_text(encoding="utf-8")
    assert "require_consent" not in html, (
        "🔴 `/report/{token}` je za souhlasem ⇒ odkaz, který lékař dostal, "
        "přestane fungovat bez varování."
    )
    assert "sharing_acknowledged" not in html, (
        "🔴 `/report/{token}` chce potvrzení při PROHLÍŽENÍ. ⛔ Potvrzuje se "
        "VYDÁNÍ odkazu, ⛔ ne jeho čtení."
    )


def test_ucel_report_sharing_se_nevratil_pokoutne():
    """🪤 Dvě pravdy téhož by se ⭐ vždycky rozešly.

    ⚠️ Kdyby vedle potvrzení znovu existoval i souhlas ``report_sharing``,
    ⛔ nikdo by nevěděl, které z nich platí — a ten bez textu by byl navíc
    právně horší než žádný.
    """
    from models.consent_purpose import CONSENT_PURPOSE_SET

    assert "report_sharing" not in CONSENT_PURPOSE_SET, (
        "🔴 Účel `report_sharing` je zpátky ve výčtu, ⛔ zatímco brána je "
        "potvrzení úkonu. ⇒ Dvě pravdy o téže věci. ⭐ Rozhodni jednu."
    )
