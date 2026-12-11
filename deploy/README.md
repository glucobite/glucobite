# 🖥️ `deploy/` — vzor pro vlastní server GlucoBite

> **Co to je:** **vzorové** soubory, podle kterých si GlucoBite rozjedeš na **svém** serveru (model „GlucoBite Open“,
> každý sestaví sám + vlastní server). Vzniklo 29. 10. 2026.
> ℹ️ Tyhle soubory jsou **vzor pro tvůj server**. Vývojář projektu má navíc vlastní `docker/docker-compose.yml`
> a `nginx/nginx.conf` (jeho server) — ve veřejném repu nejsou; pro instalaci použij vzory z `deploy/`.
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> Je to software „jak je“, doplněk k oficiální aplikaci senzoru, ⛔ ne její náhrada.

| Soubor | Co v něm je |
|---|---|
| `docker-compose.example.yml` | backend + PostgreSQL + nginx (+ volitelně dohled, profil `dohled`), hodnoty z `.env`, žádné cesty konkrétního serveru |
| `nginx.example.conf` | HTTPS pro **tvou** doménu (`glucobite.example` = zástupná), bezpečnostní pravidla převzatá z `nginx/nginx.conf` |
| `nginx/security_headers.conf`, `nginx/public/reset-password.html` | bezpečnostní hlavičky a záložní stránka obnovy hesla (ve veřejném repu leží tady) |
| `assetlinks.json.template` | vzor pro App Link obnovy hesla (krok 4) |
| `glucobite.py` | ⭐ pomocník (Python 3.9+, bez balíčků): `install` (vyrobí `.env` s vlastními klíči), `doctor` (řekne, co chybí a **proč**) — `deploy/README-dohled.md` popisuje i `dohled-klic` |
| `README-dohled.md` | volitelné dohledové centrum (jen domácí síť / VPN) |
| `stehovani/` | ⭐ denní záloha `zaloha.sh` (databáze + `data/`, obojí zkontrolované), obnova po havárii `obnov_ze_zalohy.sh`, stěhování `zabal.sh` → `rozbal.sh`, kontrola `over.sh` — `stehovani/README.md` |
| `.gitignore` | tvoje kopie (`docker-compose.yml`, `nginx.conf`, `assetlinks.json`, klíč dohledu) nepůjdou do gitu |

---

## 🔢 Postup krok za krokem (BFU)

**Co potřebuješ:** počítač / VPS s Linuxem a **Dockerem** (`docker compose version` funguje), **vlastní doménu**
nasměrovanou na server a **certifikát** (např. Let's Encrypt přes `certbot`). Repo stažené jako **git klon**.

1. 📄 **`.env`** — v kořeni repa. ⭐ Nejjednodušší je pomocník (vyrobí `.env` ze vzoru s **vlastními** náhodnými
   klíči, nic nevypíše, existující `.env` ⛔ nikdy nepřepíše):
   ```bash
   python3 deploy/glucobite.py install --admin-email ty@example.org --domena server.example.org
   ```
   Ručně: zkopíruj vzor a vyplň (každé `CHANGE_ME` nahraď vlastní, náhodnou hodnotou):
   ```bash
   cp .env.example .env
   ```
   - 🔑 Hesla a klíče si **vygeneruj sám** (návod je přímo v komentářích `.env.example`). ⛔ Nikdy do gitu, chatu, e-mailu.
     `DB_PASSWORD` třeba `openssl rand -hex 16` — ⚠️ **stejné heslo** patří i do `DATABASE_URL`
     (`postgresql+asyncpg://glucobite:<DB_PASSWORD>@glucobite_db:5432/glucobite`), jinak se backend k databázi nepřihlásí.
   - ⚠️ `ADMIN_PASSWORD=CHANGE_ME…` je slabé heslo ⇒ backend **nenastartuje**. Nech ho **prázdné** (`ADMIN_PASSWORD=`).
   - ⭐ **Šifrovací klíče** (`CREDENTIALS_ENCRYPTION_KEY`, `DATA_ENCRYPTION_KEY`, …) **zazálohuj mimo server** —
     bez nich se zašifrovaná data nedají přečíst. ⛔ Neměň je, když už server běží.
   - 👤 **První správce:** nastav `FIRST_ADMIN_EMAIL` v `.env` **před prvním spuštěním**
     (a `ADMIN_PASSWORD` nech prázdné — správce si pak založíš v appce).
     ⛔ Server nepouštěj do internetu, dokud si nezaregistruješ první účet (do té doby jen z domácí sítě).
   - Cesta k certifikátům na hostiteli: `GB_CERT_DIR` (nepovinné, výchozí `/etc/letsencrypt`).
   - 🍎 **`OFF_CONTACT`** — pomocník `install` ho **nevyplní**. Doplň svůj e-mail (`OFF_CONTACT=ty@example.org`), jinak hrozí,
     že databáze potravin Open Food Facts server zablokuje a přestane sken čárových kódů
     ([`NAVOD-SPRAVCE-NASTAVENI-SERVERU.md`](../docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md), část 3).
   - 🔬 **Darování dat** je ve vzoru **zapnuté** (`DONATION_ENABLED=true`, data jdou zašifrovaná do výzkumu projektu
     GlucoBite). Nechceš-li ho nabízet: `DONATION_ENABLED=false` (tamtéž, část 2).
2. 📋 **Zkopíruj vzory** (vlastní kopie, vzor zůstane čistý):
   ```bash
   cp deploy/docker-compose.example.yml deploy/docker-compose.yml
   ```
   ```bash
   cp deploy/nginx.example.conf deploy/nginx.conf
   ```
3. ✏️ **`deploy/nginx.conf`** — nahraď **každé** `glucobite.example` svou doménou (`server_name` a obě cesty
   `ssl_certificate…`). Pro `/internal/` si případně přidej svou domácí síť (`allow …;`).
4. 🔗 **Reset hesla (App Link):** soubor sestaví instalační program sám z otisku **svého** podpisového klíče APK
   (otisk ukáže appka v Nastavení › O aplikaci, nebo návod `docs/navody/apk-sestaveni/NAVOD.md`, kap. 4 „Vlastní podpis“):
   ```bash
   python3 deploy/glucobite.py assetlinks <SHA-256 otisk tvé APK>
   ```
   ID aplikace (`app.glucobite.k…` + 12 znaků otisku) se odvodí z otisku samo — stejně jako při sestavení APK.
   Ruční cesta: zkopíruj `deploy/assetlinks.json.template` do `deploy/nginx/public/assetlinks.json` a nahraď oba `CHANGE_ME…`.
   Bez toho server běží, jen odkaz z e-mailu otevře prohlížeč místo appky.
5. 🚀 **Spuštění** (z kořene repa). ⭐ Na Linuxu nejdřív složky pro data a logy (jinak je Docker vyrobí jako `root`
   a backend do nich nesmí psát — nahrávání dokumentů a log do souboru by nefungovaly; backend to zaloguje
   `storage.*` / `logging.file_handler_failed`):
   ```bash
   mkdir -p data logs
   ```
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env up -d --build
   ```
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env run --rm --no-deps --user root --entrypoint chown glucobite -R glucobite:glucobite /app/data /app/logs
   ```
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env restart glucobite
   ```
   - ℹ️ Port 80 a 443 musí být na serveru volné. Kontrola, co běží: `docker compose -f deploy/docker-compose.yml ps`.
   - 🩺 Když něco nejede: `python3 deploy/glucobite.py doctor` (řekne, co chybí a proč).
6. 🗄️ **Databáze (migrace)** — backend je při startu pouští **sám** (pod zámkem); ruční příkaz je pojistka
   při prvním spuštění i po každé aktualizaci, druhý příkaz ukáže stav (`… (head)` = hotovo):
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic upgrade head
   ```
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite alembic current
   ```
7. ✅ **Kontrola:** v prohlížeči `https://<tvoje-doména>/api/v1/version-info` vrátí JSON s verzí a `modules`.
8. 🔑 **Instalační kód prvního správce** (⭐ R3-8): prázdný server (žádný účet, prázdné `ADMIN_PASSWORD`) při
   startu vypíše do svého logu **jednorázový instalační kód** — **bez něj první účet (správce) nevznikne**:
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite | grep setup_token
   ```
   Kód (`XXXX-XXXX-XXXX-XXXX`, pole `setup_kod`) platí, dokud nevznikne správce; po restartu backendu se vypíše
   **nový** (starý přestane platit). ⛔ Nikomu ho neposílej.
9. 👤 V appce na přihlašovací obrazovce zadej do pole **„Server“** svou adresu a zaregistruj **první účet**:
   e-mail podle `FIRST_ADMIN_EMAIL` a instalační kód do pole **„Kód pozvánky“** (= správce). Teprve potom server
   pusť do internetu. Další členy domácnosti pak pozveš pozvánkou.
10. 💾 **Zálohy:** pravidelně databáze + složka `data/` + **offline** kopie `.env` (bez šifrovacích klíčů z `.env`
    jsou zašifrovaná data v záloze nečitelná). ⭐ Nejjednodušší je skript — databázi i `data/` zazálohuje do `zalohy/`,
    obě zálohy zkontroluje (`pg_restore -l`, `tar -tzf`), starší než 14 dní smaže; spouštěj ho denně (cron / Plánovač
    úloh — návod tvého typu serveru):
    ```bash
    python3 deploy/glucobite.py backup
    ```
    (totéž jako `bash deploy/stehovani/zaloha.sh`; jinam: `--cil /mnt/zaloha-usb/glucobite`, jiný počet dní: `--dny 30`)
    ✅ Řádek `OK: glucobite-<datum>.dump (… polozek), glucobite-data-<datum>.tar.gz (… polozek), …` a `OK: zaloha hotova`.
    Ručně totéž po krocích — záloha databáze (Linux, z kořene repa):
    ```bash
    docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db pg_dump -U glucobite -Fc glucobite > zaloha-glucobite.dump
    ```
    Kontrola, že záloha jde přečíst (vypíše počet položek, > 0):
    ```bash
    docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite_db pg_restore -l < zaloha-glucobite.dump | wc -l
    ```
    Záloha složky `data/` (dokumenty, fotky, modely) — ⭐ **přes kontejner backendu**. Soubory v `data/`
    patří uživateli kontejneru (krok 5), `tar` přímo z hostitele skončí `Permission denied` a záloha by byla
    neúplná:
    ```bash
    docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite tar -czf - -C /app/data . > zaloha-glucobite-data.tar.gz
    ```
    Kontrola, že záloha dat jde přečíst (vypíše počet položek, > 0):
    ```bash
    tar -tzf zaloha-glucobite-data.tar.gz | wc -l
    ```
    ⚠️ Ve Windows PowerShellu `>` binární zálohu poškodí — zálohuj na Linuxu (nebo ve WSL).
    🚚 Celý server najednou (databáze + `data/` + `.env` + dohled, šifrovaně): `deploy/stehovani/zabal.sh`.
    🛟 **Obnova** („server umřel, mám jen zálohu“): `bash deploy/stehovani/obnov_ze_zalohy.sh <dump> <archiv data>` —
    BFU návod [`docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md`](../docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md).
    ⚠️ Při obnově do **nové** databáze je nutný krok „epocha transakcí“ (jinak telefony tiše nevidí obnovená ani nová
    data) — skript ho dělá sám, ruční postup je v tom návodu.

11. 🔄 **Aktualizace serveru** na novou verzi — jedním příkazem (záloha → schovaný současný obraz → nový kód →
    sestavení → spuštění → migrace databáze → kontrola). Nejdřív si jen ukaž, co udělá (nic nespustí):
    ```bash
    python3 deploy/glucobite.py update --verze <verze> --jen-ukaz
    ```
    ```bash
    python3 deploy/glucobite.py update --verze <verze>
    ```
    Bez `--verze` vezme nejnovější kód hlavní větve (`git pull --ff-only`); s dohledovým centrem přidej `--dohled`.
    ✅ Na konci `OK: server odpovida … Aktualizace hotova.` Když něco selže, příkaz **sám nic nevrací** a vypíše
    přesný postup návratu (starý kód + schovaný obraz; po migraci i obnova zálohy databáze). Bez úspěšné zálohy
    aktualizace vůbec nezačne. Postup návratu vypíše i po úspěšné aktualizaci a v `--jen-ukaz` — návrat jen obrazu
    (bez změny databáze), z kořene repa, po jednom (`<stara-verze>` = `Soucasna verze kodu`, kterou `update` vypsal):
    ```bash
    git reset --keep <stara-verze>
    ```
    ```bash
    docker tag glucobite-glucobite:pred-aktualizaci glucobite-glucobite:latest
    ```
    ```bash
    docker compose -f deploy/docker-compose.yml --env-file .env up -d --no-build
    ```
    S dohledem (`update --dohled`) navíc před `up` ještě `docker tag glucobite-dohled:pred-aktualizaci glucobite-dohled:latest`
    a v `up` přidej `--profile dohled`. `git reset --keep` nechá repo na větvi ⇒ příští `update` projde normálně
    (🧪 VM 20. 11. 2026: návrat ~10 s, appka zůstala přihlášená). ⛔ Ne `git checkout <stara-verze>` (příští `update`
    by skončil `STOP: repo neni na vetvi` ⇒ pak `git checkout main`). Databázi vrací jen člověk vědomě obnovou zálohy.
    Podrobně a pro slabý server (sestavení na PC):
    [`docs/self-host/NAVOD-SESTAVENI-NA-PC.md`](../docs/self-host/NAVOD-SESTAVENI-NA-PC.md).

    🔒 **nginx minimálně 1.30.7** (bezpečnostní chyby NGINX2Root, mimo jiné CVE-2026-123007 v HTTP/2 — nginx je
    na portu 443 vidět z internetu; opraveno v 1.30.7, ve vývojové řadě 1.31.9). Vzor
    `deploy/docker-compose.example.yml` má obraz `nginx:1.30.7-alpine` připnutý digestem (`@sha256:…`).
    ⚠️ Tvoje kopie `deploy/docker-compose.yml` se při aktualizaci **sama nezmění** (je v `.gitignore`) ⇒ přepiš v ní
    řádek `image:` u služby `nginx` přesně podle vzoru a nginx spusť s novým obrazem:
    ```bash
    docker compose -f deploy/docker-compose.yml --env-file .env up -d nginx
    ```
    Ověření: `docker compose -f deploy/docker-compose.yml --env-file .env exec nginx nginx -v` vypíše
    `nginx/1.30.7`. Na starý obraz upozorní i `python3 deploy/glucobite.py doctor`.
    ⭐ Nebo to nech udělat pomocníka: `python3 deploy/glucobite.py doctor --oprav` ukáže starý a nový řádek, po
    potvrzení `a` přepíše **jen** ten jeden řádek (zálohu původního souboru uloží vedle jako
    `deploy/docker-compose.yml.bak-<datum>`) a nginx spustí s novým obrazem. Totéž ti nabídne `update`.

12. ⏻ **Plánované vypnutí serveru** (stěhování nábytku, delší odjezd, výměna zdroje) — Linux (Raspberry Pi, mini PC,
    VPS): ⭐ stačí vypnout celý počítač, Docker při vypínání GlucoBite ukončí sám a po zapnutí ho znovu spustí
    (`restart: unless-stopped` ve vzoru compose):
    ```bash
    sudo poweroff
    ```
    Po zapnutí počkej ~3 minuty a zkontroluj `docker compose -f deploy/docker-compose.yml --env-file .env ps` (vše `Up`).
    ⛔ **Nevypínej** GlucoBite předem příkazem `docker compose … stop` — ručně zastavené kontejnery s
    `unless-stopped` Docker po zapnutí **nespustí** a server zůstane vypnutý, dokud nedáš
    `docker compose -f deploy/docker-compose.yml --env-file .env up -d`. Chceš-li GlucoBite přesto zastavit předem,
    použij `… down` (**bez** `-v`) a po zapnutí `… up -d`. ⛔ Nikdy `down -v` (smaže databázi).
    NAS s Dockerem: vypnutí z jeho správcovského rozhraní s GlucoBite nevyzkoušeno.

## 📚 Další návody

| Téma | Návod |
|---|---|
| 🛟 obnova po havárii ze zálohy | [`docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md`](../docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md) |
| 🚚 přestěhování na jiný server | [`docs/self-host/NAVOD-STEHOVANI-SERVERU.md`](../docs/self-host/NAVOD-STEHOVANI-SERVERU.md) |
| 🔑 zapomenuté heslo (účet v appce, správce) | [`docs/self-host/NAVOD-ZAPOMENUTE-HESLO.md`](../docs/self-host/NAVOD-ZAPOMENUTE-HESLO.md) |
| ✉️ odesílání e-mailů (SMTP — obnova hesla, upozornění) | [`docs/self-host/NAVOD-EMAIL-SMTP.md`](../docs/self-host/NAVOD-EMAIL-SMTP.md) |
| 🛠️ Oura, darování dat, Open Food Facts, hesla po úniku | [`docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md`](../docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md) |
| 📊 dohledové centrum krok za krokem | [`docs/self-host/NAVOD-DOHLED-PRUVODCE.md`](../docs/self-host/NAVOD-DOHLED-PRUVODCE.md) |
| 🆘 řešení potíží | [`docs/self-host/NAVOD-RESENI-POTIZI.md`](../docs/self-host/NAVOD-RESENI-POTIZI.md) |

---

## ⚠️ Pasti

- ⛔ Repo vývojáře má vlastní `docker/docker-compose.yml` (jeho server) — ve veřejném repu není. Použij tenhle vzor.
- ⛔ Port `8765` backendu je jen na `127.0.0.1` — ven jde vše přes nginx (TLS, bezpečnostní hlavičky, filtry).
- ⚠️ Dohledové centrum (`admin-dashboard/`) je **volitelné** (profil `dohled`) a patří jen do domácí sítě / VPN —
  `deploy/README-dohled.md`.
- ⚠️ Jiná doména = jiná adresa v `glucobite.config.json` ⇒ APK i widget se musí sestavit znovu
  (`docs/navody/apk-sestaveni/NAVOD.md`; hodinky v repu `glucobite-garmin`, `docs/navody/hodinky-sestaveni/NAVOD.md`).
- ℹ️ Rozdíl proti `nginx/nginx.conf`: `/report/` posílá `X-Forwarded-For` jako `$remote_addr` (stejně jako `/api/`),
  `/internal/` výchozí jen z localhostu.
- 🧪 Ve vývojovém repu hlídá test `scripts/tests/test_deploy_sablona_2026_10_29.py`, že ve vzoru není doména, IP ani
  cesta konkrétního serveru; postup tohoto README prošel 4. 11. 2026 čistou instalací ze exportu (N9, izolovaně, vymyšlená data).
