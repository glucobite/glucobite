#!/usr/bin/env python3
"""Verejny tripwire (N6, 4. 11. 2026) - OBECNE vzory, zadna sul, zadne hodnoty.

Hlida jen to, co nesmi byt ve ZADNEM verejnem repu GlucoBite:
  * soubory tajemstvi / podpisu / zdravotnich exportu (podle jmena),
  * bloky soukromych klicu (PEM hlavicka),
  * vyplneny .env (jen .env.example smi existovat).
Soukrome vzory (jmena, adresy, otisky) hlida export ve vyvojovem repu - sem nepatri.

Pouziti:  python3 .github/scripts/verejny_tripwire.py   (z korene repa, cte `git ls-files`)
Kod 0 = cisto, 1 = nalez (vypise soubor:radek a kategorii, nikdy hodnotu).
"""
from __future__ import annotations

import re
import subprocess
import sys

ZAKAZANA_JMENA = re.compile(
    r"(^|/)\.env$|(^|/)\.env\.(?!example$)[^/]+$|\.(jks|keystore|p12|der|pem|key)$|(^|/)key\.properties$"
    r"|(^|/)developer_key[^/]*$|(^|/)glucobite\.config\.json$|\.(apk|aab|prg|iq)$"
    r"|\.(tar|tgz|tar\.gz|zip|sql|dump|sqlite3?|db)$|(_|-)export[^/]*\.csv$"
)
PEM = re.compile(r"-----BEGIN (RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----")


def main() -> int:
    soubory = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
    nalezy: list[str] = []
    for f in filter(None, soubory):
        if ZAKAZANA_JMENA.search(f):
            nalezy.append(f"{f}:0  soubor tajemstvi / podpisu / exportu dat")
            continue
        try:
            with open(f, "rb") as h:
                data = h.read(2_000_000)
        except OSError:
            continue
        if b"\0" in data[:4096]:
            continue
        for i, radek in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            if PEM.search(radek):
                nalezy.append(f"{f}:{i}  soukromy klic (PEM)")
    for n in nalezy:
        print(f"::error::{n}")
    print(f"verejny tripwire: {len(nalezy)} nalezu")
    return 1 if nalezy else 0


if __name__ == "__main__":
    sys.exit(main())
