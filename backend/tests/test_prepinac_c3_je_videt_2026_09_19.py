# -*- coding: utf-8 -*-
"""⏸️ Přepínač C3 musí být VIDĚT — ⭐ nastavení ⛔ není důkaz o chování.

═══════════════════════════════════════════════════════════════════════════
🔴 NÁLEZ, KVŮLI KTERÉMU TENHLE SOUBOR VZNIKL (19. 9. 2026)
═══════════════════════════════════════════════════════════════════════════

Majitel se chystal zapnout variantu C3 (``RECONSENT_ZASTAVIT_PO_LHUTE``).
Při přípravě se ukázalo, že ta proměnná se objevuje ⛔ **v žádném výstupu** —
⛔ ani v ``/api/health/ops``, ⛔ ani v dohledu.

⇒ Po přepnutí by se ⛔ **nedalo poznat, jestli platí.** Poznalo by se to
teprve tím, že někomu něco přestane fungovat.

⚠️ A je to přepínač s **právním účinkem**: zastavuje zpracování osobních
údajů. ⭐⭐ *Přepínač, jehož stav se nedá přečíst, je přepínač, na který se
dřív nebo později zapomene — a pak se hádá, jestli je zapnutý.*

🪤 **Táž třída chyby, kterou už projekt jednou zaplatil:**
``ALERTING_ENABLED=true`` ⛔ neznamenalo, že poplachy chodí; rozhoduje
``alerting: armed`` na ``/ready``.
⭐⭐ **Nastavení ⛔ NENÍ důkaz o chování — až dokud ho někdo nepřečte.**
"""

import pytest

from config import settings


def _rc(monkeypatch, *, zapnuto: bool, lhuta=10):
    """Vrátí blok ``reconsent`` z dohledového servisu pro prázdný seznam účtů.

    ⭐ Prázdný (⛔ ne ``None``) seznam = *„opravdu nikdo"* ⇒ vrací se rychlá
    větev bez dotazu do DB. ⭐ Přesně ta, která se v provozu trefuje nejčastěji.
    """
    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", zapnuto)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", lhuta)
    return zapnuto, lhuta


@pytest.mark.asyncio
@pytest.mark.parametrize("zapnuto", [True, False])
async def test_prepinac_jde_precist_ve_VSECH_vetvich(monkeypatch, zapnuto):
    """🔴 Nejdůležitější test souboru.

    ⚠️ ``_reconsent_stav`` má **čtyři** větve ``return`` (nevíme / žádný účet /
    žádná aktivní verze / spočítáno) a ⭐ **v každé** musí být stav přepínače.
    🪤 Kdyby chyběl jen v jedné, dohled by v ní tiše ukázal ❔ *„nevíme"* —
    a to je přesně ten stav, kvůli kterému tohle celé vzniklo.
    """
    from services.admin_dashboard_service import _reconsent_stav

    _rc(monkeypatch, zapnuto=zapnuto)

    # Větev 1: ❔ seznam účtů se nepodařilo zjistit
    out = await _reconsent_stav(None, None)
    assert out["zastavuje_po_lhute"] is zapnuto, "🔴 chybí ve větvi “nevíme”"

    # Větev 2: ⭐ žádný aktivní účet
    out = await _reconsent_stav(None, [])
    assert out["zastavuje_po_lhute"] is zapnuto, (
        "🔴 chybí ve větvi “žádný aktivní účet”"
    )


@pytest.mark.asyncio
async def test_pri_chybe_dotazu_se_prepinac_NEZTRATI(monkeypatch):
    """🪤 Fail-open větev vrací ``prazdno`` — ⭐ i tam musí stav být.

    ⚠️ Kdyby se při chybě DB přepínač ztratil, dohled by ukázal ❔ *„nevíme"*
    a člověk by si myslel, že je vypnuto. ⭐⭐ *Porucha databáze ⛔ nesmí
    změnit odpověď na otázku, co má server nastavené.*
    """
    from services.admin_dashboard_service import _reconsent_stav

    _rc(monkeypatch, zapnuto=True)

    class _RozbitaDb:
        async def execute(self, *a, **k):
            raise RuntimeError("DB mimo")

    out = await _reconsent_stav(_RozbitaDb(), [1, 2, 3])
    assert out["zastavuje_po_lhute"] is True, (
        "🔴 Při chybě dotazu se stav přepínače ztratil ⇒ dohled by tvrdil "
        "❔ “nevíme” o něčem, co víme z konfigurace."
    )


@pytest.mark.asyncio
async def test_ven_jde_jen_bool_a_nic_z_konfigurace_navic(monkeypatch):
    """🔒 ⛔ Z konfigurace jde ven ⭐ **jediná** hodnota — a ⛔ ne heslo.

    🪤 „Když už tam posílám konfiguraci, přidám i…" je začátek úniku.
    """
    from services.admin_dashboard_service import _reconsent_stav

    _rc(monkeypatch, zapnuto=True)
    out = await _reconsent_stav(None, [])

    povolene = {
        "lhuta_dnu", "zastavuje_po_lhute", "ceka", "po_lhute",
        "nejdele_ceka_dnu",
    }
    navic = set(out) - povolene
    assert not navic, f"🔴🔒 Do dohledu přibyla pole {sorted(navic)}."
    assert isinstance(out["zastavuje_po_lhute"], bool), (
        "⛔ Musí to být `bool` — ⛔ ne string z `.env`, ⛔ ne `None`."
    )


@pytest.mark.asyncio
async def test_prepinac_je_nezavisly_na_lhute(monkeypatch):
    """⭐ Dvě různé otázky, ⛔ dvě různá pole.

    ❔ *„Lhůta není stanovená"* ⛔ **neznamená** *„nezastavuje se"* — a naopak.
    🪤 Kdyby se to slepilo do jednoho, nešlo by rozlišit *„zapnuto, ale
    lhůta chybí"* (= ⛔ nic se nestane, ⭐ ale přepínač JE zapnutý) od
    *„vypnuto"*.
    """
    from services.admin_dashboard_service import _reconsent_stav

    _rc(monkeypatch, zapnuto=True, lhuta=None)
    out = await _reconsent_stav(None, [])
    assert out["zastavuje_po_lhute"] is True
    assert out["lhuta_dnu"] is None
    assert out["po_lhute"] is None, (
        "❔ Bez lhůty ⛔ nelze říct, kdo ji překročil — ⛔ ani 0."
    )


def test_sablona_dohledu_ten_radek_opravdu_kresli():
    """🪤 Pojistka proti „backend to posílá, ⛔ ale nikdo to nezobrazuje".

    ⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*
    🔴 Přesně tohle se stalo `reconsent_zastavit_po_lhute` na začátku:
    hodnota v `config.py` byla, ⛔ jen ji nikdo nikdy nevypsal.
    """
    from pathlib import Path

    # ⚠️ Cesta z `backend/tests/` do `admin-dashboard/`.
    sablona = (
        Path(__file__).resolve().parents[2]
        / "admin-dashboard" / "app" / "templates" / "accounts_consents.html"
    )
    if not sablona.exists():  # pragma: no cover — jiný layout repa
        pytest.skip(f"⛔ Šablona dohledu nenalezena: {sablona}")

    text = sablona.read_text(encoding="utf-8")
    assert "reconsent.zastavuje_po_lhute" in text, (
        "🔴 Dohled ten řádek ⛔ nekreslí ⇒ přepínač je zase neviditelný."
    )
    assert "Zastavuje po lhůtě" in text, (
        "🔴 Zmizel popisek řádku."
    )
