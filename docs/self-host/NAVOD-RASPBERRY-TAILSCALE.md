# 🅱️ GlucoBite na Raspberry Pi doma přes Tailscale — návod krok za krokem

> 📅 **Stav ke 24. 11. 2026.** Programy (Raspberry Pi OS, Docker, Tailscale) se vyvíjejí — princip zůstává.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> ✅ **Raspberry Pi Imager postup — ověřeno majitelem 4. 11. 2026 (snímky)** — nahrání systému na kartu, viz „🖼️ Imager krok za krokem“.
> 🧪 **Skutečné Raspberry Pi 3 B+ (1 GB), 4. 11. 2026:** kroky 1, 2 a 5 prošly celé (aktualizace, Docker, kód, `install`,
> sestavení **přímo na Pi**, spuštění, migrace, HTTPS, první správce, aktualizace způsobem A i B, restart) — výsledky a
> snímky v části „🧪 Zkouška na Pi 3 B+“. ✅ **24. 11. 2026 na stejném Pi 3 B+:** Tailscale (krok 3) včetně přihlášení,
> certifikát `tailscale cert` a jeho obnova cronem (krok 4), telefon s Androidem doma i na mobilních datech (krok 6)
> a aktualizace příkazem `glucobite.py update`. Pi 4 a Pi 5 jsme na skutečném kusu nevyzkoušeli.
> 🔎 Všechny Python balíčky backendu a dohledu mají hotové arm64 verze
> (`pip install --dry-run --only-binary=:all: --platform manylinux2014_aarch64` nad požadavky backendu a dohledu).
> 🧪 **4. 11. 2026 ve Zkušebně (emulace arm64):** GlucoBite se pro arm64 postaví z téhož kódu a **přestěhování z x86 VPS
> na arm64** prošlo celé (balík → obnova → kontrola `over.sh`) —
> [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md), „✅ Ověřeno“ B). Skutečné Pi to nenahrazuje.
> 💻 Každý příkaz je na **samostatném řádku**.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

Pi 5 / Pi 4 se **4 GB** (⭐) nebo 8 GB (GlucoBite ~0,55 GB v klidu, měřeno 4. 11. 2026; 2 GB nevyzkoušeno), **64bit** Raspberry Pi OS Lite nebo Ubuntu Server arm64, root na **SSD** (NVMe HAT na Pi 5
/ USB 3 na Pi 4), headless — SSH zapnuté v Imageru (OS customisation). Žádný BIOS: po návratu proudu Pi naběhne samo.
Docker přes `get.docker.com`, Tailscale + `tailscale cert` ([NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)), pak
`deploy/README.md` / stejný postup jako [mini PC](NAVOD-MINIPC-UBUNTU.md) krok 7 — backend se staví nativně pro
`aarch64` (pomalejší build). Obecně: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md).
⚠️ Pi OS (Debian) nemá po instalaci `unattended-upgrades` zapnuté a `dpkg-reconfigure` má default `<No>` (🧪 Debian 13);
SSH po Tailscale přes `gb@glucobite.xxxx.ts.net` (LAN IP / `.local` nestálé); měsíčně `apt full-upgrade` + `needrestart -b -k`.
🧪 Pi 3 B+ 1 GB (Pi OS Lite 64bit = Debian 13, SD karta, Wi-Fi): build na Pi **22 min** bez OOM (špička ~0,47 GB),
v klidu celý systém ~0,54 GB z 0,9 GB, swap = **zram** (Pi OS), `docker stats` ukazuje `0B` (kernel `cgroup_disable=memory`),
restart → HTTP 200 za ~2,5 min; dohled: `service-key` musí číst UID 10001 (`chown 10001:$(id -g)` + `chmod 640`).
Zálohy na USB flashku, méně zápisů na SD, přechod SD → SSD: [NAVOD-ZALOHA-USB-A-SD.md](NAVOD-ZALOHA-USB-A-SD.md).
Přístup telefonu: varianty **A–E** (⭐ Tailscale / VPS + doména / doma + veřejná IP + DDNS + port 443 / Cloudflare
Tunnel / Tailscale Funnel); tenhle návod = A — srovnání a zabezpečení: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: GlucoBite na Raspberry Pi doma přes Tailscale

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

## 🧭 Jak se k serveru dostane telefon (možnosti, zkráceně)

Tenhle návod staví variantu **A** ⭐ (Raspberry doma + Tailscale). C–E jdou na Raspberry taky, tenhle návod je ale krok za krokem nepopisuje.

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

## 🧠 Jak to funguje (30 s)

Raspberry Pi stojí doma. Do internetu **nic neotevíráš** (dřívější přesměrování portů na routeru a přístup přes IPv6 zkontroluj) (žádné porty na routeru). Raspberry i tvůj telefon jsou v soukromé
síti **Tailscale** („tailnet“). Appka mluví se serverem na adrese `https://glucobite.<tvuj-tailnet>.ts.net` — doma, v práci
i na mobilních datech, **když v telefonu běží aplikace Tailscale**.

| ✅ Funguje | ⚠️ Jinak než na VPS |
|---|---|
| appka, pollery Dexcom / Libre (server má odchozí internet), e-maily ven | 🩺 odkaz pro lékaře neotevře nikdo mimo tailnet ⇒ posílej **PDF** |
| zálohy, stěhování z VPS na Pi i zpět (`deploy/stehovani/`, [návod](NAVOD-STEHOVANI-SERVERU.md); x86 → arm64 🧪 ověřeno v emulaci) | 📧 odkazy v e-mailech (reset hesla) jen na zařízení v tailnetu ⇒ použij **ruční kód** |
| | ⌚ hodinky přes Tailscale nevyzkoušeny (jdou přes Garmin Connect v telefonu) |
| | 📱 Tailscale vypnutý = appka server nevidí |

## 🧾 Co budeš potřebovat

| Co | Pozn. |
|---|---|
| **Raspberry Pi 5** nebo Pi 4 — ⭐ **4 GB** stačí, 8 GB když na něm poběží i jiné věci | ⚠️ Pi 3 B+ = levný start, bez rezervy — viz tabulka níž |
| **USB SSD** (Pi 4/5) nebo NVMe HAT (Pi 5), ≥ 64 GB | ⛔ databáze na SD kartě — karta se opotřebí |
| zdroj k Pi (oficiální: ⭐ **Pi 5 = 27W USB-C**, Pi 4 = 3A USB-C), ⭐ **síťový kabel do routeru** | ⚠️ Pi 5 se slabším 3A zdrojem dá USB disku jen 600 mA a z USB ve výchozím stavu nenastartuje (viz „Spouštění ze SSD“); ⭐ kabel je lepší než Wi-Fi — viz „🔌 Kabel, ne Wi-Fi“ |
| účet **Tailscale** (plán Personal zdarma — 🔎 ověřeno 4. 11. 2026, [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)) | |
| ⭐ **64bitový** Raspberry Pi OS Lite (nebo Ubuntu Server arm64) | ⛔ 32bit nepojede (GlucoBite potřebuje 64bitový systém) |
| na první nastavení: PC se čtečkou / USB adaptérem pro SSD | monitor a klávesnice k Pi **nejsou potřeba** |

| Model | Verdikt |
|---|---|
| ⭐ **Pi 5, 4 GB nebo 8 GB** | doporučeno — rychlejší build, NVMe přímo přes M.2 HAT+; spouštění z USB disku ⭐ jen s oficiálním **27W** zdrojem (podle dokumentace Raspberry Pi; na Pi 5 nevyzkoušeno) |
| **Pi 4, 4 GB nebo 8 GB** | jde — SSD přes **USB 3** (modrý port); 8 GB stojí skoro jako Pi 5, proto spíš ne |
| ⚠️ **Pi 3 B+ (1 GB)** | **💰 levný start, bez rezervy** — pro jednoho uživatele pojede; při dalším rozšiřování aplikace nebo víc lidech najednou už je **na hraně** — 🧪 4. 11. 2026 **běží** (Pi OS Lite 64bit, SD karta, Wi-Fi): sestavení přímo na Pi 22 min bez pádu, v klidu celý systém ~0,54 GB z 0,9 GB, s dohledem ~0,5 GB + ~0,1 GB ve swapu (zram). Volné paměti zbývá jen ~0,35–0,4 GB, SD karta a Wi-Fi ⇒ bez rezervy. Podrobně „🧪 Zkouška na Pi 3 B+“ |
| ⛔ **Pi 3 Model B (bez +), Pi 2, Zero** | nedoporučeno, nevyzkoušeno; Pi 3 B má stejně 1 GB a pomalejší síť, Pi 2 a Zero mají ještě méně výkonu (většinou ani 64 bitů nebo 1 GB) |

## 🍓 Raspberry nemá BIOS (a co místo něj)

✅ **Nic jako BIOS u mini PC se na Raspberry neřeší.** Raspberry nemá vypínač — když do něj přijde proud, **samo naběhne**.
Po výpadku proudu se tedy zapne samo, bez jakéhokoli nastavení.

Místo BIOSu se všechno nastaví **předem na PC** v programu **Raspberry Pi Imager** (`raspberrypi.com/software`):

Shrnutí (podrobně se snímky hned níž):

| Krok v Imageru (názvy se liší podle verze) | Co zvolit | Proč |
|---|---|---|
| **Zařízení** (*Device*) | Raspberry Pi 5 (nebo 4) | |
| **OS** | *Raspberry Pi OS (other)* → **Raspberry Pi OS Lite (64-bit)** | ⛔ ne 32-bit, ne „Full“ s plochou (grafika není potřeba) |
| **SD karta** (*Storage*) | **SSD** (připojené k PC přes USB adaptér) — ⚠️ zkontroluj velikost disku | ⛔ databáze na SD kartě; ⛔ omylem vybraný jiný disk se celý smaže |
| Přizpůsobení → **Název počítače** | `glucobite` | jméno v síti |
| → **Lokalizace** | `Prague (Czechia)`, `Europe/Prague`, klávesnice `cz` | časy v logu, správná země pro Wi-Fi |
| → **Uživatel** | uživatel `gb`, dlouhé heslo ze **správce hesel** | ⛔ ne `pi` / jednoduché heslo |
| → **Wi-Fi** | ⭐ **nevyplňovat** — připoj Pi **kabelem** do routeru | kabel je pro server spolehlivější |
| → **Vzdálený přístup (SSH)** | ✅ zapnout, ⭐ **jen ověření veřejným klíčem** | bez SSH se k Pi nedostaneš (nemá monitor) |
| → **Raspberry Pi Connect** | nech **vypnuté** | není potřeba, přístup je přes SSH a Tailscale |

## 🔌 Kabel, ne Wi-Fi

⭐ **Připoj Raspberry do routeru síťovým kabelem (Ethernet).** Wi-Fi funguje, ale pro server je kabel jasně lepší:

| | ⭐ Kabel | Wi-Fi |
|---|---|---|
| stabilita | spojení drží | výpadky při rušení, po restartu routeru, na větší vzdálenost |
| rychlost | plná | nižší, kolísá |
| alarmy a data v telefonu | ✅ server je dostupný | ⚠️ když Pi vypadne z Wi-Fi, appka server nevidí a nedostává data ani alarmy ze serveru |

📸 Snímky níž ukazují vyplněnou Wi-Fi jen proto, že zkouška proběhla přes Wi-Fi. **Máš-li kabel, Wi-Fi nevyplňuj.**

Když kabel opravdu nejde:

- Zvol v Lokalizaci **Prague (Czechia)** — Imager podle toho nastaví i **zemi pro Wi-Fi (CZ)**. Ve starších verzích
  Imageru je to samostatné pole *Wireless LAN country* → vyber `CZ`. Špatná země = Wi-Fi nemusí vůbec naběhnout.
- **Pi 3 Model B** umí jen **2,4 GHz** Wi-Fi. **Pi 3 Model B+**, **Pi 4** a **Pi 5** umí **2,4 i 5 GHz**
  (🔎 podle oficiální dokumentace Raspberry Pi). Má-li router pro každé pásmo jinou síť, vyber pro Pi 3 B tu 2,4 GHz.
- Název sítě (SSID) a heslo opiš přesně — záleží na velkých a malých písmenech.

## 🖼️ Imager krok za krokem

📸 Snímky jsou z **Raspberry Pi Imager 2.0** při zkoušce na **Raspberry Pi 3** (4. 11. 2026). Pro **Pi 4 / Pi 5** je postup
**úplně stejný** — liší se jen volba zařízení v kroku 1. Červený rámeček = kam kliknout nebo co vyplnit.

0. Na PC (Windows) stáhni a nainstaluj **Raspberry Pi Imager** z `raspberrypi.com/software`. Připoj SSD přes USB adaptér
   (při zkoušce SD karta ve čtečce) a Imager spusť.

**1. Zařízení** — vyber svůj model (**Raspberry Pi 5** nebo **Raspberry Pi 4**; na snímku zkušební Pi 3) → **DALŠÍ**.

![Výběr zařízení v Raspberry Pi Imageru](obrazky/RPI-01-vyber-zarizeni.png)

**2. OS** — sjeď v seznamu níž a klikni na **Raspberry Pi OS (other)**.

![Výběr Raspberry Pi OS (other)](obrazky/RPI-02-os-other.png)

**3.** Vyber **Raspberry Pi OS Lite (64-bit)** → **DALŠÍ**. ⛔ ne *Full*, ⛔ ne *32-bit* / *Legacy*.

![Raspberry Pi OS Lite (64-bit)](obrazky/RPI-03-os-lite-64bit.png)

**4. SD karta (úložiště)** — vyber disk, na který se systém zapíše → **DALŠÍ**. Krok se jmenuje „SD karta“, i když zapisuješ na SSD.
⚠️ **Zkontroluj velikost** (třeba 250 GB u SSD, 32 GB u karty) a jméno — **všechno na vybraném disku se smaže**.
Nech zaškrtnuté **Skrýt systémové disky**. Nevidíš-li disk, odpoj a připoj ho znovu.

![Výběr úložiště — zkontroluj velikost](obrazky/RPI-04-vyber-karty.png)

**5. Přizpůsobení: Název počítače** — napiš `glucobite` (na snímku zkušební `glucobite-pi3`) → **DALŠÍ**.
⛔ Tlačítko **PŘESKOČIT PŘIZPŮSOBENÍ** nemačkej — přeskočil bys i uživatele a SSH a k Pi by ses nedostal.

![Název počítače](obrazky/RPI-05-nazev-pocitace.png)

**6. Lokalizace** — Hlavní město **Prague (Czechia)**, Časové pásmo **Europe/Prague**, Rozložení klávesnice **cz** → **DALŠÍ**.

![Lokalizace: Praha, Europe/Prague, cz](obrazky/RPI-06-lokalizace.png)

**7. Uživatel** — uživatelské jméno `gb`, heslo dlouhé a náhodné, ⭐ **vygeneruj a ulož ho ve správci hesel**
(např. Bitwarden, KeePassXC). Heslo napiš dvakrát → **DALŠÍ**. Heslo budeš potřebovat pro `sudo` na Pi.

![Uživatel a heslo](obrazky/RPI-07-uzivatel-heslo.png)

**8. Wi-Fi** — ⭐ **s kabelem nech pole prázdná** a dej **DALŠÍ** (název tlačítka se liší podle verze Imageru). Jen bez kabelu vyplň název sítě
(SSID) a heslo — viz „🔌 Kabel, ne Wi-Fi“ výš. Na snímku zkušební vyplnění.

![Wi-Fi — jen když nemáš kabel](obrazky/RPI-08-wifi.png)

**9. Vzdálený přístup (SSH)** — zapni **Povolit SSH** a zvol **Použít ověření veřejným klíčem**. Do pole vlož svůj
**veřejný klíč** (řádek `ssh-ed25519 …`, viz rámeček níž) nebo ho vyber tlačítkem **PROCHÁZET** (soubor končící `.pub`).
Imager pak ukáže „1 SSH klíč nastaven“ → **DALŠÍ**.

![SSH jen s veřejným klíčem](obrazky/RPI-09-ssh-verejny-klic.png)

> 🔑 **Co je veřejný klíč a jak ho na Windows vytvořit**
>
> SSH klíč je dvojice souborů: **soukromý klíč** (zůstane jen na tvém PC, ⛔ nikomu ho nedávej) a **veřejný klíč**
> (soubor `.pub`, ten můžeš dát kamkoli). Pi si zapamatuje veřejný klíč a pustí dovnitř jen počítač, který má
> odpovídající soukromý klíč. Je to bezpečnější než heslo — nedá se uhodnout.
>
> 1. Na PC otevři **PowerShell** (Start → napiš `PowerShell`).
> 2. Spusť (jednou; máš-li už klíč `id_ed25519`, nepřepisuj ho):
>    ```powershell
>    ssh-keygen -t ed25519
>    ```
>    Na otázku na umístění souboru dej **Enter**. Pak zadej **passphrase** (heslo ke klíči, ⭐ ulož ve správci hesel).
> 3. Vypiš veřejný klíč:
>    ```powershell
>    Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub
>    ```
>    Zkopíruj **celý jeden řádek** začínající `ssh-ed25519` a vlož ho do Imageru.
>    ⛔ Nikdy nevkládej soubor **bez** `.pub` — to je soukromý klíč.

**10. Raspberry Pi Connect** — nech **vypnuté** → **DALŠÍ**.

![Raspberry Pi Connect vypnuto](obrazky/RPI-10-pi-connect-vypnuto.png)

**11. Zápis obrazu** — zkontroluj souhrn (zařízení, *Raspberry Pi OS Lite (64-bit)*, správný disk) → **ZAPSAT**.
S kabelem v seznamu nebude „Wi-Fi nastavena“.

![Souhrn a ZAPSAT](obrazky/RPI-11-souhrn-zapsat.png)

**12.** Imager varuje, že disk smaže. Jsi-li si jistý diskem, klikni **ROZUMÍM, VYMAZAT A ZAPSAT**.
Windows se může zeptat na povolení změn — potvrď.

![Potvrzení vymazání disku](obrazky/RPI-12-potvrzeni-vymazani.png)

**13.** Probíhá zápis a kontrola (několik minut). ⛔ Disk během zápisu neodpojuj.

![Probíhá zápis](obrazky/RPI-13-zapisovani.png)

**14. Zápis kompletní!** — disk je vysunutý, můžeš ho odpojit → **DOKONČIT**. Pokud Windows nabídne
„naformátovat disk“, ⛔ **zruš** (Windows jen nerozumí linuxovému oddílu). Pokračuj krokem 1️⃣ níž.

![Zápis kompletní](obrazky/RPI-14-hotovo.png)

💡 **Spouštění ze SSD (bez SD karty)** — podle oficiální dokumentace Raspberry Pi
(https://www.raspberrypi.com/documentation/computers/raspberry-pi.html, načteno 9. 11. 2026); ℹ️ **na skutečném Pi 4 ani
Pi 5 u nás neověřeno** (zkoušeno jen Pi 3 B+ ze SD karty):

| | Pi 4 | Pi 5 |
|---|---|---|
| ⚡ Zdroj | oficiální **3A USB-C** zdroj pro Pi 4 | ⭐ oficiální **27W USB-C** zdroj (5 V / 5 A). Se zdrojem jen **3 A** Pi sice naběhne, ale USB zařízením (tvůj SSD!) dá jen **600 mA** místo 1,6 A |
| 💾 Start z **USB** SSD | z výroby ano (USB je v pořadí startu); ⚠️ **rané kusy Pi 4** můžou potřebovat aktualizaci bootloaderu: jednou nahraj Imagerem na SD kartu *Misc utility images → Bootloader → USB Boot*, nech Pi naběhnout, kartu vytáhni | ⚠️ se zdrojem 3 A je start z USB **ve výchozím stavu vypnutý** ⇒ kup 27W zdroj (doporučeno). Nouzově jde zapnout řádkem `usb_max_current_enable=1` v `/boot/firmware/config.txt`, ale ⛔ slabý zdroj pak SSD nemusí utáhnout |
| 💾 Start z **NVMe** (M.2 HAT+) | — | `sudo raspi-config` → *Advanced Options → Boot Order* → volba, která obsahuje **NVMe** (jen když nenaběhne samo) |

## 1️⃣ Systém na SSD

1. Na PC v **Raspberry Pi Imager** zapiš systém na **SSD** podle „🖼️ Imager krok za krokem“ výš.
2. SSD připoj k Pi (NVMe do HAT / USB 3 do modrého portu), ⭐ zapoj **kabel do routeru** a nakonec napájení.
3. Počkej ~2 minuty (první start). Na PC se přihlas (SSH, viz [mini PC návod](NAVOD-MINIPC-UBUNTU.md) „Ubuntu Server nemá plochu“ — u Pi je to stejné):
```bash
ssh gb@glucobite.local
```
Při prvním připojení odpověz `yes`. Ptá-li se na *passphrase*, zadej heslo ke klíči (ne heslo uživatele `gb`).
ℹ️ Jméno `glucobite.local` funguje jen **doma** a ne v každé síti. Když ho PC nenajde, použij místní adresu Pi
(router ji ukáže v seznamu připojených zařízení, např. `192.0.2.20`) — ta se ale po restartu může změnit. Proto po
kroku 3 (Tailscale) přejdi ⭐ na jméno z Tailscale `ssh gb@glucobite.xxxx.ts.net`.
Ověř 64 bitů:
```bash
uname -m
```
✅ Musíš vidět `aarch64`. ⛔ `armv7l` = špatný systém, nainstaluj 64bitový.

📸 Takhle vypadalo první přihlášení na zkušebním Pi 3 B+ (jméno `glucobite-pi3`; ty máš `glucobite`). Červeně: otázka,
na kterou odpovíš `yes`, a `aarch64`:

![První přihlášení k Raspberry Pi přes ssh](obrazky/RPI-T01-prvni-prihlaseni.png)

Aktualizace:
```bash
sudo apt update
```
```bash
sudo apt -y upgrade
```
🧪 Na čerstvém systému (4. 11. 2026) se aktualizovalo 27 balíčků, trvalo to ~2 min. Když spustíš oba příkazy znovu,
uvidíš, že je vše aktuální:

![apt update a upgrade — vše aktuální](obrazky/RPI-T02-aktualizace-systemu.png)

⚠️ **Automatické bezpečnostní aktualizace po instalaci zapnuté NEJSOU.** Raspberry Pi OS je postavený na Debianu a
🧪 čistý Debian 13 je po instalaci nemá (zkouška 19. 11. 2026); ani samotná instalace balíčku je nezapne. Udělej proto
všechny tři kroky:
```bash
sudo apt -y install unattended-upgrades
```
```bash
sudo dpkg-reconfigure -plow unattended-upgrades
```
Objeví se modré okno *„Automatically download and install stable updates?“* a **předvybrané je `<No>`**.
⚠️ Samotný Enter aktualizace **nezapne**. Přesuň se **šipkou doleva na `<Yes>`** a teprve pak dej Enter.
Kontrola (⭐ povinná):
```bash
cat /etc/apt/apt.conf.d/20auto-upgrades
```
✅ Musíš vidět dva řádky končící `"1";` (`Update-Package-Lists` a `Unattended-Upgrade`).
⛔ `No such file or directory` = aktualizace zapnuté **nejsou** ⇒ `dpkg-reconfigure` znovu a tentokrát `<Yes>`.

🧪 Ověřeno na Debianu 13 (obrázky `UD-15`–`UD-19` v údržbě serveru (na webu stránka „Údržba serveru“)) a 24. 11. 2026
na Raspberry Pi OS (Pi 3 B+): dva řádky `"1";` v `20auto-upgrades`. Automatické aktualizace berou jen bezpečnostní opravy
Debianu — **Docker, Tailscale, jádro a firmware Raspberry Pi** přijdou až s ruční měsíční údržbou (krok 6b níž).

## 2️⃣ Docker

```bash
curl -fsSL https://get.docker.com -o get-docker.sh
```
```bash
sudo sh get-docker.sh
```
```bash
sudo usermod -aG docker gb
```
Odhlas se a znovu přihlas, pak:
```bash
docker compose version
```
✅ `Docker Compose version v2…` nebo novější (při zkoušce `v5.7.0`). Zkouška, že Docker opravdu funguje (stáhne malý
zkušební obraz):
```bash
docker run --rm hello-world
```
✅ `Hello from Docker!` 🧪 Instalace Dockeru na Pi 3 B+ trvala ~2 min 40 s.

![Docker na Raspberry Pi funguje](obrazky/RPI-T03-docker-funguje.png)

```bash
sudo apt -y install git gnupg
```

## 3️⃣ Tailscale na Raspberry

⭐ Podrobně, s obrázky a řešením potíží: **[NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)** kroky 1–3 (na Pi stejné jako
na mini PC). V kostce:

1. `curl -fsSL https://tailscale.com/install.sh -o install-tailscale.sh` a `sudo sh install-tailscale.sh`,
2. `sudo tailscale up` → otevři vypsaný odkaz, přihlas se → `tailscale status` ukazuje `glucobite` s `100.x.y.z`,
3. v administraci Tailscale: u Pi **Disable key expiry**, v *DNS* zapni **MagicDNS** a **HTTPS Certificates**,
   poznamenej si jméno tailnetu (`xxxx.ts.net`).

⭐ **Od teď se ze svého PC (s Tailscale) přihlašuj jménem z Tailscale:**
```bash
ssh gb@glucobite.xxxx.ts.net
```
(přepiš `xxxx` na jméno svého tailnetu; poprvé odpověz `yes`.) Proč: místní adresa Pi se může po restartu Pi nebo
routeru změnit a `glucobite.local` funguje jen doma. Jméno z Tailscale se nemění, funguje i mimo domov a router
nemusíš nastavovat.

📸 Instalace na Pi 3 B+ (4. 11. 2026, Tailscale 1.104.5) až po odkaz k přihlášení. Odkaz je na snímku **zakrytý** — je
jen tvůj, ⛔ nikomu ho neposílej. Na snímku je přihlášení přerušené (`Ctrl+C`), proto `tailscale status` hlásí
`Logged out.` — ty místo toho odkaz otevřeš a přihlásíš se (*Connect device* → **Connect** → *Login successful*);
pak `tailscale status` ukáže `glucobite 100.x.y.z`. Tailscale si na Pi vezme ~30 MB paměti (změřeno 29–33 MB).

![Tailscale nainstalovaný, odkaz k přihlášení zakrytý](obrazky/RPI-T16-tailscale-instalace-up.png)

## 4️⃣ Certifikát pro `glucobite.xxxx.ts.net`

```bash
sudo mkdir -p /etc/glucobite-certs
```
```bash
cd /etc/glucobite-certs
```
```bash
sudo tailscale cert glucobite.xxxx.ts.net
```
✅ Vzniknou `glucobite.xxxx.ts.net.crt` a `.key` (na Pi 3 B+ za 38 s). Certifikát platí ~90 dní — obnova jednou měsíčně (cron):
```bash
sudo crontab -e
```
a přidej řádek (uprav jméno):
```text
0 4 1 * * cd /etc/glucobite-certs && tailscale cert glucobite.xxxx.ts.net && docker restart $(docker ps -qf name=nginx)
```

## 5️⃣ GlucoBite

```bash
sudo mkdir -p /opt/glucobite
```
```bash
sudo chown gb:gb /opt/glucobite
```
```bash
git clone https://github.com/glucobite/glucobite.git /opt/glucobite
```
```bash
cd /opt/glucobite
```
📸 Na zkoušce (veřejné repo ještě není zveřejněné) se klonovalo z místní kopie `/home/gb/glucobite-verejne.git` — ty
napíšeš adresu veřejného repa. Jinak je to stejné:

![Kód GlucoBite v /opt/glucobite](obrazky/RPI-T04-kod-na-pi.png)

Dál podle **`deploy/README.md`**, s těmito rozdíly:

| Kde | Co jinak |
|---|---|
| `.env` | `PUBLIC_BASE_URL=https://glucobite.xxxx.ts.net` (vyplní `install` z `--domena`) · `GB_CERT_DIR=/etc/glucobite-certs` (připiš: `echo 'GB_CERT_DIR=/etc/glucobite-certs' >> .env`) |
| `deploy/nginx.conf` | `server_name glucobite.xxxx.ts.net;` (oba bloky) · `ssl_certificate /etc/letsencrypt/glucobite.xxxx.ts.net.crt;` · `ssl_certificate_key /etc/letsencrypt/glucobite.xxxx.ts.net.key;` (uvnitř kontejneru je složka certifikátů vždy `/etc/letsencrypt`, `deploy/docker-compose.example.yml:77`) · ⚠️ nahraď **každé** `glucobite.example`, i v komentáři na řádku 6 — jinak `doctor` hlásí `CHYBA` (snímek níž) |
| build | na Pi se obraz **postaví znovu** (x86 obraz z PC na Pi nepoběží) — 🧪 Pi 3 B+: **22 min** poprvé; 💡 nebo ho sestav pro arm64 na svém silném PC a přenes ([NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md)) |

📸 `install`, kopie vzorů, úprava `nginx.conf` a `doctor` na Pi 3 B+ (doména zkoušky `glucobite-pi3.example`, ty máš
`glucobite.xxxx.ts.net`). `install` žádné hodnoty nevypisuje. `CHYBA` dole = past s komentářem v `nginx.conf`:

![glucobite.py install a doctor](obrazky/RPI-T05-install-doctor.png)

Oprava jedním příkazem (nahradí všechna zbylá `glucobite.example`; doménu napiš svou):
```bash
sed -i 's/glucobite\.example/glucobite.xxxx.ts.net/g' deploy/nginx.conf
```
```bash
python3 deploy/glucobite.py doctor
```
✅ `Souhrn: 0 chyb, 1 upozorneni.` (upozornění na `assetlinks.json` je v pořádku, dokud nemáš vlastní podpis APK).

Spuštění (z `/opt/glucobite`):
```bash
mkdir -p data logs
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d --build
```
Pak ještě dva příkazy z `deploy/README.md` krok 5 (`… run --rm … chown …` a `… restart glucobite`).

📸 Sestavení přímo na Pi 3 B+ (výpis z logu, zkrácený; zkouška běžela s `--progress plain`, aby šel výpis uložit).
Nejdéle trvá instalace balíčků Pythonu (`#10` ~5 min, `#13` ~3 min) a uložení obrazu na SD kartu (`#19` ~5 min):

![Sestavení přímo na Raspberry Pi 3 B+: 22 min](obrazky/RPI-T06-sestaveni-na-pi.png)

Backend na Pi 3 nabíhá ~1 minutu — do té doby může nginx vracet `502 Bad Gateway`. Kontrola:

![GlucoBite běží: ps, migrace, health, version-info](obrazky/RPI-T07-bezi-health-version.png)

📟 **Dohledové centrum** (volitelné, `deploy/README-dohled.md`) na Pi: ✅ od opravy z 5. 11. 2026 nastaví
`glucobite.py dohled-klic` souboru `service-key` sám vlastníka `10001` a práva `640` a `glucobite.py doctor` pozná,
když ho kontejner nepřečte. Ruční postup níž je potřeba jen u starší verze, kde ⚠️ `glucobite.py dohled-klic` vyrobil
`service-key` s právy `600` pro tvého uživatele, ale kontejner dohledu běží jako uživatel `10001` a soubor nepřečte ⇒
`/ready` vrací `not_ready` a kontejner je `unhealthy`. 🧪 Pomohlo (4. 11. 2026):
```bash
sudo chown 10001:$(id -g) deploy/dohled-secrets/service-key
```
```bash
sudo chmod 640 deploy/dohled-secrets/service-key
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env --profile dohled restart dohled
```
(`640` = dohled soubor čte jako vlastník, `doctor` přes tvou skupinu; samotné `chown 10001:10001` by rozbilo `doctor`.)

![Dohled: práva souboru service-key](obrazky/RPI-T09-dohled-klic-prava.png)

💡 Volitelně: aby nginx poslouchal **jen** v tailnetu (ne v domácí Wi-Fi), přepiš v `deploy/docker-compose.yml` porty na
`"100.x.y.z:443:443"` a `"100.x.y.z:80:80"` (tvoje adresa z `tailscale status`). Tohle nastavení jsme nevyzkoušeli.

## 6️⃣ Telefon

Podrobně: [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) kroky 5 a 7 (telefon, rodina).

1. Nainstaluj **Tailscale** z obchodu, přihlas se **stejným účtem** (nebo pozvi člena domácnosti do tailnetu).
2. Zapni VPN v Tailscale; v nastavení appky Tailscale nech **„Use Tailscale DNS“** zapnuté.
3. V prohlížeči telefonu otevři `https://glucobite.xxxx.ts.net/api/v1/version-info` ✅ JSON.
4. V GlucoBite na přihlašovací obrazovce zadej **Server** `https://glucobite.xxxx.ts.net` a pokračuj prvním správcem
   (`deploy/README.md` krok 8–9).
5. ⌚ Widget: sestav s `GB_API_BASE_URL=https://glucobite.xxxx.ts.net` (host ≤ 60 znaků). Jestli hodinky přes Garmin
   Connect tailnet uvidí, jsme nevyzkoušeli; výsledek nám rádi napište (lukas@glucobite.app).

✅ Ověřeno 24. 11. 2026 (Pi 3 B+, telefon s Androidem): `version-info` v prohlížeči telefonu, registrace prvního správce
a appka doma i jen na mobilních datech (spojení přes relé Tailscale, asi 0,2–0,3 s navíc — appce to nevadí).
⚠️ V GlucoBite nejdřív vyplň **Server** a potvrď **Ověřit a uložit** (⇒ *Server uložen ✅*), teprve pak se registruj.

## 6️⃣b Údržba: měsíčně aktualizace, SSH jen klíčem

⭐ Celý postup: údržba serveru (na webu) (🧪 Ubuntu 24.04 a Debian 13; Raspberry Pi
OS má stejný postup jako Debian).

**🗓️ Jednou měsíčně** (přihlášení `ssh gb@glucobite.xxxx.ts.net`, z `/opt/glucobite`):
1. záloha `python3 deploy/glucobite.py backup` ⇒ `OK: zaloha hotova.`;
2. `sudo apt update` a `sudo apt full-upgrade` ⇒ `Y` a Enter (přinese i **Docker, Tailscale, jádro a firmware**);
3. je potřeba restart? Na Debianu / Raspberry Pi OS soubor `/var/run/reboot-required` nevzniká ⇒ jednou
   `sudo apt -y install needrestart`, pak `sudo needrestart -b -k`: `NEEDRESTART-KSTA: 1` = není potřeba,
   `2` nebo `3` = `sudo reboot` (hodnoty 2/3 podle manuálu `needrestart`);
4. po restartu počkej **2–3 minuty** (Pi 3: HTTP 200 za ~2,5 min) a přihlas se znovu **jménem z Tailscale**;
   `python3 deploy/glucobite.py doctor` ⇒ `Souhrn: 0 chyb`.

Firmware Pi (podle dokumentace Raspberry Pi): `sudo rpi-eeprom-update` ukáže `CURRENT` a `LATEST`.

**🔐 SSH jen klíčem:** Imager s volbou *Použít ověření veřejným klíčem* (krok 9 výš) má přihlášení heslem nejspíš
vypnout sám. Ověř to (1 příkaz):
```bash
sudo sshd -T | grep -E "passwordauthentication|permitrootlogin"
```
✅ `passwordauthentication no`. Ukáže-li `yes`, postupuj podle údržby serveru (na webu stránka „Údržba serveru“),
UD-K6 (soubor `/etc/ssh/sshd_config.d/01-glucobite.conf`, ⭐ druhé okno SSH otevřené pro jistotu).

🔄 **Aktualizace na novou verzi** (⭐ přímo na serveru, nebo sestavení na silném PC pro slabý server) a návrat ke staré verzi: [NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md).

📸 Obojí prošlo na Pi 3 B+ (4. 11. 2026; „nová verze“ byla zkušební `1.54.1`, jen jiné číslo verze, bez migrace).
24. 11. 2026 prošla na stejném Pi i aktualizace pomocníkem `python3 deploy/glucobite.py update --verze <značka>`
(7 kroků za 3 min 48 s, data zůstala). ⭐ Po každé aktualizaci spusť `python3 deploy/glucobite.py doctor`.

**Způsob A — přímo na Pi** (záloha → schovaný obraz → nová verze kódu → `build` → `up -d`). Sestavení s mezipamětí
~3 min 45 s, výměna ~40 s, backend odpovídá ~1 min po výměně; vymyšlený řádek v databázi zůstal:

![Aktualizace A: záloha, schovaný obraz, nová verze kódu](obrazky/RPI-T11-aktualizace-A-zaloha-checkout.png)

![Aktualizace A hotová: nová verze, data zůstala](obrazky/RPI-T12-aktualizace-A-hotovo.png)

**Způsob B — obraz sestavený na PC** (Docker Desktop, emulace arm64): soubor 214 MB, přes Wi-Fi `scp` ~40 s,
`docker load` na SD kartě 1,5–3,5 min, `up -d --no-build` 20 s – 1 min 20 s. První instalace způsobem B:

![Způsob B: docker load a up -d --no-build](obrazky/RPI-T13-zpusob-B-docker-load.png)

Aktualizace způsobem B (4032 vymyšlených měření glukózy i účet zůstaly; `502` = backend ještě nabíhá, o minutu později OK):

![Aktualizace B: obraz z PC, data zůstala](obrazky/RPI-T15-aktualizace-B-obraz-z-PC.png)

## 🧪 Zkouška na Pi 3 B+ (4. 11. 2026)

> Skutečné **Raspberry Pi 3 Model B+** (1 GB RAM, 4 jádra 1,4 GHz), **Raspberry Pi OS Lite 64bit** (Debian 13 trixie),
> **SD karta 32 GB** (⛔ pro ostrý provoz SSD), **Wi-Fi** (⭐ ostrý provoz kabel), Docker 29.9 + Compose v5.7.
> Kód = stejný strom jako veřejné repo (backend 1.54.0, schéma `0107`), **vymyšlená** doména `glucobite-pi3.example`
> s vlastnoručním certifikátem jen pro zkoušku (místo `tailscale cert`), vymyšlený účet a vymyšlená data.
> Paměť a teplota se zapisovaly každých 10 s. Karta byla po zkoušce smazána.

| Co | Výsledek |
|---|---|
| ⭐ **verdikt** | ✅ **GlucoBite na Pi 3 B+ s 1 GB běží — levný start, bez rezervy.** Vyzkoušeno: sestavení přímo na Pi, běh, zpráva pro lékaře, výpadek proudu, aktualizace; pro jednoho člověka pojede. ⚠️ Při budoucích rozšířeních aplikace nebo souběhu víc uživatelů je to **extra na hraně** ⇒ nic dalšího na něm neprovozujte a počítejte s pozdějším přechodem na ⭐ Pi 4 / Pi 5 se 4 GB a SSD (přestěhování dat: návod ke stěhování) |
| aktualizace systému / instalace Dockeru | 27 balíčků ~2 min / ~2 min 40 s |
| **A: sestavení přímo na Pi** (poprvé, bez mezipaměti) + spuštění | ✅ **22 min**, bez pádu, bez OOM; špička obsazené paměti **~0,47 GB**, swap ~14 MB; opravdové sestavení ze zdrojového kódu (`pip install` na Pi) |
| A: aktualizace (změna kódu, mezipaměť) | sestavení ~3 min 45 s + výměna ~40 s; backend odpovídá ~1 min po výměně |
| B: sestavení na PC (Docker Desktop, emulace arm64) | bez mezipaměti ~27,5 min (emulace je pomalejší než samotné Pi!), s mezipamětí ~3,5 min; soubor 214 MB |
| B: `scp` přes Wi-Fi / `docker load` / `up -d --no-build` | ~40 s na soubor / 1,5–3,5 min (SD karta) / 20 s – 1 min 20 s |
| dohled sestavený na Pi | ~1,5–2,5 min ✅ (po opravě práv `service-key`) |
| start backendu (kontejner → odpovídá) | ~1 min |
| `/api/health`, `/api/v1/version-info`, `alembic current` | ✅ `ok`, JSON s `modules`, `0107 (head)` |
| první správce (instalační kód z logu, registrace) | ✅ HTTP 202 za 1–2,5 s |
| **paměť v klidu po 10 min** (backend + DB + nginx) | celý systém **~0,54 GB** z 0,9 GB, volné ~0,36 GB, swap ~45 MB; backend ~240 MiB, DB ~50 MiB (PSS), nginx ~7 MiB |
| paměť s dohledem + Tailscale | celý systém ~0,5 GB + ~0,1 GB ve swapu, volné ~0,4 GB; dohled ~50 MiB, Tailscale ~30 MiB, Docker sám ~140 MiB |
| zátěž: 14 dní vymyšlených měření (4032) + zpráva pro lékaře + 50 dotazů | nahrání ~86 s, zpráva (HTML, 117 kB) 1,6 s, dotazy medián 122 ms; špička obsazené paměti ~0,55 GB |
| restart (`sudo reboot`, simulace výpadku proudu) | ✅ SSH za ~1 min, všechny kontejnery samy (`restart: unless-stopped`), HTTP 200 za **~2,5 min** |
| teplota (1 h 45 min, 10 s vzorky) | 43–59 °C, průměr ~52 °C; `get_throttled` `0x0`, jen jednou příznak „měkký teplotní limit“ (`0x80000`) při ~60 °C během instalace, frekvence zůstala 1,4 GHz |
| disk | po zkoušce ~7,4 GB z 29 GB (obrazy ~1,6 GB) |
| Tailscale, certifikát, telefon (24. 11. 2026) | ✅ přihlášení, `tailscale cert`, obnova cronem, telefon doma i na mobilních datech; `tailscaled` 29–33 MB |
| nevyzkoušeno | hodinky přes Tailscale, dlouhodobý provoz (týdny), skutečný výpadek proudu (vytržení zdroje) |

🔌 **Spotřeba:** Pi 3 B+ bere podle měření ~1,9 W v klidu a ~5 W pod plnou zátěží
([pidramble.com](https://pidramble.com/node/27)) ⇒ při ~2–3 W průměrně ~18–26 kWh za rok, tedy zhruba **100–160 Kč
ročně** při ceně ~6 Kč/kWh (záleží na tvém tarifu). Při zkoušce se spotřeba neměřila (není wattmetr).

📸 Paměť po 10 minutách běhu. `docker stats` ukazuje u Raspberry Pi OS `0B` — systém má vypnuté počítání paměti
kontejnerů (`cgroup_disable=memory`), GlucoBite tím nijak netrpí. Paměť kontejnerů proto ukazuje pomocný skript zkoušky
(`rss.sh`, součet paměti procesů):

![Paměť a teplota po 10 minutách](obrazky/RPI-T08-pamet-v-klidu.png)

📸 Zátěž s vymyšlenými daty (pomocný skript zkoušky `zatez.py`):

![Zátěž: zpráva pro lékaře a 50 dotazů](obrazky/RPI-T14-zatez-zprava-pro-lekare.png)

📸 Po restartu naběhlo všechno samo:

![Po restartu všechno naběhlo samo](obrazky/RPI-T10-po-vypadku-proudu.png)

💾 Zálohy na USB flashku, jak šetřit SD kartu a jak později přejít ze SD karty na SSD:
[NAVOD-ZALOHA-USB-A-SD.md](NAVOD-ZALOHA-USB-A-SD.md).

## ⚠️ Pasti

| Past | Co s tím |
|---|---|
| Tailscale v telefonu vypnutý / odhlášený | appka server nevidí — ⭐ alarmy oficiální aplikace senzoru vždy zapnuté |
| Android „Soukromé DNS“ (Private DNS) | může přebít DNS Tailscale ⇒ jméno `*.ts.net` se nenajde; zkus vypnout |
| výpadek proudu / internetu doma | server nedostupný; 💡 malá UPS; po návratu server sám dotáhne Dexcom Share až 24 h zpět, LibreLinkUp jen co drží jeho historie (asi 12 h, po ~15 min) — podle kódu, na skutečném výpadku nevyzkoušeno |
| plánované vypnutí | rovnou `sudo poweroff` (Docker GlucoBite ukončí a po zapnutí spustí sám); ⛔ ne předem `docker compose … stop` — ručně zastavené kontejnery se po zapnutí **nespustí** (`deploy/README.md` krok 12) |
| SD karta místo SSD | ⛔ opotřebení, ztráta dat |
| po restartu se přes SSH nepřipojíš | Pi startuje 2–3 min, nebo má od routeru jinou místní adresu ⇒ ⭐ `ssh gb@glucobite.xxxx.ts.net` (jméno z Tailscale se nemění) |
| `20auto-upgrades`: `No such file or directory` | automatické aktualizace nejsou zapnuté ⇒ `dpkg-reconfigure` a **šipkou na `<Yes>`** (krok 1) |
| Pi na Wi-Fi místo kabelu | výpadky spojení ⇒ appka server občas nevidí; ⭐ kabel, viz „🔌 Kabel, ne Wi-Fi“ |
| v Imageru vybraný jiný disk | ⛔ smaže se celý — ⚠️ vždy zkontroluj velikost a jméno disku (krok 4) |
| odkaz pro lékaře | lékař mimo tailnet neotevře ⇒ PDF |
| `doctor`: `CHYBA v deploy/nginx.conf zustala zastupna domena` i po úpravě `server_name` | v komentáři na řádku 6 zůstalo `glucobite.example` ⇒ `sed -i 's/glucobite\.example/<tvoje-domena>/g' deploy/nginx.conf` |
| dohled `unhealthy`, `/ready` = `not_ready` | kontejner (UID 10001) nepřečte `service-key` ⇒ `chown 10001:$(id -g)` + `chmod 640` (krok 5) |
| `doctor` spadne `PermissionError … service-key` | soubor patří jen `10001` ⇒ `sudo chown 10001:$(id -g) …` a `sudo chmod 640 …` |
| `docker stats` ukazuje `0B` | normální na Raspberry Pi OS (`cgroup_disable=memory`); paměť ukáže `free -m` |
| `502 Bad Gateway` hned po startu / aktualizaci | backend na Pi 3 nabíhá ~1 min ⇒ počkej a zkus znovu |
| Pi 3: `get_throttled` jiné než `0x0` | `0x50005` / `0x50000` = slabý zdroj (⭐ oficiální 5,1 V / 2,5 A); `0x80000` = bylo horko (~60 °C) ⇒ chladič, větrání |
| zápis tar / záloha složky `data/` hlásí `Permission denied` | soubory patří uživateli kontejneru ⇒ zálohuj přes kontejner ([NAVOD-ZALOHA-USB-A-SD.md](NAVOD-ZALOHA-USB-A-SD.md)) |
