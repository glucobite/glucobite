# 🐳 GlucoBite kdekoli, kde běží Docker — obecný návod (hlavně pro IT)

> 📅 **Stav ke 4. 11. 2026.** Docker, systémy a služby se vyvíjejí — princip zůstává.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> 🧭 **V principu:** GlucoBite je obyčejná sada kontejnerů (Docker Compose). **Kde ji pustíš, je na tobě** — mini PC, Raspberry
> Pi, NAS, pronajatý server, virtuál. Tady je, co potřebuje a jak se k ní dostaneš. Krok za krokem pro konkrétní počítač:
> odkazy v části „🗺️ Konkrétní návody“.
> 💻 Každý příkaz je na **samostatném řádku**.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

Compose stack `deploy/docker-compose.example.yml`: **backend** (FastAPI, build z `docker/Dockerfile`, cíl `production`,
`127.0.0.1:8765`), **PostgreSQL 15** (`postgres:15-alpine`, named volume `postgres_data`, bez publikovaného portu),
**nginx 1.30.7** (minimum kvůli bezpečnostní chybě NGINX2Root) (TLS terminace, publikuje 80/443, certifikáty z `GB_CERT_DIR`), volitelně **dohled** (profil `dohled`,
`127.0.0.1:8876`). Konfigurace jen v `.env` v kořeni repa (`deploy/glucobite.py install` vygeneruje vlastní klíče,
`doctor` zkontroluje). Bind mounty `data/` (soubory uživatelů) a `logs/`. Linux x86_64 nebo arm64 (64bit), Docker Engine
+ Compose v2+. Migrace Alembic při startu. RAM: GlucoBite ~0,55 GB v klidu (měřeno `docker stats` 4. 11. 2026),
zařízení doporučené minimum 2 GB celkem, ⭐ 4 GB. Přístup telefonu (část „🧭“): **A** ⭐ Tailscale (`*.ts.net`,
`tailscale cert`, VPN v telefonu), **B** VPS + doména + Let's Encrypt, **C** doma + veřejná IPv4 + DDNS + port 443 na
routeru + Let's Encrypt, **D** Cloudflare Tunnel (⚠️ TLS končí u Cloudflare), **E** Tailscale Funnel; appka chce
veřejně důvěryhodný certifikát a jednu stálou adresu (identita = origin vč. portu). Zálohy: `pg_dump` + `data/` + offline `.env`; přenos/stěhování `deploy/stehovani/`.
⛔ Nikdy nepublikovat 5432 ani 8765 / 8876 do sítě.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: GlucoBite kdekoli, kde běží Docker (obecný návod)

Jsi můj trpělivý průvodce instalací. Pomáháš mi postavit vlastní server aplikace GlucoBite.
GlucoBite je aplikace ve vývoji, kterou si člověk sestavuje a provozuje sám, na vlastní odpovědnost.
Server běží v Dockeru (backend, databáze PostgreSQL, nginx); telefon se k němu připojuje aplikací GlucoBite.
Postupuji podle tohoto návodu: <ADRESA-TOHOTO-NÁVODU>
Pokud odkaz neumíš otevřít, řekni mi to a já ti celý text návodu vložím sem do chatu.

Pravidla:
1. Nejdřív si návod přečti. Pak mě veď krok po kroku – vždy jen jeden krok a počkej, až napíšu, jak to dopadlo.
2. Mluv jednoduchou češtinou. Odborná slova hned vysvětli. Jsem začátečník.
3. Když potřebuješ vidět, co mám na obrazovce, požádej mě o snímek obrazovky nebo fotku (BIOS, terminál,
   aplikace). Podle fotky mi přesně řekni, kam kliknout nebo co napsat.
4. Nikdy po mně nechtěj hesla, klíče, tokeny, přihlašovací odkazy, instalační kódy ani obsah souboru .env.
   Když je omylem pošlu, upozorni mě, ať je změním, a dál je nepoužívej.
5. Nikdy mi neraď vypnout zabezpečení (firewall, aktualizace, šifrování), otevřít porty na routeru ani pustit
   databázi do internetu, pokud to návod výslovně neříká (výjimka: varianta C níž).
6. Drž se návodu a nic si nevymýšlej. Když si nejsi jistý nebo to návod neříká, zastav se a napiš:
   „Tady si nejsem jistý – zeptejte se (lukas@glucobite.app) nebo se podívejte do oficiální dokumentace.“
7. Příkazy mi dávej po jednom, každý v bloku na zkopírování, a řekni, co mám po spuštění vidět.
8. Hned na začátku se mě zeptej, jak se má telefon k serveru dostat, a jednoduše mi vysvětli varianty
   (podrobně: https://glucobite.app/navody/server/docker, část „Jak se k serveru dostane telefon“):
   A) server doma + Tailscale – v telefonu musí pořád běžet VPN Tailscale, návod nepřidává žádný příchozí port (co už je na routeru nebo stroji zpřístupněné – IPv4 i IPv6 – zkontrolujte);
   B) pronajatý server (VPS) s vlastní doménou a certifikátem Let's Encrypt – bez VPN, server je vidět z internetu;
   C) server doma s veřejnou IP adresou, DDNS a přesměrovaným portem 443 na routeru – bez VPN, nejvíc práce i rizika;
   D) Cloudflare Tunnel – bez veřejné IP i bez VPN, ale firma Cloudflare vidí data nešifrovaně;
   E) Tailscale Funnel – veřejná adresa bez veřejné IP, s omezeními, server je vidět z internetu.
   U každé řekni jednou větou, jestli je v telefonu VPN, jestli je server vidět z internetu a kolik je to práce.
   Když nevím, doporuč A pro server doma a B, když nechci VPN v telefonu. Připomeň mi, že aplikace potřebuje HTTPS
   s platným veřejným certifikátem a jednu stálou adresu – pozdější změna adresy je pro telefon nový server.
   U B až E mi vysvětli, které zabezpečení musím udělat já. Na routeru smí být otevřený nejvýš port 443
   (u C případně i 80 kvůli certifikátu) – nikdy databáze, backend, dohled ani správa routeru nebo NAS.
Začni tím, že se mě zeptáš, na jakém počítači server stavím a ve kterém kroku návodu jsem.
```

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód ani klíče. Než pošleš fotku, podívej se, že na ní nic
takového není.

## ✅ Co je ověřené

| Co | Stav | Kde |
|---|---|---|
| celý stack z veřejného repa na Ubuntu 24.04 x86_64 (`install` → `doctor` → build → migrace → 3 služby `Up` → HTTPS) | 🧪 ověřeno | Zkušebna 4. 11. 2026, [NAVOD-MINIPC-UBUNTU.md](NAVOD-MINIPC-UBUNTU.md) |
| build pro **arm64** a stěhování dat x86 → arm64 | 🧪 ověřeno v emulaci | [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) |
| instalace Tailscale | 🧪 ověřeno | [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) |
| NAS jiný než Synology DS224+, Proxmox, WireGuard, veřejný provoz s vlastní doménou | nevyzkoušeno | postup podle dokumentace |
| paměť GlucoBite v klidu (~0,55 GB, `docker stats`) | 🧪 změřeno 4. 11. 2026 na běžícím serveru | část „🧠 Z čeho vychází paměť“ |
| Synology DS224+ se 2 GB RAM | 🧪 ověřeno 5. 11. 2026: ✅ běží s ⚠️ | GlucoBite (bez dohledu) v klidu ~0,3 GB, NAS pak volných ~0,45 GB; ⭐ obraz sestavit na PC (způsob B), doporučeno 4 GB+ — [NAS návod](NAVOD-SYNOLOGY-NAS.md) |
| Raspberry Pi 3 B+ s 1 GB (Raspberry Pi OS Lite 64bit, SD karta) | 🧪 4. 11. 2026: ⚠️ běží, bez rezervy | sestavení přímo na Pi 22 min bez pádu; v klidu celý systém ~0,54 GB z 0,9 GB — [NAVOD-RASPBERRY-TAILSCALE.md](NAVOD-RASPBERRY-TAILSCALE.md), „🧪 Zkouška na Pi 3 B+“ |
| čistý Linux (Ubuntu Server / Raspberry Pi OS Lite) se 2 GB | nevyzkoušeno | |
| Tailscale až k telefonu (varianta A) na Raspberry Pi 3 B+ | 🧪 ověřeno 24. 11. 2026 | [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) |
| varianty přístupu C, D, E podle tohoto návodu | krok za krokem nevyzkoušeno | část „🧭“ |

## 🧠 Jak to funguje (30 s)

```text
 📱 telefon (GlucoBite)
        │  HTTPS (443)  – přes Tailscale / WireGuard / internet
        ▼
 ┌──────────────────────── tvůj počítač s Dockerem ────────────────────────┐
 │  nginx  (80/443, certifikát)                                            │
 │     │                                                                   │
 │     ▼                                                                   │
 │  glucobite – backend (jen 127.0.0.1:8765) ──► glucobite_db – PostgreSQL │
 │     │                                          (jen uvnitř Dockeru)     │
 │     ▼                                                                   │
 │  složky data/ a logs/, soubor .env (klíče)                              │
 └─────────────────────────────────────────────────────────────────────────┘
        │  odchozí internet: Dexcom / LibreLinkUp / Garmin, e-maily
        ▼
```

## 📦 Co v balíku je (služby)

| Služba | Obraz | Port | Data |
|---|---|---|---|
| `glucobite` — backend (FastAPI, Python) | staví se z kódu (`docker/Dockerfile`, `--build`) — na arm64 se postaví pro arm64 | `127.0.0.1:8765` (jen pro nginx) | `data/` (fotky, dokumenty), `logs/` |
| `glucobite_db` — databáze | `postgres:15-alpine` | ⛔ žádný | svazek `postgres_data` |
| `nginx` — brána s HTTPS | `nginx:1.30.7-alpine` (připnutý digestem) | **80, 443** | certifikáty z `GB_CERT_DIR` (jen čtení) |
| `dohled` — dohledové centrum (volitelné) | staví se z `admin-dashboard/` | `127.0.0.1:8876` | ⛔ nikdy do internetu |

Vše se nastavuje v jednom souboru **`.env`** v kořeni repa (hesla, šifrovací klíče, adresa serveru). Pomocník
`python3 deploy/glucobite.py install` ho vyrobí s **vlastními** náhodnými klíči, `python3 deploy/glucobite.py doctor`
zkontroluje celou instalaci. Podrobně: [`deploy/README.md`](../../deploy/README.md).

### 📣 Kontrola nové verze (server se připojuje na GitHub)

Od verze serveru **1.55.0** se server **nejvýš 1× za 24 hodin** připojí na GitHub (`api.github.com`) a přečte
**veřejný seznam vydání** GlucoBite. Je to jen čtení: neposílá se nic o tvé instalaci (žádná verze, jméno stroje,
adresa ani počet uživatelů), jen obecný popisek `GlucoBite-update-check`. Když vyjde nová verze, uvidíš to:

- v dohledovém centru na stránce **Systém › Verze součástí** („vyšla verze X“),
- v aplikaci jako nenápadný proužek dole („Vyšla nová verze serveru GlucoBite X“, od APK **1.45.0**). Jde zavřít;
  pro tu verzi se už neukáže. Appka se to dozví jen od tvého serveru, sama na GitHub nechodí.

Když GitHub neodpoví nebo veřejné repo ještě neexistuje, dohled napíše „nelze ověřit“. To není porucha.

**Vypnutí** (pak se server na GitHub vůbec nepřipojuje): do `.env` v kořeni repa přidej řádek

```text
UPDATE_CHECK_ENABLED=false
```

a restartuj backend (`docker compose -f deploy/docker-compose.yml --env-file .env up -d`). Volitelně
`UPDATE_CHECK_REPO=vlastnik/repo`, když sleduješ vlastní kopii repa (jen tvar `vlastnik/repo`).

## 📋 Minimální požadavky (zkopíruj klidně do AI)

```text
GlucoBite server – požadavky (stav 4. 11. 2026)
Software: Docker v podobě Docker Compose stacku (backend FastAPI + PostgreSQL 15 + nginx), zdrojový kód z veřejného repa.
Systém: libovolný 64bitový Linux s Docker Engine + Docker Compose v2 nebo novější
  (ověřeno Ubuntu Server 24.04 LTS; dále Debian 12/13, Raspberry Pi OS Lite 64-bit, NAS s Dockerem).
Architektura: x86_64 (amd64) nebo arm64 (aarch64). Ne 32bit (armv7).
CPU: minimum 2 jádra, doporučeno 4.
RAM: GlucoBite sám ~0,6 GB v klidu (měřeno 4. 11. 2026: backend ~275 MiB, PostgreSQL ~204 MiB, nginx ~20 MiB,
  volitelný dohled ~47 MiB). Celé zařízení včetně systému: doporučené minimum 2 GB (1 GB na Raspberry Pi 3 B+
  🧪 běží — levný start, bez rezervy; při rozšíření nebo víc uživatelích na hraně), doporučeno 4 GB
  (sestavení obrazu, špičky, systém, aktualizace), 8 GB jen když na něm běží i jiné aplikace.
Disk: SSD/NVMe, minimum 40 GB, doporučeno 80–128 GB (GlucoBite zabere ~10–15 GB). Ne SD karta, HDD jen výjimečně.
Síť: běh 24/7, stálý odchozí internet (Dexcom, LibreLinkUp, Garmin, e-maily; 1× denně čtení veřejného seznamu vydání
  na GitHubu kvůli upozornění na novou verzi, vypnutí UPDATE_CHECK_ENABLED=false).
Příchozí: HTTPS 443 (a 80) pro nginx. Varianty přístupu telefonu: A) doma + Tailscale (doporučeno, VPN v telefonu),
  B) VPS s vlastní doménou + Let's Encrypt, C) doma + veřejná IP + DDNS + port 443 na routeru + Let's Encrypt,
  D) Cloudflare Tunnel, E) Tailscale Funnel. B–E = server je vidět z internetu.
Aplikace vyžaduje: HTTPS s veřejně důvěryhodným certifikátem (ne http, ne self-signed) a jednu stálou adresu
  (adresa včetně portu = identita serveru; změna později = telefon ji bere jako nový server).
Trvalá data: svazek databáze, složky data/ a logs/, soubor .env (šifrovací klíče – zálohovat offline, nikdy neměnit).
Nesmí: uspávat se, publikovat databázi (5432) nebo backend (8765) do sítě.
Po výpadku proudu: počítač i Docker se musí spustit samy (kontejnery mají restart: unless-stopped).
Plánované vypnutí: rovnou sudo poweroff (Docker kontejnery ukončí sám a po startu je spustí); ne docker compose stop
  (ručně zastavené kontejnery s unless-stopped se po startu nespustí), nikdy down -v.
```

### 🧠 Z čeho vychází paměť (RAM)

Změřeno 4. 11. 2026 na běžícím domácím serveru (`docker stats`, klidový provoz, počítaly se **jen** kontejnery
GlucoBite — jiné aplikace na tom serveru se nezapočítaly):

| Kontejner | Paměť v klidu | Pozn. |
|---|---|---|
| backend | ~275 MiB | strop na měřeném serveru 2 GiB |
| PostgreSQL | ~204 MiB | strop na měřeném serveru 256 MiB |
| nginx | ~20 MiB | |
| dohled (volitelný) | ~47 MiB | |
| **GlucoBite celkem** | **≈ 0,55 GB** | ⇒ v požadavcích zaokrouhleno na ~0,6 GB |

| Co ještě | Velikost |
|---|---|
| obraz backendu | ~946 MB (disk) |
| obraz dohledu | ~236 MB (disk) |
| složka aplikace vč. záloh | ~3 GB (disk) |
| špičky: sestavení obrazu (`pip install`), zpráva pro lékaře | 🧪 Raspberry Pi 3 B+ (4. 11. 2026): sestavení ~0,47 GB obsazeno celkem (systém + Docker), zpráva pro lékaře ~0,55 GB celkem (10 s vzorky) |

🧪 **Raspberry Pi 3 B+ s 1 GB (4. 11. 2026):** GlucoBite běží a sestaví se i přímo na něm, celý systém v klidu ~0,54 GB
z 0,9 GB (volné ~0,36 GB, swap v RAM přes zram) ⇒ **1 GB technicky stačí, ale bez rezervy** (aktualizace systému, další
programy, růst dat) — levný start, bez rezervy (při rozšíření aplikace nebo víc uživatelích na hraně).
➡️ **Minimum 2 GB celkem** u čistého Linuxu bez grafiky (systém + GlucoBite) je doporučené minimum odvozené z měření výš. **NAS ⭐ doporučeno 4 GB+** — Synology DS224+ se 2 GB GlucoBite utáhne jen s ⚠️ (bez rezervy, obraz sestavený na PC; změřeno 5. 11. 2026).
**4 GB** = pohodlí a rezerva na sestavení a aktualizace. **8 GB** jen když na stejném stroji běží i jiné věci.

## 🗺️ Konkrétní návody

| Kde | Návod | Stav |
|---|---|---|
| 🖥️ mini PC doma (Intel N100 / NUC) s Ubuntu Serverem | [NAVOD-MINIPC-UBUNTU.md](NAVOD-MINIPC-UBUNTU.md) | ⭐ nejpodrobnější, 🧪 kroky 4–8 |
| 🍓 Raspberry Pi 4 / 5 | [NAVOD-RASPBERRY-TAILSCALE.md](NAVOD-RASPBERRY-TAILSCALE.md) | 🧪 ověřeno na Raspberry Pi 3 B+ (instalace, Tailscale, telefon, obnova); Pi 4 / 5 nevyzkoušeno |
| 🗄️ Synology NAS | [NAVOD-SYNOLOGY-NAS.md](NAVOD-SYNOLOGY-NAS.md) | 🧪 ověřeno na testovacím DS224+ (Docker část; Tailscale a telefon na NAS nevyzkoušeno) |
| ☁️ pronajatý server (VPS) s vlastní doménou | [NAVOD-VPS.md](NAVOD-VPS.md) | u skutečného poskytovatele nevyzkoušeno |
| 🔒 Tailscale (společné pro všechny domácí varianty) | [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) | 🧪 instalace |
| 🚚 přestěhování na jiný počítač | [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) | 🧪 |
| 🔄 aktualizace serveru, sestavení na silném PC (pro slabý server) | [NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md) | 🧪 |

Jiné prostředí (Proxmox, virtuál ve VMware / Hyper-V, starý notebook, jiný NAS s Dockerem): postupuj podle
[mini PC návodu](NAVOD-MINIPC-UBUNTU.md) od kroku 4 (Ubuntu Server ve virtuálu) nebo podle bloků níž.

## 🔢 Postup v kostce (pro kohokoli s Dockerem)

1. **Docker** Engine + Compose v2+ z oficiálního zdroje (`docs.docker.com/engine/install/`), ověř:
```bash
docker compose version
```
2. **Kód** do `/opt/glucobite` (nebo jinam, cesty jsou relativní):
```bash
git clone https://github.com/glucobite/glucobite.git /opt/glucobite
```
```bash
cd /opt/glucobite
```
3. **Přístup** vyber teď (část „🧭 Jak se k serveru dostane telefon“, varianty A–E) — podle něj máš adresu, třeba `glucobite.xxxx.ts.net`
   nebo `glucobite.example.org`, a certifikát:
```bash
ADRESA=glucobite.xxxx.ts.net
```
4. **`.env`** pomocníkem (vlastní klíče; existující `.env` ⛔ nikdy nepřepíše). Místo `ty@example.org` svůj e-mail:
```bash
python3 deploy/glucobite.py install --admin-email ty@example.org --domena $ADRESA
```
   ⭐ **Hned zazálohuj `.env` mimo server** (správce hesel + offline). ⛔ Šifrovací klíče už nikdy neměň.
5. **Vzory** zkopíruj a do `deploy/nginx.conf` doplň adresu a cesty k certifikátu (`deploy/README.md` kroky 2–3;
   hotový příkaz `sed` je v [mini PC návodu](NAVOD-MINIPC-UBUNTU.md), krok 7). Složku s certifikáty dej do `.env` jako
   `GB_CERT_DIR=…` (uvnitř kontejneru je vždy `/etc/letsencrypt`).
6. **Kontrola a spuštění:**
```bash
mkdir -p data logs
```
```bash
python3 deploy/glucobite.py doctor
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d --build
```
7. **Ověření:** `… ps` (3 služby `Up`, DB `healthy`), `https://<adresa>/api/v1/version-info` vrátí JSON, instalační kód
   prvního správce v `… logs glucobite | grep setup_token`, registrace v appce (`deploy/README.md` kroky 6–9).
8. **Zálohy** hned první den (část „💾 Zálohy“).

## 🧭 Jak se k serveru dostane telefon (možnosti)

> 📅 Doplněno 4. 11. 2026. GlucoBite jde zprovoznit **několika způsoby** — tady je přehled pro IT a pokročilé, níž
> i lidská verze. Stejné varianty A–E zná i pomocník AI nahoře. ⭐ Kdo neví: **doma = A**, **bez VPN v telefonu = B**.

### 🙂 Lidsky (pro začátečníky)

| | Varianta | V telefonu VPN? | Vidí server celý internet? | Práce |
|---|---|---|---|---|
| ⭐ **A** | **server doma + Tailscale** — telefon a server jsou spolu v soukromé síti přes internet | ✅ ano, appka Tailscale musí běžet pořád | ⭐ postup nepřidává žádný příchozí port – dřívější zpřístupnění (přesměrování portů, IPv4 i IPv6) zkontrolujte | 🙂 nejméně |
| **B** | **pronajatý server (VPS) s vlastní doménou** — server v datacentru, adresa `https://glucobite.example.org` | ⛔ ne | ⚠️ ano ⇒ musíš ho udržovat | 🤓 střední |
| **C** | **server doma s veřejnou IP adresou, DDNS a otevřeným portem na routeru** — jako B, ale krabička je doma | ⛔ ne | ⚠️ ano, a vede to až do domácí sítě | 🤓🤓 nejvíc (router, DDNS, certifikát) |
| **D** | **Cloudflare Tunnel** — doma, bez veřejné IP i bez VPN; provoz jde přes firmu Cloudflare | ⛔ ne | ⚠️ ano (přes Cloudflare) | 🤓 střední |
| **E** | **Tailscale Funnel** — veřejná adresa od Tailscale bez veřejné IP | ⛔ ne | ⚠️ ano | 🤓 střední, nevyzkoušeno |

💡 Varianta **C** (vlastní server doma, veřejná IP, DDNS, otevřený jen port pro HTTPS) funguje,
ale je to nejvíc nastavování a hlídání — **pro začátečníky ji nedoporučujeme**.

### 📏 Co aplikace potřebuje (platí pro všechny varianty)

| Požadavek | Proč | Zdroj v kódu |
|---|---|---|
| 🔒 **HTTPS s veřejně důvěryhodným certifikátem** | appka v telefonu věří jen certifikátům, které zná Android, a nešifrované spojení má zakázané ⇒ ⛔ `http://`, ⛔ vlastní (self-signed) certifikát, ⛔ vlastní certifikační autorita nainstalovaná v telefonu. ✅ Funguje Let's Encrypt (certbot, `tailscale cert`) i certifikát Cloudflare | `mobile/android/app/src/main/res/xml/network_security_config.xml:9-13` |
| 📍 **jedna stálá adresa** | appka bere server podle adresy **včetně portu** (`https://glucobite.example.org` a `https://glucobite.example.org:8443` jsou pro ni dva servery). Přihlášení na jinou adresu = jiný server ⇒ telefon smaže **místní** data předchozího účtu (data na serveru zůstanou). Adresu jde měnit jen po odhlášení a jen když v telefonu nic nečeká na odeslání | `mobile/lib/core/config/server_config.dart:107`, `mobile/lib/data/repositories/auth_repository_impl.dart:339-354`, `mobile/lib/presentation/pages/auth/server_pole_logika.dart:65-67` |

⛔ **Dvě adresy (jedna doma, druhá venku) appka nepodporuje** a nebude:
1. identita účtu = adresa serveru ⇒ přepnutí na druhou adresu by appka brala jako jiný server (úklid místních dat),
2. alarmy a stahování dat na pozadí potřebují **jednu** spolehlivou cestu — přepínání podle Wi-Fi by je zpožďovalo nebo rozbíjelo,
3. pro domácí adresu (`192.168.x.x`) nedostaneš veřejně důvěryhodný certifikát.

✅ **Tailscale (A) to řeší jednou adresou:** `https://glucobite.xxxx.ts.net` funguje doma i venku; doma jde provoz
přímo po domácí síti, venku přes internet. U B a C je adresa taky jen jedna (u C doma potřebuje router „NAT loopback“, viz níž).

### 🤓 Srovnání pro IT

| | Adresa v appce | VPN v telefonu | Certifikát | Vystavení do internetu | Cena navíc | Náročnost | Soukromí |
|---|---|---|---|---|---|---|---|
| ⭐ **A** Tailscale | `https://glucobite.xxxx.ts.net` (MagicDNS) | ✅ trvale (Android *Trvalá síť VPN*), i u každého člena rodiny | `tailscale cert` (Let's Encrypt, platný, 90 dní) | ⭐ žádné, jen zařízení v tailnetu; na routeru nic | 0 Kč (plán Personal; podmínky se můžou změnit) | 🙂 nízká | ⭐ data doma; spojení šifrované mezi zařízeními, Tailscale zná jen metadata (která zařízení) |
| **B** VPS + doména | `https://glucobite.example.org` | ⛔ ne | Let's Encrypt (certbot, HTTP-01) | ⚠️ veřejná IP, 80/443 | VPS ~140–600 Kč/měs. + doména přibližně 200–400 Kč/rok | 🤓 střední | data u poskytovatele (⭐ EU, smlouva o zpracování) |
| **C** doma + veřejná IP + DDNS + port | `https://glucobite.example.org` nebo jméno od DDNS služby (např. Synology DDNS, jiná DDNS) | ⛔ ne | Let's Encrypt (HTTP-01 přes port 80, nebo DNS-01) | ⚠️ veřejná IP domova, port 443 (+80) přesměrovaný na server | 0 Kč, pokud máš veřejnou IPv4 (někteří poskytovatelé za příplatek) | 🤓🤓 vysoká | data doma, ale domácí síť má otevřený vstup |
| **D** Cloudflare Tunnel | `https://glucobite.example.org` (doména spravovaná u Cloudflare) | ⛔ ne | Cloudflare (na jejich hraně) | ⚠️ veřejná adresa přes Cloudflare; na routeru nic, `cloudflared` jen odchozí | free plán + doména | 🤓 střední | ⚠️ **TLS končí u Cloudflare** ⇒ Cloudflare vidí zdravotní data **nešifrovaně** (US firma ⇒ otázka GDPR čl. 9) |
| **E** Tailscale Funnel | `https://glucobite.xxxx.ts.net` (veřejně) | ⛔ ne | Tailscale (Let's Encrypt) | ⚠️ veřejná adresa přes relé Tailscale | 0 Kč | 🤓 střední | podle dokumentace Tailscale relé obsah nedešifruje; s GlucoBite nevyzkoušeno |

Poznámky k variantám:

- **A:** ⌚ hodinky Garmin posílají data přes aplikaci **Garmin Connect** v telefonu — souběh se zapnutým Tailscale
  v telefonu nebyl vyzkoušen. Přes VPN jde **jen provoz do tailnetu**, ostatní internet v telefonu jde normálně (pokud nezapneš
  *exit node*). 🩺 Odkaz pro lékaře neotevře nikdo mimo tailnet ⇒ PDF. Návod: [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md).
- **B:** návod [NAVOD-VPS.md](NAVOD-VPS.md). ⭐ Jediná varianta, kde výpadek internetu nebo proudu doma server nevypne.
- **C:**
  - Potřebuješ **veřejnou IPv4**. Kontrola **CGNAT**: porovnej adresu „WAN / Internet“ v routeru s tím, co ukáže
    libovolná stránka „jaká je moje IP“. Liší se, nebo začíná `100.64.`–`100.127.` ⇒ jsi za CGNAT a C nepůjde
    (požádej poskytovatele o veřejnou IP, nebo vol A / D).
  - **DDNS** hlídá, aby jméno ukazovalo na tvoji (měnící se) IP. Vlastní doména: záznam **CNAME** na DDNS jméno.
  - Na routeru přesměruj **jen TCP 443** (a 80, pokud certifikát obnovuješ přes HTTP-01) na server. ⛔ Nic jiného.
  - Server musí mít v routeru **rezervovanou stálou místní adresu** (DHCP rezervace) — jinak po restartu dostane jinou
    a přesměrování portu povede do prázdna. Postup + připravený dotaz pro AI asistenta: údržba serveru (na webu), UD-K10.
  - Doma na Wi-Fi musí router umět **NAT loopback / hairpin** (veřejná adresa z domácí sítě) — jinak appka doma
    nefunguje. Řešení: router s loopbackem, nebo domácí DNS, které jméno přeloží na místní IP (certifikát platí dál).
  - Port musí být stejný navždy (adresa = identita). ⭐ Ideálně 443; jiný port (např. 8443) jde, ale pak už napořád.
- **D:**
  - ⚠️ Zdravotní data jdou nešifrovaně přes servery Cloudflare. Pro sebe na vlastní rozhodnutí; pro data dalších lidí
    ⛔ bez právníka ne.
  - ⚠️ nginx GlucoBite vidí všechny požadavky z jedné adresy (`cloudflared`) ⇒ **limit pokusů o přihlášení sdílí
    všichni** (5 / min, `backend/middleware/rate_limit.py:169-178`). Je potřeba nastavit `real_ip` z hlavičky
    Cloudflare (nevyzkoušeno).
- **E:** Funnel má podle Tailscale omezené porty (443, 8443, 10000) a šířku pásma; je to veřejné vystavení se vším,
  co k tomu patří (část níž). Stejná poznámka o limitu přihlášení jako u D. Jméno `*.ts.net` je veřejně v logu
  Certificate Transparency (platí i pro A).
- **Další možnosti:** **WireGuard** (vlastní VPN, např. na routeru; 🤓 IT, potřebuje veřejnou IP nebo UDP port,
  certifikát pro vnitřní jméno řešíš sám; nevyzkoušeno) a **jen domácí síť** (⛔ jen na zkoušku — mimo domov nefunguje
  a certifikát pro domácí adresu je komplikovaný).

💡 **Reverse proxy, kterou už máš** (Traefik, Caddy, Nginx Proxy Manager, Synology): jde to — nech nginx GlucoBite
uvnitř a proxy posílej na jeho 443, nebo nginx vynech a směruj na `127.0.0.1:8765` s hlavičkami jako v
`deploy/nginx.example.conf` (bezpečnostní hlavičky, limity velikosti těla, `X-Real-IP`). S GlucoBite nevyzkoušeno; ⭐ doporučený je
přiložený nginx.

### 🛡️ Zabezpečení u veřejných variant (B, C, D, E)

**Co dělá GlucoBite sám** (vzor `deploy/` z veřejného repa):

| Vrstva | Co dělá | Kde |
|---|---|---|
| jen HTTPS | port 80 jen přesměruje na HTTPS; TLS 1.2 / 1.3; HSTS | `deploy/nginx.example.conf:56-60`, `:70`; `deploy/nginx/security_headers.conf:1` |
| nic navíc ven | mimo `/api/`, `/report/` a stránku resetu hesla vrací nginx 404; interní cesty jen z localhostu; verze nginx se neukazuje | `deploy/nginx.example.conf:73-76`, `:127-132`, `:28` |
| účty a tokeny | každý požadavek na data musí mít platný token; hesla bcrypt; přístupový token platí 60 min, obnovovací 30 dní | `backend/routers/auth.py:66-86`, `backend/utils/security.py:13`, `backend/config.py:116-117` |
| registrace zavřená | veřejná registrace je z výroby **vypnutá**; zvací (studijní) režim jen s kódem od správce; první správce jen s jednorázovým instalačním kódem z logu | `backend/config.py:338`, `:346-356`; `backend/services/setup_token_service.py:1-16` |
| limit pokusů | přihlášení 5 / min, registrace 5 / min, obnova hesla 3 / min na IP adresu; IP bere jen z hlavičky, kterou nastavuje nginx (nejde podvrhnout) | `backend/middleware/rate_limit.py:154-206`; `deploy/nginx.example.conf:88-91` |
| oddělené účty | data se čtou podle přihlášeného účtu; správcovské funkce jen pro správce | `backend/routers/auth.py:66`, `:133` |
| databáze a dohled schované | databáze nemá žádný port ven, backend a dohledové centrum jen na `127.0.0.1` | `deploy/docker-compose.example.yml:41-56`, `:27-28`, `:115-116` |
| velikost požadavků | tělo požadavku max. 12 MB | `deploy/nginx.example.conf:25` |

**Co musíš udělat ty** (provozovatel):

| ✅ Udělej | Pozn. |
|---|---|
| ven pouštěj **jen 443** (a 80 pro certifikát / přesměrování) | ⛔ nikdy 5432 (databáze), 8765 (backend), 8876 (dohled) |
| založ správce **dřív**, než server pustíš do internetu | první účet na serveru je správce — ať je to tvůj (instalační kód, `deploy/README.md` kroky 8–9) |
| aktualizuj: systém (automatické bezpečnostní aktualizace), Docker, GlucoBite, **firmware routeru / NAS** | server běží roky. ⚠️ Debian 13 / Raspberry Pi OS je po instalaci **nemá zapnuté** (`dpkg-reconfigure` má předvybrané `<No>` ⇒ šipkou na `<Yes>`); Docker a Tailscale přijdou jen s ruční `apt full-upgrade` — údržba serveru (na webu) |
| silná hesla (správce GlucoBite, router, NAS, účet u poskytovatele / Cloudflare) + dvoufázové ověření, kde jde | |
| správa routeru a NAS (u Synology DSM porty 5000/5001) ⛔ **nikdy do internetu**; vypni **UPnP** a automatické otevírání portů | u C nejčastější chyba |
| SSH jen klíčem, ideálně jen přes VPN nebo ze své IP | soubor `/etc/ssh/sshd_config.d/01-glucobite.conf` (⚠️ ne `50-`: na Ubuntu vyhraje `50-cloud-init.conf` a heslo zůstane zapnuté), kontrola `sudo sshd -T`, druhé okno SSH otevřené — UD-K6 v údržbě serveru (na webu stránka „Údržba serveru“) |
| firewall na routeru / u poskytovatele | 🪤 Docker obchází `ufw` |
| zálohy (část „💾 Zálohy“) a občas zkouška obnovy | |
| volitelně **fail2ban** nebo **CrowdSec** nad logem nginx | s GlucoBite nevyzkoušeno |

## 💾 Zálohy (bez nich to nedělej)

| Co | Jak | Jak často |
|---|---|---|
| 🔑 `.env` (šifrovací klíče) | offline kopie (správce hesel + papír / flashka v šuplíku) | jednou, ⛔ klíče se nemění |
| 🗄️ databáze | `docker compose … exec -T glucobite_db pg_dump -U glucobite -Fc glucobite > zaloha.dump` | ⭐ denně automaticky |
| 📁 `data/` | kopie složky (fotky, dokumenty) | denně / týdně |
| 📦 všechno najednou, zašifrované | `bash deploy/stehovani/zabal.sh` — [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) | měsíčně a před velkou změnou |

⭐ **Záloha na stejném disku není záloha.** Kopie patří jinam (PC, externí disk, jiný NAS, šifrovaně do cloudu).
Hotové příkazy pro `cron`: [mini PC návod](NAVOD-MINIPC-UBUNTU.md), krok 8. Jednou za čas zkus zálohu **obnovit**
(`pg_restore -l` je minimum, ⭐ nejlíp stěhovacím nástrojem na zkušební počítač).

## ⛔ Co nedělat

| ⛔ Nedělej | Proč |
|---|---|
| publikovat port databáze `5432` (ani „jen na chvíli“) | databáze se zdravotními daty by byla vidět ze sítě |
| publikovat backend `8765` nebo dohled `8876` jinak než na `127.0.0.1` | obchází se nginx (TLS, hlavičky, limity) |
| běžet bez záloh / zálohy jen na stejném disku | jeden vadný disk = konec dat |
| měnit nebo „pro jistotu“ přegenerovat šifrovací klíče v `.env` | zašifrovaná data (Dexcom, Libre, dokumenty) už nepůjdou přečíst |
| server na **Windows**, který se uspává / restartuje po aktualizacích, nebo Docker Desktop, který startuje až po přihlášení | appka a pollery v noci nefungují — ⭐ na nonstop provoz Linux ([srovnání v mini PC návodu](NAVOD-MINIPC-UBUNTU.md), krok 0) |
| databáze na SD kartě | opotřebení karty, ztráta dat |
| 32bitový systém (`armv7l`) | nepojede |
| `docker compose down -v` | `-v` **smaže** svazek s databází |
| pustit server do internetu bez založeného správce | první registrace by mohla patřit komukoli (`deploy/README.md` kroky 8–9) |
| vypnout automatické bezpečnostní aktualizace systému | server běží roky, záplaty jsou nutné |

## 🆘 Když uvidíš…

| Když uvidíš… | Co s tím |
|---|---|
| `exec format error` | obraz je pro jinou architekturu ⇒ stav s `--build` přímo na tom počítači, nebo ho na PC sestav pro správnou architekturu ([NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md)) |
| `DB_PASSWORD chybi v .env` | spouštíš bez `--env-file .env` nebo z jiné složky — vždy z kořene repa |
| nginx se restartuje, `cannot load certificate` | špatná cesta / jméno certifikátu ⇒ `GB_CERT_DIR` a `deploy/nginx.conf` |
| `doctor` hlásí chybu | přečti řádek, opravuje se přesně to, co píše; ⭐ s AI pomocníkem nahoře |
| backend `Up`, ale appka nic | přístup (Tailscale v telefonu, DNS, firewall) — viz část „🧭“ |
| po restartu serveru se nepřipojíš přes SSH | server mohl dostat od routeru jinou místní adresu ⇒ ⭐ s Tailscale se připojuj jménem `glucobite.xxxx.ts.net` (nemění se); bez Tailscale (varianta C) rezervace adresy v routeru — údržba serveru (na webu), UD-K10 |

<sub>📖 Zdroj: `deploy/docker-compose.example.yml`, `deploy/README.md`, ověření ve Zkušebně z návodů výše (4. 11. 2026).</sub>
