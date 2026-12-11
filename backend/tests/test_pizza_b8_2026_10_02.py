"""B8 — Pizza dávka (medicínský audit 2026-10, implementace 2. 10. 2026).

Runbook ``docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md``
kap. B8 + odpovědi majitele ``NOC-OTAZKY-2026-10-01.md`` (B20–B28, B7):

* **B8.1** (M-040) druhá dávka jen když jídlo mělo PRVNÍ dávku; nejdřívější
  bolus v [−30 min, +6 h] (⛔ ne ``other_meal``, ⛔ ne prostřik) je první dávka
  vždy; ``pizza_label == "ne"`` ⇒ ne. ⛔ Potlačení v detekci z křivky beze
  změny (B21 — stará ``je_druha_davka_pizzy``).
* **B8.1b** (M-049) detekce jen z platných protokolů (``shared_bolus`` ne,
  jen nejnovější protokol jídla).
* **B8.2** (M-041) dotaz „Byla to pizza dávka?" (čistá funkce), migrace 0097.
* **B8.4** (M-045, K3, K13) strop 30 U i v ``unscaled_*``, osobní maximum,
  upozornění nad 40 % TDD (číslo se nemění).

„Dnes spadne → po opravě projde": testy označené ⭐ na kódu před B8 padaly
(funkce/klíče neexistovaly nebo větve ``unscaled_*`` strop obcházely).
Bez DB (FakeDb / čisté funkce); testy s DB jsou v
``test_pizza_detekce_protokoly_2026_10_02.py`` (běží až na serveru).
Čísla jsou testovací, ne doporučení dávky.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

import services.meal_protocol_service as mps


def _b(off, amount=1.0, **kw):
    return {"type": "bolus", "time_offset_min": off, "amount": amount, **kw}


_MEAL = {"type": "meal", "time_offset_min": 0, "portions": 1.0}


def _jidlo(*bolusy):
    akce = [*bolusy, _MEAL]
    akce.sort(key=lambda a: a["time_offset_min"])
    return akce


# ═══════════════════════════════════════════════════════════════════════════
# B8.1 — klasifikace druhé dávky (runbook: povinné modelové situace)
# ═══════════════════════════════════════════════════════════════════════════

def test_b81_jedina_davka_v_plus_47_neni_pizza_2026_10_02():
    """⭐ Zpětně zapsané jídlo s jedinou dávkou v +47 min: dávka je PRVNÍ
    (pozdní) dávka, ne druhá. Dřív: > 30 min ⇒ „druhá dávka"."""
    assert mps.druhe_davky_pizzy(_jidlo(_b(47, 6.0, linked_to="this_meal"))) == []


def test_b81_12u_v_plus2_a_10u_v_plus90_je_pizza_10u_2026_10_02():
    akce = _jidlo(_b(2, 12.0, linked_to="this_meal"), _b(90, 10.0, linked_to="unlinked"))
    druhe = mps.druhe_davky_pizzy(akce)
    assert [a["amount"] for a in druhe] == [10.0]


def test_b81_davka_minus15_a_plus90_je_pizza_2026_10_02():
    akce = _jidlo(_b(-15, 6.0, linked_to="this_meal"), _b(90, 3.0))
    assert [a["time_offset_min"] for a in mps.druhe_davky_pizzy(akce)] == [90]


def test_b81_korekce_plus130_s_label_ne_neni_pizza_2026_10_02():
    """⭐ Dávka označená „Ne, korekce" se nepočítá (dřív label neexistoval)."""
    akce = _jidlo(_b(0, 6.0, linked_to="this_meal"),
                  _b(130, 2.0, linked_to="unlinked", pizza_label="ne"))
    assert mps.druhe_davky_pizzy(akce) == []


def test_b81_label_ano_se_pocita_2026_10_02():
    akce = _jidlo(_b(0, 6.0, linked_to="this_meal"), _b(130, 2.0, pizza_label="ano"))
    assert [a["amount"] for a in mps.druhe_davky_pizzy(akce)] == [2.0]


def test_b81_davka_k_jinemu_jidlu_neni_prvni_ani_druha_2026_10_02():
    """B22: dávka k jinému jídlu (dezert v +5) není první dávka tohoto jídla
    ⇒ nepřiřazená +60 je první dávka (pozdní) ⇒ žádná druhá."""
    akce = _jidlo(_b(5, 2.0, linked_to="other_meal"), _b(60, 4.0, linked_to="unlinked"))
    assert mps.druhe_davky_pizzy(akce) == []


def test_b81_prostrik_neni_prvni_davka_2026_10_02():
    akce = _jidlo(_b(0, 2.0, is_prime=True), _b(75, 5.0))
    assert mps.druhe_davky_pizzy(akce) == []


def test_b81_davka_pred_oknem_minus30_neni_prvni_2026_10_02():
    """B20: okno první dávky je [−30 min, +6 h] — korekce v −60 není první
    dávka jídla ⇒ +2 je první a +90 druhá."""
    akce = _jidlo(_b(-60, 1.0), _b(2, 6.0, linked_to="this_meal"), _b(90, 3.0))
    assert akce[mps.prvni_davka_jidla(akce)]["time_offset_min"] == 2
    assert [a["time_offset_min"] for a in mps.druhe_davky_pizzy(akce)] == [90]


def test_b81_bez_davky_v_okne_zadna_druha_2026_10_02():
    assert mps.prvni_davka_jidla(_jidlo(_b(-60, 1.0))) is None
    assert mps.druhe_davky_pizzy(_jidlo(_b(-60, 1.0))) == []
    assert mps.druhe_davky_pizzy([]) == []
    assert mps.druhe_davky_pizzy(None) == []


def test_b21_potlaceni_z_krivky_ctete_starou_funkci_beze_zmeny_2026_10_02():
    """⛔ B8.5 / NOC-OTAZKY B21: stará `je_druha_davka_pizzy` (potlačení rušivé
    dávky v detekci z křivky) se nemění — jediná +47 pro ni dál je „druhá"."""
    assert mps.je_druha_davka_pizzy(_b(47, 6.0, linked_to="this_meal"))
    assert mps.je_druha_davka_pizzy(_b(130, 2.0, pizza_label="ne"))
    assert not mps.je_druha_davka_pizzy(_b(47, 6.0, linked_to="other_meal"))


# ═══════════════════════════════════════════════════════════════════════════
# B8.2 — „Byla to pizza dávka?" (čistá část)
# ═══════════════════════════════════════════════════════════════════════════

def test_b82_ptat_se_u_druhe_davky_2026_10_02():
    akce = _jidlo(_b(0, 6.0, linked_to="this_meal"), _b(90, 3.0, tato_davka=True))
    assert mps.pizza_dotaz_pro_davku(akce, 90) is True


def test_b82_neptat_se_u_prvni_davky_2026_10_02():
    akce = _jidlo(_b(47, 6.0, tato_davka=True))
    assert mps.pizza_dotaz_pro_davku(akce, 47) is False


def test_b82_neptat_se_u_oznacene_ani_po_6h_2026_10_02():
    oznacena = _jidlo(_b(0, 6.0), _b(90, 3.0, tato_davka=True, pizza_label="ano"))
    assert mps.pizza_dotaz_pro_davku(oznacena, 90) is False
    korekce = _jidlo(_b(0, 6.0), _b(90, 3.0, tato_davka=True, pizza_label="ne"))
    assert mps.pizza_dotaz_pro_davku(korekce, 90) is False
    pozde = _jidlo(_b(0, 6.0), _b(370, 3.0, tato_davka=True))
    assert mps.pizza_dotaz_pro_davku(pozde, 370) is False


def test_b82_neptat_se_do_30_min_2026_10_02():
    akce = _jidlo(_b(0, 6.0), _b(25, 1.0, tato_davka=True))
    assert mps.pizza_dotaz_pro_davku(akce, 25) is False


def test_b82_hodnoty_labelu_2026_10_02():
    assert mps.PIZZA_LABELS == ("ano", "ne")


class _D:
    """Minimální dávka pro `pizza_dotaz_k_davce` (vyřazení bez DB)."""

    def __init__(self, **kw):
        self.is_deleted = False
        self.is_prime = False
        self.insulin_type = "rapid"
        self.pizza_label = None
        self.__dict__.update(kw)


@pytest.mark.asyncio
@pytest.mark.parametrize("kw", [
    {"is_prime": True}, {"is_deleted": True}, {"insulin_type": "long"},
    {"pizza_label": "ano"}, {"pizza_label": "ne"},
])
async def test_b82_dotaz_k_davce_vyradi_bez_dotazu_do_db_2026_10_02(kw):
    """Prostřik, smazaná, bazál a už označená dávka ⇒ `None` (db se nečte)."""
    assert await mps.pizza_dotaz_k_davce(None, 1, _D(**kw)) is None


def test_b82_migrace_0097_navazuje_na_0096_a_je_aditivni_2026_10_02():
    p = (Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0097_pizza_label.py")
    spec = importlib.util.spec_from_file_location("m0097", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0097", "0096")
    src = p.read_text(encoding="utf-8")
    assert "add_column" in src and "nullable=True" in src
    assert "drop_column" in src  # jen v downgrade
    assert src.count("drop_column") == 1


def test_b82_model_ma_pizza_label_2026_10_02():
    from models.insulin_dose import InsulinDose

    col = InsulinDose.__table__.c.pizza_label
    assert col.nullable is True
    assert col.type.length == 4


# ═══════════════════════════════════════════════════════════════════════════
# B8.1b — jen platné protokoly (dotaz)
# ═══════════════════════════════════════════════════════════════════════════

class _PrazdnyVysledek:
    def scalars(self):
        return self

    def all(self):
        return []

    def scalar(self):
        return None


class _ZachytDb:
    def __init__(self):
        self.dotazy = []

    async def execute(self, stmt):
        self.dotazy.append(stmt)
        return _PrazdnyVysledek()


@pytest.mark.asyncio
async def test_b81b_dotaz_vyradi_sdileny_bolus_a_duplicity_2026_10_02():
    """⭐ Dotaz na protokoly jídla nově filtruje `shared_bolus` a bere jen
    NEJNOVĚJŠÍ protokol jídla (stejně jako kalkulačka). Dřív ani jedno."""
    db = _ZachytDb()
    r = await mps._detect_from_protocols(db, 1, 10)
    assert r["reason"] == "insufficient_data"
    sql = str(db.dotazy[0].compile(compile_kwargs={"literal_binds": True}))
    assert "shared_bolus" in sql
    assert "meal_protocols_1.id > meal_protocols.id" in sql


# ═══════════════════════════════════════════════════════════════════════════
# B8.4 — velikost a stropy
# ═══════════════════════════════════════════════════════════════════════════

def _norm(doses, portions=None, *, cat=None, mult=None):
    return mps._normalize_second_dose(
        second_doses=doses,
        second_dose_portions=portions if portions is not None else [None] * len(doses),
        catalog_portion_value=cat,
        portion_multiplier=mult,
    )


def test_b84_10_5u_se_ukaze_2026_10_02():
    """Typických ~10 U: 10,5 U se ukáže (dřív strop 10 U ⇒ skryto)."""
    r = _norm([10.5, 10.5, 10.5], [1.0, 1.0, 1.0], cat=1.0, mult=1.0)
    assert r["avg_second_dose"] == 10.5
    assert r["second_dose_basis"] == "scaled_to_portion"
    assert r["second_dose_usual_max"] == 10.5
    assert r["second_dose_above_usual_max"] is False


def test_b84_31u_skryto_2026_10_02():
    r = _norm([31.0, 31.0, 31.0], [1.0, 1.0, 1.0], cat=1.0, mult=1.0)
    assert r["avg_second_dose"] is None
    assert r["second_dose_basis"] == "hidden_above_absolute_max"


@pytest.mark.parametrize("kw", [
    {},                                   # unscaled_no_portion_context
    {"mult": 1.0},                        # unscaled_no_catalog_portion
    {"mult": 1.0, "cat": 1.0},            # unscaled_missing_protocol_portions
])
def test_b84_unscaled_31u_skryto_2026_10_02(kw):
    """⭐ M-045: větve `unscaled_*` dřív strop obcházely (31 U se ukázalo)."""
    r = _norm([31.0, 31.0, 31.0], **kw)
    assert r["avg_second_dose"] is None
    assert r["second_dose_basis"] == "hidden_above_absolute_max"


def test_b84_unscaled_pod_stropem_beze_zmeny_cisla_2026_10_02():
    r = _norm([2.0, 3.0, 1.0])
    assert r["avg_second_dose"] == 2.0
    assert r["second_dose_basis"] == "unscaled_no_portion_context"
    assert r["second_dose_usual_max"] == 3.0
    assert r["second_dose_above_usual_max"] is False


def test_b84_osobni_max_prepoctene_na_porci_2026_10_02():
    """🟡 R4 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    dřív NOC-OTAZKY B25 max(dávka × ref / porce) × násobek = 4,0 U ⇒ bez
    upozornění. Nově osobní max = největší skutečně podaná dávka = 3,0 U ⇒
    vydané 4,0 U je nad ním (číslo beze změny, jen upozornění)."""
    r = _norm([2.0, 3.0], [1.0, 1.5], cat=1.0, mult=2.0)
    assert r["avg_second_dose"] == 4.0
    assert r["second_dose_usual_max"] == 3.0
    assert r["second_dose_basis"] == "scaled_above_usual_max"


def test_b84_osobni_max_10_vydane_12_nad_maximem_2026_10_02():
    """Runbook: osobní max 10, vydané 12 ⇒ nad osobním maximem, číslo se UKÁŽE.
    (S průměrem z týchž dávek nastat nemůže — pojistka pro budoucí učení
    B26.6; tady přímo přes společnou pomůcku.)"""
    out = dict(mps._SECOND_DOSE_EMPTY)
    out["avg_second_dose"] = 12.0
    r = mps._unscaled_se_stropy(out, "unscaled_no_portion_context", [10.0])
    assert r["avg_second_dose"] == 12.0
    assert r["second_dose_usual_max"] == 10.0
    assert r["second_dose_above_usual_max"] is True


def test_b84_scaled_above_usual_max_vetev_2026_10_02():
    """🟡 R4 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení —
    monkeypatch nahrazen skutečným výpočtem): dávky 8 / 10 / 9 U při 1 porci,
    teď 2 porce ⇒ 18 U ⇒ nad dosavadním maximem 10 U (dřív bez upozornění)."""
    r = _norm([8.0, 10.0, 9.0], [1.0, 1.0, 1.0], cat=1.0, mult=2.0)
    assert r["avg_second_dose"] == 18.0
    assert r["second_dose_usual_max"] == 10.0
    assert r["second_dose_basis"] == "scaled_above_usual_max"
    assert r["second_dose_above_usual_max"] is True


def test_b84_tvar_klicu_stejny_ve_vsech_vetvich_2026_10_02():
    for r in (_norm([]), _norm([2.0]), _norm([2.0], [1.0], cat=1.0, mult=1.0),
              _norm([31.0])):
        assert set(r) == set(mps._SECOND_DOSE_EMPTY)


def test_b84_tdd40_17u_pri_tdd_40_upozorni_2026_10_02():
    """TDD 40, vydané 17 U ⇒ řádek „víc než 40 %" (16 U). Číslo se nemění."""
    r = mps.pizza_tdd40(17.0, 40.0)
    assert r == {
        "second_dose_tdd_avg": 40.0,
        "second_dose_tdd40_limit_u": 16.0,
        "second_dose_above_tdd40": True,
    }
    assert mps.pizza_tdd40(16.0, 40.0)["second_dose_above_tdd40"] is False


def test_b84_tdd40_bez_tdd_nebo_bez_cisla_2026_10_02():
    assert mps.pizza_tdd40(17.0, None)["second_dose_tdd_avg"] is None
    assert mps.pizza_tdd40(17.0, None)["second_dose_above_tdd40"] is False
    assert mps.pizza_tdd40(None, 40.0)["second_dose_above_tdd40"] is False


def test_b84_pridej_tdd40_nemeni_cislo_2026_10_02():
    pizza = {"detected": True, "avg_second_dose": 17.0}
    r = mps.pridej_tdd40(pizza, 40.0)
    assert r["avg_second_dose"] == 17.0
    assert r["second_dose_above_tdd40"] is True
    assert pizza == {"detected": True, "avg_second_dose": 17.0}  # vstup nedotčen


# ═══════════════════════════════════════════════════════════════════════════
# B8.2 — API: odpověď u dávky (schéma, bez DB)
# ═══════════════════════════════════════════════════════════════════════════

def test_b82_api_schema_odpovedi_2026_10_02():
    """Jen `ano` / `ne` / null; prázdné tělo odpověď potichu nesmaže."""
    from pydantic import ValidationError

    from routers.insulin import PizzaLabelUpdate

    assert PizzaLabelUpdate(pizza_label="ano").pizza_label == "ano"
    assert PizzaLabelUpdate(pizza_label="ne").pizza_label == "ne"
    assert PizzaLabelUpdate(pizza_label=None).pizza_label is None
    with pytest.raises(ValidationError):
        PizzaLabelUpdate(pizza_label="mozna")
    with pytest.raises(ValidationError):
        PizzaLabelUpdate()


def test_b82_api_cesty_existuji_2026_10_02():
    from routers.insulin import router

    cesty = {(r.path, tuple(sorted(r.methods))) for r in router.routes}
    assert ("/insulin/pizza-dotazy", ("GET",)) in cesty
    assert ("/insulin/doses/{dose_id}/pizza-label", ("GET",)) in cesty
    assert ("/insulin/doses/{dose_id}/pizza-label", ("PATCH",)) in cesty
