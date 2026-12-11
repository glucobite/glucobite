# 🚚 Přestěhování serveru GlucoBite (např. VPS → Raspberry Pi / NUC doma) — návod krok za krokem

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Alarmy oficiální aplikace senzoru nech
> během stěhování (a vždy) zapnuté.
> 🧪 **Ověřeno ve Zkušebně** (izolované servery v Dockeru, vymyšlená data): x86 → x86 a **x86 (VPS) → arm64 (Raspberry Pi,
> emulované)** — tabulka hned níž a podrobnosti v „✅ Ověřeno“ na konci.
> Ověřeno ve zkušebním prostředí (izolované servery, emulace arm64), na fyzickém zařízení nevyzkoušeno — ani na skutečném
> VPS, ani na skutečném Raspberry Pi, ani přenos přes `scp` mezi dvěma skutečnými stroji.
> 🧰 Nástroj: `deploy/stehovani/` (`zabal.sh` → `rozbal.sh` → `over.sh`), technický popis v `deploy/stehovani/README.md`.
> 💻 Každý příkaz je na **samostatném řádku**. Obrázky jsou skutečné výpisy ze Zkušebny (jak vznikly: konec návodu).
> 📅 **Stav ke 4. 11. 2026.**
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

`deploy/stehovani/zabal.sh` na starém serveru: `pg_dump -Fc` + `data/` + `.env` (vč. šifrovacích klíčů) + secrety dohledu
+ manifest počtů řádků → jeden soubor `.gbmove` šifrovaný heslem (AES-256) + `.sha256`. Přenos `scp`. Na novém serveru
(postavený kód stejné nebo novější verze, prázdná DB, `build` bez `up`): `rozbal.sh` (kontrola verze, SHA, rozšifrování,
obnova, posun epochy transakcí, `alembic upgrade head`, start) → `over.sh` K1–K6 (health, schéma, počty, rozšifrování polí, alarmové cesty,
přihlášení). Data jsou nezávislá na architektuře (x86 → arm64 🧪 ověřeno v emulaci). Klíče se **nemění**. Návrat:
`start glucobite` na starém. Kód 10 = odmítnuto bez změny.
Přístup telefonu: varianty **A–E** (⭐ Tailscale / VPS + doména / doma + veřejná IP + DDNS + port 443 / Cloudflare
Tunnel / Tailscale Funnel); ⭐ při stěhování nech adresu stejnou — jiná adresa (i port) je pro telefon nový server
(krok 4). Srovnání a zabezpečení: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: Přestěhování serveru GlucoBite na jiný počítač (zabal.sh → rozbal.sh → over.sh)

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

⛔ Do chatu nikdy nevkládej heslo balíku, hesla, obsah `.env`, instalační kód ani klíče — a ⛔ nikdy samotný balík
`.gbmove`. Než pošleš snímek obrazovky, podívej se, že na něm nic takového není.

## ✅ Ověřeno — v kostce

| Cesta | Kde | Výsledek |
|---|---|---|
| x86 → x86 (dva servery) | Zkušebna autora (izolované servery v Dockeru; skript zkoušky není součástí veřejného repa), 4. 11. 2026 | ✅ **14 / 14 kontrol** (vč. odmítnutí starého kódu, špatného hesla a neprázdné DB) |
| **x86 (VPS) → arm64 (Raspberry Pi)** | Zkušebna, nový server běží v emulaci arm64 (QEMU), 4. 11. 2026 | ✅ **prošlo**: `over.sh` „VSE V PORADKU“, počty starý = nový, backend i databáze běží jako `aarch64` |
| skutečný VPS / skutečné Pi / `scp` | — | nevyzkoušeno |

## 🧠 Jak to funguje (30 s)

1. Na **starém** serveru `zabal.sh` udělá **jeden soubor** `glucobite-stehovani-<datum>.gbmove`: databáze, fotky a dokumenty,
   nastavení `.env` **včetně šifrovacích klíčů**, secrety dohledu, seznam „kolik čeho je“ (manifest). Celé je to
   **zašifrované tvým heslem** (AES-256).
2. Soubor přeneseš na **nový** server.
3. `rozbal.sh` ho rozšifruje, zkontroluje, obnoví a spustí; `over.sh` ověří, že nic nechybí, že jdou přečíst zašifrované
   údaje (Dexcom, Libre, Garmin…) a že funguje přihlášení i alarmové cesty.

⭐ **Šifrovací klíče se stěhují, ⛔ nikdy se nemění.** Bez nich by nový server nepřečetl přihlášení k Dexcom / LibreLinkUp
ani zašifrované dokumenty.

⭐ **Na architektuře nezáleží.** Balík obsahuje jen **data**, ne programy. VPS bývá x86 (`x86_64`), Raspberry Pi je arm64
(`aarch64`) — na Pi se GlucoBite **postaví znovu** z kódu a data z balíku do něj sednou.

## 🧾 Než začneš

| Co | Proč |
|---|---|
| ✅ nový server je připravený podle [NAVOD-VPS.md](NAVOD-VPS.md), [NAVOD-RASPBERRY-TAILSCALE.md](NAVOD-RASPBERRY-TAILSCALE.md), [NAVOD-MINIPC-UBUNTU.md](NAVOD-MINIPC-UBUNTU.md) nebo [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md) **do kroku „Stáhni GlucoBite“ / „GlucoBite“** (Docker, git, gnupg, klon repa v `/opt/glucobite`) | nový server potřebuje kód |
| ✅ na novém serveru je kód **stejné nebo novější verze** než na starém | starší kód `rozbal.sh` odmítne |
| ✅ na novém serveru `deploy/docker-compose.yml` a `deploy/nginx.conf` (kopie vzorů, s **novou** adresou) a `.env` | `deploy/README.md` kroky 1–4 |
| 🔑 vymysli **heslo balíku** (≥ 12 znaků, např. 5 náhodných slov) a **zapiš si ho** | bez něj balík nikdo neotevře — ani ty |
| ⏱️ ~30–60 minut (na Raspberry Pi víc kvůli stavbě), během nich server neběží | data se nesmí měnit během stěhování |

⛔ **Nový server ještě nepoužívej** (nespouštěj ho, nevytvářej účty) — `rozbal.sh` chce prázdnou databázi. Když už v ní
něco je, odmítne to a řekne ti, jak dál (`--prepsat-db`).

### 0️⃣ Nový server: jen postavit (nespouštět)

Na **novém** serveru ve složce GlucoBite:
```bash
cd /opt/glucobite
```
Ověř architekturu (jen pro tvou informaci — `x86_64` i `aarch64` jsou v pořádku):
```bash
uname -m
```
Postav GlucoBite (na Raspberry Pi to trvá déle, klidně desítky minut):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env build
```
⛔ Teď **nespouštěj** `up` — to udělá `rozbal.sh` až s daty z balíku.

## 1️⃣ Starý server: zabalit

Přihlas se na **starý** server a jdi do složky GlucoBite:
```bash
cd /opt/glucobite
```
Zabal (backend zůstane zastavený — od teď jdou data jen na nový server):
```bash
bash deploy/stehovani/zabal.sh --nechat-zastaveny
```
Zadej heslo balíku **dvakrát** (při psaní se nic neukazuje — to je správně).

✅ Na konci musíš vidět `OK  HOTOVO:` s cestou k balíku a řádek `SHA-256 baliku:` (červené rámečky):

![Starý server — zabal.sh: kroky 1/8 až 8/8 a HOTOVO](obrazky/ST-1-zabal-hotovo.png)

Poznamenej si **jméno balíku** (např. `glucobite-stehovani-20261104-073338.gbmove`) a prvních pár znaků **SHA-256**.
Řádek `POZOR backend na STAREM serveru zustal ZASTAVENY` je v pořádku — přesně to `--nechat-zastaveny` dělá.

## 2️⃣ Přenést balík

Na svém PC (stáhnout ze starého a nahrát na nový; `stary-server` / `novy-server` nahraď adresami svých serverů):
```bash
scp root@stary-server:/root/glucobite-stehovani-*.gbmove* .
```
```bash
scp glucobite-stehovani-*.gbmove* gb@novy-server:~/
```
(Přenáší se i soubor `.sha256` — podle něj se pozná poškozený přenos.)
⛔ Balík neposílej e-mailem ani do chatu, ⛔ nedávej ho do sdíleného cloudu.

Na **novém** serveru zkontroluj, že balík dorazil celý:
```bash
cd ~
```
```bash
sha256sum -c glucobite-stehovani-*.gbmove.sha256
```
✅ Musíš vidět `… .gbmove: OK`:

![Nový server (Raspberry Pi, aarch64) — balík dorazil, SHA-256 OK](obrazky/ST-2-novy-server-balik.png)

## 3️⃣ Nový server: rozbalit

```bash
cd /opt/glucobite
```
```bash
bash deploy/stehovani/rozbal.sh ~/glucobite-stehovani-*.gbmove
```
(`*` doplní jméno balíku — v domovské složce má být **jen jeden** balík; jinak napiš celé jméno z kroku 1).
Zadej heslo balíku (neukazuje se). Skript projde kroky **1/8 až 8/8** (od 9. 11. 2026 krok 8/8 navíc posune „epochu
transakcí“ — bez toho by telefony po přestěhování tiše neviděly stará ani nová data; vysvětlení v
[obnově po havárii](NAVOD-OBNOVA-PO-HAVARII.md), „🔢 Proč epocha“. Snímek je z doby před touto změnou):

![Nový server — rozbal.sh: kroky 1/8 až 8/8](obrazky/ST-3-rozbal-kroky.png)

Pak sám spustí kontrolu `over.sh`. Na otázku *„E-mail uctu pro zkousku prihlaseni“* zadej svůj e-mail a heslo do
GlucoBite (heslo se neukazuje; nebo jen Enter = přeskočit).
⚠️ Přeskočená zkouška přihlášení (K6) = `over.sh` skončí kódem **2** a **nenapíše** „VSE V PORADKU“ — K1 až K5
prošly, ale přihlášení a alarmové cesty s tokenem ověřené nejsou; přihlas se pak v appce.

✅ Na konci musíš vidět `OK  VSE V PORADKU - server je prestehovany.`:

![Nový server — over.sh: K1 až K6 a VSE V PORADKU](obrazky/ST-4-over-vse-ok.png)

Co `over.sh` zkontroloval:

| Kód | Co | Když selže |
|---|---|---|
| K1 | backend odpovídá (`/api/health`) | `docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite` |
| K2 | databáze je na nejnovějším schématu | spusť `rozbal.sh` znovu s `--prepsat-db` |
| K3 | v klíčových tabulkách nic neubylo | ⛔ server nepoužívej, starý nech běžet (↩️ níž) |
| K4 | zašifrovaná data (Dexcom, Libre, notifikace, soubory) jdou přečíst | špatný klíč v `.env` — ⛔ nic negeneruj, vezmi `.env` z balíku / ze zálohy klíčů |
| K5 | alarmové cesty žijí (bez přihlášení odpoví 401) | jako K1 |
| K6 | přihlášení a alarmové cesty s přihlášením (200) | špatné heslo? zkus znovu: `bash deploy/stehovani/over.sh` |

### Když uvidíš

| Když uvidíš | Znamená to | Co udělat |
|---|---|---|
| `novy server ma STARSI kod` | na novém serveru je starší GlucoBite | `git pull`, postav znovu (krok 0), pak znovu krok 3 (nic se nezměnilo) |
| `databaze noveho serveru NENI prazdna` | na novém serveru už někdo vytvořil účet (nebo jsi rozbalil podruhé) | nic se nezměnilo, server běží dál. Pokud ho chceš přepsat balíkem: znovu s `--prepsat-db` (stará DB se uloží jako pojistka) |
| `rozsifrovani selhalo` | špatné heslo nebo poškozený soubor | zkontroluj heslo; přenes balík znovu (krok 2) |
| `SHA-256 baliku nesedi` | soubor se při přenosu poškodil | přenes balík znovu |
| `CHYBA … NEJDE rozsifrovat` | šifrovací klíč v `.env` nesedí | ⛔ nic negeneruj nové; použij `.env` z balíku / ze zálohy klíčů ([NAVOD-VPS.md](NAVOD-VPS.md), § „🔑 Záloha šifrovacích klíčů“) |

Takhle vypadá odmítnutí, když balík rozbalíš podruhé (návratový kód `10` = odmítnuto, nic se nezměnilo):

![Nový server — odmítnutí: databáze NENÍ prázdná](obrazky/ST-5-odmitnuti-neprazdna-db.png)

## 4️⃣ Nová adresa

Pokud se adresa mění (např. `https://server.example.org` → `https://glucobite.xxxx.ts.net`):

1. V `.env` na novém serveru přepiš `PUBLIC_BASE_URL` (a případně `ALLOWED_ORIGINS`), pak restart:
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d
```
2. 📱 V appce: odhlásit → na přihlašovací obrazovce pole **„Server“** → nová adresa → přihlásit.
3. ⌚ Widget: adresa je zapečená při buildu ⇒ **sestav nový widget** s novou `GB_API_BASE_URL`.
4. 🔗 `deploy/nginx/public/assetlinks.json` — stejný (je vázaný na appku, ne na adresu).
   ⚠️ Ale **odkaz pro obnovu hesla z e-mailu** (App Link) má adresu zapečenou v APK při sestavení ⇒ se starým APK
   se odkaz na nové adrese otevře v prohlížeči / přes záložní `glucobite://`, ne přímo v appce. Chceš-li to přímo,
   sestav APK s novou adresou (`docs/navody/apk-sestaveni/NAVOD.md`). Na přihlášení, synchronizaci a alarmy to vliv nemá.

## 5️⃣ Úklid (až nový server pár dní běží)

1. Starý server: `docker compose -f deploy/docker-compose.yml --env-file .env down` (data tam ještě nech pár dní jako
   zálohu), pak server zrušit / smazat disk.
2. Balík `.gbmove` smaž ze všech míst (starý server, PC, nový server — obsahuje klíče a zdravotní data):
```bash
rm ~/glucobite-stehovani-*.gbmove ~/glucobite-stehovani-*.gbmove.sha256
```
3. 🧹 Na **novém** serveru smaž **nešifrované pojistky**, které `rozbal.sh` vypsal na konci (starý `.env` s klíči,
   dumpy databáze, data, secrety dohledu — `*.pred-stehovanim-*`). Až nový server běží a `over.sh` hlásí
   „VSE V PORADKU“, smaž přesně ty cesty, které `rozbal.sh` vypsal (příklad pro výchozí složku pojistek):
   ```bash
   ls -1d ~/.local/state/glucobite-stehovani/pred-stehovanim-*
   ```
   ```bash
   rm -rf ~/.local/state/glucobite-stehovani/pred-stehovanim-*
   ```
   Stejně tak `.env.pred-stehovanim-*` vedle `.env` a `glucobite-dashboard.pred-stehovanim-*` vedle secretů dohledu.
4. 💾 Nastav zálohy na novém serveru (`deploy/README.md` krok 10).

## ↩️ Když se něco pokazí (návrat na starý server)

Starý server máš pořád — data na něm zůstala. Spusť na něm backend zpět:
```bash
cd /opt/glucobite
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env start glucobite
```
Ověř, že běží (`glucobite` musí být `Up`):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env ps --format 'table {{.Service}}\t{{.Status}}'
```

![Starý server — návrat: backend znovu běží](obrazky/ST-6-navrat-stary-server.png)

Pak:
1. 📱 appku nech (nebo vrať) na **staré** adrese,
2. nový server zastav, ať se data nerozdvojují:
```bash
docker compose -f deploy/docker-compose.yml --env-file .env stop
```
3. ⚠️ Data, která mezitím přišla na **nový** server, se tím na starý **nevrátí**. Když nový server už běžel déle a chceš
   to zkusit znovu, zabal **nejnovější** stav (krok 1 na tom serveru, kde jsou nejnovější data).

## ⚠️ Pasti

| Past | Co s tím |
|---|---|
| `DATABASE_URL` v `.env` starého serveru má jiné jméno uživatele / DB / hosta, než nový compose | `rozbal.sh` zastaví s hláškou. Sjednoť `DATABASE_URL` (uživatel `glucobite`, DB `glucobite`, host = jméno DB služby, ve vzoru `glucobite_db`) |
| Raspberry Pi | obraz se na Pi **staví znovu** (krok 0) — balík obrazy nepřenáší, jen data; 💡 sestavit jde i na silném PC ([NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md)). ⛔ 32bitový systém (`armv7l`) nepojede |
| málo místa na disku | balík ≈ velikost DB + fotek; `rozbal.sh` ho rozbalí do dočasné složky (nastav `GB_WORK_DIR` na větší disk) |
| nový server už jsi spustil a vytvořil v něm účet | `rozbal.sh` odmítne (`NENI prazdna`) — buď `--prepsat-db`, nebo smaž jeho data |
| ⛔ `scripts/restore.sh` | ⛔ nepoužívat — tenhle postup je samostatný |
| starý server už **není** (umřel, nemáš balík) | [NAVOD-OBNOVA-PO-HAVARII.md](NAVOD-OBNOVA-PO-HAVARII.md) — obnova z denní zálohy |

## ✅ Ověřeno (Zkušebna)

### C) Stěhovací balík po havárii + synchronizace telefonu — 9. 11. 2026

🧪 Starý server nainstalovaný podle `deploy/README.md`, `zabal.sh`, starý server **smazaný**, nový server jen z balíku
(`rozbal.sh` s novým krokem epochy): přihlášení, počty, fotka jídla, rozšifrování Dexcom / LibreLinkUp, a hlavně
synchronizace jako telefon — nová appka 288 z 288 glykémií, appka s pamětí ze starého serveru vidí nový záznam.
Bez kroku epochy (ruční obnova téže zálohy) nová appka 0 z 288 a nový záznam neviditelný — podrobně
[NAVOD-OBNOVA-PO-HAVARII.md](NAVOD-OBNOVA-PO-HAVARII.md), „✅ Ověřeno“. ⚠️ Běhy A) a B) níž (4. 11.) synchronizaci
telefonu s pamětí neověřovaly — tahle chyba v nich nebyla vidět.

### A) x86 → x86 — zkouška ve Zkušebně autora

🧪 **4. 11. 2026, 07:40** — Docker Desktop na PC, dva izolované projekty `glucobite-zkusebna-st-zdroj` →
`glucobite-zkusebna-st-cil`, síť bez internetu, ⛔ žádný port, vymyšlené klíče (každý server jiné) a vymyšlená data.
**Chyb: 0 ze 14 kontrol.**

| Krok | Co | Výsledek |
|---|---|---|
| Z1 | starý server: backend **1.54.0**, schéma **0107**, seed (vymyšlení pacienti) + šifrovaná data (Dexcom, Libre, 3 notifikace, 1 soubor) | ✅ |
| Z2 | `zabal.sh --nechat-zastaveny` ⇒ balík; v balíku není čitelný žádný klíč | ✅ |
| Z3 | `rozbal.sh` se **starším kódem** (obraz Zkušebny 1.52.0) ⇒ odmítnuto (kód 10), `.env` nového serveru beze změny | ✅ |
| Z4 | `rozbal.sh` se **špatným heslem** ⇒ odmítnuto (kód 1) | ✅ |
| Z5 | `rozbal.sh` na prázdný nový server ⇒ počty řádků všech tabulek = manifest, `over.sh` vše OK; klíčové počty starý = nový (users 3, glucose_readings 9 557, insulin_doses 204, meal_events 134, notification_log 3) | ✅ |
| Z5c | ve výstupu nástroje není žádný klíč, heslo ani heslo balíku | ✅ |
| Z6 | znovu bez `--prepsat-db` ⇒ odmítnuto (kód 10, „NENI prazdna“), nový server běží dál | ✅ |
| Z7 | `--prepsat-db` ⇒ pojistka staré DB + obnova + `over.sh` vše OK | ✅ |

### B) x86 (VPS) → arm64 (Raspberry Pi) — zkouška ve Zkušebně autora

🧪 **4. 11. 2026** — „starý server“ = kontejner `stary-server` (linux/amd64), „nový server“ = kontejner `novy-server`
(linux/**arm64**, emulace QEMU `tonistiigi/binfmt` — jako Raspberry Pi 4/5 s 64bitovým systémem). GlucoBite na novém
serveru postavený znovu pro arm64 z téhož kódu. Oba servery v izolovaných projektech Zkušebny, ⛔ žádný port, vymyšlené
klíče a data. Příkazy a hesla zadané v terminálu jako u člověka (heslo bez echa).

| Krok | Co | Výsledek |
|---|---|---|
| B0 | emulace arm64 v Dockeru (`uname -m` v kontejneru = `aarch64`) | ✅ |
| B1 | nový server: GlucoBite **postavený pro arm64** z téhož kódu (backend 1.54.0, všechny balíčky mají arm64 verzi) | ✅ |
| B2 | starý server (x86_64): vymyšlení pacienti + šifrovaná data (Dexcom 1, Libre 1, 3 notifikace, 1 soubor), `zabal.sh --nechat-zastaveny` ⇒ balík 792 kB, heslo zadané 2× bez echa | ✅ (obr. ST-1) |
| B3 | přenos balíku + `sha256sum -c` na novém serveru = OK | ✅ (obr. ST-2) |
| B4 | `rozbal.sh` na arm64: kroky 1/8–8/8, počty řádků **všech 72 tabulek** = manifest, `alembic upgrade head`, start | ✅ (obr. ST-3) |
| B5 | `over.sh`: zdraví 200, schéma 0107 = head, klíčové tabulky stejné (users 3, glucose_readings 9 581, insulin_doses 204, meal_events 134, notification_log 3), **šifrovaná pole 10/10 a soubor 1/1 rozšifrovány na arm64**, alarmové cesty 401 bez přihlášení, přihlášení 200 a alarmové cesty s tokenem 200 ⇒ „VSE V PORADKU“ | ✅ (obr. ST-4) |
| B6 | backend i databáze nového serveru běží jako `aarch64` | ✅ |
| B7 | druhé `rozbal.sh` bez `--prepsat-db` ⇒ odmítnuto (kód 10, „NENI prazdna“), nic se nezměnilo | ✅ (obr. ST-5) |
| B8 | návrat: na starém serveru `start glucobite` ⇒ backend znovu `Up` | ✅ (obr. ST-6) |
| B9 | v žádném záznamu terminálu není heslo balíku, heslo správce, heslo DB ani šifrovací klíč (13 hodnot zkontrolováno) | ✅ |

**Nevyzkoušeno:** skutečný VPS, skutečné Raspberry Pi (emulace je pomalejší, ale chová se stejně jako arm64 procesor),
přenos přes `scp`, stěhování mezi různými doménami, jiné rozložení repa (compose v docker/).

### 📸 Jak vznikly obrázky

Obrázky `obrazky/ST-1` až `ST-6` jsou **skutečné výpisy** běhu B): skript Zkušebny autora (není součástí veřejného repa)
pustí příkazy v terminálu obou serverů (program `expect`), zaznamená výstup beze
změny a `terminal_png.py` ho vykreslí jako okno terminálu (HTML + Chrome bez okna). Přidané jsou jen barvy výzvy
`root@…#` a červené rámečky kolem důležitých řádků. Jména `stary-server` / `novy-server`, e-mail
`admin@zkusebna.example.com` a všechna data jsou vymyšlená.
