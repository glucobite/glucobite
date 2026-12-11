# 💉 05 · Inzulin a pera (ruční zápis, NovoPen přes NFC)

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A05**. Snímky: Zkušebna (emulátor). ⚠️ **Emulátor nemá NFC** — čtení pera tu nešlo vyzkoušet;
> snímky ukazují obrazovky, kam se pero přikládá, a hlášku, kterou uvidíte bez NFC. Čtení přes NFC funguje u **NovoPen 6**
> i **NovoPen Echo Plus**.
> Snímky jsou z verze aplikace **1.41.0**; aktuální verze je **1.52.0** (Sestava 1.0.0, 8. 12. 2026), takže některé obrazovky u vás mohou vypadat trochu jinak.

## 🎯 Co budete umět

Zapsat dávku ručně, přidat chytré pero (typ inzulinu, náplň, jehla) a načítat z něj dávky přes NFC.

## 👣 Kroky

### KROK 1 — Ruční zápis dávky  (kód kroku: `A05-K1`)

**Udělejte:** **+** → **Inzulín**. Zvolte **Rychlý (bolus)** / **Pomalý (bazální)**, **Typ inzulínu** (např. Fiasp),
množství tlačítky **−/+**, **Čas aplikace** a poznámku → **Uložit**.

![Přidat dávku](../obrazky/05-A05-K1-rucni-davka.png)

**Uvidíte:** dávku v Deníku a na Přehledu v kartě IOB.

### KROK 2 — Přidat pero  (kód kroku: `A05-K2`)

**Proč:** aby aplikace věděla, jaký inzulin z pera načtené dávky jsou (ovlivňuje aktivní inzulin a návrh dávky).

**Udělejte:** **Menu → Inzulínová pera → Přidat pero** (nebo **+ → Pero**, když pero ještě nemáte — nabídne **Přidat pero →**). Průvodce pera:
1. **Jak chcete pero pojmenovat?** + **Model pera** (NovoPen 6 / NovoPen Echo Plus) → **Další**.
2. **Jaký typ inzulínu pero obsahuje?** Rychlý / Pomalý / Smíšený a konkrétní inzulin (Fiasp, NovoRapid, Humalog…) → **Další**.
3. **Barva pera** → **Další**.
4. **Náplň a jehla** (nepovinné): hlídání zbývajícího inzulinu (NovoPen Penfill = 300 U) a výměny jehly → **Další**.
5. **Automaticky rozpoznat prostřik** a **Zahájit skenování** (nebo **Přeskočit sken**).

| 1 · Název a model | 2 · Inzulin | 3 · Barva |
|---|---|---|
| ![Název a model](../obrazky/05-A05-K2b-pridat-pero-1.png) | ![Typ inzulinu](../obrazky/05-A05-K2d-pridat-pero-inzulin.png) | ![Barva](../obrazky/05-A05-K2e-pridat-pero-3.png) |
| **4 · Náplň a jehla** | **5 · Sken** | **Bez pera v nastavení** |
| ![Náplň a jehla](../obrazky/05-A05-K2f-pridat-pero-4.png) | ![Naskenujte pero](../obrazky/05-A05-K2g-pridat-pero-5.png) | ![Nejdřív přidejte pero](../obrazky/05-A05-K2-nfc-sken.png) |

**Uvidíte:** po dokončení nabídku **Naskladnit do zásob** (náhradní náplně; **Teď ne** přeskočí) a pak pero v seznamu
„NovoPen 6 · Rychlý (rapid) • Fiasp • ID: přidáno ručně (bez NFC) · 300 U (≈ 12 dní)“. Aplikace se jednou zeptá **Sedí typ inzulinu u per?** — zkontrolujte a **Sedí**.

| Kontrola typu | Seznam per |
|---|---|
| ![Sedí typ inzulinu?](../obrazky/05-A05-K2i-sedi-typ-inzulinu.png) | ![Inzulínová pera](../obrazky/05-A05-K2j-inzulinova-pera.png) |

### KROK 3 — Načtení dávek z pera (NFC)  (kód kroku: `A05-K3`)

**Proč:** dávky se zapíšou samy s přesným časem — bez opisování.

**Udělejte:**
1. Po dávce nastavte kolečko pera na **0**.
2. **+ → Pero (NFC sken)**. Přiložte pero k zadní straně telefonu (k NFC čtečce) a držte, dokud se objeví „Čtu pero… držte ho u telefonu“ a pak výsledek.
3. Zkontrolujte počet nových dávek a v Deníku čas a množství.

**Uvidíte:** nové dávky v Deníku; prostřik (do 2 U, po kterém do 5 min přijde další dávka) se označí automaticky, je-li to zapnuté.

**Když ne:**

| Hláška | Co udělat |
|---|---|
| „Nepodařilo se přečíst pero. Zkontrolujte: • Přiložte pero blíže k NFC čtečce • Nastavte kolečko na 0 …“ | posuňte pero po zadní straně telefonu (čtečka bývá uprostřed nebo nahoře), **Zkusit znovu** |
| „Tento telefon nemá NFC, pero se proto nedá načíst. Pero můžete přidat bez načtení a dávky zapisovat ručně.“ | telefon nemá NFC čtečku (v emulátoru NFC není) — dávky zapisujte ručně (KROK 1) |
| „Před skenováním dávek je nutné přidat pero…“ | KROK 2 |

| Bez NFC (emulátor) | Čtení selhalo |
|---|---|
| ![NFC not available](../obrazky/05-A05-K3-nfc-v-emulatoru.png) | ![Nepodařilo se přečíst pero](../obrazky/05-A05-K3b-cteni-pera-selhalo.png) |

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚05 Inzulin a pera‘. Mám pero <model> a telefon <značka, model>. U **KROKU <číslo> (A05-K…)** aplikace píše: `<hláška>`. Kde má můj telefon NFC čtečku a jak pero přiložit?“*
