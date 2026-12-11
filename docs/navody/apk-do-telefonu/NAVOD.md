# 📤 Jak dostat APK do telefonu a nainstalovat ho

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
> 🧭 Navazuje na [sestavení APK](../apk-sestaveni/NAVOD.md) (kapitola 5 — máte soubor
> `mobile/build/app/outputs/flutter-apk/app-release.apk`). Další krok: přihlášení v appce
> ([kapitola 01 návodu k aplikaci](../aplikace/kapitoly/01-prvni-spusteni-a-pruvodce.md)).
> 📱 Snímky z telefonu jsou ze Samsungu s One UI (20. 11. 2026), osobní údaje jsou na nich zakryté. Na jiném telefonu
> se názvy položek můžou trochu lišit (Xiaomi, Pixel…). Potřeba **Android 8.0 a novější**.

## 🧭 Kterou cestu zvolit

| Cesta | Pro koho | Potřebuješ |
|---|---|---|
| ⭐ **A — Google Disk** | nejjednodušší, bez kabelu | účet Google v PC i v telefonu |
| **B — USB kabel** | bez internetu, bez cloudu | datový USB kabel |
| **C — ADB z počítače** | pokročilí; ⚠️ od roku 2027 možná jediná cesta bez ověřeného vývojáře (viz níž) | zapnuté ladění USB |

⛔ APK **nikomu neposílej** e-mailem ani chatem a nestahuj „hotové GlucoBite APK“ z internetu — každý si sestavuje
**vlastní** appku svým klíčem.

---

## A — ⭐ přes Google Disk

1. **V počítači** otevři https://drive.google.com, přihlas se a přetáhni do okna soubor `app-release.apk`
   (nebo **Nový → Nahrát soubor**). Počkej, až se nahraje.
   ![Disk v prohlížeči — nahraný app-release.apk](../apk-sestaveni/obrazky/APK-W-09-20-nahrano.png)
2. **V telefonu** otevři aplikaci **Disk** (stejný účet Google) a najdi soubor `app-release.apk`.
   ![Disk v telefonu — složka s APK](../apk-sestaveni/obrazky/APK-T-09-31-slozka-apk.png)
3. Klepni na **⋮** u souboru → **Stáhnout**. Soubor se uloží do složky **Stažené soubory** (Download).
   ![Nabídka ⋮ — Stáhnout](../apk-sestaveni/obrazky/APK-T-09-32-nabidka-stahnout.png)
4. Otevři aplikaci **Soubory** (nebo „Moje soubory“ u Samsungu) → **Stažené soubory** → klepni na `app-release.apk`.
   Rychleji: v oznámení **Byl stažen 1 soubor** klepni na **Najít soubor**.
   ![Oznámení Byl stažen 1 soubor — Najít soubor](../apk-sestaveni/obrazky/APK-T-09-34-oznameni-stazeno.png)
   ![Složka Stažené s APK](../apk-sestaveni/obrazky/APK-T-09-34c-moje-soubory-stazene.png)
5. Android napoprvé řekne, že z této aplikace nejde instalovat — pokračuj oddílem **🔓 Povolit instalaci** níž.

## B — přes USB kabel

1. Připoj telefon k počítači kabelem. V telefonu potvrď v oznámení **USB → Přenos souborů**.
2. Ve Windows otevři **Tento počítač → (tvůj telefon) → Vnitřní úložiště → Download** a zkopíruj tam `app-release.apk`.
3. V telefonu **Soubory → Stažené soubory → `app-release.apk`** a dál oddíl **🔓 Povolit instalaci**.

---

## 🔓 Povolit instalaci „neznámých aplikací“

Android dovolí instalovat APK jen z aplikace, které to **jednou povolíš** (např. Soubory nebo Disk) — povolení platí jen
pro ni, ne pro celý telefon.

1. Po klepnutí na APK se objeví hláška, že instalace z tohoto zdroje není povolená → **Nastavení**.
   > ℹ️ Hláška se ukáže jen **poprvé** u dané aplikace (Soubory, Disk…). Zní zhruba „Z bezpečnostních důvodů telefon
   > neumožňuje instalovat neznámé aplikace z tohoto zdroje“ a má tlačítko **Nastavení**. Když jsi instalaci z té aplikace
   > už někdy povolil, hláška se **neobjeví vůbec** a rovnou uvidíš „Nainstalovat“ — to je v pořádku, pokračuj krokem 3.
   > Když místo tlačítka *Nastavení* vidíš jen *Zrušit*, otevři povolení ručně (cesta v kroku 2).
2. Zapni **Povolit z tohoto zdroje** (u některých telefonů „Instalovat neznámé aplikace“) a vrať se zpět (šipka).
   Ručně jde totéž najít v **Nastavení → Aplikace → Zvláštní přístup aplikací → Instalovat neznámé aplikace**
   (Samsung: v Nastavení vyhledej *instalace neznámých aplikací*).
   ![Instalace neznámých aplikací — povolený zdroj](../apk-sestaveni/obrazky/APK-T-09-36-instalace-neznamych-aplikaci.png)
   ![Povolený zdroj Moje soubory](../apk-sestaveni/obrazky/APK-T-09-36b-moje-soubory-povoleno.png)
3. Klepni **Instalovat**.
   ![Nainstalovat tuto aplikaci? — Instalovat](../apk-sestaveni/obrazky/APK-T-09-37-nainstalovat.png)
4. ✅ **Aplikace byla nainstalována** → **Otevřít**.
   ![Aplikace byla nainstalována — Otevřít](../apk-sestaveni/obrazky/APK-T-09-39-nainstalovano-otevrit.png)
5. 💡 Po instalaci můžeš povolení zase vypnout (krok 2) — pro další aktualizaci ho zapneš znovu.

## 🛡️ Google Play Protect

Play Protect kontroluje aplikace i mimo Google Play. Appka, kterou si sestavíš sám, je pro Google **neznámá**, takže
se může objevit varování — např. nabídka **odeslat aplikaci ke kontrole** nebo upozornění, že aplikace není známá /
ověřená. Na Samsungu (20. 11. 2026) vypadalo takhle: *„Aplikace byla za účelem ochrany zařízení zablokována“*.
Podle dokumentace Google (https://support.google.com/googleplay/answer/2812853):

- Nabídku **odeslat ke kontrole** můžeš přijmout i odmítnout — appka neobsahuje nic, co by se nesmělo kontrolovat.
- Když dialog nabízí **Další podrobnosti → Přesto nainstalovat**, instalaci tím dokončíš. Tlačítko **Rozumím** instalaci
  zruší („Aplikace není nainstalována“) — pak APK otevři znovu.
  ![Play Protect — Aplikace byla zablokována](../apk-sestaveni/obrazky/APK-T-09-38-play-protect-zablokovano.png)
  ![Play Protect — Další podrobnosti, Přesto nainstalovat](../apk-sestaveni/obrazky/APK-T-09-38b-play-protect-presto-nainstalovat.png)
- ⚠️ Kdyby Play Protect appku později **zakázal**, zůstane zakázaná, dokud ji neodinstaluješ — dej vědět
  (lukas@glucobite.app) a ⛔ appku nepoužívej pro alarmy, dokud se to nevyřeší.
- ⛔ **Play Protect kvůli GlucoBite nevypínej** — chrání telefon i před jinými aplikacemi.

### Samsung: Automatické blokování

Když je na Samsungu zapnuté **Automatické blokování**, instalace skončí hláškou *„Neznámá aplikace je blokována“*.
Na dobu instalace ho vypni: **Nastavení → Zabezpečení a soukromí → Automatické blokování** → vypnout → *„Zapnout znovu
za 30 minut?“* → **OK**. Ochrana se pak sama zapne zpět.

![Neznámá aplikace je blokována](../apk-sestaveni/obrazky/APK-T-09-41-automaticke-blokovani-hlaska.png)
![Zabezpečení a soukromí — Automatické blokování](../apk-sestaveni/obrazky/APK-T-09-42-zabezpeceni-automaticke-blokovani.png)
![Zapnout znovu za 30 minut? — OK](../apk-sestaveni/obrazky/APK-T-09-43-automaticke-blokovani-vypnout.png)

---

## C — ADB z počítače (pro pokročilé)

ADB (Android Debug Bridge) nainstaluje APK kabelem z příkazové řádky. Máš ho, pokud máš Android Studio
(`%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe`), jinak samostatně: https://developer.android.com/tools/releases/platform-tools.

1. V telefonu zapni **Možnosti pro vývojáře**: **Nastavení → O telefonu → Číslo sestavení** — klepni na něj **7×**.
2. **Nastavení → Systém → Možnosti pro vývojáře → Ladění USB** zapni (Samsung: **Nastavení → Pro vývojáře** úplně dole
   → **Ladění přes USB** → **OK**).
   ![Nastavení Samsung — Pro vývojáře](obrazky/AP-09a-nastaveni-pro-vyvojare.png)
   ![Ladění přes USB](obrazky/AP-09-ladeni-usb.png)
   ![Povolit ladění přes USB? — OK](obrazky/AP-09b-povolit-ladeni-usb.png)
3. Připoj kabel, v telefonu potvrď **Povolit ladění USB** pro tento počítač.
4. V počítači (ve složce s APK):
   ```
   adb devices
   ```
   ✅ Vidíš řádek s `device`. (`unauthorized` = v telefonu jsi nepotvrdil krok 3.)
   ```
   adb install app-release.apk
   ```
   ✅ `Success`. Aktualizace přes starou verzi: `adb install -r app-release.apk` (data zůstanou, viz
   [aktualizace aplikace](../aktualizace-aplikace/NAVOD.md)).
5. Ladění USB po instalaci zase vypni.

### 📅 Android developer verification (od roku 2027)

Google zavádí **ověřování vývojářů**: od 30. 9. 2026 v Brazílii, Indonésii, Singapuru a Thajsku, **celosvětově v roce
2027** (https://developer.android.com/developer-verification, načteno 9. 11. 2026). Aplikace od neověřeného vývojáře
pak na certifikovaných telefonech nepůjde nainstalovat běžným klepnutím.

- ℹ️ Podle zpráv médií (ne z oficiální stránky) zůstane instalace přes **ADB** (cesta C) výjimkou a pro „pokročilé
  uživatele“ přibude jednorázový **„advanced flow“** s čekáním 24 h. **Neověřeno** — jak přesně to bude v Česku, Google
  na oficiální stránce neuvádí.
- 💡 Proto si cestu C vyzkoušej už teď, ať ji v roce 2027 umíš.

---

## ⚠️ Pasti

| Co vidíš | Proč | Co dělat |
|---|---|---|
| „Aplikace nebyla nainstalována“ | v telefonu už je GlucoBite podepsaná **jiným klíčem** nebo **vyšší verze** | [aktualizace aplikace](../aktualizace-aplikace/NAVOD.md), oddíl Pasti |
| chyba při analýze balíčku (přesný text se liší podle telefonu) / soubor nejde otevřít | APK se stáhlo neúplně nebo telefon má Android starší než 8.0 | stáhni znovu (kontrola otisku SHA-256 z návodu k sestavení) |
| v telefonu jsou **dvě** GlucoBite | nový klíč ⇒ nové ID aplikace ⇒ druhá appka vedle staré | ⭐ **starou odinstaluj**, jinak můžou alarmovat obě |
| po instalaci nejde přihlášení | adresa serveru | [řešení potíží](../../self-host/NAVOD-RESENI-POTIZI.md), body 1–3 |

⭐ Po instalaci **vyzkoušej alarmy** ([kapitola 08](../aplikace/kapitoly/08-alarmy-a-upozorneni.md)) dřív, než na ně
začneš spoléhat. Hlavní alarmy nech i v oficiální aplikaci senzoru.

## 📸 Snímky z telefonu (vlastní telefon, ⛔ osobní údaje zakryté)

| # | Obrazovka | Stav |
|---|---|---|
| AP-01 | Disk v prohlížeči PC s nahraným `app-release.apk` | ✅ snímek z počítače (`APK-W-09-20`) |
| AP-02 | aplikace Disk v telefonu: ⋮ → Stáhnout | ✅ 20. 11. 2026 (`APK-T-09-32`) |
| AP-03 | oznámení USB → Přenos souborů | ➖ zrušeno (hlavní cesta je Google Disk) |
| AP-04 | hláška „instalace z tohoto zdroje není povolena“ | ✍️ popsáno textem (majitel 23. 11.: na telefonu s povoleným zdrojem se neukáže, nafotit nejde) |
| AP-05 | přepínač „Povolit z tohoto zdroje“ | ✅ 20. 11. 2026 (`APK-T-09-36`, `APK-T-09-36b`) |
| AP-06 | dialog „Nainstalovat tuto aplikaci?“ | ✅ 20. 11. 2026 (`APK-T-09-37`) |
| AP-07 | „Aplikace byla nainstalována“ | ✅ 20. 11. 2026 (`APK-T-09-39`) |
| AP-08 | varování Play Protect | ✅ 20. 11. 2026 (`APK-T-09-38`, `APK-T-09-38b`) |
| AP-09 | Možnosti pro vývojáře → Ladění USB | ✅ 20. 11. 2026 (`AP-09`, `AP-09a`, `AP-09b`) |

Kontakt: lukas@glucobite.app
