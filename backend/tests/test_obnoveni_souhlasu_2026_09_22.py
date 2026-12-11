"""⚖️🔴 OBNOVENÍ SOUHLASU pro odvolaný / chybějící souhlas (22. 9. 2026).

PROČ TENHLE TEST EXISTUJE
-------------------------
Re-consent se do 22. 9. spouštěl ⛔ **jen** při bumpu verze u UŽ UDĚLENÉHO
souhlasu. ⇒ ⛔ Kdo souhlas odvolal nebo ho nikdy neměl, se dotazu ⛔ **nikdy
nedočkal** — a serverový sběr u něj přitom běžel dál (fail-open).

⭐ Testy jsou ZÁMĚRNĚ bez databáze a bez ``pytest-asyncio``: používají
``asyncio.run`` a dvojníky. ⇒ Dají se pustit i tam, kde není testovací
PostgreSQL, a ⛔ neváží se na ``tests/conftest.py``.

CO SE TU ZAMYKÁ
---------------
1. ⭐⭐ **Fail-open zůstává fail-open.** ``zkontroluj_a_nahlas`` vrací
   ``True`` pro ⛔ **každý** stav. ⚖️ Alarmová cesta ⛔ nesmí skončit za
   zámkem souhlasu — ⛔ nikdy (viz
   ``test_alarmova_cesta_neni_za_zamkem_2026_09_14.py``).
2. ❔ **Čtvrtý stav.** „Nešlo se zeptat" ⛔ není „souhlas chybí".
3. ⭐ **Pozitivní detekce.** Příznak se rozsvítí ⛔ jen tomu, komu se
   ⭐ **prokazatelně sbírá** — ⛔ ne každému bez uděleného souhlasu.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

# ⭐ Ať soubor jde pustit i s ``--noconftest`` (viz docstring).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import reconsent_potreba as rp  # noqa: E402
from services.integrations_disconnect import INTEGRACE  # noqa: E402
from utils import consent_pro_ulohy as cpu  # noqa: E402


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⭐⭐ FAIL-OPEN ZŮSTÁVÁ FAIL-OPEN (⚖️ alarmová cesta)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("stav", [
    cpu.STAV_OK, cpu.STAV_ODVOLAN, cpu.STAV_CHYBI, cpu.STAV_NEVIME,
])
def test_zkontroluj_a_nahlas_vraci_VZDY_True(monkeypatch, stav):
    """⛔⛔ NEJDŮLEŽITĚJŠÍ TEST V SOUBORU.

    🔴 U člověka jen s Dexcomem je serverový sběr jediným zdrojem NAŠICH
    doplňkových nočních alarmů. ⇒ ⛔ Ani jeden ze čtyř stavů ⛔ nesmí sběr
    zastavit. ⚠️ Kdyby někdo tuhle funkci překlopil na fail-closed,
    ⛔ musí to zčervenat **tady**, ⛔ ne v provozu ve tři ráno.
    """
    async def _stav(db, user_id):
        return stav

    monkeypatch.setattr(rp, "stav_souhlasu_integraci", _stav)
    monkeypatch.setattr(cpu, "stav_souhlasu_integraci", _stav)
    assert asyncio.run(cpu.zkontroluj_a_nahlas(None, 1, "dexcom_sync")) is True


def test_kazdy_stav_ma_vlastni_poznamku_do_logu():
    """⛔ Jedna věta pro čtyři situace je ⛔ táž chyba, jakou 10. 9. dostaly
    poplachy o zálohách. ⭐ A u ❔ se ⛔ NESMÍ tvrdit, že souhlas chybí."""
    assert len({
        cpu._POZNAMKA[cpu.STAV_ODVOLAN],
        cpu._POZNAMKA[cpu.STAV_CHYBI],
        cpu._POZNAMKA[cpu.STAV_NEVIME],
    }) == 3
    nevime = cpu._POZNAMKA[cpu.STAV_NEVIME]
    assert "NEPODAŘILO ZJISTIT" in nevime
    assert "netvrdí" in nevime
    # ⛔ MUTAČNÍ ZÁMEK: u ❔ ⛔ nesmí padnout slovo o chybějícím souhlasu.
    assert "CHYBÍ" not in nevime


def test_ctvrty_stav_je_odlisitelny():
    """❔ ⛔ nesmí splynout ani s „ano", ani s „ne"."""
    assert len({
        cpu.STAV_OK, cpu.STAV_ODVOLAN, cpu.STAV_CHYBI, cpu.STAV_NEVIME,
    }) == 4


class _Skalar:
    def __init__(self, hodnota):
        self._hodnota = hodnota

    def scalar_one_or_none(self):
        return self._hodnota


class _DbSeSouhlasem:
    def __init__(self, hodnota):
        self._hodnota = hodnota

    async def execute(self, _dotaz):
        return _Skalar(self._hodnota)


class _DbRozbita:
    async def execute(self, _dotaz):
        raise RuntimeError("db je pryč")


def test_nefunkcni_databaze_NETVRDI_ze_souhlas_chybi():
    """⛔⛔ MUTAČNÍ DŮKAZ — ⭐ oprava z 22. 9. 2026.

    🪤 Do dneška se tady vracelo ``STAV_CHYBI``, i když komentář o dva řádky
    výš sliboval pravý opak. ⇒ Výpadek databáze se v logu (a od dneška
    i v počtu pro dohled) tvářil jako ⛔ **porušení souhlasu**.
    ⭐⭐ *Porucha pozorovatele ⛔ není porucha pozorovaného.*
    """
    assert asyncio.run(
        cpu.stav_souhlasu_integraci(_DbRozbita(), 1)
    ) == cpu.STAV_NEVIME


@pytest.mark.parametrize("radek,ocekavano", [
    ("granted", cpu.STAV_OK),
    ("revoked", cpu.STAV_ODVOLAN),
    (None, cpu.STAV_CHYBI),
])
def test_stav_souhlasu_cte_tri_zbyle_stavy(radek, ocekavano):
    """⛔ PROTIPÓL: oprava výš ⛔ nesmí rozbít zbylé tři odpovědi."""
    assert asyncio.run(
        cpu.stav_souhlasu_integraci(_DbSeSouhlasem(radek), 1)
    ) == ocekavano


# ═══════════════════════════════════════════════════════════════════════════
# 2) ⭐ `_sbira_se` — pořadí vyhodnocení
# ═══════════════════════════════════════════════════════════════════════════

def _pocty(**kwargs):
    zaklad = {i.klic: 0 for i in INTEGRACE}
    zaklad.update(kwargs)
    return zaklad


def test_sbira_se_jista_jednicka_prebije_nejistotu():
    """⭐ Když víme o jedné aktivní integraci, ⛔ je jedno, že o jiné nevíme."""
    assert rp._sbira_se(_pocty(dexcom=1, oura=-1)) is True


def test_sbira_se_nejistota_bez_jistoty_je_NEVIME():
    assert rp._sbira_se(_pocty(oura=-1)) is None


def test_sbira_se_same_nuly_jsou_NE():
    assert rp._sbira_se(_pocty()) is False


def test_sbira_se_chybejici_klic_je_NEVIME():
    """⚠️ Chybějící klíč (model se nenačetl) ⛔ není nula."""
    assert rp._sbira_se({"dexcom": 0}) is None


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⭐ `potreba_obnovit` — pozitivní detekce
# ═══════════════════════════════════════════════════════════════════════════

def _priprav(monkeypatch, stav, pocty=None, *, souhlas_spadne=False):
    async def _stav(db, user_id):
        if souhlas_spadne:
            raise RuntimeError("db je pryč")
        return stav

    async def _pocet(db, user_id):
        return pocty if pocty is not None else _pocty()

    monkeypatch.setattr(rp, "stav_souhlasu_integraci", _stav)
    import services.integrations_disconnect as sid
    monkeypatch.setattr(sid, "pocet_aktivnich_integraci", _pocet)


def test_granted_nepotrebuje_nic(monkeypatch):
    _priprav(monkeypatch, cpu.STAV_OK)
    assert asyncio.run(rp.potreba_obnovit(None, 1)).potreba is False


def test_odvolany_souhlas_a_ZIVA_integrace_JE_duvod_zeptat_se(monkeypatch):
    """🔴 Nejzávažnější varianta: člověk řekl NE a ⛔ přesto se mu sbírá."""
    _priprav(monkeypatch, cpu.STAV_ODVOLAN, _pocty(dexcom=1))
    v = asyncio.run(rp.potreba_obnovit(None, 1))
    assert v.potreba is True
    assert v.duvod == rp.DUVOD_ODVOLAN


def test_chybejici_radek_a_ZIVA_integrace_JE_duvod_zeptat_se(monkeypatch):
    _priprav(monkeypatch, cpu.STAV_CHYBI, _pocty(libre=2))
    v = asyncio.run(rp.potreba_obnovit(None, 1))
    assert v.potreba is True
    assert v.duvod == rp.DUVOD_CHYBI


def test_bez_souhlasu_ale_BEZ_INTEGRACI_se_NEPTAME(monkeypatch):
    """⭐⭐ MUTAČNÍ DŮKAZ — ⛔ tohle je ta podmínka, na které to celé stojí.

    🪤 Kdyby příznak znamenal pouhé „nemá udělený souhlas", rozsvítil by se
    ⛔ **každému**, kdo si nikdy žádnou integraci nepřipojil — a dialog by
    chodil lidem, kterým se ⛔ nic nesbírá.
    ⭐⭐ *Varovat před stavem, který nenastane, je výcvik varování přehlížet.*
    """
    _priprav(monkeypatch, cpu.STAV_ODVOLAN, _pocty())
    assert asyncio.run(rp.potreba_obnovit(None, 1)).potreba is False


def test_neznamy_stav_souhlasu_je_NEVIME_a_NE_poplach(monkeypatch):
    """❔ ⛔ Nešlo se zeptat ⇒ ⛔ netvrdíme ani „potřebuje", ⛔ ani „ne"."""
    _priprav(monkeypatch, cpu.STAV_NEVIME)
    v = asyncio.run(rp.potreba_obnovit(None, 1))
    assert v.potreba is None
    assert v.duvod == rp.DUVOD_NEVIME_SOUHLAS


def test_vyjimka_pri_zjistovani_stavu_NESHODI_nic(monkeypatch):
    """⛔ Tahle cesta visí na `GET /consents` — ⛔ nesmí spadnout."""
    _priprav(monkeypatch, cpu.STAV_ODVOLAN, souhlas_spadne=True)
    v = asyncio.run(rp.potreba_obnovit(None, 1))
    assert v.potreba is None


def test_neprectene_integrace_jsou_NEVIME(monkeypatch):
    _priprav(monkeypatch, cpu.STAV_CHYBI, _pocty(dexcom=-1, libre=-1,
                                                 garmin=-1, oura=-1))
    v = asyncio.run(rp.potreba_obnovit(None, 1))
    assert v.potreba is None
    assert v.duvod == rp.DUVOD_NEVIME_INTEGRACE


# ═══════════════════════════════════════════════════════════════════════════
# 4) 📊 `prehled_pro_dohled` — počty pro dlaždici a poplach
# ═══════════════════════════════════════════════════════════════════════════

class _Vysledek:
    def __init__(self, radky):
        self._radky = radky

    def all(self):
        return self._radky

    def scalars(self):
        return self

    def first(self):  # pragma: no cover — jen pro úplnost rozhraní
        return self._radky[0] if self._radky else None


class _FakeDb:
    """⭐ Vrací nachystané výsledky v pořadí, v jakém se ptá modul.

    ⚠️ Pořadí dotazů: 1× souhlasy, pak 1× na každou položku ``INTEGRACE``.
    """

    def __init__(self, souhlasy, sbirajici_po_zdrojich):
        self._fronta = [souhlasy] + list(sbirajici_po_zdrojich)

    async def execute(self, _dotaz):
        if not self._fronta:
            raise AssertionError("⛔ víc dotazů, než test nachystal")
        return _Vysledek(self._fronta.pop(0))


def _db(souhlasy, dexcom=(), libre=(), garmin=(), oura=()):
    return _FakeDb(souhlasy, [list(dexcom), list(libre),
                              list(garmin), list(oura)])


def test_prehled_bez_seznamu_uctu_je_cely_NEVIME():
    """❔ ⛔ Nezelenat, když se nepodařilo zjistit ani seznam účtů."""
    v = asyncio.run(rp.prehled_pro_dohled(None, None))
    assert v == {"sbira_bez_souhlasu": None, "odvolano": None,
                 "chybi": None, "nevime": None}


def test_prehled_bez_uctu_je_poctiva_nula():
    """⭐ Žádný aktivní účet = ⛔ opravdu nikdo (⛔ ne „nevíme")."""
    v = asyncio.run(rp.prehled_pro_dohled(None, []))
    assert v["sbira_bez_souhlasu"] == 0
    assert v["nevime"] == 0


def test_prehled_spocita_odvolane_i_chybejici():
    """⭐ 1 odvolaný + 1 bez řádku, ⛔ oba se sbírají ⇒ 2."""
    db = _db(
        souhlasy=[(1, "granted"), (2, "revoked")],  # účet 3 nemá řádek
        dexcom=[1, 2],
        libre=[3],
    )
    v = asyncio.run(rp.prehled_pro_dohled(db, [1, 2, 3]))
    assert v == {"sbira_bez_souhlasu": 2, "odvolano": 1,
                 "chybi": 1, "nevime": 0}


def test_prehled_NEPOCITA_toho_kdo_nic_nesbira():
    """⭐⭐ MUTAČNÍ DŮKAZ: bez souhlasu ⛔ ale bez integrace ⇒ ⛔ nula."""
    db = _db(souhlasy=[(1, "revoked")], dexcom=[], libre=[])
    v = asyncio.run(rp.prehled_pro_dohled(db, [1, 2, 3]))
    assert v["sbira_bez_souhlasu"] == 0
    assert v["nevime"] == 0


def test_prehled_granted_se_nepocita_ani_kdyz_sbira():
    db = _db(souhlasy=[(1, "granted")], dexcom=[1])
    v = asyncio.run(rp.prehled_pro_dohled(db, [1]))
    assert v["sbira_bez_souhlasu"] == 0


def test_prehled_pri_chybe_vrati_NEVIME_a_ne_nuly():
    """🪤 Částečný součet vypadá jako úplný a ⛔ nikdo ho nerozezná."""
    class _Rozbita:
        async def execute(self, _dotaz):
            raise RuntimeError("db je pryč")

    v = asyncio.run(rp.prehled_pro_dohled(_Rozbita(), [1, 2]))
    assert v["sbira_bez_souhlasu"] is None
    assert v["odvolano"] is None


# ═══════════════════════════════════════════════════════════════════════════
# 5) 🔌 NAPOJENÍ NA `GET /consents` — ⭐ co se dostane do appky
# ═══════════════════════════════════════════════════════════════════════════

class _Text:
    def __init__(self, ma_text):
        self.ma_text = ma_text


def _sluzba():
    """``ConsentService`` s prázdným db. ⛔ Skipne, když chybí konfigurace
    (tenhle soubor jde pustit i s ``--noconftest``, kde ji nikdo nenastaví)."""
    try:
        from services.consent_service import ConsentService
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"backend konfigurace není k dispozici: {e}")
    return ConsentService(None)


_UCEL = "third_party_integrations"


def _vystup(needs=False):
    return {_UCEL: {"status": "revoked", "needs_reconsent": needs}}


@pytest.mark.parametrize("verdikt,ocekavano", [
    # ⭐ JISTOTA ⇒ appka se zeptá.
    (rp.Verdikt(True, cpu.STAV_ODVOLAN, rp.DUVOD_ODVOLAN), True),
    # ⭐ JISTOTA opačným směrem ⇒ ⛔ neptat se.
    (rp.Verdikt(False, cpu.STAV_ODVOLAN), False),
    # ❔ ⛔ NEVÍME ⇒ ⛔ **neptat se**. ⭐⭐ Uživatele ⛔ nevyrušuje domněnka;
    # provozovatel dostane ❔ zvlášť (dlaždice `nevime` v dohledu).
    (rp.Verdikt(None, cpu.STAV_NEVIME, rp.DUVOD_NEVIME_SOUHLAS), False),
])
def test_priznak_pro_appku_vznika_jen_z_JISTOTY(monkeypatch, verdikt, ocekavano):
    async def _v(db, user_id):
        return verdikt

    monkeypatch.setattr(rp, "potreba_obnovit", _v)
    out = _vystup()
    asyncio.run(_sluzba()._doplnit_obnoveni_sberu(1, out, {_UCEL: _Text(True)}))
    assert out[_UCEL]["needs_reconsent"] is ocekavano


def test_ucel_bez_textu_se_NENABIZI(monkeypatch):
    """⭐⭐ *Souhlas se zástupným textem je právně HORŠÍ než žádný souhlas.*

    🪤 Bez téhle pojistky by appka otevřela dialog nad ❔ prázdnem — a
    ``grant()`` by ho stejně odmítl 409 ``consent_text_missing``.
    """
    async def _v(db, user_id):
        return rp.Verdikt(True, cpu.STAV_CHYBI, rp.DUVOD_CHYBI)

    monkeypatch.setattr(rp, "potreba_obnovit", _v)
    out = _vystup()
    asyncio.run(_sluzba()._doplnit_obnoveni_sberu(1, out, {_UCEL: _Text(False)}))
    assert out[_UCEL]["needs_reconsent"] is False


def test_uz_rozsvicene_se_neprepisuje(monkeypatch):
    """⛔ Bump verze má přednost — ⛔ nic se nepřepisuje zpátky."""
    async def _v(db, user_id):  # pragma: no cover — ⛔ nemá se zavolat
        raise AssertionError("⛔ nemělo se ptát")

    monkeypatch.setattr(rp, "potreba_obnovit", _v)
    out = _vystup(needs=True)
    asyncio.run(_sluzba()._doplnit_obnoveni_sberu(1, out, {_UCEL: _Text(True)}))
    assert out[_UCEL]["needs_reconsent"] is True


def test_vyjimka_NESHODI_cely_GET_consents(monkeypatch):
    """⛔ Bez toho by rozbitý příznak schoval i souhlasy, které fungují."""
    async def _v(db, user_id):
        raise RuntimeError("db je pryč")

    monkeypatch.setattr(rp, "potreba_obnovit", _v)
    out = _vystup()
    asyncio.run(_sluzba()._doplnit_obnoveni_sberu(1, out, {_UCEL: _Text(True)}))
    assert out[_UCEL]["needs_reconsent"] is False


def test_prehled_nevydava_zadny_identifikator():
    """⛔ Ven jdou ⭐ jen počty — ⛔ ani jedno ID."""
    db = _db(souhlasy=[(1, "revoked")], dexcom=[1])
    v = asyncio.run(rp.prehled_pro_dohled(db, [1]))
    assert set(v) == {"sbira_bez_souhlasu", "odvolano", "chybi", "nevime"}
    assert all(isinstance(x, int) or x is None for x in v.values())
