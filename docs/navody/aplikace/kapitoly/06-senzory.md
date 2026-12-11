# 📡 06 · Senzory (Libre, Dexcom, Syai), životnost senzoru a ruční glykémie

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> GlucoBite je **doplněk** — hlavní alarmy zajišťuje aplikace vašeho senzoru, nechte je zapnuté.
> Kód kapitoly: **A06**. Snímky: Zkušebna. ⚠️ Zkušební server nemá internet, proto jsou senzory na snímcích **Nepřipojeno**
> — skutečné přihlášení k LibreLinkUp / Dexcom Share / Syai tu nešlo vyzkoušet. Postup je podle obrazovek aplikace.
> Snímky stavu **připojeno**, Syai a Health Connect jsou ze skutečného telefonu (20. 11. 2026); hodnoty glykémie a graf
> jsou na nich zakryté.

## 🎯 Co budete umět

Připojit senzor, určit, kterému senzoru věřit, když měříte dvěma, zapsat výměnu senzoru a zadat glykémii z glukometru.

## 📋 Které senzory aplikace umí

GlucoBite se k senzoru **nepřipojuje přes Bluetooth sám** — bere hodnoty z aplikace nebo cloudu výrobce. Proto musí
oficiální aplikace senzoru běžet a sdílení v ní musí být zapnuté.

| Senzor | Modely, které aplikace zná jménem | Cesta k hodnotám | Potřebuje internet | Krok |
|---|---|---|---|---|
| **FreeStyle Libre** | Libre 2, Libre 2 Plus, Libre 3, Libre 3 Plus | cloud **LibreLinkUp** (sdílení z aplikace Libre) | ✅ ano | [krok 2](#a06-k2) |
| **Dexcom** | Dexcom ONE, ONE+, G6, G7 | cloud **Dexcom Share** | ✅ ano | [krok 3](#a06-k3) |
| **Syai** | Syai Tag | oficiální aplikace Syai → **Health Connect** v telefonu | ➖ ne | [krok 4](#a06-k4) <span class="gb-stitek gb-stitek-verze" title="Čtení hodnot Syai z Health Connect je v aplikaci od verze 1.46.0.">🆕 od APK 1.46.0</span> |

- Které modely do LibreLinkUp / Dexcom Share skutečně posílají data, určuje **výrobce** (záleží i na zemi a verzi jeho
  aplikace). Seznam výš jsou modely, které GlucoBite zná jménem (např. ve **Životnosti senzoru**).
- Jiné senzory (Medtronic, Eversense, …) aplikace teď **neumí**. Hodnoty z glukometru zapíšete ručně ([krok 7](#a06-k7)).

## ✅ Jak vypadá úspěšné připojení

📍 **Kde je senzor přihlášený:** přihlášení v průvodci platí **v telefonu** (když neběží váš server, telefon dál přijímá
hodnoty a upozornění podle prahů počítá sám – u Libre a Syai, u Dexcomu ověřeno jen automatickými testy; doručení skutečného alarmu při výpadku serveru ověřené není, zvuk ověříte zkušebním alarmem a hlavní alarmy nechte v aplikaci senzoru). U Libre a Dexcomu se údaje zároveň předají **vašemu serveru**, který hodnoty sbírá nonstop jako
zálohu (hodnoty se nezdvojí). Syai běží jen v telefonu: server ho sám nečte, dostane jen hodnoty, které mu telefon pošle. Když je telefon vypnutý
nebo vybitý, nové hodnoty Syai na server nepřijdou. Hodnoty z doby bez internetu zůstanou v telefonu a po připojení se
na server odešlou samy (do té doby nejsou ve zprávě pro lékaře ani na hodinkách; aplikaci neodinstalovávejte). Ověříte v **Menu → Senzor** (obrazovka **Senzory (CGM)**): u vašeho senzoru má stát
**Připojeno**. Když na Přehledu uvidíte pruh „V telefonu není přihlášený žádný senzor…“, telefon bere hodnoty jen ze
serveru se zpožděním. Přihlaste se znovu v **Menu → Senzor**.

| Kde | Libre | Dexcom | Syai |
|---|---|---|---|
| dlaždice v **Menu → Senzor** | **Připojeno · sledování aktivní** | **Připojeno** | **Syai připojeno ✅** (před první hodnotou „Čekám na první hodnotu…“) |
| detail senzoru — **Stav připojení** | Zdroj dat **Libre API** ✅, Status **Aktivní** | Zdroj dat **Dexcom Share** ✅, Status **Sledování aktivní**, Session **Přihlášeno** | „Čtení z Health Connect je povolené ✅“ a „Poslední čtení z Health Connect: …“ |

![Senzory ve skutečném telefonu — Dexcom Připojeno, Syai připojeno ✅](../obrazky/06-A06-K5b-priorita-zdroje.png)

## 👣 Kroky

### KROK 1 — Stránka Senzory  (kód kroku: `A06-K1`)

**Udělejte:** **Menu → Senzor**.

| Senzory a priorita | Životnost senzoru |
|---|---|
| ![Senzory (CGM)](../obrazky/06-A06-K1-senzory.png) | ![Životnost](../obrazky/06-A06-K1b-senzory-dole.png) |

**Uvidíte:** dlaždice **FreeStyle Libre / Dexcom / Syai** se stavem (**Nepřipojeno** / připojeno), **Priorita zdroje** a **Životnost senzoru**.

### KROK 2 — Libre přes LibreLinkUp  (kód kroku: `A06-K2`)

**Proč:** GlucoBite čte glykémie Libre z cloudu LibreLinkUp (potřebuje internet).

**Udělejte:**
1. V aplikaci výrobce (FreeStyle Libre) pozvěte ke sdílení **jiný e-mail** a v aplikaci **LibreLinkUp** pozvánku přijměte.
2. V GlucoBite klepněte na **FreeStyle Libre**, posuňte dolů k **LibreLinkUp přihlášení**, zadejte e-mail a heslo **LibreLinkUp** → **Přihlásit**.
3. Sleduje-li účet víc lidí, vyberte **správného člověka**.

| Stav Libre | Přihlášení LibreLinkUp |
|---|---|
| ![FreeStyle Libre](../obrazky/06-A06-K2-libre.png) | ![LibreLinkUp přihlášení](../obrazky/06-A06-K2b-libre-prihlaseni.png) |

**Uvidíte:** „Stav připojení“ se změní z **Nepřipojen / Zastaveno** na připojeno; do pár minut první hodnota. **Obnovit data** stáhne hned.

**Když ne:** „Jeden účet LibreLinkUp = jeden člověk“ — cizí glykémie by šla do vašich dat, vždy zkontrolujte, koho sledujete.

### KROK 3 — Dexcom přes Dexcom Share  (kód kroku: `A06-K3`)

**Udělejte:** **Dexcom → Připojit Dexcom**. Přihlaste se údaji z aplikace Dexcom (vaší, ne Follow), zkontrolujte **Region** → **Připojit**.

![Dexcom](../obrazky/06-A06-K3-dexcom.png)

**Když ne:** v aplikaci Dexcom zapněte **Share** a mějte aspoň jednoho sledujícího. Účet založený e-mailem / telefonem: přihlaste se
přes Account ID z `uam2.dexcom.com` (Evropa). Přes Share nejsou dostupné sériové číslo ani expirace senzoru.

### KROK 4 — Syai (přes Health Connect v tomto telefonu)  (kód kroku: `A06-K4`)

<span class="gb-stitek gb-stitek-verze" title="Čtení hodnot Syai z Health Connect je v aplikaci od verze 1.46.0.">🆕 od APK 1.46.0</span>

**Proč přes Health Connect:** aplikace Syai zatím posílá hodnoty přímo jen jedné vybrané aplikaci (ne GlucoBite), ale průběžně je zapisuje do
**Health Connect**. GlucoBite si je odtud přečte. Je to **dočasné řešení**, dokud Syai nepřidá přímé sdílení s dalšími
aplikacemi (výrobce jsme o to požádali). ⚠️ Starý postup „sdílení s jinou aplikací v telefonu“ s GlucoBite nefunguje.

**Udělejte:**
1. **V aplikaci Syai:** **Profil → Ekosystém Syai Health → Health Connect** → připojte a **povolte zápis glukózy**
   ([příprava senzoru, krok 6](/navody/priprava-senzoru)).

   | Aplikace Syai: Profil | Ekosystém Syai Health: Health Connect zapnuté |
   |---|---|
   | ![Aplikace Syai — Profil, Ekosystém Syai Health](../obrazky/06-A06-K4e-syai-aplikace-profil.png) | ![Aplikace Syai — Health Connect zapnuté](../obrazky/06-A06-K4f-syai-aplikace-health-connect.png) |

2. **V GlucoBite:** **Menu → Senzor → Syai** → zaškrtněte **Používám senzory Syai…** → **Zapnout Syai** a potvrďte.
3. Na kartě Syai klepněte na **Povolit čtení z Health Connect**. V okně Androidu povolte **obě** položky:
   **Glukóza v krvi** a **čtení na pozadí**.
4. 💡 Povolte výjimku z optimalizace baterie pro **obě** aplikace (Syai i GlucoBite).

| Karta Syai: Vypnuto | Health Connect: povolit čtení |
|---|---|
| ![Karta Syai ve stavu Vypnuto s návodem](../obrazky/06-A06-K4-syai.png) | ![Povolit čtení z Health Connect a Zapnout Syai](../obrazky/06-A06-K4b-syai-health-connect.png) |

| Health Connect: Glukóza v krvi povolená | Karta Syai: připojeno |
|---|---|
| ![Health Connect — Přístup aplikace GlucoBite, Glukóza v krvi](../obrazky/06-A06-K4c-health-connect-opravneni.png) | ![Syai připojeno ✅, Čtení z Health Connect je povolené ✅](../obrazky/06-A06-K4d-syai-pripojeno.png) |

Čtení na pozadí je v okně Health Connect pod **Další přístup** (na snímku níž, mimo obrazovku).

**Uvidíte:** na kartě **Čtení z Health Connect je povolené ✅** a stav **Syai připojeno ✅**. Do zhruba 5 minut přibude
**Poslední hodnota … (čas měření)** a na Přehledu hodnota ze Syai.

**Jak to funguje:**
- GlucoBite čte z Health Connect **jen hodnoty zapsané aplikací Syai**, a to s časem, kdy byly změřené. Jiné záznamy
  v Health Connect si nebere.
- Hodnoty chodí i se **zamčeným telefonem**, zhruba každých 5 minut. Oproti aplikaci Syai bývají opožděné obvykle o 1–5 minut.

**Když ne:**

| Na kartě Syai vidíte | Co udělat |
|---|---|
| **Vypnuto** | Syai není zapnuté v GlucoBite — samotné povolení Health Connect nestačí. Udělejte bod 2 (**Zapnout Syai**). |
| **Čekám na první hodnotu…** | Počkejte až 5 minut. Zkontrolujte bod 1 v aplikaci Syai (Health Connect připojené, zápis glukózy povolený). |
| **Chybí oprávnění ke čtení na pozadí** | Klepněte znovu na **Povolit čtení z Health Connect** a povolte i **čtení na pozadí**. Bez něj přijdou hodnoty jen s otevřenou aplikací. |
| Na Přehledu je jiný senzor | Měříte dvěma senzory — zkontrolujte **Prioritu zdroje** (krok 5). |

Další hlášky na kartě Syai (doslova):
- „Chybí oprávnění ke čtení glukózy z Health Connect — bez něj hodnoty Syai nepřijdou.“ ⇒ klepněte na **Povolit čtení z Health Connect**.
- „Chybí oprávnění ke čtení na pozadí — hodnoty přijdou jen s otevřenou aplikací a se zavřenou aplikací z nich alarmy
  nepoběží.“ ⇒ se zavřenou aplikací vás GlucoBite na glykémii ze Syai neupozorní. Klepněte znovu na **Povolit čtení
  z Health Connect** a povolte i čtení na pozadí.
- „Health Connect v tomto telefonu není k dispozici — hodnoty Syai nepřijdou.“ ⇒ bez Health Connect Syai v GlucoBite nefunguje.
- „Syai neposílá data (déle než 15 minut)“ ⇒ zkontrolujte, že aplikace Syai měří a že v ní je zápis do Health Connect zapnutý.

### KROK 5 — Priorita zdroje  (kód kroku: `A06-K5`)

**Proč:** když měříte dvěma senzory naráz, aplikace musí vědět, kterému číslu věřit.

**Udělejte:** **Menu → Senzor → Priorita zdroje** — zvolte **Nejaktuálnější hodnota** (výchozí) nebo
**Přednost má Libre / Dexcom / Syai**.

**Uvidíte:** když začnou chodit hodnoty ze dvou senzorů, aplikace se zeptá „Vidím dva senzory (…) — který je pro vás hlavní?
Podle něj se budou řídit alarmy, dávky i graf.“ a připojí „Dokud nevyberete, alarmy GlucoBite hlídají všechny senzory.“
Na Přehledu pak uvidíte oba senzory a nápis **Obě čidla aktivní** (třeba Dexcom + Syai) — dvě menší hodnoty, každá se
jménem senzoru a stářím. Upozornění GlucoBite a návrh dávky se řídí **prioritním** senzorem. Když prioritní senzor
**15 minut neměří**, aplikace přepne na druhý a řekne to.

| Menu → Senzor: Priorita zdroje | Přehled: Obě čidla aktivní |
|---|---|
| ![Priorita zdroje — Přednost má Dexcom](../obrazky/06-A06-K5b-priorita-zdroje.png) | ![Přehled — Obě čidla aktivní (hodnoty a graf zakryté)](../obrazky/06-A06-K5c-obe-cidla.png) |

### KROK 6 — Výměna senzoru  (kód kroku: `A06-K6`)

**Udělejte:** v **Životnost senzoru** po nasazení nového senzoru klepněte na **Vyměněn teď** (nebo **Upravit** datum a délku).
Druhý souběžný senzor: **Přidat další senzor**.

**Uvidíte:** nový odpočet „Senzoru zbývá 14 dní“ na této stránce i na Přehledu.

### KROK 7 — Ruční glykémie z glukometru  (kód kroku: `A06-K7`)

**Udělejte:** **+ → Glykémie**. Posuvníkem nebo rychlými tlačítky (3.9 / 5.0 / 5.5 / 7.0 / 8.0 / 10.0) nastavte hodnotu, zkontrolujte čas → **Uložit**.

![Zadat glykémii ručně](../obrazky/06-A06-K7-rucni-glykemie.png)

**Uvidíte:** hodnotu v Deníku; kalkulačka se vás při rozdílu mezi glukometrem a senzorem zeptá, kterou hodnotu použít.

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚06 Senzory‘. Mám senzor <Libre 2 Plus / Dexcom G7 / Syai…>. U **KROKU <číslo> (A06-K…)** aplikace píše: `<hláška>`. Pomoz mi nastavit sdílení v aplikaci výrobce.“*

⛔ Hesla do AI neposílejte.
