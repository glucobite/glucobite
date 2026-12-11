# 🧮 03 · Jídlo a návrh dávky (kalkulačka), korekce

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Návrh dávky je **orientační** — o dávce vždy rozhodujete vy (a váš diabetolog). Aplikace sama nic nedávkuje.
> Kód kapitoly: **A03**. Snímky: Zkušebna, vymyšlený pacient *Jan Novák* (ICR 10, ISF 2,5 — vymyšlené hodnoty).
> Snímky jsou z verze aplikace **1.41.0**; aktuální verze je **1.52.0** (Sestava 1.0.0, 8. 12. 2026), takže některé obrazovky u vás mohou vypadat trochu jinak.

## 🎯 Co budete umět

Zapsat jídlo, přečíst **návrh dávky** včetně rozpisu výpočtu, přijmout ho nebo zapsat dávku po svém, a spočítat **korekci bez jídla**.

## 🧰 Co potřebujete

- vyplněné **ICR** a **ISF** (průvodce, kapitola 01, nebo Menu → Pacientský profil),
- čerstvou glykémii (senzor nebo ruční měření),
- připojení k serveru (bez sítě aplikace návrh nenabídne a řekne proč).

## 👣 Kroky

### KROK 1 — Vyberte jídlo  (kód kroku: `A03-K1`)

**Proč:** návrh se počítá ze sacharidů jídla (nebo z vaší historie stejného jídla).

**Udělejte:** **+** → **Jídlo (Bolus výpočet)**. Vyberte jídlo ze seznamu (filtry **Vše / Oblíbené / Snídaně / Oběd…**),
nebo ho vyhledejte, naskenujte čárový kód (**Skenovat**) či najděte v databázi potravin (**Hledat v DB**, kapitola 07).

![Přidat jídlo](../obrazky/03-A03-K1-jidlo-vyber.png)

### KROK 2 — Porce a čas  (kód kroku: `A03-K2`)

**Udělejte:** zkontrolujte **množství** (např. `1.0 porce`), **Čas** (jídlo zadané víc než 60 minut zpětně návrh nedostane)
a případnou poznámku. Klepněte na **Uložit**.

![Porce a čas](../obrazky/03-A03-K2-jidlo-porce.png)

**Uvidíte:** kartu s návrhem dávky (KROK 3).

### KROK 3 — Přečtěte návrh  (kód kroku: `A03-K3`)

**Proč:** číslo samo nestačí — karta říká, **z čeho** vzniklo a co mu chybí.

**Uvidíte (shora dolů):**
- **Historie** jídla (kolikrát jste ho jedli, průměrný vrchol glykémie) a zda se nabízí návrh **Z historie**
  (až po 3 úspěšně vyhodnocených jídlech s vlastní dávkou);
- **CGM / IOB / Trend** a **Zdroj glykémie**;
- rámeček **Doporučená dávka** (např. **5,4 U**), **Na pero** (zaokrouhlení na krok pera a proč), s jakým ISF se počítalo;
- **Zobrazit výpočet** — rozpis: sacharidy ÷ ICR, korekce, odečet aktivního inzulinu, výsledek.

| Návrh | Rozpis výpočtu |
|---|---|
| ![Návrh dávky](../obrazky/03-A03-K3-navrh-davky.png) | ![Výpočet](../obrazky/03-A03-K3c-vypocet-dole.png) |

**Když ne (karta místo čísla ukáže důvod):**

| Co uvidíte | Co znamená |
|---|---|
| **0 U — další inzulin není potřeba** | výpočet opravdu vyšel nula (ne „nevíme“) |
| chybí ICR / sacharidy / historie | aplikace nemá z čeho počítat — jídlo zapíšete i bez návrhu. ⚠️ Bez vyplněného ICR ho aplikace může odhadnout z denní dávky inzulinu; když se léčíte **jen bazálním inzulinem**, tento odhad ani návrh rychlého inzulinu nepoužívejte (známý problém V1) |
| stará nebo chybějící glykémie | obnovte senzor nebo zadejte glykémii ručně (kapitola 06) |
| nesynchronizovaný inzulin | nejdřív dokončete přenos dávek (server a telefon znají jiné dávky) |
| chyba serveru | jídlo jde uložit bez doporučení; chyba **není** dávka 0 U |

### KROK 4 — Přijměte, nebo zapište po svém  (kód kroku: `A03-K4`)

**Udělejte:**
- **Přijmout doporučení** (tlačítko jen převezme výpočet; o dávce rozhodujete vy podle plánu od lékaře) — s perem NovoPen se pak dávka načte ze pera přes NFC (kapitola 05); bez pera se otevře ruční zápis s hodnotou z karty — zkontrolujte ji a uložte.
- **Zapsat dávku ručně** — když si dáte jinou dávku.
- **Zrušit** — jídlo zůstane zapsané, návrh se nepřijme.

**Uvidíte:** jídlo v **Deníku** (kapitola 04), u něj přiřazenou dávku (nebo „Žádná přiřazená dávka“, dokud dávku nezapíšete / nenačtete).

**Když ne:** přijetí návrhu **není** zápis podané dávky — dávka se zapisuje zvlášť (ručně nebo z pera).

### KROK 5 — Korekce bez jídla  (kód kroku: `A03-K5`)

**Proč:** když je glykémie vysoko a nejíte — **jen pokud máte od lékaře předepsaný rychlý inzulin na korekce**.

⚠️ **Jen bazální inzulin (např. DM2 bez rychlého inzulinu):** korekci ani návrh dávky nepoužívejte; jídlo zapíšete bez dávky (krok 2 → uložit bez návrhu). Viz známý problém V1.

**Udělejte:** **+** → **Korekce**, nebo tlačítko **Korekce** na kartě IOB v Přehledu.

![Korekce bez jídla](../obrazky/03-A03-K5-korekce.png)

**Uvidíte:** „Glykémie X → korekční cíl Y“, zdroj glykémie, výsledek (např. „**0 U — další inzulin není potřeba.** Aktivní inzulin (4,4 U) už korekci
pokryje.“) a rozpis (korekce − aktivní inzulin + trend).

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚03 Jídlo a návrh dávky‘. U **KROKU <číslo> (A03-K…)** karta píše: `<opište text karty>`. Vysvětli mi, co ten stav znamená (nechci radu k dávce, jen co aplikace hlásí).“*

⚠️ AI ani tento návod neurčuje vaši dávku. Hodnoty ICR / ISF a cíle patří od vašeho diabetologa.
