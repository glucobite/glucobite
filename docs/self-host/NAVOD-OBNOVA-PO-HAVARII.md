# 🛟 Obnova po havárii — „server umřel, mám jen zálohu“ — návod krok za krokem

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost. Je to doplněk k oficiální aplikaci
> senzoru, ⛔ ne její náhrada — alarmy oficiální aplikace nech vždy (a během obnovy zvlášť) zapnuté.
> 🧭 **Pro koho:** tvůj server GlucoBite (Raspberry Pi, mini PC, NAS, VPS) odešel — umřel disk / SD karta, server je
> ukradený, VPS zrušený — a ty máš **zálohu**. Postavíš nový server a data do něj vrátíš.
> 🧪 **Ověřeno 9. 11. 2026 ve Zkušebně** (izolované servery v Dockeru na PC, vymyšlené klíče a data): starý server
> nainstalovaný podle `deploy/README.md`, záloha, starý server **smazaný i s disky**, nový server obnovený **jen ze
> zálohy** — přihlášení, glykémie, jídla, fotka jídla, zašifrovaná přihlášení k Dexcom / LibreLinkUp a synchronizace
> s telefonem fungují (výsledky na konci, „✅ Ověřeno“).
> 🧪 **Ověřeno 25. 11. 2026 i na skutečném Raspberry Pi 3 B+** (Raspberry Pi OS Lite 64bit, zkušební data): záloha na
> SD kartu v USB čtečce, nová karta, obnova ze zálohy a skutečný telefon přes Tailscale — data z doby před havárií v appce
> jsou, nový záznam se uloží. Mini PC, NAS a VPS nevyzkoušeno.
> 💻 Každý příkaz je na **samostatném řádku**. 📅 Stav k 9. 11. 2026. ✉️ Dotazy: lukas@glucobite.app

## 🧑‍💻 Pro IT lidi (30 s)

Ze zálohy potřebuješ tři věci: `pg_dump -Fc` (`glucobite-<datum>.dump`), archiv `/app/data`
(`glucobite-data-<datum>.tar.gz`) a **`.env` z offline zálohy klíčů** (⛔ ne nový z `glucobite.py install` — jiné
`CREDENTIALS_ENCRYPTION_KEY` / `DATA_ENCRYPTION_KEY` = zašifrovaná data nečitelná). Nový server: repo stejné nebo novější
verze, `deploy/docker-compose.yml` + `deploy/nginx.conf` (README kroky 2–4), `build` **bez** `up` →
`bash deploy/stehovani/obnov_ze_zalohy.sh <dump> <archiv>`: kontrola obou souborů, kód zná schéma zálohy, prázdná DB
(jinak kód 10), `pg_restore`, `/app/data` přes kontejner + `chown`, ⭐ **posun epochy transakcí** (`pg_resetwal -e`, jen
když je potřeba), `alembic upgrade head`, `up -d`, `over.sh --bez-manifestu` (zdraví, schéma, rozšifrování, alarmové
cesty, přihlášení). Proč epocha: change-feed synchronizace řadí podle `pg_current_xact_id()` — nový PostgreSQL začíná
čísla od nuly ⇒ bez posunu telefony tiše nevidí obnovená ani nová data (změřeno níž). Stejný krok dělá i `rozbal.sh`.

## 🤖 Pomocník AI pro začátečníky

Nevíš si rady? Otevři **ChatGPT** (`chatgpt.com`, stačí **verze zdarma**; jde i jiná AI, třeba Claude nebo Gemini),
zkopíruj do chatu celý blok níž a pak odpovídej na otázky AI. Fotku nebo snímek obrazovky přiložíš ikonou **+** / 📎.

```text
Návod: Obnova serveru GlucoBite po havárii ze zálohy (obnov_ze_zalohy.sh)

Jsi můj trpělivý průvodce. Pomáháš mi obnovit vlastní server aplikace GlucoBite ze zálohy na novém počítači.
GlucoBite je aplikace ve vývoji, kterou si člověk sestavuje a provozuje sám, na vlastní odpovědnost.
Server běží v Dockeru (backend, databáze PostgreSQL, nginx); telefon se k němu připojuje aplikací GlucoBite.
Postupuji podle tohoto návodu: <ADRESA-TOHOTO-NÁVODU>
Pokud odkaz neumíš otevřít, řekni mi to a já ti celý text návodu vložím sem do chatu.

Pravidla:
1. Nejdřív si návod přečti. Pak mě veď krok po kroku – vždy jen jeden krok a počkej, až napíšu, jak to dopadlo.
2. Mluv jednoduchou češtinou. Odborná slova hned vysvětli. Jsem začátečník.
3. Když potřebuješ vidět, co mám na obrazovce, požádej mě o snímek obrazovky nebo fotku.
4. Nikdy po mně nechtěj hesla, klíče, tokeny, instalační kódy ani obsah souboru .env.
   Když je omylem pošlu, upozorni mě, ať je změním, a dál je nepoužívej.
5. Nikdy mi neraď vyrobit nové šifrovací klíče ani spustit "glucobite.py install" – při obnově patří na server
   .env z mé zálohy. Nikdy mi neraď příkazy, které mažou disk nebo databázi, pokud to návod výslovně neříká.
6. Drž se návodu a nic si nevymýšlej. Když si nejsi jistý nebo to návod neříká, zastav se a napiš:
   „Tady si nejsem jistý – zeptejte se (lukas@glucobite.app) nebo se podívejte do oficiální dokumentace.“
7. Příkazy mi dávej po jednom, každý v bloku na zkopírování, a řekni, co mám po spuštění vidět.
Začni tím, že se mě zeptáš, na jakém počítači nový server stavím, jakou zálohu mám (soubory) a ve kterém kroku jsem.
```

⛔ Do chatu nikdy nevkládej hesla, obsah `.env`, instalační kód ani klíče — a ⛔ ani soubory zálohy.

## 🧠 Jak to funguje (30 s)

```text
 ZÁLOHA (flashka / PC / NAS / Hyper Backup)              NOVÝ SERVER
 ┌──────────────────────────────────────┐   obnov_ze_zalohy.sh   ┌───────────────────────────┐
 │ glucobite-<datum>.dump      databáze ├──────────────────────► │ databáze                  │
 │ glucobite-data-<datum>.tar.gz fotky, ├──────────────────────► │ data/ (fotky, dokumenty)  │
 │                              dokumenty│                        │                           │
 └──────────────────────────────────────┘                        │                           │
 ┌──────────────────────────────────────┐   gpg -d               │                           │
 │ .env (šifrovací klíče) OFFLINE        ├──────────────────────► │ .env                      │
 └──────────────────────────────────────┘                        └───────────────────────────┘
```

⭐ **Šifrovací klíče z `.env` jsou nenahraditelné.** Bez nich nový server nepřečte uložená přihlášení k Dexcom /
LibreLinkUp ani fotky a dokumenty. ⛔ Nikdy je nevyráběj znovu.

⚠️ Vrátíš stav **z doby zálohy**. Co přibylo potom (do havárie), v záloze není — glykémie si appka / server po obnově
znovu stáhne z Dexcom / LibreLinkUp jen za dobu, kterou tyto služby ještě drží.

## 🧾 Co potřebuješ

| Co | Kde to máš (podle návodu, podle kterého jsi zálohoval) | Bez toho |
|---|---|---|
| 🗄️ `glucobite-<datum>.dump` (databáze) | flashka u Raspberry Pi ([zálohy na flashku](NAVOD-ZALOHA-USB-A-SD.md)), `zalohy/` u mini PC / NAS (a jejich kopie jinde) | žádná data |
| 📁 `glucobite-data-<datum>.tar.gz` (fotky jídel, dokumenty) | stejné místo, stejný den jako `.dump` | chybí fotky a dokumenty |
| 🔑 `.env` z **offline** zálohy klíčů (`glucobite-env-zaloha.gpg` + heslo k ní) | správce hesel / šifrovaný disk ([NAVOD-VPS.md](NAVOD-VPS.md), „🔑 Záloha šifrovacích klíčů“) | zašifrovaná data navždy nečitelná |
| 🖥️ nový server připravený podle návodu svého typu **do kroku „Stáhni GlucoBite“** (Docker, git, klon repa) | [Raspberry Pi](NAVOD-RASPBERRY-TAILSCALE.md), [mini PC](NAVOD-MINIPC-UBUNTU.md), [Synology NAS](NAVOD-SYNOLOGY-NAS.md), [VPS](NAVOD-VPS.md), [obecně](NAVOD-DOCKER-OBECNE.md) | — |

💡 Starší zálohy z flashky (`db-<datum>.dump` + `data-<datum>.tgz`) jdou taky — skript pozná oba tvary archivu.
💡 Máš místo toho **stěhovací balík** `.gbmove` (ze `zabal.sh`)? Obsahuje všechno najednou včetně `.env` —
postupuj podle [NAVOD-STEHOVANI-SERVERU.md](NAVOD-STEHOVANI-SERVERU.md) od kroku 0 (krok 1 „zabalit“ přeskoč).
⏱️ Počítej s hodinou (na Raspberry Pi víc — GlucoBite se na něm staví desítky minut).

## 0️⃣ Nový server: kód, vzory, `.env` ze zálohy

Na **novém** serveru ve složce GlucoBite (u NAS `/volume1/docker/glucobite` a před každé `docker` / `bash` přidej `sudo`):
```bash
cd /opt/glucobite
```
Kód musí být **stejné nebo novější** verze, než byla na starém serveru (čerstvý `git clone` je vždy v pořádku).

1. Vzory compose a nginx podle [`deploy/README.md`](../../deploy/README.md) **kroky 2–4** (kopie
   `deploy/docker-compose.yml`, `deploy/nginx.conf` s tvou adresou, `assetlinks.json`). ⭐ Nech **stejnou adresu**
   jako měl starý server — pak se v telefonu nemusí nic měnit.
2. `.env` ze zálohy klíčů — soubor `glucobite-env-zaloha.gpg` dej na server (např. `scp`) a rozšifruj ho rovnou
   s právy jen pro tebe (heslo k záloze se zeptá samo, neukazuje se):
   ```bash
   (umask 077; gpg -d ~/glucobite-env-zaloha.gpg > /opt/glucobite/.env)
   ```
   ```bash
   ls -l /opt/glucobite/.env
   ```
   ✅ `-rw-------` a velikost > 0. ⛔ Nikdy `cat .env`. ⛔ **Nespouštěj** `python3 deploy/glucobite.py install` —
   vyrobil by **nové** klíče.
3. Složky pro data a logy:
   ```bash
   mkdir -p data logs
   ```
4. Postav GlucoBite, ale ⛔ **nespouštěj** (`up` udělá skript až s daty ze zálohy):
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env build
   ```

## 1️⃣ Záloha na server

Soubory zálohy nakopíruj na nový server, třeba do domovské složky (z PC: `scp glucobite-2026-11-09.dump
glucobite-data-2026-11-09.tar.gz uzivatel@server:`; z flashky: připoj ji podle [zálohy na flashku](NAVOD-ZALOHA-USB-A-SD.md),
krok 1). Vyber **nejnovější den, kdy jsou oba soubory**. Kontrola, že jsou celé:
```bash
ls -l ~/glucobite-*
```
✅ Oba soubory mají velikost > 0 (skript je navíc oba před obnovou přečte celé).

## 2️⃣ Obnova (jeden příkaz)

```bash
cd /opt/glucobite
```
```bash
bash deploy/stehovani/obnov_ze_zalohy.sh ~/glucobite-2026-11-09.dump ~/glucobite-data-2026-11-09.tar.gz
```
(datum přepiš na své). Skript projde kroky **1/6 až 6/6**:

| Krok | Co dělá | ✅ Musíš vidět |
|---|---|---|
| 1/6 | zkontroluje klíče v `.env` (jen „jsou“, nic nevypisuje) a přečte celý archiv `data/` | `OK  archiv data/ jde precist: … polozek` |
| 2/6 | pustí databázi, přečte zálohu databáze, ověří, že kód zná její schéma a že nový server je prázdný | `OK  kod zna schema zalohy (…)` |
| 3/6 | vrátí databázi | `OK  databaze obnovena: uzivatelu=… glykemii=… jidel=… davek=…` |
| 4/6 | vrátí složku `data/` (fotky, dokumenty) | `OK  /app/data obnoveno: na disku … polozek` |
| 5/6 | ⭐ **epocha transakcí** — viz „🔢 Proč epocha“ níž | `OK  epocha transakci posunuta: …` (nebo `… neni potreba`) |
| 6/6 | schéma na nejnovější verzi, spustí GlucoBite, kontrola `over.sh` | `OK  backend bezi` |

Pak se kontrola zeptá *„E-mail uctu pro zkousku prihlaseni“* — zadej svůj e-mail a heslo do GlucoBite (heslo se
neukazuje; Enter = přeskočit). ✅ Na konci musíš vidět:
```text
[stehovani] OK  VSE V PORADKU - server je prestehovany.
```
(Slovo „prestehovany“ je společné se stěhováním — tady znamená „obnovený“.) Přeskočené přihlášení = konec s kódem
**2** a bez „VSE V PORADKU“ — přihlas se pak v appce. Co kontrola ověřila:

| Kód | Co |
|---|---|
| K1 | GlucoBite odpovídá |
| K2 | databáze je na nejnovějším schématu |
| K3 | (jen u stěhovacího balíku — tady se přeskočí, počty vypsal krok 3/6) |
| K4 | zašifrovaná data (Dexcom, LibreLinkUp, notifikace, soubory) jdou přečíst klíči z `.env` |
| K5 | alarmové cesty žijí (bez přihlášení odpoví 401) |
| K6 | přihlášení a alarmové cesty s přihlášením |

## 3️⃣ Telefon a hodinky

- 📱 **Stejná adresa** jako dřív: appka se po chvíli sama připojí; když ne, odhlásit → přihlásit (heslo je to staré,
  ze zálohy). ✅ V grafu je historie z doby **před** havárií a přibývají nové hodnoty.
- 📱 **Nová adresa**: v appce odhlásit → pole **„Server“** → nová adresa → přihlásit. ⌚ Widget má adresu zapečenou ⇒
  sestav nový ([stěhování, krok 4](NAVOD-STEHOVANI-SERVERU.md)).
- 🔔 Zkontroluj, že chodí alarmy (a že oficiální aplikace senzoru je pořád zapnutá).

## 4️⃣ Po obnově

1. 💾 **Zálohy znovu zapnout** (cron / Plánovač úloh / skript na flashku) podle návodu svého typu — nový server je
   ještě nemá.
2. 🔐 Jestli odešel server **ukradený** (nebo nevíš, kdo má starý disk): po obnově si v appce změň heslo. Šifrovací
   klíče ⛔ neměň (zašifrovaná data by nešla přečíst) — starý disk je ale obsahoval, proto u krádeže zvaž i nová
   hesla k Dexcom / LibreLinkUp (v jejich aplikacích).
3. 🧾 (Jen když někdo **po** záloze v appce odvolal souhlas nebo smazal účet:) deník odvolání je ve složce `data/` a
   kontrola ho umí přehrát — nanečisto (jen vypíše, nic nezmění):
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite python -m scripts.prehraj_denik_odvolani
   ```
   ✅ `"potlacit": []` a `"zablokovat_ucty": []` = není co dělat. Jinak se zeptej (lukas@glucobite.app).

## 🔢 Proč epocha transakcí (a proč ji nedělat ručně pozdě)

**Krátce:** telefon si při synchronizaci pamatuje „pořadové číslo“, kam až data stáhl. Ta čísla přiděluje databáze
(číslo transakce). **Nová** databáze začíná čísla od nuly, ale obnovená data si nesou čísla ze starého serveru —
mnohem vyšší. Bez opravy:

- 📱 nově nainstalovaná appka **nevidí obnovenou historii** (data jsou pro ni „v budoucnosti“),
- 📱 appka, která už běžela, **nevidí nic nového** (nový záznam dostane nižší číslo, než si pamatuje),
- server přitom hlásí, že je všechno v pořádku, a data v databázi **jsou** — jen se nedostanou do telefonu.

Oprava = posunout „epochu“ (horní část čísla) nad všechno obnovené. Skript to udělá sám (krok 5/6) příkazem
`pg_resetwal -e` z PostgreSQL (mění jen epochu čísla transakcí; ⛔ jiné přepínače `pg_resetwal` nikdy nepoužívej).
⭐ Musí se to stát **před** spuštěním GlucoBite: co se zapíše dřív, dostane nízké číslo a telefon s pamětí to už nikdy
nestáhne (ve zkoušce níž varianta A2). Stejný krok od 9. 11. 2026 dělá i `rozbal.sh` (stěhování).

## 🆘 Když uvidíš…

| Když uvidíš | Znamená to | Co udělat |
|---|---|---|
| `v .env chybi CREDENTIALS_ENCRYPTION_KEY` (nebo `DATA_…`) | `.env` není ze zálohy klíčů | rozšifruj `.env` ze své offline zálohy (krok 0.2). ⛔ nevyráběj nový |
| `archiv … nejde precist` / `zaloha … nejde precist` | soubor je poškozený nebo neúplně zkopírovaný | zkopíruj znovu; jinak vezmi zálohu o den starší (oba soubory ze **stejného** dne) |
| `kod na novem serveru nezna schema zalohy` (kód 10) | nový server má starší GlucoBite | `git pull`, znovu `build` (krok 0.4), spusť znovu — nic se nezměnilo |
| `databaze noveho serveru NENI prazdna` (kód 10) | nový server už běžel / máš v něm účet | nic se nezměnilo. Opravdu ho chceš přepsat zálohou? Znovu s `--prepsat-db` na konci (stará DB se uloží jako pojistka) |
| `CHYBA … NEJDE rozsifrovat` (K4) | klíč v `.env` nesedí k záloze | ⛔ nic nerotuj; použij `.env` ze zálohy, která patří k tomuhle serveru, a spusť znovu s `--prepsat-db` |
| appka nevidí historii, i když server běží | obnova proběhla bez kroku 5/6 (ručně, starým postupem) | napiš (lukas@glucobite.app) — oprava po spuštění už nevrátí záznamy zapsané mezitím |
| `pg_resetwal … selhal` | databáze nešla zastavit čistě | spusť skript znovu s `--prepsat-db`; když se to opakuje, napiš |

## 🧰 Pro IT lidi: ruční postup (co skript dělá)

Ekvivalent `obnov_ze_zalohy.sh` po krocích (pro kontrolu; ⭐ raději skript — hlídá pořadí a nic nevypisuje). Ve vzoru
compose se služby jmenují `glucobite` a `glucobite_db`:
```bash
C="docker compose -f deploy/docker-compose.yml --env-file .env"
```
```bash
$C up -d --no-deps glucobite_db
```
```bash
$C exec -T glucobite_db pg_restore -l < ~/glucobite-<datum>.dump | wc -l
```
```bash
printf 'DROP SCHEMA IF EXISTS public CASCADE;\nCREATE SCHEMA public;\n' | $C exec -T glucobite_db psql -X -q -U glucobite -d glucobite
```
```bash
$C exec -T glucobite_db pg_restore -U glucobite -d glucobite --no-owner --no-privileges --exit-on-error < ~/glucobite-<datum>.dump
```
```bash
$C run --rm --no-deps -T --user 0 --entrypoint sh glucobite -c 'tar -xzf - -C /app/data && chown -R glucobite:glucobite /app/data' < ~/glucobite-data-<datum>.tar.gz
```
(archiv se složkou `data/` uvnitř — starší záloha na flashku — místo `-C /app/data` dej `-C /app data`.)
Epocha: nejvyšší obnovené číslo a aktuální číslo transakce:
```bash
echo "SELECT 'SELECT coalesce(max(m),0) FROM (' || string_agg(format('SELECT max(change_txid) AS m FROM %I.%I', table_schema, table_name), ' UNION ALL ') || ') t' FROM information_schema.columns WHERE column_name = 'change_txid' AND table_schema = 'public' \gexec" | $C exec -T glucobite_db psql -X -At -U glucobite -d glucobite
```
```bash
echo "SELECT pg_current_xact_id()" | $C exec -T glucobite_db psql -X -At -U glucobite -d glucobite
```
Když je první číslo **větší nebo rovné** druhému: `N` = (první číslo ÷ 4 294 967 296, zaokrouhleno dolů) + 1
(typicky `1`) a:
```bash
$C stop glucobite_db
```
```bash
$C run --rm --no-deps -T --user postgres --entrypoint pg_resetwal glucobite_db -e N /var/lib/postgresql/data
```
```bash
$C up -d --no-deps glucobite_db
```
Kontrola: `SELECT pg_current_xact_id()` musí být **větší** než první číslo. Pak:
```bash
$C run --rm --no-deps -T --entrypoint alembic glucobite upgrade head
```
```bash
$C up -d
```
```bash
bash deploy/stehovani/over.sh --bez-manifestu
```
⛔ Interní obnovovací skript vývojového serveru (`scripts/restore.sh`) sem nepatří — veřejný postup je výš.

## ✅ Ověřeno (Zkušebna, 9. 11. 2026)

Docker Desktop na PC, každý server = samostatný izolovaný projekt Dockeru, vymyšlené klíče (vyrobil je
`glucobite.py install`) a vymyšlená data; telefon zastupovaly stejné dotazy na server, jaké posílá appka
(přihlášení, synchronizace `/sync/pull/v2` s pamětí, kam dočetla). Nginx a certifikát vynechané (telefon mluvil přímo
s backendem).

**Starý server** podle `deploy/README.md` (install → compose → `up` → instalační kód → správce → pozvánka → pacient),
simulace provozu (30 000 transakcí — skutečný server jich za měsíce udělá miliony), 288 vymyšlených glykémií, 2 jídla,
1 fotka jídla, zašifrovaná vymyšlená přihlášení Dexcom + LibreLinkUp. Záloha `zaloha.sh` (databáze + `data/`,
obojí zkontrolované), `.env` do zálohy přes `gpg`. Pak **starý server smazaný** (`down -v`, složka s `data/` i `.env`
pryč) a nový server postavený jen ze zálohy:

| Kontrola | A: ruční postup **bez** epochy | B: `obnov_ze_zalohy.sh` | C: stěhovací balík `rozbal.sh` |
|---|---|---|---|
| GlucoBite běží, schéma `(head)` | ✅ | ✅ | ✅ |
| přihlášení starým heslem | ✅ | ✅ | ✅ |
| počty (uživatelé / glykémie / jídla) = starý server | ✅ 2 / 288 / 2 | ✅ | ✅ |
| fotka jídla ze složky `data/` (stejný otisk SHA-256 jako před havárií) | ✅ | ✅ | ✅ |
| zašifrovaná přihlášení Dexcom + LibreLinkUp jdou přečíst | ✅ | ✅ | ✅ |
| 📱 nová appka (bez paměti) dostane glykémie | ⛔ **0 z 288** | ✅ 288 z 288 | ✅ 288 z 288 |
| 📱 appka s pamětí ze starého serveru uvidí nový záznam | ⛔ **ne** | ✅ ano | ✅ ano |

**A2** (epocha posunutá až dodatečně na běžícím serveru A): nová appka pak vidí všechno, appka s pamětí vidí nové
záznamy — ale záznam zapsaný **mezi** spuštěním a opravou ⛔ už nikdy nestáhne. Proto krok 5/6 patří **před** start.

<sub>📖 Zdroj: zkouška Zkušebny 9. 11. 2026 (vymyšlená data), `deploy/stehovani/obnov_ze_zalohy.sh`,
`deploy/stehovani/zaloha.sh`, `deploy/stehovani/over.sh`, `deploy/README.md`, dokumentace PostgreSQL k `pg_resetwal`
(postgresql.org/docs/current/app-pgresetwal.html).</sub>
