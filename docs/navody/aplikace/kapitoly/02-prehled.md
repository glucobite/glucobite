# 🏠 02 · Přehled — hlavní obrazovka

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> Kód kapitoly: **A02**. Snímky: Zkušebna, vymyšlený pacient *Jan Novák* (14 dní vymyšlených dat).
> 💡 Žlutý pruh „V telefonu není přihlášený žádný senzor…“ je na snímcích proto, že zkušební telefon nemá skutečný senzor —
> u vás po připojení senzoru (kapitola 06) zmizí. Co znamená, popisuje **KROK 5**.
> Snímky jsou z verzí aplikace **1.41.0** a **1.46.0**; aktuální verze je **1.52.0** (Sestava 1.0.0, 8. 12. 2026), takže některé obrazovky u vás mohou vypadat trochu jinak.

## 🎯 Co budete umět

Přečíst aktuální glykémii a trend, graf za 3 / 12 / 24 hodin, aktivní inzulin (IOB), čas v rozmezí, poslední záznamy —
a přeuspořádat karty podle sebe. Odtud se také přes **+** zapisuje všechno ostatní.

![Přehled](../obrazky/02-A02-K1-prehled.png)

## 👣 Kroky

### KROK 1 — Velké číslo a graf  (kód kroku: `A02-K1`)

**Proč:** na první pohled vidíte, kde jste a kam glykémie míří.

**Udělejte:** ve spodní liště klepněte na **Přehled**. Nahoře přepínejte **3 h / 12 h / 24 h**.

| 3 h | 24 h |
|---|---|
| ![Přehled 3 h](../obrazky/02-A02-K1-prehled.png) | ![Přehled 24 h](../obrazky/02-A02-K2-prehled-24h.png) |

**Uvidíte:**
- velké číslo (např. **6,2**), šipku trendu a pod jednotkou **zdroj a stáří** („Libre • před 5 min“);
- graf s cílovým pásmem (čárkované čáry = vaše dolní a horní mez), svislé značky **Inzulín** a **Jídlo**;
- pod grafem „Cíl 4,0–10,0 · Vyhlazeno“ (vyhlazování křivky vypnete v Nastavení);
- vpravo nahoře stáří synchronizace (např. „< 1 min“) — klepnutím synchronizaci spustíte.

**Když ne:**
- „Nemáme aktuální glykémii“ / „Číslo neukazujeme“ ⇒ poslední hodnota je moc stará; zkontrolujte senzor (kapitola 06).
- „Žádná CGM data“ ⇒ senzor ještě není připojený.

### KROK 2 — Karty pod grafem  (kód kroku: `A02-K2`)

**Proč:** karty shrnují, co je teď důležité.

**Udělejte:** posuňte obrazovku dolů.

![Karty a poslední záznamy](../obrazky/02-A02-K3-prehled-karty.png)

**Uvidíte (podle toho, co používáte):**

| Karta | Co ukazuje |
|---|---|
| **Aktivní inzulín (IOB)** | odhad, kolik rychlého inzulinu ještě působí; tlačítko **Korekce** (kapitola 03) |
| **Senzoru zbývá X dní** | odpočet do výměny senzoru |
| **Čas v rozmezí** | podíl hodnot v cíli / pod / nad, průměr, minimum, maximum za zvolené okno |
| **Kontrola u lékaře** | termín příští kontroly a za kolik dní |
| **Poslední záznamy** | jídla a dávky; klepnutím otevřete detail (kapitola 04) |
| Inzulín v náplni, Docházející zásoby, Garmin, Oura, Ranní zátěž | jen když je používáte |
| **Chcete pomoci výzkumu diabetu?** <span class="gb-stitek gb-stitek-verze" title="Funkce je v aplikaci od verze 1.46.1 (vydaná 16. 11. 2026).">🆕 od verze 1.46.1</span> | dobrovolná nabídka darování dat — viz níž |

**Karta „Chcete pomoci výzkumu diabetu?“** <span class="gb-stitek gb-stitek-verze" title="Funkce je v aplikaci od verze 1.46.1 (vydaná 16. 11. 2026).">🆕 od verze 1.46.1</span>

- Ukáže se nejdřív **24 hodin** po prvním otevření Přehledu, a jen když váš server darování nabízí a vy ho zapnuté nemáte.
- **Zjistit víc** otevře stránku darování (kapitola 13, krok 6) — počítá se jako „Teď ne“.
- **Teď ne** ⇒ karta se ukáže znovu nejdřív za **30 dní**; po druhém „Teď ne“ už **nikdy**.
- **Už se neptat** ⇒ karta se už neukáže.
- Je to jen karta v aplikaci, žádné upozornění v telefonu. Aplikace funguje stejně i bez darování.

### KROK 3 — Upravit přehled  (kód kroku: `A02-K3`)

**Proč:** karty, které nepoužíváte, můžete skrýt a důležité dát nahoru.

**Udělejte:** klepněte na ikonu **posuvníků** vedle času synchronizace (**Upravit přehled**). Kartu přesunete tažením za **☰**,
vypínačem ji skryjete. **Obnovit výchozí** vrátí původní stav.

![Upravit přehled](../obrazky/02-A02-K4-upravit-prehled.png)

**Uvidíte:** nahoře „Vždy nahoře“ — aktuální glykémie a léčba hypoglykémie **nejdou skrýt ani přesunout**.
Karty s varováním „Při varování se ukáže i skrytá“ se při problému ukážou i skryté.

### KROK 4 — Tlačítko + (rychlé akce)  (kód kroku: `A02-K4`)

**Proč:** všechno, co zapisujete, začíná tady.

**Udělejte:** klepněte na oranžové **+** uprostřed spodní lišty.

![Rychlá akce](../obrazky/02-A02-K5-plus-rychle-akce.png)

**Uvidíte:** dlaždice **Léčba hypo**, **Tlak**, **Glykémie** (ruční hodnota), **Inzulín** (dávka), **Korekce**,
**Pero** (NFC sken), **Jídlo** (s výpočtem dávky), **Jídlo s AI**, **Jídlo bez katalogu**.
Podržením dlaždice změníte pořadí nebo ji skryjete; **Upravit** otevře úpravu nabídky. Léčba hypo zůstává vždy.

| Dlaždice | Kapitola |
|---|---|
| Jídlo, Korekce | 03 Kalkulačka dávky |
| Inzulín, Pero | 05 Inzulin a pera |
| Glykémie | 06 Senzory a ruční glykémie |
| Jídlo s AI, Jídlo bez katalogu | 07 Jídlo a katalog |
| Léčba hypo, Tlak | 04 Deník (a 08 Upozornění) |

### KROK 5 — Když v telefonu není přihlášený senzor  (kód kroku: `A02-K5`)

**Proč:** aplikace vás upozorní, že hodnoty glykémie nedostává přímo v telefonu, ale jen ze serveru — se zpožděním.

![Žlutý pruh: v telefonu není přihlášený žádný senzor](../obrazky/02-A02-K6-senzor-neprihlaseny-v-telefonu.png)

**Uvidíte:** pod velkým číslem žlutý pruh „V telefonu není přihlášený žádný senzor (Libre, Dexcom ani Syai) — hodnoty chodí
jen ze serveru se zpožděním a alarmy se počítají z nich…“. Číslo a graf se dál ukazují (pod jednotkou např. „Libre • před 4 min“),
jen nejsou v reálném čase — a upozornění přijdou až s tímto zpožděním.

**Udělejte:** klepněte na pruh (nebo **Menu → Senzor**) a přihlaste se ke svému senzoru — **FreeStyle Libre**
(LibreLinkUp), **Dexcom** (Dexcom Share) nebo **Syai** (kapitola 06). Po přihlášení se vraťte na Přehled.

**Když ne:**
- Pruh po přihlášení nezmizí ⇒ počkejte 1–2 minuty (aplikace stav kontroluje sama, i po návratu z obrazovky senzoru); pak zkontrolujte stav dlaždice senzoru v **Menu → Senzor**.
- Pruh je **červený** a píše „nefungují hodnoty v reálném čase ani alarmy“ ⇒ nechodí žádné hodnoty ani ze serveru — přihlaste
  senzor hned (kapitola 06) a do té doby se řiďte aplikací senzoru.

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚02 Přehled‘. U **KROKU <číslo> (A02-K…)** vidím tohle: `<opište text z obrazovky>`. Co to znamená?“*
