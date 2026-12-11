# 📧 E-mail serveru (SMTP) — obnova hesla a hlášení pádů

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🎯 Pro **správce serveru**. Nepovinné — server i appka bez e-mailu fungují, jen neodejde e-mail s obnovou hesla.

## 🧭 K čemu server e-mail potřebuje

| Co | Bez e-mailu (SMTP) | S e-mailem |
|---|---|---|
| 🔑 **Zapomenuté heslo** (appka → „Zapomenuté heslo“) | e-mail **neodejde**; v logu serveru `password_reset.smtp_not_configured` | přijde e-mail s odkazem / kódem pro nové heslo |
| 💥 **Hlášení pádu appky** | hlášení se jen zapíše do logu serveru (`crash_report.smtp_not_configured`) | navíc přijde e-mail na adresu `CRASH_REPORT_EMAIL_TO` (tobě, správci) |
| 🔔 Upozornění dohledu | ➖ e-mailem nejdou nikdy (dohled umí jen webhook — `NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md`) | ➖ totéž |
| 🩸 Alarmy glykémie | ➖ e-mailem nejdou nikdy — dělá je jen telefon | ➖ totéž |

⭐ **Bez SMTP existuje i jiná cesta:** zapomenuté heslo člena domácnosti může obnovit **správce serveru** — viz
[`NAVOD-ZAPOMENUTE-HESLO.md`](NAVOD-ZAPOMENUTE-HESLO.md).

## ⚙️ Proměnné v `.env`

V `.env` (vzor `.env.example`, oddíl **„E-MAIL (reset hesla + hlaseni padu)“**) jsou tyto proměnné — hodnoty doplníš
podle svého poskytovatele níž:

| Proměnná | Co do ní patří | Povinná |
|---|---|---|
| `SMTP_HOST` | adresa odchozího serveru poskytovatele | ✅ |
| `SMTP_PORT` | `465` (GlucoBite se připojuje **rovnou šifrovaně** — SSL od začátku) | výchozí `465` |
| `SMTP_USER` | přihlašovací jméno (většinou celý e-mail) | ✅ |
| `SMTP_PASSWORD` | heslo — ⭐ u Gmailu / Seznamu s dvoufázovým ověřením **heslo pro aplikace**, ne tvoje běžné heslo | ✅ |
| `SMTP_FROM` | adresa odesílatele; prázdné = stejná jako `SMTP_USER` | ➖ |
| `CRASH_REPORT_EMAIL_TO` | kam mají chodit hlášení pádů appky (tvůj e-mail) | jen pro hlášení pádů |
| `PUBLIC_BASE_URL` | veřejná adresa serveru (`https://…`, bez `/` na konci) — odkaz v e-mailu obnovy hesla | doporučeno |

⚠️ Bez `PUBLIC_BASE_URL` e-mail obnovy hesla nese jen odkaz pro appku a **kód k opsání** (v logu
`password_reset.public_base_url_not_configured`).

⛔ `.env` nikdy neposílej, nevkládej do chatu ani do gitu. Heslo pro aplikace ber jako heslo.
⚠️ GlucoBite umí jen **port 465 (SSL)**. Poskytovatel, který nabízí jen port 587 (STARTTLS), nepůjde.

---

## 📮 Varianta A: Seznam

> **S GlucoBite nevyzkoušeno.** Údaje podle běžně uváděného nastavení pošty Seznamu (odchozí server podle nápovědy Seznamu,
> port 465, SSL, přihlášení celým e-mailem); ověř v nápovědě Seznamu.

1. 💡 Založ si pro server **samostatnou schránku** (na Seznamu) — ne svoji hlavní.
2. Máš-li zapnuté **dvoufázové ověření**: Účet Seznam → **Zabezpečení účtu** → **Dvoufázové ověření** → řádek
   **Heslo pro aplikace** → **Nastavit**. Vzniklé heslo dej do `SMTP_PASSWORD`. Bez dvoufázového ověření se použije
   běžné heslo schránky.
3. Do `.env`:
   ```
   SMTP_HOST=<odchozi-server-podle-napovedy-seznamu>
   SMTP_PORT=465
   SMTP_USER=<cela-adresa-schranky-na-seznamu>
   SMTP_PASSWORD=<heslo pro aplikace>
   CRASH_REPORT_EMAIL_TO=<tvuj e-mail>
   ```

## 📮 Varianta B: Gmail (heslo aplikace)

> Podle oficiální nápovědy Google (https://support.google.com/accounts/answer/185833, načteno 9. 11. 2026);
> **S GlucoBite nevyzkoušeno.**

1. 💡 Opět ideálně **samostatný** účet Google pro server.
2. Zapni **dvoufázové ověření** — bez něj heslo aplikace nejde vytvořit. ⚠️ Nejde ani u pracovního / školního účtu
   a u účtu s Rozšířenou ochranou.
3. Otevři https://myaccount.google.com/apppasswords, pojmenuj heslo (např. „GlucoBite server“) a vytvoř ho.
   Dostaneš **16místný kód** — to je `SMTP_PASSWORD` (mezery vynech). ⚠️ Když změníš heslo účtu Google, hesla
   aplikací přestanou platit ⇒ vytvoř nové.
4. Do `.env`:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=465
   SMTP_USER=<cela-adresa-uctu-gmail>
   SMTP_PASSWORD=<16mistne heslo aplikace>
   CRASH_REPORT_EMAIL_TO=<tvuj e-mail>
   ```

## 📮 Varianta C: vlastní doména (hosting, Microsoft 365, …)

Poskytovatel ti dá **adresu odchozího serveru (SMTP)**, **port 465 s SSL/TLS**, jméno a heslo. Ty dej do
`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`; `SMTP_FROM` může být hezčí adresa (např. adresa „server@“ na tvé doméně), pokud ji
poskytovatel dovolí jako odesílatele. Konkrétní poskytovatele jsme nevyzkoušeli.

💡 E-maily z nové domény můžou padat do **spamu** — u domény nastav záznamy SPF / DKIM podle návodu poskytovatele.

---

## ✅ Zapnutí a kontrola

1. Po úpravě `.env` restartuj backend, aby si hodnoty načetl (z kořene repa):
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env up -d --force-recreate glucobite
   ```
2. V prohlížeči otevři `https://<tvoje-doména>/api/v1/version-info` a v části `modules` hledej:
   - `"password_reset_email": true` ✅ SMTP pro obnovu hesla je nastavené,
   - `"crash_report_email": true` ✅ hlášení pádů půjdou e-mailem.

   `false` = chybí některá z povinných proměnných (viz tabulka výš).
3. Zkouška naostro: v appce na přihlašovací obrazovce **Zapomenuté heslo** → svůj e-mail → e-mail má přijít do pár
   minut (zkontroluj i spam).
4. Když nepřijde, podívej se do logu (hledej `password_reset`):
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite
   ```

## ⚠️ Pasti

| V logu / co vidíš | Proč | Co dělat |
|---|---|---|
| `password_reset.smtp_not_configured` | chybí `SMTP_HOST`, `SMTP_USER` nebo `SMTP_PASSWORD` | doplň `.env`, krok 1 |
| `password_reset.public_base_url_not_configured` | chybí `PUBLIC_BASE_URL` | doplň adresu serveru, krok 1 |
| `crash_report.smtp_not_configured` | chybí SMTP nebo `CRASH_REPORT_EMAIL_TO` | doplň, krok 1 |
| přihlášení k SMTP odmítnuto | běžné heslo místo hesla pro aplikace, překlep, vypnutý přístup aplikací u poskytovatele | nové heslo pro aplikace |
| e-mail nepřišel, log čistý | spam, nebo poskytovatel zprávu zadržel | složka Spam; u vlastní domény SPF / DKIM |
| `version-info` pořád `false` | backend neběží s novým `.env` | krok 1 (`--force-recreate`) |

Kontakt: lukas@glucobite.app
