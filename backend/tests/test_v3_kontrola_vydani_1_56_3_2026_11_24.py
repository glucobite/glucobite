"""⭐ Po KONTROLE vydání 1.56.3 (auditor 20. 11. 2026) — V3-2 až V3-5 + CSS
``-apple-system`` (agent dokumentace 24. 11. 2026). Schválil majitel 24. 11. 2026.

Zdroj: ``docs/audit-overeni-2026-10-02/KONTROLA-VYDANI-1.56.3-2026-11-20.md``.

* **CSS** ``routers/report_html.py`` ``_SHELL_CSS``: ``-apple-systém`` (pozůstatek
  hromadného převodu diakritiky) ⇒ ``-apple-system``. Hlídá i obecně: žádný
  CSS token (``-slovo-slovo``) v řetězcích šablony nemá diakritiku.
* **V3-2** ``locales/cs.py``: ``report.rapid_insulin`` „Rychly inzulin" a
  ``report.p3b.week_2`` „/tyden" zůstaly bez diakritiky ⇒ anglická zpráva psala
  „Rapid insulin" místo „Rapid-acting insulin". Holé „Rychlý inzulin" už má
  ``report.b7.rychly_inzulin`` (řádek „Aktivní inzulin: …", EN „Rapid insulin")
  ⇒ fragment řádku „Kvalita dat" nese značku buňky ``<td>…</td>`` a legenda grafu
  vlastní fragment ``</span>…</span>`` (delší fragment se nahrazuje dřív).
  Strážce: každý fragment šablony s EN překladem ho má dál (katalog nesmí
  zaostat za šablonou jen o diakritiku) a žádný český fragment nemá dva různé
  EN překlady (pořadí nahrazování by bylo náhodné).
* **V3-3** čísla poslední VYDANÉ verze (1.56.4) ke golden B4: otisk posloupnosti
  čísel viditelného textu pro 4 scénáře × cs / en. Golden B4 je od 1.56.3 nový
  render ⇒ sám „beze změny proti minulé verzi" nedokazuje; tenhle otisk ano.
  Vznikl 24. 11. 2026 renderem modulů zprávy z HEAD ``93c3afd3f`` (= vydaná
  1.56.4) a je shodný s renderem po těchto opravách (jen texty).
  ⚠️ Při vydání verze, která čísla zprávy SCHVÁLENĚ mění, otisk přepsat
  (a připsat sem verzi a důvod).
* **V3-4** ``MEDICAL_TEXT_VERSION`` ``2026-07-p05.v1`` ⇒ ``2026-11-p05.v2``.
* **V3-5** bloky dne se porovnávají podle KLÍČE okna (``key`` z
  ``denni_okna.BLOKY_DNE``), ⛔ ne podle popisku ``== "Ráno"``.

⛔ Výpočty, prahy, dávka, IOB ani alarmy se nemění. Bez DB.
"""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import re
import unicodedata
from pathlib import Path

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from services import denni_okna
from utils.i18n import localize_report_html

_BACKEND = Path(__file__).resolve().parents[1]
_SABLONA = ("routers/report_html.py", "routers/export_report.py", "services/denni_okna.py",
            "services/report_zdroje.py", "services/iob_parametry.py")
_DIAKRITIKA = "ěščřžýáíéúůťďňóĚŠČŘŽÝÁÍÉÚŮŤĎŇÓ"


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


def _bez_diakritiky(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if not unicodedata.combining(c))


def _retezce_sablony() -> str:
    """Všechny řetězce šablony zprávy (⛔ docstringy a komentáře — ty staré
    znění záměrně citují). Části f-stringu oddělené ``\\x00`` (místo dosazení)."""
    kusy: list[str] = []
    for rel in _SABLONA:
        strom = ast.parse((_BACKEND / rel).read_text(encoding="utf-8"))
        docstringy = {id(n.value) for n in ast.walk(strom)
                      if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                      and isinstance(n.value.value, str)}
        for n in ast.walk(strom):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstringy:
                kusy.append(n.value)
            elif isinstance(n, ast.JoinedStr):
                kusy.append("".join(v.value if isinstance(v, ast.Constant) else "\x00"
                                    for v in n.values))
    return "\x01".join(kusy)


# ═════════════════════════════════════════════════════════════════════════════
# CSS -apple-system
# ═════════════════════════════════════════════════════════════════════════════

def test_shell_css_apple_system_bez_diakritiky_2026_11_24():
    """Dnes spadne: ``font-family:-apple-systém`` (prohlížeč pravidlo zahodí)."""
    assert "font-family:-apple-system,BlinkMacSystemFont" in rh._SHELL_CSS
    assert "systém" not in rh._SHELL_CSS


def test_css_tokeny_sablony_bez_diakritiky_2026_11_24():
    """Žádný CSS / JS token tvaru ``-slovo-slovo`` (``-apple-system``,
    ``-webkit-…``) v řetězcích šablony nemá diakritiku — hromadný převod
    diakritiky sahal i mimo texty."""
    vzor = re.compile(r"(?<![\w-])-[a-z]+-[\w-]*[%s][\w-]*" % _DIAKRITIKA)
    nalezy = sorted(set(vzor.findall(_retezce_sablony())))
    assert nalezy == [], nalezy


# ═════════════════════════════════════════════════════════════════════════════
# V3-2 — fragmenty katalogu × šablona
# ═════════════════════════════════════════════════════════════════════════════

def test_v3_2_rychly_inzulin_anglicky_jako_do_1_56_2_2026_11_24():
    """Dnes spadne: „Kvalita dat" i legenda = „Rapid insulin" (fragment
    „Rychly inzulin" v katalogu šablonu s „Rychlý inzulin" minul)."""
    radek = localize_report_html("<tr><td>Rychlý inzulin</td><td>Chybí</td></tr>", "en")
    assert radek == "<tr><td>Rapid-acting insulin</td><td>Missing</td></tr>"
    legenda = localize_report_html(
        '<span><span style="display:inline-block"></span>Rychlý inzulin</span>', "en")
    assert legenda == '<span><span style="display:inline-block"></span>Rapid-acting insulin</span>'
    # řádek IOB (název podtypu „other" z iob_parametry) zůstává „Rapid insulin"
    assert localize_report_html("Aktivní inzulin: Rychlý inzulin 4 h", "en") == \
        "Active insulin: Rapid insulin 4 h"
    assert "/week" in localize_report_html("<span>2/týden</span>", "en")
    assert cs.REPORT_TEXTS["report.p3b.week_2"] == "/týden"


#: Katalog má tvar s diakritikou, šablona jen ASCII DATOVÝ KLÍČ (``root_cause``,
#: jistota vzorce) — záměrně beze změny kvůli barvám a počtům
#: (``report_html.py`` „Klíče = root_cause …"), zobrazuje se přes popisky
#: s diakritikou. Auditor 20. 11. 2026: 11 datových klíčů, „nezobrazují se".
_ZAMERNE_ASCII_DATOVE_KLICE = frozenset({
    "report.p3b.basal_overlap_2", "report.p3b.large_bolus_2",
    "report.p3b.late_tail_effect_fatty_meal", "report.p3b.physical_exertion_2",
    "report.p3b.preliminary", "report.p3b.probable",
    "report.p3b.probably_correction_without_meal_record",
    "report.p3b.probably_tail_effect_unrecorded_meal",
    "report.p3b.prolonged_fasting_if_2", "report.p3b.reliable", "report.p3b.undetermined",
})


def test_v3_2_kazdy_fragment_sablony_s_en_prekladem_ho_ma_dal_2026_11_24():
    """Fragment katalogu, který v šabloně NENÍ, ale šablona má stejný text
    jen s jinou diakritikou ⇒ katalog zaostal za šablonou ⇒ anglická zpráva
    ten text nepřeloží. Dnes spadne: ``report.rapid_insulin`` („Rychly inzulin")
    a ``report.p3b.week_2`` („/tyden")."""
    text = _retezce_sablony()
    slozeny = _bez_diakritiky(text)
    src, tgt = cs.REPORT_TEXTS, en.REPORT_TEXTS
    # Jiný klíč se STEJNÝM textem (až na diakritiku) i STEJNÝM EN překladem,
    # který v šabloně je ⇒ překlad funguje (starý duplikát, např. d8 × r1).
    presne = {(_bez_diakritiky(src[k]), tgt[k]) for k in src.keys() & tgt.keys()
              if src[k] in text}
    zaostale = sorted(
        k for k in src.keys() & tgt.keys()
        if src[k] != tgt[k] and src[k] not in text
        and _bez_diakritiky(src[k]) in slozeny
        and (_bez_diakritiky(src[k]), tgt[k]) not in presne)
    assert set(zaostale) == _ZAMERNE_ASCII_DATOVE_KLICE, sorted(
        set(zaostale) ^ _ZAMERNE_ASCII_DATOVE_KLICE)


def test_v3_2_zadny_cesky_fragment_se_dvema_en_preklady_2026_11_24():
    """Dva klíče se stejným českým textem a jiným EN ⇒ vyhraje náhodný
    (stejná délka, pořadí z množiny). Proto ``report.rapid_insulin`` nesmí být
    holé „Rychlý inzulin" (to má ``report.b7.rychly_inzulin``)."""
    preklady: dict[str, set[str]] = {}
    for k, v in cs.REPORT_TEXTS.items():
        if k in en.REPORT_TEXTS:
            preklady.setdefault(v, set()).add(en.REPORT_TEXTS[k])
    dvojznacne = {v: p for v, p in preklady.items() if len(p) > 1}
    assert dvojznacne == {}, dvojznacne


# ═════════════════════════════════════════════════════════════════════════════
# V3-3 — čísla poslední vydané verze ke golden B4
# ═════════════════════════════════════════════════════════════════════════════

#: scénář_jazyk → (počet čísel, sha256 JSON posloupnosti čísel viditelného textu)
#: render vydané verze **1.56.4** (HEAD ``93c3afd3f``, 24. 11. 2026).
_CISLA_VYDANE_1_56_4 = {
    "box_d86_r055_cs": (1863, "ead085c67e6ecc48e813af2a05e50f550290c3cf141f7cc7348fa01b46c9350f"),
    "box_d86_r055_en": (1858, "6539e93f7d29039a23e3c489279897de105348955c2b93453d6cdbb0875cd9cb"),
    "r085_cs": (1786, "c6d274e6b979d4514dbb42d0811cb0dc2b5879a9c60542d720c9d1027007cae9"),
    "r085_en": (1781, "421273f8057a80fc1d3caaaf58fa9f56ae3220f7256fe4de9eb6eece9a1ee6b1"),
    "r_minus080_cs": (1806, "5b7f8a25da6de0e160b2f94905ce0dc02d2cf4df94f3de33b633680ce57583e8"),
    "r_minus080_en": (1801, "50c2714b8b3b2fff744ac92922903b1418fd0fa6ed4ea44df4f2e09c17d1701b"),
    "vychozi_cs": (1788, "0aa336c22dcd6a6b03ae01f6f6150251decc45b15fffcc0ac40d3b94725f6f79"),
    "vychozi_en": (1783, "f9c03f1e1e2e86003f3daa3149915c580d4131e8aad9b16bfea584ce8dc342bf"),
}


def test_v3_3_cisla_zpravy_shodna_s_vydanou_1_56_4_2026_11_24():
    """Všechna čísla viditelného textu (pořadí i hodnoty) = render vydané
    1.56.4. Změna čísla, zaokrouhlení nebo formátu ⇒ spadne (na rozdíl od
    golden B4, který je od 1.56.3 render nového kódu)."""
    from tests import test_b4_texty_reportu_golden_2026_11_05 as b4

    assert {f"{s}_{jaz}" for s in b4.SCENARE for jaz in b4.LOCALES} == set(_CISLA_VYDANE_1_56_4)
    for s in b4.SCENARE:
        for jaz in b4.LOCALES:
            cisla = b4._cisla(b4.render(s, jaz))
            otisk = hashlib.sha256(json.dumps(cisla, ensure_ascii=False).encode("utf-8")).hexdigest()
            assert (len(cisla), otisk) == _CISLA_VYDANE_1_56_4[f"{s}_{jaz}"], (s, jaz, len(cisla))


# ═════════════════════════════════════════════════════════════════════════════
# V3-4 — MEDICAL_TEXT_VERSION
# ═════════════════════════════════════════════════════════════════════════════

def test_v3_4_medical_text_version_zvednuta_2026_11_24():
    """Dnes spadne: verze textů je od 7 / 2026 pořád ``2026-07-p05.v1``."""
    assert cs.MEDICAL_TEXT_VERSION == en.MEDICAL_TEXT_VERSION == "2026-11-p05.v2"
    out = localize_report_html("<html><head></head><body></body></html>", "en")
    assert '<meta name="glucobite-medical-text-version" content="2026-11-p05.v2">' in out


# ═════════════════════════════════════════════════════════════════════════════
# V3-5 — bloky dne podle klíče okna
# ═════════════════════════════════════════════════════════════════════════════

def test_v3_5_sablona_neporovnava_popisek_rano_2026_11_24():
    """Dnes spadne: ``label == "Ráno"`` 3× v šabloně (každá úprava textu
    popisku by porovnání tiše rozbila)."""
    src = inspect.getsource(rh)
    assert re.search(r"""label["']?\)?\s*==\s*["']R[aá]no["']""", src) is None
    assert src.count('_blok_dne_je(') >= 4  # definice + 3 místa


def test_v3_5_blok_dne_podle_klice_2026_11_24():
    rano = next(lbl for k, lbl, _od, _do in denni_okna.BLOKY_DNE if k == "rano")
    assert rh._blok_dne_je({"key": "rano", "label": "Morning (jiný text)"}, "rano")
    assert not rh._blok_dne_je({"key": "vecer", "label": rano}, "rano")
    # starší payload bez klíče (cache) ⇒ popisek z téže tabulky
    assert rh._blok_dne_je({"label": rano}, "rano")
    assert not rh._blok_dne_je({"label": "Večer"}, "rano")


def test_v3_5_semafory_bloku_nesou_klic_okna_2026_11_24():
    klice = [k for k, _l, _od, _do in denni_okna.BLOKY_DNE]
    assert [b["key"] for b in er._calc_hypo_risk_blocks([], 14)] == klice
    assert [b["key"] for b in er._calc_tar_risk_blocks([], 10.0, days=14)] == klice
