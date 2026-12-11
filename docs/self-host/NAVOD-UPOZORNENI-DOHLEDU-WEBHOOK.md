# 🔔 Upozornění dohledu přes webhook (volitelné)

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🎯 Pro **správce serveru**, který chce dostat zprávu, když je se **serverem** něco špatně.
> Předpoklad: běží dohledové centrum (`deploy/README-dohled.md`, profil `dohled`).

## ⭐ Nejdřív, co to **není**

| Otázka | Odpověď |
|---|---|
| Je to „integrace s Home Assistantem“ (glykémie jako senzor v HA)? | ❌ **Ne.** Takové napojení GlucoBite **nemá** (dřívější odchozí zápis do Home Assistantu byl v září 2026 odstraněn). |
| Pošle server glykémii nebo alarm pacienta? | ❌ **Ne.** Alarmy nízké / vysoké glykémie vznikají **jen v telefonu**. Tahle upozornění jsou **navíc** a o glykémii nic neříkají. |
| Co tedy umí? | Dohled pošle krátkou zprávu (HTTP POST s JSON) na adresu, kterou mu dáš — když backend / databáze / plánované úlohy nejsou zdravé, nepřitékají data ze zdroje, nebo když člověku přestalo fungovat **sledování** (např. telefon se dlouho neozval). Home Assistant takovou zprávu umí přijmout a přeposlat do tvého telefonu. |

## 📨 Jak zpráva vypadá

Dohled pošle `POST` s hlavičkou `Content-Type: application/json` a tělem (hodnoty tady vymyšlené):

```json
{"severity":"critical","component":"backend","message":"GlucoBite dohled: backend není zdravý — mrkni na dohled","url":"http://localhost:8876/system","at":"2026-11-09T03:00:00+01:00"}
```

| Pole | Význam |
|---|---|
| `severity` | `critical` = začal problém · `recovery` = je zase v pořádku · `reminder` = pořád trvá (výchozí připomínka po 3 h) |
| `component` | čeho se týká (`backend`, `database`, `scheduler`, `ingest_pipeline`, `patient:P-…` …) |
| `message` | ⭐ česká věta pro člověka — tohle si nech poslat do telefonu |
| `url` | odkaz na stránku dohledu (funguje jen přes tvůj ssh tunel / domácí síť) |
| `at` | čas (Europe/Prague) |

Příklady zpráv (doslova z kódu): *„GlucoBite dohled: databáze není zdravá — mrkni na dohled“*, *„GlucoBite dohled:
NEPŘITÉKAJÍ DATA ze zdroje — mrkni na dohled“*, *„GlucoBite dohled: pacient P-e3d28b — … — mrkni na dohled“*,
*„GlucoBite dohled: hlídač se nemůže přihlásit k backendu (401/403) — ⛔ NEVIDÍ stav pacientů ani serveru…“*.
U člověka je v textu jen **pseudonym** (`P-…`) a provozní důvod, ⛔ žádná jména ani hodnoty.
Dohled kontroluje stav každých **5 minut**.

ℹ️ Upozornění o **zálohách** na běžné instalaci nepřijdou — dohled o zálohách nic neví (viz `deploy/README-dohled.md`, Pasti).

---

## 🏠 Varianta A: Home Assistant (krok za krokem)

> Podle oficiální dokumentace Home Assistant (https://www.home-assistant.io/triggers/webhook/, načteno 9. 11. 2026).
> **Celý řetěz GlucoBite → Home Assistant → telefon nevyzkoušen** na skutečné instalaci (Home Assistant ve
> zkoušce nebyl). 🧪 Ověřená je strana GlucoBite: dohled zprávu opravdu odešle (viz varianta C, ntfy) — formát JSON je
> pro Home Assistant stejný.

### 1. V Home Assistantu založ automatizaci s webhookem

1. **Nastavení → Automatizace a scény → Vytvořit automatizaci → Vytvořit novou automatizaci.**
2. **Přidat spouštěč → Webhook.** Home Assistant sám vyplní **ID webhooku**, které se těžko hádá.
   ⭐ Ber ho jako **heslo** — kdo ho zná, může ti posílat zprávy.
3. V nastavení spouštěče nech povolenou metodu **POST** a zapnuté **„Jen místní síť“** (`local_only`, výchozí).
4. **Přidat akci → Oznámení** (např. do aplikace Home Assistant v telefonu) a jako zprávu dej šablonu:
   ```
   {{ trigger.json.message }}
   ```
5. Ulož. Adresa webhooku je:
   ```
   http://<adresa-home-assistantu>:8123/api/webhook/<ID-webhooku>
   ```

Totéž v YAML (pro pokročilé; `notify.mobile_app_muj_telefon` nahraď svým zařízením):

```yaml
alias: "GlucoBite dohled"
triggers:
  - trigger: webhook
    webhook_id: "SEM-ID-WEBHOOKU"
    allowed_methods:
      - POST
    local_only: true
actions:
  - action: notify.mobile_app_muj_telefon
    data:
      message: "{{ trigger.json.message }}"
```

⚠️ **Adresa Home Assistantu z pohledu dohledu:** dohled běží v kontejneru Dockeru. `localhost` / `127.0.0.1` v adrese by
mířil **do kontejneru dohledu**, ne na Home Assistant. Použij **adresu stroje s Home Assistantem v domácí síti**
(např. `192.168.1.20`). ℹ️ Jestli Home Assistant s `local_only` přijme zprávu z interní sítě Dockeru, záleží na tom, jak ho
máš nainstalovaný — **nezkoušeno**; když zpráva nedorazí, zkus nejdřív test z kroku 4.

### 2. Účet hlídače a soubory na serveru

Postup je v `deploy/README-dohled.md`, oddíl **„🔔 Upozornění dohledu přes webhook“**. Zkráceně — do
`deploy/dohled-secrets/` patří **tři** soubory (vlastník `10001`, práva `640`):

| Soubor | Obsah |
|---|---|
| `ha-webhook-url` | adresa z kroku 1.5 |
| `admin-username` | e-mail účtu správce, pod kterým se hlídač přihlašuje |
| `admin-password` | heslo k tomu účtu |

⛔ Bez `admin-username` a `admin-password` se hlídač **vůbec nespustí** a žádná zpráva nepřijde.
⛔ Obsah těchto souborů nikdy nevypisuj (`cat`) ani neposílej.

### 3. Zapni a restartuj dohled

V `.env` nastav:
```
GB_DOHLED_ALERTING=true
```
Pak (z kořene repa):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env --profile dohled up -d
```
Kontrola v logu dohledu — ⛔ nesmí tam být `alert_watcher.disabled_missing_or_invalid_config`:
```bash
docker compose -f deploy/docker-compose.yml --env-file .env logs dohled
```
Na stránce **Systém** v dohledu je karta s kanály upozornění (hlavní / druhý kanál / pojistka mrtvého muže).

### 4. Zkušební zpráva (bez rozbíjení serveru)

**Nejdřív kontrola, že hlídač běží** (na serveru):
```bash
curl -s http://127.0.0.1:8876/ready
```
✅ Ve výpisu je `"alerting":"armed"`. ⚠️ `armed` znamená jen „hlídač běží“, ne že zprávy **dorazí** — to ukáže až
zkušební zpráva níž.

![/ready s alerting: armed](obrazky/MPK7-03-ready-armed.png)

Dohled tlačítko „pošli test“ nemá. Zkus, že Home Assistant zprávu přijme, ručně — z **jiného** počítače nebo ze serveru
v domácí síti (adresu a ID doplň):
```bash
curl -X POST -H "Content-Type: application/json" -d '{"message":"GlucoBite dohled: zkusebni zprava"}' http://<adresa-home-assistantu>:8123/api/webhook/<ID-webhooku>
```
✅ Do telefonu přijde „GlucoBite dohled: zkusebni zprava“. Když ne, chyba je v Home Assistantu (automatizace, oznámení),
ne v GlucoBite.

---

## 📲 Varianta B: druhá cesta mimo dům a „hlídka mlčení“ (volitelné)

Home Assistant většinou běží **doma, na stejné síti** jako server. Když vypadne proud nebo internet, zmizí server
i cesta zprávy současně — a ticho vypadá stejně jako klid. Proto dohled umí ještě dva **nepovinné** soubory:

| Soubor | Co dělá |
|---|---|
| `alert-webhook-secondary-url` | stejná zpráva (stejný JSON) ještě na druhou adresu — ideálně služba **mimo tvůj dům** |
| `alert-deadman-ping-url` | dohled po každé úspěšné kontrole zavolá (GET) tuhle adresu. Služba typu „dead man's switch“ (např. healthchecks.io) se ozve **sama**, když volání přestanou chodit — tedy i když celý server umře |

## 📲 Varianta C: ntfy **bez Home Assistantu** (🧪 ověřeno 16. 11. 2026)

ntfy (https://ntfy.sh) pošle zprávu do telefonu (aplikace *ntfy* pro Android / iOS) podle adresy „tématu“.
🧪 Ve zkoušce (Ubuntu 24.04, GlucoBite + dohled, vlastní server ntfy v Dockeru na stejném stroji) dohled po zastavení
backendu sám poslal a ntfy přijal přesně tuhle zprávu:

> **GlucoBite** — GlucoBite dohled: backend není zdravý — podívejte se do dohledu

⭐ **Do `ha-webhook-url` dej adresu tématu i se šablonou** (jinak přijde celý JSON `{"severity":"critical",…}`):
```text
https://ntfy.sh/<dlouhe-nahodne-tema>?tpl=yes&t=GlucoBite&m=%7B%7B.message%7D%7D
```
- `%7B%7B.message%7D%7D` = `{{.message}}` zakódované (🧪 funguje obojí, zakódované je bezpečnější),
  `t=GlucoBite` = nadpis oznámení.
- 🧪 Bez `tpl=yes&m=…` ntfy vezme celé tělo jako text — do telefonu přijde celý JSON (ověřeno).
- ⚠️ Na veřejném **ntfy.sh** může zprávy číst každý, kdo zná název tématu ⇒ téma musí být dlouhé a nehádatelné
  (např. 30 náhodných písmen). Zprávy obsahují pseudonym člověka a provozní stav (ne glykémie), přesto jdou přes cizí službu.
  Veřejný ntfy.sh se serverem nevyzkoušen (zkouška běžela s vlastním ntfy) — adresa a parametry jsou stejné.
- ⚠️ **Vlastní ntfy na stejném serveru** (pro IT): dohled běží v kontejneru, ⛔ `localhost` ani port publikovaný jen na
  `127.0.0.1` z něj nedosáhneš (🧪 `alert_watcher.webhook_failed`). Připoj kontejner ntfy do sítě GlucoBite
  (`docker network connect glucobite_glucobite_net ntfy`) a použij `http://ntfy/<tema>?tpl=yes&…`.
  Vlastní ntfy na stejném stroji ale **nepomůže, když spadne celý server** — na to je druhý kanál níž.

Test bez rozbíjení serveru (stejný tvar jako od dohledu):
```bash
curl -H "Content-Type: application/json" -d '{"message":"GlucoBite dohled: zkusebni zprava"}' "https://ntfy.sh/<tema>?tpl=yes&t=GlucoBite&m=%7B%7B.message%7D%7D"
```

### Co jsme při zkoušce viděli (16. 11. 2026)

- `curl -s http://127.0.0.1:8876/ready` = `{"status":"ready","mode":"api-adapter","alerting":"armed"}` hned po
  nastavení (`armed` = hlídač běží; ⚠️ neznamená, že zprávy **dorazí** — to ukáže jen skutečná zpráva nebo test výš).

  ![/ready s alerting: armed](obrazky/MPK7-03-ready-armed.png)
- Poplach přišel do **5–10 minut** po zastavení backendu (dohled kontroluje po 5 min); po spuštění backendu přišlo
  do 10 minut i *„GlucoBite dohled: backend je zase zdravý — podívejte se do dohledu“*.
- ⚠️ Nález pro vývoj: když dohled poplach **nedoručí** (např. špatná adresa), po opravě adresy a restartu dohledu
  se stejný poplach už znovu neposlal (ohlášený stav si pamatuje). Po opravě adresy proto ověř doručení testem `curl` výš.
- V logu dohledu se při výpadku backendu objevuje `alert_watcher.read_failed` — to je **očekávané** (hlídač backend nepřečetl).

Pushover, Telegram a podobné služby chtějí vlastní tvar zprávy (token, chat) — přímo z dohledu **nejspíš nepůjdou**
bez prostředníka (např. právě Home Assistant).

---

## ⚠️ Pasti

| Co vidíš | Proč | Co dělat |
|---|---|---|
| v logu `alert_watcher.disabled_missing_or_invalid_config` | chybí / je prázdný `ha-webhook-url`, `admin-username` nebo `admin-password`, nebo adresa nezačíná `http://` / `https://` | doplň soubory, práva `10001` / `640`, restart |
| zpráva *„hlídač se nemůže přihlásit k backendu (401/403)“* | špatný e-mail / heslo v `admin-username` / `admin-password`, nebo účet není správce | oprav soubory; účet hlídače vytvoř znovu (`scripts/create_dashboard_admin.py`, `deploy/README-dohled.md`) |
| nic nepřichází, log je čistý | Home Assistant zprávu nepřijal (adresa `localhost`, `local_only`, firewall) | test `curl` z kroku 4; adresa HA v domácí síti |
| přišla zpráva „… je zase zdravý“ | to je zotavení (`recovery`) | nic, problém skončil |
| u člověka „sledování zase funguje“ | týká se **sledování** (data / telefon), ⛔ ne jeho zdraví | — |

Kontakt: lukas@glucobite.app
