"""⭐ Záměr uživatele u wearable zdrojů — ``user_data_sources`` + ``/api/v1/data-sources`` (2026-09-09).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Vlna „tři stavy wearables" (rozbor ``docs/ROZBOR-WEARABLES-TRI-STAVY-2026-09-09.md``)
přidala SAMOSTATNOU informaci „co uživatel se zdrojem CHCE" (``use`` /
``dont_use`` / ``pause``) vedle faktu „je připojeno". Čtyři díly od čtyř agentů:

  * A1 — model + migrace 0081 (``models/user_data_source.py``),
  * A2 — pravidla v registru (``services/wearable_source_registry.py``),
  * A3 — endpoint (``routers/data_sources.py`` + ``schemas/data_sources.py``),
  * A4 — tenhle soubor: **kontrakt mezi nimi**.

🔴 NEJDŮLEŽITĚJŠÍ, CO SE TU HLÍDÁ: **nasazení nikomu nic nezmění.** Bez řádku
v ``user_data_sources`` musí být ``watch=True`` a všechno se musí chovat jako
včera — i když migrace 0081 ještě NEDOBĚHLA (tabulka neexistuje).

⭐ Pravidla psaní (poučení z tohohle projektu):
  * assert na stav = ``==`` přesná hodnota, ⛔ nikdy ``!=`` („něco jiného než"
    projde i pro ``error`` a test je zelený nad rozbitým chováním),
  * ``is True`` / ``is False``, ⛔ ne truthiness (``watch=1`` nebo ``"no"`` by prošlo),
  * test tvrdí ✅ jen o tom, co OPRAVDU měří — co neměří, o tom mlčí.

⛔ Nic tady nesahá na IOB, bolus, COB ani alarmy glykémie — záměr u wearables
je popisná/dohledová vrstva (viz ``SourceOwnership.watch``).

ROZDĚLENÍ
---------
  * Skupiny 1–5: BEZ databáze (čistá logika, falešná session, čtení souborů).
    Běží všude — i tam, kde Postgres není.
  * Skupina 6: ``@pytest.mark.db`` — skutečný endpoint přes ``AsyncClient`` a
    testovací Postgres (fixtury z ``conftest.py``). Přeskočení: ``-m "not db"``.
  * Skupina 7: W-1 (``watch`` opravdu čtou tři čtenáři) + W-4 (``last_data_at``).
  * Skupina 8: G1 ``receiving_anyway`` — rozpor „řekl nepoužívám, ale data
    chodí" (2026-09-09, zadání majitele); 8a čistá funkce, 8b odpověď bez DB,
    8c skutečná DB včetně důkazu, že rozpor zdroj ⛔ nevrací hlídačům.

    cd backend && python -m pytest tests/test_data_sources_2026_09_09.py -q
"""
from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

# Stejná pojistka jako v ``test_dohled_wearables_tri_stavy``: ať jdou skupiny
# 1–5 spustit i s ``--noconftest`` (bez Postgresu) — importy aplikace čtou
# ``config.settings`` a ten bez těchhle proměnných nevznikne.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import CheckConstraint, func, select  # noqa: E402

from models.user import User  # noqa: E402
from models.user_data_source import (  # noqa: E402
    INTENT_VALUES,
    SET_BY_VALUES,
    UserDataSource,
)
from routers import data_sources as ds  # noqa: E402
from services import wearable_source_registry as wsr  # noqa: E402
from services.data_subject_service import OWNED_TABLES, SCOPE_USER_ID  # noqa: E402
from utils.security import hash_password  # noqa: E402

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_MIGRATION_0081 = _BACKEND_DIR / "migrations" / "versions" / "0081_user_data_sources.py"

#: Kontrakt A3 — uzavřený výčet stavů pro mobil. Držíme ho tady OPSANÝ
#: záměrně: kdyby router přidal/přejmenoval stav, musí se to změnit i tady
#: (= vědomá změna kontraktu s mobilem, ne tichý drift).
ALLOWED_STATES = frozenset({
    "ok", "stale", "never_arrived", "pending",
    "not_connected", "not_used", "paused", "unknown",
})

_NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


def _ago(**kw) -> datetime:
    return _NOW - timedelta(**kw)


# ═══════════════════════════════════════════════════════════════════════════
#  Falešná DB — fronta odpovědí v pořadí dotazů (kontrakt, ⛔ ne SQL)
#  (stejný vzor jako ``test_dohled_wearables_tri_stavy_2026_09_09``)
# ═══════════════════════════════════════════════════════════════════════════

class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows if rows is not None else []
        self._scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class _QueueDb:
    """Odpovídá z fronty v pořadí dotazů; položka ``Exception`` = spadlý dotaz."""

    def __init__(self, results):
        self._queue = list(results)
        self.calls = 0
        self.nested_enters = 0

    async def execute(self, *_args, **_kwargs):
        self.calls += 1
        if not self._queue:
            raise RuntimeError("fronta odpovědí prázdná — kód se ptá víckrát, než test čekal")
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def begin_nested(self):
        @asynccontextmanager
        async def _cm():
            self.nested_enters += 1
            yield

        return _cm()


class _BoomDb(_QueueDb):
    """Každý dotaz spadne — simulace „tabulka ještě neexistuje" (migrace nedoběhla)."""

    async def execute(self, *_args, **_kwargs):
        self.calls += 1
        raise RuntimeError('relation "user_data_sources" does not exist')


class _NoNestedBoomDb:
    """Session BEZ ``begin_nested`` (jiný typ objektu), která navíc spadne —
    registr musí zvládnout obojí bez výjimky ven."""

    async def execute(self, *_args, **_kwargs):
        raise RuntimeError("db down")


class _MustNotTouchDb:
    """⛔ Jakýkoli dotaz = chyba testu. Pro ověření, že validace běží PŘED zápisem."""

    async def execute(self, *_args, **_kwargs):
        raise AssertionError("set_source_intent sáhl na DB, ačkoli měl odmítnout vstup")


# ═══════════════════════════════════════════════════════════════════════════
# 1) Pravidlo ``watch`` — 🔴 nasazení nikomu nic nezmění
# ═══════════════════════════════════════════════════════════════════════════

def test_bez_zaznamu_se_chova_jako_dnes():
    """🔴 NEJDŮLEŽITĚJŠÍ TEST VLNY: ``intent=None`` (řádek neexistuje) ⇒ ``watch is True``.

    PROČ: po nasazení nemá NIKDO řádek v ``user_data_sources``. Kdyby se
    „nevyjádřil se" četlo jako „nechce", dohled i report by všem uživatelům
    ze dne na den umlčely Ouru/Garmin/HC — a nikdo by nevěděl proč.
    Ověřuje se OBOJÍ: samotné pravidlo i default na ``SourceOwnership``
    (starý kód, který objekt staví bez ``intent``/``watch``).
    """
    assert wsr.watch_from_intent(None) is True
    own = wsr.SourceOwnership(key="oura", label="Oura", connected=True)
    assert own.intent is None
    assert own.watch is True


def test_intent_use_znamena_watch_true():
    assert wsr.watch_from_intent(wsr.INTENT_USE) is True
    assert wsr.watch_from_intent("use") is True


def test_intent_dont_use_znamena_watch_false():
    assert wsr.watch_from_intent(wsr.INTENT_DONT_USE) is False
    assert wsr.watch_from_intent("dont_use") is False


def test_intent_pause_znamena_watch_false():
    assert wsr.watch_from_intent(wsr.INTENT_PAUSE) is False
    assert wsr.watch_from_intent("pause") is False


def test_watch_pravidlo_je_presne_intent_not_in_dont_use_pause():
    """⭐ Kontrakt A2 doslova: ``watch = intent not in ('dont_use', 'pause')``.
    Projde se každý platný záměr + ``None`` a porovná s pravidlem z kontraktu,
    ⛔ ne s tím, co si test myslí, že by mělo vyjít."""
    for intent in (None, *wsr.VALID_INTENTS):
        expected = intent not in ("dont_use", "pause")
        assert wsr.watch_from_intent(intent) is expected, intent


def test_neznamy_intent_je_fail_open_na_dnesni_chovani():
    """⚠️ Nesmysl v DB (nikdy by tam být neměl — validuje ``set_source_intent``)
    ⇒ ``True`` = dnešní chování. ⛔ Ne tiché umlčení zdroje kvůli překlepu."""
    assert wsr.watch_from_intent("whatever") is True
    assert wsr.watch_from_intent("") is True


@pytest.mark.asyncio
async def test_user_wearable_sources_bez_tabulky_zameru_dava_dnesni_vysledek():
    """🔴 Integrovaně: registr čte záměry (dotaz SPADNE — tabulka neexistuje),
    pak detekuje Ouru (token je) a Garmin (token není). Výsledek musí být
    PŘESNĚ jako před vlnou: ``connected`` z faktu, ``watch=True`` všude,
    ``intent=None`` všude. ⛔ Žádná výjimka ven.

    Pořadí dotazů (kontrakt registru): záměry → oura count → oura since →
    garmin count (HC se neptá)."""
    since = _ago(days=30)
    db = _QueueDb([
        RuntimeError('relation "user_data_sources" does not exist'),
        _Result(scalar=1),       # oura_tokens count
        _Result(scalar=since),   # oura since
        _Result(scalar=0),       # garmin aktivní device_tokens
    ])
    out = await wsr.user_wearable_sources(db, user_id=42)

    assert set(out) == set(wsr.source_keys())
    assert out["oura"].connected is True
    assert out["oura"].since == since
    assert out["garmin"].connected is False
    assert out["health_connect"].connected is None
    for key, own in out.items():
        assert own.intent is None, key
        assert own.watch is True, key
    # ⭐ Spadlý dotaz na záměry běžel ve VLASTNÍM savepointu — jinak by v
    # Postgresu zneplatnil transakci a všechny detekce za ním by spadly taky.
    assert db.nested_enters == 1


# ═══════════════════════════════════════════════════════════════════════════
# 2) Validace — klíče, záměry, původ; a dva seznamy se nesmí rozejít
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("key", ["oura", "garmin", "health_connect"])
def test_platne_klice_zdroju(key):
    assert wsr.is_valid_source_key(key) is True


@pytest.mark.parametrize("key", ["whoop", "", "GARMIN", "Oura", " garmin", "garmin "])
def test_neplatne_klice_zdroju_vcetne_velkych_pismen(key):
    """⭐ Klíče jsou case-sensitive a bez mezer: ``GARMIN`` ⛔ není ``garmin``.
    Kdyby validace klíč normalizovala, do DB by šel jiný řetězec, než jaký
    registr zná, a řádek by se při čtení tiše nepřiřadil k žádnému zdroji."""
    assert wsr.is_valid_source_key(key) is False


def test_neplatny_klic_neni_string_nepada():
    """Router dává jen ``str`` (pydantic), ale funkce nesmí spadnout ani na
    ``None``/číslo — vrací ``False``, ⛔ ne ``TypeError``."""
    assert wsr.is_valid_source_key(None) is False  # type: ignore[arg-type]
    assert wsr.is_valid_source_key(42) is False  # type: ignore[arg-type]


def test_registr_klicu_a_kontrakt_mobilu_se_shoduji():
    """Kontrakt A2/A3 jmenuje přesně tyhle tři klíče v tomhle pořadí. Změna
    pořadí = změna pořadí v appce (mobil nemá vlastní seznam)."""
    assert wsr.source_keys() == ("oura", "garmin", "health_connect")


@pytest.mark.asyncio
async def test_set_source_intent_odmitne_nesmyslny_intent_pred_zapisem():
    with pytest.raises(ValueError):
        await wsr.set_source_intent(_MustNotTouchDb(), 1, "garmin", "maybe", "user")


@pytest.mark.asyncio
async def test_set_source_intent_odmitne_nesmyslny_set_by_pred_zapisem():
    with pytest.raises(ValueError):
        await wsr.set_source_intent(_MustNotTouchDb(), 1, "garmin", "use", "robot")


@pytest.mark.asyncio
async def test_set_source_intent_odmitne_neznamy_zdroj_pred_zapisem():
    """⛔ ``whoop`` i ``GARMIN`` — do DB nesmí odejít klíč, který registr nezná
    (``source_key`` nemá v DB CHECK, tohle je JEDINÁ brána)."""
    for bad_key in ("whoop", "GARMIN", ""):
        with pytest.raises(ValueError):
            await wsr.set_source_intent(_MustNotTouchDb(), 1, bad_key, "use", "user")


def test_konstanty_zameru_a_puvodu_odpovidaji_kontraktu():
    assert wsr.VALID_INTENTS == ("use", "dont_use", "pause")
    assert wsr.VALID_SET_BY == ("user", "wizard", "system")


def _values_from_check(text: str, column: str) -> tuple[str, ...]:
    """Z textu ``<column> IN ('a', 'b')`` vytáhne ``('a', 'b')``."""
    m = re.search(rf"\b{column}\s+IN\s*\(([^)]*)\)", text)
    assert m, f"v textu chybí CHECK `{column} IN (...)`"
    return tuple(re.findall(r"'([^']*)'", m.group(1)))


def test_valid_intents_presne_odpovida_check_constraintu_migrace_0081():
    """🪤 TEST PROTI ROZEJITÍ DVOU SEZNAMŮ.

    Registr validuje záměr v Pythonu (``VALID_INTENTS``), DB ho hlídá CHECKem
    v migraci 0081. Jsou to DVA seznamy na DVOU místech a přesně takhle se už
    v tomhle projektu tiše rozjel widget a server (widget posílal metriky,
    které server neznal). Kdyby někdo přidal záměr jen do registru, router by
    ho pustil a DB by vrátila 500; kdyby jen do migrace, DB by ho brala a
    router odmítal. Proto se migrace čte JAKO TEXT a seznamy se porovnávají
    doslova (i pořadí — je to jedna definice na dvou místech).
    """
    assert _MIGRATION_0081.exists(), _MIGRATION_0081
    text = _MIGRATION_0081.read_text(encoding="utf-8")
    assert _values_from_check(text, "intent") == tuple(wsr.VALID_INTENTS)
    assert _values_from_check(text, "set_by") == tuple(wsr.VALID_SET_BY)


def test_migrace_0081_ma_spravnou_identitu_v_retezu():
    """Kontrakt A1: ``revision = "0081"``, ``down_revision = "0080"`` — jinak
    alembic buď migraci nenajde, nebo vznikne druhá hlava řetězu."""
    text = _MIGRATION_0081.read_text(encoding="utf-8")
    assert re.search(r'^revision\s*=\s*"0081"', text, re.M)
    assert re.search(r'^down_revision\s*=\s*"0080"', text, re.M)


def test_model_check_constrainty_odpovidaji_registru():
    """Třetí kopie téhož seznamu je v ORM modelu (``CheckConstraint`` +
    ``INTENT_VALUES``/``SET_BY_VALUES``) — ``Base.metadata.create_all`` v
    testech staví tabulku z NĚJ, ne z migrace. Musí sedět taky."""
    assert tuple(INTENT_VALUES) == tuple(wsr.VALID_INTENTS)
    assert tuple(SET_BY_VALUES) == tuple(wsr.VALID_SET_BY)
    checks = {c.name: str(c.sqltext)
              for c in UserDataSource.__table__.constraints
              if isinstance(c, CheckConstraint)}
    assert _values_from_check(checks["ck_user_data_sources_intent"], "intent") \
        == tuple(wsr.VALID_INTENTS)
    assert _values_from_check(checks["ck_user_data_sources_set_by"], "set_by") \
        == tuple(wsr.VALID_SET_BY)


def test_model_user_data_sources_ma_sloupce_z_kontraktu():
    """Kontrakt A1: přesně tyhle sloupce, UNIQUE(user_id, source_key), FK
    ``users`` s ON DELETE CASCADE (hard-delete účtu nesmí narazit na sirotka)."""
    table = UserDataSource.__table__
    assert table.name == "user_data_sources"
    assert set(table.columns.keys()) == {
        "id", "user_id", "source_key", "intent", "set_by", "created_at", "updated_at",
    }
    assert table.c.source_key.type.length == 32
    assert table.c.intent.type.length == 16
    assert table.c.set_by.type.length == 16
    uniques = [tuple(c.columns.keys()) for c in table.constraints
               if c.__class__.__name__ == "UniqueConstraint"]
    assert ("user_id", "source_key") in uniques
    fks = list(table.c.user_id.foreign_keys)
    assert len(fks) == 1
    assert fks[0].column.table.name == "users"
    assert (fks[0].ondelete or "").upper() == "CASCADE"


def test_klient_smi_poslat_jen_user_nebo_wizard():
    """Kontrakt A3: ``set_by`` z klienta jen ``user``/``wizard``; ``system`` si
    smí zapsat jen backend sám (odvozený záměr = odhad, klient ho tvrdit nemůže)."""
    assert tuple(ds._CLIENT_SET_BY) == ("user", "wizard")
    assert wsr.SET_BY_SYSTEM not in ds._CLIENT_SET_BY
    assert set(ds._CLIENT_SET_BY) <= set(wsr.VALID_SET_BY)


# ═══════════════════════════════════════════════════════════════════════════
# 3) ``state`` — rozhodovací strom (čistá funkce, bez DB)
# ═══════════════════════════════════════════════════════════════════════════

def _state(**kw) -> str:
    """``derive_state`` s rozumnými defaulty: připojeno, data čerstvá, bez záměru."""
    args = dict(intent=None, connected=True, since=_ago(days=30),
                ever=True, stale=False, now=_NOW)
    args.update(kw)
    return ds.derive_state(**args)


def test_vycet_stavu_routeru_je_presne_kontrakt_a3():
    assert {
        ds.STATE_OK, ds.STATE_STALE, ds.STATE_NEVER_ARRIVED, ds.STATE_PENDING,
        ds.STATE_NOT_CONNECTED, ds.STATE_NOT_USED, ds.STATE_PAUSED, ds.STATE_UNKNOWN,
    } == ALLOWED_STATES


def test_state_ok_pripojeno_a_cerstve():
    assert _state() == "ok"
    # „řekl use" a „neřekl nic" = totéž chování (SourceOwnership.watch).
    assert _state(intent="use") == "ok"


def test_state_stale_pripojeno_data_chodila_ted_stara():
    assert _state(ever=True, stale=True) == "stale"


def test_state_never_arrived_pripojeno_tyden_a_nic():
    assert _state(ever=False, since=_ago(days=8)) == "never_arrived"


def test_state_never_arrived_kdyz_nevime_odkdy():
    """Bez ``since`` nejde říct „čerstvě připojeno" ⇒ ⛔ ne ``pending``
    (to by výpadek schovalo na neurčito)."""
    assert _state(ever=False, since=None) == "never_arrived"


def test_state_pending_pripojeno_pred_chvili_a_nic():
    """Oura pošle data až po otevření své appky, Garmin widget musí uživatel
    spustit — první den ticha ⛔ není porucha."""
    assert _state(ever=False, since=_ago(days=1)) == "pending"


def test_state_pending_hranice_okna_je_ostra():
    """Kontrakt: ``(now - since) < PENDING_WINDOW``. Přesně 7 dní už je
    ``never_arrived``; vteřinu pod tím ještě ``pending``."""
    assert ds.PENDING_WINDOW == timedelta(days=7)
    assert _state(ever=False, since=_NOW - ds.PENDING_WINDOW) == "never_arrived"
    assert _state(ever=False, since=_NOW - ds.PENDING_WINDOW + timedelta(seconds=1)) == "pending"


def test_state_not_connected_fakt_nema():
    assert _state(connected=False) == "not_connected"
    # I když by freshness něco tvrdila (nesmí se počítat, ale kdyby):
    assert _state(connected=False, ever=True, stale=True) == "not_connected"


def test_state_not_used_zamer_ma_prednost_pred_faktem():
    """🔴 ``dont_use`` ⇒ ``not_used`` — ať je token v DB (odpojení data nemaže,
    uživatel nemusí vědět, jak token zrušit) nebo ne, ať data tečou, nebo ne.
    Slovo uživatele platí víc než fakt."""
    assert _state(intent="dont_use") == "not_used"
    assert _state(intent="dont_use", connected=True, ever=True, stale=True) == "not_used"
    assert _state(intent="dont_use", connected=False) == "not_used"
    assert _state(intent="dont_use", connected=None) == "not_used"
    assert _state(intent="dont_use", ever=False, since=None) == "not_used"


def test_state_paused_zamer_ted_nehlidat():
    assert _state(intent="pause") == "paused"
    # Hodinky v servisu: token je, data stará — a přesto ⛔ ne ``stale``.
    assert _state(intent="pause", ever=True, stale=True) == "paused"
    assert _state(intent="pause", connected=False) == "paused"


def test_state_unknown_kdyz_fakt_neumime_zjistit_health_connect():
    """⭐ Pravidlo tří stavů: ``connected=None`` = „NEVÍME", ⛔ ne „NEMÁ".
    Health Connect nemá token ani párování; říct ``not_connected`` by
    uživateli s fungujícím HC ukázalo CTA „Připojit"."""
    assert _state(connected=None) == "unknown"
    # ⛔ A ani data nesmí přebít: „někdy něco přiteklo" není důkaz používání.
    assert _state(connected=None, ever=True, stale=False) == "unknown"
    assert _state(connected=None, ever=False) == "unknown"


def test_state_unknown_kdyz_cerstvost_neumime_spocitat():
    """Připojeno, ale kotva čerstvosti selhala / zdroj ji neměří ⇒ ``unknown``.
    ⛔ Nikdy falešné ``ok`` (dohled by lhal zeleně), ⛔ nikdy pád."""
    assert _state(connected=True, ever=None, stale=None) == "unknown"


def test_derive_state_vzdy_vrati_stav_z_vyctu_a_nikdy_nepadne():
    """Kartézský součin vstupů: každá kombinace dá PŘESNĚ jeden stav z výčtu.
    Kdyby strom měl díru (nepokrytou větev vracející ``None``), mobil by
    dostal stav, který nezná."""
    seen = set()
    for intent in (None, "use", "dont_use", "pause", "nesmysl"):
        for connected in (True, False, None):
            for since in (None, _ago(days=1), _ago(days=30)):
                for ever in (True, False, None):
                    for stale in (True, False, None):
                        s = ds.derive_state(intent=intent, connected=connected,
                                            since=since, ever=ever, stale=stale, now=_NOW)
                        assert s in ALLOWED_STATES, (intent, connected, since, ever, stale, s)
                        seen.add(s)
    # A strom umí VŠECH osm stavů (žádný mrtvý).
    assert seen == ALLOWED_STATES


# ── 3b) Sestavení odpovědi bez DB: hint, pořadí, tvar ──────────────────────

class _RowStub(SimpleNamespace):
    """Řádek ``user_data_sources`` tak, jak ho router čte (intent/set_by/updated_at)."""


def _stub_build(monkeypatch, *, ownership: dict, rows: dict, verdicts: dict):
    """Podstrčí routeru tři vstupy (fakt, záměr, čerstvost) a vrátí volání
    ``_build_response`` + záznam, pro které zdroje se čerstvost počítala."""
    freshness_calls: list[str] = []

    async def _own(db, user_id):
        return ownership

    async def _rows(db, user_id):
        return rows

    async def _verdict(spec, db, user_id, now):
        freshness_calls.append(spec.key)
        v = tuple(verdicts.get(spec.key, (None, None)))
        # ⭐ W-4: ``_freshness_verdict`` vrací ``(ever, stale, last_data_at)``.
        # Starší testy zadávají jen ``(ever, stale)`` → kotva ``None``
        # (⛔ nedopočítávat — přesně jako router).
        return v if len(v) == 3 else (*v, None)

    monkeypatch.setattr(wsr, "user_wearable_sources", _own)
    monkeypatch.setattr(ds, "_intent_rows", _rows)
    monkeypatch.setattr(ds, "_freshness_verdict", _verdict)

    async def _run():
        resp = await ds._build_response(object(), 1)
        return {s.key: s for s in resp.sources}, [s.key for s in resp.sources]

    return _run, freshness_calls


def _own(key: str, connected, since=None, intent=None) -> wsr.SourceOwnership:
    return wsr.SourceOwnership(key=key, label=wsr.label_for(key), connected=connected,
                               since=since, intent=intent,
                               watch=wsr.watch_from_intent(intent))


@pytest.mark.asyncio
async def test_odpoved_bez_radku_vraci_vsechny_zdroje_v_poradi_registru(monkeypatch):
    """⭐ Mobil nemá vlastní seznam — odpověď JE registr: všechny klíče,
    pořadí registru, ``intent``/``set_by``/``updated_at`` = ``None`` (server
    ⛔ nedoplňuje ``use``: „nic neřekl" ≠ „řekl use")."""
    run, _ = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", False), "garmin": _own("garmin", False),
                   "health_connect": _own("health_connect", None)},
        rows={}, verdicts={},
    )
    by_key, order = await run()
    assert order == list(wsr.source_keys())
    for key in order:
        assert by_key[key].intent is None, key
        assert by_key[key].set_by is None, key
        assert by_key[key].updated_at is None, key
        assert by_key[key].label == wsr.label_for(key)
    assert by_key["oura"].state == "not_connected"
    assert by_key["garmin"].state == "not_connected"
    assert by_key["health_connect"].state == "unknown"


@pytest.mark.asyncio
async def test_dont_use_da_not_used_a_hint_is_none_i_kdyz_token_je_a_data_stoji(monkeypatch):
    """🔴 Zdroj, který uživatel NEPOUŽÍVÁ, nesmí dostat radu ani upozornění.
    Nejhorší kombinace: token v DB je, data stará — čerstvost se sice počítá
    (⭐ G1: kotva je potřeba pro ``receiving_anyway``), ale výsledek ``stale``
    ⛔ NESMÍ prosáknout do ``state`` ani do ``hint`` („Noste Garmin hodinky")."""
    run, freshness_calls = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", False),
                   "garmin": _own("garmin", True, since=_ago(days=100), intent="dont_use"),
                   "health_connect": _own("health_connect", None)},
        rows={"garmin": _RowStub(intent="dont_use", set_by="user", updated_at=_NOW)},
        verdicts={"garmin": (True, True)},
    )
    by_key, _ = await run()
    assert by_key["garmin"].state == "not_used"
    assert by_key["garmin"].hint is None
    assert by_key["garmin"].intent == "dont_use"
    assert by_key["garmin"].set_by == "user"
    assert by_key["garmin"].updated_at == _NOW
    # Fakt se NEpřepisuje záměrem — appka smí ukázat „token pořád existuje".
    assert by_key["garmin"].connected is True
    # ⭐ G1 (2026-09-09): dřív se tu tvrdilo ``not in`` („šetří se dotazem").
    # Vědomá změna kontraktu: bez kotvy rozpor „řekl ne, ale data chodí"
    # ⛔ nikdy nenajdeš. Stará data ⇒ žádný rozpor, kotva ven nejde.
    assert "garmin" in freshness_calls
    assert by_key["garmin"].receiving_anyway is False
    assert by_key["garmin"].last_data_at is None


@pytest.mark.asyncio
async def test_pause_da_paused_a_hint_is_none(monkeypatch):
    run, freshness_calls = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100), intent="pause"),
                   "garmin": _own("garmin", False),
                   "health_connect": _own("health_connect", None)},
        rows={"oura": _RowStub(intent="pause", set_by="wizard", updated_at=_NOW)},
        verdicts={"oura": (True, True)},
    )
    by_key, _ = await run()
    assert by_key["oura"].state == "paused"
    assert by_key["oura"].hint is None
    assert by_key["oura"].set_by == "wizard"
    # ⭐ G1: kotva se počítá i u ``pause`` (kvůli ``receiving_anyway``);
    # stará data ⇒ žádný rozpor.
    assert "oura" in freshness_calls
    assert by_key["oura"].receiving_anyway is False
    assert by_key["oura"].last_data_at is None


@pytest.mark.asyncio
async def test_health_connect_connected_none_je_unknown_ne_not_connected(monkeypatch):
    """⭐ „nevíme" ⛔ není „nemá" — na skutečné odpovědi, ne jen na stromu."""
    run, freshness_calls = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", False), "garmin": _own("garmin", False),
                   "health_connect": _own("health_connect", None)},
        rows={}, verdicts={},
    )
    by_key, _ = await run()
    assert by_key["health_connect"].state == "unknown"
    assert by_key["health_connect"].connected is None
    assert by_key["health_connect"].hint is None
    # Bez faktu „připojeno" se čerstvost nepočítá (stejně ji HC neměří).
    assert "health_connect" not in freshness_calls


@pytest.mark.asyncio
async def test_hint_dostanou_jen_stale_a_never_arrived_a_je_to_rada_z_registru(monkeypatch):
    """Rada JEN kde je co řešit. ``ok`` → ``None`` (šum vycvičí uživatele rady
    ignorovat); ``stale``/``never_arrived`` → přesně ``reconnect_hint`` z
    registru (⛔ žádný druhý text v routeru)."""
    run, _ = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100)),
                   "garmin": _own("garmin", True, since=_ago(days=100)),
                   "health_connect": _own("health_connect", None)},
        rows={},
        verdicts={"oura": (True, True), "garmin": (False, False)},
    )
    by_key, _ = await run()
    assert by_key["oura"].state == "stale"
    assert by_key["oura"].hint == wsr.spec_for("oura").reconnect_hint
    assert by_key["garmin"].state == "never_arrived"
    assert by_key["garmin"].hint == wsr.spec_for("garmin").reconnect_hint
    assert by_key["oura"].hint  # rada v registru není prázdná

    run_ok, _ = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100)),
                   "garmin": _own("garmin", False),
                   "health_connect": _own("health_connect", None)},
        rows={}, verdicts={"oura": (True, False)},
    )
    by_key, _ = await run_ok()
    assert by_key["oura"].state == "ok"
    assert by_key["oura"].hint is None
    assert by_key["garmin"].hint is None


@pytest.mark.asyncio
async def test_selhana_cerstvost_da_unknown_ne_ok(monkeypatch):
    """Kotva čerstvosti vrátila ``(None, None)`` (spadla / zdroj neměří) ⇒
    ``unknown``. ⛔ Ne ``ok`` — dohled nesmí lhát zeleně."""
    run, _ = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100)),
                   "garmin": _own("garmin", False),
                   "health_connect": _own("health_connect", None)},
        rows={}, verdicts={"oura": (None, None)},
    )
    by_key, _ = await run()
    assert by_key["oura"].state == "unknown"
    assert by_key["oura"].hint is None


def test_schema_odpovedi_nema_zadne_float_pole():
    """⛔ Žádná zdravotní data v odpovědi — strukturální pojistka jako u
    ``schemas/monitor_heartbeat.py``: v kontraktu není jediné ``float``."""
    from schemas import data_sources as schema
    for model in (schema.DataSourceOut, schema.DataSourceIntentIn):
        for name, field in model.model_fields.items():
            assert field.annotation is not float, f"{model.__name__}.{name}"
            assert "float" not in repr(field.annotation), f"{model.__name__}.{name}"


# ═══════════════════════════════════════════════════════════════════════════
# 4) Registr: FAIL-SAFE čtení + kompatibilita ``SourceOwnership``
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_user_source_intents_je_fail_safe_pri_spadlem_dotazu():
    """🔴 TEST BEZPEČNÉHO NASAZENÍ: nový kód + ještě nedoběhlá migrace 0081
    (tabulka neexistuje). Dotaz spadne ⇒ vrátí PŘESNĚ ``{}`` a výjimka
    ⛔ nesmí ven — registr obsluhuje report i dohled a popisná informace je
    nesmí shodit."""
    db = _BoomDb([])
    result = await wsr.user_source_intents(db, user_id=7)
    assert result == {}
    assert isinstance(result, dict)
    assert db.calls == 1


@pytest.mark.asyncio
async def test_user_source_intents_je_fail_safe_i_bez_begin_nested():
    """Session bez ``begin_nested`` (falešné/jiné session) + spadlý dotaz ⇒
    pořád ``{}``, ⛔ ne ``AttributeError`` z pokusu o savepoint."""
    assert await wsr.user_source_intents(_NoNestedBoomDb(), user_id=7) == {}


@pytest.mark.asyncio
async def test_user_source_intents_vraci_jen_existujici_radky_bez_defaultu():
    """Kontrakt A2: jen klíče, pro které řádek EXISTUJE. Server ⛔ nedoplňuje
    ``use`` — „nic neřekl" a „řekl use" jsou různé věci."""
    db = _QueueDb([_Result(rows=[("garmin", "pause"), ("oura", "dont_use")])])
    result = await wsr.user_source_intents(db, user_id=7)
    assert result == {"garmin": "pause", "oura": "dont_use"}
    assert "health_connect" not in result
    assert db.calls == 1
    assert db.nested_enters == 1  # dotaz běžel v savepointu


@pytest.mark.asyncio
async def test_user_source_intents_prazdna_tabulka_da_prazdny_dict():
    assert await wsr.user_source_intents(_QueueDb([_Result(rows=[])]), user_id=7) == {}


def test_source_ownership_nova_pole_maji_defaulty_stary_kod_funguje():
    """Kontrakt A2: ``intent``/``watch`` jsou volitelné s defaulty. Starý kód
    staví ``SourceOwnership`` bez nich (i pozičně) — musí to jít dál."""
    kw = wsr.SourceOwnership(key="garmin", label="Garmin", connected=False)
    assert kw.intent is None
    assert kw.watch is True
    assert kw.since is None

    positional = wsr.SourceOwnership("garmin", "Garmin", True)
    assert positional.intent is None
    assert positional.watch is True

    explicit = wsr.SourceOwnership(key="garmin", label="Garmin", connected=True,
                                   intent="pause", watch=False)
    assert explicit.intent == "pause"
    assert explicit.watch is False


def test_source_ownership_je_frozen():
    """Popisný objekt se předává do reportu i dohledu — nesmí ho nikdo po
    cestě přepsat (a ``watch`` je počítané, ne zadávané)."""
    own = wsr.SourceOwnership(key="garmin", label="Garmin", connected=True)
    with pytest.raises(Exception):
        own.watch = False  # type: ignore[misc]


# ═══════════════════════════════════════════════════════════════════════════
# 5) GDPR registr — export čl. 20 i výmaz
# ═══════════════════════════════════════════════════════════════════════════

def test_user_data_sources_je_v_owned_tables_export_i_hard_delete():
    """⭐ Záměr je VOLBA uživatele (ne měření, ne token) ⇒ patří do exportu
    podle čl. 20 i do výmazu. Kdyby tu řádek chyběl, hard-delete by ho sice
    smetl FK CASCADE, ale export by ho tiše vynechal — a ``OWNED_TABLES`` má
    být JEDINÝ registr (2026-08-28 se od modelů rozjel o 11 tabulek)."""
    entries = [t for t in OWNED_TABLES if t.key == "user_data_sources"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry.model is UserDataSource
    assert entry.include_in_export is True
    assert entry.include_in_hard_delete is True
    # Scope přes ``user_id`` — tabulka ho má přímo (⛔ ne přes meals apod.).
    assert entry.scope == SCOPE_USER_ID


# ═══════════════════════════════════════════════════════════════════════════
# 6) Router přes skutečnou DB (``@pytest.mark.db``)
# ═══════════════════════════════════════════════════════════════════════════

URL = "/api/v1/data-sources"
_PW_B = "IzolaceZdroju123!"


@pytest_asyncio.fixture
async def user_b(db) -> User:
    """Druhý uživatel — přímo v DB (⛔ nikdy přes /auth/register, viz conftest)."""
    u = User(
        email="ds_b@glucobite.local",
        username="ds_user_b",
        hashed_password=hash_password(_PW_B),
        is_active=True,
        is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def headers_b(client, user_b) -> dict:
    r = await client.post(
        "/api/v1/auth/login", json={"email": user_b.email, "password": _PW_B}
    )
    assert r.status_code == 200, f"login B failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _by_key(body: dict) -> dict:
    return {s["key"]: s for s in body["sources"]}


async def _rows_for(db, user_id: int) -> dict[str, UserDataSource]:
    rows = (await db.execute(
        select(UserDataSource).where(UserDataSource.user_id == user_id)
    )).scalars().all()
    return {r.source_key: r for r in rows}


@pytest.mark.db
@pytest.mark.asyncio
async def test_get_vraci_vsechny_zdroje_registru_v_poradi_i_bez_radku(
    client, db, test_user, auth_headers
):
    """Čerstvý uživatel bez řádku v ``user_data_sources`` a bez tokenů:
    všechny zdroje, pořadí registru, ``intent`` ``None`` (⛔ ne ``use``),
    stav z faktu: Oura/Garmin ``not_connected``, HC ``unknown``."""
    r = await client.get(URL, headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [s["key"] for s in body["sources"]] == list(wsr.source_keys())
    for s in body["sources"]:
        assert s["intent"] is None, s
        assert s["set_by"] is None, s
        assert s["updated_at"] is None, s
        assert s["state"] in ALLOWED_STATES, s
        assert s["hint"] is None, s
    by = _by_key(body)
    assert by["oura"]["state"] == "not_connected"
    assert by["oura"]["connected"] is False
    assert by["garmin"]["state"] == "not_connected"
    assert by["garmin"]["connected"] is False
    assert by["health_connect"]["state"] == "unknown"
    assert by["health_connect"]["connected"] is None
    # ⛔ Žádný řádek nevznikl jen tím, že se uživatel podíval.
    assert await _rows_for(db, test_user.id) == {}


@pytest.mark.db
@pytest.mark.asyncio
async def test_get_bez_prihlaseni_je_401(client, db):
    r = await client.get(URL)
    assert r.status_code == 401


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_je_castecny_garmin_nezmizi_po_zapisu_oury(
    client, db, test_user, auth_headers
):
    """🪤 TEST, KTERÝ BY BYL CHYTIL RESET PRAHŮ ALARMŮ (M3-003).
    Zápis ``oura`` nesmí smazat dřív zapsaný ``garmin`` — chybějící klíč
    ⛔ neznamená „smaž". Starší APK, které zná jen dva zdroje, jinak
    uživateli tiše shodí záměr u třetího."""
    r1 = await client.put(URL, headers=auth_headers,
                          json={"sources": [{"key": "garmin", "intent": "dont_use"}]})
    assert r1.status_code == 200, r1.text
    assert _by_key(r1.json())["garmin"]["intent"] == "dont_use"

    r2 = await client.put(URL, headers=auth_headers,
                          json={"sources": [{"key": "oura", "intent": "pause"}]})
    assert r2.status_code == 200, r2.text
    by = _by_key(r2.json())
    assert by["garmin"]["intent"] == "dont_use"   # ⛔ nezmizel
    assert by["garmin"]["state"] == "not_used"
    assert by["garmin"]["hint"] is None
    assert by["oura"]["intent"] == "pause"
    assert by["oura"]["state"] == "paused"
    assert by["oura"]["hint"] is None
    assert by["health_connect"]["intent"] is None  # nedotčeno

    # Totéž po GET (⛔ ne jen v odpovědi PUT) a v DB.
    g = await client.get(URL, headers=auth_headers)
    assert _by_key(g.json())["garmin"]["intent"] == "dont_use"
    rows = await _rows_for(db, test_user.id)
    assert set(rows) == {"garmin", "oura"}
    assert rows["garmin"].intent == "dont_use"
    assert rows["oura"].intent == "pause"


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_prazdny_seznam_je_no_op(client, db, test_user, auth_headers):
    await client.put(URL, headers=auth_headers,
                     json={"sources": [{"key": "garmin", "intent": "pause"}]})
    r = await client.put(URL, headers=auth_headers, json={"sources": []})
    assert r.status_code == 200, r.text
    assert _by_key(r.json())["garmin"]["intent"] == "pause"
    assert set(await _rows_for(db, test_user.id)) == {"garmin"}


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_je_idempotentni(client, db, test_user, auth_headers):
    """Dvakrát totéž = stejný výsledek a JEDEN řádek (upsert na
    ``(user_id, source_key)``), ⛔ ne duplicita ani 500 z UNIQUE."""
    payload = {"sources": [{"key": "garmin", "intent": "dont_use"}]}
    r1 = await client.put(URL, headers=auth_headers, json=payload)
    r2 = await client.put(URL, headers=auth_headers, json=payload)
    assert r1.status_code == 200 and r2.status_code == 200
    a, b = _by_key(r1.json())["garmin"], _by_key(r2.json())["garmin"]
    assert (a["intent"], a["set_by"], a["state"]) == ("dont_use", "user", "not_used")
    assert (b["intent"], b["set_by"], b["state"]) == ("dont_use", "user", "not_used")
    n = (await db.execute(
        select(func.count(UserDataSource.id)).where(
            UserDataSource.user_id == test_user.id,
            UserDataSource.source_key == "garmin",
        )
    )).scalar()
    assert n == 1


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_prepis_zameru_zmeni_intent_i_set_by_a_zachova_created_at(
    client, db, test_user, auth_headers
):
    """Wizard předvyplní ``pause``, uživatel později ručně změní na ``use``:
    ``intent`` i ``set_by`` se přepíšou (aktuální projev vůle), ``created_at``
    zůstává (kdy se vyjádřil poprvé) — pro studii/model je to „jak spolehlivé"."""
    uid = test_user.id
    r1 = await client.put(URL, headers=auth_headers, json={"sources": [
        {"key": "garmin", "intent": "pause", "set_by": "wizard"}]})
    assert r1.status_code == 200, r1.text
    assert _by_key(r1.json())["garmin"]["set_by"] == "wizard"
    row = (await _rows_for(db, uid))["garmin"]
    created_first = row.created_at
    assert row.set_by == "wizard"

    # ⚠️ ARTEFAKT HARNESSU, ⛔ ne chyba routeru: conftest sdílí JEDNU session
    # pro test i pro všechny requesty, takže identity mapa drží řádek z r1.
    # Upsert jde mimo ORM (INSERT … ON CONFLICT) a ``expire_on_commit=False``
    # ⇒ SELECT v odpovědi r2 by vrátil STARÝ objekt z mapy (pause/wizard),
    # i když DB už má use/user. V produkci ``get_db`` dává session per request
    # (prázdná mapa), tenhle stav tam nastat nemůže. ``expire_all`` tady
    # napodobí per-request session. (Po něm už ⛔ nesahat na ``test_user``
    # — lazy-load v async sezení = MissingGreenlet; proto ``uid`` výš.)
    db.expire_all()

    r2 = await client.put(URL, headers=auth_headers, json={"sources": [
        {"key": "garmin", "intent": "use"}]})
    assert r2.status_code == 200, r2.text
    g = _by_key(r2.json())["garmin"]
    assert g["intent"] == "use"
    assert g["set_by"] == "user"           # default ze serveru
    assert g["state"] == "not_connected"   # bez tokenu; ``use`` fakt nemění
    # Řádek je po ``expire_all`` prázdný → explicitní ``refresh`` (⛔ ne holý
    # přístup k atributu — v async sezení by lazy-load spadl).
    await db.refresh(row)
    assert row.intent == "use"
    assert row.set_by == "user"
    assert row.created_at == created_first


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_set_by_system_z_klienta_je_422_a_nic_se_nezapise(
    client, db, test_user, auth_headers
):
    r = await client.put(URL, headers=auth_headers, json={"sources": [
        {"key": "garmin", "intent": "use", "set_by": "system"}]})
    assert r.status_code == 422, r.text
    assert await _rows_for(db, test_user.id) == {}


@pytest.mark.db
@pytest.mark.asyncio
@pytest.mark.parametrize("bad_key", ["whoop", "GARMIN", "Oura"])
async def test_put_neznamy_klic_je_422_ne_500_ne_ticho(
    client, db, test_user, auth_headers, bad_key
):
    """⛔ Ne 500 (DB nemá CHECK na ``source_key`` — router je jediná brána),
    ⛔ ne tiché ignorování (uživatel by věřil, že je to uložené)."""
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": bad_key, "intent": "use"}]})
    assert r.status_code == 422, r.text
    assert await _rows_for(db, test_user.id) == {}


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_neznamy_intent_je_422(client, db, test_user, auth_headers):
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "garmin", "intent": "maybe"}]})
    assert r.status_code == 422, r.text
    assert await _rows_for(db, test_user.id) == {}


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_validace_je_atomicka_platna_polozka_pred_neplatnou_se_nezapise(
    client, db, test_user, auth_headers
):
    """Kontrakt A3: nejdřív VŠECHNO zvalidovat, pak teprve psát — 422 u druhé
    položky nesmí nechat první napůl zapsanou."""
    r = await client.put(URL, headers=auth_headers, json={"sources": [
        {"key": "garmin", "intent": "dont_use"},
        {"key": "whoop", "intent": "use"},
    ]})
    assert r.status_code == 422, r.text
    assert await _rows_for(db, test_user.id) == {}
    g = await client.get(URL, headers=auth_headers)
    assert _by_key(g.json())["garmin"]["intent"] is None


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_nezname_pole_je_422_extra_forbid(client, db, test_user, auth_headers):
    """Kontrakt z mobilu má ``extra="forbid"``: neznámé pole = 422, ⛔ ne tiché
    zahození (novější APK by posílalo pole, o kterém server neví — chceme to
    vědět hned)."""
    r = await client.put(URL, headers=auth_headers, json={"sources": [
        {"key": "garmin", "intent": "use", "watch": False}]})
    assert r.status_code == 422, r.text


@pytest.mark.db
@pytest.mark.asyncio
async def test_izolace_uzivatel_a_nevidi_a_nemeni_zamery_uzivatele_b(
    client, db, test_user, auth_headers, user_b, headers_b
):
    """Severka = multi-user. A zapíše ``dont_use``; B ho ⛔ nesmí vidět a jeho
    vlastní zápis ⛔ nesmí A přepsat. Žádný ``user_id`` z venku — jen token."""
    ra = await client.put(URL, headers=auth_headers,
                          json={"sources": [{"key": "garmin", "intent": "dont_use"}]})
    assert ra.status_code == 200, ra.text

    gb = await client.get(URL, headers=headers_b)
    assert gb.status_code == 200
    assert _by_key(gb.json())["garmin"]["intent"] is None
    assert _by_key(gb.json())["garmin"]["state"] == "not_connected"

    rb = await client.put(URL, headers=headers_b,
                          json={"sources": [{"key": "garmin", "intent": "pause"}]})
    assert rb.status_code == 200, rb.text
    assert _by_key(rb.json())["garmin"]["intent"] == "pause"

    ga = await client.get(URL, headers=auth_headers)
    assert _by_key(ga.json())["garmin"]["intent"] == "dont_use"  # ⛔ nepřepsáno

    rows_a = await _rows_for(db, test_user.id)
    rows_b = await _rows_for(db, user_b.id)
    assert (rows_a["garmin"].intent, rows_a["garmin"].user_id) == ("dont_use", test_user.id)
    assert (rows_b["garmin"].intent, rows_b["garmin"].user_id) == ("pause", user_b.id)


@pytest.mark.db
@pytest.mark.asyncio
async def test_put_odpoved_ma_stejny_tvar_jako_get(client, db, test_user, auth_headers):
    """Kontrakt A3: PUT vrací totéž co GET (mobil nemusí dělat druhý dotaz)."""
    p = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "oura", "intent": "dont_use"}]})
    g = await client.get(URL, headers=auth_headers)
    assert p.status_code == 200 and g.status_code == 200
    assert p.json() == g.json()
    assert set(p.json()["sources"][0]) == {
        "key", "label", "intent", "set_by", "updated_at", "connected", "state", "since",
        "last_data_at",  # ⭐ W-4 (2026-09-09): kdy naposledy dorazila data
        "receiving_anyway",  # ⭐ G1 (2026-09-09): „řekl ne, ale data chodí"
        "hint",
        "hint_key",  # 🌐 (2026-09-10): klíč rady pro překlad na mobilu (cs/en/sk)
    }


# ═══════════════════════════════════════════════════════════════════════════
# 7) W-1: ``watch`` OPRAVDU čtou tři čtenáři  +  W-4: ``last_data_at``
# ═══════════════════════════════════════════════════════════════════════════
# PROČ TAHLE SEKCE EXISTUJE: nezávislý audit (2026-09-09) našel, že ``watch``
# NIKDO nečetl. Uživatel s Garmin tokenem, který v appce řekl „Nepoužívám",
# dál dostával „Garmin: data nepřicházejí" (coverage + source-freshness) a
# v reportu pro lékařku měl „Připojeno, ale bez dat: hodinky Garmin" + radu.
# Přesně ten falešný poplach, který celý rozbor tří stavů rušil. Skupina 7a
# je bez DB (čistá ``build_overview``), 7b jde přes SKUTEČNOU DB a všechny
# tři čtenáře naráz — to je test, který by byl celý nález chytil.

from services import proactive_alerts_service as pas  # noqa: E402

from models.device_token import DeviceToken  # noqa: E402
from models.garmin_daily_data import GarminDailyData  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402

#: Věta, kterou ``summary_sentence`` dává, když pacient nic nepoužívá — opsaná
#: záměrně doslova: kdyby ji někdo v registru změnil, má se to tady projevit.
_SUMMARY_NOTHING = ("Pacient nepoužívá žádnou nositelnou elektroniku "
                    "(hodinky, prsten ani data z telefonu).")


# ── 7a) čistá logika ────────────────────────────────────────────────────────

def test_is_watched_none_je_hlidat_a_watch_false_je_nehlidat():
    """⭐ ``is_watched`` je JEDINÉ místo, kde se čtenáři ptají. ``None`` (zdroj
    v ownership chybí) = „nevíme" ⇒ hlídat jako dnes; ``watch=False`` ⇒ ne.
    ``is True``/``is False`` — ⛔ ne truthiness."""
    assert wsr.is_watched(None) is True
    assert wsr.is_watched(_own("garmin", True)) is True
    assert wsr.is_watched(_own("garmin", True, intent="use")) is True
    assert wsr.is_watched(_own("garmin", True, intent="dont_use")) is False
    assert wsr.is_watched(_own("garmin", True, intent="pause")) is False
    # Fakt nerozhoduje — záměr „nehlídat" platí i bez tokenu / u HC.
    assert wsr.is_watched(_own("garmin", False, intent="dont_use")) is False
    assert wsr.is_watched(_own("health_connect", None, intent="pause")) is False


def _overview(garmin_intent=None, garmin_connected=True, garmin_days=0) -> dict:
    return wsr.build_overview(
        {"oura": _own("oura", False),
         "garmin": _own("garmin", garmin_connected, since=_ago(days=200),
                        intent=garmin_intent),
         "health_connect": _own("health_connect", None)},
        {"garmin": garmin_days},
    )


def test_w1_overview_dont_use_s_tokenem_bez_dat_je_not_used_bez_rady():
    """🔴 Report: token je, za období nic, uživatel řekl „nepoužívám" ⇒
    ⚪ ``not_used``, ⛔ žádné „Připojeno, ale bez dat", ⛔ žádný ``reconnect_hint``,
    ⛔ ``any_wearable`` False. Fakt ``connected`` zůstává True (záměr fakt
    nepřepisuje, jen rozhoduje, co se ŘEKNE)."""
    ov = _overview(garmin_intent="dont_use")
    g = {s["key"]: s for s in ov["sources"]}["garmin"]
    assert g["state"] == "not_used"
    assert g["reconnect_hint"] is None
    assert g["connected"] is True
    assert g["watch"] is False
    assert g["intent"] == "dont_use"
    assert ov["connected_no_data"] == []
    assert ov["not_used"] == ["oura", "garmin", "health_connect"]
    assert ov["any_wearable"] is False
    assert ov["summary"] == _SUMMARY_NOTHING
    assert "Připojeno, ale bez dat" not in ov["summary"]


def test_w1_overview_pause_se_chova_presne_jako_dont_use():
    """⭐ Pro report je ``pause`` = ``dont_use`` (rozdíl je jen v UI mobilu).
    Porovnává se CELÝ přehled, jen ``intent`` se liší (to je vstup, ne chování)."""
    a = _overview(garmin_intent="dont_use")
    b = _overview(garmin_intent="pause")
    strip = lambda ov: {**ov, "sources": [  # noqa: E731
        {k: v for k, v in s.items() if k != "intent"} for s in ov["sources"]]}
    assert strip(a) == strip(b)
    assert {s["key"]: s["intent"] for s in b["sources"]}["garmin"] == "pause"


def test_w1_overview_bez_zaznamu_je_presne_totez_co_pred_zmenou():
    """🔴 BEZPEČNÉ NASAZENÍ: ``intent=None`` ⇒ stav = nezměněné
    ``classify_presence(connected, days)`` (pravidlo před W-1) — u tokenu bez
    dat tedy DÁL ``connected_no_data`` + rada. Totéž pro explicitní ``use``."""
    for intent in (None, "use"):
        ov = _overview(garmin_intent=intent)
        g = {s["key"]: s for s in ov["sources"]}["garmin"]
        assert g["state"] == wsr.classify_presence(True, 0) == "connected_no_data"
        assert g["reconnect_hint"] == wsr.spec_for("garmin").reconnect_hint
        assert g["watch"] is True
        assert ov["connected_no_data"] == ["garmin"]
        assert ov["any_wearable"] is True
        assert "Připojeno, ale bez dat za období: hodinky Garmin." in ov["summary"]
    # A pro každou kombinaci fakt × dny je stav bez záměru PŘESNĚ staré pravidlo.
    for connected in (True, False, None):
        for days in (0, 3):
            ov = _overview(garmin_connected=connected, garmin_days=days)
            g = {s["key"]: s for s in ov["sources"]}["garmin"]
            assert g["state"] == wsr.classify_presence(connected, days), (connected, days)


def test_w1_overview_dont_use_s_daty_v_obdobi_zustava_used():
    """Záměr říká „nehlídej", ⛔ ne „smaž, co jsi naměřil": skutečná data
    v období jsou ``used`` (stejné pravidlo, jaké ``classify_presence`` má
    pro zdroj, který uživatel mezitím odpojil). Bez rady (used ji nemá)."""
    ov = _overview(garmin_intent="dont_use", garmin_days=5)
    g = {s["key"]: s for s in ov["sources"]}["garmin"]
    assert g["state"] == "used"
    assert g["reconnect_hint"] is None
    assert ov["used"] == ["garmin"]


def test_w1_overview_nevstupuje_do_kvality_dat_kdyz_dont_use():
    """Kvalita dat počítá jen zdroje, které pacient MÁ. ``dont_use`` bez dat
    ⇒ ``not_used`` ⇒ ⛔ nevstupuje (ani 0 %, ani 100 %) ⇒ celkem ``None``."""
    ov = _overview(garmin_intent="dont_use")
    q = wsr.build_data_quality(ov, {})
    assert q["overall_pct"] is None
    assert q["sources"] == []
    # …zatímco bez záměru je token-bez-dat 0 % (má ho, nic neteklo).
    q0 = wsr.build_data_quality(_overview(), {})
    assert [s["key"] for s in q0["sources"]] == ["garmin"]
    assert q0["sources"][0]["quality_pct"] == 0.0


# ── 7b) SKUTEČNÁ DB: tři čtenáři naráz (test, který by nález chytil) ───────

FRESHNESS_URL = "/api/v1/statistics/source-freshness"


@pytest_asyncio.fixture
async def garmin_user_with_data(db, test_user):
    """Uživatel s ⭐ 200 dní starým aktivním Garmin tokenem, minutovým vzorkem
    před 3 minutami (čerstvost ``ok``) a JEDNÍM denním řádkem (dnes) — takže
    coverage bez záměru hlásí ``gap`` + ``needs_attention`` (1/14 dnů < 50 %).
    ⛔ Nic klinického: žádná glykémie, žádné dávky."""
    now = datetime.now(timezone.utc)
    token_created = now - timedelta(days=200)
    last_sample = (now - timedelta(minutes=3)).replace(microsecond=0)
    db.add(DeviceToken(jti="w1-test-garmin-token-jti", user_id=test_user.id,
                       device_type="garmin_ciq", created_at=token_created))
    db.add(GarminRealtimeReading(user_id=test_user.id, timestamp=last_sample,
                                 heart_rate=70))
    db.add(GarminDailyData(user_id=test_user.id,
                           date=pas._local_today(pas.PRAGUE_TZ), steps=1000))
    await db.flush()
    return SimpleNamespace(id=test_user.id, token_created=token_created,
                           last_sample=last_sample)


async def _read_three(client, db, headers, uid: int) -> dict:
    """Jedno čtení všech tří čtenářů: source-freshness (endpoint), coverage
    (služba, kterou volá proaktivní hlídač) a report overview (registr).
    Období reportu = [−60 d, −30 d) ⇒ 0 dnů dat ⇒ bez záměru „připojeno, bez dat"."""
    r = await client.get(FRESHNESS_URL, headers=headers)
    assert r.status_code == 200, r.text
    fresh = {s["key"]: s for s in r.json()["sources"]}
    cov = {row["source"]: row for row in await pas.compute_wearables_coverage(db, uid)}
    now = datetime.now(timezone.utc)
    ov = await wsr.build_report_overview(db, uid, now - timedelta(days=60),
                                         now - timedelta(days=30))
    return {"fresh": fresh, "cov": cov, "ov": ov,
            "ov_by_key": {s["key"]: s for s in ov["sources"]}}


@pytest.mark.db
@pytest.mark.asyncio
async def test_w1_bez_zaznamu_vsichni_tri_ctenari_vrati_presne_totez_co_pred_zmenou(
    client, db, auth_headers, garmin_user_with_data
):
    """🔴 TEST BEZPEČNÉHO NASAZENÍ. Žádný řádek v ``user_data_sources`` ⇒ všichni
    tři čtenáři dají PŘESNĚ výsledek starých pravidel (``is_configured`` /
    ``classify_coverage`` / ``classify_presence`` — nezměněné funkce):
    freshness ``ok``, coverage ``gap`` + ``needs_attention``, report
    ``connected_no_data`` + rada. (Tohle je zároveň PŘESNĚ ten falešný poplach,
    který se v dalším testu musí po ``dont_use`` ztratit.)"""
    u = garmin_user_with_data
    assert await _rows_for(db, u.id) == {}
    got = await _read_three(client, db, auth_headers, u.id)

    # source-freshness — stará pravidla: is_configured(True, ever=True) → řádek
    assert wsr.is_configured(True, True) is True
    assert list(got["fresh"]) == ["garmin"]
    g = got["fresh"]["garmin"]
    assert g["state"] == "ok"
    assert g["ever"] is True
    assert g["stale"] is False
    assert g["configured"] is True
    assert datetime.fromisoformat(g["last_ts"]) == u.last_sample

    # coverage — stará pravidla: classify_coverage(configured, ever, 1/14 dnů)
    assert list(got["cov"]) == ["garmin"]
    c = got["cov"]["garmin"]
    # (``since_days`` u ``ever=True`` nerozhoduje — větev never_arrived/pending
    #  se bere jen bez dat.)
    expected_state, expected_attention = pas.classify_coverage(
        configured=True, ever=True, coverage_pct=c["coverage_pct"],
        gap_days=c["gap_days"], since_days=None, no_attention=False)
    assert (c["state"], c["needs_attention"]) == (expected_state, expected_attention) \
        == ("gap", True)
    assert c["ever"] is True
    assert c["configured"] is True

    # report overview — stará pravidla: classify_presence(True, 0 dnů)
    og = got["ov_by_key"]["garmin"]
    assert og["state"] == wsr.classify_presence(True, 0) == "connected_no_data"
    assert og["reconnect_hint"] == wsr.spec_for("garmin").reconnect_hint
    assert og["watch"] is True
    assert og["intent"] is None
    assert got["ov"]["connected_no_data"] == ["garmin"]
    assert "Připojeno, ale bez dat za období: hodinky Garmin." in got["ov"]["summary"]


@pytest.mark.db
@pytest.mark.asyncio
async def test_w1_dont_use_s_tokenem_zmizi_z_coverage_freshness_i_reportu(
    client, db, auth_headers, garmin_user_with_data
):
    """🔴 TEST, KTERÝ BY BYL CELÝ NÁLEZ CHYTIL. Tentýž uživatel (token, čerstvá
    data, denní řádek) řekne přes SKUTEČNÝ PUT „nepoužívám" ⇒

      * source-freshness: řádek ``garmin`` ⛔ se nevrací (mobil mlčí),
      * coverage: ⛔ žádný řádek ⇒ nic k alarmu (hlídač iteruje jen to, co dostane),
      * report: ``not_used``, ⛔ žádné „Připojeno, ale bez dat", ⛔ žádná rada.

    Token v DB zůstává (odpojení nic nemaže) — a přesto ticho. Tvrdí se PŘESNÉ
    hodnoty (``==``), ⛔ ne „něco jiného než"."""
    u = garmin_user_with_data
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "garmin", "intent": "dont_use"}]})
    assert r.status_code == 200, r.text
    assert _by_key(r.json())["garmin"]["state"] == "not_used"
    # Fakt trvá: token je pořád aktivní.
    assert (await wsr.user_wearable_sources(db, u.id))["garmin"].connected is True

    got = await _read_three(client, db, auth_headers, u.id)
    assert list(got["fresh"]) == []
    assert list(got["cov"]) == []
    og = got["ov_by_key"]["garmin"]
    assert og["state"] == "not_used"
    assert og["reconnect_hint"] is None
    assert og["connected"] is True
    assert og["watch"] is False
    assert og["intent"] == "dont_use"
    assert got["ov"]["connected_no_data"] == []
    assert got["ov"]["any_wearable"] is False
    assert got["ov"]["summary"] == _SUMMARY_NOTHING


@pytest.mark.db
@pytest.mark.asyncio
async def test_w1_pause_se_chova_ve_trech_ctenarich_stejne_jako_dont_use(
    client, db, auth_headers, garmin_user_with_data
):
    """⭐ ``pause`` = ``dont_use`` pro dohled i report (rozdíl jen v UI).
    Porovnává se výstup všech tří čtenářů po ``dont_use`` a po ``pause``:
    musí být identický až na ``intent`` (vstup) v přehledu reportu."""
    u = garmin_user_with_data

    async def _set(intent: str) -> dict:
        r = await client.put(URL, headers=auth_headers,
                             json={"sources": [{"key": "garmin", "intent": intent}]})
        assert r.status_code == 200, r.text
        db.expire_all()  # týž artefakt harnessu jako u testu prepis_zameru
        got = await _read_three(client, db, auth_headers, u.id)
        got["ov"]["sources"] = [{k: v for k, v in s.items() if k != "intent"}
                                for s in got["ov"]["sources"]]
        got.pop("ov_by_key")
        return got

    a = await _set("dont_use")
    b = await _set("pause")
    assert a == b
    assert list(b["fresh"]) == []
    assert list(b["cov"]) == []
    assert {s["key"]: s["state"] for s in b["ov"]["sources"]}["garmin"] == "not_used"
    assert (await _rows_for(db, u.id))["garmin"].intent == "pause"


@pytest.mark.db
@pytest.mark.asyncio
async def test_w1_zamer_umlci_jen_ten_zdroj_ne_ostatni(
    client, db, auth_headers, garmin_user_with_data
):
    """Záměr je per zdroj: ``pause`` u OURY (kterou uživatel ani nemá) nesmí
    umlčet Garmin — ten dál hlásí přesně jako bez záměru."""
    u = garmin_user_with_data
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "oura", "intent": "pause"}]})
    assert r.status_code == 200, r.text
    got = await _read_three(client, db, auth_headers, u.id)
    assert list(got["fresh"]) == ["garmin"]
    assert got["fresh"]["garmin"]["state"] == "ok"
    assert list(got["cov"]) == ["garmin"]
    assert got["cov"]["garmin"]["state"] == "gap"
    assert got["ov_by_key"]["garmin"]["state"] == "connected_no_data"
    assert got["ov_by_key"]["oura"]["state"] == "not_used"
    assert got["ov_by_key"]["oura"]["watch"] is False


# ── 7c) W-4: ``last_data_at`` — „kdy naposledy přišla data" ≠ ``since`` ────

@pytest.mark.asyncio
async def test_w4_freshness_verdict_vraci_kotvu_jako_utc_a_bez_kotvy_none():
    """``_freshness_verdict`` → ``(ever, stale, last_data_at)``. Garmin kotva =
    jeden dotaz ``max(timestamp)``: naivní razítko ⇒ normalizované na UTC;
    ``None`` ⇒ ``(False, False, None)``; spadlý dotaz ⇒ ``(None, None, None)``."""
    spec = wsr.spec_for("garmin")
    naive = datetime(2026, 9, 9, 11, 57)  # bez tz
    ever, stale, last = await ds._freshness_verdict(spec, _QueueDb([_Result(scalar=naive)]), 1, _NOW)
    assert (ever, stale) == (True, False)
    assert last == naive.replace(tzinfo=timezone.utc)
    assert last.tzinfo is not None

    old = _NOW - timedelta(hours=5)
    ever, stale, last = await ds._freshness_verdict(spec, _QueueDb([_Result(scalar=old)]), 1, _NOW)
    assert (ever, stale, last) == (True, True, old)

    assert await ds._freshness_verdict(spec, _QueueDb([_Result(scalar=None)]), 1, _NOW) \
        == (False, False, None)
    assert await ds._freshness_verdict(spec, _BoomDb([]), 1, _NOW) == (None, None, None)
    # Zdroj bez freshness (HC) ⇒ trojice None, ⛔ bez jediného dotazu.
    assert await ds._freshness_verdict(wsr.spec_for("health_connect"), _MustNotTouchDb(), 1, _NOW) \
        == (None, None, None)


@pytest.mark.asyncio
async def test_w4_last_data_at_je_u_ok_a_stale_a_null_kdyz_kotva_chybi(monkeypatch):
    """Sestavení odpovědi: ``ok``/``stale`` nesou kotvu; ``never_arrived``
    (kotva None), selhaná čerstvost, ``not_used`` (nepočítá se) a HC ⇒ ``None``.
    ⛔ Nikdy se nedopočítává ze ``since``."""
    fresh = _ago(minutes=3)
    stale_ts = _ago(hours=6)
    run, _ = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100)),
                   "garmin": _own("garmin", True, since=_ago(days=200)),
                   "health_connect": _own("health_connect", None)},
        rows={},
        verdicts={"oura": (True, True, stale_ts), "garmin": (True, False, fresh)},
    )
    by_key, _ = await run()
    assert by_key["garmin"].state == "ok"
    assert by_key["garmin"].last_data_at == fresh
    assert by_key["oura"].state == "stale"
    assert by_key["oura"].last_data_at == stale_ts
    assert by_key["health_connect"].last_data_at is None

    run2, calls = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100)),
                   "garmin": _own("garmin", True, since=_ago(days=200), intent="dont_use"),
                   "health_connect": _own("health_connect", None)},
        rows={"garmin": _RowStub(intent="dont_use", set_by="user", updated_at=_NOW)},
        verdicts={"oura": (False, False, None), "garmin": (True, False, fresh)},
    )
    by_key, _ = await run2()
    assert by_key["oura"].state == "never_arrived"
    assert by_key["oura"].last_data_at is None
    assert by_key["oura"].since == _ago(days=100)   # since zůstává (pro never_arrived správně)
    assert by_key["garmin"].state == "not_used"
    # ⭐ G1: kotva se počítá (kvůli ``receiving_anyway``), ale ``fresh`` (před
    # 3 min) je STARŠÍ než ``updated_at`` (= _NOW) ⇒ žádný rozpor ⇒ ven ``None``.
    assert by_key["garmin"].last_data_at is None
    assert by_key["garmin"].receiving_anyway is False
    assert "garmin" in calls

    run3, _ = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", True, since=_ago(days=100)),
                   "garmin": _own("garmin", False),
                   "health_connect": _own("health_connect", None)},
        rows={}, verdicts={"oura": (None, None, None)},
    )
    by_key, _ = await run3()
    assert by_key["oura"].state == "unknown"
    assert by_key["oura"].last_data_at is None


@pytest.mark.db
@pytest.mark.asyncio
async def test_w4_last_data_at_neni_since_u_stareho_tokenu_s_cerstvymi_daty(
    client, db, auth_headers, garmin_user_with_data
):
    """🪤 PŘESNĚ TA ZÁMĚNA: token 200 dní, data před 3 min. ``since`` = vznik
    tokenu (≈200 d), ``last_data_at`` = poslední vzorek (≈3 min) — a ⛔ nejsou
    to stejné hodnoty. Mobil má na „data chodí (před X)" brát ``last_data_at``."""
    u = garmin_user_with_data
    r = await client.get(URL, headers=auth_headers)
    assert r.status_code == 200, r.text
    g = _by_key(r.json())["garmin"]
    assert g["state"] == "ok"
    since = datetime.fromisoformat(g["since"])
    last = datetime.fromisoformat(g["last_data_at"])
    assert since == u.token_created
    assert last == u.last_sample
    assert last != since
    now = datetime.now(timezone.utc)
    assert now - last < timedelta(minutes=10)
    assert now - since > timedelta(days=199)
    # Ostatní zdroje: bez kotvy ⇒ null (⛔ ne dopočítané ze ``since``).
    assert _by_key(r.json())["oura"]["last_data_at"] is None
    assert _by_key(r.json())["health_connect"]["last_data_at"] is None


# ═══════════════════════════════════════════════════════════════════════════
# 8) G1: ``receiving_anyway`` — „chodí data z Garminu, ale máte vypnuté
#    jejich používání" (2026-09-09, zadání majitele)
# ═══════════════════════════════════════════════════════════════════════════
# PROČ TAHLE SEKCE EXISTUJE: W-1 naučilo tři čtenáře mlčet, když uživatel řekl
# ``dont_use`` / ``pause``. Vznikl tím paradox: hodinky dál posílají data a
# nikdo o tom uživateli neřekne. Pravidlo pozitivní detekce: pojistka hlídá
# STAV („odpovídá si to, co jsi řekl, s tím, co se děje?"), ⛔ ne příznak
# selhání. Mlčet o rozporu = táž chyba jako falešný poplach, z druhé strany.
#
# Definice (router ``derive_receiving_anyway``):
#   receiving_anyway = intent ∈ (dont_use, pause) AND last_data_at is not None
#                      AND last_data_at > updated_at AND ⛔ ne stale
#
# 8a = čistá funkce (tabulka), 8b = sestavení odpovědi bez DB, 8c = SKUTEČNÁ
# DB včetně ověření, že rozpor ⛔ nevrátí zdroj do coverage/freshness/reportu.

from sqlalchemy import update as _sa_update  # noqa: E402

#: Práh stale pro Garmin z REGISTRU (30 min × 3 = 90 min) — ⛔ neopisovat číslo,
#: kdyby ho někdo v registru změnil, má se test přizpůsobit, ne lhát.
_GARMIN_FR = wsr.spec_for("garmin").freshness
_GARMIN_STALE_AFTER = timedelta(minutes=_GARMIN_FR.stale_factor * _GARMIN_FR.interval_min)


# ── 8a) čistá funkce ────────────────────────────────────────────────────────

def _ra(**kw) -> bool:
    """``derive_receiving_anyway`` s defaulty = ROZPOR (dont_use, volba před
    hodinou, čerstvá kotva před 3 min). Každý test vypne jednu podmínku."""
    args = dict(intent="dont_use", updated_at=_ago(hours=1),
                last_data_at=_ago(minutes=3), stale=False)
    args.update(kw)
    return ds.derive_receiving_anyway(**args)


def test_g1_rozpor_je_true_kdyz_dont_use_a_cerstva_data_po_volbe():
    """🔴 Základní případ: řekl ``dont_use`` před hodinou, poslední vzorek
    před 3 min (po volbě, čerstvý) ⇒ ``True``."""
    assert _ra() is True


def test_g1_dont_use_s_daty_STARSIMI_nez_volba_nezajeci_hned_po_klepnuti():
    """🔴 TEST, KTERÝ BRÁNÍ ZAJEČENÍ HNED PO KLEPNUTÍ NA „NEPOUŽÍVÁM".

    V DB leží data z doby PŘED volbou (uživatel hodinky nosil, teď je odkládá).
    Kotva je čerstvá (před 3 min), ale ⛔ NENÍ novější než ``updated_at``
    (volba právě teď) ⇒ ``False``. Bez podmínky ``last_data_at > updated_at``
    by appka zaječela v tu samou vteřinu, kdy uživatel klepnul."""
    assert _ra(updated_at=_NOW, last_data_at=_ago(minutes=3)) is False
    # Ostrá nerovnost: kotva PŘESNĚ v okamžiku volby ještě není „potom".
    assert _ra(updated_at=_ago(minutes=3), last_data_at=_ago(minutes=3)) is False
    # …a o vteřinu později už ano (hranice je ostrá, ⛔ žádná grace period).
    assert _ra(updated_at=_ago(minutes=3),
               last_data_at=_ago(minutes=3) + timedelta(seconds=1)) is True


def test_g1_dont_use_s_daty_po_volbe_ale_STARYMI_je_false():
    """⭐ Podmínka čerstvosti = přítomný čas. Data přišla po volbě, ale jsou
    ``stale`` ⇒ „někdy jednou přišla", ⛔ ne „chodí" ⇒ ``False``.
    ``stale=None`` (čerstvost neumíme spočítat) ⇒ taky ``False`` (netvrdit)."""
    assert _ra(stale=True) is False
    assert _ra(stale=None) is False


def test_g1_pause_se_chova_presne_jako_dont_use():
    """⭐ ``pause`` i ``dont_use`` obojí — rozlišení textu je na mobilu.
    Projde se táž tabulka podmínek pro oba záměry a výsledky musí být shodné."""
    cases = [
        dict(),                                                    # rozpor
        dict(updated_at=_NOW, last_data_at=_ago(minutes=3)),       # data před volbou
        dict(stale=True),                                          # stará data
        dict(last_data_at=None),                                   # bez kotvy
        dict(updated_at=None),                                     # bez volby (nesmysl)
    ]
    for kw in cases:
        assert _ra(intent="pause", **kw) is _ra(intent="dont_use", **kw), kw
    assert _ra(intent="pause") is True


def test_g1_use_a_none_jsou_vzdy_false():
    """⭐ U používaného zdroje rozpor ⛔ nedává smysl — data chodit MAJÍ a stav
    to říká sám (``ok``/``stale``). I s „ideálním" rozporem ⇒ ``False``.
    Neznámý intent (nesmysl v DB) = fail-open ``watch=True`` ⇒ taky ``False``."""
    assert _ra(intent="use") is False
    assert _ra(intent=None) is False
    assert _ra(intent="nesmysl") is False


def test_g1_bez_kotvy_nebo_bez_volby_je_false_a_nikdy_nepadne():
    """FAIL-SAFE: ``None`` kdekoli ⇒ ``False``; naivní datetime (falešná
    session / cizí zápis) ⇒ bere se jako UTC, ⛔ ne ``TypeError``."""
    assert _ra(last_data_at=None) is False
    assert _ra(updated_at=None) is False
    assert _ra(updated_at=None, last_data_at=None) is False
    naive_old = (_NOW - timedelta(hours=1)).replace(tzinfo=None)
    naive_new = (_NOW - timedelta(minutes=3)).replace(tzinfo=None)
    assert _ra(updated_at=naive_old, last_data_at=_ago(minutes=3)) is True
    assert _ra(updated_at=_ago(hours=1), last_data_at=naive_new) is True
    assert _ra(updated_at=naive_old, last_data_at=naive_new) is True
    assert _ra(updated_at=naive_new, last_data_at=naive_old) is False


def test_g1_non_watch_intents_jsou_presne_dont_use_a_pause():
    """Rozpor má smysl přesně u záměrů, které dávají ``watch=False`` —
    odvozeno z ``watch_from_intent``, ⛔ ne druhý opsaný seznam."""
    assert ds._NON_WATCH_INTENTS == ("dont_use", "pause")


# ── 8b) sestavení odpovědi bez DB ───────────────────────────────────────────

def _ownership_garmin(intent):
    return {"oura": _own("oura", False),
            "garmin": _own("garmin", True, since=_ago(days=200), intent=intent),
            "health_connect": _own("health_connect", None)}


@pytest.mark.asyncio
@pytest.mark.parametrize("intent,expected_state", [("dont_use", "not_used"), ("pause", "paused")])
async def test_g1_odpoved_rozpor_vyplni_last_data_at_a_state_zustava(
    monkeypatch, intent, expected_state
):
    """🔴 Rozpor v odpovědi: ``receiving_anyway is True``, ``last_data_at``
    VYPLNĚNO (mobil píše „naposledy před X"), ``state`` je pořád PŘESNĚ
    ``not_used`` / ``paused`` (⛔ žádný nový stav), ``hint`` pořád ``None``."""
    fresh = _ago(minutes=3)
    run, calls = _stub_build(
        monkeypatch,
        ownership=_ownership_garmin(intent),
        rows={"garmin": _RowStub(intent=intent, set_by="user", updated_at=_ago(hours=2))},
        verdicts={"garmin": (True, False, fresh)},
    )
    by_key, _ = await run()
    g = by_key["garmin"]
    assert g.state == expected_state
    assert g.receiving_anyway is True
    assert g.last_data_at == fresh
    assert g.hint is None
    assert g.intent == intent
    assert g.connected is True
    assert "garmin" in calls
    # Ostatní zdroje (bez záměru) — rozpor nedává smysl.
    assert by_key["oura"].receiving_anyway is False
    assert by_key["health_connect"].receiving_anyway is False


@pytest.mark.asyncio
async def test_g1_odpoved_hned_po_klepnuti_je_false_a_last_data_at_null(monkeypatch):
    """🔴 Klepnutí „Nepoužívám" právě teď (``updated_at`` = _NOW), kotva před
    3 min (PŘED volbou) ⇒ ``False`` a ``last_data_at`` ⛔ ven nejde (``None``)
    — mobil ho u ``not_used`` nekreslí a nemá se čemu divit."""
    run, _ = _stub_build(
        monkeypatch,
        ownership=_ownership_garmin("dont_use"),
        rows={"garmin": _RowStub(intent="dont_use", set_by="user", updated_at=_NOW)},
        verdicts={"garmin": (True, False, _ago(minutes=3))},
    )
    by_key, _ = await run()
    assert by_key["garmin"].state == "not_used"
    assert by_key["garmin"].receiving_anyway is False
    assert by_key["garmin"].last_data_at is None


@pytest.mark.asyncio
async def test_g1_odpoved_stara_data_po_volbe_je_false(monkeypatch):
    """Data po volbě, ale ``stale`` ⇒ ``False``, kotva ven nejde."""
    run, _ = _stub_build(
        monkeypatch,
        ownership=_ownership_garmin("pause"),
        rows={"garmin": _RowStub(intent="pause", set_by="wizard", updated_at=_ago(days=3))},
        verdicts={"garmin": (True, True, _ago(days=2))},
    )
    by_key, _ = await run()
    assert by_key["garmin"].state == "paused"
    assert by_key["garmin"].receiving_anyway is False
    assert by_key["garmin"].last_data_at is None


@pytest.mark.asyncio
async def test_g1_odpoved_use_a_bez_zameru_je_vzdy_false(monkeypatch):
    """U ``use`` / ``None`` je ``receiving_anyway`` ``False`` a ``last_data_at``
    se chová jako dřív (W-4: u ``ok`` je vyplněné)."""
    fresh = _ago(minutes=3)
    for intent in ("use", None):
        rows = ({"garmin": _RowStub(intent="use", set_by="user", updated_at=_ago(hours=2))}
                if intent else {})
        run, _ = _stub_build(
            monkeypatch, ownership=_ownership_garmin(intent), rows=rows,
            verdicts={"garmin": (True, False, fresh)},
        )
        by_key, _ = await run()
        assert by_key["garmin"].state == "ok", intent
        assert by_key["garmin"].receiving_anyway is False, intent
        assert by_key["garmin"].last_data_at == fresh, intent


@pytest.mark.asyncio
async def test_g1_odpoved_dont_use_bez_tokenu_se_kotva_pocita_a_bez_dat_je_false(monkeypatch):
    """⭐ U ``dont_use`` se kotva počítá i bez tokenu (měří se FAKT „dorazila
    data", ⛔ ne odvozenina z tokenu). Bez dat ⇒ ``False``; ``state`` z
    záměru (``not_used``), ⛔ ne ``not_connected``."""
    run, calls = _stub_build(
        monkeypatch,
        ownership={"oura": _own("oura", False),
                   "garmin": _own("garmin", False, intent="dont_use"),
                   "health_connect": _own("health_connect", None)},
        rows={"garmin": _RowStub(intent="dont_use", set_by="user", updated_at=_ago(days=3))},
        verdicts={"garmin": (False, False, None)},
    )
    by_key, _ = await run()
    assert "garmin" in calls
    assert by_key["garmin"].state == "not_used"
    assert by_key["garmin"].receiving_anyway is False
    assert by_key["garmin"].last_data_at is None


@pytest.mark.asyncio
async def test_g1_odpoved_selhana_kotva_u_dont_use_je_false_ne_pad(monkeypatch):
    """FAIL-SAFE: kotva selhala (``(None, None, None)``) ⇒ ``False``, ⛔ ne 500.
    A ``state`` je pořád ``not_used`` (⛔ ne ``unknown`` — záměr má přednost)."""
    run, _ = _stub_build(
        monkeypatch,
        ownership=_ownership_garmin("dont_use"),
        rows={"garmin": _RowStub(intent="dont_use", set_by="user", updated_at=_ago(days=3))},
        verdicts={"garmin": (None, None, None)},
    )
    by_key, _ = await run()
    assert by_key["garmin"].state == "not_used"
    assert by_key["garmin"].receiving_anyway is False
    assert by_key["garmin"].last_data_at is None


@pytest.mark.asyncio
async def test_g1_odpoved_vyjimka_ve_vypoctu_rozporu_je_false_ne_pad(monkeypatch):
    """FAIL-SAFE na úrovni sestavení: kdyby ``derive_receiving_anyway`` z
    jakéhokoli důvodu spadla, endpoint ⛔ nepadá — ``False`` + log."""
    def _boom(**_kw):
        raise RuntimeError("simulovaná chyba výpočtu rozporu")

    monkeypatch.setattr(ds, "derive_receiving_anyway", _boom)
    run, _ = _stub_build(
        monkeypatch,
        ownership=_ownership_garmin("dont_use"),
        rows={"garmin": _RowStub(intent="dont_use", set_by="user", updated_at=_ago(hours=2))},
        verdicts={"garmin": (True, False, _ago(minutes=3))},
    )
    by_key, _ = await run()
    assert by_key["garmin"].state == "not_used"
    assert by_key["garmin"].receiving_anyway is False
    assert by_key["garmin"].last_data_at is None


def test_g1_schema_receiving_anyway_je_bool_s_defaultem_false():
    """Aditivní pole: ``bool`` (⛔ ne Optional — buď rozpor JE, nebo NENÍ),
    default ``False`` ⇒ starší tvar odpovědi se nerozbije."""
    from schemas import data_sources as schema
    field = schema.DataSourceOut.model_fields["receiving_anyway"]
    assert field.annotation is bool
    assert field.default is False


# ── 8c) SKUTEČNÁ DB ─────────────────────────────────────────────────────────

async def _set_intent_updated_at(db, user_id: int, key: str, when: datetime) -> None:
    """Posune ``updated_at`` záměru (simulace „volba padla před X"). Core UPDATE
    mimo ORM ⇒ ``expire_all``, jinak by identity mapa sdílené session vrátila
    starý objekt (týž artefakt harnessu jako u testu prepis_zameru)."""
    await db.execute(
        _sa_update(UserDataSource)
        .where(UserDataSource.user_id == user_id, UserDataSource.source_key == key)
        .values(updated_at=when)
    )
    await db.flush()
    db.expire_all()


@pytest.mark.db
@pytest.mark.asyncio
async def test_g1_db_hned_po_klepnuti_na_nepouzivam_zadny_rozpor(
    client, db, auth_headers, garmin_user_with_data
):
    """🔴 SKUTEČNÝ PUT: token 200 dní, vzorek před 3 min, uživatel PRÁVĚ TEĎ
    klepne „Nepoužívám" ⇒ ``updated_at`` (teď) > vzorek ⇒ ``receiving_anyway``
    ``False``, ``last_data_at`` ``null``, ``state`` ``not_used``. ⛔ Žádné
    zaječení v tu samou vteřinu."""
    u = garmin_user_with_data
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "garmin", "intent": "dont_use"}]})
    assert r.status_code == 200, r.text
    g = _by_key(r.json())["garmin"]
    # Předpoklad testu (ať netvrdí víc, než měří): volba je novější než vzorek.
    assert datetime.fromisoformat(g["updated_at"]) > u.last_sample
    assert g["state"] == "not_used"
    assert g["receiving_anyway"] is False
    assert g["last_data_at"] is None
    # Totéž z GET.
    g2 = _by_key((await client.get(URL, headers=auth_headers)).json())["garmin"]
    assert (g2["state"], g2["receiving_anyway"], g2["last_data_at"]) == ("not_used", False, None)


@pytest.mark.db
@pytest.mark.asyncio
@pytest.mark.parametrize("intent,expected_state", [("dont_use", "not_used"), ("pause", "paused")])
async def test_g1_db_cerstva_data_po_volbe_hlasi_rozpor_ale_nevraci_zdroj_hlidacum(
    client, db, auth_headers, garmin_user_with_data, intent, expected_state
):
    """🔴 HLAVNÍ TEST G1 na skutečné DB. Volba padla před 3 h, poslední vzorek
    před 3 min (po volbě, čerstvý) ⇒

      * ``receiving_anyway is True``, ``last_data_at`` == poslední vzorek,
      * ``state`` je PŘESNĚ ``not_used`` / ``paused`` (⛔ nic nového), bez ``hint``,
      * 🔴 a přesto zdroj ⛔ NEVSTOUPÍ zpět do source-freshness, coverage ani
        reportu — rozpor je informace pro appku, ⛔ ne důvod zase hlídat.
    """
    u = garmin_user_with_data
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "garmin", "intent": intent}]})
    assert r.status_code == 200, r.text
    await _set_intent_updated_at(db, u.id, "garmin", datetime.now(timezone.utc) - timedelta(hours=3))

    g = _by_key((await client.get(URL, headers=auth_headers)).json())["garmin"]
    assert g["state"] == expected_state
    assert g["receiving_anyway"] is True
    assert datetime.fromisoformat(g["last_data_at"]) == u.last_sample
    assert datetime.fromisoformat(g["last_data_at"]) > datetime.fromisoformat(g["updated_at"])
    assert g["hint"] is None
    assert g["intent"] == intent
    assert g["connected"] is True

    # 🔴 Tři čtenáři: pořád ticho (přesné hodnoty, ⛔ ne „něco jiného než").
    got = await _read_three(client, db, auth_headers, u.id)
    assert list(got["fresh"]) == []
    assert list(got["cov"]) == []
    og = got["ov_by_key"]["garmin"]
    assert og["state"] == "not_used"
    assert og["watch"] is False
    assert og["reconnect_hint"] is None
    assert got["ov"]["connected_no_data"] == []
    assert got["ov"]["summary"] == _SUMMARY_NOTHING
    # A ``watch`` v registru se rozporem nezměnil.
    assert (await wsr.user_wearable_sources(db, u.id))["garmin"].watch is False


@pytest.mark.db
@pytest.mark.asyncio
async def test_g1_db_stara_data_po_volbe_zadny_rozpor(
    client, db, auth_headers, garmin_user_with_data
):
    """Volba před 6 h, poslední vzorek po volbě, ale starší než práh registru
    (90 min) ⇒ ``stale`` ⇒ ``False`` (minulý čas ⛔ není „chodí")."""
    u = garmin_user_with_data
    now = datetime.now(timezone.utc)
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "garmin", "intent": "dont_use"}]})
    assert r.status_code == 200, r.text
    await _set_intent_updated_at(db, u.id, "garmin", now - timedelta(hours=6))
    # Jediný vzorek posunout za práh stale (ale pořád PO volbě).
    stale_ts = (now - _GARMIN_STALE_AFTER - timedelta(minutes=30)).replace(microsecond=0)
    await db.execute(
        _sa_update(GarminRealtimeReading)
        .where(GarminRealtimeReading.user_id == u.id)
        .values(timestamp=stale_ts)
    )
    await db.flush()
    db.expire_all()

    g = _by_key((await client.get(URL, headers=auth_headers)).json())["garmin"]
    assert stale_ts > datetime.fromisoformat(g["updated_at"])   # předpoklad: po volbě
    assert g["state"] == "not_used"
    assert g["receiving_anyway"] is False
    assert g["last_data_at"] is None


@pytest.mark.db
@pytest.mark.asyncio
async def test_g1_db_use_s_cerstvymi_daty_je_false_a_ostatni_zdroje_taky(
    client, db, auth_headers, garmin_user_with_data
):
    """``use`` s čerstvými daty ⇒ ``ok`` + ``receiving_anyway False`` (rozpor
    u používaného zdroje nedává smysl); Oura/HC bez záměru ⇒ ``False``."""
    r = await client.put(URL, headers=auth_headers,
                         json={"sources": [{"key": "garmin", "intent": "use"}]})
    assert r.status_code == 200, r.text
    by = _by_key(r.json())
    assert by["garmin"]["state"] == "ok"
    assert by["garmin"]["receiving_anyway"] is False
    assert by["garmin"]["last_data_at"] is not None   # W-4 se nemění
    assert by["oura"]["receiving_anyway"] is False
    assert by["health_connect"]["receiving_anyway"] is False


@pytest.mark.db
@pytest.mark.asyncio
async def test_g1_db_cerstvy_uzivatel_bez_radku_ma_vsude_false(
    client, db, test_user, auth_headers
):
    """Bezpečné nasazení: bez řádku v ``user_data_sources`` je pole u všech
    zdrojů PŘESNĚ ``False`` (⛔ ne ``None``, ⛔ ne chybějící)."""
    r = await client.get(URL, headers=auth_headers)
    assert r.status_code == 200, r.text
    for s in r.json()["sources"]:
        assert s["receiving_anyway"] is False, s


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
