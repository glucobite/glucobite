"""⭐ POTRAVINY-BLS (1. 10. 2026): sestaví ``services/data_bls/bls_4_0_cz_vyber.json``
z originálního BLS 4.0 (XLSX) + českého překladu/výběru.

Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut, CC BY 4.0 —
upraveno, přeloženo.

═══ CO DĚLÁ ═══
* Z XLSX (``BLS_4_0_Daten_2025_DE.xlsx``) vezme pro vybrané kódy jen:
  ENERCC (kcal), CHO (využitelné sacharidy — BLS „Kohlenhydrate, verfügbar",
  ⛔ ne celkové s vlákninou), SUGAR, FIBT (vláknina), PROT625, FAT.
* Hodnoty jsou na 100 g jedlého podílu. Číslo ⇒ zaokrouhlit na 2 des. místa.
  ``-`` (BLS „Fehlender Wert"), ``TR`` (stopy), ``<LOD``/``<LOQ`` ⇒ **null**
  (DK11: chybí ≠ 0 — BLS sám píše, že chybějící hodnotu nelze brát jako 0).
* České názvy, kategorie, synonyma a poznámky „ověřit" bere buď
  - z textového překladu (``--preklad soubor.txt``; formát řádků
    ``KOD|Český název|synonymum, synonymum|OVERIT: poznámka``, sekce
    ``@Kategorie``), nebo
  - z existujícího JSON (výchozí) — pak jen obnoví čísla z nové verze XLSX.

Confidence (konvence docs/phase4/FOOD-DATABASE-ARCHITECTURE.md: A = laboratorní
tabulka / USDA): **A** pro suroviny a běžné výrobky, **B** pro receptury a
hotová jídla (skupiny D, X, Y — BLS „Rezeptberechnung", průměrný recept ≠
můj talíř) a pro položky s nejistým překladem (``overit``).

═══ POUŽITÍ (nástroj pro vývojáře; zdrojový ZIP/XLSX ⛔ do repa nepatří) ═══
    python -m scripts.bls_sestav_vyber --xlsx /tmp/bls/BLS_4_0_Daten_2025_DE.xlsx \\
        [--preklad /tmp/bls/preklad.txt] [--vystup services/data_bls/bls_4_0_cz_vyber.json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from services import bls_katalog

# Kód BLS → klíč v datovém souboru
_SLOUPCE = {"ENERCC": "kcal", "CHO": "sacharidy", "SUGAR": "cukry",
            "FIBT": "vlaknina", "PROT625": "bilkoviny", "FAT": "tuky"}
# Skupiny BLS počítané receptem (hotová jídla, pečivo sladké, koláče)
_SKUPINY_RECEPT = {"D", "X", "Y"}

HLAVICKA = {
    "nazev": "BLS 4.0 — výběr pro GlucoBite (česky)",
    "zdroj": "Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS), Version 4.0. Karlsruhe.",
    "atribuce": bls_katalog.ATRIBUCE,
    "licence": "CC BY 4.0",
    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
    "url": "https://blsdb.de",
    "zdrojovy_soubor": "BLS_4_0_Daten_2025_DE.xlsx (Stand: Dezember 2025)",
    "zmeny": ("Výběr podmnožiny položek; české názvy, kategorie a synonyma přeložil "
              "GlucoBite; převzaty jen energie, využitelné sacharidy, cukry, vláknina, "
              "bílkoviny a tuky; čísla zaokrouhlena na 2 desetinná místa; "
              "chybějící hodnota (-), stopy (TR) a hodnoty pod mezí (<LOD/<LOQ) ⇒ null."),
    "jednotky": "na 100 g jedlého podílu (kcal, g)",
    "sacharidy": "BLS CHO = Kohlenhydrate, verfügbar (využitelné sacharidy, BEZ vlákniny)",
}


def cislo(v):
    """Hodnota z XLSX → float | None (DK11: '-', 'TR', '<LOD', '<LOQ' ⇒ None)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return None


def nacti_xlsx(cesta: str) -> dict[str, dict]:
    import openpyxl

    wb = openpyxl.load_workbook(cesta, read_only=True)
    ws = wb[wb.sheetnames[0]]
    radky = ws.iter_rows(values_only=True)
    hlavicka = next(radky)
    idx = {}
    for i, h in enumerate(hlavicka):
        h = str(h or "")
        for kod in _SLOUPCE:
            if h.startswith(kod + " ") and "Datenherkunft" not in h and "Referenz" not in h:
                idx[kod] = i
    chybi = set(_SLOUPCE) - set(idx)
    if chybi:
        raise SystemExit(f"XLSX: chybí sloupce {sorted(chybi)}")
    out = {}
    for r in radky:
        if not r or not r[0]:
            continue
        out[str(r[0]).strip()] = {"de": r[1], "en": r[2],
                                  **{_SLOUPCE[k]: r[i] for k, i in idx.items()}}
    return out


def nacti_preklad(cesta: str) -> list[dict]:
    polozky, kategorie = [], None
    for cislo_radku, radek in enumerate(Path(cesta).read_text(encoding="utf-8").splitlines(), 1):
        if not radek.strip() or radek.startswith("#"):
            continue
        if radek.startswith("@"):
            kategorie = radek[1:].strip()
            continue
        casti = radek.split("|")
        if len(casti) < 2 or not kategorie:
            raise SystemExit(f"překlad ř. {cislo_radku}: špatný formát: {radek!r}")
        poznamka = (casti[3].strip() if len(casti) > 3 else "") or None
        if poznamka and poznamka.upper().startswith("OVERIT"):
            poznamka = poznamka.split(":", 1)[1].strip() if ":" in poznamka else "ověřit význam"
        polozky.append({
            "kod": casti[0].strip(),
            "nazev": casti[1].strip(),
            "kategorie": kategorie,
            "synonyma": [s.strip() for s in (casti[2] if len(casti) > 2 else "").split(",") if s.strip()],
            "overit": poznamka,
        })
    return polozky


def sestav(xlsx: dict[str, dict], preklad: list[dict]) -> dict:
    kody, nazvy, polozky = set(), set(), []
    for p in preklad:
        kod = p["kod"]
        if kod in kody:
            raise SystemExit(f"duplicitní kód {kod}")
        if p["nazev"].lower() in nazvy:
            raise SystemExit(f"duplicitní český název {p['nazev']!r}")
        if kod not in xlsx:
            raise SystemExit(f"kód {kod} není v XLSX")
        kody.add(kod)
        nazvy.add(p["nazev"].lower())
        z = xlsx[kod]
        recept = kod[0] in _SKUPINY_RECEPT
        polozky.append({
            "kod": kod,
            "nazev": p["nazev"],
            "nazev_de": z["de"],
            "kategorie": p["kategorie"],
            "synonyma": p.get("synonyma") or [],
            **{k: cislo(z[k]) for k in _SLOUPCE.values()},
            "confidence": "B" if (recept or p.get("overit")) else "A",
            "overit": p.get("overit"),
        })
    return {**HLAVICKA, "pocet": len(polozky), "polozky": polozky}


def zapis(data: dict, cesta: Path) -> None:
    """JSON s jednou položkou na řádek (čitelný diff v gitu)."""
    hlava = {k: v for k, v in data.items() if k != "polozky"}
    radky = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in data["polozky"]]
    text = json.dumps(hlava, ensure_ascii=False, indent=1)[:-2]
    text += ',\n "polozky": [\n' + ",\n".join(radky) + "\n ]\n}\n"
    json.loads(text)  # pojistka: výstup je platný JSON
    cesta.parent.mkdir(parents=True, exist_ok=True)
    cesta.write_text(text, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--xlsx", required=True, help="BLS_4_0_Daten_2025_DE.xlsx (mimo repo)")
    ap.add_argument("--preklad", help="textový překlad/výběr (jinak se vezme JSON z --vstup)")
    ap.add_argument("--vstup", default=str(bls_katalog.DATA_PATH),
                    help="stávající JSON, z něhož se vezmou názvy/synonyma (bez --preklad)")
    ap.add_argument("--vystup", default=str(bls_katalog.DATA_PATH))
    a = ap.parse_args()
    if a.preklad:
        preklad = nacti_preklad(a.preklad)
    else:
        preklad = json.loads(Path(a.vstup).read_text(encoding="utf-8"))["polozky"]
    data = sestav(nacti_xlsx(a.xlsx), preklad)
    zapis(data, Path(a.vystup))
    print(f"zapsáno {data['pocet']} položek → {a.vystup}")


if __name__ == "__main__":
    main()
