#!/usr/bin/env python3
"""GlucoBite - minimalni pomocnik pro VLASTNI server (deploy/README.md).

Pouziti (z korene repa):
    python3 deploy/glucobite.py install --admin-email ty@example.org --domena server.example.org
    python3 deploy/glucobite.py doctor
    python3 deploy/glucobite.py dohled-klic
    python3 deploy/glucobite.py assetlinks AB:CD:...   (otisk SHA-256 podpisoveho certifikatu tve APK)
    python3 deploy/glucobite.py reset-heslo uzivatel@example.org
    python3 deploy/glucobite.py backup                  (databaze + data/ do zalohy/, s kontrolou)
    python3 deploy/glucobite.py update --verze <tag>    (zaloha -> obraz stranou -> kod -> build -> migrace -> kontrola)

Zasady (N8, run7 4. 11. 2026):
  * Zadne tajemstvi se NIKDY nevypise na obrazovku (jen nazvy promennych).
  * Existujici .env se NIKDY neprepise - sifrovaci klice se po spusteni serveru
    nesmi menit (bez nich jsou zasifrovana data necitelna).
  * doctor jen cte a u kazdeho problemu rekne PROC (chybejici != v poradku).
  * Jen standardni knihovna Pythonu 3.9+ (zadna instalace balicku).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KOREN = Path(__file__).resolve().parent.parent
ZASTUPNA_DOMENA = "glucobite.example"


_ZASTUPNA_RE = re.compile(r"glucobite\.example(?![\w.-])", re.I)


def ma_zastupnou_domenu(text: str) -> bool:
    """Je v textu zastupna adresa (jen presne ona, ne delsi adresa, ktera s ni zacina)?"""
    return bool(_ZASTUPNA_RE.search(text or ""))


def je_zastupna_domena(domena: str) -> bool:
    """Jen presne zastupna adresa ze vzoru (i s portem); delsi adresa, ktera s ni jen zacina, je skutecna (VM 25. 11. 2026)."""
    return (domena or "").strip().lower().split(":")[0] == ZASTUPNA_DOMENA
SLABE = ("CHANGE_ME", "changeme", "password", "heslo")
# K7-35: kontejner dohledu bezi jako tento uzivatel (admin-dashboard/Dockerfile: USER 10001).
DOHLED_UID = 10001
JE_POSIX = os.name == "posix"
RUCNI_PRAVA = ("sudo chown 10001:$(id -g) deploy/dohled-secrets/service-key\n"
               "           sudo chmod 640 deploy/dohled-secrets/service-key")


def _chown(cesta: Path, uid: int, gid: int) -> None:
    os.chown(str(cesta), uid, gid)  # type: ignore[attr-defined]  # jen Linux / macOS


def _skupina_hostitele(koren: Path) -> int:
    """Skupina bezneho uzivatele (i kdyz bezi pres sudo) - aby soubor dal cetl doctor a zabal.sh."""
    sudo_gid = os.environ.get("SUDO_GID", "")
    if sudo_gid.isdigit():
        return int(sudo_gid)
    if getattr(os, "geteuid", lambda: -1)() == 0:
        return koren.stat().st_gid  # root bez sudo: skupina vlastnika repa
    return os.getgid()  # type: ignore[attr-defined]


def _vlastnik_a_prava(cesta: Path) -> tuple[int, int, int]:
    st = cesta.stat()
    return st.st_uid, st.st_gid, st.st_mode & 0o777


def _kontejner_precte(uid: int, gid: int, mode: int, kontejner: int = DOHLED_UID, bit: int = 4) -> bool:
    """Ma uzivatel kontejneru (UID = GID = 10001) pravo ``bit`` (4 = cteni, 1 = vstup do slozky)?"""
    if uid == kontejner:
        return bool(mode & (bit << 6))
    if gid == kontejner:
        return bool(mode & (bit << 3))
    return bool(mode & bit)


def _fernet_klic() -> str:
    """Stejny tvar jako cryptography.fernet.Fernet.generate_key()."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


def _je_fernet(hodnota: str) -> bool:
    try:
        return len(base64.urlsafe_b64decode(hodnota.encode("ascii"))) == 32
    except Exception:
        return False


def nacti_env(cesta: Path) -> dict[str, str]:
    vysl: dict[str, str] = {}
    for radek in cesta.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", radek)
        if m:
            vysl[m.group(1)] = m.group(2).strip()
    return vysl


def _zapis_tajne(cesta: Path, text: str) -> None:
    cesta.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(cesta), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# --------------------------------------------------------------------------- install
def _bez_schematu(domena: str) -> str:
    """Adresa bez https:// / http:// a lomitek. Web 14. kolo (25. 11. 2026): bez str.removeprefix (Python 3.9),
    aby install / nainstaluj nespadly na Pythonu 3.8 (Synology DSM 7.4.1)."""
    d = domena.strip()
    for predpona in ("https://", "http://"):
        if d.startswith(predpona):
            d = d[len(predpona):]
    return d.strip("/")


def install(koren: Path, admin_email: str, domena: str, otisk_apk: str | None = None) -> int:
    env = koren / ".env"
    vzor = koren / ".env.example"
    if env.exists():
        print("STOP: .env uz existuje - nic neprepisuji.")
        print("  Proc: sifrovaci klice (CREDENTIALS_ENCRYPTION_KEY, DATA_ENCRYPTION_KEY) se po spusteni")
        print("  serveru nesmi zmenit, jinak zasifrovana data (prihlaseni k senzorum, dokumenty) nepujdou precist.")
        print("  Chces-li zacit znovu na PRAZDNEM serveru: .env si sam presun jinam a spust install znovu.")
        return 2
    if not vzor.is_file():
        print("STOP: chybi .env.example v koreni repa - spoustis prikaz z korene repa?")
        return 2
    domena = _bez_schematu(domena)
    if not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", domena or "") or je_zastupna_domena(domena):
        print("STOP: --domena musi byt TVA domena (napr. server.example.org), ne zastupna ani prazdna.")
        return 2
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", admin_email or ""):
        print("STOP: --admin-email neni platny e-mail (prvni ucet = spravce, deploy/README.md krok 1).")
        return 2
    if (otisk_apk or "").strip():  # FIND-D3-2651: overit otisk i assetlinks.json DRIV, nez vznikne .env
        try:
            obsah_al = sestav_assetlinks(otisk_apk)
        except ValueError as exc:
            print(f"STOP: --otisk-apk: {exc}. Nic jsem nezapsal (ani .env, ani assetlinks.json).")
            print("  Priklad: --otisk-apk 1A:2B:...:9F  (nebo 64 znaku bez dvojtecek); bez otisku vynech --otisk-apk.")
            return 2
        cil_al = koren / ASSETLINKS_CESTA
        if cil_al.exists():
            stary = cil_al.read_text(encoding="utf-8")
            if stary != obsah_al and "CHANGE_ME" not in stary:
                print(f"STOP: {ASSETLINKS_CESTA.as_posix()} uz existuje s jinym obsahem. Nic jsem nezapsal (ani .env).")
                print("  Proc: novy otisk = jina APK (jiny podpisovy klic). Starou appku by Android prestal overovat.")
                print("  Bud spust install bez --otisk-apk a soubor pak zmen: python3 deploy/glucobite.py assetlinks <otisk> --prepsat,")
                print("  nebo zadej otisk APK, ke kteremu soubor patri.")
                return 2

    db = secrets.token_hex(16)
    hodnoty = {
        "DB_PASSWORD": db,
        "JWT_SECRET_KEY": secrets.token_hex(32),
        "ADMIN_PASSWORD": "",
        "STATUS_API_KEY": secrets.token_hex(24),
        "ADMIN_DASHBOARD_SERVICE_KEY": secrets.token_hex(32),
        "CREDENTIALS_ENCRYPTION_KEY": _fernet_klic(),
        "DATA_ENCRYPTION_KEY": _fernet_klic(),
        "ALLOWED_ORIGINS": json.dumps([f"https://{domena}"]),
        "FIRST_ADMIN_EMAIL": admin_email,
        "PUBLIC_BASE_URL": f"https://{domena}",
    }
    vyplneno: list[str] = []
    radky: list[str] = []
    zdroj = vzor.read_text(encoding="utf-8").splitlines()
    # Aktivni radek ma prednost; zakomentovany se pouzije, jen kdyz aktivni neni.
    aktivni = {m.group(1) for r in zdroj if (m := re.match(r"^([A-Z][A-Z0-9_]*)=", r))}
    for radek in zdroj:
        m = re.match(r"^(#\s*)?([A-Z][A-Z0-9_]*)=(.*)$", radek)
        jmeno = m.group(2) if m else None
        if m and m.group(1) and jmeno in aktivni:
            radky.append(radek)
            continue
        if m and jmeno in hodnoty and jmeno not in vyplneno:
            radek = f"{jmeno}={hodnoty[jmeno]}"
            vyplneno.append(jmeno)
        elif m and not m.group(1) and jmeno == "DATABASE_URL":
            radek = re.sub(r"(://[^:]+:)[^@]*(@)", lambda x: x.group(1) + db + x.group(2), radek)
            vyplneno.append(jmeno)
        radky.append(radek)
    for jmeno, hodnota in hodnoty.items():  # promenna, ktera ve vzoru chybi uplne
        if jmeno not in vyplneno:
            radky.append(f"{jmeno}={hodnota}")
            vyplneno.append(jmeno)
    _zapis_tajne(env, "\n".join(radky) + "\n")
    print("OK: .env vytvoren (prava 600). Vyplneno (hodnoty se nevypisuji):")
    for jmeno in vyplneno:
        print(f"  - {jmeno}")
    print("DULEZITE: zazalohuj .env MIMO server (sifrovaci klice). Bez nich jsou zasifrovana data ztracena.")
    rc = assetlinks(koren, otisk_apk or "", prepsat=False)  # RUN9-APP-ID: prazdny otisk => jen vysvetleni
    if rc != 0:  # FIND-D3-2651: nemelo by nastat (overeno vyse), ale nesmi skoncit kodem 0
        print("POZOR: .env UZ JE ZAPSAN (nespoustej install znovu), assetlinks.json ZAPSAN NENI.")
        print("  Oprav otisk a spust jen: python3 deploy/glucobite.py assetlinks <otisk>")
        return rc
    print("Dalsi krok: deploy/README.md krok 2 (kopie vzoru compose a nginx), pak: python3 deploy/glucobite.py doctor")
    return 0


# --------------------------------------------------------------------------- doctor
class Zprava:
    def __init__(self) -> None:
        self.chyby = 0
        self.pozor = 0

    def ok(self, co: str) -> None:
        print(f"OK     {co}")

    def chyba(self, co: str, proc: str) -> None:
        self.chyby += 1
        print(f"CHYBA  {co}\n         proc: {proc}")

    def varuj(self, co: str, proc: str) -> None:
        self.pozor += 1
        print(f"POZOR  {co}\n         proc: {proc}")


def _docker(z: Zprava) -> None:
    if shutil.which("docker") is None:
        z.chyba("docker neni nainstalovany (prikaz 'docker' nenalezen)",
                "server bezi v kontejnerech Dockeru; bez nej nic nenastartuje")
        return
    try:
        r = subprocess.run(["docker", "compose", "version"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        z.chyba("'docker compose version' nejde spustit", f"{type(exc).__name__} - bezi Docker?")
        return
    if r.returncode != 0:
        z.chyba("'docker compose' nefunguje", "chybi plugin compose v2 nebo nebezi sluzba Docker")
    else:
        z.ok("docker compose je k dispozici")


def _env(z: Zprava, koren: Path) -> dict[str, str]:
    cesta = koren / ".env"
    if not cesta.is_file():
        z.chyba(".env chybi v koreni repa", "bez nej backend nema hesla ani klice; vytvor: python3 deploy/glucobite.py install ...")
        return {}
    env = nacti_env(cesta)
    z.ok(".env existuje")
    if os.name == "posix" and cesta.stat().st_mode & 0o077:
        z.varuj(".env cte i nekdo jiny nez vlastnik", "obsahuje klice; nastav: chmod 600 .env")
    zbyva = sorted(k for k, v in env.items() if "CHANGE_ME" in v)
    if zbyva:
        z.chyba(f"v .env zustalo CHANGE_ME: {', '.join(zbyva)}", "zastupne hodnoty jsou verejne znamy text, ne tajemstvi")
    db = env.get("DB_PASSWORD", "")
    m = re.search(r"://[^:]+:([^@]*)@", env.get("DATABASE_URL", ""))
    if not db:
        z.chyba("DB_PASSWORD je prazdne", "databaze se bez hesla nespusti (compose: DB_PASSWORD chybi v .env)")
    elif not m or m.group(1) != db:
        z.chyba("heslo v DATABASE_URL se neshoduje s DB_PASSWORD", "backend se k databazi neprihlasi (heslo se nevypisuje)")
    else:
        z.ok("DATABASE_URL a DB_PASSWORD sedi")
    if len(env.get("JWT_SECRET_KEY", "")) < 32:
        z.chyba("JWT_SECRET_KEY chybi nebo je kratsi nez 32 znaku", "v produkci backend se slabym klicem nenastartuje")
    else:
        z.ok("JWT_SECRET_KEY ma rozumnou delku")
    ck = env.get("CREDENTIALS_ENCRYPTION_KEY", "")
    if not _je_fernet(ck):
        z.chyba("CREDENTIALS_ENCRYPTION_KEY neni platny Fernet klic",
                "bez nej nejde pripojit Dexcom / LibreLinkUp (HTTP 500) a server je nebude stahovat")
    else:
        z.ok("CREDENTIALS_ENCRYPTION_KEY je platny klic (nezapomen zalohu mimo server)")
    dk = env.get("DATA_ENCRYPTION_KEY", "")
    if dk and not _je_fernet(dk):
        z.chyba("DATA_ENCRYPTION_KEY neni platny Fernet klic", "sifrovani dokumentu a fotek by selhalo")
    elif dk:
        z.ok("DATA_ENCRYPTION_KEY je nastaveny")
    else:
        _data_klic_prazdny(z, env)
    heslo = env.get("ADMIN_PASSWORD", "")
    if heslo and (len(heslo) < 12 or any(s.lower() in heslo.lower() for s in SLABE)):
        z.chyba("ADMIN_PASSWORD je slabe", "zvol aspon 12 znaku bez beznych slov, nebo ho nech prazdne (backend sam delku hesla nekontroluje)")
    if not heslo and not env.get("FIRST_ADMIN_EMAIL"):
        z.varuj("FIRST_ADMIN_EMAIL neni nastaveny",
                "prvni ucet muze s instalacnim kodem zalozit kdokoli s pristupem k serveru; nastav svuj e-mail")
    if not env.get("ADMIN_DASHBOARD_SERVICE_KEY") or len(env.get("ADMIN_DASHBOARD_SERVICE_KEY", "")) < 32:
        z.varuj("ADMIN_DASHBOARD_SERVICE_KEY chybi nebo je kratky", "dohledove centrum (volitelne) bude slepe (401)")
    if not env.get("PUBLIC_BASE_URL"):
        z.varuj("PUBLIC_BASE_URL neni nastavene", "e-mail obnovy hesla ponese jen kod k opsani, ne odkaz")
    return env


def _data_klic_prazdny(z: Zprava, env: dict[str, str]) -> None:
    """VM 16. 11. 2026 (BACKLOG bod 6): prazdny DATA_ENCRYPTION_KEY - rict, z ceho se co odvozuje.

    Backend (config.data_encryption_key + utils/pseudonym.py): prazdny DATA_ENCRYPTION_KEY =>
    sifrovani dokumentu i pseudonymy dohledu / darovani dat berou CREDENTIALS_ENCRYPTION_KEY
    (starsi .env: GARMIN_ENCRYPTION_KEY); teprve kdyz chybi i ten, pseudonymy z JWT_SECRET_KEY.
    Zadna hodnota se nevypisuje - jen "nastaveno / prazdne".
    """
    nahrada = next((k for k in ("CREDENTIALS_ENCRYPTION_KEY", "GARMIN_ENCRYPTION_KEY") if env.get(k)), None)
    if nahrada:
        z.varuj(f"DATA_ENCRYPTION_KEY je prazdne (pouziva se misto nej {nahrada}: nastaveno)",
                f"sifrovani dokumentu i pseudonymy dohledu / darovani dat stoji na {nahrada} - ten uz nikdy "
                "nemen a zalohuj mimo server; DATA_ENCRYPTION_KEY ted nedoplnuj bez navodu (zmenily by se "
                "pseudonymy a uz zasifrovana data by potrebovala puvodni klic)")
    else:
        z.varuj("DATA_ENCRYPTION_KEY je prazdne a CREDENTIALS_ENCRYPTION_KEY taky",
                "pseudonymy dohledu / darovani dat se pak odvozuji z JWT_SECRET_KEY - jeho vymena (napr. po "
                "uniku) zmeni VSECHNY pseudonymy (NAVOD-SPRAVCE-NASTAVENI-SERVERU, cast 4C)")


def _soubory(z: Zprava, koren: Path, env: dict[str, str]) -> None:
    dep = koren / "deploy"
    compose = dep / "docker-compose.yml"
    if not compose.is_file():
        z.chyba("chybi deploy/docker-compose.yml", "README krok 2: cp deploy/docker-compose.example.yml deploy/docker-compose.yml")
    else:
        z.ok("deploy/docker-compose.yml existuje")
    nginx = dep / "nginx.conf"
    if nginx.is_dir():
        z.chyba("deploy/nginx.conf je SLOZKA misto souboru", SLOZKA_MISTO_SOUBORU.format(c="deploy/nginx.conf"))
    elif not nginx.is_file():
        z.chyba("chybi deploy/nginx.conf", "README krok 2: cp deploy/nginx.example.conf deploy/nginx.conf")
    elif (radky := radky_se_zastupnou_domenou(nginx.read_text(encoding="utf-8"))):
        z.chyba("v deploy/nginx.conf zustala zastupna domena glucobite.example "
                f"(radek {', '.join(map(str, radky[:5]))}{', ...' if len(radky) > 5 else ''})",
                "nginx by hledal certifikat pro cizi domenu a appka se k serveru nepripoji (README krok 3)")
    else:
        z.ok("deploy/nginx.conf ma tvou domenu")
    for jmeno in ("nginx/security_headers.conf", "nginx/public/reset-password.html"):
        if (dep / jmeno).is_dir():
            z.chyba(f"deploy/{jmeno} je SLOZKA misto souboru", SLOZKA_MISTO_SOUBORU.format(c=f"deploy/{jmeno}"))
        elif not (dep / jmeno).is_file():
            z.chyba(f"chybi deploy/{jmeno}", "soubor je soucasti verejneho repa - neuplny klon?")
    if compose.is_file():
        uz_hlaseno = {"deploy/nginx.conf", "deploy/nginx/security_headers.conf",
                      "deploy/nginx/public/reset-password.html"}
        for zdroj in slozky_misto_souboru_v_compose(compose.read_text(encoding="utf-8"), dep):
            if zdroj in uz_hlaseno:
                continue
            z.chyba(f"{zdroj} je SLOZKA, ale compose ji pripojuje na soubor",
                    SLOZKA_MISTO_SOUBORU.format(c=zdroj))
    al = dep / "nginx" / "public" / "assetlinks.json"
    if not al.is_file():
        z.varuj("chybi deploy/nginx/public/assetlinks.json",
                "odkaz z e-mailu obnovy hesla otevre prohlizec misto appky (README krok 4)")
    elif "CHANGE_ME" in al.read_text(encoding="utf-8"):
        z.varuj("assetlinks.json ma zastupny otisk", "Android odkaz neprevezme do appky (README krok 4)")
    else:
        _assetlinks_shoda(z, al)
    for slozka in ("data", "logs"):
        p = koren / slozka
        if not p.is_dir():
            z.varuj(f"slozka {slozka}/ jeste neexistuje",
                    "Docker ji vyrobi jako root a backend do ni nesmi psat (README krok 5: mkdir + chown)")
    _service_key(z, dep, env)


SLOZKA_MISTO_SOUBORU = (
    "Docker ji vyrobil sam, protoze soubor pri startu neexistoval (napr. instalace ze soukromeho repa, "
    "kde lezi v nginx/ misto deploy/nginx/); nginx pak pada ve smycce 'Is a directory'. Oprava: "
    "zastav nginx, smaz prazdnou slozku (sudo rmdir {c}), nakopiruj spravny soubor a spust znovu up -d")
_SOUBOR_V_KONTEJNERU = re.compile(r"\.(conf|html|json|pem|key|crt|txt|ya?ml)$")


def slozky_misto_souboru_v_compose(compose_text: str, dep: Path) -> list[str]:
    """Relativni bind mounty (``./x:/etc/y.conf``), kde cil v kontejneru je soubor a na hostu lezi SLOZKA."""
    vysl: list[str] = []
    for radek in compose_text.splitlines():
        m = re.match(r"""^\s*-\s*["']?(\.{1,2}/[^:"'\s]+):([^:"'\s]+)""", _bez_komentare(radek))
        if not m or not _SOUBOR_V_KONTEJNERU.search(m.group(2)):
            continue
        host = (dep / m.group(1)).resolve()
        if host.is_dir():
            try:
                vysl.append(str(host.relative_to(dep.parent)).replace(os.sep, "/"))
            except ValueError:
                vysl.append(str(host))
    return sorted(set(vysl))


def _assetlinks_shoda(z: Zprava, al: Path) -> None:
    """RUN9-APP-ID: ID odvozene z otisku (app.glucobite.k + 12 hex) musi sedet s otiskem v souboru."""
    try:
        cil = json.loads(al.read_text(encoding="utf-8"))[0]["target"]
        balik = str(cil["package_name"])
        otisky = [normalizuj_otisk(o) for o in cil["sha256_cert_fingerprints"]]
    except (ValueError, KeyError, IndexError, TypeError):
        z.chyba("deploy/nginx/public/assetlinks.json neni platny",
                "Android ho neprecte; vyrob ho znovu: python3 deploy/glucobite.py assetlinks <otisk> --prepsat")
        return
    if balik.startswith(ID_PREDPONA) and not any(id_aplikace_z_otisku(o) == balik for o in otisky):
        z.chyba(f"v assetlinks.json ID aplikace {balik} nesedi s otiskem",
                "ID se odvozuje z otisku podpisoveho certifikatu - jeden z nich je spatne opsany; "
                "vyrob soubor znovu: python3 deploy/glucobite.py assetlinks <otisk> --prepsat")
    else:
        z.ok(f"assetlinks.json je platny (ID aplikace {balik})")


def _service_key(z: Zprava, dep: Path, env: dict[str, str]) -> None:
    sk = dep / "dohled-secrets" / "service-key"
    if not sk.is_file():
        return  # dohled je volitelny
    precte = True
    if JE_POSIX:  # K7-35: kontejner dohledu (UID 10001) musi soubor precist a do slozky vlezt
        try:
            precte = _kontejner_precte(*_vlastnik_a_prava(sk)) and \
                _kontejner_precte(*_vlastnik_a_prava(sk.parent), bit=1)
        except OSError:
            precte = True  # prava nezjistena - posoudi to cteni nize
        if not precte:
            z.chyba(f"kontejner dohledu (UID {DOHLED_UID}) neprecte deploy/dohled-secrets/service-key",
                    "dohled je slepy (/ready = not_ready); oprav (slozka musi mit aspon 755):\n"
                    "           " + RUCNI_PRAVA)
    try:
        hodnota = sk.read_text(encoding="utf-8").strip()
    except PermissionError:
        z.varuj("deploy/dohled-secrets/service-key nejde precist (prava) - neporovnam ho s .env",
                f"soubor ma patrit uzivateli {DOHLED_UID} a tve skupine s pravy 640; pak ho precte "
                "kontejner i doctor:\n           " + RUCNI_PRAVA)
        return
    klic = env.get("ADMIN_DASHBOARD_SERVICE_KEY")
    if klic and hodnota != klic:
        z.chyba("deploy/dohled-secrets/service-key se neshoduje s .env",
                "dohled se k backendu neprihlasi (401); obnov: python3 deploy/glucobite.py dohled-klic --prepsat")
    elif klic and precte:
        z.ok("deploy/dohled-secrets/service-key sedi s .env" + (" a kontejner dohledu ho precte" if JE_POSIX else ""))


def _bez_komentare(radek: str) -> str:
    """Radek nginx bez komentare: ``#`` mimo uvozovky az do konce radku (K7-36)."""
    uvozovka = ""
    for i, znak in enumerate(radek):
        if uvozovka:
            if znak == uvozovka and radek[i - 1:i] != "\\":
                uvozovka = ""
        elif znak in "\"'":
            uvozovka = znak
        elif znak == "#":
            return radek[:i]
    return radek


def radky_se_zastupnou_domenou(nginx_text: str) -> list[int]:
    """Cisla radku (od 1), kde je zastupna domena ve skutecne direktive - komentare se nepocitaji."""
    return [i for i, r in enumerate(nginx_text.splitlines(), 1) if ma_zastupnou_domenu(_bez_komentare(r))]


def verejny_port_nginx(compose_text: str) -> int | None:
    """Port na hostiteli, na ktery compose mapuje HTTPS nginx (``"8443:443"`` => 8443); None = nezjisteno."""
    m = re.search(r"""["']?(?:[\d.]+:)?(\d{1,5}):443(?!\d)(?:/tcp)?["']?""", compose_text)
    return int(m.group(1)) if m else None


def _port(z: Zprava, koren: Path, env: dict[str, str]) -> None:
    """K7-32 (3): server mimo 443 (napr. NAS, kde 443 drzi DSM) potrebuje PUBLIC_BASE_URL i s portem."""
    compose = koren / "deploy" / "docker-compose.yml"
    if not compose.is_file():
        return
    port = verejny_port_nginx(compose.read_text(encoding="utf-8"))
    if port is None or port == 443:
        return
    pbu = env.get("PUBLIC_BASE_URL", "")
    if not pbu:
        z.chyba(f"nginx bezi na portu {port} (ne 443), ale PUBLIC_BASE_URL neni nastavene",
                "odkazy v e-mailech a zprava pro lekare by vedly na port 443 - tam je jina sluzba (napr. DSM na NAS)")
    elif not re.search(rf":{port}(/|$)", pbu):
        z.chyba(f"PUBLIC_BASE_URL nema port {port}",
                f"nginx posloucha na {port}; odkazy bez portu vedou na 443 (jina sluzba); uprav na https://host:{port}")
    else:
        z.ok(f"PUBLIC_BASE_URL nese port {port} jako nginx")


# --- NGINX2Root (20. 11. 2026): tvoje kopie compose se pri `git pull` NEaktualizuje ---
# Opraveno v nginx 1.30.7 (stable) a 1.31.9 (mainline). deploy/docker-compose.yml je tvoje
# kopie vzoru (v .gitignore) => novy obraz ze vzoru se do ni sam nedostane; doctor na to upozorni.
NGINX_OPRAVENO = {(1, 30): 7, (1, 31): 9}  # vetev => prvni opraveny patch; vetve >= 1.32 jsou opravene
NGINX_MINIMUM = "1.30.7"


def nginx_obraz_verze(compose_text: str) -> tuple[str, tuple[int, ...]] | None:
    """Obraz nginx z compose (``image: nginx:1.25-alpine`` => ("nginx:1.25-alpine", (1, 25))); None = nezjisteno."""
    for radek in compose_text.splitlines():
        m = re.match(r"""\s*image:\s*["']?((?:docker\.io/)?(?:library/)?nginx:(\d+)\.(\d+)(?:\.(\d+))?[^\s"']*)""",
                     _bez_komentare(radek))
        if m:
            return m.group(1), tuple(int(c) for c in m.group(2, 3, 4) if c is not None)
    return None


def nginx_zranitelny(verze: tuple[int, ...]) -> bool:
    """True = verze pred opravou NGINX2Root (bez patche, napr. 1.25, se bere jako zranitelna)."""
    vetev = verze[:2]
    if vetev < (1, 30):
        return True
    if vetev in NGINX_OPRAVENO:
        return len(verze) < 3 or verze[2] < NGINX_OPRAVENO[vetev]
    return False


def _nginx_obraz(z: Zprava, koren: Path) -> None:
    compose = koren / "deploy" / "docker-compose.yml"
    if not compose.is_file():
        return
    nalez = nginx_obraz_verze(compose.read_text(encoding="utf-8"))
    if nalez is None:
        return
    obraz, verze = nalez
    if nginx_zranitelny(verze):
        z.varuj(f"deploy/docker-compose.yml ma stary obraz {obraz} (bezpecnostni chyba NGINX2Root, port 443)",
                f"minimum je nginx {NGINX_MINIMUM}: prepis radek 'image:' u nginx podle "
                "deploy/docker-compose.example.yml a pak: docker compose -f deploy/docker-compose.yml "
                "--env-file .env up -d nginx (deploy/README.md); nebo to udelam sam po potvrzeni: "
                "python3 deploy/glucobite.py doctor --oprav")
    else:
        z.ok(f"obraz nginx {obraz.split('@')[0]} je opraveny (NGINX2Root)")


class _JenPozor(Zprava):
    """Zprava pro update: OK mlci, POZOR se jen sbira (vypise se na konci vyrazne)."""

    def __init__(self) -> None:
        super().__init__()
        self.varovani: list[tuple[str, str]] = []

    def ok(self, co: str) -> None:
        pass

    def varuj(self, co: str, proc: str) -> None:
        self.pozor += 1
        self.varovani.append((co, proc))


def _znacka_po_aktualizaci(koren: Path) -> None:
    """S5 (web 24. 11. 2026): na jake znacce vydani server ted je (driv jen hash). Jen cte git."""
    r = _spust(["git", "describe", "--tags", "--always"], koren, zachytit=True)
    jmeno = (r.stdout or "").strip() if r.returncode == 0 else ""
    if jmeno:
        print(f"  Server ted bezi na: {jmeno}  (znacky vydani: sestava-X.Y.Z; kdykoli zjistis: git describe --tags)")


def _doctor_po_aktualizaci(koren: Path) -> None:
    """Zkouska Pi 24. 11. 2026 (majitel: "preventivne doctor poustet vzdy"): po uspesne aktualizaci
    se doctor pusti sam. Jen cte; jeho vysledek aktualizaci NEshodi (ta uz probehla)."""
    print("\n=== Kontrola po aktualizaci: python3 deploy/glucobite.py doctor (jen cte, nic nemeni) ===")
    print("  Backend se muze jeste rozbihat - rekne-li doctor 'za minutu znovu', pust ho za minutu sam.")
    try:
        doctor(koren)
    except Exception as exc:  # noqa: BLE001 - kontrola navic nesmi shodit hotovou aktualizaci
        print(f"  doctor se nepovedlo spustit ({type(exc).__name__}) - pust ho rucne: python3 deploy/glucobite.py doctor")


def _interaktivni() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError, OSError):
        return False


def _nginx_po_aktualizaci(koren: Path, vstup=None, interaktivni=None) -> None:
    """VM 24. 11. 2026 (navrh 5): update sam od sebe NEMENI tvou kopii compose => stary nginx zustava.

    Stejna kontrola jako v doctoru (_nginx_obraz). TP-8 (web 24. 11. 2026, majitel 25. 11. "udelej D"):
    cloveku u terminalu se rovnou nabidne oprava jednoho radku (oprav_nginx, po potvrzeni a/n).
    Bez terminalu (skript, cron) jen POZOR. Aktualizace kvuli tomu nikdy neselze.
    """
    z = _JenPozor()
    za = _JenPozor()  # Sestava 1.0.0 (VM 7. 12. 2026, A-1): i deploy/nginx.conf, ne jen obraz
    try:
        _nginx_obraz(z, koren)
    except (OSError, UnicodeDecodeError):
        pass  # kontrola je jen pojistka navic; nejde precist => doctor to nahlasi sam
    try:
        _nginx_adresa_backendu(za, koren)
    except (OSError, UnicodeDecodeError):
        pass
    for co, proc in z.varovani + za.varovani:
        print("\n" + "!" * 72)
        print(f"POZOR: {co}")
        print(f"  {proc}")
        print("  Aktualizace tvou kopii deploy/docker-compose.yml ani deploy/nginx.conf sama NEMENI (jsou tvoje).")
        print("!" * 72)
    if not (z.varovani or za.varovani) or not (_interaktivni() if interaktivni is None else interaktivni):
        return
    # VM 7. 12. 2026 (A-1): po update nabidnout OBE opravy hned (driv jen obraz; nginx.conf pak
    # doctor dal hlasil POZOR a clovek musel sam na `doctor --oprav`). Kazda zvlast s a/n.
    for jen_kdyz, oprava in ((z.varovani, oprav_nginx), (za.varovani, oprav_nginx_adresu)):
        if not jen_kdyz:
            continue
        try:
            oprava(koren, vstup=vstup)
        except Exception as exc:  # noqa: BLE001 - nabidka navic nesmi shodit hotovou aktualizaci
            print(f"  Opravu se nepovedlo dokoncit ({type(exc).__name__}) - pust ji rucne: "
                  "python3 deploy/glucobite.py doctor --oprav")


def _radek_s_obrazem(radky: list[str]) -> int | None:
    for i, radek in enumerate(radky):
        if nginx_obraz_verze(radek) is not None:
            return i
    return None


def oprav_nginx(koren: Path, vstup=None, bez_dockeru: bool = False) -> int:
    """TP-8 (25. 11. 2026): prepise JEN radek ``image:`` u nginx ve tve kopii compose podle vzoru.

    Po potvrzeni ``a``; predtim zaloha ``deploy/docker-compose.yml.bak-<cas>``; po zapisu se overi, ze se
    zmenil prave jeden radek (jinak se vrati zaloha); pak ``up -d nginx``. Nic jineho v souboru nemeni.
    rc: 0 opraveno / nebylo co opravit, 3 odmitnuto, 2 STOP (nic nezmeneno), 1 soubor opraven, ale nginx
    se nepodarilo restartovat.
    """
    import time

    compose = koren / "deploy" / "docker-compose.yml"
    vzor = koren / "deploy" / "docker-compose.example.yml"
    if not compose.is_file():
        print("STOP: chybi deploy/docker-compose.yml (deploy/README.md krok 2). Nic jsem nezmenil.")
        return 2
    with open(compose, encoding="utf-8", newline="") as f:
        text = f.read()
    radky = text.splitlines(keepends=True)
    i = _radek_s_obrazem(radky)
    if i is None:
        print("STOP: v deploy/docker-compose.yml jsem nenasel radek 'image: nginx:...'. Nic jsem nezmenil.")
        return 2
    obraz, verze = nginx_obraz_verze(radky[i])
    if not nginx_zranitelny(verze):
        print(f"OK: obraz nginx {obraz.split('@')[0]} je uz opraveny (NGINX2Root) - neni co menit.")
        return 0
    nalez_vzoru = nginx_obraz_verze(vzor.read_text(encoding="utf-8")) if vzor.is_file() else None
    if nalez_vzoru is None or nginx_zranitelny(nalez_vzoru[1]):
        print("STOP: ve vzoru deploy/docker-compose.example.yml neni opraveny obraz nginx (stary klon repa?).")
        print("  Nejdriv aktualizuj: python3 deploy/glucobite.py update. Nic jsem nezmenil.")
        return 2
    novy_radek = radky[i].replace(obraz, nalez_vzoru[0], 1)
    zaloha = compose.with_name(f"docker-compose.yml.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    print("\nOprava nginx (NGINX2Root) ve tve kopii deploy/docker-compose.yml - zmeni se JEN tenhle jeden radek:")
    print(f"  ted:   {radky[i].strip()}")
    print(f"  nove:  {novy_radek.strip()}")
    print(f"  Puvodni soubor si nejdriv schovam jako deploy/{zaloha.name}; pak restartuji jen nginx (par sekund).")
    try:
        odpoved = (vstup or input)("Prepsat ten radek? (a/n): ")
    except EOFError:
        odpoved = ""
    if odpoved.strip().lower() not in ("a", "ano", "y", "yes"):
        print("Nic jsem nezmenil. Rucni postup: deploy/README.md (radek 'image:' u nginx podle vzoru).")
        return 3
    shutil.copy2(compose, zaloha)
    puvodni = list(radky)
    radky[i] = novy_radek
    with open(compose, "w", encoding="utf-8", newline="") as f:
        f.write("".join(radky))
    with open(compose, encoding="utf-8", newline="") as f:
        po = f.read().splitlines(keepends=True)
    zmenene = [j for j in range(max(len(po), len(puvodni)))
               if j >= len(po) or j >= len(puvodni) or po[j] != puvodni[j]]
    nalez_po = nginx_obraz_verze(po[i]) if i < len(po) else None
    if zmenene != [i] or nalez_po is None or nginx_zranitelny(nalez_po[1]):
        shutil.copy2(zaloha, compose)
        print("STOP: zapis nedopadl podle ocekavani - vratil jsem puvodni soubor ze zalohy. Napis: lukas@glucobite.app")
        return 2
    print(f"OK: radek prepsan (zaloha: deploy/{zaloha.name}).")
    prikaz = " ".join(COMPOSE + ["up", "-d", "nginx"])
    if bez_dockeru or shutil.which("docker") is None:
        print(f"  Docker tu neni - na serveru pak spust: {prikaz}")
        return 0
    print(f"Restartuji nginx s novym obrazem: {prikaz}")
    if _spust(COMPOSE + ["up", "-d", "nginx"], koren).returncode:
        print("CHYBA: nginx se nepodarilo spustit s novym obrazem (sit? stazeni obrazu?). Soubor uz je opraveny;")
        print(f"  zkus za chvili znovu: {prikaz}")
        print(f"  Vratit puvodni: cp deploy/{zaloha.name} deploy/docker-compose.yml")
        return 1
    print("OK: nginx bezi s opravenym obrazem. Overeni: python3 deploy/glucobite.py doctor")
    return 0


# --- VM kolo 4 (26. 11. 2026, 6b): nginx drzel starou adresu backendu => 502 pro vsechny ---
# `proxy_pass http://glucobite:8765;` nginx prelozi JEN pri svem startu. Kdyz `up -d` vytvori znovu
# databazi i backend (zmena hesla DB, vypadek DB), kontejnery si prohodi adresy a nginx posila na starou
# (kde je ted databaze) => 502, i kdyz backend bezi a doctor i `docker ps` hlasi OK. Oprava: Docker DNS
# (127.0.0.11) + promenna v proxy_pass => preklad prubezne (stejne jako dohled v nginx/nginx.conf majitele).
NGINX_STATICKY_RE = re.compile(r"^([ \t]*)proxy_pass[ \t]+http://glucobite:8765[ \t]*;", re.M)
NGINX_HTTP_RE = re.compile(r"^[ \t]*http[ \t]*\{[^\n]*\n", re.M)
NGINX_RESOLVER_RE = re.compile(r"^[ \t]*resolver[ \t]", re.M)
NGINX_DYN_KOMENTAR = (
    "    # VM kolo 4 (26. 11. 2026): adresu backendu prekladat prubezne (Docker DNS), ne jen pri startu\n"
    "    # nginxu - po znovuvytvoreni databaze a backendu (zmena hesla DB, vypadek DB) jinak 502 pro vsechny.\n")
NGINX_DYN_RESOLVER = "    resolver 127.0.0.11 valid=10s ipv6=off;\n"
NGINX_DYN_MAP = "    map $host $gb_backend {\n        default glucobite:8765;\n    }\n"


def nginx_backend_staticky(text: str) -> int:
    """Kolik `proxy_pass http://glucobite:8765;` (bez komentaru) preklada adresu backendu jen pri startu."""
    return len(NGINX_STATICKY_RE.findall("\n".join(_bez_komentare(r) for r in text.splitlines())))


def nginx_na_dynamicky(text: str) -> str | None:
    """Prepise staticke proxy_pass na `http://$gb_backend` a za `http {` doplni resolver + map.

    Vraci novy text, nebo None (neni co menit / nejde bezpecne: chybi `http {`). Existujici `resolver`
    (napr. kvuli dohledu) se nezdvoji, uz zavedena promenna `$gb_backend` taky ne.
    """
    if nginx_backend_staticky(text) == 0:
        return None
    m = NGINX_HTTP_RE.search(text)
    if m is None:
        return None
    blok = NGINX_DYN_KOMENTAR
    if not NGINX_RESOLVER_RE.search(text):
        blok += NGINX_DYN_RESOLVER
    if "$gb_backend {" not in text:
        blok += NGINX_DYN_MAP
    novy = text[:m.end()] + blok + text[m.end():]
    return NGINX_STATICKY_RE.sub(r"\1proxy_pass http://$gb_backend;", novy)


def _nginx_adresa_backendu(z: Zprava, koren: Path) -> None:
    nginx = koren / "deploy" / "nginx.conf"
    if not nginx.is_file():
        return  # chybejici soubor hlasi _soubory
    if nginx_backend_staticky(nginx.read_text(encoding="utf-8")):
        z.varuj("deploy/nginx.conf zjisti adresu backendu jen pri startu nginxu (po zmene hesla DB nebo "
                "vypadku databaze pak 502 pro vsechny)",
                "oprava (zaloha + kontrola nginx -t + restart nginx): python3 deploy/glucobite.py doctor --oprav; "
                "do te doby po kazdem up -d: " + " ".join(COMPOSE + ["restart", "nginx"]))
    else:
        z.ok("deploy/nginx.conf preklada adresu backendu prubezne")


def oprav_nginx_adresu(koren: Path, vstup=None, bez_dockeru: bool = False) -> int:
    """VM kolo 4 (26. 11. 2026): tva kopie deploy/nginx.conf => prubezny preklad adresy backendu.

    Po potvrzeni ``a``; zaloha ``deploy/nginx.conf.bak-<cas>``; zapis NA MISTE (soubor je do kontejneru
    pripojeny primo, novy soubor by kontejner nevidel); pak ``nginx -t`` v kontejneru - chyba => vratit
    zalohu, nic nerestartovat. Teprve pak ``restart nginx``.
    rc: 0 opraveno / nebylo co, 3 odmitnuto, 2 STOP (nic nezmeneno), 1 soubor opraven, restart se nepovedl.
    """
    import time

    nginx = koren / "deploy" / "nginx.conf"
    if not nginx.is_file():
        return 0  # chybejici soubor nahlasi doctor (_soubory) - tady neni co opravit
    with open(nginx, encoding="utf-8", newline="") as f:
        text = f.read()
    novy = nginx_na_dynamicky(text)
    if novy is None:
        if nginx_backend_staticky(text):
            print("STOP: v deploy/nginx.conf jsem nenasel blok 'http {' - opravu udelej rucne podle "
                  "deploy/nginx.example.conf (resolver + map $gb_backend). Nic jsem nezmenil.")
            return 2
        print("OK: deploy/nginx.conf uz preklada adresu backendu prubezne - neni co menit.")
        return 0
    zaloha = nginx.with_name(f"nginx.conf.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    print("\nOprava deploy/nginx.conf (adresa backendu se bude zjistovat prubezne, ne jen pri startu):")
    print(f"  - {nginx_backend_staticky(text)}x 'proxy_pass http://glucobite:8765;' => 'proxy_pass http://$gb_backend;'")
    print("  - za 'http {' pribude resolver 127.0.0.11 (Docker) a map $gb_backend (pokud tam uz nejsou)")
    print(f"  Puvodni soubor si nejdriv schovam jako deploy/{zaloha.name}; pak nginx -t a restart jen nginx.")
    try:
        odpoved = (vstup or input)("Upravit deploy/nginx.conf? (a/n): ")
    except EOFError:
        odpoved = ""
    if odpoved.strip().lower() not in ("a", "ano", "y", "yes"):
        print("Nic jsem nezmenil. Do te doby po kazdem up -d: " + " ".join(COMPOSE + ["restart", "nginx"]))
        return 3
    shutil.copy2(nginx, zaloha)

    def _vrat() -> None:
        with open(nginx, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    with open(nginx, "w", encoding="utf-8", newline="") as f:
        f.write(novy)
    with open(nginx, encoding="utf-8", newline="") as f:
        if f.read() != novy:
            _vrat()
            print("STOP: zapis nedopadl - vratil jsem puvodni soubor. Napis: lukas@glucobite.app")
            return 2
    print(f"OK: deploy/nginx.conf upraven (zaloha: deploy/{zaloha.name}).")
    prikaz = " ".join(COMPOSE + ["restart", "nginx"])
    if bez_dockeru or shutil.which("docker") is None:
        print(f"  Docker tu neni - na serveru pak spust: {prikaz}")
        return 0
    if _spust(COMPOSE + ["exec", "-T", "nginx", "nginx", "-t"], koren, zachytit=True).returncode:
        _vrat()
        print("STOP: nginx -t novou konfiguraci odmitl - vratil jsem puvodni soubor, nginx jsem nerestartoval.")
        print("  Napis: lukas@glucobite.app")
        return 2
    print("OK nginx -t: konfigurace v poradku")
    if _spust(COMPOSE + ["restart", "nginx"], koren).returncode:
        print(f"CHYBA: nginx se nepodarilo restartovat. Zkus: {prikaz}")
        print(f"  Vratit puvodni: cp deploy/{zaloha.name} deploy/nginx.conf  a pak: {prikaz}")
        return 1
    print("OK: nginx bezi s prubeznym prekladem adresy backendu. Overeni: python3 deploy/glucobite.py doctor")
    return 0


def _nginx_po_up(koren: Path) -> None:
    """Po `up -d` (update): kdyz kopie nginx.conf jeste preklada staticky, restartovat nginx (jen nase sluzba)."""
    try:
        staticky = nginx_backend_staticky((koren / "deploy" / "nginx.conf").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return
    if staticky and _spust(COMPOSE + ["restart", "nginx"], koren, zachytit=True).returncode == 0:
        print("  OK nginx restartovan (tvoje deploy/nginx.conf zjistuje adresu backendu jen pri startu;")
        print("     trvala oprava: python3 deploy/glucobite.py doctor --oprav)")


# --- VM kolo 4 (26. 11. 2026, 6b): heslo DB overit PRES BACKEND ---
# `psql` v kontejneru databaze heslo neoveri (pg_hba: local/127.0.0.1 trust) => "OK" i pri spatnem hesle.
# Spolehlive je jen: backend (s heslem z .env) se k databazi pripojil = /api/health/live 200.
LIVE_PY = ("import urllib.request,urllib.error\n"
           "try:\n"
           "    print(urllib.request.urlopen('http://127.0.0.1:8765/api/health/live',timeout=5).status)\n"
           "except urllib.error.HTTPError as e:\n"
           "    print(e.code)\n")


def _backend_databaze(z: Zprava, koren: Path, pokusu: int = 1, pauza_s: float = 5.0,
                      backend_bezi: bool = True) -> None:
    import time

    kod = ""
    for i in range(pokusu):
        r = _spust(COMPOSE + ["exec", "-T", "glucobite", "python", "-c", LIVE_PY], koren, zachytit=True)
        kod = (r.stdout or "").strip() if r.returncode == 0 else ""
        if kod in ("200", "503"):
            break
        if i + 1 < pokusu:
            time.sleep(pauza_s)  # backend se muze jeste rozbihat
    if kod == "200":
        z.ok("backend se pripojil k databazi (heslo v .env sedi)")
    elif kod == "503":
        z.chyba("backend se k databazi NEPRIPOJIL (/api/health/live 503)",
                "nesouhlasi heslo v .env a v databazi, nebo databaze nebezi; log: "
                + " ".join(COMPOSE + ["logs", "glucobite", "--tail", "30"]))
    elif _log_spatne_heslo(koren):
        # VM opravy kola 4 (26. 11. 2026, 3b): pri spatnem hesle se backend vubec nerozbehne (zkousi DB
        # a restartuje se) => /api/health/live neodpovi ani 503. Pozna se jen z logu.
        z.chyba("heslo databaze v .env NESEDI s databazi (log backendu: password authentication failed)",
                "vrat v .env puvodni heslo, nebo ho v databazi nastav na to z .env (navod: vymena hesla DB, "
                "krok 4.A 'Kdyz ne'); pak: " + " ".join(COMPOSE + ["up", "-d"]))
    elif not backend_bezi:
        # VM hlasky pomocnika (1. 12. 2026): u ZASTAVENEHO backendu "rozbiha se?" nesedelo - stoji.
        z.varuj("spojeni backend -> databaze nezjisteno (kontejner glucobite nebezi)",
                "nejdriv spust backend podle radku CHYBA vyse, pak znovu: python3 deploy/glucobite.py doctor")
    else:
        z.varuj("spojeni backend -> databaze nezjisteno (backend neodpovida)",
                "rozbiha se? za minutu znovu: python3 deploy/glucobite.py doctor")


def _log_spatne_heslo(koren: Path) -> bool:
    """Je v poslednich 50 radcich logu backendu `password authentication failed`? Chyba => False."""
    try:
        r = _spust(COMPOSE + ["logs", "--tail", "50", "glucobite"], koren, zachytit=True)
    except OSError:
        return False
    return r.returncode == 0 and "password authentication failed" in (r.stdout or "")


# --- VM 16. 11. 2026: misto na disku, platnost certifikatu, bezici kontejnery ---
GB = 1024 ** 3
DISK_CHYBA_POD_GB = 1
DISK_POZOR_POD_GB = 5
DISK_POZOR_POD_PROCENT = 10
CERT_POZOR_POD_DNY = 21  # stejne jako poplach dohledu (check-cert-expiry.sh)
OCEKAVANE_SLUZBY = ("glucobite", "glucobite_db", "nginx")


def verdikt_disku(volno: int, celkem: int) -> str:
    """``chyba`` | ``pozor`` | ``ok`` podle volneho mista (bajty)."""
    if volno < DISK_CHYBA_POD_GB * GB:
        return "chyba"
    if volno < DISK_POZOR_POD_GB * GB or (celkem and volno * 100 < celkem * DISK_POZOR_POD_PROCENT):
        return "pozor"
    return "ok"


def _disk(z: Zprava, koren: Path) -> None:
    mista = [("repo (data, logy, zalohy)", koren)]
    if JE_POSIX and Path("/var/lib/docker").is_dir():
        mista.append(("Docker (databaze, obrazy)", Path("/var/lib/docker")))
    videno: set[int] = set()
    for popis, cesta in mista:
        try:
            zarizeni = cesta.stat().st_dev
            if zarizeni in videno:
                continue  # stejny disk - nehlasit dvakrat
            videno.add(zarizeni)
            u = shutil.disk_usage(str(cesta))
        except OSError as exc:
            z.varuj(f"volne misto pro {popis} nezjisteno", f"{type(exc).__name__} - over rucne: df -h")
            continue
        text = f"volne misto pro {popis}: {u.free / GB:.1f} GB z {u.total / GB:.0f} GB"
        v = verdikt_disku(u.free, u.total)
        if v == "chyba":
            z.chyba(text, "databaze ani zalohy se pri plnem disku nezapisou - uvolni misto (stare zalohy, "
                          "docker image prune), jinak server prestane prijimat data")
        elif v == "pozor":
            z.varuj(text, f"pod {DISK_POZOR_POD_GB} GB / {DISK_POZOR_POD_PROCENT} % se disk brzy zaplni "
                          "(zalohy, logy, obrazy Dockeru) - uvolni misto driv, nez prestane zapisovat databaze")
        else:
            z.ok(text)


def cesty_certifikatu(nginx_text: str) -> list[str]:
    """Cesty z direktiv ``ssl_certificate`` (bez ``_key``), komentare se nepocitaji."""
    vysl: list[str] = []
    for r in nginx_text.splitlines():
        m = re.search(r"(?:^|[\s;{])ssl_certificate\s+([^;\s]+)\s*;", _bez_komentare(r))
        if m:
            cesta = m.group(1).strip("\"'")
            if cesta not in vysl:
                vysl.append(cesta)
    return vysl


def server_name_nginx(nginx_text: str) -> str | None:
    for r in nginx_text.splitlines():
        m = re.search(r"\bserver_name\s+([^;\s]+)", _bez_komentare(r))
        if m and m.group(1) not in ("_", "localhost") and not ma_zastupnou_domenu(m.group(1)):
            return m.group(1)
    return None


def konec_platnosti_pem(cesta: Path) -> float | None:
    """Konec platnosti certifikatu (unix cas) z PEM souboru - jen VEREJNY certifikat, ne klic.

    Standardni knihovna: ``ssl._ssl._test_decode_cert`` (CPython); jinak ``openssl x509 -enddate``.
    ``PermissionError`` / ``FileNotFoundError`` propadne volajicimu ("neprectu" != "neumim").
    """
    with open(cesta, "rb"):
        pass
    try:
        info = ssl._ssl._test_decode_cert(str(cesta))  # type: ignore[attr-defined]
        return float(ssl.cert_time_to_seconds(info["notAfter"]))
    except (AttributeError, KeyError, ValueError, ssl.SSLError):
        pass
    if shutil.which("openssl"):
        try:
            r = subprocess.run(["openssl", "x509", "-enddate", "-noout", "-in", str(cesta)],
                               capture_output=True, text=True, timeout=10)
            m = re.search(r"notAfter=(.+)", r.stdout)
            if r.returncode == 0 and m:
                return float(ssl.cert_time_to_seconds(m.group(1).strip()))
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    return None


def konec_platnosti_z_portu(host: str, port: int, sni: str | None, timeout: float = 5.0) -> float | None:
    """Zeptat se BEZICIHO nginx (jako appka), kdyz soubor nejde precist (Let's Encrypt = jen root)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # jen cteme datum platnosti, nic neposilame
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=sni or None) as tls:
                der = tls.getpeercert(binary_form=True)
    except (OSError, ssl.SSLError, ValueError):
        return None
    if not der:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        soubor = Path(tmp) / "cert.pem"
        soubor.write_text(ssl.DER_cert_to_PEM_cert(der), encoding="ascii")
        try:
            return konec_platnosti_pem(soubor)
        except OSError:
            return None


def _cert_vysledek(z: Zprava, odkud: str, konec: float, ted: float | None = None) -> None:
    dny = int((konec - (time.time() if ted is None else ted)) // 86400)
    datum = time.strftime("%d. %m. %Y", time.gmtime(konec))
    if dny < 0:
        z.chyba(f"TLS certifikat ({odkud}) VYPRSEL {datum}",
                "appka, hodinky i prohlizec odmitnou spojeni - obnov certifikat (certbot renew / tailscale cert) "
                "a pak: docker compose -f deploy/docker-compose.yml --env-file .env restart nginx")
    elif dny < CERT_POZOR_POD_DNY:
        z.varuj(f"TLS certifikat ({odkud}) plati uz jen {dny} dni (do {datum})",
                "po vyprseni se appka k serveru nepripoji - over automatickou obnovu (certbot renew --dry-run)")
    else:
        z.ok(f"TLS certifikat ({odkud}) plati jeste {dny} dni (do {datum})")


def _certifikat(z: Zprava, koren: Path, env: dict[str, str]) -> None:
    nginx = koren / "deploy" / "nginx.conf"
    if not nginx.is_file():
        return  # chybejici nginx.conf / slozku hlasi _soubory
    text = nginx.read_text(encoding="utf-8")
    cesty = cesty_certifikatu(text)
    if not cesty:
        return  # nginx.conf bez HTTPS (TLS konci jinde) - neni co merit
    compose = koren / "deploy" / "docker-compose.yml"
    port = (verejny_port_nginx(compose.read_text(encoding="utf-8")) if compose.is_file() else None) or 443
    cert_dir = os.environ.get("GB_CERT_DIR") or env.get("GB_CERT_DIR") or "/etc/letsencrypt"
    for vnitrni in cesty:
        if ma_zastupnou_domenu(vnitrni):
            continue  # zastupnou domenu hlasi _soubory
        host_cesta = Path(cert_dir + vnitrni[len("/etc/letsencrypt"):]) \
            if vnitrni.startswith("/etc/letsencrypt/") else None
        konec = None
        duvod = "cestu na hostiteli neznam (certifikat neni pod /etc/letsencrypt)"
        if host_cesta is not None:
            try:
                konec = konec_platnosti_pem(host_cesta)
                duvod = "soubor se neda precist jako certifikat"
            except PermissionError:
                duvod = "soubor smi cist jen root"
            except OSError:
                duvod = f"soubor {host_cesta} na hostiteli neexistuje (GB_CERT_DIR?)"
        if konec is not None:
            _cert_vysledek(z, str(host_cesta), konec)
            continue
        konec = konec_platnosti_z_portu("127.0.0.1", port, server_name_nginx(text))
        if konec is not None:
            _cert_vysledek(z, f"bezici nginx, port {port}", konec)
            continue
        z.varuj(f"platnost TLS certifikatu {vnitrni} nezjistena",
                f"{duvod} a nginx na 127.0.0.1:{port} neodpovedel; over rucne: "
                f"sudo openssl x509 -enddate -noout -in {host_cesta or vnitrni}")


def stav_kontejneru(vystup: str) -> dict[str, tuple[str, str]]:
    """Radky ``sluzba<TAB>State<TAB>Status`` z ``docker ps`` => {sluzba: (state, status)}."""
    vysl: dict[str, tuple[str, str]] = {}
    for radek in vystup.splitlines():
        casti = radek.split("\t")
        if len(casti) >= 3 and casti[0].strip():
            vysl[casti[0].strip()] = (casti[1].strip().lower(), casti[2].strip())
    return vysl


def _projekt_compose(koren: Path) -> str:
    compose = koren / "deploy" / "docker-compose.yml"
    if compose.is_file():
        m = re.search(r"^name:\s*['\"]?([A-Za-z0-9_.-]+)", compose.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return "deploy"  # compose bez "name:" = jmeno slozky


FORMAT_PS = '{{.Label "com.docker.compose.service"}}\t{{.State}}\t{{.Status}}'


def vyhodnot_kontejnery(z: Zprava, stav: dict[str, tuple[str, str]]) -> None:
    logy = "docker compose -f deploy/docker-compose.yml --env-file .env logs --tail 50 "
    for sluzba in OCEKAVANE_SLUZBY + tuple(sorted(set(stav) - set(OCEKAVANE_SLUZBY))):
        if sluzba not in stav:
            z.varuj(f"kontejner {sluzba} neexistuje",
                    "server jeste nebyl spusten? docker compose -f deploy/docker-compose.yml --env-file .env up -d")
            continue
        state, status = stav[sluzba]
        if state == "running" and "unhealthy" in status:
            z.chyba(f"kontejner {sluzba} bezi, ale je NEZDRAVY ({status})", "zkontroluj: " + logy + sluzba)
        elif state == "running" and "starting" in status:
            z.varuj(f"kontejner {sluzba} se teprve spousti ({status})", "pust doctor za minutu znovu")
        elif state == "running":
            z.ok(f"kontejner {sluzba} bezi ({status})")
        elif state == "restarting":
            z.chyba(f"kontejner {sluzba} NEBEZI (stav {state}: {status})",
                    "pada ve smycce (napr. nginx 'Is a directory', spatne heslo DB); zkontroluj: " + logy + sluzba)
        else:
            # VM opravy kola 4 (26. 11. 2026, 3c): zastaveny kontejner nepada ve smycce - staci ho spustit.
            z.chyba(f"kontejner {sluzba} NEBEZI (stav {state}: {status})",
                    "je zastaveny - spust: docker compose -f deploy/docker-compose.yml --env-file .env up -d; "
                    "kdyby hned zase spadl, zkontroluj: " + logy + sluzba)


def backend_bezi(stav: dict[str, tuple[str, str]] | None) -> bool:
    """Bezi kontejner backendu (nebo se restartuje)? Nezjisteno / chybi v seznamu => True (stara rada)."""
    if not stav or "glucobite" not in stav:
        return True
    return stav["glucobite"][0] in ("running", "restarting")


def _kontejnery(z: Zprava, koren: Path) -> dict[str, tuple[str, str]] | None:
    """Vyhodnoti kontejnery; vrati jejich stav (None = nezjisteno)."""
    projekt = _projekt_compose(koren)
    try:
        r = subprocess.run(["docker", "ps", "-a", "--filter", f"label=com.docker.compose.project={projekt}",
                            "--format", FORMAT_PS], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        z.varuj("stav kontejneru nezjisten", f"{type(exc).__name__} - over: docker compose ... ps")
        return None
    if r.returncode != 0:
        z.varuj("stav kontejneru nezjisten ('docker ps' selhal)",
                "nejspis chybi pravo na Docker (skupina docker / sudo); over: docker compose ... ps")
        return None
    stav = stav_kontejneru(r.stdout)
    vyhodnot_kontejnery(z, stav)
    return stav


def doctor(koren: Path, bez_dockeru: bool = False) -> int:
    z = Zprava()
    print("GlucoBite doctor - kontrola vlastniho serveru (hodnoty se nevypisuji)")
    if not bez_dockeru:
        _docker(z)
    env = _env(z, koren)
    _soubory(z, koren, env)
    _port(z, koren, env)
    _nginx_obraz(z, koren)
    _nginx_adresa_backendu(z, koren)
    _disk(z, koren)
    _certifikat(z, koren, env)
    if not bez_dockeru and shutil.which("docker"):
        stav = _kontejnery(z, koren)
        _backend_databaze(z, koren, pokusu=1, backend_bezi=backend_bezi(stav))
    print(f"Souhrn: {z.chyby} chyb, {z.pozor} upozorneni.")
    return 1 if z.chyby else 0


# --------------------------------------------------------------------------- dohled-klic
def dohled_klic(koren: Path, prepsat: bool) -> int:
    env_cesta = koren / ".env"
    if not env_cesta.is_file():
        print("STOP: chybi .env (nejdriv install).")
        return 2
    klic = nacti_env(env_cesta).get("ADMIN_DASHBOARD_SERVICE_KEY", "")
    if len(klic) < 32 or "CHANGE_ME" in klic:
        print("STOP: ADMIN_DASHBOARD_SERVICE_KEY v .env chybi / je zastupny - dohled by byl slepy.")
        return 2
    cil = koren / "deploy" / "dohled-secrets" / "service-key"
    if cil.exists():
        if not prepsat:
            print("STOP: deploy/dohled-secrets/service-key uz existuje (prepsani jen s --prepsat).")
            return 2
        cil.unlink()
    _zapis_tajne(cil, klic + "\n")
    if not JE_POSIX:
        print("OK: deploy/dohled-secrets/service-key zapsan (hodnota se nevypisuje).")
        return 0
    return 0 if _zpristupni_dohledu(cil, koren) else 3


def _zpristupni_dohledu(cil: Path, koren: Path) -> bool:
    """K7-35: kontejner dohledu bezi jako UID 10001 - soubor 600 hostitele by neprecetl (/ready not_ready).

    Vlastnik 10001, skupina = bezny uzivatel, prava 640: precte ho kontejner i doctor / zabal.sh,
    nikdo dalsi. Slozka 755 (jmena souboru nejsou tajna, obsah ano).
    """
    gid = _skupina_hostitele(koren)
    os.chmod(cil.parent, 0o755)
    os.chmod(cil, 0o640)
    try:
        _chown(cil, DOHLED_UID, gid)
    except PermissionError:
        if shutil.which("sudo") is None:
            return _prava_rucne()
        print(f"Kontejner dohledu bezi jako uzivatel {DOHLED_UID} - nastavuji vlastnika souboru pres sudo")
        print("(muze se zeptat na heslo tveho uzivatele na tomhle serveru):")
        try:
            r = subprocess.run(["sudo", "chown", f"{DOHLED_UID}:{gid}", str(cil)])
        except OSError:
            return _prava_rucne()
        if r.returncode != 0:
            return _prava_rucne()
    except OSError:
        # R8-A1: chown umi i EINVAL (rootless / LXC, UID 10001 mimo mapu) nebo EROFS - drive traceback
        # po zapisu klice a dohled slepy. sudo by tu nepomohlo => rovnou rucni postup.
        return _prava_rucne()
    print(f"OK: deploy/dohled-secrets/service-key zapsan (vlastnik {DOHLED_UID} = kontejner dohledu, "
          "skupina tvoje, prava 640; hodnota se nevypisuje).")
    return True


def _prava_rucne() -> bool:
    print("POZOR: deploy/dohled-secrets/service-key je zapsan, ale kontejner dohledu (uzivatel "
          f"{DOHLED_UID}) ho zatim NEPRECTE - dohled by byl slepy (/ready = not_ready).")
    print("  Oprav (z korene repa):")
    print("           " + RUCNI_PRAVA)
    return False


# --------------------------------------------------------------------------- assetlinks
# RUN9-APP-ID (varianta D, majitel 9. 11. 2026): vlastni sestaveni APK ma ID odvozene z otisku
# podpisoveho certifikatu: app.glucobite.k + prvnich 12 hex znaku SHA-256 otisku (DER certifikatu),
# malymi pismeny bez dvojtecek. Stejnou definici pouziva sestaveni APK (mobil).
# assetlinks.json = jedine misto serveru zavisle na ID: Android podle nej overi odkaz
# https://<server>/reset-password (obnova hesla) a otevre ho rovnou v aplikaci (App Link).
ID_PREDPONA = "app.glucobite.k"
ID_HEX = 12
ASSETLINKS_CESTA = Path("deploy") / "nginx" / "public" / "assetlinks.json"
_PROC_OTISK = ("Bez nej server bezi normalne, jen odkaz pro obnovu hesla (https://.../reset-password)\n"
               "  otevre prohlizec misto aplikace. Otisk SHA-256 podpisoveho certifikatu tve APK vypise\n"
               "  sestaveni APK, nebo: keytool -printcert -jarfile tvoje.apk (radek SHA256).\n"
               "  Az ho budes mit: python3 deploy/glucobite.py assetlinks <otisk>")


def normalizuj_otisk(text: str) -> str:
    """SHA-256 otisk v jakemkoli z beznych tvaru => ``AB:CD:...`` (32 dvojic, velka pismena).

    Prijme ``AB:CD:...``, ``ab:cd:...``, ``abcd...`` (64 hex) i s predponou ``SHA256:`` / mezerami.
    """
    t = (text or "").strip()
    t = re.sub(r"^(sha-?256)\s*[:=]?\s*", "", t, flags=re.I)
    hexa = re.sub(r"[\s:]", "", t)
    if not re.fullmatch(r"[0-9A-Fa-f]{64}", hexa):
        raise ValueError("otisk musi byt SHA-256 = 64 hex znaku (s dvojteckami nebo bez)")
    hexa = hexa.upper()
    return ":".join(hexa[i:i + 2] for i in range(0, 64, 2))


def id_aplikace_z_otisku(otisk: str) -> str:
    """``app.glucobite.k`` + prvnich 12 hex znaku otisku malymi pismeny (shodne s mobilem)."""
    return ID_PREDPONA + normalizuj_otisk(otisk).replace(":", "").lower()[:ID_HEX]


def sestav_assetlinks(otisk: str, id_aplikace: str | None = None) -> str:
    otisk_n = normalizuj_otisk(otisk)
    balik = id_aplikace or id_aplikace_z_otisku(otisk_n)
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+", balik):
        raise ValueError(f"ID aplikace '{balik}' nema tvar Android balicku (napr. app.glucobite.k1a2b3c4d5e6f)")
    data = [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": balik,
            "sha256_cert_fingerprints": [otisk_n],
        },
    }]
    return json.dumps(data, indent=2, ensure_ascii=True) + "\n"


def assetlinks(koren: Path, otisk: str | None, prepsat: bool = False, id_aplikace: str | None = None) -> int:
    cil = koren / ASSETLINKS_CESTA
    if not (otisk or "").strip():
        print("PRESKOCENO: assetlinks.json - otisk podpisoveho certifikatu APK nebyl zadan.")
        print("  " + _PROC_OTISK)
        return 0
    try:
        obsah = sestav_assetlinks(otisk, id_aplikace)
    except ValueError as exc:
        print(f"STOP: {exc}. Nic jsem nezapsal.")
        print("  Priklad: python3 deploy/glucobite.py assetlinks 1A:2B:...:9F  (nebo 64 znaku bez dvojtecek)")
        return 2
    balik = json.loads(obsah)[0]["target"]["package_name"]
    if cil.exists():
        stary = cil.read_text(encoding="utf-8")
        if stary == obsah:
            print(f"OK: {ASSETLINKS_CESTA.as_posix()} uz obsahuje presne tohle (ID aplikace {balik}).")
            return 0
        if not prepsat and "CHANGE_ME" not in stary:
            print(f"STOP: {ASSETLINKS_CESTA.as_posix()} uz existuje s jinym obsahem (prepsani jen s --prepsat).")
            print("  Proc: novy otisk = jina APK (jiny podpisovy klic). Starou appku by Android prestal overovat.")
            return 2
    cil.parent.mkdir(parents=True, exist_ok=True)
    cil.write_text(obsah, encoding="utf-8", newline="\n")
    if JE_POSIX:
        os.chmod(cil, 0o644)  # cte ho nginx v kontejneru; neni tajny (otisk je verejny)
    print(f"OK: {ASSETLINKS_CESTA.as_posix()} zapsan - ID aplikace {balik}.")
    print("  nginx ho posila na https://<tvuj server>/.well-known/assetlinks.json (bez restartu).")
    print("  Over v telefonu: odkaz pro obnovu hesla se ma otevrit primo v aplikaci.")
    return 0


# --------------------------------------------------------------------------- reset-heslo
# P1 (RUN9, 9. 11. 2026): obnova zapomenuteho hesla na serveru BEZ e-mailu (SMTP).
# Jen obal: logiku dela backend (scripts/reset_heslo.py) pres existujici obnovu hesla -
# jednorazovy kod s kratkou platnosti, vypsany jen sem do terminalu; heslo si nastavi
# uzivatel sam v aplikaci. Navod: docs/self-host/NAVOD-ZAPOMENUTE-HESLO.md.
def reset_heslo_prikaz(email: str, platnost_minut: int) -> list[str]:
    return ["docker", "compose", "-f", "deploy/docker-compose.yml", "--env-file", ".env",
            "exec", "-T", "glucobite", "python", "scripts/reset_heslo.py", email,
            "--platnost-minut", str(platnost_minut)]


def reset_heslo(koren: Path, email: str, platnost_minut: int) -> int:
    email = (email or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        print("STOP: zadej e-mail uctu, ktery zapomnel heslo (napr. uzivatel@example.org).")
        return 2
    if not 5 <= platnost_minut <= 120:
        print("STOP: --platnost-minut musi byt 5 az 120.")
        return 2
    for soubor, proc in ((".env", "server neni nainstalovany (python3 deploy/glucobite.py install ...)"),
                         ("deploy/docker-compose.yml", "chybi tvoje kopie compose (deploy/README.md krok 2)")):
        if not (koren / soubor).is_file():
            print(f"STOP: chybi {soubor} - {proc}.")
            return 2
    if shutil.which("docker") is None:
        print("STOP: docker neni nainstalovany - prikaz se spousti na serveru, kde GlucoBite bezi.")
        return 2
    # Vystup jde PRIMO do terminalu (nic se nezachytava ani neuklada) - je v nem jednorazovy kod.
    try:
        r = subprocess.run(reset_heslo_prikaz(email, platnost_minut), cwd=str(koren))
    except OSError as exc:
        print(f"STOP: docker compose nejde spustit ({type(exc).__name__}). Bezi Docker?")
        return 2
    if r.returncode not in (0, 2, 3):
        print(f"CHYBA: prikaz skoncil kodem {r.returncode}. Bezi server? Zkontroluj: python3 deploy/glucobite.py doctor")
    return r.returncode


# --------------------------------------------------------------------------- backup / update
# P2 (RUN9b, 10. 11. 2026): zaloha a aktualizace jednim prikazem pro VEREJNE rozlozeni instalace
# (deploy/docker-compose.yml, .env v koreni). backup jen vola deploy/stehovani/zaloha.sh (jedina
# implementace zalohy: pg_dump -Fc + data/ pres kontejner, kontrola pg_restore -l / tar -tzf,
# prava 600, .tmp az po kontrole). update = postup z docs/self-host/NAVOD-SESTAVENI-NA-PC.md
# (zpusob A) jako kroky; pri chybe NIC samo nevraci (navrat databaze = obnova zalohy, to ma
# udelat clovek vedome) - jen vypise presny postup navratu.
ZALOHA_SH = Path("deploy") / "stehovani" / "zaloha.sh"
OBRAZ_BACKEND = "glucobite-glucobite"  # deploy/docker-compose.example.yml: name: glucobite, sluzba glucobite
OBRAZ_DOHLED = "glucobite-dohled"  # tentyz compose projekt, sluzba dohled (profil dohled)
OBRAZ_ZALOZNI_TAG = "pred-aktualizaci"
COMPOSE = ["docker", "compose", "-f", "deploy/docker-compose.yml", "--env-file", ".env"]
VERSE_INFO_PY = ("import json,urllib.request;"
                 "d=json.load(urllib.request.urlopen('http://127.0.0.1:8765/api/v1/version-info',timeout=5));"
                 "print(d.get('api_contract_version', '?'))")


def _instalace_ok(koren: Path) -> bool:
    for soubor, proc in ((".env", "server neni nainstalovany (python3 deploy/glucobite.py install ...)"),
                         ("deploy/docker-compose.yml", "chybi tvoje kopie compose (deploy/README.md krok 2)"),
                         (ZALOHA_SH.as_posix(), "neuplny klon repa (soubor je soucasti verejneho repa)")):
        if not (koren / soubor).is_file():
            print(f"STOP: chybi {soubor} - {proc}.")
            return False
    for program in ("docker", "bash"):
        if shutil.which(program) is None:
            print(f"STOP: '{program}' neni k dispozici - prikaz se spousti na serveru (Linux), kde GlucoBite bezi.")
            return False
    return True


def zaloha_prikaz(cil: str | None, dny: int) -> list[str]:
    argv = ["bash", ZALOHA_SH.as_posix()]
    if cil:
        argv += ["--cil", cil]
    return argv + ["--dny", str(dny)]


def backup(koren: Path, cil: str | None = None, dny: int = 14) -> int:
    """Zaloha databaze + data/ s kontrolou citelnosti (deleguje na deploy/stehovani/zaloha.sh)."""
    if dny < 1:
        print("STOP: --dny musi byt aspon 1.")
        return 2
    if not _instalace_ok(koren):
        return 2
    print("Zaloha GlucoBite: databaze + slozka data/ (obe se po zapsani zkontroluji). .env se NEzalohuje -")
    print("  ten si zazalohuj jednou offline zvlast (sifrovaci klice).")
    try:
        r = subprocess.run(zaloha_prikaz(cil, dny), cwd=str(koren), env=dict(os.environ, GB_ROOT=str(koren)))
    except OSError as exc:
        print(f"STOP: zaloha nejde spustit ({type(exc).__name__}).")
        return 1
    if r.returncode != 0:
        print("CHYBA: zaloha se nepovedla (duvod je na radku STOP vyse). Nic neni oznaceno jako hotove.")
        return 1
    print("OK: zaloha hotova. Kopii slozky se zalohami drz i MIMO server (USB, NAS, jiny pocitac).")
    return 0


def _krok(cislo: int, text: str) -> None:
    print(f"\n[{cislo}/7] {text}")


def _spust(argv: list[str], koren: Path, zachytit: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=str(koren), capture_output=zachytit, text=True)


def _navrat(koren: Path, puvodni: str, migrace_mozna: bool, dohled: list[str],
            obraz_dohledu: bool = True, zaloha_pred: str | None = None) -> None:
    # VM 20. 11. 2026 (PRO-AGENTA-navrat-a-neoverene): `git reset --keep` misto `git checkout <hash>` -
    # repo zustane na vetvi (zadny odpojeny HEAD), dalsi `update` pak projde bez zasahu a "soucasna verze"
    # je spravne. Dohled (--dohled) ma vlastni schovany obraz, jinak by po navratu bezel novy.
    c = " ".join(COMPOSE + dohled)
    print("\n=== JAK SE VRATIT ke stare verzi (kazdy prikaz zvlast, z korene repa) ===")
    print(f"  git reset --keep {puvodni}")
    print(f"  docker tag {OBRAZ_BACKEND}:{OBRAZ_ZALOZNI_TAG} {OBRAZ_BACKEND}:latest")
    if dohled and obraz_dohledu:
        print(f"  docker tag {OBRAZ_DOHLED}:{OBRAZ_ZALOZNI_TAG} {OBRAZ_DOHLED}:latest")
    print(f"  {c} up -d --no-build")
    if dohled and not obraz_dohledu:
        print("  (obraz dohledu se pred aktualizaci nepodarilo schovat - dohled zustane na nove verzi)")
    print("  Repo zustane na sve vetvi - dalsi aktualizace pak zase normalne: python3 deploy/glucobite.py update")
    if migrace_mozna:
        print("  Databaze uz mohla byt prevedena na novou verzi (migrace jdou jen dopredu). Pak stara verze")
        print("  potrebuje i ZALOHU databaze z teto aktualizace - postup: docs/self-host/NAVOD-SESTAVENI-NA-PC.md,")
        if zaloha_pred:
            print(f"  cast 'Navrat'. Zaloha z doby PRED aktualizaci: {zaloha_pred} (+ data, nocni zaloha ji neprepise).")
        else:
            print("  cast 'Navrat'. Zaloha je ve slozce zalohy/ (dnesni glucobite-<datum>.dump).")
    print("  Nevis si rady? Nic nemaz (zadne 'down -v' ani 'prune') a napis: lukas@glucobite.app")


def zaloha_pred_aktualizaci(koren: Path, ted: float | None = None) -> str | None:
    """Web 15. kolo (25. 11. 2026): kopie dnesni zalohy pod jmenem pred-aktualizaci-<datum>-<HHMM>.

    Nocni zaloha (zaloha.sh, stejna slozka zalohy/) dava jmeno jen podle data a prepisuje (mv -f) => mohla prepsat
    zalohu z doby pred aktualizaci zalohou uz prevedene databaze. Kopie pod jinym jmenem: rotace zaloha.sh
    (glucobite-*.dump) ji nesmaze, prepsat ji nejde. Chyba kopie => jen POZOR (zaloha glucobite-<datum> existuje).
    Vraci relativni cestu kopie databaze, nebo None.
    """
    ted = time.time() if ted is None else ted
    den = time.strftime("%Y-%m-%d", time.localtime(ted))
    znacka = time.strftime("%Y-%m-%d-%H%M", time.localtime(ted))
    zal = koren / "zalohy"
    pary = [(zal / f"glucobite-{den}.dump", zal / f"pred-aktualizaci-{znacka}.dump"),
            (zal / f"glucobite-data-{den}.tar.gz", zal / f"pred-aktualizaci-data-{znacka}.tar.gz")]
    # K51-3 (VM 1. 12. 2026, majitel 7. 12. "pomocnik ano"): existujici kopie se NIKDY neprepise -
    # druhy update ve stejne minute dostane jmeno se sekundami (a pripadne poradim).
    if pary[0][1].exists():
        znacka = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(ted))
        n = 2
        zakl = znacka
        while (zal / f"pred-aktualizaci-{znacka}.dump").exists():
            znacka = f"{zakl}-{n}"
            n += 1
        pary = [(pary[0][0], zal / f"pred-aktualizaci-{znacka}.dump"),
                (pary[1][0], zal / f"pred-aktualizaci-data-{znacka}.tar.gz")]
    try:
        if not pary[0][0].is_file():
            print(f"  POZOR: {pary[0][0].name} nenalezena - kopii pred aktualizaci nedelam (zaloha probehla, viz vys).")
            return None
        for zdroj, cil in pary:
            if zdroj.is_file():
                shutil.copy2(zdroj, cil)
        print(f"  OK kopie pred aktualizaci: zalohy/{pary[0][1].name} (nocni zaloha ji neprepise ani nesmaze)")
        return f"zalohy/{pary[0][1].name}"
    except OSError as e:
        print(f"  POZOR: kopie pred aktualizaci se nepovedla ({e}) - zaloha zalohy/{pary[0][0].name} zustava;")
        print("  hned ji zkopiruj stranou, nocni zaloha by ji dnes prepsala.")
        return None


OBRAZ_NAVRAT_SOUBOR = Path("zalohy") / "pred-aktualizaci-obraz.txt"
#: K51-3 (7. 12. 2026): jmeno kopie zalohy z posledni SKUTECNE aktualizace (pro blok JAK SE VRATIT, kdyz
#: dalsi update nic noveho nestahne a obraz pro navrat se ponechava).
ZALOHA_NAVRAT_SOUBOR = Path("zalohy") / "pred-aktualizaci-zaloha.txt"


def _zaloha_pro_navrat(koren: Path, zapsat: str | None = None) -> str | None:
    """Zapise (zapsat) / precte jmeno zalohy z posledni skutecne aktualizace. Chyba => None (nic nezastavi)."""
    soubor = koren / ZALOHA_NAVRAT_SOUBOR
    try:
        if zapsat is not None:
            soubor.parent.mkdir(parents=True, exist_ok=True)
            soubor.write_text(zapsat + "\n", encoding="utf-8")
            return zapsat
        jmeno = soubor.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return jmeno if re.fullmatch(r"zalohy/pred-aktualizaci-[0-9-]+\.dump", jmeno) and (koren / jmeno).is_file() else None


def zapis_obraz_pro_navrat(koren: Path, commit: str) -> None:
    """Zapamatuje, z jake verze kodu je schovany obraz `pred-aktualizaci` (VM kolo 4, 26. 11. 2026)."""
    try:
        (koren / OBRAZ_NAVRAT_SOUBOR).parent.mkdir(parents=True, exist_ok=True)
        (koren / OBRAZ_NAVRAT_SOUBOR).write_text(commit + "\n", encoding="utf-8")
    except OSError:
        pass  # jen pojistka pro dalsi beh; aktualizaci kvuli ni nezastavovat


def ponechat_obraz_pro_navrat(koren: Path, verze: str | None, soucasny: str) -> str | None:
    """VM kolo 4 (26. 11. 2026, 1c): druhy `update` (git nic noveho neprinese) NESMI prepsat schovany obraz.

    Vraci commit schovaneho STARSIHO obrazu, kdyz se ma ponechat; jinak None (bezny postup: schovat).
    Ponechava se jen kdyz plati vse: zaznam existuje, je z jine verze nez soucasny kod, obraz s tou znackou
    porad existuje a stazeni by nic noveho neprineslo. Kdykoli neco nejde zjistit => None (stare chovani).
    """
    try:
        zapsany: str | None = (koren / OBRAZ_NAVRAT_SOUBOR).read_text(encoding="utf-8").strip()
    except OSError:
        zapsany = None
    if zapsany is not None and (not re.fullmatch(r"[0-9a-f]{7,64}", zapsany) or zapsany == soucasny):
        return None
    id_pred = _id_obrazu(koren, f"{OBRAZ_BACKEND}:{OBRAZ_ZALOZNI_TAG}")
    if id_pred is None:
        return None
    if zapsany is None:
        # VM opravy kola 4 (26. 11. 2026, 1b): prvni aktualizaci na verzi s touhle ochranou ridi jeste STARY
        # pomocnik (nacte se pred `git pull`) a zaznam nezapise. Schovany obraz se pak pozna jen tim, ze je
        # JINY nez soucasny - jen tehdy ho nechat (stejny / nezjisteny => bezny postup).
        id_latest = _id_obrazu(koren, f"{OBRAZ_BACKEND}:latest")
        if id_latest in (None, "?") or id_pred == "?" or id_pred == id_latest:
            return None
    if _spust(["git", "fetch", "--tags", "-q"], koren, zachytit=True).returncode:
        return None
    cil = _spust(["git", "rev-parse", "-q", "--verify", (f"{verze}^{{commit}}" if verze else "@{u}")],
                 koren, zachytit=True)
    if cil.returncode or cil.stdout.strip() != soucasny:
        return None
    if zapsany is None:
        zapsany = _verze_pred_minulou(koren, soucasny)
        if zapsany != NEZNAMA_VERZE:
            zapis_obraz_pro_navrat(koren, zapsany)
    return zapsany


NEZNAMA_VERZE = "<verze-pred-minulou-aktualizaci: git reflog>"


def _id_obrazu(koren: Path, obraz: str) -> str | None:
    """ID obrazu; None = neexistuje, "?" = existuje, ID nezjisteno."""
    r = _spust(["docker", "image", "inspect", "-f", "{{.Id}}", obraz], koren, zachytit=True)
    if r.returncode:
        return None
    return (r.stdout or "").strip() or "?"


def _verze_pred_minulou(koren: Path, soucasny: str) -> str:
    """Commit pred minulou aktualizaci: ORIG_HEAD (nastavi ho `git pull`), je-li predkem soucasneho."""
    r = _spust(["git", "rev-parse", "-q", "--verify", "ORIG_HEAD^{commit}"], koren, zachytit=True)
    orig = (r.stdout or "").strip() if r.returncode == 0 else ""
    if (re.fullmatch(r"[0-9a-f]{7,64}", orig) and orig != soucasny
            and _spust(["git", "merge-base", "--is-ancestor", orig, soucasny], koren, zachytit=True).returncode == 0):
        return orig
    return NEZNAMA_VERZE


def _ma_dohled(koren: Path) -> bool:
    """Bezi na serveru (nebo aspon existuje) dohled? = existuje jeho obraz. Nejde zjistit => False."""
    try:
        return _id_obrazu(koren, f"{OBRAZ_DOHLED}:latest") is not None
    except Exception:  # noqa: BLE001 - jen nabidka navic
        return False


def _nabidni_dohled(vstup=None, interaktivni=None) -> bool:
    """VM 7. 12. 2026 (A-1): `update` bez `--dohled` nechal dohled tise na stare verzi.

    Clovek u terminalu dostane otazku (a/n); bez terminalu (skript, cron) jen POZOR a dohled se nemeni.
    """
    print("POZOR: na serveru je i dohledove centrum, ale aktualizace je spustena bez --dohled =>")
    print("  dohled by zustal na stare verzi (novy server, stary dohled).")
    if not (_interaktivni() if interaktivni is None else interaktivni):
        print("  Dohled nemenim. Priste: python3 deploy/glucobite.py update --dohled")
        return False
    try:
        odpoved = (vstup or input)("Aktualizovat i dohled? (a/n): ")
    except EOFError:
        odpoved = ""
    if odpoved.strip().lower() in ("a", "ano", "y", "yes"):
        print("  OK, aktualizuji i dohled (jako s --dohled).")
        return True
    print("  Dohled nemenim. Priste: python3 deploy/glucobite.py update --dohled")
    return False


def update(koren: Path, verze: str | None, dohled: bool = False, jen_ukaz: bool = False,
           pokusu: int = 12, pauza_s: float = 5.0, vstup=None, interaktivni=None) -> int:
    """Aktualizace na serveru (zpusob A): zaloha -> obraz stranou -> kod -> build -> up -> migrace -> kontrola."""
    import time

    verze = (verze or "").strip() or None
    if verze is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}", verze):
        print("STOP: --verze ma tvar znacky (tagu) nebo vetve, napr. sestava-1.0.0.")
        return 2
    prof = ["--profile", "dohled"] if dohled else []
    kod = (["git", "fetch", "--tags"], ["git", "checkout", verze] if verze else ["git", "pull", "--ff-only"])
    kroky = [
        "zaloha: python3 deploy/glucobite.py backup",
        f"obraz stranou: docker tag {OBRAZ_BACKEND}:latest {OBRAZ_BACKEND}:{OBRAZ_ZALOZNI_TAG}"
        + (f" ; docker tag {OBRAZ_DOHLED}:latest {OBRAZ_DOHLED}:{OBRAZ_ZALOZNI_TAG}" if dohled else ""),
        "novy kod: " + " ; ".join(" ".join(k) for k in kod),
        "sestaveni: " + " ".join(COMPOSE + prof + ["build"]),
        "vymena: " + " ".join(COMPOSE + prof + ["up", "-d"]),
        "migrace (pojistka): " + " ".join(COMPOSE + ["exec", "-T", "glucobite", "alembic", "upgrade", "head"]),
        "kontrola: /api/v1/version-info uvnitr kontejneru backendu",
    ]
    if jen_ukaz:
        print("Aktualizace GlucoBite - JEN UKAZKA, nic se nespousti. Kroky:")
        for i, k in enumerate(kroky, 1):
            print(f"  {i}. {k}")
        print("\n(<soucasna-verze> = to, co ted vypise: git rev-parse HEAD; skutecna aktualizace ji vypise sama)")
        _navrat(koren, "<soucasna-verze>", True, prof)
        _nginx_po_aktualizaci(koren)
        return 0
    if not _instalace_ok(koren):
        return 2
    if shutil.which("git") is None:
        print("STOP: git neni nainstalovany - aktualizace bere novy kod z gitu.")
        return 2
    r = _spust(["git", "status", "--porcelain", "--untracked-files=no"], koren, zachytit=True)
    if r.returncode != 0:
        print("STOP: slozka neni git repo (git status selhal) - aktualizace jen v klonu repa GlucoBite.")
        return 2
    if r.stdout.strip():
        print("STOP: v repu jsou zmenene soubory, ktere jsou v gitu (git status). Aktualizace by je mohla prepsat.")
        print("  Nic jsem nezmenil. Nemaz je naslepo - zeptej se: lukas@glucobite.app")
        return 2
    # RUN10 / ZK-2 (13. 11. 2026): po `update --verze <tag>` zustane repo na
    # znacce (odpojeny HEAD) a `git pull --ff-only` by spadl az v kroku 3, PO
    # zaloze. => Bez --verze se to pozna hned tady a porad, co zadat.
    if verze is None and _spust(["git", "symbolic-ref", "-q", "HEAD"], koren,
                                zachytit=True).returncode != 0:
        print("STOP: repo neni na vetvi (odpojeny HEAD - po 'update --verze <znacka>' nebo po rucnim navratu")
        print("  prikazem 'git checkout <verze>'), takze 'git pull' nema kam. Nic jsem nezmenil.")
        print("  Chces nejnovejsi kod hlavni vetve: git checkout main  a pak znovu: python3 deploy/glucobite.py update")
        print("  Chces konkretni vydani: update --verze <znacka> (seznam znacek: git tag --sort=-creatordate | head).")
        return 2
    puvodni = _spust(["git", "rev-parse", "HEAD"], koren, zachytit=True).stdout.strip() or "?"
    print(f"Aktualizace GlucoBite. Soucasna verze kodu: {puvodni[:12]} (zapis si ji; znacka: git describe --tags).")
    if not dohled and _ma_dohled(koren):
        dohled = _nabidni_dohled(vstup, interaktivni)
        if dohled:
            prof = ["--profile", "dohled"]
            kroky[1] += f" ; docker tag {OBRAZ_DOHLED}:latest {OBRAZ_DOHLED}:{OBRAZ_ZALOZNI_TAG}"
            kroky[3] = "sestaveni: " + " ".join(COMPOSE + prof + ["build"])
            kroky[4] = "vymena: " + " ".join(COMPOSE + prof + ["up", "-d"])

    _krok(1, kroky[0])
    if backup(koren) != 0:
        print("STOP: bez platne zalohy neaktualizuji. Nic jsem nezmenil.")
        return 1
    # K51-3 (7. 12. 2026): nejdriv zjistit, jestli je vubec co stahovat. Kdyz ne (obraz pro navrat se
    # ponechava), kopie 'pred aktualizaci' se NEdela (byla by uz z doby PO minule aktualizaci) a navrat
    # jmenuje zalohu z te minule skutecne aktualizace.
    starsi = ponechat_obraz_pro_navrat(koren, verze, puvodni)
    if starsi:
        zaloha_pred = _zaloha_pro_navrat(koren)
        print("  OK nic noveho ke stazeni - kopii zalohy 'pred aktualizaci' nedelam; pro navrat plati "
              + (f"{zaloha_pred} (z minule aktualizace)." if zaloha_pred else "zaloha z minule aktualizace ve zalohy/."))
    else:
        zaloha_pred = zaloha_pred_aktualizaci(koren)
        if zaloha_pred:
            _zaloha_pro_navrat(koren, zaloha_pred)
    _krok(2, kroky[1])
    obraz_dohledu = dohled
    if starsi:
        # VM kolo 4 (26. 11. 2026, 1c): druhy `update` bez noveho kodu by prepsal schovany STARSI obraz
        # tim soucasnym => "navrat" by vratil tutez verzi. Schovany obraz i commit pro navrat ponechat.
        print(f"  OK nic noveho ke stazeni - schovany obraz {OBRAZ_ZALOZNI_TAG} "
              f"(verze {starsi if starsi == NEZNAMA_VERZE else starsi[:12]}) PONECHAVAM,")
        print("     at navrat vede opravdu na verzi pred minulou aktualizaci.")
        puvodni = starsi
    elif _spust(["docker", "tag", f"{OBRAZ_BACKEND}:latest", f"{OBRAZ_BACKEND}:{OBRAZ_ZALOZNI_TAG}"], koren).returncode:
        print(f"STOP: obraz {OBRAZ_BACKEND}:latest nejde schovat (bezi server z deploy/docker-compose.yml?).")
        print("  Bez nej by nebyla rychla cesta zpet. Nic dalsiho jsem nezmenil (zaloha zustava).")
        return 1
    else:
        zapis_obraz_pro_navrat(koren, puvodni)
    # VM 24. 11. 2026 (navrh 4): vystup zachytit - chybejici obraz jinak vypise syrove
    # "Error response from daemon: No such image"; staci srozumitelny POZOR nize.
    if not starsi and dohled and _spust(["docker", "tag", f"{OBRAZ_DOHLED}:latest", f"{OBRAZ_DOHLED}:{OBRAZ_ZALOZNI_TAG}"],
                         koren, zachytit=True).returncode:
        # dohled je volitelny (treba se --dohled pouziva poprve a obraz jeste neni) => jen upozornit
        print(f"POZOR: obraz {OBRAZ_DOHLED}:latest nejde schovat (dohled jeste nebyl sestaven?). Pokracuji;")
        print("  pri navratu by dohled zustal na nove verzi (backend se vrati normalne).")
        obraz_dohledu = False
    _krok(3, kroky[2])
    for argv in kod:
        if _spust(argv, koren).returncode:
            print(f"STOP: '{' '.join(argv)}' selhal (sit? spatna verze? konflikt?). Server bezi dal se starou verzi.")
            if argv[1] != "fetch":
                _navrat(koren, puvodni, False, prof, obraz_dohledu, zaloha_pred)
            return 1
    _krok(4, kroky[3])
    if _spust(COMPOSE + prof + ["build"], koren).returncode:
        print("STOP: sestaveni selhalo. Server bezi dal se STAROU verzi obrazu, ale kod v repu je uz novy.")
        print("  Malo pameti ('Killed', 'exit code 137')? Sestav na silnem PC: docs/self-host/NAVOD-SESTAVENI-NA-PC.md, zpusob B.")
        _navrat(koren, puvodni, False, prof, obraz_dohledu, zaloha_pred)
        return 1
    _krok(5, kroky[4])
    if _spust(COMPOSE + prof + ["up", "-d"], koren).returncode:
        print("CHYBA: novy obraz se nepodarilo spustit.")
        _navrat(koren, puvodni, True, prof, obraz_dohledu, zaloha_pred)
        return 1
    _nginx_po_up(koren)  # VM kolo 4: stara kopie nginx.conf by po novem backendu mohla vracet 502
    _krok(6, kroky[5])
    migrace = COMPOSE + ["exec", "-T", "glucobite", "alembic", "upgrade", "head"]
    for i in range(pokusu):
        if _spust(migrace, koren).returncode == 0:
            break
        if i + 1 < pokusu:
            time.sleep(pauza_s)  # backend se po up -d chvili rozbiha
    else:
        print("CHYBA: migrace databaze se nepovedla (log: docker compose ... logs glucobite).")
        _navrat(koren, puvodni, True, prof, obraz_dohledu, zaloha_pred)
        return 1
    _krok(7, kroky[6])
    for i in range(pokusu):
        r = _spust(COMPOSE + ["exec", "-T", "glucobite", "python", "-c", VERSE_INFO_PY], koren, zachytit=True)
        if r.returncode == 0:
            print(f"OK: server odpovida (verze rozhrani {r.stdout.strip() or '?'}). Aktualizace hotova.")
            print("  Kontrola serveru (doctor) se pusti sama nize. Stary obraz smaz az za par dni klidneho behu:")
            print(f"  docker image rm {OBRAZ_BACKEND}:{OBRAZ_ZALOZNI_TAG}"
                  + (f" {OBRAZ_DOHLED}:{OBRAZ_ZALOZNI_TAG}" if obraz_dohledu else ""))
            print("  Problem az pozdeji (a stary obraz jeste mas)? Postup zpet je i tady:")
            if zaloha_pred:
                print(f"  Zalohu {zaloha_pred} (+ data) smaz rucne, az stary obraz uz nebudes potrebovat.")
            _navrat(koren, puvodni, True, prof, obraz_dohledu, zaloha_pred)
            _znacka_po_aktualizaci(koren)
            _doctor_po_aktualizaci(koren)
            _nginx_po_aktualizaci(koren)
            return 0
        if i + 1 < pokusu:
            time.sleep(pauza_s)
    print("CHYBA: server po aktualizaci neodpovida na /api/v1/version-info.")
    _navrat(koren, puvodni, True, prof, obraz_dohledu, zaloha_pred)
    return 1


# --------------------------------------------------------------------------- nainstaluj (S1)
# S1 (majitel 25. 11. 2026: "udelejme to ted ... nejslozitejsi cast celeho nasazeni"; S4 "pres S1 ano"):
# cely krok 5 navodu serveru jednim prikazem - .env, vzory compose + nginx, slozky, doctor, sestaveni,
# prava, migrace, kontrola sluzeb a HTTPS, na konci INSTALACNI KOD prvniho spravce (driv rucne grep v logu).
# Kazdy krok se po sobe zkontroluje; jde pustit znovu (co uz je, NEprepisuje - hlavne .env).
NGINX_VZOR = Path("deploy") / "nginx.example.conf"
COMPOSE_VZOR = Path("deploy") / "docker-compose.example.yml"
SLUZBY_PO_STARTU = ("glucobite", "glucobite_db", "nginx")
_KOD_RE = re.compile(r"""setup_kod["']?\s*[:=]\s*["']?([A-Z0-9]{4}(?:-[A-Z0-9]{4}){3})""")


def nginx_conf_pro_domenu(vzor: str, domena: str, soubory_certifikatu: bool) -> str:
    """Totez co ``sed`` z navodu: soubory certifikatu <domena>.crt/.key (Tailscale / vlastni) nebo Let's Encrypt."""
    if soubory_certifikatu:
        vzor = (vzor.replace(f"live/{ZASTUPNA_DOMENA}/fullchain.pem", f"{domena}.crt")
                    .replace(f"live/{ZASTUPNA_DOMENA}/privkey.pem", f"{domena}.key"))
    return vzor.replace(ZASTUPNA_DOMENA, domena)


def posledni_instalacni_kod(log: str) -> str | None:
    """Posledni ``setup_kod`` v logu backendu (po kazdem restartu prazdneho serveru vznikne novy)."""
    kody = _KOD_RE.findall(log or "")
    return kody[-1] if kody else None


def _krok_n(cislo: int, celkem: int, text: str) -> None:
    print(f"\n[{cislo}/{celkem}] {text}")


def _vyzva_zalohuj_env() -> None:
    print("\n" + "!" * 72)
    print("HNED ZAZALOHUJ .env MIMO SERVER - jsou v nem sifrovaci klice, bez nich jsou data po havarii")
    print("  necitelna a nikdo je nevyrobi znovu: navod Zaloha klicu (glucobite.app/navody/zaloha-klicu).")
    print("!" * 72)


def nainstaluj(koren: Path, admin_email: str, domena: str, cert_dir: str | None = None,
               jen_ukaz: bool = False, pokusu: int = 36, pauza_s: float = 5.0) -> int:
    """S1: krok 5 navodu serveru jednim prikazem (Raspberry Pi, mini PC, VPS, obecne Docker)."""
    import time

    domena = _bez_schematu(domena or "")
    if ":" in domena:
        print("STOP: adresa s portem (napr. Synology NAS :8443) - tam postupujte rucne podle navodu NAS. Nic jsem nezmenil.")
        return 2
    if not re.fullmatch(r"[A-Za-z0-9.-]+", domena) or je_zastupna_domena(domena):
        print("STOP: --domena musi byt TVA adresa (napr. glucobite.xxxx.ts.net), ne zastupna ani prazdna.")
        print("  Po novem prihlaseni pres SSH je $ADRESA prazdna - nastav ji znovu (navod, krok 4). Nic jsem nezmenil.")
        return 2
    cert_dir = (cert_dir or "").strip() or None
    soubory = cert_dir is not None
    C = " ".join(COMPOSE)
    kroky = [
        ".env s vlastnimi klici (python3 deploy/glucobite.py install; existujici .env se NIKDY neprepisuje)"
        + (f" + GB_CERT_DIR={cert_dir}" if cert_dir else ""),
        "vlastni kopie vzoru: deploy/docker-compose.yml a deploy/nginx.conf s tvou adresou"
        + (" (certifikat <adresa>.crt/.key)" if soubory else " (certifikat Let's Encrypt)"),
        "slozky data/ a logs/ + kontrola: python3 deploy/glucobite.py doctor",
        f"sestaveni a spusteni: {C} up -d --build (Pi 3 B+ ~20 min, jinde par minut)",
        "prava slozek data/ a logs/ pro backend + restart backendu",
        f"databaze na nejnovejsi verzi: {C} exec -T glucobite alembic upgrade head",
        "kontrola: 3 sluzby bezi, server odpovida, HTTPS pres nginx",
        "instalacni kod prvniho spravce (z logu backendu)",
    ]
    N = len(kroky)
    if jen_ukaz:
        print("Instalace GlucoBite (krok 5 navodu) - JEN UKAZKA, nic se nespousti. Kroky:")
        for i, k in enumerate(kroky, 1):
            print(f"  {i}. {k}")
        return 0
    for soubor in (".env.example", COMPOSE_VZOR.as_posix(), NGINX_VZOR.as_posix()):
        if not (koren / soubor).is_file():
            print(f"STOP: chybi {soubor} - spoustis prikaz z korene stazeneho kodu (cd /opt/glucobite)?")
            return 2
    if shutil.which("docker") is None:
        print("STOP: 'docker' neni k dispozici - nejdriv krok Docker v navodu serveru.")
        return 2
    print(f"Instalace GlucoBite pro adresu {domena} (krok 5 navodu jednim prikazem). Kdykoli to jde pustit znovu.")

    _krok_n(1, N, kroky[0])
    env = koren / ".env"
    novy_env = False
    if env.exists():
        print("  OK .env uz je - nic neprepisuji (sifrovaci klice se po spusteni nesmi zmenit).")
        print("     Pripominka: .env musi byt zazalohovany MIMO server (navod Zaloha klicu,"
              " glucobite.app/navody/zaloha-klicu) - kdyz jeste neni, udelej to ted.")
    else:
        if install(koren, admin_email, domena) != 0:
            print("STOP: .env nevznikl (duvod o radek vys). Nic dalsiho jsem nedelal.")
            return 1
        novy_env = True
        # Web 14. kolo (25. 11. 2026): vyzvu k zaloze HNED po vzniku .env - driv az za kontrolou certifikatu,
        # takze po STOPu (chybi certifikat / jiny GB_CERT_DIR) se nevypsala a pri dalsim behu uz taky ne.
        _vyzva_zalohuj_env()
    if cert_dir:
        hodnoty = nacti_env(env)
        if "GB_CERT_DIR" not in hodnoty:
            with open(env, "a", encoding="utf-8") as f:
                f.write(f"\nGB_CERT_DIR={cert_dir}\n")
            print(f"  OK do .env pridano GB_CERT_DIR={cert_dir}")
        elif hodnoty["GB_CERT_DIR"] != cert_dir:
            print(f"STOP: v .env uz je GB_CERT_DIR={hodnoty['GB_CERT_DIR']}, ne {cert_dir}. Nic jsem nezmenil -")
            print("  oprav jeden z nich (navod: krok HTTPS) a spust znovu.")
            return 2
        else:
            print(f"  OK GB_CERT_DIR={cert_dir} uz v .env je")
        chybi_cert = [f"{domena}.{p}" for p in ("crt", "key") if not (Path(cert_dir) / f"{domena}.{p}").is_file()]
        if chybi_cert:
            print(f"STOP: v {cert_dir} chybi {' a '.join(chybi_cert)} - nginx by bez nich nenabehl. Nejdriv certifikat")
            print("  (navod: krok HTTPS / sudo tailscale cert), pak tentyz prikaz znovu. .env zustava, jak je.")
            return 2
        print(f"  OK certifikat {domena}.crt / .key v {cert_dir}")

    _krok_n(2, N, kroky[1])
    compose = koren / "deploy" / "docker-compose.yml"
    if compose.exists():
        print("  OK deploy/docker-compose.yml uz je (tvoje kopie, nemenim)")
    else:
        shutil.copy2(koren / COMPOSE_VZOR, compose)
        print("  OK deploy/docker-compose.yml zkopirovan ze vzoru")
    nginx = koren / "deploy" / "nginx.conf"
    if nginx.exists():
        print("  OK deploy/nginx.conf uz je (tvoje kopie, nemenim)")
    else:
        text = nginx_conf_pro_domenu((koren / NGINX_VZOR).read_text(encoding="utf-8"), domena, soubory)
        nginx.write_text(text, encoding="utf-8")
        print(f"  OK deploy/nginx.conf ze vzoru s adresou {domena}")
    if ma_zastupnou_domenu(nginx.read_text(encoding="utf-8")):
        print(f"STOP: v deploy/nginx.conf zustala zastupna adresa {ZASTUPNA_DOMENA}. Prepis ji (nebo soubor smaz")
        print("  a spust znovu - vyrobim ho ze vzoru s tvou adresou).")
        return 2

    _krok_n(3, N, kroky[2])
    for slozka in ("data", "logs"):
        (koren / slozka).mkdir(exist_ok=True)
    print("  OK slozky data/ a logs/")
    if doctor(koren) != 0:
        print("STOP: doctor nasel CHYBU (radky CHYBA vys) - oprav ji a spust tenhle prikaz znovu.")
        print("  Nic se zatim nespustilo; co uz je hotove, se znovu jen zkontroluje.")
        return 1

    _krok_n(4, N, kroky[3])
    print("  Spojeni SSH muze mezitim spadnout - pak se prihlas, cd /opt/glucobite a spust tentyz prikaz znovu.")
    if _spust(COMPOSE + ["up", "-d", "--build"], koren).returncode:
        print("STOP: sestaveni / spusteni selhalo (vypis vys). Malo pameti ('Killed', 'exit code 137')? Sestav na")
        print("  silnem PC: navod Aktualizace serveru, sestaveni na PC. Pak tentyz prikaz znovu.")
        return 1

    _krok_n(5, N, kroky[4])
    chown = COMPOSE + ["run", "--rm", "--no-deps", "--user", "root", "--entrypoint", "chown", "glucobite",
                       "-R", "glucobite:glucobite", "/app/data", "/app/logs"]
    if _spust(chown, koren).returncode:
        print("STOP: prava slozek selhala (vypis vys). Spust tentyz prikaz znovu.")
        return 1
    # Kod se bere JEN z logu po tomhle restartu: starsi kody uz neplati (VM 25. 11. 2026, 403).
    od_restartu = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if _spust(COMPOSE + ["restart", "glucobite"], koren).returncode:
        print("STOP: prava slozek / restart backendu selhal (vypis vys). Spust tentyz prikaz znovu.")
        return 1
    print("  OK prava a restart (backend nabiha - na Pi asi minutu)")

    _krok_n(6, N, kroky[5])
    migrace = COMPOSE + ["exec", "-T", "glucobite", "alembic", "upgrade", "head"]
    for i in range(pokusu):
        if _spust(migrace, koren, zachytit=True).returncode == 0:
            break
        if i + 1 < pokusu:
            time.sleep(pauza_s)
    else:
        print(f"STOP: databaze neni pripravena ani po {int(pokusu * pauza_s)} s. Log: {C} logs glucobite")
        return 1
    r = _spust(COMPOSE + ["exec", "-T", "glucobite", "alembic", "current"], koren, zachytit=True)
    if "(head)" not in (r.stdout or ""):
        print("STOP: databaze neni na nejnovejsi verzi (alembic current bez '(head)'). Log: " + C + " logs glucobite")
        return 1
    print("  OK databaze (head)")

    _krok_n(7, N, kroky[6])
    r = _spust(COMPOSE + ["ps", "--services", "--status", "running"], koren, zachytit=True)
    bezi = set((r.stdout or "").split())
    chybi = [s for s in SLUZBY_PO_STARTU if s not in bezi]
    if chybi:
        print(f"STOP: nebezi sluzby: {', '.join(chybi)}. Proc: {C} logs {chybi[0]}")
        if "nginx" in chybi and soubory:
            print(f"  nginx casto kvuli certifikatu: ls {cert_dir} (jmeno musi byt presne {domena}.crt / .key).")
        return 1
    print("  OK bezi glucobite, glucobite_db, nginx")
    for i in range(pokusu):
        r = _spust(COMPOSE + ["exec", "-T", "glucobite", "python", "-c", VERSE_INFO_PY], koren, zachytit=True)
        if r.returncode == 0:
            print(f"  OK server odpovida (verze rozhrani {r.stdout.strip() or '?'})")
            break
        if i + 1 < pokusu:
            time.sleep(pauza_s)
    else:
        print(f"STOP: backend neodpovida na /api/v1/version-info. Log: {C} logs glucobite")
        return 1
    if shutil.which("curl"):
        r = _spust(["curl", "-fsS", "-o", "/dev/null", "--max-time", "15", "--resolve", f"{domena}:443:127.0.0.1",
                    f"https://{domena}/api/v1/version-info"], koren, zachytit=True)
        if r.returncode == 0:
            print("  OK HTTPS pres nginx odpovida (certifikat sedi k adrese)")
        elif r.returncode in (51, 60):
            print("  POZOR: HTTPS bezi, ale certifikatu tenhle server neveri (vlastnorucni / jine jmeno / chybi mezicertifikat).")
            print("    S certifikatem z 'tailscale cert' nebo Let's Encrypt to byt nema; vlastnorucni musi telefon znat.")
        else:
            print("  POZOR: HTTPS pres nginx neodpovida - telefon se nepripoji. Nejcasteji certifikat: navod krok HTTPS;")
            print(f"    pak: {C} restart nginx  a kontrola: python3 deploy/glucobite.py doctor")

    _krok_n(8, N, kroky[7])
    kod = None
    for i in range(max(1, pokusu // 3)):
        r = _spust(COMPOSE + ["logs", "--no-color", "--since", od_restartu, "glucobite"], koren, zachytit=True)
        kod = posledni_instalacni_kod((r.stdout or "") + (r.stderr or ""))
        if kod:
            break
        if i + 1 < max(1, pokusu // 3):
            time.sleep(pauza_s)
    if kod:
        print("\n" + "=" * 72)
        print(f"  INSTALACNI KOD PRVNIHO SPRAVCE:   {kod}")
        print("=" * 72)
        print("  V aplikaci ho zadej pri registraci prvniho uctu do pole 'Kod pozvanky (od spravce serveru)'.")
        print("  Plati, dokud nevznikne spravce; po restartu backendu vznikne novy (pak plati jen novy -")
        print("  tenhle prikaz ho kdykoli vypise znovu). Nikomu ho neposilej a nevkladej ho do chatu s AI.")
    else:
        print("  Instalacni kod neni: spravce uz existuje (kod vznika jen na serveru bez uctu) - pak ho nepotrebujes.")
        print(f"  Jinak za minutu: {C} logs glucobite | grep setup_kod  (plati posledni)")
    if not (nacti_env(env).get("OFF_CONTACT") or "").strip():
        print("\n  TIP: v .env neni OFF_CONTACT (kontakt pro databazi potravin Open Food Facts) - bez nej muze")
        print("  sken caroveho kodu prestat fungovat. Navod: Nastaveni serveru pro spravce, cast 3.")
    print(f"\nHOTOVO: GlucoBite bezi na https://{domena}. Dalsi krok navodu: telefon a prvni ucet.")
    return 0


# --------------------------------------------------------------------------- ssh-jen-klicem (S3)
# S3 (majitel 25. 11. 2026: "S3 s navratem ano"): SSH jen klicem - BEZPECNE:
#  * jen kdyz mas v ~/.ssh/authorized_keys aspon jeden klic (jinak STOP, nic nezmeni);
#  * zapise JEN vlastni maly soubor v /etc/ssh/sshd_config.d/ (hlavni sshd_config NEmeni);
#  * pred pouzitim `sshd -t` (spatne nastaveni => soubor pryc, nic se nestane) a po nem `sshd -T`
#    (opravdu "passwordauthentication no" - jiny soubor to muze prebit => vratit a STOP);
#  * POJISTKA: pred reloadem se nastavi casovac systemd (5 min), ktery zmenu SAM VRATI; zrusi se az
#    po tvem potvrzeni, ze ses v DRUHEM okne prihlasil. Spadne-li spojeni nebo odpovis "n" => navrat.
#    Uz otevrena spojeni SSH reload neprerusi.
SSH_DROPIN = "/etc/ssh/sshd_config.d/05-glucobite-jen-klic.conf"  # 05 = pred 50-cloud-init (prvni hodnota vyhrava)
SSH_DROPIN_OBSAH = ("# GlucoBite: SSH jen klicem (python3 deploy/glucobite.py ssh-jen-klicem)\n"
                    "# Vratit: python3 deploy/glucobite.py ssh-jen-klicem --vratit\n"
                    "PasswordAuthentication no\n"
                    "KbdInteractiveAuthentication no\n")
SSH_NAVRAT_JEDNOTKA = "glucobite-ssh-navrat"
SSH_NAVRAT_S = 300
_KLIC_RE = re.compile(r"^\s*(?:[^#\s][^\s]*\s+)?(ssh-(?:ed25519|rsa|dss)|ecdsa-sha2-\S+|sk-\S+)\s+[A-Za-z0-9+/=]{20,}")


def pocet_klicu(authorized_keys: str) -> int:
    """Kolik platnych radku s verejnym klicem je v authorized_keys (komentare a prazdne radky se nepocitaji)."""
    return sum(1 for r in (authorized_keys or "").splitlines() if _KLIC_RE.match(r))


def _sshd_hodnota(sshd_T: str, klic: str) -> str | None:
    for r in (sshd_T or "").splitlines():
        casti = r.strip().split(None, 1)
        if len(casti) == 2 and casti[0].lower() == klic:
            return casti[1].strip().lower()
    return None


def _sudo(argv: list[str], koren: Path, vstup_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["sudo", *argv], cwd=str(koren), input=vstup_text, capture_output=True, text=True)


def _reload_ssh(koren: Path) -> bool:
    for sluzba in ("ssh", "sshd"):
        if _sudo(["systemctl", "reload", sluzba], koren).returncode == 0:
            return True
    return False


def _ssh_vrat(koren: Path, dropin: str) -> bool:
    _sudo(["systemctl", "stop", f"{SSH_NAVRAT_JEDNOTKA}.timer"], koren)
    _sudo(["rm", "-f", dropin], koren)
    return _reload_ssh(koren)


def ssh_jen_klicem(koren: Path, vratit: bool = False, jen_ukaz: bool = False, vstup=None,
                   domov: Path | None = None, dropin: str = SSH_DROPIN) -> int:
    """S3: SSH jen klicem s automatickym navratem. rc 0 hotovo / nebylo co delat, 2 STOP (nic nezmeneno),
    3 vraceno (nepotvrzeno), 1 chyba."""
    kroky = [
        "kontrola: Linux, sshd, aspon jeden klic v ~/.ssh/authorized_keys, hlavni sshd_config cte sshd_config.d/",
        f"zapis JEN {dropin} (PasswordAuthentication no, KbdInteractiveAuthentication no) + sshd -t",
        f"pojistka: casovac {SSH_NAVRAT_JEDNOTKA} za {SSH_NAVRAT_S // 60} min zmenu sam vrati",
        "reload sluzby ssh (otevrena spojeni zustanou) + sshd -T: hesla opravdu vypnuta",
        "ty: v DRUHEM okne se prihlas klicem; potvrdis 'a' => pojistka se zrusi; jinak navrat",
    ]
    if jen_ukaz:
        print("SSH jen klicem - JEN UKAZKA, nic se nespousti. Kroky:")
        for i, k in enumerate(kroky, 1):
            print(f"  {i}. {k}")
        print(f"Vratit kdykoli: python3 deploy/glucobite.py ssh-jen-klicem --vratit")
        return 0
    if not JE_POSIX or shutil.which("sudo") is None or shutil.which("systemctl") is None:
        print("STOP: spoustej na serveru (Linux se sudo a systemd), ne na PC. Nic jsem nezmenil.")
        return 2
    if vratit:
        ok = _ssh_vrat(koren, dropin)
        print("OK: vraceno - SSH zase prijima i hesla (jak bylo pred zmenou)." if ok else
              "CHYBA: soubor je pryc, ale reload ssh selhal - restartuj server, nebo: sudo systemctl reload ssh")
        return 0 if ok else 1

    print("SSH jen klicem (prihlaseni heslem se vypne). Podle mne bezpecne: nic se nezmeni, dokud neoveris")
    print(f"prihlaseni klicem v druhem okne; jinak se to za {SSH_NAVRAT_S // 60} minut samo vrati.")
    _krok_n(1, 5, kroky[0])
    domov = domov or Path.home()
    ak = domov / ".ssh" / "authorized_keys"
    try:
        klicu = pocet_klicu(ak.read_text(encoding="utf-8", errors="replace")) if ak.is_file() else 0
    except OSError:
        klicu = 0
    if klicu == 0:
        print(f"STOP: v {ak} neni zadny klic - po vypnuti hesel by ses neprihlasil. Nic jsem nezmenil.")
        print("  Nejdriv klic: navod Prikazovy radek a SSH (ssh-copy-id), pak se klicem prihlas a spust znovu.")
        return 2
    print(f"  OK klicu v authorized_keys: {klicu}")
    r = _sudo(["sshd", "-T"], koren)
    if r.returncode != 0:
        print("STOP: 'sudo sshd -T' selhal (neni nainstalovany OpenSSH server, nebo sudo nema pravo). Nic jsem nezmenil.")
        return 2
    if _sshd_hodnota(r.stdout, "passwordauthentication") == "no" and \
            _sshd_hodnota(r.stdout, "kbdinteractiveauthentication") in ("no", None):
        print("OK: SSH uz hesla neprijima (napr. Raspberry Pi Imager s klicem to nastavil sam) - neni co menit.")
        return 0
    hlavni = _sudo(["cat", "/etc/ssh/sshd_config"], koren)
    if hlavni.returncode != 0 or not re.search(r"(?mi)^\s*Include\s+/etc/ssh/sshd_config\.d/\*\.conf", hlavni.stdout or ""):
        print("STOP: /etc/ssh/sshd_config necte slozku sshd_config.d/ (radek Include chybi) - tenhle system")
        print("  pomocnik neumi bezpecne. Nic jsem nezmenil; rucni postup v navodu serveru (SSH jen klicem).")
        return 2

    _krok_n(2, 5, kroky[1])
    if _sudo(["tee", dropin], koren, SSH_DROPIN_OBSAH).returncode != 0:
        print(f"STOP: zapis {dropin} se nepovedl. Nic dalsiho jsem nezmenil.")
        _sudo(["rm", "-f", dropin], koren)
        return 2
    r = _sudo(["sshd", "-t"], koren)
    if r.returncode != 0:
        _sudo(["rm", "-f", dropin], koren)
        print(f"STOP: kontrola nastaveni (sshd -t) neprosla - soubor jsem smazal, nic se nezmenilo. {r.stderr.strip()[:200]}")
        return 2
    print(f"  OK {dropin} zapsan, sshd -t v poradku")

    _krok_n(3, 5, kroky[2])
    _sudo(["systemctl", "stop", f"{SSH_NAVRAT_JEDNOTKA}.timer"], koren)  # zbytek po minulem behu
    r = _sudo(["systemd-run", f"--on-active={SSH_NAVRAT_S}", f"--unit={SSH_NAVRAT_JEDNOTKA}",
               "/bin/sh", "-c", f"rm -f {dropin}; systemctl reload ssh || systemctl reload sshd"], koren)
    if r.returncode != 0:
        _sudo(["rm", "-f", dropin], koren)
        print("STOP: pojistku (casovac systemd-run) se nepovedlo nastavit - bez ni nic nemenim. Soubor smazan.")
        return 2
    print(f"  OK pojistka nastavena: za {SSH_NAVRAT_S // 60} min se zmena sama vrati, pokud ji nepotvrdis")

    _krok_n(4, 5, kroky[3])
    if not _reload_ssh(koren):
        _ssh_vrat(koren, dropin)
        print("STOP: reload ssh selhal - vratil jsem to. Nic se nezmenilo.")
        return 1
    r = _sudo(["sshd", "-T"], koren)
    if _sshd_hodnota(r.stdout, "passwordauthentication") != "no":
        _ssh_vrat(koren, dropin)
        print("STOP: hesla zustala zapnuta - jiny soubor v /etc/ssh/sshd_config.d/ to prebiji (napr. od poskytovatele")
        print("  VPS). Vratil jsem to, nic se nezmenilo. Rucni postup v navodu serveru.")
        return 2
    print("  OK sshd ted hesla neprijima (otevrena spojeni bezi dal)")

    _krok_n(5, 5, kroky[4])
    print("  TED: NECH TOHLE OKNO OTEVRENE. Otevri NOVE okno (PowerShell) a prihlas se stejne jako vzdy (ssh ...).")
    print(f"  Povede se => sem napis a. Nepovede se / nevis => n (vratim hned). Neodpovis-li do {SSH_NAVRAT_S // 60} min")
    print("  nebo spadne-li spojeni, vrati se to samo.")
    try:
        odpoved = (vstup or input)("Prihlaseni klicem v druhem okne se povedlo? (a/n): ")
    except (EOFError, KeyboardInterrupt):
        odpoved = ""
    if odpoved.strip().lower() in ("a", "ano", "y", "yes"):
        _sudo(["systemctl", "stop", f"{SSH_NAVRAT_JEDNOTKA}.timer"], koren)
        print("\nOK HOTOVO: SSH prijima jen klice. Pojistka zrusena.")
        print("  Ztratis-li klic: prihlas se primo (monitor + klavesnice, u VPS konzole poskytovatele) a")
        print("  python3 deploy/glucobite.py ssh-jen-klicem --vratit")
        return 0
    ok = _ssh_vrat(koren, dropin)
    print("\nVRACENO: SSH zase prijima i hesla (jako pred zmenou)." if ok else
          "\nCHYBA pri navratu - pojistka to do par minut vrati sama; pripadne: sudo systemctl reload ssh")
    return 3


def _vypis_po_radcich() -> None:
    """VM 7. 12. 2026 (A-2-3): bez terminalu (soubor, cron, ssh bez -t) Python vypis bufferuje a hlasky
    pomocnika skoncily az ZA vypisem dockeru. Radkove vypisovani => poradi jako v terminalu."""
    for proud in (sys.stdout, sys.stderr):
        try:
            proud.reconfigure(line_buffering=True)
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _vypis_po_radcich()
    ap = argparse.ArgumentParser(prog="glucobite", description="Pomocnik pro vlastni server GlucoBite.")
    ap.add_argument("--koren", type=Path, default=KOREN, help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="prikaz", required=True)
    i = sub.add_parser("install", help="vyrobi .env s vlastnimi nahodnymi klici (nikdy neprepise)")
    i.add_argument("--admin-email", required=True)
    i.add_argument("--domena", required=True)
    i.add_argument("--otisk-apk", default=None,
                   help="otisk SHA-256 podpisoveho certifikatu tve APK => rovnou vyrobi assetlinks.json")
    d = sub.add_parser("doctor", help="zkontroluje instalaci a rekne proc neco chybi")
    d.add_argument("--bez-dockeru", action="store_true", help=argparse.SUPPRESS)
    d.add_argument("--oprav", action="store_true",
                   help="po potvrzeni (a/n) prepise jen radek image: u nginx podle vzoru (se zalohou) a restartuje nginx")
    k = sub.add_parser("dohled-klic", help="zapise klic dohledu z .env do deploy/dohled-secrets/")
    k.add_argument("--prepsat", action="store_true")
    al = sub.add_parser("assetlinks", help="z otisku certifikatu APK vyrobi deploy/nginx/public/assetlinks.json")
    al.add_argument("otisk", nargs="?", default="", help="SHA-256 otisk (AB:CD:... nebo 64 hex znaku)")
    al.add_argument("--prepsat", action="store_true")
    al.add_argument("--id-aplikace", default=None,
                    help="jen kdyz tva APK ma ID vyslovne nastavene jinak (vychozi se odvodi z otisku)")
    rh = sub.add_parser("reset-heslo", help="jednorazovy kod pro obnovu zapomenuteho hesla (server bez e-mailu)")
    rh.add_argument("email")
    rh.add_argument("--platnost-minut", type=int, default=60)
    b = sub.add_parser("backup", help="zaloha databaze + data/ s kontrolou citelnosti (deploy/stehovani/zaloha.sh)")
    b.add_argument("--cil", default=None, help="kam zalohy ukladat (vychozi zalohy/ v koreni repa)")
    b.add_argument("--dny", type=int, default=14, help="kolik dni zaloh nechat (vychozi 14)")
    u = sub.add_parser("update", help="aktualizace serveru: zaloha -> obraz stranou -> kod -> build -> migrace -> kontrola")
    u.add_argument("--verze", default=None,
                   help="znacka (tag) vydani, napr. sestava-1.0.0 (seznam: git tag --sort=-creatordate); "
                        "bez ni git pull --ff-only")
    u.add_argument("--dohled", action="store_true", help="i dohledove centrum (profil dohled)")
    u.add_argument("--jen-ukaz", action="store_true", help="jen vypise kroky, nic nespusti")
    n = sub.add_parser("nainstaluj", help="krok 5 navodu jednim prikazem: .env, vzory, doctor, sestaveni, migrace, "
                                          "kontrola a na konci instalacni kod prvniho spravce")
    n.add_argument("--admin-email", required=True)
    n.add_argument("--domena", required=True, help="tva adresa, napr. glucobite.xxxx.ts.net ($ADRESA z navodu)")
    n.add_argument("--cert-dir", default=None,
                   help="slozka s certifikatem <adresa>.crt/.key (Tailscale / vlastni, napr. /etc/glucobite-certs); "
                        "bez ni Let's Encrypt (/etc/letsencrypt/live/<adresa>/)")
    n.add_argument("--jen-ukaz", action="store_true", help="jen vypise kroky, nic nespusti")
    s3 = sub.add_parser("ssh-jen-klicem", help="vypne prihlaseni do SSH heslem (jen s klicem v authorized_keys, "
                                               "s pojistkou: bez potvrzeni se za 5 min samo vrati)")
    s3.add_argument("--vratit", action="store_true", help="vrati zmenu (SSH zase prijima hesla)")
    s3.add_argument("--jen-ukaz", action="store_true", help="jen vypise kroky, nic nespusti")
    a = ap.parse_args(argv)
    if a.prikaz == "ssh-jen-klicem":
        return ssh_jen_klicem(a.koren, a.vratit, a.jen_ukaz)
    if a.prikaz == "nainstaluj":
        return nainstaluj(a.koren, a.admin_email, a.domena, a.cert_dir, a.jen_ukaz)
    if a.prikaz == "backup":
        return backup(a.koren, a.cil, a.dny)
    if a.prikaz == "update":
        return update(a.koren, a.verze, a.dohled, a.jen_ukaz)
    if a.prikaz == "install":
        return install(a.koren, a.admin_email, a.domena, a.otisk_apk)
    if a.prikaz == "doctor":
        if a.oprav and oprav_nginx(a.koren, bez_dockeru=a.bez_dockeru) == 2:
            return 2
        if a.oprav and oprav_nginx_adresu(a.koren, bez_dockeru=a.bez_dockeru) == 2:
            return 2
        return doctor(a.koren, a.bez_dockeru)
    if a.prikaz == "assetlinks":
        return assetlinks(a.koren, a.otisk, a.prepsat, a.id_aplikace)
    if a.prikaz == "reset-heslo":
        return reset_heslo(a.koren, a.email, a.platnost_minut)
    return dohled_klic(a.koren, a.prepsat)


if __name__ == "__main__":
    sys.exit(main())
