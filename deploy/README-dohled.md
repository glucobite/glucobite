# 📊 Dohledové centrum (volitelné) — profil `dohled`

> **Co to je:** webová stránka pro **správce** serveru: běží data ze senzorů, zálohy, chyby, účty.
> ⛔ **Nikdy do internetu** — jen z domácí sítě, přes VPN nebo ssh tunel. Přihlášení = účet **správce** (první účet
> na serveru, `deploy/README.md` krok 9). Server bez dohledu funguje stejně (appka, alarmy v telefonu, report).
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.

## 🔢 Zapnutí (z kořene repa, server už běží podle `deploy/README.md`)

1. 🔑 Klíč dohledu (hodnota `ADMIN_DASHBOARD_SERVICE_KEY` z `.env`) do složky `deploy/dohled-secrets/`
   (je v `deploy/.gitignore`, hodnota se nevypisuje):
   ```bash
   python3 deploy/glucobite.py dohled-klic
   ```
   Kontejner dohledu běží jako uživatel **`10001`** (ne jako ty) — soubor proto musí patřit jemu, se skupinou
   tvého uživatele a právy `640` (přečte ho kontejner i `doctor`, nikdo další). Příkaz to nastaví sám:
   jako `root` přímo, jinak přes `sudo` (zeptá se na heslo). Když to nejde, napíše **POZOR** a tyhle dva
   příkazy — pusť je ručně (z kořene repa):
   ```bash
   sudo chown 10001:$(id -g) deploy/dohled-secrets/service-key
   sudo chmod 640 deploy/dohled-secrets/service-key
   ```
   Ručně celé: soubor `deploy/dohled-secrets/service-key` = jen ta hodnota, pak ty dva příkazy výš;
   složka `deploy/dohled-secrets/` musí mít aspoň `755` (kontejner do ní musí vlézt).
   Totéž platí pro další soubory v té složce (např. `ha-webhook-url`).
2. 🚀 Spuštění s profilem:
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env --profile dohled up -d --build
   ```
3. ✅ Kontrola na serveru — vrátí `{"status":"ready",…}`:
   ```bash
   curl -s http://127.0.0.1:8876/ready
   ```
   🆕 Pole `backend_auth` říká, jestli hlídač upozornění v posledním cyklu backend **viděl**: `ok` = ano,
   `unauthenticated` = backend ho odmítá (401/403 — nesedí `service-key` nebo účet hlídače; oprav a pak
   `restart dohled`), `unreachable` = backend v posledním cyklu neodpověděl (výpadek, restart; 🆕 dohled 1.18.1),
   `unknown` = zatím neověřeno (pár sekund po startu, nebo upozornění vypnutá).
   ⏱️ Hned po aktualizaci nebo návratu (`glucobite.py update`, `up -d`) ukáže dohled často `unreachable` — backend se
   zrovna restartoval. Na `ok` přejde **sám při dalším kole hlídače, zhruba do 5 minut**; to je normální, nic neopravuj
   (🧪 ověřeno ve VM 24. 11. 2026: ~280 s po aktualizaci, ~290 s po návratu).
   Po každém spuštění pošle hlídač (když jsou upozornění zapnutá) **jednu** zprávu „hlídač po spuštění běží … vidí data“
   — tím poznáš, že oprava zabrala a zprávy k tobě docházejí.
4. 🖥️ Z vlastního PC přes ssh tunel (dohled poslouchá **jen** na `127.0.0.1` serveru):
   ```bash
   ssh -L 8876:127.0.0.1:8876 <uzivatel>@<tvuj-server>
   ```
   Pak v prohlížeči `http://localhost:8876` a přihlas se e-mailem a heslem **správce**.

📖 Co která stránka ukazuje a kdy se hodí (se snímky): `docs/self-host/NAVOD-DOHLED-PRUVODCE.md`.

## ⚙️ Nastavení (nepovinné, v `.env`)

| Proměnná | Výchozí | K čemu |
|---|---|---|
| `GB_DOHLED_HOSTS` | `localhost,127.0.0.1` | jména, na která dohled odpovídá (jiné = odmítne) |
| `GB_DOHLED_ORIGINS` | `http://localhost:8876,http://127.0.0.1:8876` | odkud smí přijít formulář (ochrana CSRF) |
| `GB_DOHLED_URL` | `http://localhost:8876` | odkaz v poplachu |
| `GB_DOHLED_ALERTING` | `false` | upozornění o zdraví serveru přes webhook (Home Assistant apod.) — ⭐ navíc **tři** soubory v `dohled-secrets/`: `ha-webhook-url`, `admin-username`, `admin-password` (bez nich upozornění nejdou, viz níž) |
| `GB_DOHLED_SECRETS` | `./dohled-secrets` | jiná složka se secrety |

## 🔔 Upozornění dohledu přes webhook (volitelné)

Dohled umí sám poslat krátkou zprávu, když je se **serverem** něco špatně (backend, databáze, plánované úlohy,
nepřitékají data, hlídač se nepřihlásí…). ⛔ Neposílá glykémie ani alarmy — ty dělá appka v telefonu.
Celý postup krok za krokem (Home Assistant, test zprávy): `docs/self-host/NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md`.

Hlídač upozornění se k backendu **přihlašuje jako správce** (čte stejné stránky jako ty). ⭐ Proto potřebuje
v `deploy/dohled-secrets/` **tři** soubory — když kterýkoli chybí nebo je prázdný, hlídač se **vůbec nespustí**
(jen řádek `alert_watcher.disabled_missing_or_invalid_config` v logu dohledu) a žádná zpráva nikdy nepřijde:

| Soubor | Obsah | Povinný |
|---|---|---|
| `ha-webhook-url` | adresa webhooku (`http://…` nebo `https://…`), kam se zprávy posílají | ✅ |
| `admin-username` | **e-mail** účtu správce, pod kterým se hlídač přihlašuje | ✅ |
| `admin-password` | heslo k tomu účtu | ✅ |
| `alert-webhook-secondary-url` | druhá adresa **mimo tenhle stroj** (dostane stejné zprávy) | ❌ volitelný |
| `alert-deadman-ping-url` | adresa „hlídky mlčení“ (dohled ji po každém úspěšném čtení zavolá; když volání přestanou, ozve se ta služba) | ❌ volitelný |

💡 Doporučení: pro hlídače založ **samostatný účet správce** (ne svůj osobní) — dá se kdykoli vypnout a heslo
vyměnit, aniž by sis měnil svoje. Účet založí skript v kontejneru backendu (zeptá se na e-mail a heslo
min. 12 znaků, heslo se nezobrazuje):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env exec glucobite python scripts/create_dashboard_admin.py
```
Soubory zapiš tak, aby heslo nezůstalo v historii příkazů — tři řádky po sobě v **jednom** okně terminálu
(první řádek se zeptá na heslo a nic nevypisuje, Enter ukončí zadání; třetí řádek heslo z paměti terminálu smaže):
```bash
read -rs -p "Heslo hlidace: " GBH
printf '%s' "$GBH" > deploy/dohled-secrets/admin-password
unset GBH
```
`admin-username` a `ha-webhook-url` zapiš stejně (nebo editorem `nano`). Pak stejná práva jako u `service-key`
(krok 1) — pro každý soubor:
```bash
sudo chown 10001:$(id -g) deploy/dohled-secrets/admin-username deploy/dohled-secrets/admin-password deploy/dohled-secrets/ha-webhook-url
```
```bash
sudo chmod 640 deploy/dohled-secrets/admin-username deploy/dohled-secrets/admin-password deploy/dohled-secrets/ha-webhook-url
```
⭐ **Ať hlídač nesvítí mezi pacienty jako „🚧 Ještě nezačal“** (nikdy nepošle data), přidej jeho e-mail do `.env`:
`PATIENT_OPS_SERVICE_ACCOUNTS=<e-mail hlídače>` (víc účtů čárkou; prázdné = nikdo). Dohled ho pak počítá mezi
„Servisní účty vyloučené ze sledování“. Projeví se po `up -d` backendu (krok 2).

🔁 **Výměna hesla / webhooku později:** soubor už patří `10001` s právy `640` ⇒ přepsat ho `printf … >` nejde
(*Permission denied*). Složka je ale tvoje ⇒ starý soubor **smaž** a zapiš znovu, pak zase práva:
```bash
rm deploy/dohled-secrets/admin-password
read -rs -p "Nove heslo hlidace: " GBH
printf '%s' "$GBH" > deploy/dohled-secrets/admin-password
unset GBH
sudo chown 10001:$(id -g) deploy/dohled-secrets/admin-password
sudo chmod 640 deploy/dohled-secrets/admin-password
docker compose -f deploy/docker-compose.yml --env-file .env --profile dohled restart dohled
```
(Totéž `admin-username`, `ha-webhook-url`, …) **`service-key`** se nepíše ručně: změň `ADMIN_DASHBOARD_SERVICE_KEY`
v `.env` (aspoň 32 znaků) ⇒ `python3 deploy/glucobite.py dohled-klic --prepsat` (smaže, zapíše, nastaví práva, sudo se
může zeptat na heslo) ⇒ krok 2 (`up -d` backend i dohled). ⚠️ Když v `.env` není `PATIENT_OPS_PSEUDONYM_SALT`,
pseudonymy pacientů `P-…` se výměnou klíče **změní** (počítají se z něj) — převod si pak udělej znovu
(`deploy/spravce/pacient_pocty_jen_cteni.py --seznam`, spuštění viz hlavička souboru).

Nakonec v `.env` nastav `GB_DOHLED_ALERTING=true` a znovu krok 2. Že hlídač běží, poznáš v logu dohledu
(`docker compose -f deploy/docker-compose.yml --env-file .env logs dohled`): ⛔ nesmí tam být
`alert_watcher.disabled_missing_or_invalid_config`.

## ⚠️ Pasti

- ⛔ Port `8876` nepublikuj na `0.0.0.0` ani přes nginx do internetu — dohled ukazuje stav všech účtů.
- ⚠️ `/ready` vrací 503 = chybí / nesedí `service-key` **nebo ho kontejner nepřečte** (práva `600` jen pro tebe —
  🧪 zkouška na Raspberry Pi 3 B+) ⇒ `python3 deploy/glucobite.py doctor` (řekne co a proč) a krok 1.
- ℹ️ Na Windows s Docker Desktopem příkaz práva nemění — tam to nebývá potřeba (🧪 Zkušebna autora); kdyby `/ready` vracelo 503, pomůže `doctor`.
- ℹ️ **Karty záloh na stránce Systém ukazují ❔ „nevíme“ — na veřejné instalaci je to v pořádku.** Dohled čte
  stav záloh z „potvrzenek“ (malé soubory `data/*_status.json`, které píše automatický zálohovací skript). Ruční
  zálohy podle `deploy/README.md` krok 10 žádnou potvrzenku nepíšou a vzor `deploy/docker-compose.example.yml`
  ji proto do dohledu ani nepřipojuje (připojit soubor, který neexistuje, nejde — Docker by místo něj vyrobil
  prázdnou složku). ⇒ ❔ znamená „dohled o zálohách nic neví“, ⛔ ne „záloha selhala“ ani „vše v pořádku“.
  Zálohy si hlídej sám (kontrola v kroku 10). Upozornění o zálohách proto na veřejné instalaci nepřijdou.
  Rady na kartách (NAS, `redeploy.sh`) patří k jiné zálohovací cestě — na veřejné instalaci je přeskoč.
- ℹ️ Poplachy dohledu jsou **navíc**. Alarmy hypoglykémie dělá appka v telefonu — na dohledu nezávisí.
- 🧪 Ověřeno 4. 11. 2026 čistou instalací ze exportu (N9): `/ready` 200, přihlášení správce ✅ (izolovaně, vymyšlená data).
