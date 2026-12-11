# 🔔 08 · Upozornění

> **GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.**
> **Upozornění jsou v telefonu** — hodinky ani web je nenahrazují. Aplikace vašeho senzoru (Libre, Dexcom, Syai) má vlastní alarmy — nechte je zapnuté.
> Kód kapitoly: **A08**. Snímky: Zkušebna. Upozornění na snímku vyvolala **vymyšlená** glykémie 3,1 mmol/L poslaná do zkušebního serveru.
> Snímky obrazovky Upozornění (krok 2), Historie upozornění (krok 4) a tlačítka a zkušebního upozornění (krok 5) jsou ze zkušebního APK `1.48.0` (přefoceno 19. 11. 2026); lišta upozornění v kroku 5 z `1.46.0`, ostatní z dřívější verze.

## 🎯 Co budete umět

Zkontrolovat, že upozornění mohou dorazit, nastavit prahy, číst historii upozornění, poznat upozornění v telefonu, upozornění na nízkou glykémii si předem vyzkoušet a vědět, jak často se upozornění opakuje.

## 👣 Kroky

### KROK 1 — Povolení v telefonu  (kód kroku: `A08-K1`)

**Proč:** bez povolení upozornění, běhu na pozadí a přístupu k Nerušit upozornění nedorazí (nastavuje se v průvodci, kapitola 01, kroky 5 a 6).

**Udělejte:** **Menu → Upozornění** a zkontrolujte **Systémové povolení upozornění — Povoleno systémem**.

**Když ne:** „Zakázáno“ nebo „Stav se nepodařilo zjistit“ ⇒ povolte upozornění pro GlucoBite v nastavení telefonu.

### KROK 2 — Upozornění z CGM a prahy  (kód kroku: `A08-K2`)

**Udělejte:** v části **UPOZORNĚNÍ Z CGM** zapněte druhy upozornění a posuvníkem nastavte práh. Změna se uloží hned (není tlačítko Uložit).

| Nízká / vysoká / trend | Rychlost změny, ztráta signálu | Další upozornění |
|---|---|---|
| ![Upozornění z CGM](../obrazky/08-A08-K2-notifikace.png) | ![Rychlost a ztráta signálu](../obrazky/08-A08-K2b-notifikace-rychlost.png) | ![Další upozornění](../obrazky/08-A08-K2d-notifikace-pripominky.png) |

| Položka | Výchozí hodnota v aplikaci |
|---|---|
| **Alarm nízké glykémie** | 3,9 mmol/L (průvodce ho nastaví podle dolní meze cílového rozmezí, výchozí také 3,9; na snímku 3,9) |
| **Alarm vysoké glykémie** | 10,0 mmol/L |
| **Glykémie nad prahem a stoupá** / **Glykémie pod prahem a klesá** | 6,5 / 4,5 mmol/L |
| **Rychlý vzestup** / **Rychlý pokles** | 0,20 mmol/L/min |
| **Ztráta signálu** | po 15 min bez dat |
| **Riziko hypoglykémie** | zapnuto — skóre 0–100 počítá **váš server** z glykémie a trendu, aktivního inzulinu a (máte-li Garmin) Body Battery a stresu; upozornění od 70 bodů. Jde o pevná bodová pravidla, ne o naučený model. Bez spojení se serverem nepřijde |
| **Noční hypo vzorec**, **Prediktivní hypo varování**, **Upozornění při korekci**, **Kontrola CGM 2 h po jídle**, připomínka měření tlaku, **Denní připomínka dávky** | volitelné |

**Prediktivní hypo varování** není naučený model. Je to jednoduchý výpočet z aktuální hodnoty a rychlosti poklesu
(odhad na 30 minut dopředu). Může se splést a nemusí přijít; alarmy výrobce senzoru nechte zapnuté. Vlastní AI modely
GlucoBite v aplikaci nejsou: [Je GlucoBite pro mě?](/je-to-pro-me), část „AI modely: kde jsme“.

⚠️ Výchozí hodnoty jsou nastavení programu, ne doporučení — prahy si potvrďte s lékařem. Upozornění **Alarm nízké glykémie** nevypínejte.

### KROK 3 — Jak vypadá upozornění  (kód kroku: `A08-K3`)

**Uvidíte:** při nízké glykémii na Přehledu kartu **Léčba hypo — Glykémie 3,1 mmol/L — zaznamenat léčbu** a v telefonu upozornění
„⬇️ **Nízká glykémie** — Aktuální hodnota: 3,1 mmol/L (práh 3,9)“, „⏬ **Rychlý pokles glykémie**“, „🔴 **Glykémie 3,1 mmol/L** — Léčíte hypoglykémii? Klikněte a zaznamenejte léčbu“.

| Přehled | Upozornění v telefonu |
|---|---|
| ![Přehled při nízké glykémii](../obrazky/08-A08-K3-prehled-nizka.png) | ![Upozornění GlucoBite v liště telefonu](../obrazky/08-A08-K3b-alarm-notifikace.png) |

**Udělejte:** ošetřete se podle svého plánu léčby, pak klepněte na upozornění nebo kartu a zapište léčbu (kapitola 04, KROK 5).

### KROK 4 — Historie upozornění  (kód kroku: `A08-K4`)

**Udělejte:** **Menu → Historie upozornění** (nebo nahoře na obrazovce Upozornění). Klepnutím zobrazíte celý text. **Smazat historii** vpravo nahoře.

![Historie upozornění](../obrazky/08-A08-K4-historie-notifikaci.png)

### KROK 5 — Zkouška tlačítkem „Vyzkoušet alarm nízké glykémie“  (kód kroku: `A08-K5`)

<span class="gb-stitek gb-stitek-verze" title="Tlačítko Vyzkoušet alarm nízké glykémie je v aplikaci od verze 1.45.0.">🆕 od APK 1.45.0</span>

**Proč:** ověříte, že nejdůležitější upozornění opravdu uslyšíte — stejným kanálem a zvukem jako skutečné, i přes Nerušit.

**Udělejte:** **Menu → Nastavení → Aplikace na pozadí → Vyzkoušet alarm nízké glykémie**. Nejlépe se zapnutým
režimem Nerušit a zamčeným telefonem.

| Tlačítko | Zkušební upozornění | Lišta upozornění |
|---|---|---|
| ![Vyzkoušet alarm nízké glykémie](../obrazky/08-A08-K5-zkouska-alarmu-tlacitko.png) | ![ZKOUŠKA — alarm nízké glykémie](../obrazky/08-A08-K5b-zkouska-alarmu-notifikace.png) | ![Zkouška v liště upozornění](../obrazky/08-A08-K5c-zkouska-alarmu-centrum-notifikaci.png) |

**Uvidíte:** hlášku „Zkušební alarm odeslán. …“ a upozornění **„ZKOUŠKA — alarm nízké glykémie“** s textem „Toto je jen zkouška alarmu. Glykémie se neměřila.“ a se zvukem budíku.
- Zkouška jde **stejným kanálem a se stejným zvukem** jako skutečné upozornění **Alarm nízké glykémie** (kanál **Nízká glykémie — alarm**).
- Režim **Nerušit** přebije jen tehdy, když máte výše zapnuté **Hypo alarm přebije režim Nerušit** a v telefonu povolený
  přístup k Nerušit (kapitola 01, KROK 6).
- Nezapíše se jako skutečné upozornění — nejde na server ani do statistik. V **Historii upozornění** v telefonu ji uvidíte
  jen jako řádek **Zkouška alarmu**.

**Když ne:** zkoušku neslyšíte ⇒ zkontrolujte výše povolení upozornění a přebití režimu Nerušit a v nastavení telefonu
hlasitost budíku a nastavení kanálu **Nízká glykémie — alarm**. Celý postup a co dělat, když je ticho: [Upozornění a zkouška](/navody/alarmy), krok 6.

### KROK 6 — Jak upozornění ztišit a jak často se opakuje  (kód kroku: `A08-K6`)

**Proč:** ať víte, co se stane, když upozornění zavřete, a kdy přijde znovu.

**Udělejte:** upozornění **zavřete** (odsunutím v liště upozornění) nebo na něj **klepněte** — otevře se aplikace a zvuk
skončí. Tlačítko „Odložit“ (snooze) upozornění na glykémii **nemají** — opakování se řídí podle tabulky níž.

| Upozornění | Kdy přijde poprvé | Opakuje se? |
|---|---|---|
| ⬇️ **Nízká glykémie** | když hodnota klesne na práh nebo pod něj | ✅ **nejdříve zhruba po 15 minutách**, a to při dalším platném nízkém měření (ne starším než 15 min); když měření chybí nebo je staré, opakování se může zpozdit. Skončí, jakmile hodnota práh přesáhne. Zapsání léčby opakování nezastaví |
| ⬆️ **Vysoká glykémie** | když hodnota stoupne na práh nebo nad něj | ➖ ne — znovu až po dalším překročení prahu |
| 📉 **Glykémie pod … a klesá** / 📈 **Glykémie nad … a stoupá** (trend) | když hodnota přejde nastavenou mez při klesání / stoupání | nejvýš **1× za 30 minut** |
| ⏬ **Rychlý pokles glykémie** / ⏫ **Rychlý vzestup glykémie** | když změna přesáhne nastavenou rychlost | ✅ bez pauzy — může přijít s každým novým měřením, dokud rychlá změna trvá |
| 🔴 **Glykémie … mmol/L** — „Léčíte hypoglykémii? Klikněte a zaznamenejte léčbu“ (zápis léčby) | při hodnotě pod 3,9 mmol/L | nejvýš **1× za 60 minut** |
| 📡 **Ztráta signálu CGM** | po nastaveném čase bez dat (výchozí 15 min) | připomene se nejdřív **za 30 minut**; po návratu dat se vynuluje |
| ⚠️ **Riziko hypoglykémie (…b)** — přepínač **Riziko hypoglykémie** | skóre od 70 bodů | nejvýš **1× za 30 minut** |

**Když vás upozornění obtěžuje:**
- Trvale ho vypnete přepínačem v **Menu → Upozornění** ([krok 2](#a08-k2)). ⛔ Přepínač **Alarm nízké glykémie** nevypínejte.
- ⚠️ Neztlumujte v nastavení telefonu kanál **Nízká glykémie — alarm** — aplikace pak hlásí „Kanál hypo alarmu je v systému ztlumený“.
- Noční upozornění na nízkou glykémii a režim Nerušit: [krok 5](#a08-k5) a kapitola 01, krok 6.

**Hotovo?** Teď upozornění vyzkoušejte: [Upozornění a zkouška](/navody/alarmy).

## ⚠️ Časté situace

| Co vidíte | Co znamená | Co udělat |
|---|---|---|
| „Senzor není připojený k této aplikaci“ | v telefonu není přihlášený senzor — hodnoty jdou jen ze serveru se zpožděním a upozornění se počítají z nich | připojte senzor (kapitola 06) |
| „📡 Ztráta signálu CGM — Poslední data: před 45 min“ | žádná nová hodnota déle než nastavený čas | zkontrolujte senzor, telefon, internet |
| upozornění v noci nezaznělo | chybí přístup k Nerušit / výjimka z baterie | kapitola 01, kroky 5 a 6; pak **Vyzkoušet alarm nízké glykémie** ([zkouška upozornění](/navody/alarmy), krok 6) |
| „⚠️ Sledování glykémie na pozadí neběží“ | aplikace 45 minut nesbírala data, telefon ji nejspíš uspal | výjimka z optimalizace baterie (kapitola 01, krok 5), pak zkouška přes noc na stránce [Upozornění a zkouška](/navody/alarmy) |

## 🆘 Když se zaseknete

> 🤖 *„Tady je návod GlucoBite ‚08 Upozornění‘. Mám telefon <značka, model, Android verze>. Upozornění <nepřišlo / přišlo pozdě>. V Menu → Upozornění vidím: `<opište stav povolení>`. Jak zkontroluji spořič baterie a Nerušit na mém telefonu?“*
