"""⭐ D4-5 (5. 10. 2026, K-D3-4) — úklid.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D3-A-D4-2026-10-04.md``
oddíl „### D4-5":

a) osiřelé klíče katalogu (seznamy ❔ OPRAVY-D2 D2-1 / D2-3, OPRAVY-D3 D3-4)
   smazány z ``cs.py`` i ``en.py`` — česká hodnota není v žádném řetězci
   ``backend/routers/`` ani ``backend/services/``;
b) „malo dat: {n} davek" → správný tvar u čísla na začátku: 1 ⇒ „davka",
   2–4 ⇒ „davky", 0 a 5+ ⇒ „davek"; EN „1 dose / 2 doses". „{k} z {n} davek"
   a „u {m} davek" (2. pád) beze změny;
d) ZDROJE.md: blok L4-42 přesunut za L4-33 (konec pododdílu „E. Spánek…").

(c = jen přejmenování existujícího testu, bez nového testu.)
Každý test „dnes spadne → po opravě projde" (kromě hlídačů beze změny).
Bez DB (``--noconftest``).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from locales import cs, en
import routers.report_html as rh
from utils.i18n import localize_report_html

BACKEND = Path(__file__).resolve().parents[1]
# G-2 (19. 11. 2026): test_l4_42_za_l4_33_v_oddilu_e_2026_10_05 -> test_d4_5_uklid_soukrome_2026_11_19.py
# (čte soukromý docs/audit-medicinsky-2026-10/ZDROJE.md, veřejný export ho nenese).

SMAZANE = (
    # ❔ OPRAVY-D2 D2-1
    "report.p3b.time_below_3_9_mmol_l", "report.p3b.target_4_tbr_takes_priority_over",
    "report.p3b.target_4", "report.p3b.target_4_2", "report.p3b.time_3_9_mmol_l_target",
    "report.d1.pruh_udalosti_pod_3",
    # ❔ OPRAVY-D2 D2-3 (+ OPRAVY-D3 D3-4 use_hypo_treatment_button_app_system)
    "report.p3b.treatment", "report.p3b.without_treatment",
    "report.p3b.fewer_than_half_hypoglycaemic_events_have",
    "report.p3b.events_mean_recovery_without_treatment",
    "report.p3b.min_use_hypo_treatment_button_app", "report.p3b.recovery_from_rescue_min",
    "report.p3b.mean_recovery", "report.p3b.mean_recovery_recorded_treatment",
    "report.p3b.mean_recovery_without_treatment_record",
    "report.p3b.use_hypo_treatment_button_app_system",
    "report.p3b.vs_recovery_time_from_treatment_each",
    "report.p3b.not_enough_data_least_3_hypoglycaemic",
)
#: přesné české hodnoty smazaných klíčů (stav před D4-5) — v kódu nejsou
#: (podmínka smazání); ⛔ nesmí se vrátit, jinak by EN zůstala česky
SMAZANE_HODNOTY = (
    '% času pod 3,9 mmol/L — nad cílem (&lt;4%). Vzorec k diskusi s lékařem (dávkování a načasování inzulinu).',
    '% (cíl &lt;4%). TBR má prioritu nad TIR — vzorec nízkých hodnot probrat s lékařem.',
    'Cíl &lt;4%',
    'Cíl: &lt; 4%',
    'času &lt;3,9 mmol/L (cíl &lt;4%)',
    '% (cíl &lt;4%) | události pod 3,0 (&#8805;&#160;15 min):',
    '&#128994; S léčbou',
    '&#128308; Bez léčby',
    'Méně než polovina hypoglykemí má zaznamenanou léčbu (',
    'příhod, průměrná recovery bez léčby',
    'min). Používejte tlačítko &#129657; Léčba hypo v aplikaci &#8212; pomůže vám i lékaři pochopit proč recovery trvá tak dlouho.',
    'Recovery od rescue (min)',
    '&nbsp;|&nbsp; Průměrná recovery:',
    'Průměrná recovery se zaznamenanou léčbou:',
    'Průměrná recovery bez záznamu léčby:',
    'Používejte tlačítko &#129657; Léčba hypo v aplikaci &#8212; systém pak zobrazí analýzu efektivity léčby a zkraceni recovery.',
    'vs. čas zotavení od podání léčby. Každý bod = jedna hypoglykemická příhoda. Trendová linie ukazuje obecný vztah. Zóna cíl: zotavení do 30 min (zelená přerušovaná čára). Postup léčby hypa (ADA Standards of Care 2025) probrat s lékařem.',
    '&#9888; M&#225;lo dat &#8212; pot&#345;eba alespo&#328; 3 hypoglykemick&#233; p&#345;&#237;hody s daty o recovery pro zobrazen&#237; distribuce. Aktu&#225;ln&#283;:',
)


# ── a) osiřelé klíče ───────────────────────────────────────────────────────

@pytest.mark.parametrize("katalog", [cs.REPORT_TEXTS, en.REPORT_TEXTS], ids=["cs", "en"])
def test_smazane_klice_nejsou_v_katalogu_2026_10_05(katalog):
    assert [k for k in SMAZANE if k in katalog] == []


def _retezce_kodu() -> str:
    """Všechny řetězce v ``routers/`` a ``services/`` (zdroj + konstanty AST,
    implicitně spojené literály i statické části f-stringů)."""
    out = []
    for d in ("routers", "services"):
        for p in (BACKEND / d).rglob("*.py"):
            t = p.read_text(encoding="utf-8")
            out.append(t)
            for n in ast.walk(ast.parse(t)):
                if isinstance(n, ast.Constant) and isinstance(n.value, str):
                    out.append(n.value)
                elif isinstance(n, ast.JoinedStr):
                    out.append("".join(v.value if isinstance(v, ast.Constant) else "\x00"
                                       for v in n.values))
    return "\n".join(out)


def test_smazane_hodnoty_nejsou_v_kodu_2026_10_05():
    kod = _retezce_kodu()
    assert [h for h in SMAZANE_HODNOTY if h in kod] == []


# ── b) tvar „dávka / dávky / dávek" ────────────────────────────────────────

@pytest.mark.parametrize("n,tvar", [(0, "dávek"), (1, "dávka"), (2, "dávky"),
                                    (4, "dávky"), (5, "dávek"), (19, "dávek")])
def test_tvar_slova_2026_10_05(n, tvar):
    assert rh.davka_tvar_d45(n) == tvar


@pytest.mark.parametrize("n,cs_txt,en_txt", [
    (0, "málo dat: 0 dávek se známým", "too little data: 0 doses with known"),
    (1, "málo dat: 1 dávka se známým", "too little data: 1 dose with known"),
    (2, "málo dat: 2 dávky se známým", "too little data: 2 doses with known"),
    (5, "málo dat: 5 dávek se známým", "too little data: 5 doses with known"),
    (19, "málo dat: 19 dávek se známým", "too little data: 19 doses with known"),
])
@pytest.mark.parametrize("m", [None, 3])
def test_malo_dat_tvar_cs_en_2026_10_05(n, cs_txt, en_txt, m):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    stats = {"doses_with_iob": n}
    if m is not None:
        stats["doses_unknown_iob"] = m
    t = rh.stacking_malo_dat_text_d22(stats)
    assert t.startswith(cs_txt), t
    if m is not None:
        assert f"(u {m} dávek neznámý; potřeba" in t  # 2. pád beze změny
    t_en = localize_report_html(f"<p>{t}</p>", "en")
    assert en_txt in t_en, t_en
    if m is not None:
        assert f"(unknown for {m} doses; needed" in t_en
    else:
        assert "(needed &#8805; 20)" in t_en
    assert _czech_hits(t_en) == []


def test_k_z_n_davek_beze_zmeny_2026_10_05():
    t = rh.stacking_jmenovatel_text({"doses_with_iob": 2, "total_stacking_events": 1,
                                     "doses_unknown_iob": 1})
    assert t == "1 z 2 dávek se známým aktivním inzulinem (u 1 dávek neznámý)"


# ── d) ZDROJE.md: L4-42 za L4-33 ──────────────────────────────────────────

