# 🍽️ 07 · Jídlo, katalog jídel, databáze potravin a AI

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A07**. Snímky: Zkušebna, vymyšlený katalog 24 jídel (názvy jsou ve zkušebních datech bez diakritiky).
> ⚠️ Zkušební server nemá internet ⇒ hledání v Open Food Facts a asistent ChatGPT tu ukazují jen stav „nedostupné / nepřihlášeno“.
> Snímky jsou z verze aplikace **1.41.0**; aktuální verze je **1.52.0** (Sestava 1.0.0, 8. 12. 2026), takže některé obrazovky u vás mohou vypadat trochu jinak.

## 🎯 Co budete umět

Spravovat vlastní **katalog jídel** (předlohy s porcí a sacharidy), zapsat jídlo **bez katalogu**, najít potravinu v **databázi**
nebo podle **čárového kódu** a použít **asistenta ChatGPT** k odhadu makroživin.

## 👣 Kroky

### KROK 1 — Katalog jídel  (kód kroku: `A07-K1`)

**Proč:** opakovaná jídla zapíšete jedním klepnutím a aplikace se z nich učí (úspěšnost dávek).

**Udělejte:** **Menu → Katalog jídel** (posuňte Menu dolů — řádek je pod tlačítkem **+**). Filtry **Vše / Snídaně / Oběd / Večeře / Svačina**,
nahoře hledání a **🤖 Zeptat se ChatGPT**.

![Katalog jídel](../obrazky/07-A07-K1-katalog.png)

**Uvidíte:** u jídla porci, sacharidy, kalorie a štítek historie (např. „Nové jídlo (8×) Úsp: 0 % (z 8 vyhodnocených)“).

### KROK 2 — Upravit předlohu  (kód kroku: `A07-K2`)

**Udělejte:** klepněte na jídlo. Upravte název, **výchozí porci** a jednotku, **sacharidy na porci**, nepovinně kalorie, bílkoviny, tuky,
vlákninu, kategorie (Snídaně…), **Oblíbené**, foto.

![Detail předlohy](../obrazky/07-A07-K2-detail-predlohy.png)

**Když ne:** změna předlohy **neopraví** už zapsaná jídla — ta opravte v Deníku (kapitola 04). Prázdné pole = neznámá hodnota, ne nula.

### KROK 3 — Jídlo bez katalogu  (kód kroku: `A07-K3`)

**Proč:** jídlo, které v katalogu nemáte, zapíšete „jako na papíře“.

**Udělejte:** **+ → Jídlo bez katalogu**. Název, **sacharidy (g)**, porce, čas, poznámka. Zaškrtnutím **Uložit do katalogu na příště**
vznikne předloha. **Uložit a spočítat dávku** otevře návrh (kapitola 03).

![Jídlo bez katalogu](../obrazky/07-A07-K3-bez-katalogu.png)

### KROK 4 — Databáze potravin a čárový kód  (kód kroku: `A07-K4`)

**Udělejte:** **+ → Jídlo → Hledat v DB** a napište aspoň 2 znaky (hledá se v Open Food Facts — sacharidy z obalu výrobku),
nebo **Skenovat** a namiřte fotoaparát na čárový kód (aplikace požádá o přístup k fotoaparátu; otevře se **Naskenovat čárový kód** — „Namiřte kameru na čárový kód produktu“).

![Hledat v databázi](../obrazky/07-A07-K4-hledat-v-db.png)

**Uvidíte:** seznam potravin; po výběru kartu potraviny s výživou přepočtenou na zadanou gramáž.

**Když ne:** „Databáze potravin je teď nedostupná — zkuste to za chvíli“ ⇒ server nemá spojení s Open Food Facts nebo je služba přetížená;
zapište jídlo bez katalogu (KROK 3). Nalezený kód **nepotvrzuje** správnost údajů — porovnejte s obalem.

### KROK 5 — Jídlo s AI (ChatGPT)  (kód kroku: `A07-K5`)

**Proč:** AI (ChatGPT přes váš účet) odhadne sacharidy z popisu nebo fotky. Vy je zkontrolujete a potvrdíte; teprve pak
aplikace udělá návrh dávky stejným pevným výpočtem jako vždy. **AI dávku nepočítá ani nevidí.**

**Udělejte:** nejdřív **Menu → Nastavení → ChatGPT** a přihlaste se (kapitola 12). Pak **+ → Jídlo s AI**, popište nebo vyfoťte jídlo,
zkontrolujte položky, porce a součet a potvrďte.

![Jídlo s AI — nepřihlášeno](../obrazky/07-A07-K5-jidlo-s-ai.png)

**Když ne:** „Asistent potřebuje přihlášení k ChatGPT“ ⇒ **Přihlásit v Nastavení**; nechcete AI ⇒ **Zadat sacharidy ručně** (KROK 3).
Požadavky čerpají z vašeho vlastního předplatného ChatGPT.
Odhad dělá služba ChatGPT (OpenAI), ne model GlucoBite. Vlastní modely GlucoBite se teprve vyvíjejí a v aplikaci
nejsou: [Je GlucoBite pro mě?](/je-to-pro-me), část „AI modely: kde jsme“.

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚07 Jídlo a katalog‘. U **KROKU <číslo> (A07-K…)** aplikace píše: `<hláška>`. Co mám zkontrolovat?“*
