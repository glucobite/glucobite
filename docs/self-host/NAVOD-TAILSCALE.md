# 🔒 Tailscale pro GlucoBite — soukromá síť pro server a telefon, návod krok za krokem

> 📅 **Stav ke 24. 11. 2026.** Tailscale se vyvíjí — princip zůstává, obrazovky a názvy tlačítek se můžou lišit.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> 🧭 Tenhle návod je **společný** pro [mini PC](NAVOD-MINIPC-UBUNTU.md), [Raspberry Pi](NAVOD-RASPBERRY-TAILSCALE.md),
> [Synology NAS](NAVOD-SYNOLOGY-NAS.md) a [jakýkoli počítač s Dockerem](NAVOD-DOCKER-OBECNE.md). Ty na něj odkazují.
> 💻 Každý příkaz je na **samostatném řádku** — kopíruj a spouštěj po jednom.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

WireGuard mesh VPN se správou klíčů přes koordinační server Tailscale. Na serveru `install.sh` (apt repo
`pkgs.tailscale.com`) → `sudo tailscale up` → v admin konzoli **MagicDNS** + **HTTPS Certificates** → `sudo tailscale cert
glucobite.<tailnet>.ts.net` (Let's Encrypt, 90 dní, obnova cronem) → nginx GlucoBite s tímto certifikátem
(`GB_CERT_DIR`). U serveru **Disable key expiry**. Na routeru ⛔ žádný port forward; nginx volitelně bind jen na
`100.x.y.z`. Klienti: Android/iOS/Windows/macOS app, stejný tailnet (nebo pozvaný uživatel / sdílený stroj). ⚠️ Jména
strojů s certifikátem jsou veřejně v logu Certificate Transparency. Alternativy: Headscale (vlastní koordinační server),
čistý WireGuard ([NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md)).
Přístup telefonu: varianty **A–E** (⭐ Tailscale / VPS + doména / doma + veřejná IP + DDNS + port 443 / Cloudflare
Tunnel / Tailscale Funnel); tenhle návod = A — srovnání a zabezpečení: [NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎
vedle pole pro psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: Tailscale pro GlucoBite (soukromá síť pro server a telefon)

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

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód ani přihlašovací odkaz z `tailscale up`. Než pošleš
fotku, podívej se, že na ní nic takového není.

## ✅ Co je ověřené

| Část | Stav | Pozn. |
|---|---|---|
| instalace na server (`install.sh`), `tailscale version`, `tailscale up` vypíše přihlašovací odkaz, `tailscale status` před přihlášením | ✅ ověřeno | 4. 11. 2026 v čistém `ubuntu:24.04` (x86_64), uživatel `gb` se `sudo`, Tailscale **1.104.5** (obrázky `TS-*.png`); 24. 11. 2026 na Raspberry Pi 3 B+ |
| přihlášení účtem, administrace (Disable key expiry, MagicDNS, HTTPS), `tailscale cert`, obnova cronem, telefon Android doma i na mobilních datech | ✅ ověřeno | 24. 11. 2026, Raspberry Pi 3 B+ (Tailscale **1.104.7**) a telefon s Androidem (Samsung Galaxy S23 FE) |
| Tailscale na PC (krok 6), přístup pro rodinu (krok 7), trvalá VPN v telefonu | nevyzkoušeno | postup podle dokumentace Tailscale (odkazy na konci) |
| ceník Personal | 🔎 ověřeno na webu | `tailscale.com/pricing`, 4. 11. 2026 |

## 🧭 Jak se k serveru dostane telefon (možnosti, zkráceně)

Tenhle návod je varianta **A** ⭐ — pro mini PC, Raspberry Pi, NAS i VPS.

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

## 🧠 Co je Tailscale (30 s)

Tailscale udělá z tvého serveru, telefonu a PC **jednu soukromou síť** („tailnet“), jako by byly všechny doma na jedné
Wi-Fi — i když je telefon na mobilních datech na druhém konci republiky. Spojení je **šifrované** přímo mezi zařízeními.

- ⭐ Na routeru **nic neotevíráš**. Tailscale sám žádný port z internetu neotevírá — přes něj server vidí jen zařízení přihlášená do tvého tailnetu. Co už je na routeru nebo stroji zpřístupněné jinak (přesměrování portů, IPv6), zkontroluj.
- Server dostane jméno, třeba `glucobite.xxxx.ts.net`, a k němu skutečný HTTPS certifikát (zámeček v prohlížeči).
- ⚠️ V telefonu musí běžet aplikace Tailscale. Když ji vypneš, GlucoBite server nevidí.

| ✅ Výhoda | ⚠️ Za cenu |
|---|---|
| žádné porty, žádná doména, žádný certifikát „ručně“ | odkaz pro lékaře neotevře nikdo mimo tailnet ⇒ posílej **PDF** |
| zdarma pro osobní použití | účet u firmy Tailscale (přihlášení přes Google / Microsoft / Apple / GitHub) |
| funguje i za „divným“ internetem (CGNAT, mobilní data) | odkazy z e-mailů (reset hesla) fungují jen na zařízení v tailnetu ⇒ **ruční kód** |

## 💰 Kolik to stojí

🔎 Ověřeno na `tailscale.com/pricing` **4. 11. 2026**: plán **Personal** je **zdarma**, „free forever“, pro
**nekomerční** použití, **až 6 uživatelů**, **neomezeně** vlastních zařízení (telefony, PC), 50 „tagovaných“ zařízení
v ceně. Na GlucoBite pro jednu rodinu to stačí s rezervou. Podmínky se můžou změnit — před založením účtu se podívej
na ceník.

## 🧾 Co budeš potřebovat

| Co | Pozn. |
|---|---|
| server s Linuxem, kde poběží GlucoBite | mini PC, Raspberry Pi, NAS… (viz návody nahoře) |
| účet **Tailscale** | ⭐ založíš si ho sám na `tailscale.com` (tlačítko *Get started*), přihlášení přes Google / Microsoft / Apple / GitHub. ⚠️ Účet, kterým se přihlásíš, je „majitel“ sítě — ber účet, ke kterému se dostaneš i za 5 let |
| telefon (Android / iPhone) | aplikace Tailscale z Google Play / App Store |
| svoje PC (volitelně, ale doporučuji) | pro SSH na server odkudkoli |

## 1️⃣ Tailscale na serveru

Na serveru (přes SSH nebo u klávesnice). Stažení oficiálního instalačního skriptu a spuštění:
```bash
curl -fsSL https://tailscale.com/install.sh -o install-tailscale.sh
```
```bash
sudo sh install-tailscale.sh
```
✅ Na konci `Installation complete! Log in to start using Tailscale by running: tailscale up`. Kontrola verze:
```bash
tailscale version
```
✅ První řádek je číslo verze (ve Zkušebně 4. 11. 2026 `1.104.5`; novější je v pořádku).

![Instalace Tailscale na serveru](obrazky/TS-1-instalace-tailscale.png)

💡 Skript přidá oficiální repozitář Tailscale, takže se Tailscale aktualizuje spolu se systémem (`apt upgrade`), a zapne
službu `tailscaled`, která naběhne i po restartu. Start po restartu Raspberry Pi nevyzkoušen.

🧠 **Kolik bere:** Tailscale je malá služba — řádově **desítky MB paměti** (na Raspberry Pi 3 B+ změřeno 29–33 MB) a v klidu
skoro žádný výkon; šifruje jen provoz do tailnetu. Vedle GlucoBite (~0,6 GB) je to zanedbatelné.

👀 **Jak poznat, že běží** (je to další služba na serveru — občas zkontrolujte, hlavně když appka „nevidí“ server):
```bash
tailscale status
```
✅ Vidíte svůj server a telefon, žádné `Logged out` ani `stopped`. Na serveru ještě:
```bash
systemctl is-active tailscaled
```
✅ `active`. V administraci Tailscale (*Machines*) má server „Connected“ a ⭐ **Key expiry: disabled** (krok 3).
🔄 **Aktualizace:** běží sama se systémem (automatické aktualizace z návodu k serveru); na Synology NAS ručně nebo
naplánovanou úlohou (viz [návod NAS](NAVOD-SYNOLOGY-NAS.md)).

## 2️⃣ Přihlášení serveru do tailnetu

```bash
sudo tailscale up
```
Vypíše **přihlašovací odkaz** `https://login.tailscale.com/a/…` a čeká. ⛔ Odkaz nikomu neposílej (ani do chatu s AI) —
kdo ho otevře první, přidá server do **svého** účtu.

![tailscale up vypíše přihlašovací odkaz](obrazky/TS-2-tailscale-up-odkaz.png)

1. Odkaz zkopíruj (v terminálu označ myší; ve Windows Terminálu pravé tlačítko / Ctrl+Shift+C) a otevři ho
   v prohlížeči na svém PC nebo telefonu.
2. Přihlas se svým účtem Tailscale a potvrď přidání zařízení (*Connect*).
3. V terminálu serveru `tailscale up` sám skončí. Kontrola:
```bash
tailscale status
```
✅ Místo `Logged out.` vidíš řádek se jménem serveru (`glucobite`) a adresou `100.x.y.z`.

💡 Na obrázku je přihlášení záměrně přerušené — na tvém serveru počkej, až se přihlásíš v prohlížeči. V prohlížeči uvidíš
*Log in to connect a device to your tailnet* → **Connect device** → **Connect** → *Login successful*.

## 3️⃣ Administrace Tailscale (v prohlížeči, jednou)

Otevři `https://login.tailscale.com/admin` (stejný účet). Administrace je anglicky; názvy podle stavu 24. 11. 2026.

| Kde | Co | Proč |
|---|---|---|
| **Machines** → řádek `glucobite` → menu **⋯** vpravo → **Disable key expiry** (u serveru pak štítek *Expiry disabled*) | ⭐ vypnout vypršení klíče **u serveru** | jinak se server po ~180 dnech (výchozí nastavení) odhlásí a appka přestane fungovat. U telefonu a PC expiraci nech |
| **DNS** → **MagicDNS** | zkontrolovat, že je zapnuté (u nového účtu je zapnuté samo — tlačítko ukazuje *Disable MagicDNS…*; jinak *Enable MagicDNS*) | zařízení se najdou jménem, ne číslem |
| **DNS** → **HTTPS Certificates** → *Enable HTTPS…* | zapnout a potvrdit upozornění | potřeba pro `tailscale cert` (krok 4) |
| **DNS** → *Tailnet name* | poznamenej si jméno `xxxx.ts.net` | adresa serveru bude `glucobite.xxxx.ts.net` |

⚠️ **Jména zařízení se zveřejní.** S HTTPS se jméno stroje (třeba `glucobite`) a jméno tailnetu objeví ve veřejném
seznamu certifikátů (Certificate Transparency). ⛔ Nedávej zařízením jména s tvým jménem, adresou nebo diagnózou —
`glucobite` je v pořádku. Přejmenovat jde v **Machines** → **⋯** → *Edit machine name* (před `tailscale cert`).

## 4️⃣ HTTPS certifikát pro server

Na serveru. **Přepiš `xxxx` na jméno svého tailnetu** (krok 3):
```bash
ADRESA=glucobite.xxxx.ts.net
```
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
✅ Vidíš `glucobite.xxxx.ts.net.crt` a `glucobite.xxxx.ts.net.key`. Tyhle dva soubory pak používá nginx GlucoBite
(`GB_CERT_DIR=/etc/glucobite-certs` v `.env` — podrobně v návodu k tvému počítači).

Certifikát (Let's Encrypt) platí **90 dní** a `tailscale cert` ho sám **neobnovuje**. Obnova jednou měsíčně:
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
💡 Na Synology NAS je postup jiný — viz [NAVOD-SYNOLOGY-NAS.md](NAVOD-SYNOLOGY-NAS.md).

## 5️⃣ Tailscale v telefonu

1. **Android:** Google Play → *Tailscale* (vydavatel Tailscale Inc.). **iPhone:** App Store → *Tailscale*.
2. Otevři, *Get started* / *Log in* a přihlas se **stejným účtem** jako server (nebo pozvaným účtem, krok 7).
3. Android se zeptá na povolení **VPN** (*Žádost o připojení*) ⇒ **OK**. Je to v pořádku: Tailscale je VPN.
4. Přepínač nahoře musí být **zapnutý** (*Connected* / *Active*). V seznamu zařízení vidíš `glucobite`.
5. V nastavení aplikace Tailscale nech **„Use Tailscale DNS“** zapnuté.
6. ⭐ Android: *Nastavení → Síť → VPN → Tailscale → **Trvalá síť VPN*** (Always-on) — Tailscale pak běží pořád, i po
   restartu telefonu. Název položky se liší podle výrobce telefonu.
7. Kontrola: v prohlížeči telefonu otevři `https://glucobite.xxxx.ts.net/api/v1/version-info` ✅ text začínající
   `{"min_supported_version"` (až GlucoBite na serveru běží).
8. V aplikaci **GlucoBite** na přihlašovací obrazovce do pole **Server** napiš `https://glucobite.xxxx.ts.net` a potvrď
   tlačítkem **Ověřit a uložit** (⇒ *Server uložen ✅*). Teprve pak se registruj nebo přihlas.

✅ Ověřeno 24. 11. 2026 na telefonu s Androidem: doma na stejné Wi-Fi jde spojení napřímo, na mobilních datech přes
relé Tailscale (asi 0,2–0,3 s navíc) — aplikaci GlucoBite to nevadí. Krok 6 (trvalá VPN) se v té zkoušce nezkoušel.

## 6️⃣ Tailscale na PC (volitelně)

1. `https://tailscale.com/download` → Windows / macOS / Linux → nainstaluj, přihlas se stejným účtem.
2. Ikona Tailscale u hodin (Windows) → *Connected*.
3. ⭐ Od teď se na server přihlašuj odkudkoli jménem z Tailscale (přepiš `xxxx` na jméno svého tailnetu):
```bash
ssh gb@glucobite.xxxx.ts.net
```
(`gb` = tvoje uživatelské jméno na serveru.) Proč ne místní adresa (`192.0.2.x`): router ji serveru může po restartu
přidělit **jinou** (🧪 ve zkoušce 19. 11. 2026 se to stalo) a mimo domov nefunguje vůbec. Jméno z Tailscale se nemění,
funguje doma i venku a router kvůli tomu nemusíš nastavovat. Krátké `ssh gb@glucobite` díky MagicDNS obvykle jde taky.
Při prvním připojení novým jménem odpověz `yes`.

## 7️⃣ Přístup pro rodinu

| Situace | Jak | Pozn. |
|---|---|---|
| ⭐ stejný člověk, víc zařízení | přihlas všechna zařízení **stejným účtem** | nejjednodušší |
| člen domácnosti s vlastním účtem (Google…) | **Users** → *Invite users* → e-mail; přijme pozvánku a přihlásí se v appce Tailscale | Personal: až 6 uživatelů. ⚠️ Pozvaný uživatel vidí **všechna** zařízení tailnetu, pokud nenastavíš pravidla (*Access controls*) |
| někdo, kdo má **svůj** tailnet | **Machines** → `glucobite` → **⋯** → *Share…* → pozvánka | uvidí **jen** server, ne tvoje ostatní zařízení |
| lékař / někdo jednorázově | ⛔ nepřidávej do sítě | pošli **PDF** z GlucoBite |

Názvy podle dokumentace Tailscale; přístup pro rodinu se ve zkoušce nezkoušel.

## ✅ Hotovo, když…

- [ ] `tailscale status` na serveru ukazuje `glucobite` s adresou `100.x.y.z`
- [ ] u serveru je v administraci **Key expiry disabled**
- [ ] MagicDNS a HTTPS jsou zapnuté, `ls /etc/glucobite-certs` ukazuje `.crt` a `.key`
- [ ] v `sudo crontab -l` je řádek s obnovou certifikátu
- [ ] telefon s Tailscale otevře `https://glucobite.xxxx.ts.net/api/v1/version-info`
- [ ] Tailscale v telefonu je nastavený jako trvalá VPN

## 🆘 Když uvidíš…

| Když uvidíš… | Co to znamená | Co s tím |
|---|---|---|
| `tailscale: command not found` | instalace neproběhla | krok 1 znovu, přečti chybu na konci výpisu |
| `failed to connect to local tailscaled` | služba neběží | `sudo systemctl enable --now tailscaled`, pak znovu `sudo tailscale up` |
| `tailscale status` → `Logged out.` | server není přihlášený | `sudo tailscale up` a otevři nový odkaz |
| `tailscale cert`: `your Tailscale account does not support getting TLS certs` / HTTPS chyba | HTTPS v administraci vypnuté | krok 3 — *DNS* → *HTTPS Certificates* |
| `tailscale cert`: jméno nesedí | překlep v `$ADRESA` | jméno přesně jako v *Machines* (malými písmeny) + `.xxxx.ts.net` |
| po půl roce appka „nedosažitelný server“, `tailscale status` u serveru `expired` | vypršel klíč serveru | `sudo tailscale up` (nový odkaz) a pak **Disable key expiry** (krok 3) |
| po 3 měsících chyba certifikátu v telefonu | certifikát neobnovený | zkontroluj `sudo crontab -l` (krok 4); ručně: `cd /etc/glucobite-certs` a `sudo tailscale cert $ADRESA`, pak restart nginx |
| telefon: jméno `*.ts.net` se nenajde | Android „Soukromé DNS“ přebíjí DNS Tailscale, nebo vypnuté *Use Tailscale DNS* | *Nastavení → Soukromé DNS → Automaticky / Vypnuto* (název se liší podle výrobce); v appce Tailscale zapni *Use Tailscale DNS* |
| telefon: Tailscale se sám vypíná | úspora baterie | Tailscale jako trvalá VPN (krok 5.6) a vyjmout z optimalizace baterie |
| v práci / ve škole nefunguje | firemní síť blokuje VPN | zkus mobilní data |

## 🔗 Oficiální dokumentace (anglicky)

- ceník: `https://tailscale.com/pricing`
- instalace na Linux: `https://tailscale.com/kb/1031/install-linux`
- HTTPS certifikáty: `https://tailscale.com/kb/1153/enabling-https`
- vypršení klíčů: `https://tailscale.com/kb/1028/key-expiry`
- MagicDNS: `https://tailscale.com/kb/1081/magicdns`
- sdílení zařízení: `https://tailscale.com/kb/1084/sharing`

<sub>🧪 Jak vznikly obrázky: příkazy kroků 1–2 běžely 4. 11. 2026 ve Zkušebně v čistém kontejneru `ubuntu:24.04`
(izolovaný Docker na PC, jméno `glucobite`, uživatel `gb`) přesně podle návodu, záznam terminálu (`script`) převedený
do obrázku programem `terminal_png.py`. Změny oproti záznamu: zkrácený výpis instalace balíčků (řádek „zkráceno“),
token v přihlašovacím odkazu nahrazený `XXXXXXXXXXXX`, a řádky `[ZKUSEBNA]` — v kontejneru chybí `systemd`, takže službu
`tailscaled` jsem pustil ručně a `tailscale up` po 25 s přerušil (přihlášení účtem ve Zkušebně neproběhlo).</sub>
