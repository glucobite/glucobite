# 🗄️ GlucoBite na Synology NAS (Container Manager) — návod krok za krokem

> 📅 **Stav k 5. 11. 2026.** DSM a Container Manager se vyvíjejí — princip zůstává, obrazovky a názvy tlačítek se můžou
> lišit (v návodu jsou anglické názvy DSM, česky v závorce, když je DSM v češtině; snímky jsou z českého DSM 7.4.1).
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> 🧭 **Cesta:** Synology NAS → **DSM 7.2.1 nebo novější** → **Container Manager** (Docker od Synology) → kontejnery
> GlucoBite → přístup přes **Tailscale**. Je to stejný GlucoBite jako na [mini PC](NAVOD-MINIPC-UBUNTU.md), jen místo
> Ubuntu je systém NAS.
> 🧪 **Vyzkoušeno 5. 11. 2026 na testovacím DS224+ se 2 GB RAM** (DSM 7.4.1, Container Manager 24.0.2): instalace,
> spuštění, zátěž s vymyšlenými daty, restart, záloha `pg_dump`, sestavení na PC i přímo na NAS — část „🧪 Zkouška na
> DS224+“. Tailscale na NAS, certifikát `tailscale cert` a telefon se na DS224+ nezkoušely (zkouška běžela se zkušebním
> certifikátem); tyto kroky vycházejí z dokumentace Tailscale a z [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md), ověřeného na Raspberry Pi.
> 💻 Každý příkaz je na **samostatném řádku** — kopíruj a spouštěj po jednom.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

Container Manager ≥ **24.0.2-1542** (umí `docker compose` v CLI; od 24.0.2-1543 vyžaduje DSM 7.2.1+, nejnovější 24.0.2-1706
DSM 7.4+). Jen **x86_64** nebo **aarch64**, ⛔ armv7. RAM: GlucoBite bez dohledu v klidu **~0,3 GB** (`docker stats` na
DS224+: backend ~0,23 GB, PostgreSQL ~0,05 GB, nginx ~5 MB); **2 GB NAS = běží s ⚠️** (DSM + balíčky už samy drží
~1,1 GB a ~1 GB swapu; volných zůstalo ~0,45 GB) ⇒ ⭐ obraz sestavit **na PC** (způsob B, `docker load` + `up -d
--no-build`) a dát kontejnerům `mem_limit`; ⭐ **doporučeno 4 GB+**. Repo do `/volume1/docker/glucobite`, stack **přes SSH**
`sudo docker compose -f deploy/docker-compose.yml --env-file .env up -d …` (⚠️ ne z UI „Project“ — compose v UI nedostane
`--env-file` ⇒ `DB_PASSWORD chybi`; projekt spuštěný z CLI se v záložce *Projekt* ani neukáže). DSM drží **80/443** ⇒
nginx GlucoBite na **`8443:443`**. `glucobite.py` chce Python 3.9+ (DSM 7.4.1 má **3.8.15**) ⇒ spouštět v kontejneru
`python:3.12-alpine` s **`--group-add 101`** (sdílená složka `docker` má ACL jen pro skupinu *administrators* = GID 101; bez
toho `PermissionError: '/w/.env'`), pak `chmod 600 .env`. `scp` z OpenSSH 9+ chce SFTP, které je v DSM vypnuté ⇒ `scp -O`.
`sudo docker` funguje v interaktivním SSH (PATH z `/etc/profile`); v Plánovači úloh plná cesta `/usr/local/bin/docker`.
HTTPS: balíček Tailscale (SPK z `pkgs.tailscale.com`) + úloha `tailscale configure-host` při startu (TUN), `tailscale cert
--cert-file/--key-file` do `certs/`, obnova měsíčně v **Task Scheduleru** (root). Zálohy: denně `deploy/stehovani/zaloha.sh`
(databáze `pg_dump` + složka `data/`, obojí zkontrolované) do sdílené složky (Task Scheduler) + **Hyper Backup** složky s šifrováním na **jiné** zařízení — pojmenovaný svazek `postgres_data` leží
v `@docker`, Hyper Backup ho nevidí. Přístup telefonu: varianty **A–E** (⭐ Tailscale / VPS + doména / doma + veřejná IP
+ DDNS + port 443 / Cloudflare Tunnel / Tailscale Funnel); tenhle návod = A — srovnání a zabezpečení:
[NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), část „🧭“.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Snímek obrazovky přiložíš ikonou **+** / 📎 vedle pole pro
psaní (ve verzi zdarma může být denní limit obrázků).

```text
Návod: GlucoBite na Synology NAS (Container Manager)

Jsi můj trpělivý průvodce instalací. Pomáháš mi postavit vlastní server aplikace GlucoBite na mém Synology NAS.
GlucoBite je aplikace ve vývoji, kterou si člověk sestavuje a provozuje sám, na vlastní odpovědnost.
Server běží v Dockeru (Container Manager na Synology): backend, databáze PostgreSQL, nginx;
telefon se k němu připojuje aplikací GlucoBite přes soukromou síť Tailscale.
Postupuji podle tohoto návodu: <ADRESA-TOHOTO-NÁVODU>
Pokud odkaz neumíš otevřít, řekni mi to a já ti celý text návodu vložím sem do chatu.

Pravidla:
1. Nejdřív si návod přečti. Pak mě veď krok po kroku – vždy jen jeden krok a počkej, až napíšu, jak to dopadlo.
2. Mluv jednoduchou češtinou. Odborná slova hned vysvětli. Jsem začátečník.
3. Když potřebuješ vidět, co mám na obrazovce, požádej mě o snímek obrazovky (DSM v prohlížeči, Container Manager,
   Ovládací panel, Plánovač úloh, okno terminálu). Podle snímku mi přesně řekni, kam kliknout nebo co napsat.
4. Nikdy po mně nechtěj hesla (ani k DSM), klíče, tokeny, přihlašovací odkazy, instalační kódy ani obsah souboru .env.
   Když je omylem pošlu, upozorni mě, ať je změním, a dál je nepoužívej.
5. Nikdy mi neraď vypnout zabezpečení (firewall, aktualizace DSM, šifrování záloh, dvoufázové ověření), otevřít porty
   na routeru, zapnout QuickConnect pro GlucoBite ani pustit databázi do internetu, pokud to návod výslovně neříká (výjimka: varianta C níž).
6. Na NAS mám i jiná data. Nikdy mi neraď mazat sdílené složky, svazky, úložiště ani cokoli mimo složku
   docker/glucobite a neraď příkazy typu „docker system prune“ ani tlačítko „Odebrat nepoužívané snímky“.
7. Drž se návodu a nic si nevymýšlej. Když si nejsi jistý nebo to návod neříká, zastav se a napiš:
   „Tady si nejsem jistý – zeptejte se (lukas@glucobite.app) nebo se podívejte do oficiální dokumentace.“
8. Příkazy mi dávej po jednom, každý v bloku na zkopírování, a řekni, co mám po spuštění vidět.
9. Hned na začátku se mě zeptej, jak se má telefon k serveru dostat, a jednoduše mi vysvětli varianty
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
10. Když má můj NAS jen 2 GB paměti, veď mě způsobem B (obraz sestavím na svém PC a na NAS ho jen nahraju)
    a připomeň mi limity paměti z kroku 9.
Začni tím, že se mě zeptáš na model NAS a velikost paměti (Ovládací panel → Informační centrum) a ve kterém kroku návodu jsem.
```

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód ani přihlašovací odkaz z `tailscale up`. Než pošleš snímek,
podívej se, že na něm nic takového není (a zakryj sériové číslo NAS, adresy a jména uživatelů).

## ✅ Co je ověřené

🧪 **Zkouška na testovacím DS224+ se 2 GB RAM (DSM 7.4.1, 5. 11. 2026) — ✅ běží, ale s ⚠️.** NAS už **bez GlucoBite**
měl volných jen **~0,64 GB** a **1 GB v odkládacím prostoru (swap)** — DSM a běžné balíčky si paměť berou samy.
GlucoBite (backend + databáze + nginx, bez dohledu) si v klidu vzal **~0,3 GB**; volných pak zůstalo **~0,45 GB**,
swap narostl o ~0,15 GB. Zátěž s vymyšlenými daty (288 měření, report pro lékaře) prošla, DSM běžel dál normálně.
Sestavení obrazu **přímo na NAS** (způsob A) prošlo za **4 min 14 s** — ale jen s vypnutým GlucoBite a NAS se mezitím
zpomalil. ⇒ **Verdikt: 2 GB běží s ⚠️, jen způsobem B** (obraz sestavený na PC) a s limity paměti; ⭐ **doporučeno 4 GB+**
(DS224+ má 1 volný slot, oficiálně až 6 GB — modul **kompatibilní podle doporučení výrobce vašeho NAS**). S dalšími
balíčky (Synology Photos, virtuály, další kontejnery) nebo s dohledovým centrem 2 GB ⛔ nestačí.

📸 Na snímcích je zkušební složka `/volume1/docker/glucobite-zkouska/glucobite` a kontejnery `glucobite-zkouska-…`
(zkouška nesměla sáhnout na nic jiného na NAS). U tebe bude složka `/volume1/docker/glucobite` a kontejnery
`glucobite-glucobite-1`, `glucobite-glucobite_db-1`, `glucobite-nginx-1`. Jména uživatelů, adresy a jiná data NAS jsou
na snímcích rozmazaná nebo nahrazená `<uzivatel>`, `<nas>`, `<adresa-nas>`.

| Část | Stav | Pozn. |
|---|---|---|
| **DS224+ se 2 GB RAM** (Celeron J4125, DSM 7.4.1) | 🧪 ✅ běží s ⚠️ | bez GlucoBite volných ~0,64 GB + swap 1 GB; s GlucoBite v klidu volných ~0,45 GB; nejníž během celé zkoušky 0,41 GB; ⭐ 4 GB+ |
| SSH z Windows, Docker 24.0.2 + Compose v2.20.1 | ✅ ověřeno | šifry: úroveň zabezpečení „Vysoká“; `sudo docker` v SSH funguje |
| přenos obrazu z PC (`scp -O`) a `sha256sum -c` | ✅ ověřeno | 218 MB ~2 min (domácí síť); bez `-O` chyba `subsystem request failed` |
| **způsob B**: `docker load` + `up -d --no-build` | ✅ ověřeno | `load` 29 s; od `up` po HTTP 200 **46 s** |
| `glucobite.py install` / `doctor` v kontejneru Pythonu | ✅ ověřeno | DSM má Python 3.8.15 ⇒ kontejner; ⚠️ nutné `--group-add 101` (jinak `PermissionError`), pak `chmod 600 .env` |
| `chown` složek, migrace `alembic` `(head)`, `version-info`, `/api/health` | ✅ ověřeno | port 8443, `database` i `storage` `ok` |
| zátěž: registrace správce s instalačním kódem, pozvánka, 288 vymyšlených měření, statistiky, report pro lékaře | ✅ 18 / 18 | report HTML 2,1 s; backend při zátěži ~0,24 GB |
| paměť v klidu po 10 min (`docker stats`) | 🧪 změřeno | backend 225 MB, databáze 54 MB, nginx 5 MB ⇒ **~0,3 GB** |
| restart kontejnerů (`docker restart`, `compose restart`) | ✅ ověřeno | HTTP 200 za 32 s, data zůstala (288 měření) |
| záloha `pg_dump` + kontrola `pg_restore -l` | ✅ ověřeno ručně v SSH | 0,3 MB, 848 položek; jako úloha v Plánovači úloh nevyzkoušeno (jen otevřen dialog) |
| skript `zaloha.sh` (databáze + `data/`) a obnova z něj na nový server | 🧪 ověřeno 9. 11. 2026 na PC v Dockeru | na NAS nevyzkoušeno — [obnova po havárii](NAVOD-OBNOVA-PO-HAVARII.md) |
| **způsob A**: sestavení přímo na NAS | 🧪 ✅ s ⚠️ | 4 min 14 s, volných nejníž 0,54 GB, zátěž CPU až ~4, DSM v prohlížeči pomalejší; GlucoBite byl vypnutý |
| `mem_limit` pro kontejnery (krok 9) | ✅ ověřeno | 360 / 160 / 32 MB; Container Manager ukazuje „Limit paměti“ |
| Container Manager: kontejnery a obrazy z příkazové řádky | ✅ ověřeno | záložky *Zásobník* a *Obrázek* je ukazují; záložka *Projekt* zůstane prázdná |
| restart celého NAS | nevyzkoušeno | zkouška NAS nerestartovala; kontejnery mají `restart: unless-stopped` |
| Tailscale na DSM 7 (balíček, TUN, `tailscale cert`) | nevyzkoušeno | podle `tailscale.com/kb/1131/synology`; zkouška běžela se zkušebním certifikátem (`curl -k`) |
| telefon, widget s adresou `:8443` | na NAS nevyzkoušeno | 🧪 ověřeno ve zkušebním prostředí (virtuální stroj); reset hesla z e-mailu jen kódem (krok 9) |
| Hyper Backup složky `glucobite` | nevyzkoušeno | zkouška se zálohovacích úloh nedotkla |
| dohledové centrum (profil `dohled`) | na NAS nevyzkoušeno | s 2 GB ⛔ nedoporučuji (další paměť) |
| stěhování (`deploy/stehovani/zabal.sh`) | na NAS nevyzkoušeno | potřebuje `gpg`, DSM ho nemusí mít |

⚠️ **SSH na NAS:** když se Windows nepřipojí s hláškou `no matching cipher found`, nastavte v DSM *Ovládací panel →
Terminál a SNMP → Rozšířená nastavení → Vysoká* (krok 4, ⛔ neoslabujte šifrování na PC). Po dokončení instalace SSH
v DSM zase vypněte, pokud ho nepotřebujete.

## 🧭 Jak se k serveru dostane telefon (možnosti, zkráceně)

Tenhle návod staví variantu **A** ⭐ (Tailscale na NAS; adresa s `:8443`, krok 9). Na Synology jde i **C** — DDNS ze Synology (nebo jiné), certifikát Let's Encrypt z DSM, přesměrovaný port na routeru; ⚠️ DSM drží 443 ⇒ buď adresa s portem (`:8443`) navždy, nebo reverzní proxy DSM; ⛔ správu DSM (5000/5001) nikdy ven. Tenhle návod variantu C krok za krokem nepopisuje.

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

Synology NAS stejně běží doma nonstop — GlucoBite na něm může běžet taky. **Container Manager** je Docker od Synology.
Do něj se pustí tři kontejnery GlucoBite (backend, databáze, nginx). Do internetu **nic neotevíráš** (dřívější přesměrování portů na routeru a přístup přes IPv6 zkontroluj) — telefon i NAS jsou
v soukromé síti **Tailscale** a appka mluví s adresou `https://glucobite.<tvuj-tailnet>.ts.net:8443`.

| ✅ Výhoda | ⚠️ Za cenu |
|---|---|
| NAS už máš, běží 24/7, má disky v RAIDu | ne každý NAS to utáhne (architektura, **RAM**) — krok 0 |
| zálohy přes Hyper Backup, které už možná používáš | ovládání je kombinace DSM v prohlížeči **a** SSH (příkazy) |
| žádný další přístroj, žádná spotřeba navíc | na NAS máš i jiná data ⇒ chyba v nastavení se může dotknout všeho; postupuj pečlivě |
| | DSM si drží porty 80/443 ⇒ GlucoBite poběží na **8443** (adresa končí `:8443`) |
| | odkaz pro lékaře neotevře nikdo mimo tailnet ⇒ posílej **PDF** (jako u [Raspberry Pi](NAVOD-RASPBERRY-TAILSCALE.md)) |

## 0️⃣ Nejdřív zkontroluj svůj model a paměť

V DSM: **Control Panel** (Ovládací panel) → **Info Center** (Informační centrum) → **General** (Obecné). Poznamenej si
**Model name** (Název modelu), **CPU** (Procesor), **Physical memory** (Celková fyzická paměť) a **DSM version**.

![Ovládací panel — Informační centrum, Terminál a SNMP, Plánovač úloh](obrazky/SY-02-ovladaci-panel.png)

![Informační centrum: model, procesor, paměť (sériové číslo a účet rozmazané)](obrazky/SY-01-info-centrum-model-ram.png)

| Co vidíš u CPU | Architektura | Pro GlucoBite |
|---|---|---|
| **Intel** (Celeron J4125, J4025, J3455…) nebo **AMD** (Ryzen R1600, V1500B, V1780B…) | x86_64 | ✅ ano (při dost RAM) |
| **Realtek RTD1619B**, **RTD1296**, **Marvell Armada 3720** | ARM 64 bit (aarch64) | ⚠️ technicky ano, jen když má Container Manager **a** dost RAM — tyhle modely ji obvykle nemají |
| **Marvell Armada 385 / 388 / 375**, **Annapurna Alpine AL-212 / AL-314**, jiné ARM 32 bit | armv7 | ⛔ nepojede nikdy (obrazy GlucoBite jsou jen 64bitové) |

| Řada / příklady | CPU (architektura) | Container Manager | RAM z výroby (podle modelu) | ⭐ Pro GlucoBite |
|---|---|---|---|---|
| **DS723+, DS923+, DS925+, DS1522+, DS1525+, DS1621+, DS1821+** | AMD Ryzen (x86_64) | ✅ | 2–8 GB, rozšiřitelná | ⭐ **nejlepší volba**, se 4 GB pohodlně (8 GB s dalšími kontejnery) |
| **DS224+, DS225+, DS423+, DS425+, DS220+, DS920+** | Intel Celeron (x86_64) | ✅ | většinou 2 GB (+ 1 slot) | ⚠️ se 2 GB **běží s ⚠️** (DS224+ změřeno: jen způsob B, bez rezervy), ⭐ **doporučeno dokoupit RAM na 4 GB+** |
| starší Plus (**DS218+, DS918+**) | Intel Celeron (x86_64) | ✅ (jen s DSM 7.2.1+) | 2–4 GB | 🟡 jde, starší a pomalejší; ověř, jakou nejnovější verzi DSM model dostane |
| **DS223, DS423, DS124, DS223j** | Realtek RTD1619B (aarch64) | ✅ podle Synology | 1–2 GB, **nerozšiřitelná** | ⛔ 1 GB málo; 2 GB na hraně (slabší CPU, RAM nejde rozšířit) — nedoporučuji |
| **DS220j, DS420j, DS120j** | Realtek RTD1296 / Marvell 3720 (aarch64) | ✅ od 2023 | 512 MB – 1 GB | ⛔ nepojede (paměť) |
| **DS118, DS218, DS418, DS119j, RS819** | Realtek RTD1296 / Marvell 3720 (aarch64) | ⛔ Synology ho pro ně nevydala | 1–2 GB | ⛔ |
| **DS218j, DS216j, DS416j, DS216, DS416…** | 32bitový ARM (armv7) | ⛔ | | ⛔ nikdy |

💡 **Nejjistější kontrola:** v **Package Center** (Centrum balíčků) vyhledej *Container Manager*. Když ho tam nenajdeš,
tvůj model (nebo verze DSM) ho nemá ⇒ tenhle návod pro tebe není, mrkni na [mini PC](NAVOD-MINIPC-UBUNTU.md).

🧠 **Paměť** (změřeno na testovacím DS224+ 5. 11. 2026):

| | Paměť |
|---|---|
| DSM + běžné balíčky, **bez** GlucoBite | volných ~0,64 GB z 2 GB, ~1 GB už ve swapu |
| GlucoBite v klidu (backend + databáze + nginx) | **~0,3 GB** |
| ⇒ NAS s GlucoBite | volných **~0,45 GB**, swap +0,15 GB — ⚠️ běží, ale bez rezervy |
| sestavení obrazu přímo na NAS (způsob A) | navíc ~0,25 GB a 4 minuty plné zátěže CPU ⇒ s 2 GB ⭐ raději způsob B |

⇒ **2 GB: běží s ⚠️** (jen GlucoBite bez dohledu, obraz sestavený na PC, limity paměti z kroku 9); **⭐ doporučeno 4 GB+**,
8 GB když na NAS běží i jiné kontejnery, Synology Photos, virtuály… Kolik má tvůj NAS volné paměti teď, uvidíš v **Resource
Monitor** (Sledování zdrojů) → **Paměť** (snímek v části „⚠️ Na co dát pozor“). Podrobně:
[NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), „🧠 Z čeho vychází paměť“. Paměť dokoupíš podle seznamu kompatibilních
modulů Synology pro svůj model (cizí moduly fungují často, ale DSM pak může ukazovat varování).

📌 **Verze DSM:** potřebuješ **DSM 7.2.1 nebo novější** (7.3, 7.4 jsou v pořádku). Starší DSM má místo Container Manageru
balíček „Docker“ — ⛔ tím se tenhle návod neřídí; nejdřív aktualizuj DSM (krok 2).

## 1️⃣ Co budeš potřebovat

| Co | Pozn. |
|---|---|
| Synology NAS z kroku 0 (x86_64 nebo aarch64 s Container Managerem) | ⭐ **4 GB RAM a víc**; 2 GB jde s ⚠️ jen způsobem B |
| účet v DSM ze skupiny **administrators** | ⭐ se zapnutým **dvoufázovým ověřením** (2FA) |
| volné místo na svazku **≥ 20 GB** | obrazy ~1,1 GB + data + zálohy + rezerva |
| svoje PC s Windows / macOS / Linuxem | prohlížeč na DSM + SSH (ve Windows 10/11 je vestavěné) |
| 🅱️ u NAS se 2 GB navíc **Docker Desktop** na PC | obraz sestavíš na PC — [NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md) |
| účet **Tailscale** (zdarma pro osobní použití — ověř aktuální podmínky) | [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) |
| ⭐ **jiné** úložiště na zálohy (USB disk, druhý NAS, cloud) | záloha na stejném NAS není záloha |
| ~2 hodiny | poprvé |

⛔ **Nejdřív si zazálohuj, co na NAS už máš.** Návod nic nemaže, ale jde o zařízení s tvými daty. 💡 Instaluj, když
neběží Hyper Backup (v Hyper Backup vidíš čas další zálohy) — obojí najednou NAS se 2 GB zbytečně zatíží.

## 2️⃣ DSM aktuální a nastavení „server běží pořád“

1. **Control Panel → Update & Restore → DSM Update** (Aktualizace a obnovení): nainstaluj nabízenou aktualizaci.
   V **Update Settings** zvol ⭐ automatickou instalaci **důležitých** (bezpečnostních) aktualizací. Restart po aktualizaci
   = GlucoBite pár minut nejede, pak naběhne sám.
2. **Control Panel → Hardware & Power → General** (Hardware a napájení → Obecné): zapni **Restart automatically when power
   supply issue is fixed** (po výpadku proudu se NAS sám zapne).
3. Tamtéž, záložka **Power Schedule** (Plán napájení): ⛔ **žádné** plánované vypínání — vypnutý NAS = vypnutý server.
4. Záložka **HDD Hibernation** (Hibernace HDD): databáze píše průběžně, disky se stejně neuspí. 💡 Hibernaci klidně nech,
   jak je, ale nečekej, že disky budou spát; ⚠️ kdyby se probouzení zdálo pomalé (appka občas „nedosažitelný server“),
   hibernaci vypni. Vliv hibernace na GlucoBite jsme nevyzkoušeli.

## 3️⃣ Container Manager

1. **Package Center** → vyhledej **Container Manager** → **Install** (Instalovat). Když se ptá na svazek, vyber ten,
   kde je nejvíc místa (obvykle `volume1`).
2. Instalace sama vytvoří sdílenou složku **`docker`**. Ověř: **File Station** → vlevo je `docker`.
3. Otevři **Container Manager** — ✅ vidíš záložky *Overview, Project, Container, Image, Registry, Network, Log*
   (česky *Přehled, Projekt, **Zásobník**, Obrázek, Registr, Síť, Protokol* — kontejnerům české DSM říká „Zásobník“).

💡 V Package Center nech u Container Manageru **automatické aktualizace**. ⚠️ Aktualizace Container Manageru na chvíli
zastaví **všechny** kontejnery (i GlucoBite), pak je zase pustí.

## 4️⃣ SSH (příkazová řádka NAS)

Část kroků jde jen příkazy. Zapni SSH:

1. **Control Panel → Terminal & SNMP → Terminal** (Terminál a SNMP → Terminál) → ✅ **Enable SSH service** (Povolit
   službu SSH), port nech **22** → **Apply** (Použít).

![Terminál a SNMP: zapnout SSH, port 22, Použít](obrazky/SY-03-ssh-zapnout.png)

2. ⚠️ Přihlásit se přes SSH smí jen účet ze skupiny **administrators**.
3. Hláška `no matching cipher found` při připojení z Windows ⇒ **Rozšířená nastavení** → **Vysoká** → **Uložit**
   (na testovacím DS224+ tak bylo nastaveno a Windows se připojily bez potíží).

![Rozšířená nastavení SSH: úroveň zabezpečení Vysoká](obrazky/SY-04-ssh-uroven-vysoka.png)

4. Na svém PC (Windows: PowerShell nebo Terminál). Místo `spravce` napiš **svůj** účet DSM, místo `<adresa-nas>`
   adresu NAS v domácí síti (najdeš ji v **Info Center → Network**, např. `192.0.2.30`, nebo použij jméno NAS).
   ℹ️ Místní adresa se po restartu NAS nebo routeru může změnit — po kroku 5 (Tailscale) můžeš místo ní použít
   jméno z Tailscale (`ssh spravce@glucobite.xxxx.ts.net`), které se nemění:
```bash
ssh spravce@<adresa-nas>
```
Na otázku `Are you sure you want to continue connecting` napiš `yes`, pak heslo k DSM (při psaní se nic nezobrazuje —
to je v pořádku). Od teď píšeš **na NAS** v tomhle okně. 💡 Novější Windows vypíšou `** WARNING: connection is not using
a post-quantum key exchange algorithm` — je to jen informace o starší verzi SSH v DSM, připojení funguje.

Kontrola architektury a Dockeru:
```bash
uname -m
```
✅ `x86_64` nebo `aarch64`. ⛔ `armv7l` = tenhle NAS GlucoBite neutáhne.
```bash
sudo docker compose version
```
(`sudo` chce znovu heslo k DSM.) ✅ `Docker Compose version v2…` (testovací DS224+: `v2.20.1`). ⛔ `docker: 'compose' is
not a docker command` = starý Container Manager ⇒ aktualizuj ho v Package Center.

💡 **Bezpečnost:** až budeš mít hotovo (krok 12), můžeš SSH zase **vypnout** a zapínat jen na aktualizace. Úlohy
v Plánovači úloh SSH nepotřebují. Aktualizace DSM, Container Manageru a Tailscale v kostce:
údržba serveru (na webu), část 3 (na skutečném NAS nevyzkoušeno).

## 5️⃣ Tailscale na NAS

> Tenhle krok se na testovacím DS224+ nezkoušel — vychází z dokumentace Tailscale (odkaz na konci).

Obecný postup (účet, MagicDNS, HTTPS, telefon) je v [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md). Na Synology je jiná
**instalace** a dvě věci navíc:

1. ⭐ Tailscale doporučuje **ne** verzi z Package Center (je zastaralá), ale **balíček `.spk`** z oficiální stránky
   `https://pkgs.tailscale.com/stable/#spks`. Vyber soubor pro **DSM 7** a svou architekturu (`x86_64` nebo `armv8`
   podle `uname -m` z kroku 4).
2. **Package Center → Manual Install** (Ruční instalace) → vyber stažený `.spk` → projdi průvodce. DSM může upozornit
   na balíček od jiného vydavatele než Synology — u oficiálního balíčku Tailscale je to očekávané.
3. Otevři balíček **Tailscale** v hlavní nabídce DSM a přihlas se svým účtem Tailscale (otevře se stránka Tailscale).
4. ⭐ **Povolení „TUN“** (bez toho DSM 7 nedovolí Tailscale plnohodnotnou síť): **Control Panel → Task Scheduler**
   (Plánovač úloh) → **Create → Triggered Task → User-defined script** (Vytvořit → Podmíněná úloha → Skript definovaný
   uživatelem; jak vypadá dialog, ukazují snímky v kroku 11):
   - *General*: Task = `Tailscale TUN`, **User = `root`**, Event = **Boot-up**, ✅ Enabled
   - *Task Settings* → *User-defined script*:
```text
/var/packages/Tailscale/target/bin/tailscale configure-host; synosystemctl restart pkgctl-Tailscale.service
```
   - **OK**, pak v seznamu úlohu označ a dej **Run** (Spustit) — nebo NAS restartuj.
   - ⚠️ Po každé **aktualizaci** balíčku Tailscale úlohu spusť znovu (nebo restartuj NAS).
5. V **administraci Tailscale** (`login.tailscale.com/admin`, [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) krok 3):
   u NAS **Disable key expiry**, přejmenuj ho na **`glucobite`** (*Edit machine name*; ⛔ ne jméno s tvým jménem, jméno
   se zveřejní v logu certifikátů), zapni **MagicDNS** a **HTTPS Certificates**, poznamenej si jméno tailnetu `xxxx.ts.net`.
6. 💡 Automatické aktualizace Tailscale: další úloha v Task Scheduleru → *Scheduled Task → User-defined script*, User
   `root`, denně, skript `tailscale update --yes` (doporučení Tailscale).

Kontrola v SSH:
```bash
sudo tailscale status
```
✅ Řádek `glucobite` s adresou `100.x.y.z`.

💡 Od teď se ze svého PC (s Tailscale) můžeš na NAS přihlašovat jménem `ssh spravce@glucobite.xxxx.ts.net` — nezmění
se ani po restartu NAS nebo routeru (když nejde, zkontroluj pravidlo firewallu DSM níž, nebo dál
používej místní adresu z kroku 4).

⚠️ **Firewall DSM:** když máš zapnutý (**Control Panel → Security → Firewall**), přidej do profilu pravidlo **Allow** pro
zdrojovou síť **`100.64.0.0` / maska `255.192.0.0`** (zařízení v tailnetu), jinak se telefon k NAS přes Tailscale
nedostane. Firewall ⛔ nevypínej.

## 6️⃣ Složka a soubory GlucoBite

V SSH. ⚠️ Když je tvoje složka `docker` na jiném svazku než `volume1` (viz krok 3), uprav číslo ve všech příkazech
(`/volume2/...`).
```bash
cd /volume1/docker
```
Stáhni GlucoBite. ⭐ Varianta A — **git** (nainstaluj v Package Center balíček **Git Server**, ten přidá příkaz `git`):
```bash
git clone https://github.com/glucobite/glucobite.git glucobite
```
Varianta B — **ZIP**: na PC stáhni ZIP veřejného repa, ve **File Station** nahraj do `docker`, pravé tlačítko
→ **Extract** (Rozbalit) a složku přejmenuj na **`glucobite`** (uvnitř musí být rovnou `deploy`, `docker`, `backend`,
`.env.example`…). ⚠️ Aktualizace jsou pak ruční (krok 13). Adresa veřejného repa: `https://github.com/glucobite/glucobite.git`.
```bash
cd /volume1/docker/glucobite
```
```bash
ls deploy
```
✅ Vidíš `docker-compose.example.yml`, `nginx.example.conf`, `glucobite.py`, `README.md`.

Složky pro data, logy, certifikáty a zálohy:
```bash
mkdir -p data logs certs zalohy
```
Adresa serveru — **přepiš `xxxx` na jméno svého tailnetu** (po každém novém přihlášení přes SSH tenhle řádek spusť znovu):
```bash
ADRESA=glucobite.xxxx.ts.net
```

## 7️⃣ HTTPS certifikát (Tailscale)

```bash
sudo tailscale cert --cert-file certs/$ADRESA.crt --key-file certs/$ADRESA.key $ADRESA
```
```bash
ls certs
```
✅ `glucobite.xxxx.ts.net.crt` a `glucobite.xxxx.ts.net.key` (zkouška na DS224+ použila zkušební certifikát se stejnými
jmény souborů) — když `tailscale cert` hlásí chybu, viz „Když uvidíš…“.

Certifikát platí **90 dní** a sám se **neobnovuje**. Obnovu nastavíš v kroku 11 (Plánovač úloh).

## 8️⃣ Nastavení `.env` a vzorů

📄 **`.env`** — pomocník `deploy/glucobite.py` vyrobí **vlastní** náhodné klíče (nic nevypíše, existující `.env` ⛔ nikdy
nepřepíše). Potřebuje **Python 3.9+**. Zjisti, co má tvůj NAS:
```bash
python3 --version
```
- ✅ `Python 3.9` nebo vyšší ⇒ místo dlouhých příkazů níž stačí `python3 deploy/glucobite.py …`
  (jako v [návodu pro mini PC](NAVOD-MINIPC-UBUNTU.md) krok 7).
- ⭐ `Python 3.8` (DSM 7.4.1 má **3.8.15**), nic, nebo nevíš ⇒ spusť pomocníka **v dočasném kontejneru** s Pythonem
  (oficiální obraz `python`, po skončení se sám smaže).

Nejdřív zkontroluj, že jsi ve skupině *administrators* (DSM jí dává číslo **101**):
```bash
id -G
```
✅ Mezi čísly je `101`. (Na NAS má sdílená složka `docker` oprávnění jen pro skupinu *administrators*; kontejner o ní
neví, dokud mu ji nepředáš přes `--group-add 101` — jinak skončí `PermissionError: … '/w/.env'`, viz snímek.)

Místo `ty@example.org` napiš **svůj** e-mail (první účet = správce):
```bash
sudo docker run --rm --user "$(id -u):$(id -g)" --group-add 101 -v "$PWD":/w -w /w python:3.12-alpine python deploy/glucobite.py install --admin-email ty@example.org --domena "$ADRESA:8443"
```
✅ `OK: .env vytvoren (prava 600)`. (`:8443` je port, na kterém GlucoBite na NAS poběží — krok 9.) Poprvé se ještě
stáhne obraz `python:3.12-alpine` (~50 MB).

![Instalace .env: bez --group-add PermissionError, s ním OK](obrazky/SY-T03-install-env.png)

Na NAS je potřeba práva `.env` ještě jednou zúžit (jinak je `doctor` v kroku 10 hlásí jako `POZOR`):
```bash
chmod 600 .env
```
```bash
ls -l .env
```
✅ Začíná `-rw-------`.
```bash
echo "GB_CERT_DIR=/volume1/docker/glucobite/certs" >> .env
```
⭐ **Hned teď zazálohuj `.env` mimo NAS** (správce hesel + offline, např. vytištěné v šuplíku) — jsou v něm šifrovací
klíče. Bez nich jsou zašifrovaná data ztracená. ⛔ Šifrovací klíče už nikdy neměň. Stažení na PC: ve File Station
`docker/glucobite/.env` (skrytý soubor — ve File Station *Settings* zapni zobrazení skrytých souborů) → *Download*.

📋 **Vlastní kopie vzorů:**
```bash
cp deploy/docker-compose.example.yml deploy/docker-compose.yml
```
```bash
cp deploy/nginx.example.conf deploy/nginx.conf
```
Adresa a certifikát do nginx (stejný řádek jako na mini PC):
```bash
sed -i "s#live/glucobite.example/fullchain.pem#$ADRESA.crt#; s#live/glucobite.example/privkey.pem#$ADRESA.key#; s#glucobite.example#$ADRESA#g" deploy/nginx.conf
```
```bash
grep -n "server_name\|ssl_certificate" deploy/nginx.conf
```
✅ Všude tvoje `glucobite.xxxx.ts.net` (bez `:8443`) a certifikáty `/etc/letsencrypt/glucobite.xxxx.ts.net.crt` / `.key`
(uvnitř kontejneru je složka certifikátů vždy `/etc/letsencrypt`).

## 9️⃣ Porty: 8443 místo 443 (+ limity paměti)

DSM sám používá porty **80 a 443** (a 5000/5001 pro své rozhraní). Kdyby je chtěl i nginx GlucoBite, nenastartuje.
⛔ Porty DSM **neměň** (návody „uvolni 80/443“ upravují systémové soubory DSM a aktualizace je stejně vrátí).
⇒ GlucoBite dostane **8443**, port 80 vůbec nepotřebuje:
```bash
sed -i '/"80:80"/d; s#"443:443"#"8443:443"#' deploy/docker-compose.yml
```
```bash
grep -n "8443\|80:80" deploy/docker-compose.yml
```
✅ Jediný řádek `- "8443:443"`, žádné `80:80`.

Je 8443 na NAS volný? (nic nevypíše = volný ✅):
```bash
sudo netstat -tln | grep ":8443 "
```
Když tam něco je, vyber jiné číslo (např. `9443`) a použij ho všude místo `8443` (krok 8 `--domena`, tenhle krok).

![nginx, porty a kontrola doctor na NAS](obrazky/SY-T04-nginx-porty-doctor.png)

🧠 **NAS se 2–3 GB: limity paměti** (⭐ doporučeno; na testovacím DS224+ ověřeno). Kontejnery pak nemůžou vzít víc,
než jim dáš (backend 360 MB, databáze 160 MB, nginx 32 MB, dohled 128 MB) — když by se backend nafoukl, restartuje se jen on,
ne celý NAS. Jeden příkaz (doplní řádky `mem_limit` za každé `restart: unless-stopped`):
```bash
awk '/^  [a-z_]+:$/{svc=$1} {print} /^    restart: unless-stopped/{m=(svc=="glucobite:")?"360m":(svc=="glucobite_db:")?"160m":(svc=="nginx:")?"32m":"128m"; print "    mem_limit: " m; print "    memswap_limit: " m}' deploy/docker-compose.yml > deploy/docker-compose.tmp && mv deploy/docker-compose.tmp deploy/docker-compose.yml
```
```bash
grep -c "mem_limit" deploy/docker-compose.yml
```
✅ `4`. ⚠️ Spusť ho jen **jednou** (podruhé by řádky přidal znovu — pak zopakuj oba `cp` z kroku 8 a krok 9). Při
velkém exportu nebo PDF reportu za dlouhé období může backend 360 MB překročit — v logu pak uvidíš restart; zvyš
`360m` třeba na `450m` (ručně v `deploy/docker-compose.yml`).

🧪 **Co s portem `:8443` funguje** (ověřeno ve zkušebním prostředí (virtuální stroj) 4. 11. 2026, na fyzickém telefonu
proti NAS nevyzkoušeno; na DS224+ 5. 11. 2026 HTTPS na 8443 ✅):
- ✅ appka (pole „Server“ `https://glucobite.xxxx.ts.net:8443`), přihlášení, data, report pro lékaře, pozvánky, hodinky;
- ✅ odkazy v e-mailech nesou správnou adresu i s portem — ⚠️ jen když je v `.env` vyplněné `PUBLIC_BASE_URL`
  (instalační pomocník ho z kroku 8 vyplní sám; ručně ho ⛔ nemažte, jinak odkaz na report povede na DSM);
- ⚠️ **odkaz pro obnovu hesla z e-mailu se otevře v prohlížeči, ne v appce** (Android si ověřuje odkazy na portu 443,
  který patří DSM). Nevadí: stránka vám řekne, ať v appce zvolíte *Zapomenuté heslo → Mám kód z e-mailu* a kód opíšete.
- ⭐ **Port zvolte jednou a už ho neměňte.** Appka pozná server podle adresy včetně portu — po změně (třeba na adresu
  bez portu) by telefon bral server jako nový a místní data v telefonu by vyčistil (na serveru zůstanou).

💡 Pro IT: místo `:8443` jde adresa bez portu přes **reverzní proxy DSM** (*Control Panel → Login Portal → Advanced →
Reverse Proxy*, zdroj HTTPS `glucobite.xxxx.ts.net:443` → cíl HTTPS `localhost:8443`, certifikát ts.net naimportovaný
v *Security → Certificate*). ⚠️ GlucoBite pak vidí u všech požadavků adresu proxy místo skutečné adresy klienta
(omezení počtu pokusů o přihlášení a logy). Nevyzkoušeno, ⛔ pro BFU nedoporučuji.

## 🔟 Spuštění

🩺 **Kontrola před spuštěním** (s Pythonem 3.9+ stačí `python3 deploy/glucobite.py doctor`):
```bash
sudo docker run --rm --user "$(id -u):$(id -g)" --group-add 101 -v "$PWD":/w -w /w python:3.12-alpine python deploy/glucobite.py doctor
```
✅ Jediná chyba smí být `docker neni nainstalovany` — v dočasném kontejneru Docker opravdu není, na NAS ano (krok 4).
Upozornění na `assetlinks.json` nevadí ([`deploy/README.md`](../../deploy/README.md) krok 4). `POZOR .env cte i nekdo jiny`
⇒ `chmod 600 .env` (krok 8). Jiné chyby oprav podle řádku `proc:`.

🧭 **Teď se rozhodni, kde se sestaví obraz backendu** (podle paměti z kroku 0):

| Paměť NAS | Cesta |
|---|---|
| **2–3 GB** | ⭐ **🅱️ způsob B** — obraz sestavíš na svém PC a na NAS ho jen nahraješ (NAS se nezadýchá) |
| **4 GB a víc** | **🅰️ způsob A** — sestavení přímo na NAS (jednodušší, NAS je ~5 minut vytížený) |

### 🅱️ Způsob B — obraz z PC (⭐ pro NAS se 2–3 GB)

Celý postup na PC (Docker Desktop, git, stejná verze kódu jako na NAS) je v
[NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md), kroky 1–3. Pro NAS s **Intel / AMD** (`x86_64`) sestavuješ
`linux/amd64` (pro ARM NAS `linux/arm64`). Na PC v **Git Bash**, ve složce `glucobite` (`1.54.0` nahraď svou verzí):
```bash
docker buildx build --platform linux/amd64 -f docker/Dockerfile --target production --load -t glucobite-glucobite:1.54.0 -t glucobite-glucobite:latest .
```
```bash
docker save -o glucobite-backend-1.54.0.tar glucobite-glucobite:1.54.0 glucobite-glucobite:latest
```
```bash
sha256sum glucobite-backend-1.54.0.tar > glucobite-backend-1.54.0.sha256
```
Přenos na NAS — ⚠️ s přepínačem **`-O`** (DSM má vypnuté SFTP, bez `-O` hlásí `subsystem request failed`):
```bash
scp -O glucobite-backend-1.54.0.* spravce@<adresa-nas>:/volume1/docker/glucobite/
```
✅ Soubor ~210–220 MB, v domácí síti ~2 minuty (testovací DS224+). Snímek (na zkoušce s názvy `glucobite-zkouska-…`):

![PC: sestavení amd64, uložení do souboru, přenos scp -O](obrazky/SY-T01-pc-sestaveni-a-prenos.png)

Na **NAS** (v SSH, ve složce `/volume1/docker/glucobite`) kontrola a nahrání:
```bash
sha256sum -c glucobite-backend-1.54.0.sha256
```
```bash
sudo docker load -i glucobite-backend-1.54.0.tar
```
✅ `… .tar: OK` a `Loaded image: glucobite-glucobite:1.54.0` + `…:latest` (na DS224+ 29 s).

![NAS: kontrolní součet a docker load](obrazky/SY-T02-nas-kontrola-a-docker-load.png)

Spuštění **bez sestavení** (obrazy databáze a nginx si Docker stáhne z Docker Hubu sám — na zkoušce se kvůli izolaci nahrály z PC stejně jako backend):
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env up -d --no-build
```
✅ `Container glucobite-glucobite_db-1 Healthy`, `…-glucobite-1 Started`, `…-nginx-1 Started`. ⛔ Na NAS se 2 GB už
**nikdy** `--build` ani `… build` — při aktualizaci zase nový obraz z PC (krok 13). Pokračuj „✅ Po startu (A i B)“.

![NAS: up -d --no-build](obrazky/SY-T05-spusteni-no-build.png)

💡 Soubor `.tar` můžeš po nahrání smazat (`rm glucobite-backend-1.54.0.tar`) — obraz už je v Dockeru.

### 🅰️ Způsob A — sestavení přímo na NAS (4 GB+)

(první build na Celeronu J4125 **~4 min** — změřeno, na ARM déle; NAS mezitím může být pomalejší):
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env up -d --build
```
![Sestavení obrazu přímo na NAS (způsob A)](obrazky/SY-T09-sestaveni-primo-na-nas.png)

⚠️ Testovací DS224+ se 2 GB sestavení zvládl (4 min 14 s), ale jen když GlucoBite neběžel; zatížení CPU vyskočilo na ~4
a DSM v prohlížeči reagoval pomaleji ([snímek paměti](obrazky/SY-11-sledovani-zdroju-pamet-sestaveni.png)). S 2 GB proto
⭐ způsob B.

### ✅ Po startu (A i B)

```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env run --rm --no-deps --user root --entrypoint chown glucobite -R glucobite:glucobite /app/data /app/logs
```
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env restart glucobite
```
Počkej minutu a zkontroluj databázi:
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic upgrade head
```
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic current
```
✅ Poslední řádek končí `(head)`.
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env ps
```
✅ Tři služby `glucobite` (`healthy`), `glucobite_db` (`healthy`), `nginx` ve stavu `Up`, u nginx `0.0.0.0:8443->443/tcp`.

![chown, migrace (head) a stav služeb](obrazky/SY-T06-chown-alembic-ps.png)

Kontrola HTTPS přímo na NAS:
```bash
curl -s --resolve $ADRESA:8443:127.0.0.1 https://$ADRESA:8443/api/v1/version-info
```
✅ JSON, který začíná `{"min_supported_version":…` a obsahuje `"modules"`. (Na snímku je navíc `-k`, protože zkouška
běžela se zkušebním certifikátem; s certifikátem z Tailscale ho nepotřebuješ.) Kolik GlucoBite bere paměti:
```bash
sudo docker stats --no-stream
```
✅ Na DS224+: backend ~225 MB, databáze ~55 MB, nginx ~5 MB (s limity z kroku 9 vidíš i `/ 360MiB` atd.).

![version-info, volná paměť NAS a paměť kontejnerů](obrazky/SY-T07-version-info-pamet.png)

🔑 **Instalační kód prvního správce:**
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite | grep setup_token
```
Kód `XXXX-XXXX-XXXX-XXXX` (pole `setup_kod`) platí, dokud nevznikne správce; po restartu backendu se vypíše nový —
⭐ platí **poslední** řádek. ⛔ Nikomu ho neposílej (ani na snímku obrazovky).

🐳 **V Container Manageru** teď v záložce **Container** (Zásobník) vidíš `glucobite-glucobite-1`,
`glucobite-glucobite_db-1` a `glucobite-nginx-1` se zelenou tečkou (běží):

![Container Manager — Zásobník: tři kontejnery běží](obrazky/SY-05-container-manager-zasobnik.png)

V záložce **Image** (Obrázek) jsou obrazy backendu (`latest` a číslo verze), `postgres`, `nginx` a `python`:

![Container Manager — Obrázek](obrazky/SY-06-container-manager-obrazy.png)

Dvojklik na kontejner backendu ukáže podrobnosti — s limity z kroku 9 i **Limit paměti** — a v záložce **Statistika**
graf paměti:

![Podrobnosti kontejneru: Limit paměti 360 MB](obrazky/SY-08-kontejner-limit-pameti.png)

![Statistika kontejneru: využití RAM ~240 MB](obrazky/SY-09-kontejner-statistika-ram.png)

ℹ️ Záložka **Project** (Projekt) zůstane **prázdná** — GlucoBite spuštěný příkazy z SSH se tam neukazuje, a to je
v pořádku. ⛔ **Nezakládej** GlucoBite přes *Projekt → Vytvořit* a nepoužívej *Build* / *Clean* — Container Manager by
compose spustil bez `--env-file .env` a databáze by nenastartovala (`DB_PASSWORD chybi v .env`). ⛔ Neklikej ani
**„Odebrat nepoužívané snímky“** v záložce Obrázek, když na NAS máš i jiné kontejnery. Spouštění a aktualizace dělej
příkazy z tohohle návodu.

![Projekt zůstane prázdný — nezakládej ho](obrazky/SY-07-container-manager-projekt-prazdny.png)

📱 **Telefon:** jako v [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) krok 5, jen adresa má **`:8443`**:
- v prohlížeči telefonu (s Tailscale) `https://glucobite.xxxx.ts.net:8443/api/v1/version-info` ✅ JSON
- v GlucoBite na přihlašovací obrazovce pole **Server**: `https://glucobite.xxxx.ts.net:8443`, registrace prvního účtu
  s e-mailem z kroku 8 a instalačním kódem do pole **„Kód pozvánky“** ([`deploy/README.md`](../../deploy/README.md) krok 9)
- ⌚ widget: `GB_API_BASE_URL=https://glucobite.xxxx.ts.net:8443` (host ≤ 60 znaků)

Registrace správce instalačním kódem a celé API na NAS prošly zkouškou s vymyšlenými daty; telefon a widget proti NAS
přes Tailscale jsme na DS224+ nevyzkoušeli. Výsledek nám rádi napište (lukas@glucobite.app).

## 1️⃣1️⃣ Plánovač úloh: obnova certifikátu a záloha databáze

**Control Panel → Task Scheduler → Create → Scheduled Task → User-defined script** (Plánovač úloh → Vytvořit →
Naplánovaná úloha → Skript definovaný uživatelem):

![Plánovač úloh: Vytvořit → Naplánovaná úloha → Skript definovaný uživatelem](obrazky/SY-12-planovac-vytvorit-skript.png)

U obou úloh: *General* (Obecné) → **Task** (Úloha) = jméno, **User** (Uživatel) = **`root`** (ne tvůj účet — tvůj účet by
`docker` spustit nesměl), ✅ **Enabled** (Povoleno):

![Obecné: jméno úlohy, uživatel root, Povoleno](obrazky/SY-13-planovac-obecne-root.png)

Na záložce *Schedule* (Plán) nastav čas, na *Task Settings* (Nastavení úloh) vlož skript do pole **User-defined script**.
💡 Tamtéž můžeš zapnout e-mail s výsledkem (*Send run details by email* / *only when the script terminates abnormally*).

![Nastavení úloh: pole pro skript](obrazky/SY-14-planovac-skript.png)

**A) Obnova certifikátu** — *Schedule*: **Monthly**, den **1**, čas **04:00**. Skript (uprav `xxxx`; když máš jiný svazek
nebo port, uprav i ty):
```text
ADRESA=glucobite.xxxx.ts.net; C=/volume1/docker/glucobite/certs; /var/packages/Tailscale/target/bin/tailscale cert --cert-file $C/$ADRESA.crt --key-file $C/$ADRESA.key $ADRESA && cd /volume1/docker/glucobite && /usr/local/bin/docker compose -f deploy/docker-compose.yml --env-file .env restart nginx
```

**B) Záloha databáze a složky `data/`** (fotky jídel, dokumenty) — *Schedule*: **Daily**, čas **03:30**. Skript (obě
zálohy zkontroluje, zálohy starší 14 dní smaže, výsledek zapíše do `zalohy/zaloha.log`):
```text
cd /volume1/docker/glucobite && PATH=/usr/local/bin:$PATH bash deploy/stehovani/zaloha.sh >> zalohy/zaloha.log 2>&1
```
💡 `PATH=/usr/local/bin:$PATH` — Plánovač úloh jinak `docker` nenajde (v SSH stačí `docker`).

Hned po vytvoření obě úlohy označ a dej **Run** (Spustit). Kontrola v SSH:
```bash
ls -l zalohy certs
```
```bash
tail -3 zalohy/zaloha.log
```
✅ V `zalohy` je dnešní `glucobite-<datum>.dump` **i** `glucobite-data-<datum>.tar.gz` a poslední řádek logu je
`… OK: glucobite-<datum>.dump (… polozek), glucobite-data-<datum>.tar.gz (… polozek), volno …`. `STOP: …` = záloha se
nepovedla (důvod je na tom řádku) — vadný soubor skript nenechá.
🧪 Na testovacím DS224+ prošla ručně v SSH záloha databáze (0,3 MB, `pg_restore -l` = 848; snímek níž) a po restartu
všech kontejnerů běželo dál (`"status":"ok"`). Skript `zaloha.sh` (databáze + `data/`) prošel 9. 11. 2026 na
PC v Dockeru; na NAS a **z Plánovače úloh** nevyzkoušeno. Když je cesta k `docker` jiná, v SSH ji zjistíš `which docker`.

![Záloha pg_dump, kontrola pg_restore a restart kontejnerů](obrazky/SY-T08-zaloha-a-restart.png)

## 1️⃣2️⃣ Hyper Backup: kopie mimo NAS

⭐ **Záloha na stejném NAS není záloha.** Když NAS odejde (porucha, krádež, požár, šifrovací vir), odejdou data i zálohy.

1. **Package Center** → **Hyper Backup** → Install.
2. Hyper Backup → **+** → **Data backup task** (Úloha zálohování dat) → cíl: ⭐ **USB disk**, **jiný Synology NAS**
   (s *Hyper Backup Vault*) nebo **cloud** (Synology C2 a další).
3. **Složky:** zaškrtni `docker` → `glucobite` (stačí celá; jsou v ní `zalohy/`, `data/` s dokumenty a fotkami, `.env`,
   `certs/` a tvoje nastavení `deploy/`).
4. ⭐ Zapni **Client-side encryption** (šifrování na straně klienta) — záloha obsahuje šifrovací klíče a zdravotní data.
   Heslo / klíč k záloze ulož **offline** (bez něj zálohu neobnovíš).
5. *Schedule*: denně, **po** záloze databáze (např. **04:30**). *Rotation*: např. posledních 30 verzí.
6. Jednou si zkus **obnovit** jeden `.dump` a `glucobite-data-….tar.gz` (Hyper Backup → *Backup Explorer*) — nevyzkoušená
   záloha je jen naděje. Celá obnova po havárii NAS: [NAVOD-OBNOVA-PO-HAVARII.md](NAVOD-OBNOVA-PO-HAVARII.md).

✅ Hotová úloha ukazuje **Úspěch** a čas poslední zálohy; **Zálohovat teď** ji spustí hned (údaje úlohy na snímku jsou
rozmazané). Úloha se složkou `glucobite` na testovacím NAS nevznikala.

![Hyper Backup: úloha ve stavu Úspěch, Zálohovat teď](obrazky/SY-15-hyper-backup-prehled.png)

ℹ️ Proč nestačí zálohovat kontejnery: databáze žije ve svazku Dockeru (`postgres_data`) ve skryté systémové složce
`@docker`, kterou Hyper Backup nevidí — a kopírovat soubory běžící databáze stejně nejde. Proto denní záloha (krok 11 B:
databáze + `data/`) do `zalohy/` a teprve tu Hyper Backup odnese pryč.

## 1️⃣3️⃣ Aktualizace

| Co | Jak |
|---|---|
| DSM | automaticky důležité (krok 2); velké verze (např. 7.3 → 7.4) ručně, **po** záloze |
| Container Manager, Tailscale | Package Center, automaticky; po aktualizaci Tailscale spusť úlohu `Tailscale TUN` (krok 5) |
| GlucoBite | ručně, níž |

GlucoBite (v SSH, z `/volume1/docker/glucobite`). Nejdřív záloha — v Task Scheduleru úlohu B označ → **Run**. Pak nový kód
(git; u varianty ZIP nahraj novou verzi **přes** starou a ⛔ nepřepiš `.env`, `deploy/docker-compose.yml`,
`deploy/nginx.conf`, `data/`, `certs/`, `zalohy/`):
```bash
git pull
```
- 🅱️ **NAS se 2–3 GB:** nový obraz sestav na PC ze **stejné verze kódu**, přenes a nahraj (`scp -O`, `sha256sum -c`,
  `sudo docker load -i …` jako v kroku 10 B), pak:
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env up -d --no-build
```
- 🅰️ **NAS 4 GB+:**
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env up -d --build
```
Pak u obou:
```bash
sudo docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic upgrade head
```
Úklid starých obrazů (jen nepoužívaných **bez jména**, ⛔ ne `docker system prune` — na NAS můžou být i jiné kontejnery):
```bash
sudo docker image prune -f
```
Další podrobnosti: [`deploy/README.md`](../../deploy/README.md) kroky 5–6.

🔄 **Aktualizace na novou verzi** (⭐ přímo na serveru, nebo sestavení na silném PC pro slabý server) a návrat ke staré
verzi: [NAVOD-SESTAVENI-NA-PC.md](NAVOD-SESTAVENI-NA-PC.md).

## ⚠️ Na co dát pozor na NAS

| Téma | Co s tím |
|---|---|
| 🧠 **RAM** | málo paměti = NAS se zpomalí pro všechno (i sdílení souborů). V **Resource Monitor** (Sledování zdrojů) → **Paměť** sleduj využití — na testovacím DS224+ s GlucoBite **~60 %** (snímek níž); při trvale > 85 % nebo rostoucím swapu dokup RAM. Limity paměti: krok 9 |
| 💽 **na NAS jsou i jiná data** | chyba v příkazu se může dotknout všeho ⇒ pracuj jen ve `/volume1/docker/glucobite`; ⛔ `rm -rf`, `docker system prune`, mazání svazků, „Odebrat nepoužívané snímky“ |
| 💾 **zálohy jinam** | Hyper Backup na USB / jiný NAS / cloud (krok 12); `.env` navíc offline |
| 😴 **uspávání** | ⛔ plán vypínání; hibernace disků viz krok 2 |
| 🔌 **výpadek proudu** | „Restart automatically…“ (krok 2); 💡 UPS připojená k NAS (DSM ji umí hlídat a NAS korektně vypnout) |
| 🌐 **QuickConnect / porty na routeru** | ⛔ GlucoBite přes ně nepouštěj; přístup jen přes Tailscale |
| 🔐 **účet DSM** | dlouhé heslo + **2FA**; ⛔ výchozí účet `admin` nepoužívej (bývá vypnutý — tak ho nech) |
| 🧱 **Container Manager UI** | ⛔ *Project → Create / Build / Clean* pro GlucoBite (krok 10) |
| 🔢 **svazek** | když `docker` není na `volume1`, uprav cesty ve všech příkazech a úlohách |
| 🩺 **dohledové centrum** | volitelné, jen `127.0.0.1:8876` na NAS — přístup přes SSH tunel; viz `deploy/README-dohled.md` v repu. Na NAS nevyzkoušeno; s 2 GB ⛔ nedoporučuji |
| 🚚 **stěhování** | [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) — na NAS nevyzkoušeno, `zabal.sh` potřebuje `gpg`, který DSM nemusí mít |

![Sledování zdrojů → Paměť: NAS 2 GB s běžícím GlucoBite, využití 60 %](obrazky/SY-10-sledovani-zdroju-pamet-bezi.png)

## ✅ Hotovo, když…

- [ ] model a RAM odpovídají kroku 0 (x86_64 / aarch64; ⭐ 4 GB+, při 2 GB způsob B a limity paměti)
- [ ] `sudo docker compose version` na NAS funguje
- [ ] `sudo tailscale status` ukazuje `glucobite` s `100.x.y.z`, u NAS je **Key expiry disabled**
- [ ] `ls -l .env` začíná `-rw-------`
- [ ] `sudo docker compose … ps` ukazuje 3 služby `Up`, databáze `healthy`, nginx na `8443`
- [ ] `alembic current` končí `(head)`
- [ ] v telefonu s Tailscale se otevře `https://glucobite.xxxx.ts.net:8443/api/v1/version-info` (JSON)
- [ ] první účet (správce) je založený v appce
- [ ] `.env` je zazálohovaný **mimo** NAS
- [ ] v Task Scheduleru jsou 3 úlohy (TUN, certifikát, záloha) a druhý den ráno je v `zalohy/` nový `.dump` **i**
  `glucobite-data-….tar.gz` (a v `zalohy/zaloha.log` dnešní `OK:`)
- [ ] Hyper Backup úloha proběhla (zelená) a obnova jednoho souboru jde
- [ ] po restartu NAS (*Restart* v DSM) se appka po pár minutách zase připojí
- [ ] alarmy **oficiální aplikace senzoru** jsou zapnuté

## 🆘 Když uvidíš…

| Když uvidíš… | Co to znamená | Co s tím |
|---|---|---|
| Container Manager v Package Center chybí | model / DSM ho nemá | krok 0; aktualizuj DSM na 7.2.1+; jinak [mini PC](NAVOD-MINIPC-UBUNTU.md) |
| `uname -m` → `armv7l` | 32bitový NAS | ⛔ GlucoBite na něm nepoběží |
| `ssh: connect … Connection refused` | SSH vypnuté | krok 4 |
| `no matching cipher found` | úroveň šifrování SSH v DSM | krok 4: *Rozšířená nastavení → Vysoká* |
| `Permission denied` při `ssh` | účet není v *administrators*, nebo heslo | **Control Panel → User & Group**; heslo DSM |
| `permission denied … docker.sock` | chybí `sudo` | piš `sudo docker …` |
| `sudo: docker: command not found` | příkaz běží mimo běžné přihlášení (skript, úloha) | v úlohách a skriptech plná cesta `/usr/local/bin/docker` |
| `docker: 'compose' is not a docker command` | starý Container Manager | Package Center → aktualizovat |
| `python3: not found` / `AttributeError … removeprefix` | Python chybí nebo je starší než 3.9 | použij variantu s `sudo docker run … python:3.12-alpine` (krok 8) |
| `PermissionError: [Errno 13] Permission denied: '/w/.env'` | kontejner nemá práva na sdílenou složku `docker` (ACL DSM) | do příkazu přidej `--group-add 101` (krok 8); `id -G` musí obsahovat `101` |
| `POZOR .env cte i nekdo jiny` (doctor) | `.env` má na NAS širší práva | `chmod 600 .env` (krok 8) |
| `.env uz existuje` | `.env` už máš — ⛔ nic se nepřepsalo | ✅ správně; nový prázdný server ⇒ `.env` přesuň jinam a `install` znovu |
| `scp`: `subsystem request failed on channel 0` / `Connection closed` | DSM má vypnuté SFTP | `scp -O …` (krok 10 B) |
| `tailscale cert`: `unknown flag` / `permission` | starší Tailscale / chybí TUN úloha | aktualizuj balíček Tailscale (`.spk`), spusť úlohu `Tailscale TUN`, zkus znovu; jinak napiš (lukas@glucobite.app) |
| `tailscale cert`: `does not support getting TLS certs` | HTTPS v administraci vypnuté | [NAVOD-TAILSCALE.md](NAVOD-TAILSCALE.md) krok 3 |
| `Bind for 0.0.0.0:443 failed: port is already allocated` | v compose zůstal port 443 (patří DSM) | krok 9 (`sed` a `grep`) |
| `… :8443 … already allocated` | 8443 používá něco jiného | jiný port (krok 9) |
| `No such image: glucobite-glucobite:latest` | způsob B: obraz z PC není nahraný nebo má jiné jméno | `sudo docker load -i …` (krok 10 B); obraz musí být `glucobite-glucobite:latest` |
| `exec format error` | obraz z PC pro jiný procesor | na PC znovu s `--platform linux/amd64` (Intel/AMD NAS) nebo `linux/arm64` (ARM NAS) |
| `DB_PASSWORD chybi v .env` | compose spuštěné bez `--env-file .env` (např. z UI Container Manageru) | spouštěj jen příkazy z kroku 10, z `/volume1/docker/glucobite` |
| nginx se pořád restartuje, `logs nginx` → `cannot load certificate` | chybí certifikát / jiné jméno | `ls certs`; jméno musí přesně sedět s `$ADRESA`; v `.env` `GB_CERT_DIR=/volume1/docker/glucobite/certs` |
| build spadne `Killed` / `exit code 137` | došla paměť | způsob B (krok 10); trvale ⇒ dokup RAM |
| backend se sám restartuje, v `docker inspect` `OOMKilled: true` | narazil na limit paměti z kroku 9 | zvyš `mem_limit` backendu (např. `450m`) a `up -d --no-build` |
| `storage.*` / `logging.file_handler_failed` v logu backendu | backend nesmí psát do `data/` / `logs/` | zopakuj `… run --rm --no-deps --user root --entrypoint chown …` a `restart` (krok 10) |
| telefon: „nedosažitelný server“ | Tailscale v telefonu vypnutý, firewall DSM, chybí `:8443` | zapni Tailscale; pravidlo firewallu `100.64.0.0/255.192.0.0` (krok 5); adresa s `:8443` |
| po 3 měsících chyba certifikátu | neproběhla úloha A | Task Scheduler → úloha certifikátu → *Run*, výsledek v *Action → View Result* |
| v `zalohy/` nic nového | úloha B neproběhla / jiný svazek | Task Scheduler → *View Result*; `tail -3 zalohy/zaloha.log`; zkontroluj cestu `/volume1` |

⛔ Do chatu (s AI ani s nikým) nikdy nevkládej obsah `.env`, hesla, instalační kód ani klíče.

## 🧪 Zkouška na DS224+ (5. 11. 2026)

**Testovací NAS:** Synology DS224+, Intel Celeron J4125 (x86_64), **2 GB RAM** (DSM vidí 1,75 GB), DSM 7.4.1-90080
Update 1, Container Manager / Docker 24.0.2, Compose v2.20.1, svazek s ~8 TB volného místa. Na NAS běžely jeho běžné
balíčky (sdílení souborů, Hyper Backup — během zkoušky nezálohoval). **PC:** Windows 11,
Docker Desktop 29.9. Data i klíče **vymyšlené**, certifikát zkušební (proto `curl -k`), port jen `8443`, vše ve zkušební
složce a pod jmény `glucobite-zkouska-*`. Každý kontejner měl limit paměti (krok 9). Celou dobu běžel hlídač paměti
(každých 10 s), který by zkoušku zastavil při volné paměti pod 150 MB nebo při nárůstu swapu o 0,5 GB — **nezasáhl**.

| # | Krok | Výsledek |
|---|---|---|
| 0 | výchozí stav bez GlucoBite | volných ~0,64 GB z 1,75 GB, swap 1,0 GB obsazený, zátěž CPU ~0,5 |
| 1 | **B:** obraz backendu 1.54.0 sestavený na PC (`linux/amd64`), `docker save` | soubor 209–218 MB |
| 2 | přenos `scp` | bez `-O` ⛔ `subsystem request failed`; s `-O` ✅, 218 MB ~2 min |
| 3 | `sha256sum -c`, `docker load` | ✅ OK, 29 s |
| 4 | `glucobite.py install` v `python:3.12-alpine` | ⛔ `PermissionError` (ACL sdílené složky) ⇒ s `--group-add 101` ✅; `doctor` ✅ (po `chmod 600 .env` bez `POZOR`) |
| 5 | `up -d --no-build` | ✅ HTTP 200 za **46 s** od spuštění |
| 6 | `chown`, `restart`, `alembic` | ✅ `0107 (head)`, `version-info` a `/api/health` OK (`database`, `storage` `ok`) |
| 7 | zátěž: správce s instalačním kódem, pozvánka, pacient, 288 vymyšlených měření, statistiky, report pro lékaře | ✅ **18 / 18**, report HTML 2,1 s, celé za 11 s |
| 8 | paměť v klidu po 10 minutách | backend 225 MB, DB 54 MB, nginx 5 MB; NAS volných **470 MB**, swap 1,15 GB (+0,15) |
| 9 | `docker restart` všech tří kontejnerů | ✅ HTTP 200 za 32 s, 288 měření zůstalo |
| 10 | **A:** sestavení přímo na NAS (GlucoBite zastavený, volných 0,77 GB) | ✅ **4 min 14 s**, volných nejníž 0,54 GB, swap +0,01 GB, zátěž CPU až ~4; DSM v prohlížeči pomalejší |
| 11 | start s obrazem sestaveným na NAS | ✅ HTTP 200 za 35 s, data zůstala, `(head)` |
| 12 | `pg_dump` do `zalohy/`, `pg_restore -l`, `compose restart` | ✅ 0,3 MB, 848 položek, `"status":"ok"` |
| 13 | úklid | kontejnery, svazek, síť, obrazy a zkušební složka smazány; volná paměť zpět na ~0,75 GB |

Nejnižší volná paměť za celou zkoušku: **0,41 GB**; nejvyšší swap 1,18 GB (+0,17 GB). DSM zůstal celou dobu použitelný.

**Na NAS nevyzkoušeno:** Tailscale (balíček, TUN, `tailscale cert`), telefon a widget, úlohy spuštěné z Plánovače úloh
(dialog jen otevřen a zavřen), Hyper Backup složky `glucobite`, restart celého NAS, dohledové centrum, NAS s ARM
procesorem, NAS se 4 GB+.

## 🔗 Oficiální dokumentace (anglicky)

- poznámky k vydání Container Manageru: `https://www.synology.com/releaseNote/ContainerManager`
- procesor a architektura modelů: `https://kb.synology.com/en-global/DSM/tutorial/What_kind_of_CPU_does_my_NAS_have`
- SSH v DSM: nápověda DSM → *Terminal & SNMP*
- Tailscale na Synology: `https://tailscale.com/kb/1131/synology`
- HTTPS certifikáty Tailscale: `https://tailscale.com/kb/1153/enabling-https`
- Hyper Backup: nápověda DSM → *Hyper Backup*

📖 Další varianty: [NAVOD-VPS.md](NAVOD-VPS.md) · [NAVOD-RASPBERRY-TAILSCALE.md](NAVOD-RASPBERRY-TAILSCALE.md) · [NAVOD-MINIPC-UBUNTU.md](NAVOD-MINIPC-UBUNTU.md).
Obecný postup instalace: [`deploy/README.md`](../../deploy/README.md).
