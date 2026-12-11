# 🛠️ Správce serveru — Oura, darování dat, Open Food Facts a hesla po úniku

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🎯 Pro **správce serveru** (ten, kdo server instaloval podle [`deploy/README.md`](../../deploy/README.md)).
> Všechno tady je **nepovinné** — server i appka bez toho běží. Alarmy glykémie počítá telefon, žádná změna tady je neovlivní.

## 🧭 Co v návodu najdeš

| Část | K čemu | Proměnné v `.env` |
|---|---|---|
| 1️⃣ [Prsten Oura](#1️⃣-prsten-oura-oauth) | aby si uživatelé mohli v appce připojit prsten Oura | `OURA_CLIENT_ID`, `OURA_CLIENT_SECRET`, `OURA_REDIRECT_URI` |
| 2️⃣ [Darování dat pro výzkum](#2️⃣-darování-dat-pro-výzkum) | zapnout / vypnout nabídku darování | `DONATION_ENABLED` a další `DONATION_*` |
| 3️⃣ [Open Food Facts](#3️⃣-open-food-facts-off_contact) | kontakt pro databázi potravin (sken čárového kódu) | `OFF_CONTACT` |
| 4️⃣ [Hesla po úniku](#4️⃣-hesla-a-klíče-po-úniku) | co měnit, když `.env` viděl někdo cizí — a co **nikdy** | `DB_PASSWORD`, `JWT_SECRET_KEY`, … |

**Jak se změna v `.env` projeví** (platí pro všechny části): uprav `.env` v kořeni repa **přímo na serveru** a pak
z kořene repa spusť:

```bash
docker compose -f deploy/docker-compose.yml --env-file .env up -d
```

`up -d` kontejner backendu znovu vytvoří s novými hodnotami (~30 s výpadek). ⚠️ Samotné `restart` nové hodnoty z `.env` **nenačte**.

⛔ Hodnoty hesel a klíčů nikdy nevkládej do chatu (ani AI), e-mailu ani dokumentů.

---

## 1️⃣ Prsten Oura (OAuth)

**Proč:** appka připojuje prsten Oura přes přihlášení k účtu Oura (OAuth). K tomu musí tvůj server mít u Oura
zaregistrovanou vlastní „aplikaci“. Bez ní appka ukáže: *„Oura není na tomto serveru nastavená … správce serveru ji
musí nastavit.“* (kapitola appky 11).

**Tři proměnné** (vzor `.env.example`, oddíl **„OURA RING (OAuth)“**):

| Proměnná | Co do ní patří | Výchozí |
|---|---|---|
| `OURA_CLIENT_ID` | **Client ID** z registrace aplikace u Oura | prázdné = Oura vypnutá |
| `OURA_CLIENT_SECRET` | **Client Secret** z téže registrace (tajné jako heslo) | prázdné = Oura vypnutá |
| `OURA_REDIRECT_URI` | návratová adresa: `https://<tvoje-doména>/api/v1/oura/callback` | `http://localhost:8321/api/v1/oura/callback` — ⚠️ na skutečném serveru **nefunguje**, musíš ji přepsat |

Oura je zapnutá, jen když jsou vyplněné **obě** `OURA_CLIENT_ID` i `OURA_CLIENT_SECRET`.

### 👣 Kroky

1. 🌐 Přihlas se do vývojářské části webu Oura (`cloud.ouraring.com`, část pro **OAuth aplikace**) a vytvoř novou aplikaci.
   Obrazovky webu Oura jsme krok za krokem nefotili — názvy tlačítek se můžou lišit.
2. 🔁 Jako **Redirect URI** zadej přesně (s `https://`, bez lomítka na konci):
   ```text
   https://server.example.org/api/v1/oura/callback
   ```
   (`server.example.org` nahraď svou doménou.) Musí se **písmeno po písmenu** shodovat s `OURA_REDIRECT_URI` v `.env`.
3. ✅ Oprávnění (scopes): server žádá `daily`, `heartrate`, `spo2` a `personal`. Když je Oura nabízí k zaškrtnutí, povol je.
4. 📋 Opiš **Client ID** a **Client Secret** do `.env`:
   ```text
   OURA_CLIENT_ID=<Client ID>
   OURA_CLIENT_SECRET=<Client Secret>
   OURA_REDIRECT_URI=https://server.example.org/api/v1/oura/callback
   ```
   (Ve vzoru jsou řádky zakomentované `#` — mřížku na začátku smaž.)
5. 🚀 `docker compose -f deploy/docker-compose.yml --env-file .env up -d`
6. 🔍 Kontrola: v prohlížeči `https://<tvoje-doména>/api/v1/version-info` — v části `modules` musí být `"oura": true`.
7. 📱 V appce: **Menu → Zdraví & wearables → Oura Ring** → přihlášení k účtu Oura (kapitola appky 11, KROK 2).
   Po přihlášení prohlížeč ukáže *„Prsten Oura je úspěšně propojený s GlucoBite.“*

**Když ne:**

| Co vidíš | Co to znamená | Co udělat |
|---|---|---|
| „Oura není na tomto serveru nastavená…“ | chybí `OURA_CLIENT_ID` nebo `OURA_CLIENT_SECRET`, nebo jsi neudělal `up -d` | krok 4 a 5 |
| chyba na stránce Oura o neplatné redirect URI | adresa v `.env` a u Oura se liší | krok 2 a 4 — sjednoť je |
| „Odkaz pro přihlášení je neplatný nebo vypršel (platí 10 minut).“ | přihlášení trvalo déle než 10 minut | v appce začni připojení znovu |
| po přihlášení se stránka v telefonu nenačte | telefon na adresu serveru nedosáhne | telefon musí na server „vidět“ (stejná doména jako v appce; u Tailscale musí být telefon v tailnetu). Jestli Oura přijme adresu dostupnou jen v tailnetu, jsme nevyzkoušeli |

---

## 2️⃣ Darování dat pro výzkum

**Co to je:** uživatel tvého serveru může v appce **dobrovolně** darovat svá data pro výzkum diabetu (kapitola appky 13,
KROK 6). Rozhoduje **každý sám**: musí projít průvodcem, dát souhlas a potvrdit, že mu je 18 let nebo víc. Darování jde
kdykoli odvolat. Výpočet dávky, IOB ani alarmy se tím nemění.

**Jak to funguje:**
1. Server 1× denně připraví balíček **jen z nových dat** a odstraní z něj jméno, e-mail, poznámky, fotky, sériová čísla;
   kalendářní data záměrně posune.
2. Balíček **zašifruje** pro klíč výzkumného projektu GlucoBite (veřejný klíč je v repu v
   `backend/contracts/donation/recipients.json`). Přečíst ho umí jen držitel soukromého klíče — **ty jako správce ne**.
3. Pošle ho do **přijímací schránky výzkumu** a ze svého disku ho pak **smaže**.

### ⚙️ Jak je to nastavené ve vzoru `.env.example` (od 13. 11. 2026)

| Proměnná | Ve vzoru | Co dělá |
|---|---|---|
| `DONATION_ENABLED` | `true` | nabídka darování je zapnutá |
| `DONATION_DROPBOX_URL` | adresa schránky výzkumu GlucoBite (je přímo ve vzorovém `.env`) | kam se zašifrované balíčky posílají; prázdné = nic se neodesílá |
| `DONATION_CONTROLLER_NAME`, `DONATION_CONTROLLER_EMAIL` | správce výzkumu GlucoBite (kontakt `lukas@glucobite.app`) | dosadí se do textů souhlasu — kdo darovaná data dostane |
| `DONATION_RECIPIENTS`, `DONATION_RECIPIENTS_FILE` | prázdné | prázdné = klíč z `backend/contracts/donation/recipients.json` |
| `DONATION_MAX_*`, `DONATION_OUTBOX_DIR`, … | zakomentované | limity velikosti a místa; výchozí hodnoty stačí |

➡️ **Instalace přes `python3 deploy/glucobite.py install`** vzor zkopíruje celý ⇒ **nový server má darování zapnuté**
a darované balíčky jdou do výzkumu projektu GlucoBite. Server instalovaný **před 13. 11. 2026** má v `.env` to, co
tehdy bylo ve vzoru — zkontroluj řádek `DONATION_ENABLED` (chybí-li úplně, platí výchozí hodnota programu = **vypnuto**).

### 🤔 Mám darování nechat zapnuté?

| Nech zapnuté, když… | Vypni, když… |
|---|---|
| chceš lidem na svém serveru dát možnost pomoct výzkumu diabetu | nechceš, aby z tvého serveru odcházela jakákoli data ven (ani zašifrovaná, ani dobrovolně) |
| souhlasíš, že data dostane výzkum projektu GlucoBite | nechceš lidem na svém serveru nabídku vůbec ukazovat |

Zapnutí nikoho k ničemu nenutí: bez souhlasu konkrétního člověka se z jeho dat nic nepřipraví ani neodešle.

### 👣 Vypnout darování

1. V `.env` nastav:
   ```text
   DONATION_ENABLED=false
   ```
2. `docker compose -f deploy/docker-compose.yml --env-file .env up -d`
3. 🔍 Kontrola: `https://<tvoje-doména>/api/v1/version-info` → v `modules` je `"donation": false`.

**Co se stane:** appka u darování napíše *„Darování dat na tomto serveru není zapnuté. Zapíná ho provozovatel serveru…“*,
karta *„Chcete pomoci výzkumu diabetu?“* na Přehledu se neukáže a server přestane balíčky chystat i odesílat.
**Odvolat** už zapnuté darování jde i při vypnutém serveru — tlačítko odvolání funguje vždy.

### 👣 Zapnout darování (server bez darování)

1. Do `.env` zkopíruj ze vzoru `.env.example` celý oddíl **„F9 DAROVANI DAT“** (řádky `DONATION_ENABLED=true`,
   `DONATION_CONTROLLER_NAME`, `DONATION_CONTROLLER_EMAIL` a `DONATION_DROPBOX_URL`).
2. `docker compose -f deploy/docker-compose.yml --env-file .env up -d`
3. 🔍 Kontrola: `/api/v1/version-info` → `"donation": true`; v appce **Menu → Darovat data pro výzkum** ukáže
   tlačítko **Zapnout darování**.

**Když ne** (appka napíše důvod):

| Hláška v appce | Co udělat |
|---|---|
| „Server nemá nastaveného příjemce…“ | soubor `backend/contracts/donation/recipients.json` chybí nebo je prázdný — aktualizuj repo |
| „Přijímací schránka na serveru není nastavená.“ | chybí `DONATION_DROPBOX_URL` — zkopíruj ji ze vzoru |
| „Na serveru dochází místo na disku.“ | uvolni místo (server chce aspoň ~2 GB volného místa) |
| „Server nemůže zapisovat do složky pro balíčky.“ | složka `data/` musí patřit uživateli kontejneru — `deploy/README.md`, krok 5 (`chown`) |

---

## 3️⃣ Open Food Facts (`OFF_CONTACT`)

**Proč:** appka hledá potraviny a čte čárové kódy v databázi **Open Food Facts**. Ta chce u každého dotazu kontakt na
provozovatele. Bez něj server posílá `(contact not configured)` a hrozí, že Open Food Facts adresu tvého serveru
zablokuje ⇒ přestane sken i hledání **všem** na tvém serveru.

⚠️ **Instalační program (`deploy/glucobite.py install`) `OFF_CONTACT` sám nevyplní** — doplň ho ručně:

> ⚠️ **`nano .env` ukáže hned na první obrazovce hesla (`DB_PASSWORD`, `JWT_SECRET_KEY`) čitelně.** Než ho otevřeš,
> ať ti nikdo nekouká přes rameno, ⛔ obrazovku nefoť a nesdílej.

1. `nano .env`, stiskni **Ctrl+W**, napiš `OFF_CONTACT` a Enter (jak se v nano pohybovat:
   [`NAVOD-UPRAVA-SOUBORU.md`](NAVOD-UPRAVA-SOUBORU.md)). Kurzor skočí na řádek `# OFF_CONTACT=` (oddíl
   **„OPEN FOOD FACTS“**). Smaž mřížku a mezeru a doplň **svůj** e-mail, pak **Ctrl+O**, Enter, **Ctrl+X**:
   ```text
   OFF_CONTACT=ty@example.org
   ```
   (Jen obyčejné znaky — emoji nebo diakritika v hlavičce nejdou poslat a server je ignoruje.)
2. `docker compose -f deploy/docker-compose.yml --env-file .env up -d` (znovu vytvoří jen backend, asi 30 s)
3. 🔍 Kontrola: v logu backendu už není varování `off.user_agent_bez_kontaktu`:
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite | grep off.user_agent
   ```
   (Varování se píše jednou po startu, a to až při prvním hledání potraviny.)

`OFF_USER_AGENT` nech prázdné — je jen pro případ, že potřebuješ úplně jiný tvar hlavičky.

---

## 4️⃣ Hesla a klíče po úniku

**Kdy:** máš podezření, že `.env` (nebo záloha s ním) viděl někdo cizí.

### ⛔⛔ Nejdřív: co se měnit smí a co NIKDY

| Klíč v `.env` | Co to je | Smí se vyměnit? |
|---|---|---|
| `DB_PASSWORD` (+ heslo uvnitř `DATABASE_URL`) | heslo do databáze | ✅ ano |
| `ADMIN_DASHBOARD_SERVICE_KEY` (+ soubor `deploy/dohled-secrets/service-key`) | klíč, kterým se dohled ptá backendu | ✅ ano |
| `JWT_SECRET_KEY` | podpis přihlášení | ✅ ano (vedlejší účinky níž) |
| `STATUS_API_KEY`, `SMTP_PASSWORD`, `OURA_CLIENT_SECRET` | další přístupy | ✅ ano (SMTP heslo a Oura secret vyměň **i u poskytovatele**) |
| `CREDENTIALS_ENCRYPTION_KEY` | šifruje přihlášení k Dexcomu / LibreLinkUp / Garminu | ⛔ **NIKDY** — jen zálohovat |
| `DATA_ENCRYPTION_KEY` | šifruje fotky jídel, dokumenty a část dat | ⛔ **NIKDY** — jen zálohovat |
| `GARMIN_ENCRYPTION_KEY` (starý název) | totéž co `CREDENTIALS_ENCRYPTION_KEY` | ⛔ **NIKDY** — jen zálohovat |

> 🔒 Šifrovací klíč je zámek, kterým jsou data **už zamčená**. Nový klíč = uložená přihlášení k senzorům, fotky
> a dokumenty už **nikdy nepůjdou přečíst** (nevratná ztráta). Proto se šifrovací klíče ⛔ nemění ani po úniku,
> ani „pro jistotu“, ani při stěhování serveru. Chraň je zálohou mimo server a omezeným přístupem k `.env` (`chmod 600 .env`).
> Uniklý šifrovací klíč sám o sobě data nezpřístupní — útočník by potřeboval i databázi.

**Když unikla jen hesla uživatelů appky** (ne `.env`): stačí, aby si dotčený změnil heslo v appce
(**Menu → karta účtu → Heslo**) — tím se odhlásí všechny jeho telefony. ⚠️ Spárované hodinky Garmin změna hesla
neodpojí (známý problém V19): v appce **Připojit hodinky Garmin → Spárovaná zařízení** odpoj všechna zařízení, která
neznáš (nebo všechna a hodinky spáruj znovu).

**Když `.env` mohl vidět někdo cizí**, zkontroluj i přístup na server: SSH má být **jen klíčem** a připojuj se ⭐ jménem
z Tailscale (`ssh gb@glucobite.xxxx.ts.net`) nebo doménou VPS, ne místní adresou. Postup a kontrola `sudo sshd -T`:
údržba serveru (na webu), UD-K6 (⚠️ soubor `01-glucobite.conf`, ne `50-`).

### 👣 Výměna přístupových hesel v `.env`

✅ Části A, B a C jsme 16. 11. 2026 vyzkoušeli na čisté instalaci (`deploy/glucobite.py install`). Udělej si předem
čerstvou zálohu a měj otevřená dvě okna SSH. Příkazy **kopíruj**, ⛔ nepřepisuj ručně: překlep v kroku A2 nastaví
databázi jiné heslo a backend se po restartu nepřipojí.

**0. Záloha `.env`** (jen na serveru, ⛔ nikam ji neposílej):
```bash
cp -p .env .env.pred-vymenou-$(date +%Y%m%d) && chmod 600 .env.pred-vymenou-*
```

**A) Heslo databáze (`DB_PASSWORD`)** — ⚠️ databáze si heslo pamatuje **sama**; když přepíšeš jen `.env`, backend
se k ní nepřipojí. Proto nejdřív databáze, pak `.env`, a kroky A1–A4 rychle za sebou v **jednom** okně SSH:

1. Nové heslo (jen písmena a čísla; na obrazovku se nevypíše):
   ```bash
   NOVE_DB=$(openssl rand -hex 24)
   ```
2. Změna v databázi (heslo jde přes vstup, ne jako argument; první dva řádky zařídí, že se nezapíše do logu databáze):
   ```bash
   : "${NOVE_DB:?chybi - zacni krokem A1}" && printf "SET log_min_error_statement = panic;\nSET log_statement = none;\nALTER USER glucobite WITH PASSWORD '%s';\n" "${NOVE_DB}" | docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db psql -v ON_ERROR_STOP=1 -U glucobite -d glucobite
   ```
   Má vypsat `SET`, `SET`, `ALTER ROLE`. Jinak **STOP** a nic dalšího neměň.
3. Totéž heslo do `.env` na **dvě** místa (`DB_PASSWORD=` a heslo uvnitř `DATABASE_URL=`):
   ```bash
   : "${NOVE_DB:?chybi}" && sed -i "s|^DB_PASSWORD=.*|DB_PASSWORD=${NOVE_DB}|" .env
   : "${NOVE_DB:?chybi}" && sed -i -E "s|^(DATABASE_URL=postgresql\+asyncpg://[^:]+:)[^@]*(@.*)$|\1${NOVE_DB}\2|" .env
   ```
4. `docker compose -f deploy/docker-compose.yml --env-file .env up -d` (znovu vytvoří databázi i backend, asi 45 s,
   data zůstávají). Přihlášené telefony a dohled běží bez přerušení.
5. Kontrola (do 1 minuty): v logu není `password authentication failed` a server odpovídá:
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite --tail 30 | grep -i "password authentication" || echo "bez chyby"
   ```
   V prohlížeči `https://<tvoje-doména>/api/health/live` vrátí `"status":"ok"` a v appce se data dál načítají.
   Pak `unset NOVE_DB`.

**B) Klíč dohledu (`ADMIN_DASHBOARD_SERVICE_KEY`)** — musí být **stejný** v `.env` i v souboru
`deploy/dohled-secrets/service-key`. Soubor ⛔ nepiš ručně (patří uživateli dohledu, ručním zápisem skončíš na
`Permission denied`); zapíše ho instalační program:
1. Nový klíč rovnou do `.env` (na obrazovku se nevypíše):
   ```bash
   sed -i "s|^ADMIN_DASHBOARD_SERVICE_KEY=.*|ADMIN_DASHBOARD_SERVICE_KEY=$(openssl rand -hex 32)|" .env
   ```
2. Stejný klíč do souboru dohledu (zeptá se na heslo pro `sudo`):
   ```bash
   python3 deploy/glucobite.py dohled-klic --prepsat
   ```
3. Backend načte nový klíč, dohled se musí **restartovat** (samotné `up -d` ho nechá běžet se starým klíčem):
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env up -d
   docker compose -f deploy/docker-compose.yml --env-file .env --profile dohled restart dohled
   ```
4. 🔍 Kontrola: `python3 deploy/glucobite.py doctor` nehlásí `service-key se neshoduje`, a v dohledu na `/system`
   se zdroje načítají (žádné `unauthenticated`).
   ⚠️ `/ready` dohledu hlásí `ready … armed` **i se špatným klíčem**, proto ⛔ nestačí jako kontrola.
   Při nesouhlasu klíčů pošle hlídač do upozornění zprávu „hlídač se nemůže přihlásit k backendu (401/403)“;
   zprávu o nápravě po restartu ⛔ nepošle, nápravu proto ověř sám tímhle krokem.

**C) Podpis přihlášení (`JWT_SECRET_KEY`)** — ⚠️ **odhlásí úplně všechny.** Předem dej uživatelům vědět.
1. Nový klíč do `.env` a restart backendu:
   ```bash
   sed -i "s|^JWT_SECRET_KEY=.*|JWT_SECRET_KEY=$(openssl rand -hex 32)|" .env
   docker compose -f deploy/docker-compose.yml --env-file .env up -d
   ```
2. Co se stane (vyzkoušeno 16. 11. 2026):

   | Kdo | Po výměně |
   |---|---|
   | 📱 **každý telefon** | odhlášený: appka se ⛔ sama znovu nepřihlásí, **každý musí zadat heslo**. Do té doby appka od serveru nedostane žádná data, ⛔ nespoléhej se na ni. |
   | ⌚ hodinky Garmin | odpojené, spáruj je znovu (návod k hodinkám) |
   | 🔑 rozeslané odkazy na obnovu hesla | přestanou platit, pošli nové |
   | 👁️ dohled | data běží dál, hlídač se do ~10 minut sám přihlásí znovu; správce přihlášený v prohlížeči se přihlásí znovu |

3. Po úniku: ať si každý uživatel po novém přihlášení změní i heslo v appce (**Menu → karta účtu → Heslo**).

**D) Ostatní** (`STATUS_API_KEY`, `SMTP_PASSWORD`, `OURA_CLIENT_SECRET`): nová hodnota do `.env` (u SMTP a Oura nejdřív
vyměnit u poskytovatele), pak `up -d`.

**Když appka nebo prohlížeč hlásí chybu serveru (502)** po `up -d`: `docker compose -f deploy/docker-compose.yml --env-file .env restart nginx`.

**Na konci:** zálohu `.env.pred-vymenou-*` po týdnu bez potíží smaž (`rm`), ⛔ nikam ji nekopíruj. Nový `.env` zazálohuj
mimo server (stejně jako po instalaci).

**Když se cokoli pokazí:** `cp -p .env.pred-vymenou-* .env` vrátí starý `.env`. U části A je ale v databázi už nové heslo
⇒ zopakuj krok A2 se **starým** heslem ze zálohy.

---

## 🆘 Když se zasekneš

> 🤖 *„Mám vlastní server GlucoBite (instalace podle deploy/README.md). Dělám návod ‚Správce serveru‘, část <1–4>,
> krok <číslo>. Příkaz vypsal: `<text chyby>`.“* ⛔ Hodnoty hesel, klíčů ani obsah `.env` do AI nevkládej.

| Téma | Návod |
|---|---|
| 🆘 hlášky serveru a appky | [`NAVOD-RESENI-POTIZI.md`](NAVOD-RESENI-POTIZI.md) |
| ✉️ e-mail serveru (SMTP) | [`NAVOD-EMAIL-SMTP.md`](NAVOD-EMAIL-SMTP.md) |
| 🛟 obnova po havárii | [`NAVOD-OBNOVA-PO-HAVARII.md`](NAVOD-OBNOVA-PO-HAVARII.md) |
