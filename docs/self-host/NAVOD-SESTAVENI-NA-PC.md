# 🏗️ Aktualizace serveru GlucoBite a sestavení na silném PC (pro slabý server) — návod krok za krokem

> 📅 **Stav ke 4. 11. 2026.** Docker a systémy se vyvíjejí — princip zůstává.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté (i během aktualizace).
> 🧭 **O čem to je:** jak **aktualizovat** svůj server GlucoBite na novou verzi — ⭐ **způsob A** přímo na serveru
> (standard) a **způsob B** pro slabý server (NAS, Raspberry Pi, malý VPS): GlucoBite si **sestavíš sám na svém
> silnějším PC** ze stejného zdrojového kódu a hotový obraz přeneseš na **svůj** server. Plus krátce: co s aplikací
> v telefonu a s hodinkami.
> ⛔ Projekt **nezveřejňuje** žádné hotové obrazy ani registr — obraz si vždy sestavíš **sám** ze zdrojového kódu.
> 🧪 Ověřeno ve Zkušebně (izolovaný „server“ v Dockeru, vymyšlená data) — tabulka „✅ Co je ověřené“.
> 💻 Každý příkaz je na **samostatném řádku** — kopíruj a spouštěj po jednom.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

`deploy/docker-compose.example.yml` nemá u služeb s `build:` klíč `image:` a má `name: glucobite` ⇒ Compose obraz
pojmenuje **`glucobite-glucobite`** (backend) a **`glucobite-dohled`** (dohled, profil `dohled`), tag `latest`
(`docker compose … config --images`). **A — na serveru:** záloha → `docker tag glucobite-glucobite:latest
glucobite-glucobite:pred-aktualizaci` → `git fetch` + `git checkout <verze>` (nebo `git pull`) → `… build` → `… up -d`.
**B — na PC:** stejný commit jako na serveru, `docker buildx build --platform linux/amd64|linux/arm64 -f
docker/Dockerfile --target production --load -t glucobite-glucobite:<verze> -t glucobite-glucobite:latest .`
(z kořene repa; dohled: kontext `admin-dashboard/`), `docker save -o …tar <oba tagy>`, přenos (`scp` / USB / sdílená
složka) + `sha256sum -c`, na serveru `docker load -i` a `… up -d --no-build` (Compose vezme lokální
`glucobite-glucobite:latest`, kontejner přestaví, když se změnilo ID obrazu). arm64 z x86 PC = QEMU (Docker Desktop
má v sobě, Linux `tonistiigi/binfmt`), pomalejší. **Migrace Alembic běží při startu backendu sama**
(`backend/main.py`, `command.upgrade(…, "head")` pod advisory lockem); `alembic upgrade head` ručně = pojistka.
Migrace jdou **jen dopředu** ⇒ návrat = předchozí obraz **+ obnova zálohy DB** z doby před aktualizací. Data jsou ve
svazku `postgres_data` a v `data/` — výměna obrazu se jich nedotkne. ⛔ `down -v`, ⛔ `docker system prune -a --volumes`.
Pořadí: **nejdřív server, potom appka**. Kompatibilita: `GET /api/v1/version-info` (`min_supported_version`,
`latest_version` z `.env`, `api_contract_version`). Přístup telefonu (varianty A–E): beze změny, viz
[NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: Aktualizace serveru GlucoBite a sestavení na silném PC (pro slabý server)

Jsi můj trpělivý průvodce instalací. Pomáháš mi aktualizovat vlastní server aplikace GlucoBite,
případně ho sestavit na mém silnějším PC a hotový obraz přenést na můj slabší server.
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
9. Při aktualizaci mi nikdy neraď „docker compose down -v“, „docker system prune -a --volumes“ ani mazání
   svazků – smazala by se databáze. Před každou aktualizací mě nech udělat zálohu databáze.
Začni tím, že se mě zeptáš, na jakém počítači server běží (a jestli mám silnější PC), jestli chci aktualizovat
přímo na serveru (způsob A) nebo sestavit na PC (způsob B) a ve kterém kroku návodu jsem.
```

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód ani klíče. Než pošleš fotku, podívej se, že na ní nic
takového není.

## ✅ Co je ověřené

| Co | Stav | Pozn. |
|---|---|---|
| ⭐ **A** — aktualizace na serveru: starší verze (backend 1.49.0, schéma `0106`) → záloha → `git checkout` nové verze → `build` → `up -d` | 🧪 ověřeno | backend 1.54.0, migrace `0106 → 0107` proběhla **sama při startu**, vymyšlený řádek v databázi zůstal ✅ |
| **B** — sestavení na PC pro `linux/amd64` (`buildx`, bez mezipaměti) | 🧪 ověřeno | ~4 min 20 s, Docker Desktop na Windows 11 |
| **B** — sestavení na PC pro `linux/arm64` (emulace QEMU) | 🧪 ověřeno | ~21 min bez mezipaměti (emulace je ~5× pomalejší než amd64; PC mezitím dělalo i jiné zkoušky); soubor **215 MB**; na „serveru“ `docker load`, architektura `arm64`, v kontejneru `aarch64`, backend 1.54.0 se načte ✅ — celý běh na skutečném arm64 viz řádek Raspberry Pi 3 B+ níž |
| **B** — `docker save -o` ⇒ soubor, přenos, `sha256sum -c`, `docker load` na „serveru“ | 🧪 ověřeno | soubor **218 MB** (amd64), `gzip` ho zmenší jen o ~1 MB; `docker load` ~26 s |
| **B** — `up -d --no-build` s nahraným obrazem: backend `Up`, `version-info` HTTP 200, `alembic current` = `(head)`, data zůstala | 🧪 ověřeno | Compose vzal nahraný `glucobite-glucobite:latest` z PC, sám nic nesestavoval |
| **B** — druhá aktualizace (nový obraz z PC) a `up -d` bez `--build` | 🧪 ověřeno | kontejner přestavěn na nový obraz, data zůstala; `up -d` bez `--build` nic nesestavuje |
| ↩️ návrat: obnova zálohy DB (`dropdb` / `createdb` / `pg_restore`) + obraz `pred-aktualizaci` | 🧪 ověřeno | zpět backend 1.49.0, schéma `0106 (head)`, data ze zálohy ✅; návrat jen obrazu (bez migrace) taky ✅ |
| chybějící obraz při `up -d --no-build` | 🧪 ověřeno | hláška `No such image: …-glucobite:latest` (část „⚠️ Pasti“) |
| dohledové centrum sestavené na PC (`admin-dashboard`, amd64) | 🧪 sestavení ověřeno | spuštění na serveru s profilem `dohled` nevyzkoušeno |
| **skutečné Raspberry Pi 3 B+** (1 GB): A i B, přenos `scp` přes Wi-Fi | 🧪 ověřeno 4. 11. 2026 | B: obraz z PC 214 MB, `scp` ~40 s, `docker load` 1,5–3,5 min (SD karta), `up -d --no-build` 20 s – 1 min 20 s, data zůstala; A: sestavení na Pi poprvé 22 min, aktualizace ~4 min — [Raspberry návod](NAVOD-RASPBERRY-TAILSCALE.md), „🧪 Zkouška na Pi 3 B+“ |
| **skutečný Synology DS224+** (2 GB, DSM 7.4.1): B i A | 🧪 ověřeno 5. 11. 2026 | B: obraz z PC 209–218 MB, `scp -O` (SFTP v DSM bývá vypnuté) ~2 min, `docker load` 29 s, `up -d --no-build` → HTTP 200 za 46 s, data zůstala; A: sestavení na NAS 4 min 14 s (s vypnutým GlucoBite) — [NAS návod](NAVOD-SYNOLOGY-NAS.md), „🧪 Zkouška na DS224+“ |
| Docker Engine na Linuxu jako PC | nevyzkoušeno | velikost souboru u Linuxu bez úložiště containerd neměřena |

## 🧠 Jak to funguje (30 s)

GlucoBite na serveru = **obraz** (hotový program backendu, „krabice s aplikací“) + **data** (databáze ve svazku Dockeru,
složka `data/`, soubor `.env`). Aktualizace = **vyměníš obraz za nový**, data zůstanou, kde jsou ✅.

```text
 ZPŮSOB A ⭐ (standard)                     ZPŮSOB B (slabý server)
 ┌──────────── server ────────────┐         ┌──────── tvoje silné PC ────────┐
 │ nový kód (git)                 │         │ stejný kód jako na serveru (git)│
 │   ▼ docker compose build       │         │   ▼ docker buildx build         │
 │ nový obraz ──► up -d           │         │ nový obraz ──► docker save (.tar)│
 │ data (DB, data/, .env) zůstanou│         └───────────────┬────────────────┘
 └────────────────────────────────┘                         │ scp / USB / sdílená složka
                                            ┌──────── slabý server ──────────┐
                                            │ docker load ──► up -d --no-build│
                                            │ data (DB, data/, .env) zůstanou │
                                            └─────────────────────────────────┘
 V obou případech backend při startu sám převede databázi na novou verzi (migrace).
```

⭐ **Nejtěžší chvíle pro paměť je sestavení obrazu** (instalace balíčků Pythonu). Běžící GlucoBite si vystačí s ~0,6 GB,
ale sestavení chce víc a slabý stroj (NAS s málo pamětí, Raspberry Pi, nejmenší VPS) se při něm může zadýchat nebo spadnout.
Způsob B přesune sestavení na tvoje PC — server už jen **nahraje hotový obraz a spustí ho**.

## 🧭 Který způsob?

| | ⭐ **A — na serveru** | **B — na silném PC** |
|---|---|---|
| Pro koho | mini PC, VPS se 4 GB+, NAS se 4 GB+ | Raspberry Pi, malý VPS, NAS na hraně paměti — nebo když sestavení na serveru padá (🧪 NAS se 2 GB: běží s ⚠️, ⭐ právě způsobem B — [NAS návod](NAVOD-SYNOLOGY-NAS.md)) |
| Co potřebuješ | jen server | navíc PC s Dockerem (Windows / macOS / Linux) a cestu, jak na server přenést soubor (~220 MB) |
| Práce | 🙂 pár příkazů | 🤓 víc kroků (sestavit, uložit, přenést, nahrát) |
| Pozor na | paměť a čas při sestavení | ⭐ **stejnou verzi kódu** na PC i serveru, **správnou architekturu** (x86 × arm64) |

## 💾 Krok 0 (vždy, u obou způsobů): záloha

⛔ **Bez zálohy neaktualizuj.** Migrace databáze jdou jen dopředu — když by bylo potřeba vrátit se ke staré verzi,
potřebuješ zálohu databáze **z doby před aktualizací**. Postup záloh: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md),
část „💾 Zálohy“. Rychle, na serveru ve složce GlucoBite (např. `/opt/glucobite`):
```bash
cd /opt/glucobite
```
```bash
mkdir -p zalohy
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db pg_dump -U glucobite -Fc glucobite > zalohy/pred-aktualizaci-$(date +%F).dump
```
Že jde záloha přečíst (vypíše číslo > 0):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db pg_restore -l < zalohy/pred-aktualizaci-$(date +%F).dump | wc -l
```
💡 Na Synology NAS piš před `docker` vždy `sudo` (jako v [NAS návodu](NAVOD-SYNOLOGY-NAS.md)). ⚠️ Zálohu dělej v terminálu
serveru (Linux), ⛔ ne přes Windows PowerShell — `>` v PowerShellu binární zálohu poškodí.

Teď si **schovej současný obraz** pod jménem `pred-aktualizaci` — to je tvoje cesta zpátky (krok „↩️ Návrat“):
```bash
docker tag glucobite-glucobite:latest glucobite-glucobite:pred-aktualizaci
```
✅ Nic nevypíše. Kontrola:
```bash
docker image ls glucobite-glucobite
```
✅ Vidíš řádky `latest` a `pred-aktualizaci` se **stejným** `IMAGE ID`.

## 🅰️ Způsob A — aktualizace přímo na serveru (standard)

> Tohle je běžná cesta (tak se aktualizuje i v ostatních návodech). ⭐ Od verze serveru **1.55.0** udělá kroky 1–5
> pomocník jedním příkazem (záloha databáze i `data/` s kontrolou, schovaný obraz `pred-aktualizaci`, nový kód,
> sestavení, spuštění, migrace, kontrola). Nejdřív si ukaž, co udělá — nic nespustí:
```bash
python3 deploy/glucobite.py update --verze <verze> --jen-ukaz
```
> Pak naostro (s dohledovým centrem přidej `--dohled`; bez `--verze` = nejnovější kód hlavní větve):
```bash
python3 deploy/glucobite.py update --verze <verze>
```
> ✅ Na konci `OK: server odpovida … Aktualizace hotova.` ⚠️ Když něco selže, příkaz **sám nic nevrací** a vypíše
> přesný postup návratu (krok „↩️ Návrat“). Postup návratu vypíše i **po úspěšné** aktualizaci (problém se může
> ukázat až později) a v `--jen-ukaz`. Bez úspěšné zálohy nezačne. 🧪 Ověřeno 20. 11. 2026 ve zkušebním serveru (VM):
> aktualizace ~30 s, návrat jen obrazu (bez změny databáze) ~10 s, appka zůstala přihlášená a data zůstala. Ruční
> kroky níž dělají přesně totéž.
> Samotná záloha kdykoli: `python3 deploy/glucobite.py backup`.

1. **Záloha + schovaný obraz** — krok 0 nahoře. ✅
2. **Nový kód.** Na serveru ve složce GlucoBite stáhni novinky:
```bash
git fetch --tags
```
   Chceš konkrétní vydanou verzi (značka / *tag*, ve tvaru `sestava-X.Y.Z`; seznam ukáže `git tag`):
```bash
git checkout <verze>
```
   Nebo jedeš „vždy nejnovější“ z hlavní větve (když jsi dřív přešel na značku, nejdřív `git checkout main`):
```bash
git pull
```
   ✅ Tvoje soubory `.env`, `deploy/docker-compose.yml`, `deploy/nginx.conf`, `data/`, `zalohy/` git **nepřepíše** (nejsou
   v gitu). Když git hlásí konflikt nebo „local changes“, ⛔ nic nemaž a zeptej se (lukas@glucobite.app).
   Jakou verzi kódu teď máš (zapiš si):
```bash
git log -1 --format='%h %ad' --date=short
```
3. **Sestavení** (trvá podle počítače minuty až desítky minut; server mezitím běží dál se starou verzí):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env build
```
   ✅ Na konci `Built` / `naming to docker.io/library/glucobite-glucobite`. Spadne-li to na nedostatek paměti
   (`Killed`, `exit code 137`), použij **způsob B**.
4. **Výměna** (backend se na pár sekund vypne a nastartuje s novým obrazem; databáze běží dál):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d
```
   📟 S dohledovým centrem přidej v krocích 3 a 4 za `--env-file .env` ještě `--profile dohled` (jako v
   `deploy/README-dohled.md`).
5. **Kontrola** — část „✅ Kontrola po aktualizaci“ níž.
6. **Úklid** — část „🧹 Úklid starých obrazů“ níž (až server pár dní běží bez potíží).

## 🅱️ Způsob B — sestavení na silném PC a přenos na slabý server

### 🧾 Co budeš potřebovat

| Co | Pozn. |
|---|---|
| 💻 PC s Dockerem | **Windows 10/11 nebo macOS:** Docker Desktop (`docs.docker.com/get-docker/`). **Linux:** Docker Engine (`docs.docker.com/engine/install/`). ⭐ 8 GB RAM a víc, ~5 GB volného místa |
| 🧰 git na PC | Windows: Git for Windows (`git-scm.com`, obsahuje i **Git Bash**); macOS / Linux: většinou už je |
| 🔁 cesta na server | `scp` (SSH), USB disk, nebo sdílená složka NAS |
| 🍓 server s arm64 (Raspberry Pi, NAS s ARM procesorem) | PC musí umět **emulaci arm64** — Docker Desktop ji má v sobě ✅; na Linuxu jednou příkaz z kroku 2. Sestavení je v emulaci pomalejší |

### 1️⃣ Na PC: stejná verze kódu jako na serveru

⭐ **Proč stejná:** obraz obsahuje program backendu **i migrace databáze** jedné konkrétní verze. Server si navíc bere
z gitu soubory `deploy/` (vzor compose, nginx, nástroje na zálohu a stěhování). Obraz z jiné verze by na serveru
spustil jiný kód, než jaký máš ve složce — a kdyby byl **novější**, převedl by databázi dopředu, odkud už cesta zpátky
vede jen přes obnovu zálohy. ⇒ Na **serveru i na PC** přejdi na **stejnou** verzi (stejná značka / commit).

Na **serveru** (krok 2 způsobu A, bez sestavení):
```bash
git fetch --tags
```
```bash
git checkout <verze>
```
```bash
git log -1 --format=%h
```
Zapiš si vypsaný kód (např. `3fbe1ef4`). Pak na **PC** — první sestavení: stáhni kód (Windows: v **Git Bash**):
```bash
git clone https://github.com/glucobite/glucobite.git glucobite
```
```bash
cd glucobite
```
Příště stačí `cd glucobite` a `git fetch --tags`. Pak
na PC **stejnou** verzi:
```bash
git checkout <verze>
```
```bash
git log -1 --format=%h
```
✅ Musí vypsat **stejný kód** jako na serveru. Jiný ⇒ ⛔ nepokračuj.

### 2️⃣ Na PC: sestavit obraz pro architekturu serveru

Jaký procesor má server? Na **serveru**:
```bash
uname -m
```
| Server vypíše | Na PC použij |
|---|---|
| `x86_64` (mini PC, většina VPS, Synology „+“ řada s Intelem) | `linux/amd64` |
| `aarch64` (Raspberry Pi 4/5 s 64bitovým systémem, NAS s ARM, ARM VPS) | `linux/arm64` |
| `armv7l` | ⛔ 32bitový systém, GlucoBite na něm nepojede |

🍓 Jen **Linux PC** a server `aarch64`: zapni emulaci arm64 (jednou; Docker Desktop to nepotřebuje):
```bash
docker run --privileged --rm tonistiigi/binfmt --install arm64
```

Sestav (na PC, ve složce `glucobite`; `1.54.0` nahraď verzí, kterou sestavuješ — jméno je jen pro tebe, ať se
v obrazech vyznáš). Číslo verze backendu zjistíš:
```bash
grep -m1 BACKEND_VERSION backend/build_info.py
```
Pro server `x86_64`:
```bash
docker buildx build --platform linux/amd64 -f docker/Dockerfile --target production --load -t glucobite-glucobite:1.54.0 -t glucobite-glucobite:latest .
```
Pro server `aarch64`:
```bash
docker buildx build --platform linux/arm64 -f docker/Dockerfile --target production --load -t glucobite-glucobite:1.54.0 -t glucobite-glucobite:latest .
```
✅ Na konci `naming to docker.io/library/glucobite-glucobite:1.54.0` … `done`. Kontrola, že je obraz pro správný procesor:
```bash
docker image inspect -f '{{.Architecture}}' glucobite-glucobite:1.54.0
```
✅ `amd64` nebo `arm64` — podle serveru.

⭐ **Jméno `glucobite-glucobite` je důležité** — přesně tak Compose na serveru pojmenovává obraz backendu (složka
projektu `glucobite` + služba `glucobite`). Díky tomu ho server po nahrání najde sám a nic nemusíš upravovat.

📟 Používáš i **dohledové centrum** (profil `dohled`)? Sestav i jeho obraz (stejně, jen jiná složka):
```bash
docker buildx build --platform linux/amd64 --load -t glucobite-dohled:1.54.0 -t glucobite-dohled:latest admin-dashboard
```
(pro `aarch64` zase `linux/arm64`.)

### 3️⃣ Na PC: uložit obraz do souboru

```bash
docker save -o glucobite-backend-1.54.0.tar glucobite-glucobite:1.54.0 glucobite-glucobite:latest
```
✅ Vznikne soubor ~220 MB (změřeno 4. 11. 2026, Docker Desktop). Funguje i ve Windows PowerShellu (`-o` místo `>`).
S dohledem přidej i jeho dva tagy na konec příkazu (`glucobite-dohled:1.54.0 glucobite-dohled:latest`).
💡 Zabalit `gzip` je **zbytečné** u Docker Desktopu — vrstvy jsou v souboru už zkomprimované (změřeno: 218 MB × 217 MB).
Docker Engine na Linuxu bez úložiště containerd ukládá vrstvy nezabalené (soubor přibližně 0,9 GB) — tam se `gzip` vyplatí:
```bash
gzip glucobite-backend-1.54.0.tar
```
Kontrolní součet (podle něj se na serveru pozná poškozený přenos; ve Windows v **Git Bash**):
```bash
sha256sum glucobite-backend-1.54.0.tar* > glucobite-backend-1.54.0.sha256
```

### 4️⃣ Přenést soubor na server

Jednou z cest (`gb@server` nahraď svým uživatelem a adresou serveru):

| Cesta | Jak |
|---|---|
| ⭐ `scp` (SSH) | `scp glucobite-backend-1.54.0.* gb@glucobite.xxxx.ts.net:~/` (s Tailscale ⭐ jméno z tailnetu — místní adresa se může po restartu změnit; VPS: tvoje doména) (Synology NAS: `scp -O …` do `/volume1/docker/glucobite/` — [NAS návod](NAVOD-SYNOLOGY-NAS.md) krok 10) |
| USB disk / flashka | zkopíruj soubory, připoj k serveru, zkopíruj do domovské složky |
| sdílená složka NAS | zkopíruj do sdílené složky (např. `docker/glucobite/obrazy/`) a v SSH na NAS pracuj odtamtud |

Na **serveru** zkontroluj, že soubor dorazil celý:
```bash
cd ~
```
```bash
sha256sum -c glucobite-backend-1.54.0.sha256
```
✅ `… .tar: OK` (nebo `.tar.gz: OK`).

### 5️⃣ Na serveru: nahrát obraz a spustit

Krok 0 (záloha + `pred-aktualizaci`) máš hotový? Při **první instalaci** na čistý server ho přeskoč.
```bash
docker load -i ~/glucobite-backend-1.54.0.tar
```
✅ `Loaded image: glucobite-glucobite:1.54.0` a `Loaded image: glucobite-glucobite:latest`. Řádek `The image glucobite-glucobite:latest already exists, renaming the old one …` je v pořádku — starý obraz máš schovaný jako `pred-aktualizaci` (krok 0). (Soubor `.tar.gz` nahraješ
stejným příkazem, `docker load` ho rozbalí sám.)
```bash
cd /opt/glucobite
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d --no-build
```
✅ `Container glucobite-glucobite-1  Recreated` / `Started` (při první instalaci `Created`). `--no-build` = „⛔ nic
nesestavuj, použij obraz, který už je na serveru“ — Compose vezme právě nahraný `glucobite-glucobite:latest`.

🆕 **První instalace** (server ještě GlucoBite neměl): postupuj podle svého návodu (např. [mini PC](NAVOD-MINIPC-UBUNTU.md),
[Raspberry Pi](NAVOD-RASPBERRY-TAILSCALE.md), [NAS](NAVOD-SYNOLOGY-NAS.md), [VPS](NAVOD-VPS.md)) a jen místo příkazu
`… up -d --build` použij `docker load` a `… up -d --no-build` z tohoto kroku. Ostatní kroky (`chown` složek, restart,
migrace, instalační kód správce) jsou stejné.

⚠️ **Na slabém serveru už nikdy `--build`.** `… up -d --build` (nebo `… build`) by obraz začal sestavovat přímo na
serveru — přesně to, čemu se tu vyhýbáš. Bez `--build` Compose obraz nesestavuje, když už na serveru je.

## ✅ Kontrola po aktualizaci (A i B)

```bash
docker compose -f deploy/docker-compose.yml --env-file .env ps
```
✅ `glucobite` `Up` (po chvíli `healthy`), `glucobite_db` `healthy`, `nginx` `Up`.

Databáze — backend při startu migrace pouští **sám**; tohle je pojistka a kontrola:
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic upgrade head
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic current
```
✅ Poslední řádek končí `(head)`.

Jaká verze backendu běží:
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite python -c "import build_info; print(build_info.BACKEND_VERSION)"
```
✅ Nové číslo verze (např. `1.54.0`).

Odpovídá server (v prohlížeči nebo z PC; `<adresa>` = adresa tvého serveru, u NAS i s `:8443`):
`https://<adresa>/api/v1/version-info` ✅ JSON, který začíná `{"min_supported_version":…` a obsahuje `"modules"`.

📱 Nakonec appka v telefonu: otevři ji, stáhnou se data, ⭐ zkus jeden alarm / upozornění (Nastavení).

## ↩️ Návrat ke staré verzi (když se něco pokazí)

⭐ **Migrace databáze jdou jen dopředu.** Když nová verze databázi převedla (nové tabulky / sloupce), starý program s ní
nemusí fungovat ⇒ vrací se **obraz i databáze** (záloha z kroku 0). ⚠️ Co se na serveru mezitím uložilo (nová měření,
záznamy), v obnovené databázi **nebude** — telefon a čidla pošlou část dat znovu, ne nutně všechno. Proto se vracej
hned, ne po týdnu.

1. Backend zastav (databáze běží dál):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env stop glucobite
```
2. Databázi vrať ze zálohy (⚠️ první dva příkazy smažou **současnou** databázi — záloha z kroku 0 musí existovat a
   `pg_restore -l` z kroku 0 musel vypsat číslo > 0; `<datum>` = datum zálohy):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db dropdb -U glucobite glucobite
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db createdb -U glucobite glucobite
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db pg_restore -U glucobite -d glucobite --no-owner < zalohy/pred-aktualizaci-<datum>.dump
```
3. Starý obraz zpátky jako `latest` a start **bez sestavení**:
```bash
docker tag glucobite-glucobite:pred-aktualizaci glucobite-glucobite:latest
```
   S dohledovým centrem (aktualizace s `--dohled` schová i jeho obraz) vrať i ten:
```bash
docker tag glucobite-dohled:pred-aktualizaci glucobite-dohled:latest
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d --no-build
```
   (s dohledem: `… --env-file .env --profile dohled up -d --no-build`)
4. Kód ve složce taky zpátky na starou verzi (ať `deploy/` odpovídá běžícímu programu; u způsobu A i proto, aby
   příští `build` nesestavil novou verzi omylem). `<stara-verze>` = `Soucasna verze kodu: …`, kterou vypsal
   `update` na začátku:
```bash
git reset --keep <stara-verze>
```
   ✅ Repo zůstane na své větvi, takže příští `python3 deploy/glucobite.py update` projde normálně (🧪 VM 20. 11. 2026).
   ⛔ Ne `git checkout <stara-verze>` — repo by zůstalo „mimo větev“ a příští `update` skončí `STOP: repo neni na
   vetvi`. Stalo se? `git checkout main` a znovu `update`.
5. Kontrola jako v části „✅ Kontrola po aktualizaci“ (verze = stará, `alembic current` = `(head)` staré verze).

💡 Když nová verze **žádnou migraci nepřinesla** (`alembic current` ukazoval před i po aktualizaci stejné číslo), stačí
krok 3 bez obnovy databáze. Nejsi si jistý ⇒ obnov i databázi.

## 🧹 Úklid starých obrazů

Až nová verze pár dní běží bez potíží. Seznam:
```bash
docker image ls glucobite-glucobite
```
Starou verzi smaž **jménem** (`pred-aktualizaci` nech, dokud si nejsi jistý):
```bash
docker image rm glucobite-glucobite:pred-aktualizaci
```
Smazat obrazy, které **nic nepoužívá a nemají jméno** (bezpečné, data se nedotkne):
```bash
docker image prune -f
```
⛔ **Nikdy** `docker system prune -a --volumes` a ⛔ **nikdy** `docker compose … down -v` — `--volumes` / `-v` maže
**svazky**, tedy i databázi. Na NAS nebo serveru s jinými aplikacemi ⛔ ani `docker system prune` (sáhne i na cizí
kontejnery). Na PC (způsob B) staré obrazy a `.tar` soubory smaž klidně — jsou to jen kopie.

## 🔁 Jak často a v jakém pořadí

| Co | Kdy |
|---|---|
| systém serveru (bezpečnostní záplaty) | ⭐ automaticky (návod tvého serveru) |
| GlucoBite server | když vyjde nová verze, kterou chceš (změny popisuje projekt u vydání); ⛔ ne těsně před cestou nebo v noci |
| aplikace v telefonu a widget | **až po serveru** (nebo obojí najednou) |

⭐ **Pořadí: nejdřív server, potom appka.** Nová appka může potřebovat funkce nového serveru (u vydání se píše „funguje
s backendem ≥ …“). Starší appka s novějším serverem funguje dál — server mění rozhraní pro appku jen zpětně
kompatibilně, a kdyby ne, zvedne číslo `api_contract_version` ve `version-info` a appka řekne proč.
Server sám appku **nezablokuje** — jen když mu v `.env` nastavíš `MIN_SUPPORTED_APP_VERSION` vyšší, než máš v
telefonu, appka ukáže výzvu k aktualizaci (bez nastavení nic). `LATEST_APP_VERSION` ukáže v appce nevtíravou nabídku
„je k dispozici verze …“. ⇒ Na vlastním serveru **neměň** `MIN_SUPPORTED_APP_VERSION` výš, dokud nemáš novou appku
v telefonu.

## 📱 A co aplikace v telefonu (APK) a hodinky?

- **Nová verze appky = nové sestavení.** Každou novou verzi si APK sestavíš znovu sám ze **stejné verze kódu**, jakou
  má server (stejný postup jako poprvé: [návod k sestavení APK](../navody/apk-sestaveni/NAVOD.md)).
- **Data zůstanou**, když novou APK nainstaluješ **přes starou** a je podepsaná **stejným vlastním klíčem** a má
  **stejné ID aplikace** (`GB_APPLICATION_ID`). Android to bere jako aktualizaci.
- ⛔ **Ztracený klíč** (keystore nebo heslo) = novou verzi přes starou nenainstaluješ ⇒ odinstalace ⇒ smažou se data
  v telefonu (neodeslané záznamy, nastavení alarmů, přihlášení). Data na **serveru** zůstanou. ⇒ Klíč zazálohuj
  ([návod k sestavení APK](../navody/apk-sestaveni/NAVOD.md), kap. 4 „Vlastní podpis“).
- ⌚ **Widget a ciferník Garmin:** stejný princip — sestavit znovu a podepsat **stejným vlastním** `developer_key`
  (návod k sestavení hodinek v repu `glucobite-garmin`, `docs/navody/hodinky-sestaveni/NAVOD.md`); bez něj nejde
  widget aktualizovat bez odinstalace.

## ⚠️ Pasti

| Past | Co s tím |
|---|---|
| `exec format error` po startu | obraz je pro jiný procesor ⇒ na PC znovu s druhou `--platform` (krok 2), ověř `docker image inspect -f '{{.Architecture}}'` |
| `exec /bin/sh: exec format error` už **při sestavení** arm64 na PC s Docker Desktopem (Windows) | emulace arm64 se ztratila (🧪 4. 11. 2026 se to stalo i uprostřed sestavení) ⇒ spusť `docker run --privileged --rm tonistiigi/binfmt --install arm64` (jako u Linuxu v kroku 2) a sestav znovu; příčina je na straně WSL / Docker Desktopu |
| sestavení arm64 na PC trvá déle než na samotném Pi | normální u emulace: 🧪 Pi 3 B+ ~22 min, PC v emulaci bez mezipaměti ~27,5 min, s mezipamětí ~3,5 min. Způsob B šetří hlavně **paměť** slabého serveru, ne čas |
| `No such image: glucobite-glucobite:latest` při `up -d --no-build` | na serveru obraz se jménem `glucobite-glucobite:latest` není ⇒ `docker load` (krok 5), zkontroluj `docker image ls glucobite-glucobite` |
| po `up -d --no-build` pořád stará verze | nahraný obraz nemá tag `latest` (při `save` jsi zapomněl druhý tag) ⇒ `docker tag glucobite-glucobite:<verze> glucobite-glucobite:latest` a znovu `up -d --no-build` |
| na PC jiná verze kódu než na serveru | ⛔ nespouštět; `git checkout` na stejný kód (krok 1) a sestavit znovu |
| PowerShell: `docker save … > soubor.tar` | ⛔ poškodí soubor — vždy `docker save -o` |
| server spadl při `build` (`Killed`, `137`) | málo paměti ⇒ způsob B |
| `DB_PASSWORD chybi v .env` | spouštíš z jiné složky nebo bez `--env-file .env` — vždy z kořene repa (`/opt/glucobite`) |
| v Container Manageru (NAS) tlačítko **Build** / **Clean** u projektu | ⛔ nepoužívat — spouštěj jen příkazy z návodu ([NAS návod](NAVOD-SYNOLOGY-NAS.md), krok 10) |

## 🧪 Jak se to ověřovalo (Zkušebna)

🧪 **4. 11. 2026, večer** — PC = Docker Desktop 29.9 na Windows 11 (x86_64, BuildKit 0.34). „Server“ = samostatný
izolovaný Docker uvnitř kontejneru (*docker-in-docker*, Docker 27.5, x86_64) s vlastní složkou `/opt/glucobite` jako
git klon se dvěma verzemi (starší: backend **1.49.0**, schéma `0106`; novější: **1.54.0**, schéma `0107`) a se vzorem
`deploy/docker-compose.example.yml` beze změny. `.env` s vymyšlenými náhodnými klíči, vymyšlená data (jeden seed účet
+ vlastní značkovací tabulka), spuštěné jen `glucobite` a `glucobite_db` (nginx a certifikát se při aktualizaci
nemění). ⛔ Na žádném skutečném serveru se nic nespouštělo.

| # | Krok | Výsledek |
|---|---|---|
| 1 | server: `git checkout` starší verze, `build` (bez mezipaměti ~4 min 10 s), `up -d` | ✅ 1.49.0, `0106 (head)`, `version-info` 200 |
| 2 | krok 0: `pg_dump` (`pg_restore -l` = 842 položek), `docker tag … pred-aktualizaci` | ✅ |
| 3 | **A:** `git checkout` novější verze, `build` (~50 s — balíčky Pythonu se nezměnily, Docker použil mezipaměť), `up -d` | ✅ 1.54.0, v logu `Running upgrade 0106 -> 0107`, `0107 (head)`, data ✅, ~30 s od `up` po HTTP 200 |
| 4 | **návrat A:** `stop glucobite`, `dropdb` / `createdb` / `pg_restore`, `docker tag pred-aktualizaci latest`, `up -d --no-build` | ✅ 1.49.0, `0106 (head)`, data ✅ |
| 5 | **B:** obraz 1.54.0 z PC (`docker save -o`, 218 MB), `sha256sum -c` OK, `docker load` (26 s), `up -d --no-build` | ✅ 1.54.0 z obrazu PC, migrace `0106 → 0107` sama při startu, data ✅ |
| 6 | **B, další verze:** nový obraz z PC (s mezipamětí ~8 s), přenos, `load`, `up -d --no-build glucobite` | ✅ kontejner na novém obrazu, data ✅ (i řádek přidaný po kroku 5) |
| 7 | `up -d` bez `--build`, když obraz existuje | ✅ nic se nesestavuje |
| 8 | návrat jen obrazu (`docker tag glucobite-glucobite:1.54.0 glucobite-glucobite:latest`, `up -d --no-build`) | ✅ |
| 9 | jiný název projektu ⇒ obraz chybí ⇒ `up -d --no-build` | ✅ odmítnuto `No such image` |
| 10 | **B, arm64:** `buildx --platform linux/arm64` na x86 PC (QEMU v Docker Desktopu), `docker save -o` (215 MB, `gzip` 213 MB), `docker load` na „serveru“, start kontejneru | ✅ `arm64` / `aarch64`, backend 1.54.0 se načte (`import main` OK); celý stack na arm64 v emulaci viz [stěhování](NAVOD-STEHOVANI-SERVERU.md), část „✅ Ověřeno“ B |

**Nevyzkoušeno** (skutečné Raspberry Pi a Synology NAS ano — viz tabulka nahoře): přenos USB / sdílená složka mezi dvěma
stroji, PC s Linuxem nebo macOS, dohledové centrum v celém postupu. Paměť serveru během sestavení přesně neměřena.
Zkušební kontejnery, svazky a obrazy byly po zkoušce smazány.

<sub>📖 Zdroj: `deploy/docker-compose.example.yml`, `docker/Dockerfile`, `admin-dashboard/Dockerfile`, `backend/main.py` (migrace při startu), `backend/routers/version_info.py`, `deploy/glucobite.py`, `deploy/README.md`, `docs/navody/apk-sestaveni/NAVOD.md`; ověření ve Zkušebně 4. 11. 2026.</sub>
