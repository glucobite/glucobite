# 👤 13 · Účet, souhlasy, export dat, odhlášení a smazání

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A13**. Snímky: Zkušebna, zkušební APK `1.46.0` (krok 1 přefocen 12. 11. 2026), vymyšlený účet. Smazání účtu se na snímcích **jen otevřelo a zrušilo**.

## 🎯 Co budete umět

Upravit jméno a heslo, rozhodnout o souhlasech, stáhnout kopii svých dat, odhlásit se, dočasně deaktivovat nebo smazat účet a dobrovolně darovat data pro výzkum (a darování odvolat).

## 👣 Kroky

### KROK 1 — Účet a identita  (kód kroku: `A13-K1`)

**Udělejte:** **Menu →** karta účtu nahoře. Jméno, příjmení, adresa → **Uložit účet**. **Heslo** → změna hesla (současné + nové 2×).

![Účet a identita](../obrazky/13-A13-K1-ucet.png)

**Uvidíte:** „Účet uložen“. E-mail se tu měnit nedá. Část **Domácnost** — viz kapitola 14.

### KROK 2 — Souhlasy  (kód kroku: `A13-K2`)

**Udělejte:** **Menu → Nastavení → Souhlasy a soukromí dat**. Každý účel zapínáte zvlášť; pod každým je „co to znamená, když je vypnuto“.

| Účel | Bez něj |
|---|---|
| **Analýza dat pro vaši péči** | aplikace nepočítá statistiky ani přehledy |
| Trénink modelu (pseudonymizovaně) | nic vám nechybí |
| **Zpracování výsledků a dokumentů** | nejde nahrát laboratorní výsledky a dokumenty (karta pacienta) |
| **Propojení s dalšími službami** | nepřipojí se Libre / Dexcom / Oura… |
| Hlášení chyb a pádů | nepošlete hlášení o pádu aplikace |

![Souhlasy](../obrazky/01-A01-K13c-souhlas-zapnuty.png)

### KROK 3 — Stáhnout kopii dat  (kód kroku: `A13-K3`)

**Udělejte:** **Menu → Nastavení → Moje data a účet → Stáhnout všechna moje data (ZIP)** (i fotky a dokumenty) nebo **Stáhnout jako JSON (bez fotek)**.
Nechte aplikaci otevřenou; pak v nabídce sdílení soubor uložte (Disk, e-mail sobě…).

| Moje data a účet | Uložení souboru |
|---|---|
| ![Moje data a účet](../obrazky/13-A13-K3-moje-data-a-ucet.png) | ![Sdílení souboru](../obrazky/13-A13-K3b-export-dat.png) |

**Uvidíte:** soubor `glucobite_data_…json` (nebo `.zip`). Ověřte, že ho jde otevřít — dočasný soubor v telefonu není záloha.

### KROK 4 — Odhlásit se  (kód kroku: `A13-K4`)

**Udělejte:** **Menu → Odhlásit se** a přečtěte, co se stane.

![Opravdu se odhlásit?](../obrazky/13-A13-K4-odhlasit-dialog.png)

⚠️ **Po odhlášení přestanou chodit upozornění** na nízkou i vysokou glykémii — aplikace to v okně píše slovy „Přestanou chodit alarmy na nízkou a vysokou glykémii.“ Přihlásíte-li se pak **jiným** účtem, data předchozího se z telefonu smažou.

### KROK 5 — Deaktivace a smazání účtu  (kód kroku: `A13-K5`)

**Udělejte:** **Moje data a účet → Dočasně deaktivovat účet** (vratné) nebo **Nevratně smazat účet a všechna data**.
Aplikace nejdřív ukáže, co nenávratně ztratíte, a nabídne stažení dat. Pokračujete **Rozumím, pokračovat**, nebo **Zrušit**.

![Co se smazáním nenávratně ztratí](../obrazky/13-A13-K5-smazat-ucet-dialog.png)

⚠️ Smazání **nejde vrátit** — ani ze zálohy. Nejdřív si stáhněte data (KROK 3).

### KROK 6 — Darování dat pro výzkum  (kód kroku: `A13-K6`)

> <span class="gb-stitek gb-stitek-verze" title="Funkce je v aplikaci od verze 1.46.1 (vydaná 16. 11. 2026).">🆕 od verze 1.46.1</span>
> darování má vlastní řádek přímo v **Menu** (dřív jen v Nastavení), obrazovky darování jsou bez plovoucího „+“ dole
> (tlačítka průvodce nic nezakrývá) a na Přehledu se může ukázat karta **„Chcete pomoci výzkumu diabetu?“**
> (kapitola 02, krok 2).

**Proč:** svá data můžete **dobrovolně** darovat výzkumu, který vede autor projektu GlucoBite. Slouží k výzkumu cukrovky
a k vývoji a tréninku modelů GlucoBite. Ty v aplikaci nejsou a darováním je nezískáte; bez dat od více lidí
ale nevzniknou ([Je GlucoBite pro mě?](/je-to-pro-me), část „AI modely: kde jsme“). Data jsou pseudonymizovaná, ne anonymní: průběh glykémie je jedinečný a s dalšími informacemi
vás lze poznat. Když je nedarujete, o nic
nepřijdete — výpočet dávky ani upozornění na nízkou a vysokou glykémii se tím nemění. Darovat jde jen tehdy, když to
**správce vašeho serveru zapnul**; jinak aplikace napíše proč („Darování dat na tomto serveru není zapnuté…“).
Správce to
nastaví podle návodu [Nastavení serveru pro správce](/navody/server/nastaveni-serveru-spravce), část 2.

**Udělejte:** **Menu → Darovat data pro výzkum** (v části **Záznamy & data**; odkaz zůstává i v **Nastavení → Soukromí**).

| Řádek v Menu | Stav darování |
|---|---|
| ![Darovat data pro výzkum v Menu](../obrazky/13-A13-K6-darovat-data.png) | ![Stav darování a tlačítko Zapnout darování](../obrazky/13-A13-K6b-stav-darovani.png) |

**Uvidíte:** stav darování (zapnuté / vypnuté a proč), připravené balíčky a tlačítko **Zapnout darování**. Ikona 📄
vpravo nahoře otevře **Dokumenty k darování** — souhlas, informace o zpracování údajů, odvolání a vaše práva; klepnutím
se každý rozbalí.

![Dokumenty k darování](../obrazky/13-A13-K6c-dokumenty.png)

**Udělejte:** klepněte na **Zapnout darování** a projděte 7 kroků průvodce (dole **Pokračovat** a **Zpět**):

1. **Proč a komu** — k čemu data slouží a **otisk klíče příjemce**. Porovnejte ho s otiskem zveřejněným na webu GlucoBite.
2. **Co darovat** — základ (glykémie, inzulin, jídla, záchranné sacharidy, nastavení léčby, výměny senzoru) je povinný;
   ostatní kategorie jsou **vypnuté**, dokud je sami nezapnete.

| Krok 1 — Proč a komu | Krok 2 — Co darovat |
|---|---|
| ![Krok 1 z 7 — Proč a komu, otisk klíče příjemce](../obrazky/13-A13-K6d-pruvodce-ucel.png) | ![Krok 2 z 7 — Co darovat](../obrazky/13-A13-K6e-pruvodce-kategorie.png) |

*Otisk klíče příjemce na snímku je ze zkušebního prostředí. Platný otisk porovnávejte s tím, který je zveřejněný na webu.*

3. **Jak často** — balíček vzniká **1× denně** a obsahuje jen nová data.
4. **Náhled** — kolik záznamů by balíček měl a co se z něj **odstraní** (jméno, e-mail, poznámky, fotky, sériová čísla…).

| Krok 3 — Jak často | Krok 4 — Náhled |
|---|---|
| ![Krok 3 z 7 — Jak často](../obrazky/13-A13-K6f-pruvodce-jak-casto.png) | ![Krok 4 z 7 — Náhled balíčku](../obrazky/13-A13-K6g-pruvodce-nahled.png) |

5. **Souhlas** — přečtěte text souhlasu (celé znění je i v **Dokumentech k darování**), zaškrtněte **Souhlasím s textem
   výše** a **Je mi 18 let nebo víc a daruji jen svá vlastní data** a klepněte na **Souhlasím a zapnout darování**. Bez
   obou zaškrtnutí darování zapnout nejde.
6. **Odvolací kód** — aplikace ho ukáže **jen jednou**. Uloží ho do zabezpečeného úložiště telefonu; pro jistotu ho
   **Kopírovat** nebo **Sdílet** a uložte i jinam. Podle kódu příjemce pozná, že darování odvoláváte právě vy.
7. **Hotovo** — darování běží. **Vytvořit balíček hned** připraví první balíček hned teď.

| Krok 5 — Souhlas | Krok 6 — Odvolací kód | Krok 7 — Hotovo |
|---|---|---|
| ![Krok 5 z 7 — Souhlas a dvě zaškrtnutí](../obrazky/13-A13-K6h-pruvodce-souhlas.png) | ![Krok 6 z 7 — Odvolací kód (vymyšlený)](../obrazky/13-A13-K6i-odvolaci-kod.png) | ![Krok 7 z 7 — Hotovo](../obrazky/13-A13-K6j-hotovo.png) |

*Odvolací kód na snímku je vymyšlený.*

**Uvidíte:** na stránce darování **„Darování je zapnuté“** a v části **Připravené balíčky** nejdřív **„Připravuje se“**,
po chvíli **„Připraven ke sdílení“**. Když má server nastavenou **přijímací schránku**, balíček se odešle sám 1× denně;
jinak ho můžete **Stáhnout a sdílet** ručně.

<span class="gb-stitek gb-stitek-verze" title="Funkce je v aplikaci od verze 1.46.1 (vydaná 16. 11. 2026).">🆕 od verze 1.46.1</span>
- Období balíčku je napsané jako data s poznámkou **„Období (časově posunuté kvůli soukromí): … – …“** — kalendářní data
  se záměrně posouvají, nejsou to skutečné dny.
- Odeslaný balíček má stav **„Odesláno do schránky“** a text „Balíček je ve schránce výzkumu. Z vašeho serveru se po
  odeslání smazal, proto ho už nejde zobrazit ani stáhnout.“ — tlačítka **Náhled**, **Stáhnout a sdílet** a **Smazat** u něj
  proto už nejsou.

| Balíček se připravuje | Balíček připraven |
|---|---|
| ![Připravené balíčky — Připravuje se](../obrazky/13-A13-K6k-balicek-se-pripravuje.png) | ![Připravené balíčky — Připraven ke sdílení](../obrazky/13-A13-K6l-balicek-pripraven.png) |

**Odvolání:** dole **Odvolat darování** → **Odvolat**. Souhlas se zruší, čekající balíčky na vašem serveru se smažou
a aplikace připraví **odvolací zprávu** pro příjemce (odešle ji do schránky, nebo ji **sdílíte** jako soubor). Data už
použitá v hotovém modelu z něj zpětně odstranit nejde.

| Odvolat darování? | Odvoláno |
|---|---|
| ![Dialog Odvolat darování?](../obrazky/13-A13-K6m-odvolat-dialog.png) | ![Darování odvoláno](../obrazky/13-A13-K6n-odvolano.png) |

**Když ne:**
- „Darování dat na tomto serveru není zapnuté…“ ⇒ správce vašeho serveru darování nezapnul. Bez toho darovat nejde
  (správce: [Nastavení serveru pro správce](/navody/server/nastaveni-serveru-spravce), část 2).
- Odvolací kód jste ztratili ⇒ váš server ho zná taky a při odvolání ho vloží sám. Ztratíte-li server, zůstane jen kopie
  v telefonu a ta, kterou jste si uložili jinam.
- ⚠️ Odvolací kód ani stažený balíček nikomu neposílejte (kromě příjemce darovaných dat).

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚13 Účet a data‘. U **KROKU <číslo> (A13-K…)** aplikace píše: `<hláška>`. Co se s mými daty stane?“*
⛔ Heslo ani stažený soubor s daty do AI nevkládejte.
