"""🔢 VERZE A KOMPATIBILITA v dohledu (2026-09-02).

Čtyři věci, které se tu hlídají — každá odpovídá jedné konkrétní díře:

1. ⛔ **„Nevíme" se nikdy nesmí tvářit jako „v pořádku".** Chybějící nebo
   neznámá verze je ❔, ⛔ ne ✅. Tři stavy, ne dva.
2. ⛔ **Číslo verze nesmí barvit stav platformy.** Verdikt se vykresluje jako
   `patient-flag`, ⛔ ne jako `status-badge` — `dashboard.js` odvozuje stav
   platformy právě z těch tříd a `policy.WARNING_STATES` obsahuje `unknown`.
   Telefon, který se prostě ještě neozval, ⛔ nesmí rozsvítit celou platformu.
3. ⛔ **Matice nesmí tiše zestárnout.** Čísla v `app/versions.py` se porovnávají
   s changelogy v `docs/changelog/`. Zapomenutý bump = spadlý test, ⛔ ne lživá
   obrazovka.
4. ⛔ **Vyhodnocení verze nesmí shodit render.** Kosmetický údaj nesmí být
   důvod, proč se nezobrazí stránka Pacienti.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.versions import (
    APP_COMPATIBILITY,
    BACKEND_COMPATIBILITY,
    BACKEND_VERSION_EXPECTED,
    CURRENT_APP_VERSION,
    CURRENT_WIDGET_VERSION,
    DASHBOARD_VERSION,
    WIDGET_COMPATIBILITY,
    WIDGET_VERSION_STALE_AFTER_HOURS,
    VERDICT_KNOWN_ISSUE,
    VERDICT_OK,
    VERDICT_OLDER_OK,
    VERDICT_UNKNOWN,
    app_version_verdict,
    backend_version_verdict,
    dashboard_version_verdict,
    semver_core,
    version_context,
    widget_version_verdict,
)
from tests.conftest import envelope, patient, patient_ops_data


#: admin-dashboard/tests/x.py → tests → admin-dashboard → kořen repa
_REPO_ROOT = Path(__file__).resolve().parents[2]


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⛔ TŘI STAVY: „nevíme" NENÍ „v pořádku"
# ═══════════════════════════════════════════════════════════════════════════


def test_known_current_apk_is_ok():
    """⚠️ ZÁMĚRNĚ se bere z ``CURRENT_APP_VERSION``, ⛔ ne z literálu.

    🪤 Do 7. 9. 2026 tady stálo natvrdo ``"1.0.1+2"``. Při prvním bumpu APK
    (`1.0.1+2` → `1.1.0+3`) test spadl — ⛔ ne proto, že by dohled přestal
    fungovat, ale proto, že **test znal jinou „současnou verzi" než kód**.
    ⇒ Test, který se musí ručně přepsat u každého vydání, je **šesté zrcadlo**
    téhož čísla a dřív nebo později se rozejde jako všechna ostatní.
    """
    raw = f"{CURRENT_APP_VERSION}+3"
    result = app_version_verdict(raw)
    assert result["verdict"] == VERDICT_OK, (
        f"CURRENT_APP_VERSION={CURRENT_APP_VERSION!r} nemá v APP_COMPATIBILITY "
        "řádek s verdiktem ✅. ⛔ Nejnovější APK ⛔ nesmí být ❔ ani ⚠️ — "
        "doplň mu řádek ve versions.py."
    )
    assert result["icon"] == "✅"
    assert result["reported"] == raw


def test_known_older_apk_is_warning_not_failure():
    """Známá starší APK je vlastní stav, ⛔ ne ✅ a ⛔ ne ❔.

    Rozhodnutí UX01 (audit 2026-09-23, realizace V3-E, 26. 9. 2026):
    „verdikt ‚známá závada' pro widget 1.19.0–1.21.0 a APK s popsanou závadou
    alarmové/účetní cesty; older_ok → ‚starší vydání — viz omezení'".
    ⇒ 1.0.0 nese AUD-02/03/04 (alarmová cesta, opraveno až v 1.4.0), proto už
    ⛔ „známá závada — viz omezení", ne ⚠️ „starší, ale funguje".
    """
    # UX01 (V3-E, 26. 9. 2026): 1.0.0 nese AUD-02/03/04 ⇒ „známá závada";
    # „jen starší" (⚠️ „starší vydání — viz omezení") hlídají widgetové testy níž.
    result = app_version_verdict("1.0.0+1")
    assert result["verdict"] == VERDICT_KNOWN_ISSUE
    assert result["icon"] == "⛔"
    # ⭐ Musí být napsané, CO konkrétně nepojede — ne „možná problém".
    assert "heartbeat" in result["note"].lower()


@pytest.mark.parametrize(
    "raw",
    [
        None,             # telefon se nikdy neozval → backend pole neposílá
        "",               # prázdný řetězec
        "   ",
        "nesmysl",        # nečitelné číslo
        "1.2.3.4.5",
        "9.9.9",          # budoucí APK, které matice ještě nezná
        "9.42.0+142",     # fixture hodnota z conftestu (do run5 „1.42.0+142“)
        0,                # ⛔ ani špatný typ nesmí skončit jako ✅
        [],
        {"version": "1.0.1"},
    ],
)
def test_unknown_or_missing_version_is_never_green(raw):
    """⭐⭐ NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    Falešná zelená nad chybějícím údajem je horší než přiznané „nevíme":
    přesně kvůli ní se pak hodinu hledá verze, kterou nikdo nemá.
    """
    result = app_version_verdict(raw)
    assert result["verdict"] == VERDICT_UNKNOWN
    assert result["icon"] == "❔"
    assert result["verdict"] != VERDICT_OK


def test_unknown_version_note_says_what_to_do():
    """❔ nesmí být slepá ulička — text musí říct, kam doplnit řádek."""
    note = app_version_verdict("9.9.9")["note"]
    assert "versions.py" in note and "40-VERZE-A-KOMPATIBILITA" in note


def test_build_number_and_suffix_do_not_change_the_verdict():
    """Stejně jako mobilní `AppVersionGate`: `+N` a `-dev` se do porovnání
    nedostanou (příručka 40, kap. 1.5)."""
    v = CURRENT_APP_VERSION  # ⛔ ne literál — viz test_known_current_apk_is_ok
    for raw in (v, f"{v}+2", f"{v}+99", f"{v}+2-dev"):
        assert app_version_verdict(raw)["verdict"] == VERDICT_OK, raw


def test_semver_core_parsing():
    assert semver_core("1.0.1+2") == "1.0.1"
    assert semver_core(" 1.0.1+2-dev ") == "1.0.1"
    assert semver_core("1.0") == "1.0"
    assert semver_core("nesmysl") is None
    assert semver_core(None) is None
    assert semver_core(42) is None


# ═══════════════════════════════════════════════════════════════════════════
# 2) Backend a widget: „nevíme" je pravdivá odpověď
# ═══════════════════════════════════════════════════════════════════════════


def test_backend_without_version_field_is_unknown_and_explains_deploy():
    """⭐ Starší backend verzi neposílá ⇒ ❔ je zároveň příznak „možná se
    neprovedl deploy". Text to musí říct, včetně toho, čím to ověřit."""
    result = backend_version_verdict(None)
    assert result["verdict"] == VERDICT_UNKNOWN
    assert "health/ops" in result["note"]
    assert "deploy" in result["note"]


def test_backend_expected_version_is_ok():
    result = backend_version_verdict(BACKEND_VERSION_EXPECTED)
    assert result["verdict"] == VERDICT_OK


def test_backend_unknown_version_is_unknown_not_ok():
    assert backend_version_verdict("99.0.0")["verdict"] == VERDICT_UNKNOWN
    assert backend_version_verdict("rozbite")["verdict"] == VERDICT_UNKNOWN


def test_widget_silence_is_unknown_not_ok():
    """⌚ Když se hodinky neozvaly, ⛔ nesmí to být ✅ ani ⚠️.

    🪤 Do 2026-09-07 tenhle test tvrdil *„widget svoji verzi nikam neposílá"* —
    a byla to **pravda**. Od widgetu 1.17.0 + migrace 0080 už neplatí, ale
    ⭐ chráněná vlastnost je pořád táž: **ticho ⛔ není zelená**.
    ⇒ Test se nepřepsal na „teď to funguje", ⛔ ale na to, co má platit dál.
    """
    for raw in (None, "", "   ", "nesmysl", 0, [], {"v": "1.17.0"}):
        result = widget_version_verdict(raw)
        assert result["verdict"] == VERDICT_UNKNOWN, raw
        assert "16/19" in result["note"], raw  # kde ji tester fyzicky přečte


def test_system_page_does_not_claim_the_watch_is_silent():
    """⛔⛔ `/system` ⛔ NEVIDÍ pacienty — takže o verzi widgetu ⛔ nesmí tvrdit
    ani to, že *„se hodinky neozvaly"*.

    🪤 Do 2026-09-08 tam stála přesně ta věta. ⇒ Řádek by zůstal ❔ **navždy**,
    i kdyby hodinky hlásily každých 5 minut — a **trvale ❔ nad něčím, co je
    v pořádku, je trénink ignorovat ❔**.
    ⭐ Správně: řekne, **kde** se to zjistí.
    """
    note = version_context()["widget"]["note"]
    assert "Pacienti" in note, "Musí poslat člověka tam, kde ta informace je."
    assert "neozvaly" not in note, (
        "⛔ `/system` tohle tvrdit nemůže — pacientská data tu nejsou."
    )


def test_widget_current_version_is_ok_when_fresh():
    """⭐ Čerstvě nahlášená cílová verze = ✅."""
    fresh = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result = widget_version_verdict(CURRENT_WIDGET_VERSION, fresh)
    assert result["verdict"] == VERDICT_OK, (
        f"CURRENT_WIDGET_VERSION={CURRENT_WIDGET_VERSION!r} nemá v "
        "WIDGET_COMPATIBILITY řádek s ✅. ⛔ Nejnovější widget nesmí být ❔."
    )
    assert result["reported"] == CURRENT_WIDGET_VERSION


def test_widget_stale_report_is_unknown_not_ok():
    """⭐⭐ NEJDŮLEŽITĚJŠÍ TEST WIDGETU: **verze bez stáří je past.**

    Hodinky se ozývají à 5 minut. Když poslední hlášení leží tři měsíce,
    ⛔ neznamená `1.17.0` „tohle na nich běží", ale „tohle na nich běželo
    naposledy". ⭐ Je to přesně ta chyba, kterou widget 1.17.0 opravoval sám
    u sebe (`IOB 0,0 j` bíle a bez stáří) — ⛔ nesmí se zopakovat o patro výš
    v dohledu.
    """
    stary = datetime.now(timezone.utc) - timedelta(
        hours=WIDGET_VERSION_STALE_AFTER_HOURS + 1
    )
    result = widget_version_verdict(
        CURRENT_WIDGET_VERSION, stary.isoformat().replace("+00:00", "Z")
    )
    assert result["verdict"] == VERDICT_UNKNOWN
    assert "16/19" in result["note"]


def test_widget_unknown_version_is_never_green():
    """⛔ Novější widget, který matice nezná, ⛔ nesmí být ✅ — a poznámka musí
    říct, kam doplnit řádek. ⭐ Stejné pravidlo jako u APK a backendu."""
    fresh = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result = widget_version_verdict("9.9.9", fresh)
    assert result["verdict"] == VERDICT_UNKNOWN
    assert "WIDGET_COMPATIBILITY" in result["note"]


def test_widget_older_version_is_warning_with_consequences():
    """⚠️ Starší widget = vlastní stav, ⛔ ne ✅ a ⛔ ne ⛔.
    ⭐ A poznámka musí říct, **co konkrétně nepojede** — ne „možná problém"."""
    fresh = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    result = widget_version_verdict("1.16.0", fresh)
    assert result["verdict"] == VERDICT_OLDER_OK
    assert "IOB" in result["note"]


def test_widget_missing_timestamp_does_not_fake_freshness():
    """⚠️ Chybějící stáří ⛔ neznamená „čerstvé".

    ⭐ Ale ⛔ ani „zastaralé" — o stáří prostě nevíme, a verze sama o sobě je
    pořád platná informace. ⇒ Verdikt se řídí maticí (✅ pro cílovou verzi),
    ⛔ nespadne kvůli chybějícímu razítku do ❔. 🪤 To je vědomý ústup: kdyby
    razítko chybělo systematicky, past se vrátí — proto ho hlídá backend
    (`widget_version_at` se plní ve stejném UPDATE jako `widget_version`).
    """
    result = widget_version_verdict(CURRENT_WIDGET_VERSION, None)
    assert result["verdict"] == VERDICT_OK
    assert widget_version_verdict(CURRENT_WIDGET_VERSION, "rozbite")["verdict"] == VERDICT_OK


def test_dashboard_knows_its_own_version_for_sure():
    result = dashboard_version_verdict()
    assert result["verdict"] == VERDICT_OK
    assert result["reported"] == DASHBOARD_VERSION


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⛔ Vyhodnocení verze NIKDY nevyhodí výjimku
# ═══════════════════════════════════════════════════════════════════════════


class _Hostile:
    def __str__(self):
        raise RuntimeError("nikdy nevolat")

    def strip(self):
        raise RuntimeError("nikdy nevolat")


@pytest.mark.parametrize("raw", [_Hostile(), object(), b"1.0.1", 3.14, True])
def test_verdict_never_raises(raw):
    """Kdyby vyhodnocení verze vyhodilo, přišel by dohled o celou stránku
    Pacienti — kvůli kosmetickému údaji. ⛔ To se nesmí stát."""
    assert app_version_verdict(raw)["verdict"] == VERDICT_UNKNOWN
    assert backend_version_verdict(raw)["verdict"] == VERDICT_UNKNOWN


# ═══════════════════════════════════════════════════════════════════════════
# 4) ⛔ REGRESE: číslo verze nesmí barvit stav platformy
# ═══════════════════════════════════════════════════════════════════════════


def test_verdict_never_uses_status_badge_classes():
    """`dashboard.js` počítá stav platformy z `status-badge.state-*`.
    Kdyby verdikt používal tyhle třídy, „❔ nevíme, jakou má verzi" by
    rozsvítilo celou platformu žlutě (`unknown` je ve WARNING_STATES)."""
    for verdict in (
        app_version_verdict(None),
        app_version_verdict("1.0.1+2"),
        app_version_verdict("1.0.0+1"),
        backend_version_verdict(None),
        widget_version_verdict(),
        dashboard_version_verdict(),
    ):
        assert verdict["css"].startswith("flag-"), verdict
        assert not verdict["css"].startswith("state-"), verdict

    macros = (
        _REPO_ROOT / "admin-dashboard" / "app" / "templates" / "macros.html"
    ).read_text(encoding="utf-8")
    macro_body = macros.split("{% macro version_verdict(", 1)[1].split(
        "{%- endmacro %}", 1
    )[0]
    assert "status_badge" not in macro_body and "status-badge" not in macro_body


# ═══════════════════════════════════════════════════════════════════════════
# 5) ⛔ MATICE NESMÍ TIŠE ZESTÁRNOUT — porovnání s changelogy
# ═══════════════════════════════════════════════════════════════════════════

# G-2 (19. 11. 2026): oddíl 5 (_newest_release + 5 testů proti docs/changelog) -> test_versions_soukrome_2026_11_19.py
# (soukromé changelogy, veřejný export je nenese).


def test_matrix_entries_are_well_formed():
    # ⚠️ WIDGET_COMPATIBILITY se sem přidala 10. 9. 2026 — do té doby se
    # ⛔ nekontrolovala vůbec, přestože má stejný tvar i stejné pasti.
    for table in (APP_COMPATIBILITY, BACKEND_COMPATIBILITY, WIDGET_COMPATIBILITY):
        for version, entry in table.items():
            assert semver_core(version) == version, version
            assert entry["verdict"] in {
                VERDICT_OK, VERDICT_OLDER_OK, VERDICT_KNOWN_ISSUE, VERDICT_UNKNOWN,
            }  # UX01 (V3-E, 26. 9. 2026): + VERDICT_KNOWN_ISSUE
            # ⛔ Prázdná/vágní poznámka je horší než žádná — čtenář si domyslí.
            assert len(entry["note"]) > 40, version
    assert BACKEND_VERSION_EXPECTED in BACKEND_COMPATIBILITY
    assert CURRENT_WIDGET_VERSION in WIDGET_COMPATIBILITY


def test_only_one_widget_version_is_unknown_and_it_says_why():
    """⛔⛔ ❔ v matici je **výjimka**, ⛔ ne pohodlný únik.

    ⭐ Jediné ❔ patří verzi **1.25.0**, a to z doloženého důvodu: 9. 9. 2026
    pod tím číslem vznikly **dvě různé binárky** (SHA-256 `79D538A9ABD1`
    × `3D6429DE5FB1`, ``EVIDENCE-BUILDU-WIDGET.md``) ⇒ z čísla ⛔ nejde poznat,
    co na hodinkách běží.

    🪤 Kdyby se ❔ začalo dávat i jinam („radši nic netvrdit"), obrazovka by
    přestala rozlišovat *„nevíme, protože je to opravdu nejednoznačné"*
    od *„nikdo to nedopsal"*. ⇒ Tenhle test tu výjimku **jmenuje**.
    """
    nejasne = sorted(
        v for v, e in WIDGET_COMPATIBILITY.items() if e["verdict"] == VERDICT_UNKNOWN
    )
    assert nejasne == ["1.25.0"], (
        f"❔ v WIDGET_COMPATIBILITY má být JEN u 1.25.0, ale je u {nejasne}. "
        "⭐ Buď doplň verdikt, nebo (když ❔ opravdu patří) rozšiř tenhle test "
        "i s důvodem — ⛔ nikdy ne mlčky."
    )
    note = WIDGET_COMPATIBILITY["1.25.0"]["note"]
    # ⭐ Poznámka musí říct OBOJE: proč nevíme, a co s tím na zápěstí.
    assert "1.26.0" in note, "⛔ Poznámka neříká, že řešením je nahrát 1.26.0."
    assert "10/19" in note, "⛔ Poznámka neříká, kde se to na hodinkách pozná."


# ═══════════════════════════════════════════════════════════════════════════
# 6) Vykreslení — /system a /patients
# ═══════════════════════════════════════════════════════════════════════════


def test_system_page_shows_dashboard_version(admin_client):
    page = admin_client.get("/system")
    assert page.status_code == 200
    assert DASHBOARD_VERSION in page.text
    assert "Verze součástí" in page.text


def test_system_page_admits_unknown_backend_version(admin_client):
    """Fake backend ve fixtuře pole `backend` neposílá — přesně jako build
    starší než 1.8.0. Stránka to ⛔ nesmí vydávat za „v pořádku"."""
    page = admin_client.get("/system")
    assert "Backend svoji verzi neposlal" in page.text
    assert "❔" in page.text


def test_system_page_shows_backend_version_when_backend_sends_it(fake_api, admin_client):
    fake_api.responses["/system"] = envelope(
        data={"ingest": [], "backend": {"version": BACKEND_VERSION_EXPECTED}}
    )
    page = admin_client.get("/system")
    assert BACKEND_VERSION_EXPECTED in page.text
    assert "Backend svoji verzi neposlal" not in page.text


def test_patients_page_shows_verdict_next_to_the_number(fake_api, admin_client):
    fake_api.patient_ops = envelope(
        data=patient_ops_data([
            patient(label="P-aa11bb", app={"version": "1.0.1+2", "os": "android", "os_sdk": 36}),
            patient(label="P-cc22dd", app={"version": "1.0.0+1", "os": "android", "os_sdk": 34}),
        ])
    )
    page = admin_client.get("/patients")
    assert page.status_code == 200
    assert "1.0.1+2" in page.text and "1.0.0+1" in page.text
    assert "Kompatibilita" in page.text
    # UX01 (V3-E, 26. 9. 2026): 1.0.x = ⛔ „známá závada"; štítek už
    # ⛔ neslibuje „funguje".
    assert "známá závada" in page.text
    assert "starší, ale funguje" not in page.text


def test_patients_page_admits_unknown_app_version(fake_api, admin_client):
    """Pacient bez tepu ⇒ backend `app.version` neposílá. ⛔ Nesmí to vypadat
    jako „v pořádku" ani jako pomlčka (ta se čte jako změřená nepřítomnost)."""
    fake_api.patient_ops = envelope(
        data=patient_ops_data([
            patient(
                label="P-ff99ee",
                state="unknown",
                heartbeat={"supported": False, "last_at": None, "age_seconds": None},
                app={"version": None, "os": None, "os_sdk": None},
            )
        ])
    )
    page = admin_client.get("/patients")
    assert page.status_code == 200
    assert "nedorazilo nic" in page.text
    assert "Telefon zatím serveru neposlal" in page.text


def test_version_context_has_no_patient_data():
    """⛔ Kontext verzí je čistě konfigurační — nesmí do něj protéct nic
    z pacientského řezu (stránka Pacienti nemá ani jednu glykémii)."""
    context = version_context()
    assert set(context) == {
        "dashboard_version", "dashboard", "backend_version_expected",
        "current_app_version", "current_widget_version", "widget",
    }


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
