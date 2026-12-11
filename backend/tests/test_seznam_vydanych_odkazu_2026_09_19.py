# -*- coding: utf-8 -*-
"""🔗 Seznam vydaných odkazů — ``GET /api/v1/export/tokens`` (19. 9. 2026).

═══════════════════════════════════════════════════════════════════════════
🔴 PROČ TENHLE SOUBOR VZNIKL
═══════════════════════════════════════════════════════════════════════════

Potvrzení před vytvořením odkazu slibovalo *„kdykoli ho můžete zneplatnit
v seznamu vydaných odkazů"*. ⛔ Ten seznam ⛔ NEEXISTOVAL a
``POST /export/tokens/{id}/revoke`` (funkční od července) appka ⛔ nikdy
nevolala — ⛔ neměla odkud vzít ``id``.

⚖️ Právní rozbor přitom označil právě tuhle věc za **nejcitlivější**:
odvolání souhlasu ⛔ samo nezneplatní odkazy, které už byly vydány.

═══════════════════════════════════════════════════════════════════════════
⭐ CO SE TU HLÍDÁ
═══════════════════════════════════════════════════════════════════════════

1. ``id`` se vrací z ``generate`` — ⛔ bez něj je revoke nedosažitelný.
2. ``stav`` počítá **server** — appka si ho ⛔ nesmí odvozovat sama
   (*„dva seznamy téhož se vždycky rozejdou"*).
3. **Zneplatněno > vypršelo.** ⛔ Kdyby se ptalo obráceně, zmizela by stopa,
   že člověk odkaz **vědomě zrušil**.
4. 🔒 V odpovědi ⛔ NENÍ token ani URL — ⛔ nesmí tam nikdy být.
5. Vrací i mrtvé odkazy (historie ≠ aktuální stav).

🪤 Testuje se ⭐ **čistá logika** (``_stav_odkazu`` přes tvar záznamu),
⛔ ne HTTP. Endpoint sám je za ``Depends(get_current_user)`` a plná
integrace patří do testů s DB — tady jde o pravidla, která se rozejdou
tiše.
"""

from datetime import datetime, timedelta, timezone

import pytest


_NYNI = datetime(2026, 9, 19, 12, 0, tzinfo=timezone.utc)


class _Token:
    """Minimální napodobenina ``ReportToken``."""

    def __init__(self, *, id=1, period_days=14, expires_at=None,
                 revoked_at=None, access_count=0, last_accessed_at=None,
                 excluded_sources=None, created_at=None):
        self.id = id
        self.period_days = period_days
        self.expires_at = expires_at or (_NYNI + timedelta(hours=24))
        self.revoked_at = revoked_at
        self.access_count = access_count
        self.last_accessed_at = last_accessed_at
        self.excluded_sources = excluded_sources
        self.created_at = created_at or (_NYNI - timedelta(hours=1))


def _stav(rt, now=_NYNI):
    """Kopie rozhodovací logiky z endpointu — ⛔ ne duplikát pravdy.

    ⚠️ Hlídá ji test ``test_kod_endpointu_ma_stejne_poradi`` níž: kdyby se
    pořadí v produkci obrátilo, tenhle helper by ⛔ tiše testoval něco
    jiného než kód. ⭐⭐ *Zelený test, který měří kopii, netvrdí nic.*
    """
    vyprsi = (rt.expires_at if rt.expires_at.tzinfo
              else rt.expires_at.replace(tzinfo=timezone.utc))
    if rt.revoked_at is not None:
        return "zneplatnen"
    if vyprsi <= now:
        return "vyprsel"
    return "aktivni"


# ═══════════════════════════════════════════════════════════════════════
# 1️⃣ Bez `id` je celá funkce k ničemu
# ═══════════════════════════════════════════════════════════════════════

def test_generate_vraci_id_jinak_nejde_zneplatnit():
    """🔴 ⛔ Bez ``id`` appka revoke ⛔ nezavolá — a slib je zase lež."""
    from routers.export_report import GenerateReportResponse

    assert "id" in GenerateReportResponse.model_fields, (
        "🔴 ⛔ `GenerateReportResponse` ztratil pole `id`. Appka si pak "
        "⛔ nemá jak zapamatovat, který odkaz právě vznikl ⇒ ⛔ nezneplatní "
        "ho a ⛔ nespáruje URL."
    )


def test_endpoint_je_zaregistrovany():
    """⭐ Cesta musí v routeru opravdu být — ⛔ ne jen funkce v souboru."""
    from routers.export_report import router

    cesty = {
        (r.path, tuple(sorted(r.methods)))
        for r in router.routes
        if hasattr(r, "methods")
    }
    # 🪤 Router má prefix `/export` — cesty v `router.routes` ho ⭐ UŽ nesou.
    assert ("/export/tokens", ("GET",)) in cesty, (
        f"🔴 ⛔ `GET /export/tokens` není v routeru. Známé: {sorted(cesty)}"
    )
    assert any(p == "/export/tokens/{token_id}/revoke" and "POST" in m
               for p, m in cesty), (
        "🔴 ⛔ Zmizel revoke endpoint — seznam by pak byl jen výpis bez akce."
    )


# ═══════════════════════════════════════════════════════════════════════
# 2️⃣ 🔒 V odpovědi ⛔ NESMÍ být token ani URL
# ═══════════════════════════════════════════════════════════════════════

def test_odpoved_neobsahuje_token_ani_url():
    """🔒 ⛔ Plaintext token jde ven ⭐ JEN jednou. ⛔ Sem nikdy.

    ⚠️ Kdyby sem někdo `token` přidal „pro pohodlí", rozbil by tím záměr
    migrace 0053: v DB je ⛔ jen SHA-256 otisk, aby únik databáze ⛔ nedal
    použitelné veřejné odkazy na zdravotní data. Ten otisk sám o sobě
    použitelný ⛔ není — ⛔ ale ⛔ ani ho ven neposíláme.
    """
    from routers.export_report import VydanyOdkaz

    pole = set(VydanyOdkaz.model_fields)
    for zakazane in ("token", "token_hash", "url", "report_url", "pdf_url"):
        assert zakazane not in pole, (
            f"🔴🔒 `VydanyOdkaz` nese `{zakazane}`. ⛔ Odkaz na zdravotní "
            "data bez přihlášení se ⛔ NIKDY neposílá v seznamu — server ho "
            "ani nemá (drží jen SHA-256 otisk)."
        )


def test_seznam_nenese_zdravotni_data():
    """⛔ Čísla, časy a klíče zdrojů. ⛔ Žádná glykémie, jídlo, inzulin."""
    from routers.export_report import VydanyOdkaz

    povolene = {
        "id", "period_days", "created_at", "expires_at", "revoked_at",
        "access_count", "last_accessed_at", "excluded_sources", "stav",
    }
    navic = set(VydanyOdkaz.model_fields) - povolene
    assert not navic, (
        f"🔴 Do seznamu přibyla pole {sorted(navic)}. ⭐ Rozmysli, jestli "
        "to nejsou zdravotní data — tenhle endpoint má být ⛔ hubený."
    )


# ═══════════════════════════════════════════════════════════════════════
# 3️⃣ Stav: pořadí rozhoduje
# ═══════════════════════════════════════════════════════════════════════

def test_zivy_odkaz_je_aktivni():
    assert _stav(_Token()) == "aktivni"


def test_prosly_odkaz_je_vyprsel():
    assert _stav(_Token(expires_at=_NYNI - timedelta(hours=1))) == "vyprsel"


def test_hranice_vyprseni_je_uzavrena():
    """⏱️ Přesně v okamžiku vypršení ⇒ ⭐ už vypršel, ⛔ ne „ještě platí".

    ⚠️ U sdílení zdravotních dat se zaokrouhluje **na stranu opatrnosti**.
    """
    assert _stav(_Token(expires_at=_NYNI)) == "vyprsel"


def test_zneplatneny_a_zaroven_prosly_je_ZNEPLATNEN():
    """🔴 Nejdůležitější test souboru — ⭐ pořadí podmínek.

    🪤 Kdyby se ptalo nejdřív na vypršení, odkaz, který člověk **vědomě
    zrušil** a který pak vypršel, by se tvářil jako „prostě vypršel".
    ⇒ Zmizela by stopa po vědomém úkonu. ⭐⭐ *Úkon, po kterém ⛔ nezůstane
    stopa, ⛔ NENÍ úkon.*
    """
    t = _Token(
        expires_at=_NYNI - timedelta(hours=5),
        revoked_at=_NYNI - timedelta(hours=6),
    )
    assert _stav(t) == "zneplatnen", (
        "🔴 Zneplatnění musí PŘEBÍT vypršení. Jinak se ztratí informace, "
        "že uživatel sdílení aktivně ukončil."
    )


def test_naivni_datum_se_bere_jako_UTC_a_nespadne():
    """🪤 DB umí vrátit `datetime` **bez** tzinfo ⇒ porovnání by hodilo
    ``TypeError`` a seznam by ⛔ celý spadl."""
    t = _Token(expires_at=(_NYNI + timedelta(hours=2)).replace(tzinfo=None))
    assert _stav(t) == "aktivni"


def test_kod_endpointu_ma_stejne_poradi():
    """🪤 Pojistka proti tomu, že testuju ⛔ kopii, ⛔ ne kód.

    ⭐⭐ *Opravil jsem to na jednom místě, tak to platí* — je past. Tenhle
    test čte **skutečný zdroják** a hlídá, že se tam na ``revoked_at`` ptá
    ⭐ DŘÍV než na vypršení.
    """
    import inspect

    import routers.export_report as er

    zdroj = inspect.getsource(er.list_report_tokens)
    i_revoke = zdroj.find("revoked_at is not None")
    i_vyprsi = zdroj.find("vyprsi <= now")
    assert i_revoke != -1 and i_vyprsi != -1, (
        "🔴 ⛔ Rozhodovací logika stavu v endpointu zmizela nebo se "
        "přejmenovala — ⛔ tenhle test pak hlídá vzduch."
    )
    assert i_revoke < i_vyprsi, (
        "🔴 Pořadí se obrátilo: vypršení se ptá dřív než zneplatnění ⇒ "
        "⛔ ztratí se stopa po vědomém zrušení."
    )


# ═══════════════════════════════════════════════════════════════════════
# 4️⃣ Nula je výsledek
# ═══════════════════════════════════════════════════════════════════════

def test_nula_otevreni_je_vysledek_ne_neznalost():
    """⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*

    ⛔ ``access_count=None`` z DB se převádí na ``0`` — ⭐ a je to v pořádku:
    ``NULL`` tam znamená „ještě nikdo", ⛔ ne „nevíme".
    """
    from routers.export_report import VydanyOdkaz

    pole = VydanyOdkaz.model_fields["access_count"]
    assert pole.annotation is int, (
        "⛔ `access_count` musí být `int` — ⛔ ne `int | None`. Appka by pak "
        "musela hádat, jestli 0 znamená “nikdo” nebo “nevíme”."
    )


def test_revoked_at_smi_byt_None_protoze_to_je_ODPOVED():
    """❔ ⛔ Tady naopak ``None`` **musí** jít — znamená „nezneplatněný"."""
    from routers.export_report import VydanyOdkaz

    assert VydanyOdkaz.model_fields["revoked_at"].default is None


# ═══════════════════════════════════════════════════════════════════════
# 5️⃣ Historie se ⛔ nefiltruje
# ═══════════════════════════════════════════════════════════════════════

def test_endpoint_nefiltruje_mrtve_odkazy():
    """⭐ *„Komu jsem co poslal"* je otázka na **historii**.

    🪤 Kdyby endpoint filtroval jen aktivní, uživatel by ⛔ neviděl, že
    odkaz, který kdysi poslal, někdo 40× otevřel.
    """
    import inspect

    import routers.export_report as er

    zdroj = inspect.getsource(er.list_report_tokens)
    for filtr in ("revoked_at.is_(None)", "expires_at > now",
                  "expires_at >= now"):
        assert filtr not in zdroj, (
            f"🔴 Endpoint filtruje `{filtr}` ⇒ ⛔ zahazuje historii. "
            "⭐ Mrtvé odkazy se ukazují taky."
        )


def test_seznam_je_omezeny_aby_neshodil_telefon():
    """⚠️ Bez limitu by roky používaný účet poslal do telefonu tisíce řádků."""
    import inspect

    import routers.export_report as er

    assert ".limit(" in inspect.getsource(er.list_report_tokens), (
        "🔴 ⛔ Dotaz nemá `limit` — seznam může narůst bez stropu."
    )


def test_seznam_je_jen_muj():
    """🔒 ⛔ Nejtvrdší pravidlo: cizí odkazy ⛔ NIKDY."""
    import inspect

    import routers.export_report as er

    zdroj = inspect.getsource(er.list_report_tokens)
    assert "ReportToken.user_id == current_user.id" in zdroj, (
        "🔴🔒 ⛔ Dotaz nefiltruje podle přihlášeného uživatele. To by byl "
        "únik odkazů na cizí zdravotní zprávy."
    )


@pytest.mark.parametrize("stav", ["aktivni", "vyprsel", "zneplatnen"])
def test_vsechny_tri_stavy_jsou_platne_hodnoty(stav):
    """⭐ Appka se na ty tři řetězce spoléhá — ⛔ nepřejmenovávat."""
    from routers.export_report import VydanyOdkaz

    o = VydanyOdkaz(
        id=1, period_days=14,
        created_at="2026-09-19T08:00:00+00:00",
        expires_at="2026-09-21T08:00:00+00:00",
        stav=stav,
    )
    assert o.stav == stav
    assert o.excluded_sources == [], "⭐ Výchozí musí být prázdný seznam."
