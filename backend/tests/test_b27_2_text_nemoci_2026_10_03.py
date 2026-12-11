"""B27.2 (M-098, medicínský audit 2026-10): nemoc a ketony — jeden text bez směru dávky.

Dnes spadne → po opravě projde:
* `sestav_text_nemoci` dřív neexistovala (import selže),
* `sick_day_service.py` obsahoval „Zvazte opatrnejsi davkovani inzulinu"
  a „Monitorujte ketony pri CGM > 13,9 mmol/L".

Model z runbooku: Oura teplota +0,6 °C ⇒ dřív v kalkulačce „Zvažte opatrnější
dávku" (člověk při nemoci ubere ⇒ riziko vysoké glykémie a ketóz); nově jeden
text „Inzulin nevysazuj … ketony (hlavně nad 11,1 mmol/l) …".
Čisté testy bez DB.
"""
from pathlib import Path

ZAKAZANE = ("opatrnější dávk", "opatrnejsi davk", "13,9")
SLUZBA = Path(__file__).resolve().parents[1] / "services" / "sick_day_service.py"

# ⭐ U14 / E1 A (18. 10. 2026): vykání („nevysazujte", „Měřte"), význam beze změny.
OCEKAVANY_TEXT_OURA_06 = (
    "🤒 Možná nemoc (Oura: teplota +0,6 °C). Inzulin nevysazujte — při nemoci "
    "potřeba inzulinu často roste. Měřte častěji glykémii a ketony (hlavně nad "
    "11,1 mmol/l). Postup při nemoci proberte s lékařem."
)


def test_text_nemoci_oura_teplota_bez_smeru_davky_2026_10_03():
    """Model runbooku: teplota +0,6 °C (stupeň alert) ⇒ přesně text z runbooku."""
    from services.sick_day_service import sestav_text_nemoci

    nadpis, text = sestav_text_nemoci(
        "alert", temp_dev=0.6, hrv_drop_pct=0.0, rhr_rise_pct=0.0,
    )
    assert nadpis == "Možná nemoc"
    assert text == OCEKAVANY_TEXT_OURA_06
    for zakazane in ZAKAZANE:
        assert zakazane not in text.lower()


def test_text_nemoci_stupne_meni_jen_nadpis_2026_10_03():
    """Stupně (upozornění / výrazné) mění jen nadpis, ne radu."""
    from services.sick_day_service import sestav_text_nemoci

    vysledky = {
        sev: sestav_text_nemoci(
            sev, temp_dev=0.6, hrv_drop_pct=0.0, rhr_rise_pct=0.0,
        )
        for sev in ("warning", "alert", "urgent")
    }
    assert vysledky["warning"][0] == "Tělo pod zátěží"
    assert vysledky["alert"][0] == "Možná nemoc"
    assert vysledky["urgent"][0] == "Možná nemoc"
    texty = {t for _, t in vysledky.values()}
    assert len(texty) == 1, "stupeň nesmí měnit text rady"


def test_text_nemoci_ukazatele_hrv_a_tep_2026_10_03():
    """HRV a klidový tep v závorce; práh ketonů 11,1; žádné slovo o dávce."""
    from services.sick_day_service import sestav_text_nemoci

    _, text = sestav_text_nemoci(
        "alert", temp_dev=0.0, hrv_drop_pct=0.25, rhr_rise_pct=0.12,
    )
    assert "(Oura: HRV −25 %, klidový tep +12 %)" in text
    assert "11,1 mmol/l" in text
    assert "dávk" not in text.lower()


def test_sick_day_service_bez_zakazanych_textu_2026_10_03():
    """Strážní test „text tam není" — celý zdroj služby (i komentáře mimo
    řádky, které zákaz výslovně citují jako historii)."""
    radky = [
        r for r in SLUZBA.read_text(encoding="utf-8").splitlines()
        if not r.lstrip().startswith("#")
    ]
    zdroj = "\n".join(radky).lower()
    for zakazane in ZAKAZANE:
        assert zakazane not in zdroj, f"v sick_day_service.py je „{zakazane}“"
