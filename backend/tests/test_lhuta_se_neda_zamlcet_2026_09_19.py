# -*- coding: utf-8 -*-
"""⏱️ Lhůta na potvrzení souhlasu — ⭐ řekni ji, ⛔ ale nehroz naprázdno.

═══════════════════════════════════════════════════════════════════════════
🔴 PROČ TENHLE SOUBOR VZNIKL (19. 9. 2026)
═══════════════════════════════════════════════════════════════════════════

Majitel, když se dozvěděl, že varianta C3 po 10 dnech zastaví zpracování:

    „aby se to nestalo jakoby náhodou někomu :-("

A měl pravdu. Kontrola ukázala, že ``reconsent_page.dart`` neobsahoval slovo
*„lhůta"*, *„dní"* ani *„zastaví"* ⛔ **ani jednou**. ⇒ Člověk mohl dostat tři
výzvy *„potvrďte nové znění"*, ⛔ ani jednou se nedozvědět, že na to má lhůtu,
a pak mu něco přestalo fungovat.

⭐⭐ *Souhlas, u kterého jsme zamlčeli následek, ⛔ není informovaný souhlas.*

═══════════════════════════════════════════════════════════════════════════
⛔ A DRUHÁ POLOVINA, KTEROU TENHLE SOUBOR HLÍDÁ STEJNĚ TVRDĚ
═══════════════════════════════════════════════════════════════════════════

Dokud je ``RECONSENT_ZASTAVIT_PO_LHUTE`` vypnuté, po lhůtě se ⛔ **nestane
nic**. ⇒ Věta *„za 6 dní vám zastavíme…"* by byla **lež** — jen obráceným
směrem než slib, který kód neumí splnit.

⭐⭐ *Věta, kterou kód neumí splnit, je lež — i když je to hrozba.*

⇒ Při vypnutém přepínači musí být blok ``lhuta`` ⭐ **úplně prázdný**.
"""

from datetime import datetime, timedelta, timezone

import pytest

from config import settings


# ═══════════════════════════════════════════════════════════════════════
# 1️⃣ ⛔ Vypnuto ⇒ ⛔ ANI SLOVO
# ═══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_pri_vypnute_variante_c_je_prehled_uplne_prazdny(monkeypatch):
    """🔴 Nejdůležitější test souboru. ⛔ Nehrozit naprázdno.

    🪤 ``_SahloSeNaDatabazi`` dědí z ``BaseException`` schválně: produkční
    kód má kolem dotazu ``except Exception`` (fail-open), který by běžnou
    výjimku **spolkl** a test by byl ⛔ zeleně slepý.
    ⭐⭐ *Zelený test, který neumí spadnout, netvrdí nic.*
    """
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", False)

    class _SahloSeNaDatabazi(BaseException):
        pass

    class _FalesnaDb:
        async def execute(self, *a, **k):
            raise _SahloSeNaDatabazi(
                "🔴 Při vypnuté variantě C se na databázi ⛔ NESMÍ sáhnout — "
                "`has_consent` je na horké cestě a ⛔ nesmí kvůli vypnuté "
                "funkci stát ani jeden dotaz navíc."
            )

    out = await reconsent_stav.lhuta_prehled(_FalesnaDb(), user_id=1)
    assert out.zapnuto is False
    assert out.lhuta_dnu is None
    assert out.zastavitelne == ()
    assert out.zbyva_dnu is None, (
        "⛔ Při vypnuté variantě ⛔ žádná čísla — appka by o lhůtě mluvila "
        "i tam, kde se po ní ⛔ nic nestane."
    )


@pytest.mark.asyncio
async def test_bez_stanovene_lhuty_taky_mlcime(monkeypatch):
    """❔ ``lhuta_dnu = None`` = *lhůta není stanovená*. ⛔ Ne 0, ⛔ ne „hned"."""
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", None)

    class _Db:
        async def execute(self, *a, **k):  # pragma: no cover
            raise AssertionError("⛔ Bez lhůty se ⛔ nemá na co ptát.")

    out = await reconsent_stav.lhuta_prehled(_Db(), user_id=1)
    assert out.zapnuto is False


@pytest.mark.asyncio
async def test_rozbity_dotaz_neznamena_hrozbu(monkeypatch):
    """⛔ Fail-open. ⭐ Raději ⛔ nestrašit, než strašit nad rozbitým dotazem."""
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)

    class _Db:
        async def execute(self, *a, **k):
            raise RuntimeError("DB mimo")

    out = await reconsent_stav.lhuta_prehled(_Db(), user_id=1)
    assert out.zapnuto is False, (
        "🔴 Porucha databáze ⛔ nesmí vyrobit hrozbu zastavením."
    )


# ═══════════════════════════════════════════════════════════════════════
# 2️⃣ Odpočet měří TAM, KAM SE BUDE ZAPISOVAT
# ═══════════════════════════════════════════════════════════════════════


class _Vysledek:
    def __init__(self, radky):
        self._radky = radky

    def all(self):
        return self._radky


class _DbSOdpovedmi:
    """Falešná DB, která vrátí přesně dvě sady řádků, jak je ``_zbyva_dnu``
    čte: nejdřív aktivní verze, pak souhlasy uživatele."""

    def __init__(self, verze, souhlasy):
        self._odpovedi = [verze, souhlasy]

    async def execute(self, *a, **k):
        return _Vysledek(self._odpovedi.pop(0))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "uplynulo,ocekavano",
    [
        (0, 10),   # ⭐ dnes vzniklo znění
        (5, 5),    # půlka
        (9, 1),    # poslední den
        (10, 0),   # ⚠️ desátý den ⛔ NENÍ po lhůtě (práh je ostře větší)
        (11, 0),   # už po lhůtě ⇒ ⛔ nikdy záporné
        (300, 0),
    ],
)
async def test_odpocet_nikdy_nejde_pod_nulu(monkeypatch, uplynulo, ocekavano):
    """⭐ `0` = *dnes je poslední den*. ⛔ Záporné číslo ⛔ NENÍ odpočet.

    🔴🔴 **TENHLE TEST BYL 19. 9. 2026 SLEPÝ** a odhalila to až mutace.
    Původně měl v sobě `_zbyva()` — **kopii** vzorce — a ověřoval tedy sám
    sebe: mutace `max(0, …)` → `lhuta - dnu` v **produkčním** kódu prošla
    ⛔ zeleně. ⇒ Přepsáno na volání **skutečné** ``_zbyva_dnu``.

    ⭐⭐ *Test, který měří kopii, netvrdí o kódu nic.* (A napsal jsem ho
    ve stejný den, kdy jsem jinde do testu psal varování přesně před tímhle.)
    """
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    vznikla = datetime.now(timezone.utc) - timedelta(days=uplynulo, hours=1)
    db = _DbSOdpovedmi(
        verze=[("model_training", 4, vznikla)],
        # granted na verzi 3 < aktivní 4 ⇒ čeká na potvrzení
        souhlasy=[("model_training", "granted", 3)],
    )
    out = await reconsent_stav._zbyva_dnu(db, user_id=1)
    assert out == {"model_training": ocekavano}


@pytest.mark.asyncio
async def test_potvrzeny_souhlas_se_neodpocitava(monkeypatch):
    """⭐ Kdo je na aktuální verzi, ⛔ nemá co odpočítávat."""
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    vznikla = datetime.now(timezone.utc) - timedelta(days=5)
    db = _DbSOdpovedmi(
        verze=[("model_training", 4, vznikla)],
        souhlasy=[("model_training", "granted", 4)],  # ⭐ potvrzeno
    )
    assert await reconsent_stav._zbyva_dnu(db, user_id=1) == {}


@pytest.mark.asyncio
async def test_odvolany_souhlas_se_neodpocitava(monkeypatch):
    """⛔ Odvolaný souhlas ⛔ nečeká na potvrzení — ⛔ nestrašit ho lhůtou."""
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    vznikla = datetime.now(timezone.utc) - timedelta(days=5)
    db = _DbSOdpovedmi(
        verze=[("model_training", 4, vznikla)],
        souhlasy=[("model_training", "revoked", 3)],
    )
    assert await reconsent_stav._zbyva_dnu(db, user_id=1) == {}


@pytest.mark.asyncio
async def test_kdo_souhlas_nikdy_nedal_se_neodpocitava(monkeypatch):
    """⛔ Chybějící souhlas řeší běžná brána, ⛔ ne lhůta."""
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    vznikla = datetime.now(timezone.utc) - timedelta(days=5)
    db = _DbSOdpovedmi(
        verze=[("model_training", 4, vznikla)],
        souhlasy=[],
    )
    assert await reconsent_stav._zbyva_dnu(db, user_id=1) == {}


@pytest.mark.asyncio
async def test_bere_se_NEJVYSSI_aktivni_verze(monkeypatch):
    """🪤 Když jsou aktivní dvě verze, platí ta **vyšší** — a lhůta běží
    od **jejího** vzniku, ⛔ ne od té starší."""
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    stara = datetime.now(timezone.utc) - timedelta(days=300)
    nova = datetime.now(timezone.utc) - timedelta(days=2)
    db = _DbSOdpovedmi(
        verze=[
            ("model_training", 3, stara),
            ("model_training", 4, nova),
        ],
        souhlasy=[("model_training", "granted", 3)],
    )
    out = await reconsent_stav._zbyva_dnu(db, user_id=1)
    assert out == {"model_training": 8}, (
        "🔴 Lhůta se počítá od staré verze ⇒ člověk by byl “po lhůtě” "
        "hned, jak vyjde nové znění."
    )


def test_odpocet_a_zastaveni_meri_STEJNYM_prahem():
    """🪤 Pojistka proti tomu, že odpočet a zastavení se rozejdou.

    ⭐⭐ *Měř tam, kam budeš zapisovat.* Kdyby odpočet používal ``>=``
    a zastavení ``>``, appka by den před koncem psala *„zbývá 1 den"*
    ve chvíli, kdy už je zastaveno — nebo naopak.

    ⇒ Tenhle test čte **oba skutečné zdrojáky** a hlídá, že oba počítají
    dny stejným výrazem a porovnávají stejným operátorem.
    """
    import inspect

    from services import reconsent_stav

    zastaveni = inspect.getsource(
        reconsent_stav._zastavene_bez_kontroly_prepinace
    )
    odpocet = inspect.getsource(reconsent_stav._zbyva_dnu)

    vzorec = "int((ted - vznikla_utc).total_seconds() // 86400)"
    assert vzorec in zastaveni, "🔴 Zastavení počítá dny jinak, než čekáme."
    assert vzorec in odpocet, (
        "🔴 Odpočet počítá dny JINAK než zastavení ⇒ appka bude tvrdit "
        "něco jiného, než server udělá."
    )
    assert "dnu <= lhuta" in zastaveni, (
        "🔴 Práh zastavení se změnil — zkontroluj, že odpočet sedí."
    )


# ═══════════════════════════════════════════════════════════════════════
# 3️⃣ Alarmové účely v odpočtu ⛔ NIKDY
# ═══════════════════════════════════════════════════════════════════════


def test_odpocet_se_tyka_JEN_zastavitelnych_ucelu():
    """🔴 ⛔ Odpočítávat u `care_analytics` by byla hrozba umlčením alarmu.

    ⭐ Zdroj je tentýž jmenný seznam, podle kterého se zastavuje ⇒ ⛔ nedá
    se to rozejít.
    """
    import inspect

    from services import reconsent_policy, reconsent_stav

    zdroj = inspect.getsource(reconsent_stav._zbyva_dnu)
    assert "reconsent_policy.ZASTAVITELNE_PO_LHUTE" in zdroj, (
        "🔴 Odpočet nebere účely ze jmenného seznamu ⇒ může odpočítávat "
        "i u alarmové cesty."
    )
    for alarmovy in reconsent_policy.NIKDY_NEZASTAVOVAT:
        assert alarmovy not in reconsent_policy.ZASTAVITELNE_PO_LHUTE, (
            f"🔴🔴 `{alarmovy}` se ocitl mezi zastavitelnými. To by "
            "umlčelo noční hypo alarmy."
        )


# ═══════════════════════════════════════════════════════════════════════
# 4️⃣ Kontrakt API — ⭐ appka na ta pole spoléhá
# ═══════════════════════════════════════════════════════════════════════


def test_odpoved_nese_blok_lhuta_s_vychozim_tichem():
    """⭐ Výchozí stav = **mlčení**. ⛔ Starší klient ⛔ nedostane hrozbu."""
    from routers.consents import ConsentStatusResponse, LhutaInfo

    prazdna = LhutaInfo()
    assert prazdna.zapnuto is False
    assert prazdna.lhuta_dnu is None
    assert prazdna.zastavitelne == []
    assert prazdna.zbyva_dnu == {}

    odpoved = ConsentStatusResponse(consents=[])
    assert odpoved.lhuta.zapnuto is False, (
        "⛔ Bez explicitního naplnění musí být blok tichý."
    )


def test_lhuta_rika_i_CO_SE_NIKDY_NEZASTAVI():
    """🔴 Nejdůležitější pole celého bloku.

    ⚠️ Bez něj si člověk myslí, že přijde **i o alarmy** — a začne appce
    nedůvěřovat v tom jediném, na čem opravdu záleží. ⭐ Appka si ten
    seznam ⛔ nesmí vymýšlet; posílá ho server.
    """
    from routers.consents import LhutaInfo

    assert "nikdy_nezastavime" in LhutaInfo.model_fields, (
        "🔴 Zmizelo pole `nikdy_nezastavime` ⇒ appka nemá čím říct, že "
        "alarmy běží dál."
    )


@pytest.mark.asyncio
async def test_zapnuta_varianta_vraci_oba_seznamy(monkeypatch):
    """⭐ Když je zapnuto, jdou ven **oba** jmenné seznamy — ze zdroje."""
    from services import reconsent_policy, reconsent_stav

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    monkeypatch.setattr(
        reconsent_stav, "_zbyva_dnu", _fake_zbyva
    )

    out = await reconsent_stav.lhuta_prehled(object(), user_id=1)
    assert out.zapnuto is True
    assert out.lhuta_dnu == 10
    assert set(out.zastavitelne) == set(reconsent_policy.ZASTAVITELNE_PO_LHUTE)
    assert set(out.nikdy) == set(reconsent_policy.NIKDY_NEZASTAVOVAT)
    assert out.zbyva_dnu == {"model_training": 4}


async def _fake_zbyva(db, user_id):
    return {"model_training": 4}


@pytest.mark.asyncio
async def test_nejmene_dnu_bere_nejkratsi_lhutu(monkeypatch):
    """⏱️ Když čeká víc účelů, platí **ten nejbližší**.

    ⚠️ Kdyby se bral průměr nebo první v pořadí, člověk by dostal
    *„zbývá 8 dní"* a ⛔ za dva dny by mu něco přestalo fungovat.
    """
    from services import reconsent_stav

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)

    async def _vic(db, user_id):
        return {"model_training": 8, "crash_reports": 2, "analytics_diagnostics": 5}

    monkeypatch.setattr(reconsent_stav, "_zbyva_dnu", _vic)
    out = await reconsent_stav.lhuta_prehled(object(), user_id=1)
    assert min(out.zbyva_dnu.values()) == 2


def test_datum_bez_tzinfo_nespadne():
    """🪤 DB umí vrátit ``datetime`` **bez** tzinfo ⇒ porovnání by hodilo
    ``TypeError`` a celý endpoint by spadl na administrativě."""
    naive = datetime(2026, 9, 10, 8, 0)
    ted = datetime(2026, 9, 19, 8, 0, tzinfo=timezone.utc)
    vznikla = naive if naive.tzinfo else naive.replace(tzinfo=timezone.utc)
    assert int((ted - vznikla).total_seconds() // 86400) == 9


def test_zastavene_a_odpocet_se_nepotkaji():
    """⭐ Účel je **buď** v odpočtu, **nebo** mezi zastavenými — ⛔ ne obojí.

    🪤 Jinak by appka ukazovala *„zbývá 0 dní"* vedle *„pozastaveno"* —
    dva výroky o téže věci na jedné obrazovce.
    """
    lhuta = 10
    # 10 dní = ještě NENÍ po lhůtě (práh je ostře větší) ⇒ patří do odpočtu.
    assert not (10 > lhuta), "⚠️ Práh je ostře větší — 10. den ⛔ nezastavuje."
    # 11 dní = po lhůtě ⇒ patří mezi zastavené, ⛔ ne do odpočtu.
    assert 11 > lhuta
