# 🅰️ GlucoBite na pronajatém VPS — návod krok za krokem

> 📅 **Stav ke 4. 11. 2026.** Poskytovatelé, ceny a obrazovky se mění — princip zůstává.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> **U skutečného poskytovatele nevyzkoušeno** (objednávka, jeho firewall, DNS záznam A a `certbot` potřebují placený
> server a veřejnou doménu). Postup vychází z `deploy/README.md` (vzor pro vlastní server).
> 🧪 **16. 11. 2026 ověřeno ve virtuálu „jako VPS“** (čisté Ubuntu Server 24.04.4, x86_64, 8 GB): SSH klíč z Windows,
> přihlášení klíčem, aktualizace, Docker, instalace GlucoBite (`doctor` 0 chyb, migrace `0109 (head)`, 3 služby
> `healthy`, `version-info` přes HTTPS) a dohled s `"alerting":"armed"` — stejné příkazy jako
> [mini PC návod](NAVOD-MINIPC-UBUNTU.md), kroky 4–8. Certifikát byl vlastnoruční místo `certbot`.
> 💻 Každý příkaz je na **samostatném řádku** — kopíruj a spouštěj po jednom.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

VPS x86_64, 2 vCPU / 4 GB (doporučené minimum 2 GB; GlucoBite ~0,55 GB v klidu) / 40 GB, Debian 12/13 nebo Ubuntu 24.04, datacentrum v EU. DNS **A** záznam → veřejná IP,
firewall poskytovatele: 22 (omezit), 80, 443. Docker přes `get.docker.com`, `certbot certonly --standalone` + pre/post
hooky (stop/start nginx), `deploy/README.md` kroky 1–9 (`.env`, kopie compose + nginx s doménou, `up -d --build`,
migrace, instalační kód správce). Server je **veřejný** ⇒ aktualizace (`unattended-upgrades` — Debian 13 je po instalaci nemá, `dpkg-reconfigure` default `<No>`),
SSH jen klíčem (`sshd_config.d/01-glucobite.conf`, ne `50-` kvůli `50-cloud-init.conf`), správce založit před
zveřejněním, ⛔ dohled a DB ven. Výhoda: odkaz pro lékaře a e-mailové odkazy fungují bez VPN. Obecně:
[NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md). Bez veřejné domény lze i VPS schovat za Tailscale
([NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)).
Přístup telefonu: varianty **A–E** (⭐ Tailscale / VPS + doména / doma + veřejná IP + DDNS + port 443 / Cloudflare
Tunnel / Tailscale Funnel); tenhle návod = B — srovnání a zabezpečení: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: GlucoBite na pronajatém VPS (vlastní doména, Let's Encrypt)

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

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód, SSH klíče ani přístupy k účtu poskytovatele. Než pošleš
snímek obrazovky, podívej se, že na něm nic takového není.

## 🧭 Jak se k serveru dostane telefon (možnosti, zkráceně)

Tenhle návod je varianta **B** (bez VPN v telefonu, server veřejný ⇒ zabezpečení je tvoje práce). VPS jde i schovat za Tailscale = varianta **A** ([NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)).

| | Varianta | VPN v telefonu | Server vidět z internetu |
|---|---|---|---|
| ⭐ **A** | doma + **Tailscale** (adresa `https://glucobite.xxxx.ts.net`) | ✅ ano, pořád zapnutá | ⭐ postup nepřidává žádný příchozí port – dřívější zpřístupnění (přesměrování portů, IPv4 i IPv6) zkontrolujte |
| **B** | pronajatý server (**VPS**) + vlastní doména + Let's Encrypt | ⛔ ne | ⚠️ ano |
| **C** | doma + **veřejná IP** + **DDNS** + port 443 na routeru + Let's Encrypt | ⛔ ne | ⚠️ ano — nejvíc práce |
| **D** | **Cloudflare Tunnel** | ⛔ ne | ⚠️ ano, a Cloudflare vidí data nešifrovaně |
| **E** | **Tailscale Funnel** | ⛔ ne | ⚠️ ano, nevyzkoušeno |

Appka potřebuje **HTTPS s veřejně důvěryhodným certifikátem** (⛔ `http://`, ⛔ vlastní certifikát) a **jednu stálou
adresu** — pozdější změna adresy (i portu) je pro telefon nový server. Dvě adresy (doma / venku) ⛔ nejdou; Tailscale má
jednu adresu, která funguje doma i venku. ⭐ Doma = **A**, bez VPN v telefonu = **B**. Celé srovnání pro IT a co
zabezpečit u B–E: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭 Jak se k serveru dostane telefon“.

## 🧾 Co budeš potřebovat

| Co | Proč |
|---|---|
| VPS: 2 vCPU, **4 GB RAM** (doporučené minimum 2 GB — GlucoBite sám ~0,6 GB v klidu, viz [požadavky](NAVOD-DOCKER-OBECNE.md)), 40 GB disk, Debian 12/13 nebo Ubuntu 24.04, **x86_64**, datacentrum v EU | — |
| vlastní **doménu** (např. `server.example.org`) | HTTPS certifikát a adresa pro appku i hodinky |
| SSH klíč na svém PC | přihlášení na VPS bez hesla |
| ~1–2 hodiny | poprvé |

## 1️⃣ Objednej VPS a nastav DNS

0. **SSH klíč na svém PC** (jednou; Windows 10/11 — Start › *PowerShell*):
   ```powershell
   ssh-keygen -t ed25519 -C glucobite-server
   ```
   - *Enter file in which to save the key* › jen **Enter** (výchozí místo `C:\Users\<vy>\.ssh\id_ed25519`).
   - *Enter passphrase* › heslo ke klíči (2×, píše se naslepo). ⭐ Doporučeno — kdo by ukradl soubor klíče, bez hesla se nepřihlásí.

   ![ssh-keygen — kam uložit](obrazky/VPS-1-01-ssh-keygen-kam.png)
   ![ssh-keygen — hotovo (otisk zakrytý)](obrazky/VPS-1-03-ssh-keygen-hotovo.png)

   **Veřejný** klíč (ten, co patří k poskytovateli) vypíšeš:
   ```powershell
   type $env:USERPROFILE\.ssh\id_ed25519.pub
   ```
   Jeden dlouhý řádek `ssh-ed25519 AAAA… glucobite-server` — celý ho zkopíruj. ⛔ Soubor **bez** `.pub` (soukromý klíč)
   nikdy nikam nevkládej.

   ![Veřejný klíč (zakrytý)](obrazky/VPS-1-04-verejny-klic.png)
1. U poskytovatele objednej VPS (⛔ návod nedoporučuje žádného konkrétního poskytovatele).
2. Při objednání vlož svůj **veřejný** SSH klíč (pole typicky *SSH keys* / *SSH klíče* › *Přidat*).
3. U správce domény vytvoř záznam **A** `server.example.org` → veřejná IPv4 VPS.
4. V administraci poskytovatele zapni **firewall**: povol příchozí **22** (jen ze své IP, když to jde), **80** a **443**. Vše ostatní zakaž.

## 2️⃣ Připrav server

Přihlas se (na svém PC):
```bash
ssh root@server.example.org
```
Poprvé odpověz `yes` na otázku o otisku serveru. S klíčem se ptá na **heslo ke klíči** (*Enter passphrase for key …*),
ne na heslo serveru — tak poznáš, že přihlášení klíčem funguje.

![Přihlášení klíčem — dotaz na heslo ke klíči](obrazky/VPS-1-05-prihlaseni-klicem.png)
Aktualizace systému:
```bash
apt update
```
```bash
apt -y upgrade
```
Automatické **bezpečnostní** aktualizace — ⚠️ u veřejného serveru povinné. Ubuntu je obvykle má, **Debian 13 po
instalaci ne** (🧪 zkouška 19. 11. 2026):
```bash
apt -y install unattended-upgrades
```
```bash
dpkg-reconfigure -plow unattended-upgrades
```
Objeví-li se modré okno, je předvybrané **`<No>`** ⇒ **šipkou doleva na `<Yes>`** a teprve pak Enter. Kontrola (⭐ povinná):
```bash
cat /etc/apt/apt.conf.d/20auto-upgrades
```
✅ Dva řádky končící `"1";`. ⛔ `No such file or directory` = nezapnuté ⇒ `dpkg-reconfigure` znovu, `<Yes>`.
Podrobně s obrázky: údržba serveru (na webu), UD-K1.

Docker (oficiální skript Dockeru):
```bash
curl -fsSL https://get.docker.com -o get-docker.sh
```
```bash
sh get-docker.sh
```
Ověř, že Docker funguje:
```bash
docker compose version
```
✅ Musíš vidět `Docker Compose version v2…`.

Nástroje pro certifikát, zálohy a stěhování:
```bash
apt -y install git certbot gnupg
```

### 🔐 SSH jen klíčem (⭐ povinné — server je vidět z internetu)

Heslo jde z internetu zkoušet donekonečna, klíč ne. Předpoklad: přihlašuješ se **klíčem** (výš se ptá *Enter passphrase
for key …*, ne na heslo serveru). Jinak se zamkneš!

1. ⭐ Měj otevřená **dvě** okna SSH. Druhé nech být až do konce — kdyby se něco pokazilo, opravíš to v něm.
2. Nastavení (⚠️ název souboru **`01-`**, ne `50-` — obrazy Ubuntu mají `50-cloud-init.conf` s `PasswordAuthentication yes`,
   který by jinak vyhrál; 🧪 ověřeno 19. 11. 2026):
   ```bash
   printf "PasswordAuthentication no\nPermitRootLogin prohibit-password\n" > /etc/ssh/sshd_config.d/01-glucobite.conf
   ```
   (`prohibit-password` = `root` se smí přihlásit **jen klíčem** — tenhle návod pracuje jako `root`. 🧪 Ověřeno
   20. 11. 2026 na Debianu 13: `root` s klíčem projde, bez klíče `Permission denied` — i se **správným** heslem.)
3. Kontrola: `sshd -t && echo "sshd -t OK"` ⇒ `sshd -t OK`.
4. Co opravdu platí: `sshd -T | grep -E "passwordauthentication|permitrootlogin"` ⇒ **`passwordauthentication no`** a
   `permitrootlogin without-password` (🧪 OpenSSH tak vypisuje `prohibit-password` — starší jméno téže volby).
5. Načíst: `systemctl reload ssh && echo "reload OK"`.
6. Ve **třetím** okně na PC zkus heslo: `ssh -o PubkeyAuthentication=no root@server.example.org` ⇒ musí skončit
   `Permission denied (publickey).`; normální `ssh root@server.example.org` projde klíčem.

⛔ Klíčem se nepřihlásíš? V **druhém otevřeném** okně `rm /etc/ssh/sshd_config.d/01-glucobite.conf` a
`systemctl reload ssh`. Postup s obrázky: údržba serveru (na webu), UD-K6.

💡 Volitelně **fail2ban** jen pro SSH: `apt -y install fail2ban` ⇒ `fail2ban-client status sshd` ukáže
`Status for the jail: sshd` (🧪 Ubuntu 24.04; ⛔ nepřidávej strážce pro nginx — s GlucoBite neověřeno).

## 3️⃣ Stáhni GlucoBite

```bash
mkdir -p /opt/glucobite
```
```bash
git clone https://github.com/glucobite/glucobite.git /opt/glucobite
```
```bash
cd /opt/glucobite
```

## 4️⃣ Certifikát (Let's Encrypt)

Port 80 musí být volný (nginx ještě neběží):
```bash
certbot certonly --standalone -d server.example.org
```
✅ Musíš vidět `Successfully received certificate`.

Automatická obnova potřebuje na chvíli zastavit nginx. Vytvoř hooky:
```bash
mkdir -p /etc/letsencrypt/renewal-hooks/pre /etc/letsencrypt/renewal-hooks/post
```
```bash
printf '#!/bin/sh\ncd /opt/glucobite && docker compose -f deploy/docker-compose.yml --env-file .env stop nginx\n' > /etc/letsencrypt/renewal-hooks/pre/stop-nginx.sh
```
```bash
printf '#!/bin/sh\ncd /opt/glucobite && docker compose -f deploy/docker-compose.yml --env-file .env start nginx\n' > /etc/letsencrypt/renewal-hooks/post/start-nginx.sh
```
```bash
chmod +x /etc/letsencrypt/renewal-hooks/pre/stop-nginx.sh /etc/letsencrypt/renewal-hooks/post/start-nginx.sh
```
(Vyzkoušíš v kroku 7.)

## 5️⃣ Nastavení a spuštění

Dál přesně podle **`deploy/README.md`** (kroky 1–9): `.env` z `.env.example` (vlastní náhodné klíče, `FIRST_ADMIN_EMAIL`,
`PUBLIC_BASE_URL=https://server.example.org`), kopie `deploy/docker-compose.yml` a `deploy/nginx.conf` s tvou doménou,
`assetlinks.json`, spuštění, migrace, instalační kód prvního správce a registrace v appce.

⭐ **Hned po vytvoření `.env` zazálohuj šifrovací klíče** mimo server — postup níž (§ „🔑 Záloha šifrovacích klíčů“).
⛔ Šifrovací klíče už nikdy neměň.

### 🔑 Záloha šifrovacích klíčů (povinně, jednou hned po vytvoření `.env`)

| Klíč v `.env` | Proč je nenahraditelný |
|---|---|
| `CREDENTIALS_ENCRYPTION_KEY` | šifruje uložená přihlášení k cizím službám (Dexcom, LibreLinkUp, Garmin…) — bez něj je server nepřečte |
| `DATA_ENCRYPTION_KEY` | šifruje citlivé uložené přílohy a záznamy (fotky jídel, části logů a reportů) — bez něj jsou nečitelné; prázdný = použije se `CREDENTIALS_ENCRYPTION_KEY` |
| `GARMIN_ENCRYPTION_KEY` (když ho máš) | starší název obecného klíče pro přihlášení (s Garminem věcně nesouvisí); data zašifrovaná dřív bez něj nepřečteš |
| `JWT_SECRET_KEY`, `DB_PASSWORD` | po obnově by se museli všichni znovu přihlásit / databáze by se nepřipojila |

⛔ Šifrovací klíče se **nikdy nerotují ani negenerují znovu** — nový klíč = stará data nejdou přečíst. ⛔ Klíče nikdy do
gitu, chatu ani e-mailu.

1. Na serveru zašifruj kopii `.env` heslem (gpg se na heslo zeptá sám, ⛔ nepiš ho do příkazu):
   ```bash
   gpg --symmetric --cipher-algo AES256 -o ~/glucobite-env-zaloha.gpg /opt/glucobite/.env
   ```
2. Zkontroluj, že jde rozšifrovat a sedí (oba řádky musí vypsat stejný otisk):
   ```bash
   gpg -d ~/glucobite-env-zaloha.gpg | sha256sum
   ```
   ```bash
   sha256sum /opt/glucobite/.env
   ```
3. Na PC si soubor stáhni (`scp root@server.example.org:glucobite-env-zaloha.gpg .`) a ulož ho na **dvě** místa mimo
   server (např. šifrovaný USB disk + správce hesel). Heslo k záloze ulož do správce hesel — bez něj je záloha k ničemu.
4. Ze serveru zálohu smaž:
   ```bash
   rm ~/glucobite-env-zaloha.gpg
   ```
5. Obnova (nový server, ztracený `.env`): soubor zpět na server a rozšifruj ho rovnou s právy jen pro tebe
   (`umask 077` — soubor nevznikne ani na okamžik čitelný pro ostatní):
   ```bash
   (umask 077; gpg -d glucobite-env-zaloha.gpg > /opt/glucobite/.env)
   ```
   a pro jistotu `chmod 600 /opt/glucobite/.env`.

## 6️⃣ Kontrola zvenku

Na svém PC v prohlížeči otevři:
```text
https://server.example.org/api/v1/version-info
```
✅ JSON s verzí. Na serveru zkontroluj, že ven koukají jen 22, 80, 443:
```bash
ss -tlnp
```
✅ `8765` jen na `127.0.0.1`, ⛔ žádné `0.0.0.0:5432`.

## 7️⃣ Zkouška obnovy certifikátu

```bash
certbot renew --dry-run
```
✅ `Congratulations, all simulated renewals succeeded` a GlucoBite pak dál odpovídá (krok 6).

## 8️⃣ Zálohy

- 📦 Plný přenosný balík kdykoli: `bash deploy/stehovani/zabal.sh` (viz [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md)) —
  ⚠️ na chvíli zastaví backend (desítky sekund až minuty).
- 💾 Pravidelně: `pg_dump` + `data/` + offline kopie `.env` (`deploy/README.md` krok 10). Balík ze `zabal.sh` ⛔ nenechávej ležet na VPS.

🔄 **Aktualizace na novou verzi** (⭐ přímo na serveru, nebo sestavení na silném PC pro slabý server) a návrat ke staré verzi: [NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md).

🗓️ **Údržba systému jednou měsíčně** (~10 min): záloha → `apt update` + `apt full-upgrade` (přinese i **Docker**, ten
automatické aktualizace neberou) → restart, je-li potřeba → `python3 deploy/glucobite.py doctor`. Postup krok za krokem:
údržba serveru (na webu), UD-K2. Na VPS se připojuješ doménou
(`ssh root@server.example.org`) — ta se po restartu nemění.

## ⚠️ Pasti

| Past | Co s tím |
|---|---|
| `sshd -T` ukazuje `passwordauthentication yes`, přestože jsi heslo vypnul | `50-cloud-init.conf` vyhrál ⇒ tvůj soubor musí být `01-glucobite.conf` (krok 2, „SSH jen klíčem“) |
| Debian bez automatických aktualizací | `20auto-upgrades` chybí ⇒ `dpkg-reconfigure` a šipkou na `<Yes>` (krok 2) |
| Docker obchází `ufw` | spoléhej na firewall poskytovatele + publikuj jen 80/443 (vzor to tak má) |
| ⛔ dohled (`admin-dashboard`) do internetu | jen přes SSH tunel / VPN |
| jiná doména = jiná adresa v appce a hodinkách | 📱 appka: odhlásit → pole **„Server“** → nová adresa → přihlásit (APK **není nutné** stavět znovu — jen pokud chceš, aby odkaz pro obnovu hesla z e-mailu otevíral appku přímo; ten je vázaný na adresu z buildu). ⌚ Widget a hodinky **sestavit znovu** s novou adresou (`docs/navody/apk-sestaveni/NAVOD.md`; hodinky podle návodu v repu hodinek). Viz `NAVOD-STEHOVANI-SERVERU.md` krok 4 |
| server bez registrace prvního účtu je „otevřený“ | ⛔ nepouštěj do světa, dokud nemáš správce (`deploy/README.md` krok 1 a 9) |
