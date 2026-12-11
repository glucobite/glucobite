"""🌐 Rada „Co s tím?" u wearable zdroje ve VŠECH jazycích appky (2026-09-10).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
``WearableSourceSpec.reconnect_hint`` je věta natvrdo **česky** a
``GET /api/v1/data-sources`` ji posílala jako ``hint`` doslova ⇒ anglicky /
slovensky mluvící uživatel viděl v „Co s tím?" češtinu. Serverová i18n vrstva
(``utils/i18n.py`` + ``locales/{cs,en}.py``) to nespraví: umí jen cs/en,
mobil neposílá ``Accept-Language`` a slovenštinu do profilu posílá jako ``en``
(``mobile/lib/main.dart``). Jediné místo, které jazyk uživatele OPRAVDU zná
a má texty pro cs/en/sk, je mobil.

ROZHODNUTÍ (⭐ varianta „server posílá KLÍČ, mobil překládá"):
  * server vedle ``hint`` (⛔ beze změny) posílá aditivní ``hint_key`` =
    ``WearableSourceSpec.reconnect_hint_key`` (``hint_key_for``),
  * mobil má text pod ``dataSourceHint<CamelCase(hint_key)>`` v
    ``mobile/lib/l10n/app_{cs,en,sk}.arb`` a klíč preferuje; větu ``hint``
    použije jen jako fallback (neznámý klíč / starší server).

CO SE TU HLÍDÁ
--------------
  1. každý zdroj v registru má radu ve VŠECH třech jazycích mobilu —
     ⛔ chybějící jazyk = padá test, ⛔ žádný tichý fallback na češtinu
     (a en/sk nesmí být jen zkopírovaná čeština),
  2. mobil ten klíč OPRAVDU mapuje (``data_source_hint_l10n.dart``) — ARB
     bez větve ve switchi by byl mrtvý text,
  3. neznámý / chybějící klíč ⇒ srozumitelný fallback, ⛔ nikdy prázdný řetězec,
  4. ⛔ ŽÁDNÁ REGRESE pro starší klient (APK 1.3.0+5 čeká na instalaci):
     ``hint`` je byte-identický s registrem a s tím, co chodilo před změnou;
     ``hint_key`` je čistě aditivní a vyplněný přesně tam, kde je ``hint``.

⭐ Pravidla psaní: ``==`` přesné hodnoty (⛔ ne ``!=`` „něco jiného než"),
``is None`` / ``is True``, test tvrdí ✅ jen o tom, co opravdu měří.
⛔ Nic tady nesahá na IOB, bolus, COB ani alarmy glykémie.

    cd backend && python -m pytest tests/test_data_sources_hint_i18n_2026_09_10.py -q
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

# Stejná pojistka jako v ``test_data_sources_2026_09_09``: ať jde soubor
# spustit i s ``--noconftest`` (bez Postgresu).
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

import pytest  # noqa: E402

from routers import data_sources as ds  # noqa: E402
from schemas.data_sources import DataSourceOut  # noqa: E402
from services import wearable_source_registry as wsr  # noqa: E402

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO = _BACKEND_DIR.parent
_L10N_DIR = _REPO / "mobile" / "lib" / "l10n"
_HINT_L10N_DART = (_REPO / "mobile" / "lib" / "presentation" / "pages" / "health"
                   / "data_source_hint_l10n.dart")

#: ⭐ Jazyky appky = jediný seznam, který tenhle test drží OPSANÝ. Nový jazyk
#: mobilu (nový ``app_xx.arb``) = vědomé rozšíření tady, ⛔ ne tichý drift.
MOBILE_LOCALES = ("cs", "en", "sk")

#: 🪤🪤 ČASOVANÁ BOMBA — OPRAVENO 18. 9. 2026
#:
#: Tohle bylo natvrdo ``datetime(2026, 9, 10, 12, 0, …)`` — tedy **den, kdy
#: se test psal**. Testovaná funkce se ale ptá na **skutečné „teď"**, a
#: rozhoduje podle stáří připojení (``pending`` → po pár dnech
#: ``never_arrived``).
#:
#: ⇒ Případ *„připojeno ⭐ včera, tedy ``pending``"* byl 10. 9. pravdivý,
#: 18. 9. už znamenal *„připojeno před 9 dny"* a stav přeskočil na
#: ``never_arrived``. Test spadl ⛔ **beze změny jediného řádku kódu**.
#:
#: ⭐⭐ *Test, který drží pravdu jen v den, kdy byl napsán, ⛔ není pojistka —
#: je to odpočet.* ⚠️ A je to horší než planý poplach: rozsvítí se ⛔ v den,
#: kdy se řeší něco úplně jiného, a vypadá jako regrese od toho, kdo zrovna
#: commitoval.
#:
#: ⇒ Kotví se na **skutečné teď**. Všechna použití níž jsou relativní
#: (``_NOW - timedelta(...)``), takže význam zůstává ⭐ doslova týž —
#: ⛔ jen přestane stárnout. ⛔ Nevracet natvrdo datum.
_NOW = datetime.now(timezone.utc)


def _arb_key_for(hint_key: str) -> str:
    """Konvence ARB klíče: ``dataSourceHint`` + CamelCase(hint_key).
    ``oura_open_app`` → ``dataSourceHintOuraOpenApp``."""
    return "dataSourceHint" + "".join(p[:1].upper() + p[1:] for p in hint_key.split("_") if p)


def _require_mobile_tree() -> None:
    """Stejný vzor jako ``test_app_error_telemetry_2026_08``: běh JEN nad
    ``backend/`` (produkční kontejner, K2 brána kopíruje jen backend) mobilní
    strom nemá ⇒ ``skip``, ⛔ ne falešná červená. ⚠️ Ale jakmile strom JE,
    chybějící jazyk nebo soubor = ``fail`` (viz ``_load_arb``)."""
    if not (_REPO / "mobile" / "lib").is_dir():
        pytest.skip("mobilní strom není v tomto checkoutu")


def _load_arb(locale: str) -> dict:
    _require_mobile_tree()
    path = _L10N_DIR / f"app_{locale}.arb"
    if not path.exists():
        pytest.fail(f"Chybí {path} — jazyk {locale!r} bez ARB souboru. "
                    f"⛔ Nepřeskakovat: bez něj by uživatel viděl češtinu.")
    return json.loads(path.read_text(encoding="utf-8"))


# ═══════════════════════════════════════════════════════════════════════════
#  1) Registr: klíč rady je u každého zdroje, neprázdný a unikátní
# ═══════════════════════════════════════════════════════════════════════════

def test_kazdy_zdroj_ma_neprazdny_hint_key_a_ceskou_vetu():
    """Věta (fallback) i klíč musí být u KAŽDÉHO zdroje — bez věty by starší
    APK nemělo co ukázat, bez klíče by novější nemělo co přeložit."""
    for spec in wsr.all_sources():
        assert isinstance(spec.reconnect_hint, str), spec.key
        assert spec.reconnect_hint.strip() == spec.reconnect_hint, spec.key
        assert spec.reconnect_hint != "", spec.key
        hk = wsr.hint_key_for(spec)
        assert isinstance(hk, str), spec.key
        assert hk != "", spec.key
        # Explicitně zadaný klíč se vrací PŘESNĚ (žádná normalizace navíc).
        assert hk == spec.reconnect_hint_key, spec.key


def test_hint_key_je_snake_case_a_unikatni_pres_registr():
    """Klíč jde do JSONu a do CamelCase konverze pro ARB — drž ho na
    ``[a-z0-9_]``; dva zdroje se stejným klíčem by sdílely jeden text."""
    keys = [wsr.hint_key_for(s) for s in wsr.all_sources()]
    for k in keys:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", k), k
    assert len(keys) == len(set(keys)), keys


def test_dnesni_klice_jsou_presne_tyto():
    """⛔ Klíč se po vydání NEPŘEJMENOVÁVÁ (starší APK by o překlad přišlo).
    Tvrdí se přesná hodnota — přejmenování = vědomá změna tady i v mobilu."""
    by_key = {s.key: wsr.hint_key_for(s) for s in wsr.all_sources()}
    assert by_key == {
        "oura": "oura_open_app",
        "garmin": "garmin_check_widget",
        "health_connect": "health_connect_pull_refresh",
    }


def test_hint_key_for_bez_klice_odvodi_srozumitelny_fallback_nikdy_prazdny():
    """Nový wearable bez ``reconnect_hint_key`` (nebo stub v testu) dostane
    ``"<key>_reconnect"`` — mobil ho nezná ⇒ ukáže větu. ⛔ Nikdy ""."""
    stub = SimpleNamespace(key="whoop", reconnect_hint_key="")
    assert wsr.hint_key_for(stub) == "whoop_reconnect"
    stub_ws = SimpleNamespace(key="whoop", reconnect_hint_key="   ")
    assert wsr.hint_key_for(stub_ws) == "whoop_reconnect"
    stub_none = SimpleNamespace(key="whoop", reconnect_hint_key=None)
    assert wsr.hint_key_for(stub_none) == "whoop_reconnect"
    # Skutečný spec bez klíče (dataclass default) — stejné pravidlo.
    real = wsr.WearableSourceSpec(
        key="whoop", label="WHOOP", device_noun="náramek WHOOP",
        detect_connected=wsr._detect_health_connect,
        count_data_days=wsr._days_health_connect,
        report_absent_items=(), report_absent_note="",
        reconnect_hint="Náramek WHOOP je připojený, ale …",
        detection_note="stub",
    )
    assert real.reconnect_hint_key == ""
    assert wsr.hint_key_for(real) == "whoop_reconnect"


# ═══════════════════════════════════════════════════════════════════════════
#  2) Mobil: každý zdroj má text ve VŠECH jazycích a klíč je namapovaný
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("locale", MOBILE_LOCALES)
def test_kazdy_zdroj_ma_text_rady_v_jazyce(locale):
    """⛔ Chybějící jazyk = padá test. Tichý fallback na češtinu je přesně ta
    chyba, kvůli které tenhle soubor vznikl."""
    arb = _load_arb(locale)
    for spec in wsr.all_sources():
        arb_key = _arb_key_for(wsr.hint_key_for(spec))
        assert arb_key in arb, (
            f"{locale}: v app_{locale}.arb chybí {arb_key!r} pro zdroj "
            f"{spec.key!r} (hint_key={wsr.hint_key_for(spec)!r})")
        text = arb[arb_key]
        assert isinstance(text, str), (locale, arb_key)
        assert text.strip() != "", (locale, arb_key)
        # ⛔ Placeholdery tu nejsou (mobil volá prostý getter) — ``{`` v textu
        # by gen-l10n vzal jako parametr a build by spadl.
        assert "{" not in text and "}" not in text, (locale, arb_key)


def test_en_a_sk_nejsou_zkopirovana_cestina():
    """„Není prázdné" by prošlo i pro Ctrl-C/Ctrl-V češtiny do en/sk — proto
    se hlídá, že jsou to tři RŮZNÉ texty."""
    arbs = {loc: _load_arb(loc) for loc in MOBILE_LOCALES}
    for spec in wsr.all_sources():
        arb_key = _arb_key_for(wsr.hint_key_for(spec))
        texts = {loc: arbs[loc][arb_key] for loc in MOBILE_LOCALES}
        assert len(set(texts.values())) == len(MOBILE_LOCALES), (spec.key, texts)


def test_ceska_veta_v_arb_je_presne_veta_z_registru():
    """cs text v mobilu = ``reconnect_hint`` ze serveru byte-po-bytu. Český
    uživatel s novým APK (klíč) i se starým (věta) tak vidí TOTÉŽ."""
    arb = _load_arb("cs")
    for spec in wsr.all_sources():
        assert arb[_arb_key_for(wsr.hint_key_for(spec))] == spec.reconnect_hint, spec.key


def test_mobil_kazdy_hint_key_opravdu_mapuje_na_arb_getter():
    """ARB bez větve ve switchi je mrtvý text — mobil by spadl na českou
    větu a nikdo by si nevšiml. Hlídá se literál klíče i název getteru
    v ``data_source_hint_l10n.dart``."""
    _require_mobile_tree()
    assert _HINT_L10N_DART.exists(), _HINT_L10N_DART
    src = _HINT_L10N_DART.read_text(encoding="utf-8")
    for spec in wsr.all_sources():
        hk = wsr.hint_key_for(spec)
        assert f"case '{hk}':" in src, f"mobil nemá větev pro hint_key {hk!r}"
        assert f"l10n.{_arb_key_for(hk)}" in src, (
            f"mobil nevolá getter {_arb_key_for(hk)!r} pro {hk!r}")


# ═══════════════════════════════════════════════════════════════════════════
#  3) Odpověď ``/data-sources``: hint_key jde SPOLU s hint, ⛔ žádná regrese
# ═══════════════════════════════════════════════════════════════════════════

def _own(key: str, connected, since=None, intent=None) -> wsr.SourceOwnership:
    return wsr.SourceOwnership(key=key, label=wsr.label_for(key), connected=connected,
                               since=since, intent=intent,
                               watch=wsr.watch_from_intent(intent))


def _stub_build(monkeypatch, *, ownership: dict, rows: dict, verdicts: dict):
    """Týž vzor jako ``test_data_sources_2026_09_09._stub_build`` — fakt,
    záměr a čerstvost se podstrčí, ``_build_response`` běží doopravdy."""
    async def _ownership(db, user_id):
        return ownership

    async def _rows(db, user_id):
        return rows

    async def _verdict(spec, db, user_id, now):
        v = tuple(verdicts.get(spec.key, (None, None)))
        return v if len(v) == 3 else (*v, None)

    monkeypatch.setattr(wsr, "user_wearable_sources", _ownership)
    monkeypatch.setattr(ds, "_intent_rows", _rows)
    monkeypatch.setattr(ds, "_freshness_verdict", _verdict)

    async def _run():
        resp = await ds._build_response(object(), 1)
        return {s.key: s for s in resp.sources}

    return _run


def _all_three(oura, garmin) -> dict:
    return {"oura": oura, "garmin": garmin, "health_connect": _own("health_connect", None)}


@pytest.mark.asyncio
async def test_stale_a_never_arrived_dostanou_hint_i_hint_key_spolu(monkeypatch):
    run = _stub_build(
        monkeypatch,
        ownership=_all_three(_own("oura", True, since=_NOW - timedelta(days=100)),
                             _own("garmin", True, since=_NOW - timedelta(days=100))),
        rows={},
        verdicts={"oura": (True, True), "garmin": (False, False)},
    )
    by_key = await run()
    assert by_key["oura"].state == "stale"
    assert by_key["oura"].hint == wsr.spec_for("oura").reconnect_hint
    assert by_key["oura"].hint_key == "oura_open_app"
    assert by_key["garmin"].state == "never_arrived"
    assert by_key["garmin"].hint == wsr.spec_for("garmin").reconnect_hint
    assert by_key["garmin"].hint_key == "garmin_check_widget"


@pytest.mark.asyncio
async def test_hint_key_je_none_presne_tam_kde_je_hint_none(monkeypatch):
    """ok / not_connected / unknown / not_used / paused / pending ⇒ obě None.
    Kontrakt: ``hint_key`` vyplněné ⟺ ``hint`` vyplněné."""
    run = _stub_build(
        monkeypatch,
        ownership={
            "oura": _own("oura", True, since=_NOW - timedelta(days=100)),          # ok
            "garmin": _own("garmin", True, since=_NOW - timedelta(days=1)),        # pending
            "health_connect": _own("health_connect", None),                        # unknown
        },
        rows={},
        verdicts={"oura": (True, False), "garmin": (False, False)},
    )
    by_key = await run()
    assert by_key["oura"].state == "ok"
    assert by_key["garmin"].state == "pending"
    assert by_key["health_connect"].state == "unknown"
    for s in by_key.values():
        assert s.hint is None, s.key
        assert s.hint_key is None, s.key

    run2 = _stub_build(
        monkeypatch,
        ownership={
            "oura": _own("oura", True, since=_NOW - timedelta(days=100), intent="dont_use"),
            "garmin": _own("garmin", True, since=_NOW - timedelta(days=100), intent="pause"),
            "health_connect": _own("health_connect", None),
        },
        rows={"oura": SimpleNamespace(intent="dont_use", set_by="user", updated_at=_NOW),
              "garmin": SimpleNamespace(intent="pause", set_by="user", updated_at=_NOW)},
        verdicts={"oura": (True, True), "garmin": (True, True)},
    )
    by_key = await run2()
    assert by_key["oura"].state == "not_used"
    assert by_key["garmin"].state == "paused"
    # Stará data u vypnutého zdroje ⛔ NESMÍ vyrobit radu — ani přes klíč.
    for k in ("oura", "garmin"):
        assert by_key[k].hint is None, k
        assert by_key[k].hint_key is None, k


@pytest.mark.asyncio
async def test_hint_key_nikdy_prazdny_retezec_v_odpovedi(monkeypatch):
    """Přes VŠECHNY stavy: ``hint_key`` je buď None, nebo neprázdný klíč
    z registru — třetí stav „přišlo prázdné" neexistuje."""
    allowed = {wsr.hint_key_for(s) for s in wsr.all_sources()}
    for verdict in ((True, True), (True, False), (False, False), (None, None)):
        run = _stub_build(
            monkeypatch,
            ownership=_all_three(_own("oura", True, since=_NOW - timedelta(days=100)),
                                 _own("garmin", True, since=_NOW - timedelta(days=100))),
            rows={},
            verdicts={"oura": verdict, "garmin": verdict},
        )
        by_key = await run()
        for s in by_key.values():
            assert s.hint_key is None or s.hint_key in allowed, (verdict, s.key, s.hint_key)
            assert s.hint_key != "", (verdict, s.key)
            assert (s.hint is None) == (s.hint_key is None), (verdict, s.key)


@pytest.mark.asyncio
async def test_starsi_klient_dostane_v_hint_presne_totez_co_pred_zmenou(monkeypatch):
    """⛔ ŽÁDNÁ REGRESE pro APK 1.3.0+5 (čte jen ``hint``): serializovaný
    JSON má všechna dosavadní pole s dosavadními hodnotami a ``hint`` je
    byte-identický s větou v registru. ``hint_key`` je navíc — nic jiného."""
    run = _stub_build(
        monkeypatch,
        ownership=_all_three(_own("oura", True, since=_NOW - timedelta(days=100)),
                             _own("garmin", False)),
        rows={},
        verdicts={"oura": (True, True)},
    )
    by_key = await run()
    payload = by_key["oura"].model_dump(mode="json")

    # Pole, která starší APK zná (kontrakt před 2026-09-10) — všechna tam jsou…
    legacy_fields = {"key", "label", "intent", "set_by", "updated_at", "connected",
                     "state", "since", "last_data_at", "receiving_anyway", "hint"}
    assert legacy_fields <= set(payload)
    # …a jediné nové pole je hint_key.
    assert set(payload) - legacy_fields == {"hint_key"}

    assert payload["hint"] == (
        "Prsten Oura je připojený, ale za sledované období nedorazila žádná "
        "data — obvykle pomůže otevřít aplikaci Oura (prsten nahrává do "
        "cloudu až po jejím otevření)."
    )
    assert payload["hint"] == wsr.spec_for("oura").reconnect_hint
    assert payload["hint_key"] == "oura_open_app"
    assert payload["state"] == "stale"

    # Bez rady (garmin not_connected) je i ve starém tvaru ``hint: null``.
    g = by_key["garmin"].model_dump(mode="json")
    assert g["state"] == "not_connected"
    assert g["hint"] is None
    assert g["hint_key"] is None


def test_schema_hint_key_je_aditivni_s_defaultem_none():
    """Kontrakt v ``schemas/data_sources.py``: pole je volitelné (starší
    volající/test, který ho nevyplní, projde) a default je ``None``."""
    out = DataSourceOut(key="oura", label="Oura Ring", state="ok")
    assert out.hint is None
    assert out.hint_key is None
    assert "hint_key" in DataSourceOut.model_fields
    assert DataSourceOut.model_fields["hint_key"].default is None


def test_veta_v_registru_zustala_cesky_a_beze_zmeny():
    """Pojistka proti „vylepšení" věty na serveru: starší APK ji ukazuje
    doslova a mobilní cs ARB ji má opsanou — změna = změna na třech místech."""
    assert wsr.spec_for("garmin").reconnect_hint == (
        "Hodinky Garmin jsou spárované, ale za sledované období nedorazila "
        "žádná data — zkontrolujte, že na hodinkách běží widget GlucoBite a "
        "telefon má připojení."
    )
    assert wsr.spec_for("health_connect").reconnect_hint == (
        "Health Connect je zapnutý, ale za sledované období nedorazila žádná "
        "data — v aplikaci GlucoBite otevřete „Přehled dat“ a potáhněte dolů."
    )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
