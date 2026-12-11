# 🅲 GlucoBite na mini PC doma (Intel N100 / NUC) s Ubuntu Serverem — návod krok za krokem

> 📅 **Stav ke 4. 11. 2026.** Programy (Ubuntu, Docker, Tailscale) se vyvíjejí — princip zůstává, obrazovky se můžou lišit.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> 🧭 **Cesta:** mini PC → **Ubuntu Server 24.04 LTS** → **Docker** → kontejnery GlucoBite → přístup přes **Tailscale**.
> 💻 Každý příkaz je na **samostatném řádku** — kopíruj a spouštěj po jednom.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

x86_64 mini PC, BIOS: *AC Power Recovery = Power On*, (ErP off), boot USB → Ubuntu Server 24.04 LTS **bez GUI**
(LVM přes celý disk, bez LUKS, OpenSSH, žádné snapy) → vše dál přes SSH: `unattended-upgrades`, mask sleep targets,
Docker CE z `download.docker.com` (ne snap / `docker.io`), Tailscale + `tailscale cert` ([NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)),
`deploy/glucobite.py install` → `doctor` → `docker compose -f deploy/docker-compose.yml --env-file .env up -d --build`,
nginx s certifikátem z `GB_CERT_DIR`, z cronu `deploy/stehovani/zaloha.sh` (databáze + `data/`, obojí zkontrolované). Na routeru ⛔ žádný port.
SSH přes jméno z tailnetu (`gb@glucobite.xxxx.ts.net`, LAN IP se může měnit), jen klíčem přes `sshd_config.d/01-glucobite.conf`
(⚠️ ne `50-`: `50-cloud-init.conf` má `PasswordAuthentication yes` a vyhraje), měsíčně `apt full-upgrade` (Docker CE + Tailscale
`unattended-upgrades` neberou) — krok 8b. Obecně (jiný hardware, NAS, Proxmox):
[NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md).
Přístup telefonu: varianty **A–E** (⭐ Tailscale / VPS + doména / doma + veřejná IP + DDNS + port 443 / Cloudflare
Tunnel / Tailscale Funnel); tenhle návod = A — srovnání a zabezpečení: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků). ⭐ Hodí se hlavně na **BIOS** (vyfoť obrazovku
telefonem) a na chybové výpisy v terminálu.

```text
Návod: GlucoBite na mini PC doma (Intel N100 / NUC) s Ubuntu Serverem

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

🧪 **Zkušebna, 4. 11. 2026:** čistý `ubuntu:24.04` (x86_64) v izolovaném Dockeru na PC, uživatel se `sudo` jako po
instalaci. Kroky 4, 5, 7 a 8 jsem spustil **přesně tak, jak jsou napsané níž** (stejné řádky, jeden po druhém), GlucoBite
ze stromu veřejného repa a s vymyšlenými údaji. Obrázky `MP-*.png` jsou skutečné výpisy z té zkoušky.

🧪 **Zkouška ve virtuálu, 16. 11. 2026:** Windows 11 (Hyper-V) jako „tvoje PC“ + druhý virtuál jako „mini PC“
(UEFI, Secure Boot zapnutý, 60 GB disk). Ubuntu Server **24.04.4** stažený z ubuntu.com (SHA256 sedí), flashka vyrobená
**Rufusem 4.15** na virtuální disk 8 GB, mini PC nastartované **z té flashky** a nainstalované obrazovku po obrazovce.
Pak kroky 4, 5, 7 a 8 přes SSH z Windows. Obrázky `MPK*` jsou z této zkoušky.

Postup pro mini PC: ověřeno ve zkušebním prostředí (virtuální stroj), na fyzickém zařízení nevyzkoušeno.

| Krok | Stav | Pozn. |
|---|---|---|
| 2a stažení + kontrola SHA256 | 🧪 ověřeno (16. 11.) | `Get-FileHash` = řádek v `SHA256SUMS` |
| 2b Rufus | 🧪 ověřeno (16. 11.) | Rufus 4.15 česky; ⚠️ výchozí je **MBR** — přepnout na **GPT** (snímky `MPK2-*`) |
| 2c BIOS skutečného mini PC | nevyzkoušeno | ve virtuálu BIOS není; každé mini PC má BIOS trochu jinak |
| 3 instalátor Ubuntu Serveru (obrazovky) | 🧪 ověřeno (16. 11.) | spuštěno z flashky z Rufusu, Secure Boot zapnutý ✅ (snímky `MPK3-*`) |
| 4 aktualizace + automatické bezpečnostní aktualizace | 🧪 ověřeno | `apt update/upgrade`, `unattended-upgrades` (ve zkoušce bez dotazovacího okna) |
| 4 časové pásmo, zvětšení disku, vypnutí uspávání | 🧪 ověřeno (16. 11.) | disk 28 → 56 GB jedním `lvextend`, `sleep.target` = masked |
| 5 Docker z oficiálního repozitáře Dockeru | 🧪 ověřeno | Docker 29.9.3 + Compose plugin, `hello-world` ✅; v kontejneru jsem službu Dockeru pustil ručně (chybí `systemd`) |
| 6 Tailscale | 🟡 jen instalace | instalační skript, `tailscale version`, `tailscale up` s přihlašovacím odkazem (obrázky `TS-*` v [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)); přihlášení a certifikát `tailscale cert` 🧪 ověřeny 24. 11. 2026 na Raspberry Pi 3 B+ (stejné příkazy), na mini PC nevyzkoušeno |
| 7 instalace GlucoBite | 🧪 ověřeno | `glucobite.py install` → `doctor` (0 chyb) → build → migrace (`0107 (head)`) → 3 služby `Up` → `version-info` přes HTTPS ✅, instalační kód v logu ✅; certifikát byl ve zkoušce vlastnoruční místo `tailscale cert`, repo rozbalené místo `git clone` |
| 8 záloha databáze + `data/` | 🧪 ověřeno | `pg_dump` + kontrola `pg_restore -l` (zkouška mini PC); skript `zaloha.sh` (databáze + `data/`) a **obnova z něj na nový server** ve Zkušebně 9. 11. 2026 ([obnova po havárii](NAVOD-OBNOVA-PO-HAVARII.md)); spouštění z `cron` 🧪 ověřeno 16. 11. (zkušebně každou minutu: v logu řádky `OK:`) |
| telefon, hodinky, výpadek proudu | na mini PC nevyzkoušeno | telefon přes Tailscale 🧪 ověřen na Raspberry Pi 3 B+ (24. 11. 2026) |

## 🧭 Jak se k serveru dostane telefon (možnosti, zkráceně)

Tenhle návod staví variantu **A** ⭐ (mini PC doma + Tailscale). C–E jdou na mini PC taky, bez návodu krok za krokem.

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

Mini PC stojí doma u routeru a běží nonstop. Má na sobě **Ubuntu Server** (zdarma, bez grafiky, 5 let bezpečnostních
aktualizací), v něm **Docker** a v Dockeru tři kontejnery GlucoBite (backend, databáze, nginx). Do internetu **nic
neotevíráš** (dřívější přesměrování portů na routeru a přístup přes IPv6 zkontroluj) — telefon i mini PC jsou v soukromé síti **Tailscale** ([návod](NAVOD-TAILSCALE.md)) a appka mluví s adresou
`https://glucobite.<tvuj-tailnet>.ts.net`, když v telefonu běží aplikace Tailscale. Je to totéž jako
[návod pro Raspberry Pi](NAVOD-RASPBERRY-TAILSCALE.md), jen na běžném počítači (x86) — ⭐ **žádné riziko s arm64**, víc
paměti za stejné peníze, disk už uvnitř.

### 🖥️ Ubuntu Server nemá „plochu“ — ovládáš ho ze svého PC (SSH)

⚠️ Po instalaci **neuvidíš žádná okna, myš ani ikony** — jen černou obrazovku s nápisem `glucobite login:`. To je
**správně**: server grafiku nepotřebuje (šetří paměť a je bezpečnější). Monitor a klávesnici potřebuješ jen na instalaci
(kroky 2–3). Pak je odpojíš a všechno děláš **ze svého PC přes SSH**.

| Co je SSH | Jak na to |
|---|---|
| „vzdálený terminál“: na svém PC otevřeš okno, napíšeš `ssh gb@<adresa>` (poprvé místní adresa, od kroku 6 ⭐ jméno z Tailscale `glucobite.xxxx.ts.net`) a příkazy, které píšeš, běží **na mini PC**. Spojení je šifrované | **Windows 10/11:** Start → napiš *Terminál* (nebo *PowerShell*) → otevři. Příkaz `ssh` je ve Windows už vestavěný. **macOS:** aplikace *Terminál*. **Linux:** terminál |
| kopírování příkazů | v návodu klikni na blok, Ctrl+C; v okně Terminálu ve Windows **pravé tlačítko myši** nebo Ctrl+V = vložit |
| heslo při psaní „nevidíš“ | je to správně — píše se naslepo, pak Enter |
| odpojení | `exit` (mini PC běží dál) |
| 💡 PuTTY (`putty.org`) | volitelně, starší program se stejnou funkcí; ⭐ vestavěný `ssh` stačí |

💡 Typicky: mini PC v rohu, bez monitoru, ovládané jen přes SSH.

## 0️⃣ Jaký systém? (krátké srovnání)

| | ⭐ Ubuntu Server 24.04 LTS přímo na mini PC | Windows + WSL2 / Docker Desktop | Proxmox (virtualizace) |
|---|---|---|---|
| Pro koho | ⭐ **BFU i IT** — tenhle návod | kdo nechce smazat Windows | 🤓 IT, kdo chce víc virtuálních strojů |
| Licence | zdarma | Windows: u kompletního mini PC je licence **obvykle v ceně** (předinstalované Windows, ověř v inzerátu; barebone ji nemá). Docker Desktop: zdarma pro osobní použití a malé firmy, větší firmy platí (ověř aktuální podmínky) | zdarma (placená je jen podpora / „enterprise“ repozitář) |
| Běh 24/7 | ✅ server je na to stavěný, po výpadku proudu sám naběhne | ⚠️ Windows Update restartuje, WSL se může uspat bez přihlášeného uživatele, Docker Desktop startuje až po přihlášení | ✅ |
| Výkon / paměť | ✅ všechno pro GlucoBite | ⚠️ Windows si vezme 3–4 GB RAM a výkon pro sebe | 🟡 trochu režie, potřeba spíš 16 GB RAM |
| Síť / Tailscale | ✅ jednoduché | ⚠️ přeposílání portů z WSL do sítě a Tailscale je složitější | 🟡 Tailscale uvnitř virtuálu (pak jako tento návod) |
| Zálohy | `zaloha.sh` + `zabal.sh` | totéž, ve WSL | ⭐ navíc snímek celého virtuálu |
| Shoda s tímto návodem | ✅ | ⛔ | 🟡 uvnitř VM ano |
| ⭐ Doporučení | **ano** | ⛔ pro server nedoporučuji — funguje, ale „hlídáš“ Windows | jen když Proxmox znáš |

💡 **Proxmox v kostce (pro IT):** nainstaluj Proxmox VE z flashky, vytvoř virtuál *Ubuntu Server 24.04*
(2–4 vCPU, 4 GB RAM ⭐ — doporučené minimum 2 GB, 40+ GB disk, síť bridge), a uvnitř pokračuj tímto návodem od kroku 3. Zapni u virtuálu
„Start at boot“. S GlucoBite nevyzkoušeno.

💡 **Debian 12/13 místo Ubuntu** jde taky (příkazy skoro stejné, v adrese Dockeru je `debian` místo `ubuntu`) — s GlucoBite nevyzkoušeno.
💡 Ubuntu **26.04 LTS** už vyšlo (duben 2026); ⭐ návod drží **24.04 LTS** (podpora do 2029), protože na ní běží server
projektu a ověření výš. 26.04 nevyzkoušeno.

## 1️⃣ Co budeš potřebovat

| Co | Pozn. |
|---|---|
| **Mini PC Intel N100** (nebo podobný x86: Intel NUC, repasovaný Lenovo Tiny / Dell Micro / HP Mini), **≥ 4 GB RAM** (většina N100 má 8 GB = rezerva; 16 GB jen pro další aplikace / virtuály), **SSD ≥ 128 GB** | ⚠️ **ne „barebone“** — to je krabička bez RAM a bez disku, nenaběhne (v názvu inzerátu má být např. „8GB/256GB“) |
| **USB flashka 8 GB+** | ⚠️ obsah flashky se smaže |
| **monitor (HDMI) + USB klávesnice** | jen na instalaci, pak se k mini PC připojuješ ze svého PC |
| **síťový kabel** do routeru | Wi-Fi jde, ale kabel je pro server spolehlivější |
| svoje PC s Windows / macOS / Linuxem | stažení systému, vytvoření flashky, pak SSH |
| účet **Tailscale** (zdarma pro osobní použití — ověř aktuální podmínky) | stejný jako v návodu pro Raspberry Pi |
| ~2 hodiny | poprvé |

⛔ Instalace **smaže celý disk mini PC** (i předinstalované Windows). Když na něm něco máš, nejdřív si to zkopíruj.

## 2️⃣ Instalační flashka a BIOS

### 2a Stáhni Ubuntu Server

1. Na svém PC otevři oficiální stránku `https://ubuntu.com/download/server` a stáhni **Ubuntu Server 24.04.x LTS**
   (soubor `ubuntu-24.04.x-live-server-amd64.iso`, ~3 GB). ⛔ Nestahuj z jiných webů.
2. 🔐 **Kontrola, že se soubor nepoškodil** (doporučeno): na stránce `https://releases.ubuntu.com/24.04/` je soubor
   `SHA256SUMS`. Ve Windows otevři PowerShell ve složce se staženým souborem a spusť (jméno uprav podle staženého):
```powershell
Get-FileHash .\ubuntu-24.04.x-live-server-amd64.iso -Algorithm SHA256
```
   ✅ Dlouhé číslo musí být **stejné** jako řádek pro tvůj soubor v `SHA256SUMS`. Jiné ⇒ stáhni znovu.

### 2b Vyrob instalační flashku

| Program | Jak |
|---|---|
| ⭐ **Rufus** (Windows, `rufus.ie`) | Zařízení = flashka · Výběr boot = stažené ISO · Schéma oddílu **GPT** · Cílový systém **UEFI** · Start · na dotaz „ISO / DD“ nech **ISO** (doporučené) |
| **balenaEtcher** (Windows / macOS / Linux, `etcher.balena.io`) | Flash from file → ISO · Select target → flashka · Flash! |

**Rufus krok za krokem** (🧪 Rufus 4.15, česká Windows 11, 16. 11. 2026; Rufus mluví česky sám):

1. Spusť stažený `rufus-4.xx.exe` (instalace není potřeba) a potvrď dotaz Windows na změny v zařízení.
   Na otázku *„Chcete povolit online kontrolu aktualizací programu Rufus?“* klidně **Ne**.

   ![Rufus — kontrola aktualizací](obrazky/MPK2-01-rufus-aktualizace.png)
2. **Zařízení** = tvoje flashka (⚠️ zkontroluj velikost — ať nevybereš jiný disk). **Výběr boot** › **VYBRAT** ›
   stažený `ubuntu-24.04.x-live-server-amd64.iso` › **Otevřít**.

   ![Rufus — flashka vybraná, tlačítko VYBRAT](obrazky/MPK2-02-rufus-okno.png)
   ![Výběr ISO ve Stažených souborech](obrazky/MPK2-03-rufus-vybrat-iso.png)
3. ⚠️ Rufus po výběru ISO nastaví **Oddíl = MBR** a **Cílový systém = BIOS nebo UEFI**. Klikni na **MBR** a vyber
   **GPT** — cílový systém se sám změní na **UEFI (ne CSM)**. Ostatní nech, jak je.

   ![Rufus — výchozí MBR, přepnout na GPT](obrazky/MPK2-05-rufus-gpt-nabidka.png)
   ![Rufus — GPT a UEFI (ne CSM), tlačítko SPUSTIT](obrazky/MPK2-06-rufus-gpt-uefi.png)
4. **SPUSTIT** › okno *„ISOHybrid obraz detekován“* › nech **Režim zápisu Obraz ISO (Doporučená)** › **OK**.

   ![ISOHybrid — režim ISO](obrazky/MPK2-07-rufus-dotaz.png)
5. ⚠️ *„VAROVÁNÍ: VŠECHNA DATA NA CÍLOVÉM DISKU … BUDOU SMAZÁNA“* — ještě jednou zkontroluj, že je to flashka › **OK**.

   ![Varování o smazání flashky](obrazky/MPK2-08-rufus-varovani.png)
6. Zápis trvá asi minutu (ve zkoušce 44 s; pomalá flashka i 10 min). ✅ Hotovo, když je dole zelený pruh **PŘIPRAVEN**
   › **ZAVŘÍT** a flashku vysuň.

   ![Rufus — zápis](obrazky/MPK2-09-rufus-zapis.png)
   ![Rufus — PŘIPRAVEN](obrazky/MPK2-10-rufus-hotovo.png)

### 2c BIOS mini PC (jednou)

💡 **Co je BIOS:** malé nastavení přímo v počítači, které běží **ještě před** systémem. Ovládá se klávesnicí (šipky,
Enter, Esc; někde i myší). Nic tam nepokazíš, když měníš jen to, co je v tabulce níž — a **neuložené změny se zahodí**
(Esc → *Discard / Exit without saving*). Obvykle stačí v BIOSu nastavit hlavně automatické zapnutí po výpadku
proudu a spouštění z flashky — víc obvykle není potřeba.

**1. Jak se do BIOSu dostat.** Flashku zasuň do mini PC, připoj monitor, klávesnici, kabel do routeru a zapni. **Hned po
zapnutí** opakovaně (2× za vteřinu) mačkej klávesu BIOSu, dokud se neobjeví modrá / šedá obrazovka s nastavením.
Nejčastěji (podle modelu se liší; správnou klávesu často krátce ukáže logo při startu — *„Press DEL to enter Setup“*):

| Výrobce | BIOS (nejčastěji) | Nabídka spouštění — jednorázově vybrat flashku (nejčastěji) |
|---|---|---|
| **Intel NUC** (i ASUS NUC) | **F2** | **F10** |
| **ASUS**, **ASRock** | **Del** nebo **F2** | **F8** (ASUS) / **F11** (ASRock) |
| **Beelink**, **GMKtec**, **MINISFORUM**, jiná mini PC s N100 | **Del** (někdy **F7** / **Esc**) | **F7** nebo **F11** |
| **Lenovo** (ThinkCentre Tiny) | **F1** | **F12** |
| **Dell** (OptiPlex Micro) | **F2** | **F12** |
| **HP** (EliteDesk / ProDesk Mini) | **F10** (nebo **Esc** → nabídka) | **F9** |

💡 Když to nejde (Windows naběhne moc rychle): ve Windows *Nastavení → Systém → Obnovení → Spuštění s upřesněným
nastavením → Restartovat* → *Odstranit potíže → Upřesňující možnosti → Nastavení firmwaru UEFI*.

**2. Co nastavit** (jen tyhle 3–4 věci; názvy se liší podle výrobce, hledej podobné slovo — často v záložce
*Power*, *Advanced* nebo *Chipset*):

| # | Nastavení (různé názvy) | Na co | Proč |
|---|---|---|---|
| 1 | ⭐ **After Power Failure** / *AC Power Recovery* / *Restore on AC Power Loss* / *State After G3* / *Power On after Power Fail* | **Power On** (nebo *Last State*) | po výpadku proudu se server **sám zapne** — bez toho by po každém výpadku čekal, až zmáčkneš tlačítko |
| 2 | **Boot order** / *Boot Priority* / *Boot Option #1* | na instalaci **USB flashka** první; po instalaci **SSD** (disk, často s nápisem *ubuntu*) první | aby naběhl instalátor; potom aby se spouštěl Ubuntu z disku. 💡 Místo změny pořadí stačí jednorázově nabídka spouštění (tabulka výš) |
| 3 | **ErP** / *ErP Ready* / *Deep Sleep* / *EuP* | ⚠️ **vypnout (Disabled)** — **jen když** se mini PC po vytažení a zapojení napájení samo nezapne | úsporný režim při vypnutí často blokuje bod 1 |
| 4 | **Secure Boot** | ⭐ **nech, jak je** (klidně zapnuté) | Ubuntu Server se Secure Boot umí, ⛔ zbytečně nevypínej |
| — | *Wake on LAN* | volitelně | zapnutí po síti, pro GlucoBite není potřeba |

**3. Uložit:** obvykle **F10** → *Save & Exit* / *Save Changes and Reset* → **Yes**. Mini PC se restartuje a naběhne
instalátor z flashky (krok 3). Když místo něj naběhne Windows, při startu vyvolej **nabídku spouštění** a vyber flashku
(jmenuje se podle výrobce flashky, často *UEFI: …*).

**4. Zkouška zapnutí po výpadku (po dokončení instalace):** vytáhni napájení ze zásuvky, počkej 10 s, zapoj. ✅ Mini PC
se rozsvítí a naběhne samo. ⛔ Nenaběhlo ⇒ zpět do BIOSu, bod 1 a 3.

📸 **Nevíš, kde to je? Vyfoť obrazovku BIOSu a pošli ji AI.** Vyfoť telefonem celou obrazovku BIOSu (ostře, bez odlesku),
otevři ChatGPT (stačí zdarma) a pošli fotku s tímto textem:
```text
Nastavuji BIOS mini PC, na kterém poběží domácí server (Ubuntu Server 24.04, aplikace GlucoBite v Dockeru).
Posílám fotku obrazovky BIOSu. Mini PC: <výrobce a model, např. Intel NUC 11 / Beelink S12 Pro>.
Potřebuji nastavit jen tohle:
1) po výpadku proudu se počítač sám zapne (After Power Failure / AC Power Recovery = Power On),
2) na instalaci spouštět z USB flashky, potom z interního SSD,
3) ErP / Deep Sleep vypnout jen tehdy, když blokuje bod 1,
4) Secure Boot nechat, jak je.
Řekni mi podle fotky přesně, kterou klávesu zmáčknout nebo kam přejít (šipky, Enter, záložka), jeden krok po druhém.
Když na fotce nastavení není, řekni, do které záložky mám jít a co vyfotit dál. Nic jiného neměň a neraď mi
vypínat zabezpečení. Když si nejsi jistý, napiš to a nic nehádej. Mluv jednoduchou češtinou.
```
Po každém kroku vyfoť další obrazovku a pošli ji do stejného chatu. Každý BIOS vypadá
jinak, ale tyhle tři volby má téměř každé mini PC (na všech modelech nevyzkoušeno).

## 3️⃣ Instalace Ubuntu Serveru (obrazovku po obrazovce)

Instalátor se ovládá **šipkami**, **Tab**, **mezerníkem** (zaškrtnout) a **Enterem** (potvrdit / *Done*).

| # | Obrazovka | Co zvolit |
|---|---|---|
| 1 | GRUB menu | *Try or Install Ubuntu Server* (Enter; po 30 s se spustí samo) |
| 2 | **Language** | ⭐ *English* (*Čeština* v nabídce je, ale anglicky najdeš víc rad a obrázky níž jsou anglicky) |
| 3 | *Installer update available* (jen když je kabel v síti a vyšel novější instalátor) | *Continue without updating* (nebo *Update to the new installer* — obojí je v pořádku) |
| 4 | **Keyboard configuration** | ⭐ *English (US)* — příkazy obsahují `/ \| ~ -`, které se na anglickém rozložení píšou nejsnáz. Po instalaci stejně píšeš ze svého PC |
| 5 | **Choose type of installation** | *Ubuntu Server* (⛔ ne „minimized“); *Search for third-party drivers* nech nezaškrtnuté |
| 6 | **Network configuration** | u kabelu (`enp…` / `eno…`) musí být *DHCPv4* a adresa ⇒ *Done*. ⛔ Bez adresy = zkontroluj kabel |
| 7 | *Proxy configuration* | nech prázdné ⇒ *Done* |
| 8 | *Ubuntu archive mirror* | nech výchozí, počkej na test ⇒ *Done* |
| 9 | **Guided storage configuration** | ✅ *Use an entire disk* (vyber SSD mini PC, ⛔ ne flashku) · ✅ *Set up this disk as an LVM group* · ⛔ **ne** šifrování (*Encrypt the LVM group*) — server by po každém výpadku proudu čekal na heslo a nenaběhl |
| 10 | **Storage configuration** (souhrn) | 💡 Ubuntu často použije jen část disku (`ubuntu-lv` třeba 100 GB). Nevadí — v kroku 4 ho zvětšíš jedním příkazem. ⇒ *Done* |
| 11 | *Confirm destructive action* | ⚠️ tady se maže disk ⇒ *Continue* |
| 12 | **Profile configuration** | *Your name*: libovolně · *Your server's name*: **`glucobite`** · *Pick a username*: **`gb`** · heslo: dlouhé (třeba 4 slova). ⚠️ Kvůli rozložení klávesnice z bodu 4 dej do hesla jen **písmena bez `y` a `z`** (na české klávesnici by se prohodily) |
| 13 | *Upgrade to Ubuntu Pro* | *Skip for now* |
| 14 | **SSH configuration** | ✅ **Install OpenSSH server** · *Allow password authentication over SSH* nech zapnuté (na první přihlášení) · *Import SSH key* ne |
| 15 | **Featured server snaps** | ⛔ **nic nezaškrtávej** (v 24.04.4 tam *docker* ani není; Docker nainstalujeme z oficiálního repozitáře v kroku 5) ⇒ *Done* |
| 16 | *Installing system* → **Installation complete!** | počkej (ve zkoušce ~5 min), pak dole *Reboot Now* (⚠️ ne *View full log*); až instalátor řekne, **vytáhni flashku** a dej Enter |

💡 Ovládání: **Tab** přeskakuje mezi poli a tlačítky dole, **šipky** v seznamu, **mezerník** zaškrtne `[X]`,
**Enter** potvrdí zvýrazněné (zelené) tlačítko.

<details><summary>📸 Obrazovky instalátoru (kliknutím rozbalíš)</summary>

![1 GRUB](obrazky/MPK3-01-grub.png)
![2 Language — English](obrazky/MPK3-02-jazyk.png)
![3 Installer update — Continue without updating](obrazky/MPK3-03a-aktualizace-instalatoru.png)
![4 Keyboard — English (US)](obrazky/MPK3-03-klavesnice.png)
![5 Ubuntu Server (ne minimized)](obrazky/MPK3-04-typ-instalace.png)
![6 Network — DHCPv4 s adresou](obrazky/MPK3-05-sit.png)
![7 Proxy — prázdné](obrazky/MPK3-06-proxy.png)
![8 Mirror — passed tests](obrazky/MPK3-07-zrcadlo.png)
![9 Use an entire disk + LVM, bez šifrování](obrazky/MPK3-08-uloziste.png)
![10 Souhrn — / jen 28 GB, zbytek „free space“](obrazky/MPK3-09-souhrn-disku.png)
![11 Confirm destructive action — Continue](obrazky/MPK3-10-potvrdit-mazani.png)
![12 Profile — glucobite / gb](obrazky/MPK3-11-profil.png)
![13 Ubuntu Pro — Skip for now](obrazky/MPK3-12-ubuntu-pro.png)
![14 SSH — Install OpenSSH server](obrazky/MPK3-13-ssh.png)
![15 Featured snaps — nic](obrazky/MPK3-14-snapy.png)
![16 Installation complete — Reboot Now](obrazky/MPK3-16-hotovo-restart.png)
![Po restartu — glucobite login:](obrazky/MPK3-17-login.png)

</details>

⚠️ Po restartu se na obrazovku vypíše dlouhý blok `cloud-init … SSH HOST KEY …` a výzva `glucobite login:` se schová
nad ním. Nic se nestalo — zmáčkni **Enter** a výzva se objeví znovu.

✅ Hotovo, když po restartu vidíš `glucobite login:`. Přihlas se `gb` a heslem. Adresu mini PC v domácí síti zjistíš:
```bash
hostname -I
```
(první číslo = adresa mini PC v domácí síti, např. `192.0.2.10`). Teď můžeš monitor a klávesnici odpojit.

⚠️ Tuhle **místní adresu** potřebuješ jen na první kroky (4–6), než nainstaluješ Tailscale. Router ji může po restartu
mini PC přidělit **jinou** (🧪 ve zkoušce 19. 11. 2026 se adresa po restartu opravdu změnila). Od kroku 6 se proto
připojuj ⭐ **jménem z Tailscale** (`ssh gb@glucobite.xxxx.ts.net`) — to se nemění a router nemusíš vůbec otevírat.
Když se mezitím nepřipojíš, zapoj zase monitor a klávesnici a `hostname -I` spusť znovu.

## 4️⃣ První přihlášení ze svého PC a aktualizace

Na svém PC (Windows: Start → *Terminál* nebo *PowerShell*; SSH je ve Windows 10/11 vestavěné — viz
„🖥️ Ubuntu Server nemá plochu“ nahoře):
```bash
ssh gb@<adresa-minipc-z-hostname-I>
```
Na otázku `Are you sure you want to continue connecting (yes/no/[fingerprint])?` napiš `yes`, pak heslo uživatele `gb`
(píše se naslepo). Od teď píšeš všechno **na mini PC** přes tohle okno — poznáš to podle začátku řádku `gb@glucobite:~$`.

![SSH poprvé — otázka na otisk serveru](obrazky/MPK4-01-ssh-prvni-pripojeni.png)
![Přihlášeno na mini PC](obrazky/MPK4-03-ssh-prihlasen.png)

Aktualizace systému:
```bash
sudo apt update
```
```bash
sudo apt -y upgrade
```
Automatické **bezpečnostní** aktualizace (v Ubuntu Serveru už obvykle jsou, tohle je pojistka):
```bash
sudo apt -y install unattended-upgrades
```
```bash
sudo dpkg-reconfigure -plow unattended-upgrades
```
Když se objeví modré okno s otázkou, přesuň se **šipkou doleva na `<Yes>`** a dej Enter (⚠️ samotný Enter může
potvrdit předvybrané `<No>`). Na Ubuntu Serveru 24.04 se okno často vůbec neukáže — to je v pořádku. ⭐ Kontrola je
**povinná**:
```bash
cat /etc/apt/apt.conf.d/20auto-upgrades
```
✅ Musíš vidět dva řádky končící `"1";` (`Update-Package-Lists` a `Unattended-Upgrade`). ⛔ `No such file or directory`
= aktualizace zapnuté **nejsou** ⇒ `dpkg-reconfigure` znovu a tentokrát `<Yes>`.

![Automatické aktualizace zapnuté](obrazky/MP-1-automaticke-aktualizace.png)

ℹ️ Automatické aktualizace berou jen opravy **systému**. Docker a Tailscale se aktualizují až při měsíční údržbě
(`sudo apt full-upgrade`, viz krok 8b).

Časové pásmo (aby časy v logu seděly):
```bash
sudo timedatectl set-timezone Europe/Prague
```
```bash
timedatectl
```
✅ `Time zone: Europe/Prague (CET, +0100)`.

![Časové pásmo](obrazky/MPK4-06-casove-pasmo.png)

Zvětši systémový oddíl na celý disk (viz krok 3, obrazovka 10):
```bash
sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv
```
```bash
df -h /
```
✅ `Size` u `/` je skoro celý disk. (Když už celý disk má, `lvextend` jen napíše, že není co přidat — to je v pořádku.)
🧪 Ve zkoušce 16. 11.: `28.47 GiB → <56.95 GiB`, `df` pak ukázal 56G.

![Disk zvětšený](obrazky/MPK4-07-disk-zvetsen.png)

Pojistka, aby se server nikdy neuspal:
```bash
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
```
✅ Vypíše čtyři řádky `Created symlink … → /dev/null`. Kontrola `systemctl status sleep.target` = `masked`.

![Uspávání vypnuté](obrazky/MPK4-08-uspavani-vypnuto.png)

## 5️⃣ Docker (z oficiálního repozitáře Dockeru)

Postup je z oficiální dokumentace Dockeru pro Ubuntu. Napřed klíč a adresa repozitáře:
```bash
sudo apt -y install ca-certificates curl
```
```bash
sudo install -m 0755 -d /etc/apt/keyrings
```
```bash
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
```
```bash
sudo chmod a+r /etc/apt/keyrings/docker.asc
```
```bash
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
```
✅ Vypíše řádek `deb [arch=amd64 signed-by=…] https://download.docker.com/linux/ubuntu noble stable`.

Instalace Dockeru a pluginu Compose:
```bash
sudo apt update
```
```bash
sudo apt -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```
Aby uživatel `gb` mohl Docker používat bez `sudo`:
```bash
sudo usermod -aG docker $USER
```
**Odhlas se** (`exit`) a znovu se přihlas (`ssh gb@…`). ⚠️ Bez toho Docker hlásí `permission denied while trying to connect to the docker API at unix:///var/run/docker.sock` (🧪 ověřeno — přesně tohle se stane). Pak:
```bash
docker compose version
```
```bash
docker run --rm hello-world
```
✅ `Docker Compose version v…` (ve Zkušebně 4. 11. 2026 `v5.7.0`; cokoli od v2 výš je v pořádku) a `Hello from Docker!`. Docker se po restartu mini PC spouští sám.

![Docker funguje](obrazky/MPK5-01-docker-funguje.png)

## 6️⃣ Tailscale

⭐ Podrobně, s obrázky a řešením potíží: **[NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md)**. Na mini PC udělej jeho kroky
**1–3** (v kostce):

1. instalace: `curl -fsSL https://tailscale.com/install.sh -o install-tailscale.sh` a `sudo sh install-tailscale.sh`,
2. `sudo tailscale up` → otevři vypsaný odkaz, přihlas se → `tailscale status` ukazuje `glucobite` s `100.x.y.z`,
3. v administraci Tailscale: u serveru **Disable key expiry**, v *DNS* zapni **MagicDNS** a **HTTPS Certificates**,
   poznamenej si jméno tailnetu (`xxxx.ts.net`).

⭐ **Od teď se ze svého PC (s Tailscale, [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) krok 6) přihlašuj jménem z Tailscale:**
```bash
ssh gb@glucobite.xxxx.ts.net
```
(přepiš `xxxx` na jméno svého tailnetu.) Proč: místní adresa z `hostname -I` se může po restartu mini PC nebo routeru
změnit, jméno z Tailscale ne — funguje doma i venku a router nemusíš nastavovat. Při prvním připojení tímhle jménem se
znovu zeptá `Are you sure you want to continue connecting` ⇒ `yes` (pro SSH je to nové jméno, server je stejný).
Krátké `ssh gb@glucobite` obvykle funguje taky (díky MagicDNS), plné jméno je jistější.

Adresu serveru si ulož do proměnné — **přepiš `xxxx` na jméno svého tailnetu** (po každém novém přihlášení přes SSH tenhle
řádek spusť znovu, kroky 6 a 7 ho používají):
```bash
ADRESA=glucobite.xxxx.ts.net
```
Certifikát HTTPS:
```bash
sudo mkdir -p /etc/glucobite-certs
```
```bash
cd /etc/glucobite-certs
```
```bash
sudo tailscale cert $ADRESA
```
```bash
ls
```
✅ Vidíš `glucobite.xxxx.ts.net.crt` a `glucobite.xxxx.ts.net.key`. Certifikát platí ~90 dní — obnova jednou měsíčně:
```bash
sudo crontab -e
```
a přidej řádek (uprav jméno):
```text
0 4 1 * * cd /etc/glucobite-certs && tailscale cert glucobite.xxxx.ts.net && docker restart $(docker ps -qf name=nginx)
```
Návrat do domovské složky:
```bash
cd
```

## 7️⃣ GlucoBite

Nástroje a složka:
```bash
sudo apt -y install git python3 openssl
```
```bash
sudo mkdir -p /opt/glucobite
```
```bash
sudo chown $USER:$USER /opt/glucobite
```
```bash
git clone https://github.com/glucobite/glucobite.git /opt/glucobite
```
```bash
cd /opt/glucobite
```

📄 **Nastavení `.env`** — pomocník vyrobí **vlastní** náhodné klíče (nic nevypíše, existující `.env` ⛔ nikdy nepřepíše).
Místo `ty@example.org` napiš **svůj** e-mail (první účet = správce):
```bash
python3 deploy/glucobite.py install --admin-email ty@example.org --domena $ADRESA
```
```bash
echo "GB_CERT_DIR=/etc/glucobite-certs" >> .env
```
⭐ **Hned teď zazálohuj `.env` mimo server** (správce hesel + offline, např. vytištěné v šuplíku) — jsou v něm
šifrovací klíče. Bez nich jsou zašifrovaná data ztracená. ⛔ Šifrovací klíče už nikdy neměň.

📋 **Vlastní kopie vzorů** a doplnění adresy do nginx:
```bash
cp deploy/docker-compose.example.yml deploy/docker-compose.yml
```
```bash
cp deploy/nginx.example.conf deploy/nginx.conf
```
```bash
sed -i "s#live/glucobite.example/fullchain.pem#$ADRESA.crt#; s#live/glucobite.example/privkey.pem#$ADRESA.key#; s#glucobite.example#$ADRESA#g" deploy/nginx.conf
```
```bash
grep -n "server_name\|ssl_certificate" deploy/nginx.conf
```
✅ Všude tvoje `glucobite.xxxx.ts.net` a certifikáty `/etc/letsencrypt/glucobite.xxxx.ts.net.crt` / `.key`
(uvnitř kontejneru je složka certifikátů vždy `/etc/letsencrypt`).

🩺 **Kontrola před spuštěním:**
```bash
mkdir -p data logs
```
```bash
python3 deploy/glucobite.py doctor
```
✅ `Souhrn: 0 chyb`. Upozornění na `assetlinks.json` nevadí (odkaz z e-mailu pak otevře prohlížeč místo appky —
[`deploy/README.md`](../../deploy/README.md) krok 4).

![Pomocník install a doctor](obrazky/MP-3-install-doctor.png)

🚀 **Spuštění** (první build trvá na N100 zhruba 5–15 minut):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d --build
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env run --rm --no-deps --user root --entrypoint chown glucobite -R glucobite:glucobite /app/data /app/logs
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env restart glucobite
```
Počkej minutu a zkontroluj databázi:
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic upgrade head
```
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic current
```
✅ Poslední řádek končí `(head)`.
```bash
docker compose -f deploy/docker-compose.yml --env-file .env ps
```
✅ Tři služby `glucobite`, `glucobite_db` (`healthy`), `nginx` ve stavu `Up`.

Kontrola HTTPS přímo na mini PC:
```bash
curl --resolve $ADRESA:443:127.0.0.1 https://$ADRESA/api/v1/version-info
```
✅ JSON, který začíná `{"min_supported_version":…` a obsahuje `"modules"`.

![Migrace, služby a version-info](obrazky/MP-4-bezi.png)

🧪 Totéž na nainstalovaném Ubuntu 24.04.4 (16. 11. 2026, migrace `0109 (head)`, build ~5 min na 4 jádrech):

![doctor — 0 chyb](obrazky/MPK7-01-doctor-0-chyb.png)
![3 služby healthy a version-info](obrazky/MPK7-02-sluzby-version-info.png)

🔑 **Instalační kód prvního správce:**
```bash
docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite | grep setup_token
```
Kód `XXXX-XXXX-XXXX-XXXX` (pole `setup_kod`) platí, dokud nevznikne správce; po restartu backendu se vypíše nový —
řádků může být víc (po `restart` v kroku výš), ⭐ platí **poslední**.
⛔ Nikomu ho neposílej.

📱 **Telefon:** podle [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md), krok 5 — Tailscale
v telefonu, v prohlížeči `https://glucobite.xxxx.ts.net/api/v1/version-info`, v GlucoBite pole **Server**, registrace
prvního účtu s e-mailem z `install` a instalačním kódem do pole **„Kód pozvánky“**.

💡 Volitelně (IT): aby nginx poslouchal **jen** v tailnetu, ne v domácí Wi-Fi, přepiš v `deploy/docker-compose.yml` porty na
`"100.x.y.z:443:443"` a `"100.x.y.z:80:80"` (adresa z `tailscale status`). Nevyzkoušeno.

## 8️⃣ Zálohy

⭐ **Záloha na stejném disku není záloha.** Když SSD odejde, odejde i ona. Kopie patří **jinam** (PC, externí disk, NAS).

| Co | Jak | Jak často |
|---|---|---|
| 🔑 `.env` (šifrovací klíče) | offline kopie (krok 7) | jednou, ⛔ klíče se nemění |
| 🗄️ databáze + 📁 složka `data/` (fotky jídel, dokumenty) | `zaloha.sh` (níž) — obě zálohy zároveň zkontroluje | ⭐ denně automaticky |
| 📦 všechno najednou (databáze + fotky a dokumenty + `.env`), zašifrované heslem | `bash deploy/stehovani/zabal.sh` — [návod na stěhování](NAVOD-STEHOVANI-SERVERU.md) | např. jednou měsíčně a před velkou změnou. ⚠️ Na chvíli zastaví backend |

Ruční záloha (z `/opt/glucobite`) — databáze **i** složka `data/` jedním skriptem:
```bash
cd /opt/glucobite
```
```bash
bash deploy/stehovani/zaloha.sh
```
✅ Poslední řádek: `OK: glucobite-<datum>.dump (… polozek), glucobite-data-<datum>.tar.gz (… polozek), volno …`.
Skript databázi zazálohuje a zkontroluje (`pg_restore -l`), složku `data/` zabalí uvnitř kontejneru backendu a zkontroluje,
že archiv jde celý přečíst; když něco nesedí, napíše `STOP: …` a vadný soubor nenechá. Zálohy leží v `zalohy/`, starší
než 14 dní smaže.

📸 Snímek je ze zkoušky ruční zálohy databáze (dnes ji dělá skript výš spolu se složkou `data/`):

![Záloha databáze](obrazky/MP-5-zaloha.png)

Automaticky každou noc ve 3:30 — otevři plánovač uživatele `gb`:
```bash
crontab -e
```
a přidej **jeden** řádek:
```text
30 3 * * * bash /opt/glucobite/deploy/stehovani/zaloha.sh >> /opt/glucobite/zalohy/zaloha.log 2>&1
```
🧪 Spouštění z `cron` ověřeno 16. 11. 2026. Jak se `crontab -e` ovládá (výběr editoru, uložení), je s obrázky v [úpravě souborů na serveru](NAVOD-UPRAVA-SOUBORU.md). Druhý den ráno zkontroluj poslední řádky logu (musí tam být dnešní `OK:`):
```bash
tail -3 /opt/glucobite/zalohy/zaloha.log
```

Stažení záloh na svoje PC (na PC, s Tailscale; složka `.` = aktuální složka na PC):
```bash
scp 'gb@glucobite.xxxx.ts.net:/opt/glucobite/zalohy/glucobite-*' .
```
Další podrobnosti: [`deploy/README.md`](../../deploy/README.md) krok 10. Když mini PC odejde:
[obnova po havárii](NAVOD-OBNOVA-PO-HAVARII.md).

## 8️⃣b Údržba: měsíční aktualizace a SSH jen klíčem

⭐ Celý postup s obrázky (🧪 vyzkoušeno 19. 11. 2026 na Ubuntu Server 24.04.5 a Debianu 13):
údržba serveru (na webu). Tady v kostce.

**🗓️ Jednou měsíčně (~10 min)** — přihlas se `ssh gb@glucobite.xxxx.ts.net` a po jednom:
1. `cd /opt/glucobite` a záloha `python3 deploy/glucobite.py backup` ⇒ `OK: zaloha hotova.`
2. `sudo apt update` a `sudo apt full-upgrade` ⇒ na otázku `Do you want to continue? [Y/n]` napiš `Y` a Enter.
   Tím se aktualizuje i **Docker a Tailscale** (automatické aktualizace je neberou).
3. Je potřeba restart? `ls /var/run/reboot-required` — existuje-li soubor, `sudo reboot`. SSH se odpojí
   (`Connection to … closed by remote host.`), to je správně.
4. Počkej **1–3 minuty** a přihlas se znovu **jménem z Tailscale** (místní adresa mohla být po restartu jiná).
   Kontrola: `python3 deploy/glucobite.py doctor` ⇒ `Souhrn: 0 chyb`. 🧪 Ve zkoušce backend odpovídal ~20 s po `reboot`.

ℹ️ Po přihlášení může Ubuntu psát `New release '26.04.1 LTS' available. Run 'do-release-upgrade'` — ⛔ **nespouštějte**
(přechod na nové vydání Ubuntu tenhle návod nepopisuje; viz údržba serveru, UD-K8).

**🔐 SSH jen klíčem (jednou, doporučeno)** — heslo jde uhádnout zkoušením, klíč ne.

1. Na svém PC vyrob klíč (máš-li už `id_ed25519`, nepřepisuj ho) — postup s obrázky v [návodu pro VPS](NAVOD-VPS.md),
   krok 1, bod 0: `ssh-keygen -t ed25519`.
2. Nahraj **veřejný** klíč na mini PC (na PC v PowerShellu, jeden řádek; zeptá se na heslo uživatele `gb`):
   ```powershell
   Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub | ssh gb@glucobite.xxxx.ts.net "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
   ```
   Po zadání hesla příkaz **nic nevypíše** — to je v pořádku (klíč je nahraný). 🧪 Ověřeno 20. 11. 2026 (Windows 11,
   Windows PowerShell 5.1).
3. Zkus `ssh gb@glucobite.xxxx.ts.net` ⇒ musí se ptát `Enter passphrase for key …` (heslo ke klíči), **ne** na heslo
   serveru. ⛔ Dokud to tak není, dál nepokračuj — zamkl by ses.
4. ⭐ Otevři **druhé** okno se SSH a nech ho otevřené až do konce — kdyby se něco pokazilo, opravíš to v něm.
5. Na mini PC (⚠️ soubor musí začínat **`01-`**, ne `50-` — Ubuntu má `50-cloud-init.conf`, který by heslo znovu zapnul):
   ```bash
   printf "PasswordAuthentication no\nPermitRootLogin no\n" | sudo tee /etc/ssh/sshd_config.d/01-glucobite.conf
   ```
   ```bash
   sudo sshd -t && echo "sshd -t OK"
   ```
   ```bash
   sudo sshd -T | grep -E "passwordauthentication|permitrootlogin"
   ```
   ✅ `sshd -t OK`, `permitrootlogin no` a **`passwordauthentication no`**. Pak načti nastavení:
   ```bash
   sudo systemctl reload ssh && echo "reload OK"
   ```
6. Ve **třetím** okně na PC zkus heslo: `ssh -o PubkeyAuthentication=no gb@glucobite.xxxx.ts.net` ⇒ musí skončit
   `Permission denied (publickey).` A normální `ssh gb@glucobite.xxxx.ts.net` projde klíčem. ✅ Hotovo, okna můžeš zavřít.

⛔ Klíčem se nepřihlásíš? V **druhém otevřeném** okně: `sudo rm /etc/ssh/sshd_config.d/01-glucobite.conf` a
`sudo systemctl reload ssh` — heslo zase funguje.

## 9️⃣ Kam ho dát, spotřeba, hluk

| Téma | Doporučení |
|---|---|
| ⚡ Spotřeba | N100 přibližně 8–10 W v průměru ⇒ při 6 Kč/kWh přibližně 420–530 Kč za rok |
| 🔊 Hluk | část N100 je bez větráku, část má tichý větrák; repasy (Lenovo Tiny apod.) bývají slyšet víc |
| 📍 Místo | u routeru (kabel), ⛔ ne do zavřené skříňky bez vzduchu, ⛔ ne na topení / na slunce, ne na zem do prachu |
| 🔌 Výpadek proudu | BIOS „Restore on AC Power Loss = Power On“ (krok 2c) ⇒ po návratu proudu se sám zapne a GlucoBite naběhne (`restart: unless-stopped`). 💡 Malá **UPS** (záložní zdroj, přibližně 1 500 Kč) zabrání tvrdému vypnutí databáze — volitelné |
| 🌐 Výpadek internetu | server jede dál, ale telefon mimo domov ho neuvidí. Po návratu server sám dotáhne mezeru: Dexcom Share až **24 h** zpět, LibreLinkUp jen to, co drží historie LibreLinkUp (asi 12 h, po ~15 min); delší mezera se nedoplní (podle kódu; na skutečném výpadku nevyzkoušeno) |
| ⏻ Plánované vypnutí | rovnou `sudo poweroff` — Docker GlucoBite ukončí sám a po zapnutí ho spustí. ⛔ Ne předem `docker compose … stop` (ručně zastavené kontejnery se po zapnutí **nespustí**); podrobně `deploy/README.md` krok 12 |

## 🔟 Hotovo, když…

- [ ] `ssh gb@glucobite.xxxx.ts.net` z PC funguje (přes Tailscale — jméno se po restartu nemění)
- [ ] (doporučeno) `sudo sshd -T | grep passwordauthentication` ukazuje `no` (krok 8b)
- [ ] `cat /etc/apt/apt.conf.d/20auto-upgrades` ukazuje dvakrát `"1"`
- [ ] `docker compose … ps` ukazuje 3 služby `Up`, databáze `healthy`
- [ ] `alembic current` končí `(head)`
- [ ] v telefonu s Tailscale se otevře `https://glucobite.xxxx.ts.net/api/v1/version-info` (JSON)
- [ ] první účet (správce) je založený v appce
- [ ] `.env` je zazálohovaný **mimo** mini PC
- [ ] druhý den ráno je v `zalohy/` nový `glucobite-<datum>.dump` **i** `glucobite-data-<datum>.tar.gz` a kopie je i jinde
- [ ] po vytažení a zapojení napájení se mini PC samo zapne a appka se po pár minutách zase připojí
- [ ] alarmy **oficiální aplikace senzoru** jsou zapnuté

## 🆘 Když uvidíš…

| Když uvidíš… | Co to znamená | Co s tím |
|---|---|---|
| mini PC po zapnutí ukazuje Windows / nic z flashky | BIOS spouští disk dřív než flashku | nabídka spouštění (F7 / F11 / F12) a vyber flashku; zkontroluj, že Rufus psal **GPT / UEFI** |
| `No bootable device` / černá obrazovka | barebone bez disku, nebo vadná flashka | zkontroluj, že v PC je SSD (krok 1); vyrob flashku znovu, ověř SHA256 |
| instalátor: síť bez adresy | kabel / router | zapoj kabel přímo do routeru, *Back* a znovu *Network* |
| `ssh: connect … Connection refused` | OpenSSH se nenainstaloval | u mini PC: `sudo apt -y install openssh-server` |
| `Permission denied` při `ssh` | špatné heslo (rozložení klávesnice, `y`/`z`) | přihlas se u mini PC s klávesnicí; heslo změníš `passwd` |
| po restartu se přes SSH nepřipojíš (`Connection timed out` / `No route to host`) | mini PC ještě startuje, nebo dostalo od routeru **jinou místní adresu** | počkej 2 minuty; ⭐ připojuj se jménem z Tailscale `ssh gb@glucobite.xxxx.ts.net` (nemění se). Před instalací Tailscale: monitor + klávesnice a `hostname -I` |
| `sshd -T` ukazuje `passwordauthentication yes`, přestože jsi heslo vypnul | soubor `50-cloud-init.conf` vyhrál nad tvým | tvůj soubor se musí jmenovat `01-glucobite.conf` (krok 8b) |
| `Could not get lock /var/lib/dpkg/lock-frontend` | zrovna běží automatické aktualizace | počkej pár minut a zkus znovu |
| `permission denied … docker.sock` | nejsi ve skupině `docker` / nepřihlásil ses znovu | `sudo usermod -aG docker $USER`, pak `exit` a znovu `ssh` |
| `E: Unable to locate package docker-ce` | repozitář Dockeru se nepřidal | zopakuj krok 5 od `sudo install -m 0755…`, pak `sudo apt update` |
| `doctor`: `v deploy/nginx.conf zustala zastupna domena` | `sed` neproběhl (prázdné `$ADRESA` po novém přihlášení) | `ADRESA=glucobite.xxxx.ts.net`, `cp deploy/nginx.example.conf deploy/nginx.conf` a znovu `sed` |
| `doctor`: `.env uz existuje` při `install` | `.env` už máš — ⛔ nic se nepřepsalo | ✅ správně; když je to opravdu prázdný nový server, `.env` přesuň jinam a `install` znovu |
| nginx se pořád restartuje, v `logs nginx` `cannot load certificate` | chybí certifikát nebo je jiné jméno | `ls /etc/glucobite-certs` (krok 6), jméno musí přesně sedět s `$ADRESA`; `.env` musí mít `GB_CERT_DIR=/etc/glucobite-certs` |
| `alembic current` bez `(head)` | migrace neproběhla | `… exec glucobite alembic upgrade head` znovu, pak `… logs glucobite` |
| `grep setup_token` nic nevypíše | backend ještě startuje, nebo už správce existuje | počkej minutu; po založení správce kód už není |
| telefon: appka „nedosažitelný server“ | Tailscale v telefonu vypnutý / jiný účet / Android „Soukromé DNS“ | zapni Tailscale, stejný účet; zkus vypnout *Soukromé DNS* |
| po výpadku proudu se mini PC nezapnulo | BIOS „Restore on AC Power Loss“ / ErP | krok 2c |
| disk plný (`df -h /`) | malý `ubuntu-lv` nebo staré obrazy | krok 4 `lvextend`; `docker image prune` |

🤖 **Plán B — zeptej se AI.** ⭐ Nejlíp s **Pomocníkem AI** nahoře (AI si přečte celý návod a vede tě). Když chceš jen
rychlou radu k jedné chybě, zkopíruj do chatu s AI tohle a doplň výpis:
```text
Instaluji GlucoBite na mini PC s Ubuntu Server 24.04 LTS podle návodu NAVOD-MINIPC-UBUNTU.md
(Docker z oficiálního repozitáře, Tailscale, docker compose -f deploy/docker-compose.yml --env-file .env).
Jsem v kroku: <číslo a název kroku>. Spustil jsem: <příkaz>. Vypsalo se: <výpis bez hesel, klíčů a obsahu .env>.
Vysvětli mi jednoduše, co to znamená, a dej mi jeden další příkaz, který mám zkusit. Nic neměň v .env.
```
⛔ Do chatu nikdy nevkládej obsah `.env`, hesla, instalační kód ani klíče.

🔄 **Aktualizace na novou verzi** (⭐ přímo na serveru, nebo sestavení na silném PC pro slabý server) a návrat ke staré verzi: [NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md).

## ⚠️ Pasti

| Past | Co s tím |
|---|---|
| koupený „barebone“ | dokup RAM (SO-DIMM, DDR4 / DDR5 podle modelu) a SSD M.2, jinak nenaběhne |
| šifrování disku v instalátoru | server po výpadku proudu čeká na heslo ⇒ ⛔ nezapínat (krok 3, obrazovka 9) |
| docker ze „snap“ v instalátoru | koliduje s oficiálním Dockerem ⇒ ⛔ nezaškrtávat (obrazovka 15) |
| Tailscale v telefonu vypnutý | appka server nevidí — ⭐ alarmy oficiální aplikace senzoru vždy zapnuté |
| odkaz pro lékaře | lékař mimo tailnet neotevře ⇒ posílej **PDF** |
| odkaz z e-mailu (reset hesla) | funguje jen na zařízení v tailnetu ⇒ použij **ruční kód** |
| SSH na místní adresu (`192.0.2.x`) | po restartu může být jiná ⇒ ⭐ `ssh gb@glucobite.xxxx.ts.net`; rezervace adresy v routeru je potřeba jen bez Tailscale (údržba serveru (na webu), UD-K10) |
| porty na routeru | ⛔ nic neotevírej; když chceš server do internetu s vlastní doménou, je to cesta [VPS](NAVOD-VPS.md) (certbot, firewall) — pro BFU ⛔ nedoporučuji |
| stěhování z VPS / Raspberry na mini PC | [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) — mini PC připrav do kroku 7 po `grep -n … nginx.conf` a ⛔ nespouštěj |

📖 Další varianty: [NAVOD-VPS.md](NAVOD-VPS.md) · [NAVOD-RASPBERRY-TAILSCALE.md](NAVOD-RASPBERRY-TAILSCALE.md) · [NAVOD-SYNOLOGY-NAS.md](NAVOD-SYNOLOGY-NAS.md).

<sub>🧪 Jak vznikly obrázky: příkazy kroků 4–8 běžely ve Zkušebně v kontejneru `ubuntu:24.04` (izolovaný Docker na PC,
vymyšlené údaje) přesně v pořadí návodu; výpis terminálu je nezměněný, jen převedený do obrázku. Řádky označené
`[ZKUSEBNA]` jsou náhrady za kroky, které v kontejneru nejdou (bezobslužné potvrzení okna, vlastnoruční certifikát místo
`tailscale cert`, rozbalení repa místo `git clone`, počet řádků místo zobrazení instalačního kódu).</sub>
