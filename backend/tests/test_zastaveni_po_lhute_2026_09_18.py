"""⚖️🔴 VARIANTA C3 — zastavení po lhůtě SKUTEČNĚ zastavuje, a ⛔ ne alarm.

═══════════════════════════════════════════════════════════════════════════
🔴 NÁLEZ, KVŮLI KTERÉMU TENHLE SOUBOR VZNIKL
═══════════════════════════════════════════════════════════════════════════

18. 9. 2026 ráno se postavil **seznam** zastavitelných účelů
(`services/reconsent_policy.py`) a **vypínač** (`RECONSENT_ZASTAVIT_PO_LHUTE`).
⚠️ Odpoledne se při kontrole ukázalo, že ten přepínač ⛔ **nikdo nečte** —
tedy že varianta C existovala jako dokumentace, ⛔ ne jako chování.

⭐⭐ *Seznam, kterého se nikdo neptá, ⛔ není pravidlo — je to poznámka.*

⇒ Tenhle soubor hlídá **celý řetěz**: přepínač → výpočet → brána → appka.

═══════════════════════════════════════════════════════════════════════════
🪤 ČTYŘI PASTI, KTERÉ SE TU MĚŘÍ
═══════════════════════════════════════════════════════════════════════════

1. 🔴 **Zastavení umlčí alarm.** `care_analytics` zamyká příjem glykémií,
   `third_party_integrations` připojení CGM. ⇒ Ani jeden se ⛔ NIKDY nesmí
   zastavit — ⛔ ani „omylem", ⛔ ani „na chvíli".
2. 🪤 **Opravím to na jednom místě a myslím, že to platí.** `model_training`
   jde **mimo** `has_consent` (vlastní dávkové SQL) ⇒ musí být ošetřený
   zvlášť. Bez toho by byl jediný ze čtyř, který se ⛔ nezastaví.
3. ⏸️ **Nasazení nesmí nic změnit.** Přepínač je `False` ⇒ chování dneška
   musí zůstat ⭐ doslova stejné, ⛔ a to i v počtu dotazů do DB.
4. 🔇 **Tiché zastavení.** Kdyby se zpracování zastavilo a appka se to
   ⛔ nedozvěděla, člověk uvidí jen to, že mu něco přestalo fungovat.
   ⭐ Proto `GET /api/v1/consents` nese `zastavene_ucely`.
"""
from datetime import datetime, timedelta, timezone

import pytest

from models.consent_purpose import CONSENT_PURPOSES
from services import reconsent_policy, reconsent_stav

_NYNI = datetime.now(timezone.utc)


class SahloSeNaDatabazi(BaseException):
    """🪤🪤 ⛔ ZÁMĚRNĚ ``BaseException``, ⛔ ne ``AssertionError``.

    ⭐⭐ TOHLE VZNIKLO Z MUTACE — a je to poučné. Původně to byl
    ``AssertionError``. ⚠️ Jenže ``reconsent_stav.je_zastaveny`` je
    **fail-open**: má kolem výpočtu ``except Exception``, aby porucha
    databáze ⛔ nikomu nezastavila zpracování. ⇒ Ten ``except`` mou
    kontrolní výjimku **spolkl**, vrátil „nezastaveno" a test svítil zeleně
    ⛔ i ve chvíli, kdy se na databázi doopravdy sáhlo.

    ⭐⭐ *Zelený test, který neumí spadnout, netvrdí nic.* ⇒ Kontrolní
    výjimka musí být mimo dosah produkčního ``except Exception``.
    ⛔ Nepřepisovat zpět na ``AssertionError``.
    """


class _FalesnaDb:
    """⛔ Jakýkoli dotaz = přepínač se neptal jako první. ⭐ Měří POŘADÍ."""

    def __getattr__(self, jmeno):  # pragma: no cover — má se nikdy nezavolat
        raise SahloSeNaDatabazi(
            f"🔴 Sáhlo se na databázi (`db.{jmeno}`) i při VYPNUTÉ variantě C. "
            "⭐ `has_consent` je na horké cestě (telemetrie, ingest) — "
            "vypnutá funkce ⛔ nesmí stát ani jeden dotaz."
        )


# ═══════════════════════════════════════════════════════════════════════════
# A — ⏸️ VYPNUTO = ⛔ NIC, a to bez jediného dotazu do DB
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_pri_vypnutem_prepinaci_se_nesahne_na_databazi(monkeypatch):
    """🔴 Past 3: nasazení ⛔ nesmí změnit ⛔ ani počet dotazů."""
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", False)
    stav = await reconsent_stav.je_zastaveny(_FalesnaDb(), 1, "model_training")
    assert stav.zastaveno is False
    assert await reconsent_stav.zastavene_ucely(_FalesnaDb(), 1) == {}


@pytest.mark.asyncio
async def test_bez_stanovene_lhuty_se_taky_nesahne_na_databazi(monkeypatch):
    """❔ Lhůta `None` = *nevíme, odkdy měřit* ⇒ ⛔ nezastavovat.

    ⭐⭐ *Nevím ⛔ není nula a ⛔ není „ano".*
    """
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", None)
    assert await reconsent_stav.zastavene_ucely(_FalesnaDb(), 1) == {}


# ═══════════════════════════════════════════════════════════════════════════
# B — 🔴 ALARMOVÉ ÚČELY: ⛔ ani při zapnutém přepínači
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("ucel", ["care_analytics", "third_party_integrations"])
@pytest.mark.asyncio
async def test_alarmovy_ucel_se_nezastavi_ani_pri_zapnutem_prepinaci(
    ucel, monkeypatch
):
    """🔴🔴 NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    ⚠️ Zapnutý přepínač + účel na alarmové cestě ⇒ ⭐ pořád ⛔ NIC.
    A ⭐ dokonce **bez dotazu do databáze** — filtr podle jmenného seznamu
    stojí před ním. ⇒ Kdyby se seznam obešel, spadne to tady.
    """
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    stav = await reconsent_stav.je_zastaveny(_FalesnaDb(), 1, ucel)
    assert stav.zastaveno is False, (
        f"🔴🔴 `{ucel}` se zastavil ⇒ ⛔ uživateli PŘESTANOU CHODIT NOČNÍ "
        "HYPO ALARMY. ⭐ Ten účel ⛔ NESMÍ být v ZASTAVITELNE_PO_LHUTE."
    )


@pytest.mark.asyncio
async def test_neznamy_ucel_se_nezastavi(monkeypatch):
    """⭐ *Co není jmenovitě povolené, je zakázané.*"""
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    stav = await reconsent_stav.je_zastaveny(_FalesnaDb(), 1, "ucel_z_budoucna")
    assert stav.zastaveno is False


# ═══════════════════════════════════════════════════════════════════════════
# C — ⭐ VÝPOČET: co se počítá jako „po lhůtě"
# ═══════════════════════════════════════════════════════════════════════════

async def _vyrob_situaci(db, user_id, purpose, granted_v, aktivni_v, vznikla_pred_dny):
    """Založí v DB uživatele, aktivní verzi znění a udělený souhlas.

    ⚠️ Uživatel tu musí **skutečně vzniknout**: `user_consents.user_id` má
    cizí klíč na `users.id` (`ON DELETE CASCADE`). 🪤 Bez něj by vložení
    spadlo na porušení FK a test by hlásil úplně jinou chybu, než jakou
    doopravdy hledá.
    """
    from models.consent_version import ConsentVersion
    from models.user import User
    from models.user_consent import UserConsent
    from utils.security import hash_password

    db.add(
        User(
            id=user_id,
            email=f"c3-{user_id}@glucobite.test",
            username=f"c3user{user_id}",
            hashed_password=hash_password("TestPassword123!"),
            is_active=True,
        )
    )
    await db.flush()
    db.add(
        ConsentVersion(
            purpose=purpose,
            version=aktivni_v,
            locale="cs",
            text_hash="x" * 64,
            is_active=True,
            created_at=_NYNI - timedelta(days=vznikla_pred_dny),
        )
    )
    db.add(
        UserConsent(
            user_id=user_id,
            purpose=purpose,
            status="granted",
            consent_version=granted_v,
            locale="cs",
            granted_at=_NYNI - timedelta(days=vznikla_pred_dny + 5),
        )
    )
    await db.commit()


@pytest.mark.asyncio
async def test_po_lhute_se_opravdu_zastavi(db, monkeypatch):
    """⭐ Pozitivní případ — ⛔ bez něj by celý soubor jen tvrdil „nic se neděje"."""
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    await _vyrob_situaci(db, 4242, "model_training", 4, 5, 15)

    stav = await reconsent_stav.je_zastaveny(db, 4242, "model_training")
    assert stav.zastaveno is True
    assert stav.dnu_po_lhute == 5, "⛔ 15 dní od verze, lhůta 10 ⇒ 5 dní po lhůtě."
    assert "potvrzení" in (stav.duvod or ""), "⛔ Důvod musí být čitelný člověku."


@pytest.mark.asyncio
async def test_v_den_lhuty_jeste_neni_po_lhute(db, monkeypatch):
    """⚠️ Práh je **ostře větší** — stejně jako v dohledu.

    🪤 Kdyby tu bylo `>=`, rozešlo by se to s tím, co hlásí dohledové
    centrum, a jedno místo by tvrdilo „po lhůtě", druhé „ještě ne".
    ⭐⭐ *Dva seznamy téhož se vždycky rozejdou.*
    """
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    await _vyrob_situaci(db, 4243, "labs_docs_processing", 4, 5, 10)

    stav = await reconsent_stav.je_zastaveny(
        db, 4243, "labs_docs_processing"
    )
    assert stav.zastaveno is False


@pytest.mark.asyncio
async def test_kdo_je_potvrzeny_na_aktualni_zneni_se_nezastavi(
    db, monkeypatch
):
    """⭐ Potvrzeno ⇒ ⛔ nic, i kdyby to bylo před rokem."""
    from config import settings

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    await _vyrob_situaci(db, 4244, "crash_reports", 5, 5, 400)

    stav = await reconsent_stav.je_zastaveny(db, 4244, "crash_reports")
    assert stav.zastaveno is False


@pytest.mark.asyncio
async def test_kdo_souhlas_nikdy_nedal_neni_zastaveny(db, monkeypatch):
    """🪤 ⛔ Chybějící souhlas ⛔ NENÍ „zastavený po lhůtě".

    ⚠️ Rozdíl je praktický: appka na to má ⛔ jinou hlášku. *„Potvrďte nové
    znění"* vs. *„Zapněte si souhlas"* — a když je spleteme, pošleme
    člověka hledat tlačítko, které tam ⛔ není.
    """
    from config import settings
    from models.consent_version import ConsentVersion

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    db.add(
        ConsentVersion(
            purpose="crash_reports", version=9, locale="cs",
            text_hash="y" * 64, is_active=True,
            created_at=_NYNI - timedelta(days=99),
        )
    )
    await db.commit()

    stav = await reconsent_stav.je_zastaveny(db, 999_111, "crash_reports")
    assert stav.zastaveno is False


# ═══════════════════════════════════════════════════════════════════════════
# D — 🔗 ŘETĚZ: brána `has_consent` to opravdu honoruje
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_has_consent_vrati_false_kdyz_je_ucel_zastaveny(
    db, monkeypatch
):
    """🔴 Tohle je ta věc, která 18. 9. ráno CHYBĚLA.

    ⚠️ Bez tohohle testu by `reconsent_stav` mohl počítat správně a
    ⛔ nikdo by se ho neptal — přesně stav, ve kterém byl přepínač
    půl dne. ⭐⭐ *Seznam, kterého se nikdo neptá, ⛔ není pravidlo.*
    """
    from config import settings
    from services.consent_service import ConsentService

    await _vyrob_situaci(db, 4245, "analytics_diagnostics", 4, 5, 30)
    service = ConsentService(db)

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", False)
    assert await service.has_consent(4245, "analytics_diagnostics") is True, (
        "⛔ Při VYPNUTÉ variantě C musí souhlas platit dál — jinak by "
        "nasazení změnilo chování, aniž by to kdokoli zapnul."
    )

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    assert await service.has_consent(4245, "analytics_diagnostics") is False, (
        "🔴 `has_consent` ⛔ NEHONORUJE zastavení ⇒ varianta C je jen "
        "dokumentace. Zapojení je v `services/consent_service.py`."
    )


@pytest.mark.asyncio
async def test_has_consent_alarmovy_ucel_nezastavi_ani_po_lhute(
    db, monkeypatch
):
    """🔴🔴 Druhá pojistka na totéž — tentokrát přes skutečnou bránu."""
    from config import settings
    from services.consent_service import ConsentService

    await _vyrob_situaci(db, 4246, "care_analytics", 4, 5, 999)
    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)

    service = ConsentService(db)
    assert await service.has_consent(4246, "care_analytics") is True, (
        "🔴🔴 `care_analytics` se zastavil i přes brány ⇒ ⛔ PŘÍJEM GLYKÉMIÍ "
        "SE ZASTAVIL. To je přesně ten stav, kvůli kterému je celá varianta "
        "C postavená na jmenném seznamu."
    )


@pytest.mark.asyncio
async def test_trenink_ma_vlastni_cestu_a_taky_ji_honoruje(
    db, monkeypatch
):
    """🪤 PAST 2: `model_training` jde MIMO `has_consent`.

    ⚠️ `eligible_training_user_ids` si dělá vlastní dávkové SQL. ⇒ Kdyby se
    varianta C řešila jen v `has_consent`, byl by trénink jediný ze čtyř
    účelů, který se ⛔ nezastaví — a ⛔ nikdo by si toho nevšiml, protože
    ostatní tři by fungovaly.
    ⭐⭐ *„Opravil jsem to na jednom místě, tak to platí" je past.*
    """
    from config import settings
    from services.consent_data_gate import eligible_training_user_ids

    await _vyrob_situaci(db, 4247, "model_training", 4, 5, 30)

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", False)
    assert 4247 in await eligible_training_user_ids(db)

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    assert 4247 not in await eligible_training_user_ids(db), (
        "🔴 Uživatel po lhůtě zůstal v tréninkové množině ⇒ jeho data se "
        "dál používají k vývoji modelů, ⛔ ačkoli se nepotvrdil."
    )


# ═══════════════════════════════════════════════════════════════════════════
# E — 🔇 ⛔ TICHÉ ZASTAVENÍ: appka se to MUSÍ dozvědět
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_endpoint_rekne_appce_co_se_zastavilo(db, monkeypatch):
    """⭐⭐ *Zastavení, o kterém se člověk nedozví, je porucha.*"""
    from config import settings
    from routers.consents import get_consents
    from services.consent_service import ConsentService

    await _vyrob_situaci(db, 4248, "labs_docs_processing", 4, 5, 30)
    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", True)
    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)

    class _Uzivatel:
        id = 4248

    odpoved = await get_consents(
        current_user=_Uzivatel(), service=ConsentService(db)
    )
    klice = {z.purpose for z in odpoved.zastavene_ucely}
    assert "labs_docs_processing" in klice, (
        "🔴 Server zastavil zpracování a appce o tom ⛔ NEŘEKL ⇒ uživatel "
        "uvidí jen to, že mu něco přestalo fungovat."
    )
    polozka = next(z for z in odpoved.zastavene_ucely if z.purpose == "labs_docs_processing")
    assert polozka.duvod, "⛔ Bez důvodu je to jen příznak, ⛔ ne vysvětlení."
    assert polozka.dnu_po_lhute == 20


@pytest.mark.asyncio
async def test_endpoint_pri_vypnute_variante_nic_nehlasi(db, monkeypatch):
    """⏸️ Vypnuto ⇒ ⭐ prázdný seznam. ⛔ Ne chybějící pole, ⛔ ne `null`."""
    from config import settings
    from routers.consents import get_consents
    from services.consent_service import ConsentService

    monkeypatch.setattr(settings, "reconsent_zastavit_po_lhute", False)

    class _Uzivatel:
        id = 4249

    odpoved = await get_consents(
        current_user=_Uzivatel(), service=ConsentService(db)
    )
    assert odpoved.zastavene_ucely == []


# ═══════════════════════════════════════════════════════════════════════════
# F — 🧭 SOULAD SE SEZNAMEM
# ═══════════════════════════════════════════════════════════════════════════

def test_kazdy_zastavitelny_ucel_je_skutecny():
    nezname = sorted(set(reconsent_policy.ZASTAVITELNE_PO_LHUTE) - set(CONSENT_PURPOSES))
    assert not nezname, f"⛔ Neexistující účely v seznamu: {nezname}"


def test_zadny_alarmovy_ucel_neni_zastavitelny():
    """🔴 Třetí nezávislá pojistka na totéž. ⭐ Schválně — u téhle věci
    ⛔ nestačí jedna."""
    for ucel in ("care_analytics", "third_party_integrations"):
        assert not reconsent_policy.smi_se_zastavit(ucel)
