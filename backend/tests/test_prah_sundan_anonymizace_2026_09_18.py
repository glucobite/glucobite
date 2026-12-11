"""⭐⭐ PRÁH k≥5 SUNDÁN, MÍSTO NĚJ ANONYMIZACE — a pojistka na druhého pacienta.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
🗣️ Majitel 18. 9. 2026 (zápis `docs/BACKLOG.md`, sekce 🟡 Dohled):
*„tuhle ochranu bych sundal z celého dohledového centra a udělal to stejně
jako u stránky s pacienty… k čemu mi je, že mám chráněné soukromí, když apka,
kterou vědomě chci používat, nefunguje?"*

⭐⭐ Jádro: k-anonymita neřeší *jestli* data vidím, ale **v jaké podobě**.
Schovat souhrn ⛔ není jediný způsob ochrany; anonymizovat ho je druhý — a ten
navíc nechá dohled fungovat. U appky, která hlídá v noci, je „ochrana, která
vypne měřidlo" špatný obchod (karta `/system/ingest-health` byla pod prahem
celá `suppressed`, takže tři dny bez Oury 1.–4. 9. neměly kudy vyjít ven).

🔴 A PODMÍNKA, KTERÁ SE MUSÍ OZVAT SAMA
---------------------------------------
Má-li server JEDINÉHO pacienta (typicky provozovatele) ⇒ chrání soukromí sám před sebou. ⛔ Jakmile
přibude DRUHÝ SKUTEČNÝ pacient, jsou to cizí data a rozhodnutí se musí zvážit
znovu. ⚠️ Komentář, který nikdo nepřečte, ⛔ není pojistka — proto je z toho
strojový stav (`privacy_review_state`) a tenhle soubor ho zamyká.

⛔ Nic z toho nesahá na výpočet dávky, IOB, prahy ani na alarmovou logiku.

    cd backend && python -m pytest tests/test_prah_sundan_anonymizace_2026_09_18.py -q
"""
import os

# ── env PŘED importem app modulů (stejný trik jako tests/conftest.py) ────────
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

from services import admin_dashboard_service as ads  # noqa: E402


# ═══════════════════════════════════════════════════════════════════════════
# 1) PRÁH JE SUNDANÝ — ⛔ NE SNÍŽENÝ
# ═══════════════════════════════════════════════════════════════════════════

def test_prah_je_sundany_ne_snizeny():
    """⭐ `K_THRESHOLD` zůstává PĚT — mění se to, že už nic neschovává.

    ⛔ Snížení prahu (např. na 2) bylo výslovně NEDOPORUČENO: dělalo by to
    totéž, jen míň nápadně, a zároveň by to zlikvidovalo jediné číslo, podle
    kterého se pozná, jak velká kohorta by na k-anonymitu stačila.
    """
    assert ads.K_THRESHOLD == 5
    assert ads.AGGREGATE_K_SUPPRESSION is False


def test_suppress_aggregate_pod_prahem_uz_neschovava():
    """⭐ Jádro rozhodnutí: kohorta 0/1/4 (pod k≥5) se už ⛔ NESCHOVÁVÁ."""
    for cohort in (0, 1, 2, 4, 5, 100):
        assert ads.suppress_aggregate(cohort) is False


def test_suppress_aggregate_nevydava_nevim_za_suppression():
    """⚠️ ``None`` = „kohortu neumíme spočítat". ⛔ To ⛔ NENÍ důvod schovávat.

    Schovat poruchu za „chráníme soukromí" je přesně ta lež, kterou dohled
    ⛔ dělat nesmí — volající z toho musí udělat ``unknown``.
    """
    assert ads.suppress_aggregate(None) is False


def test_vypinac_vraci_puvodni_chovani_jednim_radkem(monkeypatch):
    """⭐ Cesta ZPĚT musí být jeden řádek, ⛔ ne sedm větví.

    ⛔ Kdyby se práh vracel po částech, dopadne to jako vždycky: část dohledu
    schovává, část ne, a nikdo neví která.
    """
    monkeypatch.setattr(ads, "AGGREGATE_K_SUPPRESSION", True)
    assert ads.suppress_aggregate(1) is True
    assert ads.suppress_aggregate(4) is True
    assert ads.suppress_aggregate(5) is False
    # ⛔ Se zapnutou suppression je „nevíme" fail-closed (schovat).
    assert ads.suppress_aggregate(None) is True


# ═══════════════════════════════════════════════════════════════════════════
# 2) NÁHRADNÍ OCHRANA: ANONYMIZACE (vzor `/patients`)
# ═══════════════════════════════════════════════════════════════════════════

def test_anonymization_meta_rekne_ze_je_to_jeden_clovek():
    """🔴 „Medián napříč uživateli" nad kohortou 1 je hodnota JEDNOHO člověka.

    ⭐ Obrazovka to ⛔ nesmí hádat z počtu řádků — dostane to strojově.
    """
    meta = ads.anonymization_meta(1)
    assert meta["single_subject"] is True
    assert meta["below_k"] is True
    assert meta["cohort_size"] == 1
    assert meta["mode"] == ads.ANONYMIZATION_MODE


def test_anonymization_meta_prazdna_kohorta_neni_jeden_clovek():
    """⚠️ Kohorta 0 ⛔ NENÍ „jeden člověk" — je to „žádný".

    ⛔ Popisek „hodnota jednoho člověka" by nad prázdným řezem lhal úplně
    stejně jako „medián napříč uživateli" nad jedním.
    """
    meta = ads.anonymization_meta(0)
    assert meta["single_subject"] is False
    assert meta["cohort_size"] == 0


def test_anonymization_meta_nad_prahem_uz_je_opravdu_agregat():
    meta = ads.anonymization_meta(7)
    assert meta["single_subject"] is False
    assert meta["below_k"] is False


def test_anonymization_meta_nevi_zustava_nevim():
    """⛔ Neznámá kohorta ⛔ nesmí být vydávána za „je nás dost" ani za „jsem sám"."""
    meta = ads.anonymization_meta(None)
    assert meta["single_subject"] is None
    assert meta["below_k"] is None
    assert meta["cohort_size"] is None


def test_anonymization_mode_je_verzovany():
    """⚠️ Kdyby se způsob anonymizace změnil, ⛔ nesmí to projít tiše."""
    assert ads.ANONYMIZATION_MODE.endswith("_v1")


# ═══════════════════════════════════════════════════════════════════════════
# 3) 🔴 POJISTKA: PŘIBYL DRUHÝ SKUTEČNÝ PACIENT
# ═══════════════════════════════════════════════════════════════════════════

def test_jeden_pacient_revizi_nevyzaduje():
    """⭐ Majitel sám ⇒ chrání soukromí sám před sebou ⇒ rozhodnutí platí."""
    assert ads.privacy_review_state(0) == "not_required"
    assert ads.privacy_review_state(1) == "not_required"


def test_druhy_skutecny_pacient_spusti_revizi():
    """🔴 JÁDRO CELÉ PODMÍNKY — tohle je ta „strojová" podoba komentáře.

    ⛔ Jakmile jsou v systému cizí data, úvaha „chráním se sám před sebou"
    padá a anonymizace přestává být formalita.

    ⭐ T1-29 / O14 A (29. 9. 2026): majitel druhého skutečného pacienta
    (tester 1) výslovně potvrdil ⇒ BEZ potvrzení (``confirmed_for=None``) platí
    tahle podmínka beze změny; s potvrzením se pojistka posouvá na 3. pacienta
    (zamyká `test_t1d_soukromi_potvrzeno_2026_09_29.py`).
    """
    assert ads.privacy_review_state(2, confirmed_for=None) == "required"
    assert ads.privacy_review_state(17, confirmed_for=None) == "required"
    assert ads.privacy_review_state(3) == "required"


def test_neznamy_pocet_pacientu_neni_poplach_ani_zelena():
    """❔ Tři stavy, ⛔ ne dva.

    ⛔ ZÁMĚRNĚ ⛔ ne ``required``: pojistka, která zvoní při každém škytnutí
    databáze, se do třetího dne naučí ignorovat — a pak proteče ta skutečná.
    ⛔ A ⛔ ne ``not_required``: to by bylo tvrzení, které jsme nenaměřili.
    """
    assert ads.privacy_review_state(None) == "unknown"


def test_limit_je_jeden_pacient():
    """⚠️ Limit je součást rozhodnutí, ⛔ ne konfigurace — drž ho na 1."""
    assert ads.PRIVACY_REVIEW_PATIENT_LIMIT == 1


# ═══════════════════════════════════════════════════════════════════════════
# 4) ⛔ ČEHO SE TOHLE ROZHODNUTÍ NEDOTÝKÁ
# ═══════════════════════════════════════════════════════════════════════════

def test_per_pacientsky_rez_zustava_bez_k_anonymity():
    """⛔ `/patients` k≥5 ZÁMĚRNĚ nikdy neměl — a tenhle balík to ⛔ nemění.

    Otázka „funguje TOMUHLE člověku hypo alarm?" je z definice individuální;
    zprůměrovat ji přes pět lidí znamená ji nezodpovědět. ⭐ Kompenzuje se to
    pseudonymem a tím, že v řezu ⛔ není ani jedna zdravotní hodnota.
    """
    from services.patient_ops_service import pseudonym

    label = pseudonym(1, salt="test")
    assert label.startswith("P-") and len(label) == 8
    # ⛔ Stejný vstup ⇒ stejný štítek (jinak by řádky v dohledu „skákaly").
    assert pseudonym(1, salt="test") == label
    assert pseudonym(2, salt="test") != label
