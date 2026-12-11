"""F9: ``preview.txt`` — náhled VZNIKÁ Z HOTOVÝCH BAJTŮ souborů (P2). ČISTÁ funkce.

⭐ Co je v náhledu, je doslova to, co je v balíčku (prvních 5 dokumentů
každého souboru se parsuje z bajtů, které jdou do ZIPu) ⇒ ``preview_sha256``.
"""
from __future__ import annotations

import hashlib
import json
from typing import Optional

from services.donation.kategorie import KATEGORIE

POCET_UKAZEK = 5

ODSTRANENO = (
    "jméno, příjmení, e-mail, adresa, datum narození",
    "poznámky a jakýkoli volný text",
    "vlastní názvy kategorií jídel (jen výchozí kategorie, jinak „other“)",
    "fotky jídel",
    "sériová čísla senzoru a pera, ID zařízení a hodinek",
    "texty notifikací, IP adresy, tokeny, přihlašovací údaje",
    "časová zóna (jen skutečný posun od UTC v okamžiku události)",
)

VETA_R1 = (
    "⚠️ Pseudonymizovaná data nejsou anonymní. Kalendářní data jsou posunutá "
    "o náhodný počet týdnů, čas během dne je přesný. Kdo zná pravidla letního "
    "času, může z okamžiku změny posunu od UTC posun kalendáře dopočítat — posun "
    "chrání jen proti náhodnému spárování podle data, ne proti cílenému útoku."
)


def _ukazky(obj) -> list[tuple[str, list]]:
    if isinstance(obj, list):
        return [("", obj[:POCET_UKAZEK])]
    if isinstance(obj, dict):
        if all(isinstance(v, list) for v in obj.values()):
            return [(k, v[:POCET_UKAZEK]) for k, v in sorted(obj.items())]
        return [("", [obj])]
    return [("", [obj])]


def postav_nahled(soubory: dict[str, bytes], *, counts: dict[str, int],
                  kategorie: dict[str, bool], period_from: Optional[str],
                  period_to: Optional[str], kind: str = "data") -> str:
    r: list[str] = []
    r.append("GlucoBite — náhled balíčku darovaných dat" if kind == "data"
             else "GlucoBite — odvolání darování")
    r.append("")
    r.append(f"Období (posunuté): {period_from or '—'} až {period_to or '—'}")
    r.append("Počty záznamů:")
    for k, v in sorted(counts.items()):
        r.append(f"  {k}: {v}")
    vyp = sorted(k for k in KATEGORIE if not kategorie.get(k))
    r.append("Vypnuté kategorie: " + (", ".join(vyp) if vyp else "žádné"))
    r.append("Odstraněno (nikdy v balíčku):")
    r.extend(f"  - {x}" for x in ODSTRANENO)
    r.append("Obsaženo: názvy jídel (tak, jak jste je zapsali) — poznámky ani fotky ne.")
    r.append("Základní údaje (subject.json): věk a délka cukrovky jen v pásmech, určených jednou "
             "při zapnutí darování; datum ani rok narození nikdy.")
    r.append("Chybějící hodnota ≠ 0: chybí-li údaj, pole je vynechané a důvod je v „gb_missing“.")
    r.append("")
    r.append(VETA_R1)
    r.append("")
    r.append("Otisky souborů (SHA-256):")
    for n, b in sorted(soubory.items()):
        r.append(f"  {n}  {hashlib.sha256(b).hexdigest()}  ({len(b)} B)")
    for n, b in sorted(soubory.items()):
        if not n.endswith(".json"):
            continue
        r.append("")
        r.append(f"=== {n}: prvních {POCET_UKAZEK} dokumentů doslova ===")
        obj = json.loads(b.decode("utf-8"))
        for sekce, docs in _ukazky(obj):
            if sekce:
                r.append(f"--- {sekce} ---")
            for d in docs:
                r.append(json.dumps(d, ensure_ascii=False, sort_keys=True, indent=2))
    return "\n".join(r) + "\n"
