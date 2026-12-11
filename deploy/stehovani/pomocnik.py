"""Pomocnik nastroje na stehovani (RUN7-HOST, 4. 11. 2026).

Bezi UVNITR jednorazoveho kontejneru backendu (python -c "<tento soubor>" <akce>),
takze na serveru neni potreba vlastni Python. ⛔ Nic tajneho nevypisuje na
terminal: hesla jdou jen rourou primo do psql nebo do souboru .env.

Akce:
  identita         stdin = .env; stdout = "uzivatel<TAB>host<TAB>port<TAB>databaze"
                   z DATABASE_URL (BEZ hesla)
  heslo-sql        stdin = .env; stdout = ALTER ROLE ... PASSWORD '...';  (jen do roury psql!)
  doplnit-db-password  stdin = .env; stdout = tentyz .env + DB_PASSWORD z DATABASE_URL,
                   kdyz chybi (compose ho potrebuje pro ${DB_PASSWORD})
  revize <rev>     stdout = "zna" / "nezna" (zna kod tuto alembic revizi?) a radek heads=
"""
from __future__ import annotations

import re
import sys
from urllib.parse import unquote, urlsplit


def _env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if not m:
            continue
        val = m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        out[m.group(1)] = val
    return out


def _url(env: dict[str, str]):
    url = env.get("DATABASE_URL", "")
    if not url:
        sys.stderr.write("v .env chybi DATABASE_URL\n")
        sys.exit(2)
    return urlsplit(url)


def main() -> int:
    akce = sys.argv[1] if len(sys.argv) > 1 else ""
    if akce == "revize":
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        sd = ScriptDirectory.from_config(Config("alembic.ini"))
        rev = sys.argv[2]
        try:
            zna = sd.get_revision(rev) is not None
        except Exception:  # noqa: BLE001 - neznama revize = "nezna"
            zna = False
        print("zna" if zna else "nezna")
        print("heads=" + ",".join(sorted(sd.get_heads())))
        return 0

    text = sys.stdin.read()
    env = _env(text)
    if akce == "identita":
        u = _url(env)
        print("\t".join([unquote(u.username or ""), u.hostname or "", str(u.port or 5432), (u.path or "/").lstrip("/")]))
        return 0
    if akce == "heslo-sql":
        u = _url(env)
        user = unquote(u.username or "").replace('"', '""')
        pw = unquote(u.password or "").replace("'", "''")
        if not pw:
            sys.stderr.write("DATABASE_URL nema heslo\n")
            return 2
        sys.stdout.write(f"ALTER ROLE \"{user}\" PASSWORD '{pw}';\n")
        return 0
    if akce == "doplnit-db-password":
        sys.stdout.write(text if text.endswith("\n") or not text else text + "\n")
        if not env.get("DB_PASSWORD"):
            pw = unquote(_url(env).password or "")
            if pw:
                sys.stdout.write("# doplneno nastrojem stehovani (z DATABASE_URL)\n")
                sys.stdout.write(f"DB_PASSWORD={pw}\n")
        return 0
    sys.stderr.write("neznama akce\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
