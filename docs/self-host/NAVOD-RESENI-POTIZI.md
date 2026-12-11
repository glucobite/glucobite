# 🧯 Řešení potíží — nejčastější problémy

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🔎 Hledej podle **textu, který vidíš** (Ctrl+F). Texty v uvozovkách jsou **doslova** z aplikace / serveru
> (verze z 9. 11. 2026); `kód v logu` je řádek, který najdeš v logu serveru:
> ```bash
> docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite
> ```
> 🩺 Kontrola serveru jedním příkazem (řekne co a proč, nic nemění): `python3 deploy/glucobite.py doctor`

⭐ **Nejdřív to nejdůležitější:** alarmy nízké / vysoké glykémie vznikají **v telefonu**. Když server nejede, appka
dál čte senzor (LibreLinkUp / Dexcom Share přímo z telefonu) a alarmy běží. **Hlavní alarmy nech zapnuté i v oficiální
aplikaci senzoru.**

---

## 📱 Appka a server

### 1. „Aplikace se smí připojit jen k serveru s https://.“
Adresa serveru v appce začíná `http://` nebo je bez `https://`. Appka z bezpečnostních důvodů mluví jen šifrovaně.
➡️ Na přihlašovací obrazovce **Změnit server** → `https://<tvoje-adresa>`. Server musí mít certifikát (nginx, Tailscale).

### 2. „Tohle není platná adresa serveru (https://…, bez cesty a bez lomítka na konci).“
➡️ Jen `https://adresa` — bez `/api`, bez `/` na konci, bez mezer. Nebo naskenuj **QR kód serveru**.

### 3. Appka se nepřipojí, i když adresa sedí
- V prohlížeči **telefonu** otevři `https://<adresa>/api/v1/version-info`. Nenačte se ⇒ problém je v síti / serveru, ne
  v appce.
- **Tailscale (varianta A):** appka Tailscale musí v telefonu **běžet a být připojená**.
- Prohlížeč hlásí chybu **certifikátu** ⇒ prošlý nebo chybějící certifikát (`NAVOD-TAILSCALE.md` / `NAVOD-VPS.md`).
- Na serveru: `docker compose -f deploy/docker-compose.yml --env-file .env ps` — všechny služby `Up`?

### 4. „Automatické přihlášení se teď nepovedlo (nejspíš bez sítě). Přihlášení v telefonu zůstalo — …“
Telefon nebo server teď nejsou na síti. Nic se nesmazalo. ➡️ Počkej na síť, zkus znovu. Alarmy ze senzoru v telefonu běží dál.

### 5. „Jste offline. Vráceno do fronty: … — odešle se samo, až bude připojení.“
Záznamy čekají v telefonu a odešlou se samy. ➡️ Nic nedělej, jen nevymazávej data appky a **neodinstalovávej** ji
(odinstalace = ztráta neodeslaných záznamů).

---

## 🔑 Účet a přihlášení

### 6. „Přihlášení se nezdařilo. Zkontrolujte údaje.“
Špatný e-mail / heslo, nebo jsi přihlášený k **jinému serveru** (zkontroluj adresu pod „Změnit server“).

### 7. Zapomenuté heslo — e-mail nepřišel
- Server bez nastaveného e-mailu ho **neodešle**; v logu `password_reset.smtp_not_configured`.
  ➡️ Nastav e-mail: [`NAVOD-EMAIL-SMTP.md`](NAVOD-EMAIL-SMTP.md), nebo heslo obnoví **správce serveru**:
  [`NAVOD-ZAPOMENUTE-HESLO.md`](NAVOD-ZAPOMENUTE-HESLO.md).
- Zkontroluj složku **Spam**.

### 8. „Odkaz je neplatný nebo mu vypršela platnost. Vyžádejte si prosím nový.“
Odkaz z e-mailu je starý nebo už použitý. ➡️ V appce znovu **Zapomenuté heslo**.

### 9. „Kód pozvánky neplatí — je překlepnutý, prošlý (platí 7 dní), už použitý, nebo zrušený. …“
➡️ Správce vytvoří **novou pozvánku** (v appce, kapitola Domácnost a pozvánky).

### 10. „Na tomto serveru se bez pozvánky registrovat nejde. …“
Na serveru se registruje **jen s kódem pozvánky** (nebo prvním instalačním kódem správce). ➡️ Požádej správce o kód.

### 11. První účet nejde založit — appka chce kód
Prázdný server vypíše **jednorázový instalační kód** do logu (při každém restartu **nový**):
```bash
docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite | grep setup_token
```
➡️ Kód (`XXXX-XXXX-XXXX-XXXX`) zadej do pole **„Kód pozvánky“** (`deploy/README.md` kroky 8–9).

### 12. „Heslo je příliš slabé nebo příliš běžné. Zvolte delší heslo (aspoň 8 znaků), které nepoužíváte jinde.“
➡️ Delší heslo, ideálně věta nebo správce hesel.

---

## 🩸 Data ze senzoru

### 13. LibreLinkUp: „LibreLinkUp vyžaduje JINÝ email než váš FreeStyle Libre účet.“
GlucoBite čte Libre **jen přes cloud LibreLinkUp** (přímé čtení senzoru přes NFC / Bluetooth ve veřejné verzi není).
➡️ V oficiální aplikaci Libre pozvi **sledujícího** s jiným e-mailem (u Gmailu stačí k adrese přidat `+libre` před zavináč), v aplikaci LibreLinkUp
pozvánku přijmi a tyto údaje zadej do GlucoBite.

### 14. „Připojení LibreLinkUp se nepovedlo — nic se nezměnilo, zkuste to znovu.“
Špatné heslo LibreLinkUp, nepřijatá pozvánka sledujícího, nebo výpadek služby. ➡️ Přihlas se zkusmo přímo do aplikace
LibreLinkUp stejnými údaji.

### 15. „Sledovaný člověk v účtu LibreLinkUp už není — data z Libre se neberou. …“
Sdílení v aplikaci Libre bylo zrušené. ➡️ Odpoj účet a připoj znovu s výběrem člověka.

### 16. „Připojeno … dní, žádná data nedorazila“
Zdroj je připojený, ale nic nepřišlo. Dexcom: v aplikaci Dexcom musí být zapnuté **Sdílení (Share)** — co přesně,
ukáže dlaždice Dexcom v průvodci appky. Garmin: *„… zkontrolujte, že na hodinkách běží widget GlucoBite a telefon má připojení.“* Oura: otevři aplikaci Oura.

### 17. „Oura na tomto serveru není nastavená (správce musí doplnit přístup k Oura API). …“
Server nemá přístupové údaje k Oura. ➡️ Bez nich prsten připojit nejde (volitelné). Nastavení: [`NAVOD-SPRAVCE-NASTAVENI-SERVERU.md`](NAVOD-SPRAVCE-NASTAVENI-SERVERU.md), část 1.

---

## 🔔 Alarmy

### 18. Alarm v noci nepřišel
- Telefon appku uspal. Průvodce varuje: *„Bez výjimky z optimalizace baterie vás systém uspí a zmeškáte noční hypo alarm“*.
  ➡️ V nastavení telefonu dej GlucoBite **výjimku z optimalizace baterie** a povol notifikace (návod k aplikaci, kapitola o alarmech).
- Nechodila data ze senzoru (bod 13–16).
- Správce to ráno uvidí v dohledu na stránce **Pacienti** (*„⛔ Alarmy NEFUNGUJÍ“*) — [`NAVOD-DOHLED-PRUVODCE.md`](NAVOD-DOHLED-PRUVODCE.md).
- ⭐ Hlavní alarmy nech zapnuté i v oficiální aplikaci senzoru.

---

## ⬆️ Aktualizace

### 19. „Je k dispozici verze …“
Server hlásí novější appku. Proužek jde zavřít (vrátí se nejdřív za 24 h). ➡️ Sestav novou verzi stejným klíčem a nainstaluj
**přes** starou: [`docs/navody/aktualizace-aplikace/NAVOD.md`](../navody/aktualizace-aplikace/NAVOD.md).

### 20. Android: „Aplikace nebyla nainstalována“
(Text systému Android, ne GlucoBite.) Nejčastěji: nová verze je podepsaná **jiným klíčem**, má **nižší číslo verze**, nebo
jiné ID aplikace. ➡️ Viz [`docs/navody/aktualizace-aplikace/NAVOD.md`](../navody/aktualizace-aplikace/NAVOD.md) — ⛔ neodinstalovávej
bez rozmyslu, smažou se data v telefonu.

### 21. „soubor je z novější verze aplikace — aktualizujte aplikaci“
Soubor neodeslaných záznamů vznikl v novější appce. ➡️ Nejdřív aktualizuj appku, pak import.

---

## 🖥️ Server

### 22. Backend nenastartuje: „Slabe/testovaci sekrety v production — backend ODMITA nastartovat“
V `.env` je slabé / zástupné heslo nebo klíč (i heslo databáze v `DATABASE_URL`). ➡️ `python3 deploy/glucobite.py doctor`
řekne které. ⛔ **Šifrovací klíče** (`CREDENTIALS_ENCRYPTION_KEY`, `DATA_ENCRYPTION_KEY`) **nikdy neměň** — data by
přestala jít přečíst; měnit se smí jen přístupová hesla.

### 23. `doctor`: „v .env zustalo CHANGE_ME: …“ / „DB_PASSWORD je prazdne“ / „heslo v DATABASE_URL se neshoduje s DB_PASSWORD“
➡️ Doplň / sjednoť hodnoty v `.env` (nejjednodušší je čistá instalace `python3 deploy/glucobite.py install …`, `deploy/README.md` krok 1).

### 24. nginx se pořád restartuje, v logu `pread() … Is a directory`
Chybí soubor, který nginx připojuje (Docker místo něj vyrobil prázdnou **složku**). ➡️ ⭐ Nejdřív
`python3 deploy/glucobite.py doctor` — vypíše, který soubor chybí (`deploy/nginx.conf`, `deploy/nginx/…`); smaž prázdnou
složku a vytvoř soubor podle `deploy/README.md` krok 2, pak `doctor` znovu (`Souhrn: 0 chyb`).

### 25. Záloha `data/`: `Permission denied`
Soubory v `data/` patří uživateli kontejneru. ➡️ Zálohuj **přes kontejner** (`deploy/README.md` krok 10).

### 26. Plný disk / dohled: „GlucoBite dohled: nejde zapisovat do úložiště (dokumenty/report) — mrkni na dohled“
➡️ `df -h` na serveru; smaž staré zálohy (ne tu poslední!), `docker image prune` (nepoužívané staré obrazy).

---

## 📊 Dohled

### 27. `/ready` vrací 503 / `doctor`: „kontejner dohledu (UID 10001) neprecte deploy/dohled-secrets/service-key“
➡️ `python3 deploy/glucobite.py dohled-klic` (nastaví práva sám), případně ruční `chown` / `chmod` z `deploy/README-dohled.md` krok 1.

### 28. Upozornění dohledu nechodí, v logu dohledu `alert_watcher.disabled_missing_or_invalid_config`
Chybí `ha-webhook-url`, `admin-username` nebo `admin-password` v `deploy/dohled-secrets/`.
➡️ [`NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md`](NAVOD-UPOZORNENI-DOHLEDU-WEBHOOK.md).

### 29. Karty záloh v dohledu ukazují ❔ „Neznámé“
Na běžné instalaci v pořádku — dohled o ručních zálohách neví. Viz [`NAVOD-DOHLED-PRUVODCE.md`](NAVOD-DOHLED-PRUVODCE.md).

---

## 🧠 Modely předpovědi

### 30. Dohled → Modely: „Model předpovědi není součástí instalace; GlucoBite počítá podle pevných pravidel.“
To je **správně**. Server žádný model předpovědi nepouští; návrh dávky i varování o klesající glykémii počítá appka podle
pevných pravidel. Modely se vyvíjejí odděleně a do aplikace se dostanou jen jako nová verze kódu. Trénink na tvém serveru
**neprobíhá**.

---

## 🛠️ Údržba serveru (aktualizace, restart, SSH)

Celý postup krok za krokem: údržba serveru (na webu).

### 31. Po restartu serveru se nepřipojím přes SSH (`Connection timed out` / `No route to host`)
Server ještě startuje (mini PC / Raspberry Pi 1–3 min), nebo mu router po restartu přidělil **jinou místní adresu**
(🧪 ve zkoušce 19. 11. 2026 se to stalo). ➡️ Počkej 2 minuty. ⭐ Připojuj se **jménem z Tailscale**
`ssh -l gb glucobite.xxxx.ts.net` — to se po restartu nemění a router kvůli tomu nastavovat nemusíš.
Bez Tailscale (veřejná doména a přesměrovaný port na routeru) potřebuje server v routeru **rezervovanou adresu**
— postup a připravený dotaz pro AI asistenta: údržba serveru (na webu), UD-K10.

### 32. `cat /etc/apt/apt.conf.d/20auto-upgrades` → `No such file or directory`
Automatické bezpečnostní aktualizace **nejsou zapnuté** (🧪 tak je to po instalaci Debianu 13; u Raspberry Pi OS nevyzkoušeno).
➡️ `sudo apt -y install unattended-upgrades`, pak `sudo dpkg-reconfigure -plow unattended-upgrades` a v okně
**šipkou doleva na `<Yes>`**, teprve pak Enter (předvybrané je `<No>`). Znovu `cat …` ⇒ dva řádky končící `"1";`.

### 33. Vypnul jsem přihlášení heslem, ale `sudo sshd -T` pořád ukazuje `passwordauthentication yes`
Na Ubuntu je soubor `/etc/ssh/sshd_config.d/50-cloud-init.conf` s `PasswordAuthentication yes`; SSH bere **první**
hodnotu a soubory čte podle abecedy. ➡️ Svůj soubor pojmenuj **`01-glucobite.conf`** (`ls /etc/ssh/sshd_config.d/`,
přejmenuj `sudo mv …/50-glucobite.conf …/01-glucobite.conf`), pak `sudo sshd -t`, `sudo sshd -T` a
`sudo systemctl reload ssh`. ⭐ Měj otevřené druhé okno SSH, dokud nevyzkoušíš přihlášení klíčem.

### 34. `apt update`: `Connection failed` / `W: Some index files failed to download.`
Server s aktualizacemi je z tvé sítě zrovna nedostupný (🧪 stalo se ve zkoušce). Nic se nerozbilo. ➡️ Zkus to za pár
hodin; když to trvá dny, zkontroluj internet a DNS serveru.

### 35. `Could not get lock /var/lib/dpkg/lock-frontend`
Zrovna běží automatické aktualizace. ➡️ Počkej pár minut a zkus znovu.

### 36. Docker nebo Tailscale je starý, i když automatické aktualizace běží
Automatické aktualizace berou jen opravy **systému** (🧪 Ubuntu i Debian). ➡️ Docker a Tailscale přijdou s ruční
měsíční údržbou: `sudo apt update` a `sudo apt full-upgrade`.

---

## 🆘 Nic z toho nepomohlo

1. `python3 deploy/glucobite.py doctor` a log serveru (příkaz nahoře).
2. ⛔ Nikomu neposílej `.env`, klíče, hesla ani instalační kód. Z logu pošli jen řádek s chybou (bez e-mailů a adres).
3. Kontakt: lukas@glucobite.app
