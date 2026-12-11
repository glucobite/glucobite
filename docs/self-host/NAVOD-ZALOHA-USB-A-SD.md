# 💾 Zálohy GlucoBite na USB flashku, šetření SD karty a pozdější přechod na SSD — návod krok za krokem

> 📅 **Stav ke 4. 11. 2026** (denní záloha sjednocená se skriptem `deploy/stehovani/zaloha.sh` 9. 11. 2026). Raspberry Pi OS, Docker a programy se vyvíjejí — princip zůstává.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci senzoru,
> ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy zapnuté.
> 🧭 **Pro koho:** máš GlucoBite na Raspberry Pi (nebo jiném malém Linuxu) a začínáš **levně na SD kartě**. Tady je, jak
> mít **každý den zálohu na USB flashce**, jak SD kartu **méně opotřebovávat** a jak později **přejít na SSD**.
> 🧪 **Ověřeno 4. 11. 2026 na Raspberry Pi 3 B+** (Raspberry Pi OS Lite 64bit, vymyšlená data): skript zálohy, připojení
> podle UUID s `nofail`, start Pi **bez** flashky, šetření SD karty, stěhovací balík `zabal.sh`. Flashka při zkoušce
> nebyla — místo ní posloužil **náhradní disk v souboru** (`/dev/loop1`); se skutečnou flashkou je postup stejný, jen
> se jmenuje `/dev/sda1`. 🧪 9. 11. 2026 ve Zkušebně (izolované servery v Dockeru na PC, vymyšlená data): sjednocený
> skript `deploy/stehovani/zaloha.sh` (stejné příkazy jako dřív, navíc kontrola archivu `data/`) a **obnova na nový
> server** z jeho zálohy ([NAVOD-OBNOVA-PO-HAVARII.md](NAVOD-OBNOVA-PO-HAVARII.md)). 🧪 **25. 11. 2026 ve VM** (Ubuntu,
> GlucoBite s vymyšlenými daty): celá kapitola 1️⃣ a 2️⃣ doslova na samostatném 8GB disku připraveném jako **nová flashka
> z obchodu** (FAT32, jméno `FLASHKA`, `fotka.jpg`) — formátování, `fstab` s `nofail`, první záloha `OK` za 0,8 s,
> **skutečný noční běh z cronu**, start **bez** flashky (čeká 10 s, pak naběhne; skript `STOP`, nic na systémový disk)
> a znovu s ní. Zápis a 12 snímků `RPI-ZAL-01…12`: `docs/navody/apk-sestaveni/vm-zkousky/zalohy-usb-2026-11-25/`.
> 🧪 **25. 11. 2026 na skutečném Raspberry Pi 3 B+:** záloha na SD kartu 128 GB v USB čtečce (místo flashky, chová se
> stejně) a obnova na novou kartu podle [NAVOD-OBNOVA-PO-HAVARII.md](NAVOD-OBNOVA-PO-HAVARII.md). Přechod na SSD nevyzkoušen.
> 💻 Každý příkaz je na **samostatném řádku**.
> ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

Flashka ext4 (exFAT nevyzkoušen), `/etc/fstab` podle **UUID** s `nofail,x-systemd.device-timeout=10s` ⇒ Pi naběhne i bez
flashky. Denní záloha (cron uživatele v `docker` skupině) = `deploy/stehovani/zaloha.sh --cil … --pripojeno …` (stejný
skript jako u mini PC a NAS): `pg_dump -Fc` přes `docker compose exec -T glucobite_db`, kontrola `pg_restore -l` > 0,
složka `data/` **přes kontejner backendu** (`exec -T glucobite tar -czf - -C /app/data .` — na hostiteli patří uživateli
kontejneru ⇒ `Permission denied`), kontrola `tar -tzf` > 0, zápis přes `.tmp`, rotace 14 dní, `mountpoint -q` jinak STOP. `.env`
(šifrovací klíče) ⛔ na flashku ne — offline zvlášť. SD karta: Raspberry Pi OS má už `noatime` a swap v **zram** (v RAM,
nepíše na kartu); přidej `journald` `Storage=volatile`; logy Dockeru má vzor compose omezené (`10m × 3`). log2ram
nevyzkoušen. Na SSD: ⭐ nová instalace na SSD + `deploy/stehovani/` (`zabal.sh` na Pi 🧪 prošel); Pi 3 B+ umí start z USB
z výroby, Pi 4/5 viz [Raspberry návod](NAVOD-RASPBERRY-TAILSCALE.md).

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎.

```text
Návod: Zálohy GlucoBite na USB flashku, šetření SD karty a pozdější přechod na SSD

Jsi můj trpělivý průvodce. Pomáháš mi zálohovat vlastní server aplikace GlucoBite na USB flashku,
šetřit SD kartu v Raspberry Pi a později přejít na SSD disk.
GlucoBite je aplikace ve vývoji, kterou si člověk sestavuje a provozuje sám, na vlastní odpovědnost.
Server běží v Dockeru (backend, databáze PostgreSQL, nginx) na Raspberry Pi nebo jiném malém Linuxu.
Postupuji podle tohoto návodu: <ADRESA-TOHOTO-NÁVODU>
Pokud odkaz neumíš otevřít, řekni mi to a já ti celý text návodu vložím sem do chatu.

Pravidla:
1. Nejdřív si návod přečti. Pak mě veď krok po kroku – vždy jen jeden krok a počkej, až napíšu, jak to dopadlo.
2. Mluv jednoduchou češtinou. Odborná slova hned vysvětli. Jsem začátečník.
3. Když potřebuješ vidět, co mám na obrazovce, požádej mě o snímek obrazovky nebo fotku.
4. Nikdy po mně nechtěj hesla, klíče, tokeny, instalační kódy ani obsah souboru .env.
   Když je omylem pošlu, upozorni mě, ať je změním, a dál je nepoužívej.
5. Nikdy mi neraď příkazy, které mažou disk nebo databázi (mkfs na špatný disk, dd, "docker compose down -v",
   "docker system prune -a --volumes"), pokud to návod výslovně neříká – a i pak se mě nejdřív zeptej,
   jestli je to opravdu správný disk (podle velikosti z lsblk).
6. Drž se návodu a nic si nevymýšlej. Když si nejsi jistý nebo to návod neříká, zastav se a napiš:
   „Tady si nejsem jistý – zeptejte se (lukas@glucobite.app) nebo se podívejte do oficiální dokumentace.“
7. Příkazy mi dávej po jednom, každý v bloku na zkopírování, a řekni, co mám po spuštění vidět.
Začni tím, že se mě zeptáš, na jakém počítači server běží, jestli mám flashku a ve kterém kroku návodu jsem.
```

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód ani klíče.

## 🧠 Jak to funguje (30 s)

```text
 Raspberry Pi (SD karta)                       USB flashka (/mnt/zaloha-usb)
 ┌───────────────────────────┐   každou noc   ┌──────────────────────────────┐
 │ databáze  ──pg_dump──────────────────────► │ glucobite-2026-11-09.dump    │
 │ data/     ──tar (přes kontejner)─────────► │ glucobite-data-2026-11-09…gz │
 │ .env (klíče) ⛔ sem ne → zvlášť offline     │ … posledních 14 dní          │
 └───────────────────────────┘                └──────────────────────────────┘
```

⭐ Záloha na flashce v Pi chrání před **odchodem SD karty**. Před požárem / krádeží nechrání ⇒ jednou za čas si zálohu
zkopíruj i **jinam** (PC, druhá flashka v šuplíku). A **`.env`** (šifrovací klíče) ulož offline zvlášť — bez něj jsou
zašifrovaná data v záloze nečitelná ([NAVOD-DOCKER-OBECNE.md](NAVOD-DOCKER-OBECNE.md), „💾 Zálohy“).

## 1️⃣ Flashka: připravit a připojit natrvalo

1. Zastrč flashku do Pi. Najdi ji (podle **velikosti** — `lsblk -f` samotné velikost neukazuje, VM 25. 11. 2026):
```bash
lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS
```
   Flashka bývá `sda` s oddílem `sda1` (systém Pi je na SD kartě `mmcblk0`): disk velikosti flashky, **bez** přípojného
   bodu, nová z obchodu obvykle `vfat` nebo `exfat`. ⚠️ Zkontroluj velikost — ať nesáhneš na jiný disk.
2. ⚠️ **Jen nová / prázdná flashka:** naformátuj na `ext4`. *Formátování připraví flashku tak, aby na ni Linux uměl
   ukládat — jako když nový sešit nalinkuješ; přitom se z flashky **nevratně smaže všechno**, co na ní bylo.* `sda1`
   uprav podle `lsblk`:
```bash
sudo mkfs.ext4 -L GBZALOHA /dev/sda1
```
   Zeptá-li se `/dev/sda1 contains a vfat file system labelled '…'` / `Proceed anyway? (y,N)` (u nové flashky vždy),
   napiš **`y`** a Enter — **jen** když velikost sedí na flashku. (`N` nebo jen Enter = nic se nestane.) Konec:
   `Writing superblocks and filesystem accounting information: done`.
3. Zjisti její **UUID** (jedinečné jméno, nezmění se, ani když flashku zastrčíš do jiného portu):
```bash
sudo blkid /dev/sda1
```
4. Složka pro flashku:
```bash
sudo mkdir -p /mnt/zaloha-usb
```
5. Zápis do `/etc/fstab` (⭐ `nofail` = Pi naběhne i **bez** flashky; `<UUID>` nahraď svým):
```bash
echo 'UUID=<UUID> /mnt/zaloha-usb ext4 defaults,noatime,nofail,x-systemd.device-timeout=10s 0 2' | sudo tee -a /etc/fstab
```
```bash
sudo systemctl daemon-reload
```
```bash
sudo mount -a
```
```bash
findmnt /mnt/zaloha-usb
```
✅ Řádek s `/mnt/zaloha-usb`. Pak flashku předej svému uživateli:
```bash
sudo chown gb:gb /mnt/zaloha-usb
```
Složka `lost+found` na flashce je normální (patří k ext4), nemaž ji.

⚠️ Flashka zastrčená **za běhu** se sama **nepřipojí** (připojí se až při startu Pi) ⇒ po zastrčení:
```bash
sudo mount -a
```

📸 Zkouška 4. 11. 2026 (místo flashky náhradní disk `loop1`; ve VM 25. 11. totéž s novou flashkou, snímky `RPI-ZAL-01…05`):

![Flashka podle UUID s nofail](obrazky/ZAL-T01-flashka-fstab-uuid.png)

## 2️⃣ Denní záloha (skript + cron)

Vytvoř soubor `/home/gb/zaloha-usb.sh` (např. `nano /home/gb/zaloha-usb.sh`) s tímto obsahem — volá společný
zálohovací skript GlucoBite (stejný jako u mini PC a NAS), jen mu řekne, že záloha patří na flashku:

```bash
#!/bin/bash
# zaloha-usb.sh - denni zaloha GlucoBite na USB flashku (databaze + slozka data/, obe zkontrolovane).
# Spousti cron uzivatele gb (clen skupiny docker). .env sem NEPATRI (klice zvlast, offline).
# Kdyz flashka neni pripojena: STOP a na SD kartu se nic nezapise.
exec bash /opt/glucobite/deploy/stehovani/zaloha.sh --cil /mnt/zaloha-usb/glucobite --pripojeno /mnt/zaloha-usb --dny 14
```

Co skript udělá: databázi zazálohuje a zkontroluje, že jde přečíst (`pg_restore -l`); složku `data/` (fotky jídel,
dokumenty) zabalí **uvnitř kontejneru backendu** a zkontroluje, že archiv jde celý přečíst (`tar -tzf`); hotové soubory
přejmenuje z `.tmp` až po kontrole; zálohy starší 14 dní smaže.

Spustitelný a první zkouška ručně:
```bash
chmod +x /home/gb/zaloha-usb.sh
```
```bash
/home/gb/zaloha-usb.sh
```
✅ řádek `<datum> <čas> OK: glucobite-<datum>.dump (… polozek), glucobite-data-<datum>.tar.gz (… polozek), volno …`
(začíná datem a časem). ⚠️ **Máš už denní zálohu z jiného návodu?** `crontab -l` ukáže řádek se `zaloha.sh` (bez
`--cil /mnt/zaloha-usb…`) ⇒ ten **nahraď** (`crontab -e`, řádek smaž), nepřidávej druhý — jinak poběží ve 3:30 obě a ta
stará dál píše na SD kartu (VM 25. 11. 2026). Každou noc ve 3:30 (log do `zaloha-usb.log`):
```bash
(crontab -l 2>/dev/null; echo '30 3 * * * /home/gb/zaloha-usb.sh >> /home/gb/zaloha-usb.log 2>&1') | crontab -
```
```bash
crontab -l
```
Jednou za čas se podívej, že zálohy přibývají:
```bash
tail -3 /home/gb/zaloha-usb.log
```

📸 Zkouška 4. 11. 2026 na Pi 3 B+ (ještě s předchozí podobou skriptu — soubory se tehdy jmenovaly `db-<datum>.dump` a
`data-<datum>.tgz`; obnova umí oba tvary): záloha za ~5 s (malá zkušební databáze), a co se stane, když flashka chybí
(`STOP`, kód 1, nic se nezapíše na SD kartu):

![Denní záloha na flashku a chybějící flashka](obrazky/ZAL-T02-denni-zaloha-na-flashku.png)

📸 Restart Pi **bez** flashky — díky `nofail` naběhlo všechno normálně (zkouška: ~1 min 15 s start systému, GlucoBite
odpovídal za ~2,5 min), záloha hlásí `STOP`:

![Start bez flashky díky nofail](obrazky/ZAL-T05-start-bez-flashky-nofail.png)

↩️ **Obnova ze zálohy** (SD karta odešla, Pi je nové, …): [NAVOD-OBNOVA-PO-HAVARII.md](NAVOD-OBNOVA-PO-HAVARII.md) —
z flashky vezmeš nejnovější `glucobite-<datum>.dump` + `glucobite-data-<datum>.tar.gz` (nebo starší `db-…dump` +
`data-….tgz`) a `.env` ze své offline zálohy klíčů. 🧪 Obnova databáze **i** složky `data/` na nový server ověřena ve
Zkušebně 9. 11. 2026 a 25. 11. 2026 na skutečném Raspberry Pi 3 B+.

## 3️⃣ Méně zápisů na SD kartu

SD karta snese omezený počet zápisů. GlucoBite zapisuje hlavně do databáze (to omezit nejde — proto zálohy a později SSD).
Zbytek se dá ušetřit:

| Co | Stav na Raspberry Pi OS Lite (64bit, 4. 11. 2026) | Co udělat |
|---|---|---|
| `noatime` (nezapisovat čas každého čtení) | ✅ už nastaveno z výroby | nic |
| swap | ✅ **zram** = komprimovaný swap v RAM, na kartu nepíše | nic |
| systémový deník (journald) | píše na kartu | ⭐ přesunout do RAM (níž) — ⚠️ po restartu se staré záznamy ztratí |
| logy Dockeru | ✅ vzor compose je omezuje na 3 × 10 MB na kontejner | nic |
| log2ram (logy v RAM, zápis jednou za den) | nevyzkoušeno | volitelně, program třetí strany |

journald do RAM (max 30 MB):
```bash
sudo mkdir -p /etc/systemd/journald.conf.d
```
```bash
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=30M\n' | sudo tee /etc/systemd/journald.conf.d/sd-karta.conf
```
```bash
sudo systemctl restart systemd-journald
```

![Méně zápisů na SD kartu](obrazky/ZAL-T03-mene-zapisu-na-sd.png)

## 4️⃣ Později: ze SD karty na SSD

⭐ **Nejjistější cesta = nová instalace na SSD + přestěhování dat** nástrojem projektu (stejný postup jako přechod na
jiný server, [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md)):

1. Na **starém** systému (SD karta) zabal server do šifrovaného balíku — rovnou na flashku:
```bash
cd /opt/glucobite
```
```bash
bash deploy/stehovani/zabal.sh --vystup /mnt/zaloha-usb
```
   Heslo balíku zadáš 2× (neukazuje se), ⭐ ulož ho ve správci hesel. 🧪 Na Pi 3 B+ prošlo za ~1 min 20 s (backend se na
   chvíli zastaví a sám se zase pustí).
2. SSD zapiš na PC v Raspberry Pi Imageru stejně jako kartu ([Raspberry návod](NAVOD-RASPBERRY-TAILSCALE.md),
   „🖼️ Imager krok za krokem“), SD kartu z Pi vytáhni (⭐ schovej ji — je to tvoje cesta zpátky), SSD připoj do USB.
3. Na **novém** systému kroky 1, 2 a 5 Raspberry návodu, ale ⛔ bez spuštění — pak `rozbal.sh` s balíkem z flashky
   podle [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) kroky 0 a 3.

📸 Stěhovací balík na Pi 3 B+ (zkouška: heslo bylo ze souboru — to jde jen u automatické zkoušky, ty ho zadáš ručně):

![Stěhovací balík na flashku](obrazky/ZAL-T04-stehovaci-balik-na-pi.png)

| Start z USB disku | |
|---|---|
| **Pi 3 B+** | umí start z USB z výroby (🧪 zkušební kus: `vcgencmd otp_dump \| grep ^17:` = `3020000a`, bit pro USB start zapnutý); ⚠️ Pi 3 má jen USB 2 ⇒ SSD je spolehlivější než karta, ale ne rychlejší jako u Pi 4/5 |
| **Pi 4 / Pi 5** | viz [Raspberry návod](NAVOD-RASPBERRY-TAILSCALE.md), „💡 Spouštění ze SSD“ |

💡 Kopie celé karty na SSD (`dd`, program `rpi-clone`, „SD Card Copier“ v systému s plochou) je taky možná, ale
nevyzkoušená; ⛔ `dd` se špatným cílem smaže jiný disk. Proto ⭐ cesta přes stěhovací balík výš.

## ⚠️ Pasti

| Past | Co s tím |
|---|---|
| `tar: … Permission denied` u složky `data/` | soubory patří uživateli kontejneru ⇒ balit přes kontejner (skript výš to dělá) |
| záloha „OK“, ale soubor je prázdný | skript kontroluje databázi (`pg_restore -l`) i archiv `data/` (`tar -tzf`) a jinak hlásí `STOP` |
| Pi nenaběhne bez flashky | v `/etc/fstab` chybí `nofail` ⇒ doplň (krok 1.5) |
| skript `STOP: disk neni pripojeny`, flashka přitom zastrčená | zastrčená za běhu ⇒ `sudo mount -a` (krok 1); `findmnt /mnt/zaloha-usb` pak ukáže řádek |
| flashka ve FAT / exFAT | nevyzkoušeno; ⭐ ext4 (všechny zkoušky běžely na ext4) |
| `.env` na flashce | ⛔ obsahuje šifrovací klíče — ulož ho offline zvlášť (správce hesel, šifrovaný disk) |
| jediná záloha leží vedle Pi | před požárem / krádeží nechrání ⇒ občas kopie jinam |

<sub>📖 Zdroj: zkouška na Raspberry Pi 3 B+ 4. 11. 2026 (vymyšlená data), zkouška obnovy ve Zkušebně 9. 11. 2026,
`deploy/docker-compose.example.yml`, `deploy/stehovani/zaloha.sh`, `deploy/stehovani/zabal.sh`, [NAVOD-RASPBERRY-TAILSCALE.md](NAVOD-RASPBERRY-TAILSCALE.md).</sub>
