# 🔑 Zapomenuté heslo na serveru bez e-mailu — obnova správcem

> 📅 **Stav k 9. 11. 2026.**
> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🎯 Pro **správce vlastního serveru** (toho, kdo server nainstaloval a má k němu přístup do terminálu).
> 💻 Každý příkaz je na **samostatném řádku** — kopíruj a spouštěj po jednom.
> ✉️ Dotazy: lukas@glucobite.app

## 🧭 Kdy to potřebuješ

Někdo z domácnosti zapomněl heslo do GlucoBite a tvůj server **nemá nastavený e-mail** (SMTP,
[`NAVOD-EMAIL-SMTP.md`](NAVOD-EMAIL-SMTP.md)). Tlačítko „Zapomněli jste heslo?“ v aplikaci pak **nic nepošle** —
server nemá jak e-mail odeslat.

⭐ Řešení: ty jako správce vyrobíš na serveru **jednorázový odkaz pro obnovu hesla** a pošleš ho uživateli.
Uživatel na něj klepne v telefonu, otevře se aplikace a **nové heslo si nastaví sám**.

| Co | Jak to je |
|---|---|
| 🔐 Kdo zná nové heslo | **jen uživatel** — ty jako správce heslo nevidíš ani nenastavuješ |
| ⏱️ Jak dlouho odkaz platí | **60 minut** (dá se nastavit 5–120 minut) a jen **jednou** |
| 🔁 Když příkaz spustíš znovu | starší, ještě nepoužitý odkaz téhož účtu **přestane platit** |
| 📱 Co se stane po změně hesla | uživatel se **odhlásí na všech zařízeních** a přihlásí se novým heslem |
| 📝 Co zůstane zapsané | v záznamu událostí serveru (audit) „správce vydal kód“ — kdy a pro který účet, **bez kódu** |

## 🪜 Postup krok za krokem

1. 🖥️ **Přihlas se do terminálu serveru** (stejně jako při instalaci) a přejdi do složky s GlucoBite (kořen repa —
   tam, kde leží soubor `.env`).
2. ▶️ **Spusť příkaz** (místo `uzivatel@example.org` napiš e-mail účtu, který zapomněl heslo):
   ```bash
   python3 deploy/glucobite.py reset-heslo uzivatel@example.org
   ```
   Potřebuješ delší platnost (třeba uživatel je zrovna pryč od telefonu)? Přidej minuty (5 až 120, nejvýš 2 hodiny):
   ```bash
   python3 deploy/glucobite.py reset-heslo uzivatel@example.org --platnost-minut 120
   ```
3. 👀 **Co uvidíš** (zkráceně, kód je vymyšlený):
   ```text
   OK: jednorazovy kod pro obnovu hesla je pripraveny.
     Ucet:     uzivatel@example.org
     Plati do: 2026-11-09 21:30 UTC - a jen JEDNOU.

   1) Odkaz pres tvuj server (otevre aplikaci, kdyz je nastaveny assetlinks.json):
      https://tvuj-server.example.org/reset-password?token=Xy7...
   2) Primy odkaz do aplikace (nektere chatovaci aplikace ho neumi otevrit klepnutim):
      glucobite://reset-password?token=Xy7...
   ```
   ℹ️ Čas je v **UTC** (v zimě je u nás o 1 hodinu víc, v létě o 2).
4. 📤 **Pošli uživateli jeden z odkazů** zprávou, kterou čte **na telefonu s GlucoBite** (SMS, chat…).
   ⭐ Přednostně odkaz **1)** začínající `https://` — ten jde v každé aplikaci otevřít klepnutím.
5. 📱 **Uživatel klepne na odkaz** → otevře se GlucoBite na obrazovce **„Obnovit heslo“** → zadá nové heslo
   (aspoň 8 znaků) dvakrát → **„Nastavit heslo“**.
6. ✅ Aplikace napíše, že se heslo změnilo. Uživatel se přihlásí **novým heslem**. Hotovo.

## ⚠️ Když něco nejde

| Co vidíš | Proč | Co udělat |
|---|---|---|
| `STOP: Ucet s timto e-mailem na serveru neni` | překlep v e-mailu nebo účet na tomhle serveru neexistuje | zkontroluj e-mail (přesně ten, kterým se uživatel přihlašuje) a spusť znovu |
| `STOP: Ucet je deaktivovany` | účet byl vypnutý (deaktivace v aplikaci) — s ním se přihlásit nejde | kód se **nevydal**; obnova hesla tady nepomůže |
| `STOP: chybi .env` / `chybi deploy/docker-compose.yml` | příkaz neběží v kořeni repa, nebo server není nainstalovaný | přejdi do složky s GlucoBite; kontrola: `python3 deploy/glucobite.py doctor` |
| `CHYBA: prikaz skoncil kodem …` | server (kontejner `glucobite`) neběží | `python3 deploy/glucobite.py doctor`, pak server spusť podle návodu instalace |
| odkaz `https://…` otevře **prohlížeč** místo aplikace | Android aplikaci k tvému serveru ještě „nespároval“ — chybí nebo nesedí soubor `assetlinks.json` | správce: `python3 deploy/glucobite.py assetlinks <otisk>` (níž); uživatel mezitím zkusí odkaz **2)** `glucobite://…` |
| na odkaz `glucobite://…` nejde klepnout | některé chatovací aplikace umí otevírat jen odkazy `https://` | pošli odkaz **1)** `https://…`, nebo zkus jinou aplikaci (třeba SMS) |
| aplikace hlásí „Odkaz je neplatný nebo mu vypršela platnost“ | odkaz vypršel, už byl použitý, nebo jsi mezitím vydal novější | spusť příkaz znovu a pošli **nový** odkaz |

ℹ️ Kód z odkazu aplikace **neumí zadat ručně** — odkaz se musí otevřít v telefonu, kde je GlucoBite.

### 🔗 Aby odkaz `https://` otevřel rovnou aplikaci (`assetlinks.json`)

Android otevře odkaz z tvého serveru přímo v GlucoBite jen tehdy, když server zveřejní soubor
`/.well-known/assetlinks.json` s **otiskem podpisového certifikátu tvé APK**. Ten vyrobíš jedním příkazem:

```bash
python3 deploy/glucobite.py assetlinks AB:CD:EF:...
```

- Otisk je **SHA-256** (64 znaků 0–9 a A–F; s dvojtečkami i bez). Najdeš ho ve výpisu při sestavení APK, nebo
  na počítači s Javou: `keytool -printcert -jarfile tvoje.apk` (řádek `SHA256:`).
- Příkaz z otisku sám odvodí **ID aplikace** (`app.glucobite.k` + prvních 12 znaků otisku malými písmeny — stejně
  jako sestavení APK) a zapíše `deploy/nginx/public/assetlinks.json`. nginx ho čte bez restartu.
- Jde to i rovnou při instalaci: `python3 deploy/glucobite.py install … --otisk-apk AB:CD:…`.
- Nový podpisový klíč = jiný otisk = jiné ID = jiná aplikace. Pak `assetlinks … --prepsat`.
- Android si spárování ověřuje **při instalaci** aplikace — kdo měl GlucoBite nainstalovanou dřív, než soubor
  existoval, může potřebovat aplikaci aktualizovat (nainstalovat novou verzi), než se odkaz začne otevírat v ní.

## 🔒 Bezpečnost

- ⭐ **Kdo má odkaz, může si nastavit heslo k tomu účtu.** Posílej ho jen tomu, komu účet patří, a jen cestou, kterou
  čte jen on. Nikam ho neukládej (poznámky, sdílené dokumenty).
- Odkaz platí krátce a jen jednou; po nastavení nového hesla přestanou platit všechna stará přihlášení.
- Kód se nezapisuje do logu serveru ani do databáze — v databázi je jen jeho **otisk** (z něj se kód dopočítat nedá).
- Příkaz spouští jen ten, kdo má přístup do terminálu serveru. Kdo ho má, má i jiné možnosti — přístup k serveru
  proto chraň (heslo / klíč SSH).

## 🧑‍💻 Pro IT lidi (30 s)

`deploy/glucobite.py reset-heslo <email> [--platnost-minut N]` = obal nad
`docker compose -f deploy/docker-compose.yml --env-file .env exec -T glucobite python scripts/reset_heslo.py <email>`.
Backend vytvoří `PasswordResetToken` (v DB `hash_token` = SHA-256 s pepřem, platnost 5–120 min, výchozí 60), starší
nepoužité tokeny účtu označí jako použité, zapíše audit `auth.password_reset_admin_code` (bez tokenu) a vypíše odkazy
`PUBLIC_BASE_URL/reset-password?token=…` a `glucobite://reset-password?token=…` jen na stdout. Heslo nastaví klient přes
existující `POST /api/v1/auth/reset-password` (pravidla síly hesla, `revoke_all_for_user`). Kódy: 0 vydáno,
2 špatný vstup / účet neexistuje, 3 účet deaktivovaný. Žádné nové webové rozhraní, žádné spojení ven.
