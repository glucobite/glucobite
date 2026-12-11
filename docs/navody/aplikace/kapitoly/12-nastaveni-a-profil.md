# ⚙️ 12 · Menu, Nastavení, Pacientský profil, zásoby, karta pacienta

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A12**. Snímky: Zkušebna, vymyšlená pacientka, přefoceno 12.–13. 11. 2026 (Menu dole a Nastavení — Aplikace na pozadí znovu 19. 11. 2026 nad `1.48.0+64-dev`). Verze `…-dev` = zkušební sestavení.

## 🎯 Co budete umět

Vyznat se v Menu, změnit vzhled, jednotky a chování aplikace, upravit osobní parametry (cíle, ICR, ISF, korekční cíl),
vést zásoby inzulinu a senzorů, zapsat laboratorní hodnoty, upravit seznam prostředků na léčbu hypoglykémie,
nahlásit problém s aplikací a najít ID aplikace a otisk podpisu.

## 👣 Kroky

### KROK 1 — Menu  (kód kroku: `A12-K1`)

**Udělejte:** spodní lišta **Menu**. Nahoře karta účtu, pak **Zdraví** (Pacientský profil, Senzor, Inzulínová pera, Zásoby,
Čím léčím hypoglykémii, Karta pacienta, Zdraví & wearables), **Záznamy & data** (Katalog jídel, Upozornění, Historie upozornění,
Export pro lékaře, Darovat data pro výzkum), **Aplikace** (Nastavení, Odhlásit se) a dole verze.

| Horní část | Dolní část |
|---|---|
| ![Menu](../obrazky/12-A12-K1-menu.png) | ![Menu — dole](../obrazky/12-A12-K1b-menu-dole.png) |

💡 Nahoře je vaše jméno z **Účet a identita** (např. „Jan Novák“). Řádky na konci seznamu uvidíte po posunutí Menu nahoru.

### KROK 2 — Nastavení  (kód kroku: `A12-K2`)

**Udělejte:** ozubené kolo vpravo nahoře v Menu (nebo řádek **Nastavení**). Změny platí hned.

| Profil, glykémie, pera | Na pozadí, zkouška upozornění | Soukromí, ChatGPT | O aplikaci, Podpora |
|---|---|---|---|
| ![Nastavení 1](../obrazky/12-A12-K2-nastaveni.png) | ![Nastavení 2 — Aplikace na pozadí, Vyzkoušet alarm nízké glykémie](../obrazky/12-A12-K2b-nastaveni.png) | ![Nastavení 3](../obrazky/12-A12-K2c-nastaveni.png) | ![Nastavení 4 — Podpora, Nahlásit problém](../obrazky/12-A12-K2d-nastaveni.png) |

| Část | Co tu nastavíte |
|---|---|
| **Profil** | Jazyk (Čeština / Slovenčina / English), Vzhled (barva zvýraznění), Tmavý / světlý režim, Upravit přehled |
| **Glykémie** | Jednotky mmol/L / mg/dL, Vyhlazovat CGM křivku |
| **Inzulín a pera** | Zobrazovat prostřik pera, rozpis výpočtu dávky automaticky, Aktivní inzulin (pokročilé) |
| **Aplikace na pozadí** | Monitorování na pozadí (✅ Běží, poslední měření, cykly), **Hypo alarm přebije režim Nerušit**, **Vyzkoušet upozornění**, **Vyzkoušet alarm nízké glykémie** <span class="gb-stitek gb-stitek-verze" title="Tlačítko Vyzkoušet alarm nízké glykémie je v aplikaci od verze 1.45.0.">🆕 od APK 1.45.0</span> (zkušební upozornění stejným kanálem a zvukem jako skutečné, i přes Nerušit; nezapíše se jako skutečné upozornění — [zkouška upozornění](/navody/alarmy)) |
| **Soukromí** | Biometrické přihlášení, Souhlasy a soukromí dat, Darovat data pro výzkum, Moje data a účet (kapitola 13) |
| **ChatGPT** | přihlášení pro asistenta katalogu jídel (kapitola 07) |
| **O aplikaci** | verze, **ID aplikace a otisk podpisu** <span class="gb-stitek gb-stitek-verze" title="Řádek ID aplikace a otisk podpisu je v aplikaci od verze 1.45.0.">🆕 od APK 1.45.0</span> ([KROK 9](#a12-k9)), kontakt na provozovatele, zdroje nutričních dat, metoda výpočtu bolusu, zásady ochrany údajů, výchozí rozsah grafu |
| **Podpora** | Diagnostika / Export logů, **Nahlásit problém** <span class="gb-stitek gb-stitek-verze" title="Nahlásit problém je v aplikaci od verze 1.45.0.">🆕 od APK 1.45.0</span> ([KROK 8](#a12-k8)), **Spustit průvodce nastavením**, adresa serveru, Importovat neodeslané záznamy, Odhlásit se |

Nahlášení problému popisuje **KROK 8**, ID aplikace a otisk podpisu **KROK 9** (oba níž na této stránce).

**Když ne:** upozornění nechodí ⇒ v **Aplikace na pozadí** zkontrolujte „✅ Běží“ a „Optimalizace baterie vypnuta“ a klepněte na **Vyzkoušet upozornění** a **Vyzkoušet alarm nízké glykémie**.

### KROK 3 — Pacientský profil  (kód kroku: `A12-K3`)

**Udělejte:** **Menu → Pacientský profil**. Posouvejte dolů, na konci **Uložit profil**.

| Fyzické údaje, diagnóza | HbA1c, cílové rozmezí, korekční cíl | ISF, ICR, stravovací okno, limity |
|---|---|---|
| ![Profil 1](../obrazky/12-A12-K3-pacientsky-profil.png) | ![Profil 2](../obrazky/12-A12-K3b-profil.png) | ![Profil 3](../obrazky/12-A12-K3c-profil.png) |

**Uvidíte:** váhu, výšku, datum narození, nepovinné pohlaví a těhotenství (jen pro darování dat), datum diagnózy, termín kontroly,
HbA1c, **cílové rozmezí** (posuvníky, **Reset ADA** = 3,9–10,0), **korekční cíl** (na tuto hodnotu se počítá každá korekce),
**ISF** a **ICR** (od lékaře; prázdné = automatický odhad), stravovací okno, **Max. sacharidy na jídlo** (ochrana proti překlepu).

⚠️ ICR, ISF, cíle a korekční cíl si nastavte podle doporučení svého lékaře.

### KROK 4 — Zásoby  (kód kroku: `A12-K4`)

**Udělejte:** **Menu → Zásoby**. U položky **Doplněno** (přibyly kusy), **−1 · Vyměněno** (spotřebovaný kus), **Upravit zásobu**, **Smazat**;
dole **Přidat zásobu**.

![Zásoby](../obrazky/12-A12-K4-zasoby.png)

**Uvidíte:** u inzulinu, na kolik dní zásoba vydrží a průměrnou spotřebu, u senzorů „Zbývá: 4 senzory · vydrží ~56 dní“. Když dochází, ukáže se karta na Přehledu.

### KROK 5 — Karta pacienta  (kód kroku: `A12-K5`)

**Udělejte:** **Menu → Karta pacienta**. Záložka **Hodnoty** (**Přidat hodnotu** — laboratorní výsledky) a **Dokumenty** (zprávy od lékaře).

![Karta pacienta](../obrazky/12-A12-K5-karta-pacienta.png)

**Když ne:** nahrát dokument nejde ⇒ zapněte souhlas **Zpracování výsledků a dokumentů** (kapitola 13).

### KROK 6 — Čím léčím hypoglykémii  (kód kroku: `A12-K6`)

**Udělejte:** **Menu → Čím léčím hypoglykémii**. Upravte **Moje položky** (gramy na kus, druh cukru), přidejte z **Návrhů** nebo **Přidat vlastní položku**.

![Čím léčím hypoglykémii](../obrazky/12-A12-K6-cim-lecim-hypo.png)

**Uvidíte:** stejné položky nabídne i rychlý zápis **+ → Léčba hypo** (kapitola 04).

### KROK 7 — Změna časového pásma  (kód kroku: `A12-K7`)

**Proč:** aplikace počítá den, noc a úseky dne podle místního času telefonu.

**Uvidíte:** když telefon změní časové pásmo (cesta, ruční změna), po návratu do aplikace okno **Změnilo se časové pásmo** —
nové a dřívější pásmo a posun hodin. Přečtěte ho a klepněte na **Rozumím**.

![Změnilo se časové pásmo](../obrazky/12-A12-K7-zmena-pasma.png)

**Když ne:** po přeletu přes časová pásma nemusí sedět ICR, ISF ani další poměry — poraďte se se svým lékařem.

### KROK 8 — Nahlásit problém  (kód kroku: `A12-K8`)

**Proč:** když se aplikace chová divně, pošlete autorovi technické informace o chybě — bez vašich zdravotních údajů.

**Udělejte:**
1. **Menu → Nastavení**, v části **Podpora** klepněte na **Nahlásit problém**.
2. V **Náhledu celého obsahu** si balíček celý prohlédněte (posouvá se).
3. Když v něm nejsou osobní ani zdravotní údaje, zaškrtněte **Náhled je zkontrolovaný a nejsou v něm osobní ani zdravotní údaje**.
   Teprve pak se tlačítka odeslání zpřístupní.
4. Klepněte na **Odeslat e-mailem na lukas@glucobite.app** (otevře se vaše poštovní aplikace s připravenou zprávou) nebo na
   **Sdílet jinou aplikací**. Do e-mailu popište, co se stalo a kdy — bez glykémií, dávek a jmen. Zprávu odešlete vy.

| Náhled balíčku | Po zaškrtnutí |
|---|---|
| ![Nahlásit problém — náhled celého obsahu](../obrazky/12-A12-K8-nahlasit-problem.png) | ![Nahlásit problém — Odeslat e-mailem / Sdílet jinou aplikací](../obrazky/12-A12-K8b-nahlasit-problem-odeslat.png) |

**Uvidíte:** balíček obsahuje jen verzi aplikace, model telefonu, verzi Androidu a chybové řádky, ze kterých se aplikace pokusí odstranit známé citlivé údaje (glykémie, dávky, jména, e-maily, adresu
serveru, přístupové klíče). Filtr ale nezachytí všechno: osobní či zdravotní údaj ve volném textu v balíčku zůstat může
(známý problém V17) – **před odesláním si celý náhled prohlédněte.** **Nic se neodešle samo.**

**Když ne:**
- Anonymizace nemusí být dokonalá — proto náhled. Vidíte-li v něm cokoli osobního, balíček neposílejte.
- „Poštovní aplikace se neotevřela.“ ⇒ použijte **Sdílet jinou aplikací** a zprávu pošlete na lukas@glucobite.app.

### KROK 9 — O aplikaci: ID aplikace a otisk podpisu  (kód kroku: `A12-K9`)

**Proč:** ID aplikace a otisk podpisu potřebuje váš server — aby odkaz pro obnovu hesla z e-mailu otevřel přímo
aplikaci ([Zapomenuté heslo](/navody/zapomenute-heslo)).

**Udělejte:** **Menu → Nastavení**, posuňte se k části **O aplikaci**. Klepnutím na **ID aplikace a otisk podpisu** oba údaje
zkopírujete (aplikace potvrdí „ID aplikace a otisk zkopírovány“).

![Nastavení › O aplikaci: verze a řádek „ID aplikace a otisk podpisu“](../obrazky/12-A12-K9-o-aplikaci-id.png)

**Uvidíte:** řádek **ID aplikace: …** a **Otisk podpisu (SHA-256): …**.
💡 Snímek je ze **zkušebního** sestavení. U vlastního sestavení má ID obvykle tvar `app.glucobite.k…` — odvodí se z vašeho
podpisového klíče, takže každý, kdo si aplikaci sestaví, má vlastní ID a vlastní otisk.
Aplikace ho ukáže až po přihlášení k serveru; před tím ho spočítáte z klíče (`keytool -list -v`).

**Když ne:** místo hodnoty vidíte „nevíme (aplikace ho nezjistila)“ ⇒ údaj zjistěte podle [návodu k sestavení aplikace](/navody/sestaveni-apk).

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚12 Nastavení‘. Hledám <co>, u **KROKU <číslo> (A12-K…)** vidím: `<text>`. Kde to najdu?“*
