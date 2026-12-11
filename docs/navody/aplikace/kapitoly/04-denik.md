# 📖 04 · Deník — historie záznamů, opravy, léčba hypo a tlak

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A04**. Snímky: Zkušebna, vymyšlený pacient *Jan Novák*. Poznámka „VYMYŠLENÁ DATA - Zkušebna U11“ u záznamů
> je značka zkušebních dat — u vás tam bude vaše poznámka (nebo nic).
> Snímky jsou z verze aplikace **1.41.0**; aktuální verze je **1.52.0** (Sestava 1.0.0, 8. 12. 2026), takže některé obrazovky u vás mohou vypadat trochu jinak.

## 🎯 Co budete umět

Najít a filtrovat záznamy, otevřít detail jídla s grafem glykémie, opravit dávku, přiřadit ji k jinému jídlu,
zapsat léčbu hypoglykémie a krevní tlak.

## 👣 Kroky

### KROK 1 — Otevřete Deník a filtrujte  (kód kroku: `A04-K1`)

**Udělejte:** ve spodní liště **Deník**. Nahoře **Hledat…**, pod tím přepínací filtry **Inzulín / Jídla / Léčba hypo / Tlak**
(zapnutý = oranžový s ✓) a období **Dnes / 3 dny / 7 dní / 14 dní / 30 dní / Vlastní**.

| Výchozí (Inzulín + Jídla, 7 dní) | Se zapnutou Léčbou hypo a Tlakem |
|---|---|
| ![Deník](../obrazky/04-A04-K1-denik.png) | ![Deník — vše](../obrazky/04-A04-K1b-denik-vse.png) |

**Uvidíte:** jídla (zelená vidlička) s přiřazenou dávkou pod sebou, samostatné dávky (pomalý inzulin), léčbu hypo, tlak.
U jídla bez dávky „Žádná přiřazená dávka“.

### KROK 2 — Detail jídla  (kód kroku: `A04-K2`)

**Proč:** uvidíte, jak glykémie po jídle opravdu proběhla.

**Udělejte:** klepněte na jídlo.

![Výskyt jídla](../obrazky/04-A04-K2-detail-jidla.png)

**Uvidíte:** porci, čas, kalorie a makra (S = sacharidy, B = bílkoviny, T = tuky, V = vláknina), **Události v okně** (dávky, jiná jídla)
a graf **Průběh CGM + IOB** od 1 h před jídlem do 4 h po něm.

### KROK 3 — Oprava dávky  (kód kroku: `A04-K3`)

**Udělejte:** na řádku dávky **podržte prst**. Otevře se **Upravit inzulín**: čas, množství, typ, přepínač **Průtok pera (priming)**
(vyloučí dávku z IOB i statistik), otázka **Pizza dávka?** (druhá dávka k tučnému jídlu). **Uložit** / **Smazat**.

![Upravit inzulín](../obrazky/04-A04-K3-uprava-davky.png)

**Když ne:** krátké klepnutí na dávku nic neotevře — je potřeba **podržet**.

### KROK 4 — Párování dávky s jídlem  (kód kroku: `A04-K4`)

**Proč:** aplikace se učí z toho, kolik inzulinu patřilo ke kterému jídlu.

**Udělejte:** u dávky klepněte na ikonu **řetízku** (**Upravit párování**) → **Odpárovat od jídla** (dávka bude korekční)
nebo **Přiřadit k jinému jídlu** (jídla v okolí ±4 h).

![Párování dávky](../obrazky/04-A04-K4-parovani-davky.png)

### KROK 5 — Léčba hypoglykémie  (kód kroku: `A04-K5`)

**Proč:** zápis léčby dvěma klepnutími; sacharidy z léčby se **nezapočítají** do návrhu dávky.

**Udělejte:** **+** → **Léčba hypo**. Vyberte položku (např. **Kostka cukru**), počet kusů (**1–4** nebo **Jiný počet**), případně čas a poznámku.
**Nastavit, čím léčím** otevře váš seznam (Menu → Čím léčím hypoglykémii).

![Léčba hypoglykémie](../obrazky/04-A04-K5-lecba-hypo.png)

**Uvidíte:** v Deníku (filtr **Léčba hypo**) řádek jako „2.0 kostka · 10 g sacharidů“.

**Když ne:** nemáte položky ⇒ **Zaznamenat bez množství** (zapíše se, že jste léčili) a položky doplňte později.

### KROK 6 — Krevní tlak  (kód kroku: `A04-K6`)

**Udělejte:** **+** → **Tlak**. Vyplňte horní / dolní tlak, tep, čas, poznámku → **Uložit měření**.

![Měření krevního tlaku](../obrazky/04-A04-K6-tlak.png)

**Uvidíte:** v Deníku (filtr **Tlak**) „122/78 mmHg · P: 64 bpm“.

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚04 Deník‘. U **KROKU <číslo> (A04-K…)** se mi děje tohle: `<popis>`. Jak záznam najdu / opravím?“*
