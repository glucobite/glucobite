# 🚚 `deploy/stehovani/` — přestěhování, denní záloha a obnova serveru GlucoBite

> Přenese **celý** server (databázi, soubory, `.env` **včetně šifrovacích klíčů**, secrety dohledu)
> z jednoho stroje na druhý — např. z VPS domů na Raspberry Pi / NUC, nebo naopak.
> BFU návod: [`docs/self-host/NAVOD-STEHOVANI-SERVERU.md`](../../docs/self-host/NAVOD-STEHOVANI-SERVERU.md).
> Denní záloha `zaloha.sh` a obnova po havárii `obnov_ze_zalohy.sh` — BFU návod
> [`docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md`](../../docs/self-host/NAVOD-OBNOVA-PO-HAVARII.md).
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.

| Soubor | Kde běží | Co dělá |
|---|---|---|
| `zabal.sh` | starý server | zastaví backend → `pg_dump -Fc` → `/app/data` → `.env` + secrety dohledu → `MANIFEST.txt` + `SHA256SUMS` → `tar \| gpg --symmetric` (AES-256) ⇒ `glucobite-stehovani-<cas>.gbmove` (+ `.sha256`) → zkušební rozšifrování → backend zpět (bez `--nechat-zastaveny`) |
| `rozbal.sh` | nový server | rozšifruje, ověří součty a formát · nasadí `.env` (starý → `.env.pred-stehovanim-<cas>`) · ⛔ **starší kód než balík = odmítne** · ⛔ **neprázdná DB bez `--prepsat-db` = odmítne** · `pg_restore` · počty řádků **všech** tabulek = manifest · heslo DB role z `DATABASE_URL` · `/app/data` · ⭐ **epocha transakcí** (od 9. 11. 2026) · `alembic upgrade head` · start · `over.sh` |
| `zaloha.sh` | server (denně z cron / Plánovače úloh) | `pg_dump -Fc` → kontrola `pg_restore -l` · `/app/data` přes kontejner backendu → kontrola `tar -tzf` · zápis přes `.tmp` (vadná záloha nikdy nezůstane) · rotace `--dny` (14) · `--pripojeno` = jen na připojený disk · ⛔ bez `.env` |
| `obnov_ze_zalohy.sh` | nový server (po havárii) | `.env` ze zálohy klíčů (jen kontrola, že klíče jsou) · obě zálohy přečte celé · kód zná schéma zálohy (jinak 10) · ⛔ **neprázdná DB bez `--prepsat-db` = odmítne** (10) · `pg_restore` · `/app/data` (oba tvary archivu) · ⭐ **epocha transakcí** · `alembic upgrade head` · start · `over.sh --bez-manifestu` |
| `over.sh` | nový server (kdykoli; `--bez-manifestu` po obnově z denní zálohy = bez K3) | K1 zdraví · K2 schéma = head · K3 klíčové tabulky (nic neubylo) · K4 **šifrovaná pole a soubory jdou rozšifrovat** · K5 alarmové cesty žijí (401 bez přihlášení) · K6 přihlášení + CGM / `/alerts/proactive` / `/notifications/log` = 200 |
| `spolecne.sh` | — | nastavení a společné funkce |
| `pomocnik.py`, `over_sifrovani.py` | uvnitř kontejneru backendu | čtení `DATABASE_URL` bez výpisu hesla, alembic revize, kontrola rozšifrování (jen počty) |

## 🔢 Epocha transakcí (proč ji dělá `rozbal.sh` i `obnov_ze_zalohy.sh`)

Synchronizace s telefony řadí záznamy podle čísla transakce PostgreSQL (`change_txid` = `pg_current_xact_id()`) a
telefon si pamatuje, kam dočetl. `pg_restore` do **nové** databáze zachová stará čísla, nový čítač ale začíná skoro od
nuly ⇒ bez opravy nová appka nevidí obnovenou historii a appka s pamětí nevidí nové záznamy (🧪 Zkušebna 9. 11. 2026:
0 z 288 glykémií, nový záznam neviditelný). Oprava `posun_epochu_transakci` (`spolecne.sh`): když je nejvyšší obnovené
číslo ≥ aktuálnímu, zastaví DB, `pg_resetwal -e <(max >> 32) + 1>` (⛔ jiné přepínače nikdy), pustí DB a ověří, že nová
čísla jsou vyšší. Musí proběhnout **před** startem backendu — co se zapíše dřív, appka s pamětí už nestáhne.

## ⛔ Zásady

- 🔑 Šifrovací klíče (`CREDENTIALS_ENCRYPTION_KEY`, `GARMIN_ENCRYPTION_KEY`, `DATA_ENCRYPTION_KEY`) se **stěhují, nikdy nerotují**.
- 🙈 Nic tajného se nevypisuje; o klíčích jen „je / není“. Heslo balíku jen z terminálu (bez echa), ⛔ nikdy na příkazové řádce.
  `GB_HESLO_SOUBOR` je jen pro automatické zkoušky.
- ⛔ `scripts/restore.sh` se nepoužívá ani nemění. Tenhle nástroj je samostatný.
- ⛔ Balík obsahuje klíče a zdravotní data — ⛔ e-mail, chat, cloud bez dalšího šifrování; po přestěhování smazat.
- 🐳 S Dockerem jen přes `docker compose` (`exec`, `run --rm --no-deps`, `stop`, `start`, `up -d`).

## ⚙️ Nastavení (proměnné prostředí)

Výchozí hodnoty sedí na `deploy/docker-compose.yml` z `deploy/README.md` (služby `glucobite` + `glucobite_db`, `.env` v kořeni repa).

| Proměnná | Výchozí | Kdy měnit |
|---|---|---|
| `GB_ROOT` | kořen repa | jiné umístění |
| `GB_ENV_FILE` | `$GB_ROOT/.env` | `.env` jinde |
| `GB_COMPOSE_FILE` | `$GB_ROOT/deploy/docker-compose.yml` | jiný compose |
| `GB_COMPOSE_ENV` | `$GB_ENV_FILE` (`-` = nepředávat) | compose čte proměnné z jiného souboru |
| `GB_PROJECT` | z compose | jiný název projektu |
| `GB_SVC_BACKEND` / `GB_SVC_DB` | `glucobite` / `glucobite_db` | jiná jména služeb |
| `GB_DASHBOARD_DIR` | první existující z: `GB_DOHLED_SECRETS` (z prostředí nebo z `.env`, který čte compose; relativně od složky compose), `$HOME/.config/glucobite-dashboard`, `deploy/dohled-secrets` (vzor compose); nenalezeno ⇒ POZOR, víc míst ⇒ POZOR | secrety dohledu jinde |
| `GB_STAV_DIR` | `$HOME/.local/state/glucobite-stehovani` | kam manifest a pojistky |
| `GB_WORK_DIR` | `$TMPDIR` | málo místa v `/tmp` |

⚠️ **Jiné rozložení repa** (compose v `docker/docker-compose.yml`, služba DB = `db`, proměnné v kořenovém `.env`
o úroveň výš) potřebuje `GB_COMPOSE_FILE=docker/docker-compose.yml GB_SVC_DB=db GB_COMPOSE_ENV=<absolutní cesta ke kořenovému .env>`.
⛔ Nikdy `GB_COMPOSE_ENV=-` — compose by pak interpoloval proměnné z `.env` ve složce `docker/`.
Na takovém rozložení nevyzkoušeno.

## 🔢 Návratové kódy

`0` hotovo · `1` chyba · `10` odmítnuto (starší kód / neprázdná DB) — při `10` se nic nezměnilo (`.env` se vrátí).

## 🧪 Zkouška

Zkouška ve Zkušebně autora (dva izolované servery v Dockeru, vymyšlené klíče a data, kroky Z0–Z7; skripty zkoušky
nejsou součástí veřejného repa). Výsledek x86 → x86 i x86 → **arm64** (emulace) je v `docs/self-host/NAVOD-STEHOVANI-SERVERU.md`, „✅ Ověřeno“.
