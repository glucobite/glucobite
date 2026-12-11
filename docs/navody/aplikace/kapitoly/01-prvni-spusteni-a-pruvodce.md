# 🚀 01 · První spuštění a průvodce nastavením

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A01**. Snímky: Zkušebna, emulátor Pixel 6, zkušební APK `1.46.0` (přefoceno 12. 11. 2026; kroky průvodce 1–16 a Přehled znovu 13. 11. 2026 — cesty „Menu → …“; kroky 3 (Syai) a 4 (upozornění) znovu 19. 11. 2026 nad `1.48.0`), nový vymyšlený účet
> `navod.novy@zkusebna.example.com` (Jan Novák). Na snímcích je vymyšlená adresa serveru `https://glucobite.xxxx.ts.net` — vy uvidíte
> adresu **svého** serveru.

## 🎯 Co budete mít na konci

Účet na svém serveru GlucoBite, prošlý průvodce (16 kroků), povolená upozornění a běh na pozadí a otevřený **Přehled**.

![Přehled s připojeným senzorem — aktuální glykémie, trend, graf a aktivní inzulin](../obrazky/01-A01-K13d-prvni-prehled.png)

## 🧰 Co potřebujete

| Co | Poznámka |
|---|---|
| 📱 Telefon s Androidem a nainstalovanou aplikací GlucoBite | sestavení viz samostatný návod (připravuje se) |
| 🖥️ Adresu svého serveru GlucoBite | např. `https://glucobite.example` |
| 🔒 Server doma přes Tailscale ⇒ zapnutý **Tailscale v telefonu** | bez něj telefon na server nedosáhne — viz [Tailscale — soukromá síť](/navody/server/tailscale); adresa pak vypadá jako `https://glucobite.xxxx.ts.net` |
| 🔑 Kód pozvánky | od správce serveru; na úplně novém serveru zadá první účet (správce) jednorázový **instalační kód** ze záznamu (logu) serveru — příkaz je v [kroku 2](#a01-k2) |
| 📡 Připravené sdílení senzoru | LibreLinkUp nebo Dexcom Share v aplikaci výrobce — [Než začnete se senzorem](/navody/priprava-senzoru); jde to i později |
| 📋 Své hodnoty od diabetologa | cílové rozmezí, ICR (g sacharidů na 1 jednotku), ISF (mmol/L na 1 jednotku) — nepovinné. ⛔ Hodnoty neodhadujte |
| ⏱️ Čas | asi 10 minut |

## 👣 Kroky

### KROK 1 — Přihlašovací obrazovka a adresa serveru  (kód kroku: `A01-K1`)

**Proč:** aplikace musí vědět, na který server GlucoBite se připojuje — všechna data patří **vašemu** serveru.

**Udělejte:**
1. Otevřete aplikaci **GlucoBite**. Uvidíte obrazovku **Přihlášení** s řádkem **Server: …**.
2. Je-li adresa jiná než adresa vašeho serveru, klepněte na **Změnit server**, napište adresu a klepněte na **Ověřit a uložit**.

| Přihlášení | Změna serveru |
|---|---|
| ![Přihlášení](../obrazky/01-A01-K1-prihlaseni.png) | ![Změnit server](../obrazky/01-A01-K1b-zmenit-server.png) |

*Na snímku je vymyšlená adresa `https://glucobite.xxxx.ts.net`; vy zadáte `https://…` svého serveru.*

**Uvidíte:** pod logem řádek **Server:** s adresou vašeho serveru.

**Když ne:**
- Ověření adresy selže ⇒ zkontrolujte překlep, `https://` na začátku a že server běží (otevřete adresu v prohlížeči telefonu).
- Telefon je na jiné Wi-Fi / mimo domov ⇒ server musí být dostupný i odtud (to řeší návod k serveru).

#### 🔑 Zapomněli jste heslo?

**Udělejte:**
1. Na obrazovce **Přihlášení** klepněte na **Zapomněli jste heslo?**. Otevře se okno **Obnovit heslo**.
2. Napište e-mail svého účtu a klepněte na **Odeslat**. Server vám pošle e-mail s odkazem pro obnovení hesla — ale jen tehdy,
   když má správce serveru nastavené odesílání e-mailů. Jinak vám kód pro obnovu hesla vystaví **správce serveru**.
3. 🆕 od verze 1.45.0 — **máte kód** (z e-mailu nebo od správce serveru)? V okně **Obnovit heslo** klepněte na **Mám kód**.
   Do pole **Kód pro obnovu hesla** kód vložte ze schránky (je dlouhý; můžete vložit i celý odkaz), napište **Nové heslo**
   a **Potvrdit heslo** (aspoň 8 znaků) a klepněte na **Nastavit heslo**.

| Obnovit heslo | Mám kód |
|---|---|
| ![Obnovit heslo — Mám kód, Zrušit, Odeslat](../obrazky/01-A01-K1c-obnovit-heslo.png) | ![Kód pro obnovu hesla a nové heslo](../obrazky/01-A01-K1d-mam-kod.png) |

**Uvidíte:** „Heslo bylo úspěšně změněno. Můžete se přihlásit.“ Nové heslo znáte jen vy — správce serveru ho nevidí.

**Když ne:**
- „Kód je neplatný nebo už byl použit.“ ⇒ zkontrolujte, že jste vložili celý kód; kód jde použít jen jednou.
- „Platnost kódu vypršela.“ ⇒ vyžádejte si nový (e-mailem nebo u správce serveru). Kód od správce platí obvykle 60 minut.
- ⛔ Kód ani odkaz pro obnovu hesla nikomu dalšímu neposílejte — kdo ho má, může si nastavit heslo k vašemu účtu.

Celý postup: [Zapomenuté heslo](/navody/zapomenute-heslo).

### KROK 2 — Vytvoření účtu  (kód kroku: `A01-K2`)

**Proč:** každý člověk má vlastní účet s vlastními daty.

**Udělejte:**
1. Klepněte na **Nemáte účet? Zaregistrujte se**.
2. Vyplňte **E-mail**, **Heslo** (8–128 znaků, ne příliš běžné) a **Potvrzení hesla**.
3. **Kód pozvánky (od správce serveru)** vyplňte kódem, který vám dal správce serveru. Na úplně novém serveru sem první účet zadá jednorázový **instalační kód** ze záznamu (logu) serveru a stane se správcem. E-mail použijte ten, který jste zadali při instalaci serveru (`--admin-email`). Kód najdete takto:
   **Kde:** 🗄️ na serveru přes SSH ([jak na příkazový řádek a SSH](/navody/prikazovy-radek)), ve složce s GlucoBite — tam, kde leží soubor `.env`.
   ```bash
   docker compose -f deploy/docker-compose.yml --env-file .env logs glucobite | grep setup_token
   ```
   Kód má tvar `XXXX-XXXX-XXXX-XXXX` (pole `setup_kod`) a platí, dokud nevznikne správce. Po restartu serveru se vypíše
   nový — řádků může být víc, platí **poslední**. ⛔ Kód nikomu neposílejte a nevkládejte ho do chatu s AI.
4. Klepněte na **Vytvořit účet** a pak na **Přihlásit se**.

| Formulář | Potvrzení |
|---|---|
| ![Vytvořit účet](../obrazky/01-A01-K2-registrace.png) | ![Účet je připravený](../obrazky/01-A01-K2b-ucet-pripraveny.png) |

*Na snímku je vymyšlená adresa `https://glucobite.xxxx.ts.net`; vy zadáte `https://…` svého serveru.*

**Uvidíte:** zprávu **Účet je připravený** — *„Pokud je e-mail nový, účet byl vytvořen. Teď se prosím přihlaste.“*
Pak se přihlaste e-mailem a heslem.

**Když ne:**
- Zpráva vypadá stejně i pro e-mail, který už existuje (záměrně). Když se nejde přihlásit, použijte **Zapomněli jste heslo?**
- Server registraci odmítne bez kódu ⇒ požádejte správce serveru o **kód pozvánky** (kapitola 14). Na úplně novém serveru appka napíše, že server zatím nemá správce ⇒ zadejte **instalační kód** ze záznamu (logu) serveru (příkaz výš v bodě 3).

### KROK 3 — Uvítání a jazyk  (kód kroku: `A01-K3`)

**Proč:** po prvním přihlášení se sám otevře **průvodce nastavením** (16 kroků, nahoře „Krok X z 16“).

**Udělejte:** vyberte **Čeština / Slovenčina / English** a klepněte na **Další**.

![Krok 1 — Vítejte v GlucoBite](../obrazky/01-A01-K3-pruvodce-01-vitejte.png)

**Uvidíte:** „Krok 2 z 16 — Odkud berete glykémii?“

**Když ne:** průvodce se neotevřel ⇒ spustíte ho kdykoli v **Menu → Nastavení → Spustit průvodce nastavením**.

### KROK 4 — Zdroj glykémie a připojení senzoru  (kód kroku: `A01-K4`)

**Proč:** GlucoBite bere glykémii ze senzoru (CGM). Bez senzoru jde zadávat glykémii ručně.
Libre a Dexcom: sdílení (**LibreLinkUp** / **Dexcom Share**) se nejdřív zapíná v aplikaci výrobce — postup je na stránce
[Než začnete se senzorem](/navody/priprava-senzoru).

**Udělejte:**
1. **Krok 2:** vyberte svůj senzor — **FreeStyle Libre** (každý Libre sdílený přes LibreLinkUp: 2, 2 Plus, 3, 3 Plus), **Dexcom** (přes Dexcom Share),
   **Syai** (z oficiální aplikace Syai v tomto telefonu) nebo **Zatím nemám / nastavím později**. Klepněte na **Další**.
2. **Krok 3 (Připojení senzoru):** zaškrtněte **Souhlasím s propojením se službami třetích stran** (bez souhlasu se senzor nepřipojí).
3. Podle senzoru:
   - **Libre:** zadejte e-mail a heslo **LibreLinkUp** (ne GlucoBite!) a klepněte na **Přihlásit k LibreLinkUp**.
     💡 LibreLinkUp potřebuje **jiný** e-mail než váš hlavní účet Libre.
   - **Dexcom:** klepněte na **Připojit Dexcom**, přihlaste se stejnými údaji jako do aplikace Dexcom (ne Follow), zkontrolujte **Region**.
     V aplikaci Dexcom musí být zapnuté sdílení (Share) a aspoň jeden sledující.
   - **Syai** <span class="gb-stitek gb-stitek-verze" title="Čtení hodnot Syai z Health Connect je v aplikaci od verze 1.46.0.">🆕 od APK 1.46.0</span>: v aplikaci Syai
     *Profil → Ekosystém Syai Health → Health Connect* připojte a povolte zápis glukózy. V GlucoBite zaškrtněte potvrzení,
     klepněte na **Zapnout Syai** a pak na **Povolit čtení z Health Connect** (povolte glukózu i čtení na pozadí) —
     podrobně v [kapitole 06, krok 4](/navody/aplikace/06-senzory).
4. Klepněte na **Další** (pokračovat jde i bez připojení — připojíte později v **Menu → Senzor**, kapitola 06).

| Krok 2 — výběr | Libre | Dexcom | Syai | Syai — Health Connect |
|---|---|---|---|---|
| ![Odkud berete glykémii](../obrazky/01-A01-K4-pruvodce-02-zdroj-glykemie.png) | ![Libre — přihlášení](../obrazky/01-A01-K4c-pruvodce-03-libre-prihlaseni.png) | ![Dexcom — přihlášení](../obrazky/01-A01-K4e-dexcom-prihlaseni.png) | ![Syai](../obrazky/01-A01-K4f-pruvodce-03-syai.png) | ![Syai — Povolit čtení z Health Connect](../obrazky/01-A01-K4g-pruvodce-03-syai-health-connect.png) |

**Uvidíte:** „Čekáme na první hodnotu ze senzoru… Obvykle dorazí do pěti minut po připojení.“ Po připojení se ukáže první hodnota.

📍 **Kde je senzor přihlášený:** přihlášení v průvodci platí **v telefonu** (když neběží váš server, telefon dál přijímá
hodnoty a upozornění podle prahů počítá sám – u Libre a Syai, u Dexcomu ověřeno jen automatickými testy; doručení skutečného alarmu při výpadku serveru ověřené není, zvuk ověříte zkušebním alarmem a hlavní alarmy nechte v aplikaci senzoru). U Libre a Dexcomu se údaje zároveň předají **vašemu serveru**, který hodnoty sbírá nonstop jako
zálohu (hodnoty se nezdvojí). Syai běží jen v telefonu: server ho sám nečte, dostane jen hodnoty, které mu telefon pošle. Když je telefon vypnutý
nebo vybitý, nové hodnoty Syai na server nepřijdou. Ověříte v **Menu → Senzor** (obrazovka **Senzory (CGM)**): u vašeho senzoru má stát
**Připojeno**. Když na Přehledu uvidíte pruh „V telefonu není přihlášený žádný senzor…“, telefon bere hodnoty jen ze
serveru se zpožděním. Přihlaste se znovu v **Menu → Senzor**.

**Když ne:**
- Libre: chyba přihlášení ⇒ ověřte, že se stejnými údaji jde přihlásit do aplikace **LibreLinkUp** a že jste tam přijali pozvánku ke sdílení ([Než začnete se senzorem](/navody/priprava-senzoru)).
- Dexcom: „sdílení se nespustí“ ⇒ v aplikaci Dexcom zapněte **Share** a přidejte aspoň jednoho sledujícího ([Než začnete se senzorem](/navody/priprava-senzoru)).
- Syai: červená věta „Chybí oprávnění ke čtení glukózy z Health Connect — bez něj hodnoty Syai nepřijdou.“ ⇒ klepněte na
  **Povolit čtení z Health Connect** a oprávnění povolte. Podrobně kapitola 06, KROK 4.
- ⚠️ GlucoBite je doplněk — **alarmy v aplikaci senzoru nechte zapnuté** (aplikace to připomíná i na této obrazovce).

### KROK 5 — Upozornění a běh na pozadí  (kód kroku: `A01-K5`)

**Proč:** upozornění na nízkou glykémii zazní jen tehdy, když aplikace smí posílat upozornění a Android ji nechá běžet na pozadí.

**Udělejte:**
1. Na obrazovce **Aby vás aplikace v noci vzbudila** klepněte na **Povolit upozornění** → v dotazu Androidu **Povolit**.
2. Klepněte na **Povolit běh na pozadí** → v dotazu Androidu **Povolit**.

| Krok 4 | Dotaz na upozornění | Dotaz na baterii | Hotovo |
|---|---|---|---|
| ![Aby vás aplikace v noci vzbudila](../obrazky/01-A01-K5-pruvodce-04-upozorneni-baterie.png) | ![Povolit odesílat oznámení](../obrazky/01-A01-K5b-systemovy-dotaz-upozorneni.png) | ![Povolit běh na pozadí](../obrazky/01-A01-K5c-systemovy-dotaz-baterie.png) | ![Povoleno](../obrazky/01-A01-K5d-pruvodce-04-povoleno.png) |

**Uvidíte:** „Upozornění — **Povoleno — upozornění vám přijdou**“ a „Běh na pozadí je povolený ✓“.

**Když ne:**
- Dotaz Androidu se neukázal (dříve jste ho odmítli) ⇒ *Nastavení telefonu → Aplikace → GlucoBite → Oznámení* a *Baterie → Bez omezení*.
- Některé telefony (Xiaomi, Huawei, Samsung…) mají vlastní spořiče — rozbalte **Tipy pro konkrétní telefony**.

### KROK 6 — Upozornění i v režimu Nerušit  (kód kroku: `A01-K6`)

**Proč:** v režimu Nerušit by telefon ztlumil i upozornění na nízkou glykémii.

**Udělejte:**
1. Na obrazovce **Aby vás vzbudilo i přes „Nerušit“** klepněte u řádku **Noční alarm i v režimu „Nerušit“** na **Otevřít nastavení telefonu**.
2. V seznamu **Přístup při nastavení Nerušit** klepněte na **GlucoBite** → zapněte **Povolit režim Nerušit** → **Povolit**.
3. Vraťte se tlačítkem Zpět do aplikace.

| Krok 5 | Seznam aplikací | Potvrzení | Výsledek |
|---|---|---|---|
| ![Aby vás vzbudilo i přes Nerušit](../obrazky/01-A01-K6-pruvodce-05-nerusit.png) | ![Přístup při nastavení Nerušit](../obrazky/01-A01-K6b-system-nerusit-seznam.png) | ![Povolit přístup k režimu Nerušit](../obrazky/01-A01-K6c-system-nerusit-potvrzeni.png) | ![Povoleno](../obrazky/01-A01-K6d-pruvodce-05-nerusit-povoleno.png) |

**Uvidíte:** „**Povoleno** — nízká glykémie vás vzbudí i při zapnutém ‚Nerušit‘“.

**Když ne:** systémová obrazovka vypadá jinak (podle výrobce) ⇒ rozbalte **Co uvidíte v nastavení telefonu**. Přes Nerušit projde **jen nízká glykémie**.

⭐ Po dokončení průvodce si to ověřte: **Menu → Nastavení → Aplikace na pozadí → Vyzkoušet alarm nízké glykémie**
<span class="gb-stitek gb-stitek-verze" title="Tlačítko je v aplikaci od verze 1.45.0.">🆕 od APK 1.45.0</span> — zkušební upozornění
**„ZKOUŠKA — alarm nízké glykémie“** musíte slyšet i v režimu Nerušit. Celý postup: [Zkouška upozornění](/navody/alarmy), krok 6.

### KROK 7 — Cílové rozmezí a prahy trendu  (kód kroku: `A01-K7`)

**Proč:** z cílového rozmezí se počítá čas v cíli (TIR) a nastaví se upozornění na nízkou a vysokou glykémii.

**Udělejte:**
1. **Krok 6:** zvolte jednotku **mmol/L** nebo **mg/dL** a posuvníky nastavte **dolní** a **horní mez** podle svého lékaře
   (**Obnovit doporučené** vrátí výchozí 3,9–10,0 mmol/L). **Další**.
2. **Krok 7:** nastavte **Upozornit při stoupání na** a **Upozornit při klesání na** (výchozí 6,5 a 4,5 mmol/L). **Další**.

| Cílové rozmezí | Prahy trendu |
|---|---|
| ![Cílové rozmezí](../obrazky/01-A01-K7-pruvodce-06-cilove-rozmezi.png) | ![Prahy trendu](../obrazky/01-A01-K7b-pruvodce-07-trendy.png) |

**Uvidíte:** od kroku 7 se dole objeví **Dokončit teď** — zbývající kroky jsou nepovinné.

**Když ne:** nejste si jistí hodnotami ⇒ nechte výchozí a upravte je později (kapitola 08). ⚠️ Upozornění **Alarm nízké glykémie** nevypínejte.

### KROK 8 — Životnost senzoru a záchranné sacharidy  (kód kroku: `A01-K8`)

**Proč:** aplikace ukáže odpočet do výměny senzoru; a při nízké glykémii zapíšete léčbu dvěma klepnutími.

**Udělejte:**
1. **Krok 8:** zkontrolujte **Nasazeno** (datum a čas) a **Životnost (dny)**, klepněte na **Zaznamenat senzor**.
2. **Krok 9:** v části **Návrhy k přidání** klepněte na to, co nosíte u sebe (např. **Kostka cukru**, **Glukózové tablety**),
   zkontrolujte gramy na kus podle obalu a **Uložit**. Vlastní položku přidáte tlačítkem **Přidat vlastní položku**.

| Životnost senzoru | Přidat položku | Moje položky |
|---|---|---|
| ![Životnost senzoru](../obrazky/01-A01-K8-pruvodce-08-zivotnost-senzoru.png) | ![Přidat položku](../obrazky/01-A01-K8c-pridat-polozku.png) | ![Moje položky](../obrazky/01-A01-K8d-pruvodce-09-moje-polozky.png) |

**Uvidíte:** „Uloženo — odpočet běží. končí …“ a v **Moje položky** vaše sacharidy s gramy.

**Když ne:** návrh má „gramáž neuvedena“ ⇒ gramy na kus doplňte sami z obalu, jinak se množství nezapíše přesně.
💡 Sacharidy z léčby hypoglykémie se **nikdy** nezapočítají do návrhu dávky — jen se zaznamenají.

### KROK 9 — Váš profil, ICR a ISF  (kód kroku: `A01-K9`)

**Proč:** bez **ICR** (kolik gramů sacharidů pokryje 1 jednotka) aplikace nenavrhne dávku na jídlo; bez **ISF** nepřipočítá korekci.

**Udělejte:**
1. Nepovinně vyplňte jméno, příjmení (jen pro report pro lékaře), váhu, výšku a **Datum diagnózy DM1**.
2. U **ICR** zvolte **Hodnotu od lékaře mám — zadám ji** a napište číslo (g na 1 j.). Jinak **Teď ji nemám po ruce**.
3. Totéž u **ISF** (mmol/L na 1 j.).

Hodnoty ICR a ISF vám řekne diabetolog — ⛔ neodhadujte je. Špatné číslo znamená špatně navrženou dávku.

| Profil | ICR a ISF |
|---|---|
| ![Váš profil](../obrazky/01-A01-K9-pruvodce-10-profil.png) | ![ICR a ISF](../obrazky/01-A01-K9b-pruvodce-10-icr-isf.png) |

**Uvidíte:** dole „✓ Uloženo“.

**Když ne:** hodnoty neznáte ⇒ nechte **Teď ji nemám po ruce** (⛔ neodhadujte); aplikace pak u jídla řekne, **proč** dávku nenavrhuje. Hodnoty doplníte v **Menu → Pacientský profil** (kapitola 12).

### KROK 10 — Pero, zásoby a kontrola u lékaře  (kód kroku: `A01-K10`)

**Proč:** typ pera určuje, jestli dávky načtete přes NFC; zásoby hlídají, kdy objednat; termín kontroly se připomene.

**Udělejte:**
1. **Krok 11:** vyberte **NovoPen 6**, **NovoPen Echo Plus** nebo **Nemám pero / ruční zadávání**.
2. **Krok 12:** klepněte na **Senzory** / **Inzulín**, zadejte, kolik kusů / náplní máte **navíc** doma, a **Naskladnit**.
3. **Krok 13:** **Vybrat termín** příští kontroly (připomene se 14 a 2 dny předem).

| Pero | Naskladnit | Zásoby | Kontrola |
|---|---|---|---|
| ![Inzulínové pero](../obrazky/01-A01-K10-pruvodce-11-pero.png) | ![Naskladnit senzory](../obrazky/01-A01-K10d-naskladnit-senzory.png) | ![Zásoby](../obrazky/01-A01-K10e-pruvodce-12-zasoby-hotovo.png) | ![Termín kontroly](../obrazky/01-A01-K10g-pruvodce-13-termin.png) |

**Uvidíte:** v zásobách řádky jako „Fiasp | 10“ a „FreeStyle Libre 2 | 4“; u kontroly „14. 1. 2027 — Připomeneme 14 a 2 dny předem“.

**Když ne:** výběr pera **nepřiřazuje inzulin** — konkrétní pero s typem inzulinu založíte v **Menu → Inzulínová pera** (kapitola 05).

### KROK 11 — Hodinky a prsten  (kód kroku: `A01-K11`)

**Proč:** aplikace si zapamatuje, které zdroje používáte (Oura, Garmin, Health Connect).

**Udělejte:** zaškrtněte, co používáte (nebo **Nic z toho**), a **Další**. Samotné připojení uděláte později (kapitoly 10 a 11).

![Máte hodinky nebo prsten?](../obrazky/01-A01-K11b-pruvodce-14-garmin.png)

**Uvidíte:** krok 15 **Shrnutí**.

### KROK 12 — Shrnutí a dokončení  (kód kroku: `A01-K12`)

**Proč:** shrnutí ukáže, co je hotové a co ještě chybí.

**Udělejte:**
1. Projděte **Co je hotové**. U bodů s vykřičníkem můžete klepnout na **Dodělat**.
2. Nepovinně zapněte **Pomoct s laděním aplikace** (technické informace o chybách).
3. **Další** → „Co teď?“ → **Hotovo**.

| Shrnutí | Dole | Co teď? |
|---|---|---|
| ![Shrnutí](../obrazky/01-A01-K12-pruvodce-15-shrnuti.png) | ![Shrnutí — dole](../obrazky/01-A01-K12b-pruvodce-15-shrnuti-dole.png) | ![Co teď](../obrazky/01-A01-K12c-pruvodce-16-co-dal.png) |

**Uvidíte:** např. „FreeStyle Libre 2 — jen zvoleno, připojení zatím nefunguje“ (vykřičník) a zelené body
„Upozornění jsou povolená“, „Běh na pozadí je povolený“, „Kalkulačka dávky: ICR je vyplněné“. Pod **Vaše nastavení**
cílové rozmezí, prahy trendu, pero, ISF, čím léčíte hypoglykémii, zásoby, příští kontrola a hodinky.
Když senzor ještě není připojený, „Co teď?“ to řekne: „Senzor zatím není připojený, glykémie se proto na přehledu neobjeví.“

### KROK 13 — Souhlasy  (kód kroku: `A01-K13`)

**Proč:** o tom, k čemu se vaše data použijí, rozhodujete sami — každý účel zvlášť.

**Udělejte:**
1. Po **Hotovo** se ukáže okno **Soukromí a vaše data**. Klepněte na **Spravovat souhlasy**.
2. Zapněte **Analýza dat pro vaši péči** (bez něj aplikace nepočítá statistiky ani přehledy). Ostatní účely jsou dobrovolné.
3. Ve spodní liště klepněte na **Přehled**.

| Okno | Souhlasy | Zapnuto |
|---|---|---|
| ![Soukromí a vaše data](../obrazky/01-A01-K13-souhlasy-dialog.png) | ![Souhlasy a soukromí dat](../obrazky/01-A01-K13b-souhlasy.png) | ![Analýza dat zapnutá](../obrazky/01-A01-K13c-souhlas-zapnuty.png) |

**Uvidíte:** **Přehled** — bez senzoru zatím „Žádná CGM data — Připojte CGM zdroj v Menu → Senzor“ a tlačítko **Nastavit LibreLinkUp**.
Po připojení senzoru (kapitola 06) aktuální glykémii, trend, graf a aktivní inzulin — jako na snímku nahoře.
💡 Na snímku nahoře chodí hodnoty jen ze serveru, proto je pod číslem žlutý pruh „V telefonu není přihlášený žádný senzor…“.
Když senzor připojíte přímo v telefonu (kapitola 06), hodnoty chodí bez zpoždění.

**Když ne:** souhlasy změníte kdykoli v **Menu → Nastavení → Souhlasy a soukromí dat** (kapitola 13).

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚01 První spuštění a průvodce‘. Zasekl jsem se u **KROKU <číslo> (<kód, např. A01-K4>)**. Aplikace píše tohle: `<opište hlášku>`. Mám telefon <značka a model>, Android <verze>. Pomoz mi krok za krokem, jsem začátečník.“*

⛔ Do AI ani nikam jinam neposílejte svá hesla (GlucoBite, LibreLinkUp, Dexcom) ani kód pozvánky.

## ⚠️ Časté chyby

| Hláška doslova | Co znamená | Co udělat |
|---|---|---|
| „Nepovoleno — žádné upozornění vám nepřijde“ | upozornění nejsou povolená | KROK 5 |
| „Zatím nepovoleno — se zapnutým ‚Nerušit‘ vás telefon v noci neprobudí“ | chybí přístup k Nerušit | KROK 6 |
| „… — jen zvoleno, připojení zatím nefunguje“ | senzor je vybraný, ale nepřihlášený | kapitola 06 |
| „Žádná CGM data“ | zatím nepřišla žádná glykémie | připojte senzor (kapitola 06) nebo zadejte glykémii ručně |

## Kam teď na hlavní cestě

- **Máte hodinky Garmin** → krok 4: [Widget a ciferník na hodinky](/navody/sestaveni-hodinek).
- **Hodinky Garmin nemáte** → rovnou krok 5: [Upozornění a zkouška](/navody/alarmy).

Kapitola 01b a další kapitoly návodu k aplikaci jsou podrobnosti. Podmínkou pro další krok nejsou — vraťte se k nim,
až budete chtít.
