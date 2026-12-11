# 📱 Sestavte si aplikaci GlucoBite (APK pro Android) — veřejný postup

> GlucoBite je aplikace ve vývoji. Sestavujete si ji a používáte na vlastní odpovědnost.
>
> Tenhle návod potřebuje jen veřejné zdroje z tohoto repozitáře a běžné nástroje (Git, Flutter, Android Studio).
> Nepotřebujete žádné skripty autora. Napsáno 5. 11. 2026 podle `mobile/android/app/build.gradle.kts`
> a `glucobite.config.example.json` (ID aplikace doplněno 9. 11. 2026). 11. 11. 2026 postup poprvé prošla zkouška na
> čistých Windows 11; 12. 11. 2026 doplněno podle druhé zkoušky (Windows 11 26H2): pořadí kroků v kapitole 1,
> Command-line Tools, okna, která cestou vyskočí, a co ukáže výpis sestavení. 13. 11. 2026 doplněno podle
> kompletního průchodu od nuly (Flutter 3.44.1 přes SDK archive, past s Javou 25 na adoptium.net, emulátor, změřené
> časy a místo na disku). Obrázky jsou z čistých Windows 11 ve virtuálním počítači (účet `uzivatel`, vymyšlená adresa
> `https://glucobite.xxxx.ts.net`, vymyšlený klíč a hesla).
> Když něco nesedí, napište do Issues.

## 0 · ⚡ Zkráceně

| # | Co | Výsledek |
|---|---|---|
| 1 | Nainstalujte nástroje (Git, Flutter **3.44.1**, Android Studio, Java **21**) | `flutter doctor` bez `[X]` u Androidu |
| 2 | Stáhněte zdroje | složka `glucobite` |
| 3 | Vyplňte `glucobite.config.json` (adresa **vašeho** serveru) | soubor v kořeni repa |
| 4 | Vytvořte **vlastní** podpisový klíč a `mobile/android/key.properties` | `.jks` mimo složku repa |
| 5 | `flutter build apk --release …` | `app-release.apk` |
| 6 | Nainstalujte APK do telefonu a vyzkoušejte alarmy | appka přihlášená k vašemu serveru |

Předpoklady:
- **vlastní server GlucoBite** už běží (postup v `deploy/README.md`);
- počítač s aspoň **8 GB RAM** (16 GB je pohodlnější — s 16 GB si sestavení vzalo až ~13 GB, s 8 GB prošlo taky) a aspoň **50 GB volného místa**
  (nástroje, stahování a sestavení zabraly ve zkoušce asi **48 GB**);
- ⏱️ odhad času: první průchod od nuly zabere asi **2 hodiny** — z toho instalace nástrojů (kapitola 1) asi
  **75 minut** a první sestavení **15–20 minut**. Hlavně se stahuje a čeká; s pomalejším internetem nebo počítačem
  to může být víc.

> 💻 **Na vašem PC to může vypadat jinak.** Zkouška běžela ve **virtuálním počítači**: čistá česká Windows 11 Home,
> 8 jader, 16 GB RAM, rychlý internet, jen Microsoft Defender. Proto:
> - **Časy** berte jako spodní hranici — na běžném notebooku počítejte klidně s **dvojnásobkem** (celkem 2–4 hodiny).
> - **8 GB RAM:** ✅ vyzkoušeno — sestavení prošlo (první asi 11 minut, další asi 5) a Windows nehlásily málo
>   paměti. Rezerva je ale malá: při sestavování zavřete prohlížeč a ⛔ nespouštějte zároveň emulátor.
> - **Windows 10** nebo **anglická Windows:** názvy v Nastavení se liší (např. *Extract All…*, *Environment
>   Variables…*, *Developer Mode*, *Turn Windows features on or off*). Postup je stejný.
> - **Jiný antivirus než Defender** může stahování nebo sestavení zpomalit či zablokovat (`adb.exe`, Gradle).
>   Když soubor zmizí nebo se objeví *Access is denied*, podívejte se do karantény antiviru.
> - **Uživatelské jméno s diakritikou nebo mezerou** (např. `C:\Users\Jiří Dvořák`): Flutter, repo i podpisový klíč
>   dejte do složek s krátkou cestou bez diakritiky a mezer (`C:\develop`, `C:\glucobite`, `C:\glucobite-podpis`) —
>   viz poznámky u kroků níž. ⚠️ To **nestačí** — ještě **před** instalací Android Studia nastavte:
>   1. proměnnou **`PUB_CACHE`** = `C:\pub-cache`: Start › napište `proměnné` › **Upravit proměnné prostředí pro
>      váš účet** (je až dole pod „Nastavení“) › horní část **Nová…** › název `PUB_CACHE`, hodnota `C:\pub-cache`
>      › OK › OK; pak otevřete nové okno PowerShellu;
>
>      ![Start — Upravit proměnné prostředí pro váš účet](obrazky/APK-W-01-30-start-promenne.png)
>      ![Proměnné prostředí — tlačítko Nová… v horní části](obrazky/APK-W-01-31-promenne-prostredi.png)
>      ![Nová uživatelská proměnná PUB_CACHE = C:\pub-cache](obrazky/APK-W-01-32-nova-promenna-pub-cache.png)
>      ![Řádek PUB_CACHE v seznamu › OK](obrazky/APK-W-01-33-pub-cache-v-seznamu.png)
>   2. v průvodci Android Studia **Android SDK Location** = `C:\Android\Sdk` — viz kapitola 1, krok 3
>      (jde to i u volby **Standard**, *Custom* nepotřebujete);
>   3. po průvodci řekněte Flutteru, kde SDK je (sám ho hledá jen v profilu):
>      `flutter config --android-sdk C:\Android\Sdk`.
>
>   Je-li Android Studio už nainstalované se SDK v profilu: zavřete ho, přesuňte složku
>   `%LOCALAPPDATA%\Android\Sdk` do `C:\Android\Sdk`, napište `flutter config --android-sdk C:\Android\Sdk` a
>   v Android Studiu (More Actions › SDK Manager) u *Android SDK Location* klikněte na **Edit** a vyberte novou složku.
>
>   Bez toho sestavení spadne (ověřeno ve zkoušce s účtem `Jiří Dvořák`): `flutter doctor` hlásí
>   `X Android SDK location currently contains spaces…` a build končí `fatal error: cannot open file
>   'C:/Users/Ji…` nebo `ld.lld: error: undefined symbol: operator new`. (Hodinkám jméno s diakritikou nevadí.)
>   Jak to zjistit: v PowerShellu napište `echo $env:USERPROFILE`. Přihlašujete-li se
>   do Windows **Microsoft účtem**, Windows složku obvykle pojmenuje podle začátku e-mailu (bez diakritiky) a nic
>   řešit nemusíte; u **místního účtu** je složka přesně podle jména, které jste zadali.
> - Okna Windows (dotaz „Chcete této aplikaci povolit provádět změny…?“, brána firewall, varování o staženém
>   souboru) se můžou objevit jindy, vypadat jinak nebo nepřijít vůbec. Na účtu bez správcovských práv chce
>   instalace heslo správce.

## 1 · 🧰 Nástroje

Postupujte **v tomto pořadí** — na čistých Windows na něm záleží (bod 4 musí být před prvním spuštěním `flutter`).

0. **PowerShell** — Start › napište `PowerShell` › Windows PowerShell. Řádek začíná `PS C:\…>`
   (často `PS C:\WINDOWS\system32>`, to je v pořádku). Chybové hlášky jsou anglicky — např. dokud Git není
   nainstalovaný, `git --version` napíše `The term 'git' is not recognized…`. Po každé instalaci otevřete **nové**
   okno PowerShellu, jinak nový program nenajde.

   ![Start — vyhledání PowerShellu](obrazky/APK-W-00-01-start-hledat.png)
1. **Git** — <https://git-scm.com/> › **Install for Windows** › **Click here to download**. Výchozí volby
   instalátoru stačí. Po **Finish** se v prohlížeči otevřou poznámky k vydání (Release Notes) — můžete je zavřít.
   💡 Prohlížeč Edge se při úplně prvním spuštění ptá na několik uvítacích obrazovek (přihlášení, sdílení dat) —
   klidně vše odmítněte, nic z toho nepotřebujete.

   ![git-scm.com — stažení Gitu pro Windows](obrazky/APK-W-01-02-git-stahovani.png)
2. **Flutter SDK verze 3.44.1** (stejná verze, se kterou běží CI tohoto repozitáře). Jiná verze může fungovat, ale
   nikdo ji nezkoušel. ⚠️ Web Flutteru nabízí rovnou nejnovější verzi (banner „Flutter 3.50 is live!“) — starší
   verzi najdete jen v archivu:
   - **přímý odkaz:** <https://storage.googleapis.com/flutter_infra_release/releases/stable/windows/flutter_windows_3.44.1-stable.zip>
     (soubor `flutter_windows_3.44.1-stable.zip`, asi **1,9 GB**), nebo
   - klikáním: <https://docs.flutter.dev/install> (stránka „Install and set up Flutter“) › v rámečku „Download and
     install manually“ tlačítko **Download SDK and install** › na stránce „Install Flutter manually“ hned v úvodním
     odstavci odkaz **SDK archive** › **Stable channel** › najděte `3.44.1` (Ctrl+F) › klikněte na ni.
     (Windows je na té stránce už předvybrané, nic dalšího nevolíte.)

   ![Flutter — odkaz SDK archive](obrazky/APK-W-02-02-flutter-web-windows.png)
   ![SDK archive — verze 3.44.1](obrazky/APK-W-02-04-flutter-3441.png)

   ZIP rozbalte (pravým tlačítkem › **Extrahovat vše…**), např. do `C:\Users\<vy>\develop` — rozbalování trvá
   i několik minut. ⚠️ Má-li vaše uživatelské jméno diakritiku nebo mezeru, rozbalte ho do `C:\develop` — Flutter
   cesty s mezerami a zvláštními znaky nepodporuje. Složku `flutter\bin` přidejte do proměnné `Path`:
   **Win+Pause** otevře Nastavení › Systém › O systému › kousek níž **Související odkazy** › **Upřesnit nastavení
   systému** › **Proměnné prostředí…**. (Hledáte-li ve Startu „proměnné prostředí“, první výsledek je „…systému“;
   položka „Upravit proměnné prostředí pro váš účet“ je až dole.) V okně **Path** › **Nový** › vložte cestu
   k `flutter\bin` › **Přesunout nahoru** › OK.

   ![Úprava proměnné Path — nový řádek s flutter\bin](obrazky/APK-W-02-17-presunout-nahoru.png)
3. **Android Studio** (obsahuje Android SDK i Javu `jbr` s nástrojem `keytool`) — <https://developer.android.com/studio>.
   - Průvodce prvním spuštěním: **Standard** (sám nainstaluje i emulátor a systémový obraz, asi 2 GB — nevadí).
     Na stránce licencí stačí přepnout na **Accept**.
   - ⚠️ **Jen pro uživatelské jméno s diakritikou nebo mezerou** (viz úvod): na stránce **SDK Components Setup**
     (po volbě *Standard* › Next) je dole pole **Android SDK Location** s cestou `C:\Users\<vy>\AppData\Local\Android\Sdk`
     a žlutým varováním *Android SDK location should not contain whitespace…*.

     ![SDK Components Setup — výchozí cesta v profilu a varování](obrazky/APK-W-03-16b-sdk-location-vychozi-varovani.png)

     Klikněte na **ikonu složky** vpravo v poli › v okně „Android SDK“ napište do řádku **Složka** `C:\Android\Sdk`
     › **Vybrat složku**. Když Windows napíše *Tato cesta neexistuje*, dejte OK, přejděte do `C:\Android`
     (vytvořte ji, není-li), klikněte na **Nová složka**, pojmenujte ji `Sdk`, Enter › **Vybrat složku**.

     ![Okno Android SDK — do řádku Složka napsáno C:\Android\Sdk](obrazky/APK-W-03-16c-vybrat-slozku-cesta.png)
     ![Tato cesta neexistuje — OK](obrazky/APK-W-03-16d-cesta-neexistuje.png)
     ![Nová složka Sdk v C:\Android](obrazky/APK-W-03-16e-nova-slozka-sdk.png)

     ✅ V poli je `C:\Android\Sdk` a varování zmizelo. Na stránce **Verify Settings** je u *SDK Folder* `C:\Android\Sdk`.
     Ostatní nechte výchozí. (Volba *Custom* má v této verzi stejné stránky jako Standard — nic navíc nenastavíte.)

     ![SDK Location = C:\Android\Sdk, bez varování](obrazky/APK-W-03-16f-sdk-location-c-android.png)
     ![Verify Settings — SDK Folder C:\Android\Sdk](obrazky/APK-W-03-17b-verify-c-android.png)

     Až Android Studio doinstaluje vše níž (Command-line Tools, Android 16), napište v PowerShellu
     `flutter config --android-sdk C:\Android\Sdk` — jinak `flutter doctor` hlásí `X Unable to locate Android SDK.`
     Licence pak kontrolujete v `C:\Android\Sdk\licenses`, ne v `$env:LOCALAPPDATA\…`.

     ![flutter doctor bez nastavení — Unable to locate Android SDK](obrazky/APK-W-01-34-doctor-sdk-nenalezeno.png)
     ![flutter config --android-sdk C:\Android\Sdk](obrazky/APK-W-01-35-flutter-config-android-sdk.png)
     ![flutter doctor — Android toolchain s SDK 36.0.0, bez hlášky o mezerách](obrazky/APK-W-01-36-doctor-c-android-ok.png)
   - ⭐ Pak doplňte **Command-line Tools** (bez nich `flutter doctor` hlásí `X cmdline-tools component is missing.`
     a licence nejdou): úvodní okno › **More Actions** › **SDK Manager** ›
     - karta **SDK Tools** › zaškrtněte **Android SDK Command-line Tools (latest)**;
     - karta **SDK Platforms** › zaškrtněte **Android 16.0 („Baklava“) — API Level 36.0** (pozor, vedle je i 36.1).
       Průvodce Standard už instaluje novější Android 17.0 („CinnamonBun“) API 37.0 — **36.0 je nutné zaškrtnout
       ručně** i tak. Nabídku `Update Available` u Build-Tools nechte být;
     - **OK** › potvrďte › Finish. Stažení trvá asi 2 minuty.

     ![SDK Manager — SDK Tools, Command-line Tools zaškrtnuté](obrazky/APK-W-03-25-sdk-tools-zaskrtnuto.png)
   - **NDK** ani CMake zaškrtávat **nemusíte** — sestavení si potřebnou verzi NDK stáhne samo (zaškrtnutá
     nejnovější verze by se nepoužila a zabrala 2–3 GB).
4. **Jen Windows — před prvním spuštěním `flutter`:**
   - **Vývojářský režim:** Nastavení › Systém › **Upřesnit** › sekce „Pro vývojáře“ › přepínač **Vývojářský
     režim** = Zapnuto › dialog „Chcete zapnout vývojářský režim?“ › **Ano**. Rychleji: v PowerShellu
     ```
     start ms-settings:developers
     ```
     (otevře rovnou stránku Upřesnit). Na Windows 10 je přepínač jinde (Nastavení › Aktualizace a zabezpečení ›
     Pro vývojáře) — příkaz výš ho najde i tam.

     ![Nastavení › Systém › Upřesnit — Vývojářský režim zapnutý](obrazky/APK-W-01-44-dev-mode-zapnuto.png)

     Flutter na Windows potřebuje pro pluginy symbolické odkazy; bez režimu
     `flutter pub get` skončí hláškou *Building with plugins requires symlink support*.
   - **Certifikát pro pub.dev:** čistá Windows ještě nemají kořenový certifikát, který `pub.dev` používá, a Flutter
     si ho sám nestáhne (chyba *Got TLS error trying to find package … at https://pub.dev* a
     *Error (69): Unable to 'pub upgrade' flutter tool. Retrying…* — opakuje se desítky minut). Jednou spusťte
     v PowerShellu:
     ```
     Invoke-WebRequest https://pub.dev -UseBasicParsing | Out-Null
     ```
     ✅ Uvidíte: **nic** — když se nic nevypíše, je to v pořádku. (Otevřít pub.dev v prohlížeči nepomůže.)
5. ⭐ **Java 21 pro sestavení.** Novější Android Studio přibaluje Javu **25** a na ní sestavení projektu spadne
   (Gradle 8.14 na Javě 25 neběží; výpis končí jen `What went wrong: 25.0.x`).
   - Stáhněte **Eclipse Temurin JDK 21 (LTS)**. ⛔ **Pozor na past:** velké tlačítko **Download Temurin** na
     hlavní stránce <https://adoptium.net/> stáhne **JDK 25** — na té sestavení spadne.

     ![⛔ Past: velké tlačítko na adoptium.net stáhne JDK 25](obrazky/APK-W-01-47-temurin-past-jdk25.png)

     Správně: v horním menu **Latest Releases** › tlačítko **JDK 21 - LTS** › u Windows **Download Windows
     package** (`.msi`).

     ![Latest Releases — JDK 21 - LTS](obrazky/APK-W-01-48-temurin-releases.png)
     ![JDK 21 pro Windows — stažení .msi](obrazky/APK-W-01-49-temurin-jdk21.png)

     Rovnou na správnou stránku vede odkaz
     <https://adoptium.net/temurin/releases/?version=21&os=windows&arch=x64&package=jdk> — tam velká karta
     „Download Windows package“ není; v kartě *Windows · Temurin jdk-21…* klikněte na **MSI** (asi 180 MB),
     ⛔ ne na ZIP.

     ![Přímý odkaz — JDK 21 pro Windows, tlačítko MSI](obrazky/APK-W-01-49b-temurin-primy-odkaz.png)

     V instalátoru zaškrtněte souhlas s licencí, jinak nechte výchozí volby.
   - Najděte složku Javy:
     ```
     Get-ChildItem "C:\Program Files\Eclipse Adoptium"
     ```
     ✅ Uvidíte složku `jdk-21…-hotspot` (např. `jdk-21.0.13.9-hotspot`).
   - Řekněte Flutteru, ať ji používá (první spuštění Flutteru trvá pár minut):
     ```
     flutter config --jdk-dir "C:\Program Files\Eclipse Adoptium\<složka jdk-21… z výpisu>"
     ```
     ✅ Uvidíte `Setting "jdk-dir" value to "…"` (ve zkoušce to trvalo asi 80 s).

     ![flutter config --jdk-dir — hotovo](obrazky/APK-W-01-59-jdk-dir.png)
   - Pak otevřete **nové** okno PowerShellu. Máte-li starší Android Studio s Javou 21, tenhle krok nepotřebujete
     (`flutter doctor -v` ukáže verzi Javy u „Android toolchain“).
6. Kontrola:
   ```
   flutter --version
   ```
   ```
   flutter doctor
   ```
   - Při prvním `flutter doctor` vyskočí okno **Zabezpečení Windows** pro `adb` (přístup k síti) — stačí **Zrušit**.
     S jiným firewallem (součást antiviru) může dotaz vypadat jinak nebo nepřijít vůbec — pro sestavení APK
     přístup `adb` k síti potřeba není.
   - ✅ Uvidíte u „Android toolchain“ fajfku, nebo `[!]` jen s řádkem `X Android license status unknown.` — obojí
     je v pořádku, pokud licence existuje (kontrola níž).
   - Červené `[X] Chrome - develop for the web` a `[X] Visual Studio - develop Windows apps` **ignorujte** —
     pro sestavení APK je nepotřebujete. Jinou červenou u Androidu opravte podle rady, kterou `flutter doctor` vypíše.

     ![flutter doctor — Android toolchain s licencí, Chrome a Visual Studio červeně](obrazky/APK-W-01-62-flutter-doctor.png)
   - **Licence Androidu:** přijal je průvodce Android Studia (krok 3). Kontrola:
     ```
     Get-ChildItem $env:LOCALAPPDATA\Android\Sdk\licenses
     ```
     ✅ Uvidíte soubor `android-sdk-license`. Pak `[!] Android license status unknown` klidně ignorujte.
     Když spustíte `flutter doctor --android-licenses`, novější nástroje vypíšou
     `WARNING: The SDK Manager CLI tool (sdkmanager) is deprecated…` a pak
     `Warning: The --licenses option is no longer needed.` — to je v pořádku, na nic se neptají a nic nepište.

> 💡 **Když se příkaz zasekne:** Ctrl+C. Windows se anglicky zeptají `Terminate batch job (Y/N)?` — napište `Y`
> a Enter (české `a` nefunguje). Nebo okno zavřete a otevřete nové.

## 2 · 📥 Zdroje

```
git clone https://github.com/glucobite/glucobite.git
```
```
cd glucobite
```

💡 Repo se stáhne do složky, ve které PowerShell právě je (ve zkoušce `C:\Users\uzivatel\glucobite`). ⚠️ Má-li
vaše uživatelské jméno diakritiku nebo mezeru, napište nejdřív `cd C:\` — repo pak bude v `C:\glucobite`.
Sestavení Androidu (Gradle) cestu projektu s diakritikou na Windows nemá rádo a obvykle selže.

💡 Ve zkoušce na čistých Windows se repo ještě klonovalo z balíčku (`git clone -b main glucobite.bundle glucobite`),
protože GitHub repozitář ještě nebyl veřejný — obrázky kapitoly 2 proto ukazují balíček. Po zveřejnění platí příkaz výš.

## 3 · 📄 Konfigurace `glucobite.config.json`

1. Zkopírujte vzor `glucobite.config.example.json` na `glucobite.config.json` (v kořeni repa, vedle `README.md`).
2. Vyplňte:

| Klíč | Povinný | Co tam patří |
|---|---|---|
| `GB_CONFIG_VERSION` | ✅ | vždy `"1"` |
| `GB_API_BASE_URL` | ✅ | adresa **vašeho** serveru: `https://host` nebo `https://host:port` — ⛔ `http://`, ⛔ cesta, ⛔ `/` na konci, ⛔ vzorová `https://glucobite.example` |
| `GB_SYAI_SIGNER_SHA256` | ➖ | otisk podpisu oficiální appky Syai, pokud ho znáte; prázdné = appka si ho uloží z první přijaté hodnoty |
| `GB_APPLICATION_ID` | ➖ | ⭐ **nechte prázdné** — ID aplikace se samo spočítá z **vašeho** podpisového klíče (kapitola 4). Vlastní ID jen když víte proč (např. `org.example.glucobite`). ⛔ U už nainstalované appky neměňte (jiné ID = jiná appka) |

- ⭐ Soubor obsahuje **jen adresu**, žádná hesla ani klíče. Je v `.gitignore`.
- Plochý JSON, jen řetězce. Neplatné **ID** nebo poškozený JSON ⇒ build se sám zastaví s vysvětlením.
- ⚠️ Neplatnou **adresu** build jen **varuje** (řádek `glucobite.config.json: GB_API_BASE_URL …` ve výpisu) a pokračuje — appka pak takovou adresu sama odmítne a k serveru se nepřipojí, dokud ji v přihlášení nezadáte ručně. Vzorovou `https://glucobite.example` build **nehlásí** vůbec. Výpis buildu i adresu v souboru proto zkontrolujte.

## 4 · 🔑 Vlastní podpis

Android podle podpisu pozná, že aktualizace je od stejného autora. Podepisujete **vlastním** klíčem.

1. Složka pro klíč **mimo** složku repa, např. `C:\Users\<vy>\glucobite-podpis` (Windows) nebo `~/glucobite-podpis`.
   ⚠️ Má-li vaše uživatelské jméno diakritiku, použijte `C:\glucobite-podpis` — sestavení čte `key.properties`
   (krok 3) bez podpory diakritiky, takže cestu s `á`, `š`… by nenašlo. Ze stejného důvodu volte heslo **bez
   diakritiky**. Obsahuje-li cesta mezeru, dejte ji v příkazu `keytool` do uvozovek.
2. Klíč (`keytool` je v Android Studiu, složka `jbr/bin` — na Windows celou cestou
   `& "C:\Program Files\Android\Android Studio\jbr\bin\keytool.exe" …`; je i v Javě 21 z kapitoly 1):
   ```
   keytool -genkeypair -v -keystore <složka>/glucobite-release.jks -keyalg RSA -keysize 4096 -validity 10000 -alias glucobite
   ```
   ⛔ Heslo do příkazu **nepište** — `keytool` se na něj zeptá sám (`Enter keystore password:`, pak znovu).
   - Další otázky (jméno, organizace, město…) končí `[Unknown]:` — vyplňte, co chcete, nebo jen Enter.
     Kód země dvěma písmeny, např. `CZ`.
   - Poslední otázka `Is CN=… correct?` má výchozí odpověď `[no]:` ⇒ napište **`yes`** a Enter.
   - Na zvláštní heslo klíče se `keytool` neptá — heslo klíče je stejné jako heslo úložiště.
   - ✅ Uvidíte `Generating 4096-bit RSA key pair …` a `[Storing …glucobite-release.jks]`.

     ![keytool — klíč uložený](obrazky/APK-W-06-08-keytool-storing.png)
   - **Jiná cesta klikáním v Android Studiu:** otevřete složku `mobile\android` (Open › Select Folder) a cestou
     odpovězte na okna:
     - „Trust and Open Project“ — políčko o výjimkách Microsoft Defenderu odškrtněte (pak se dotaz Windows na
       výjimky vůbec neobjeví; kdyby ano, **Ne**) › **Trust Project**;
     - „Gradle 8.14 is incompatible with the Gradle JVM version 25“ › **Use JVM 21** (nabídne se, až když je
       nainstalovaná Java 21 z kapitoly 1);
     - „Sign in to Android Studio“ › **Skip for now**;
     - první načtení projektu na čistém počítači trvá i **přes 20 minut**;
     - bubliny „Project update recommended … Start AGP Upgrade Assistant“ a „Migrate to Gradle Daemon toolchain“
       **ignorujte** (nic neaktualizujte).

     Pak ☰ › **Build** › **Generate Signed App Bundle or APK…** › **APK** › Next › **Create new…** — vyplňte cestu,
     hesla a údaje. ⚠️ Pole **Alias** je předvyplněné `key0` ⇒ přepište ho na **`glucobite`** (nebo stejný alias
     napište do `keyAlias` níž). OK › pak průvodce **Cancel** (sestavujete příkazem v kapitole 5). Klíč z Android
     Studia má RSA 2048, z `keytool` RSA 4096 — fungují oba.
3. Soubor `mobile/android/key.properties` (je v `.gitignore`, ⛔ nikdy do gitu):
   ```properties
   storeFile=<celá cesta k glucobite-release.jks, s lomítky />
   storePassword=<heslo z kroku 2>
   keyAlias=glucobite
   keyPassword=<heslo z kroku 2 — u keytool stejné jako storePassword>
   ```
   Kontrola, že ho git nevidí:
   ```
   git check-ignore -v mobile/android/key.properties
   ```
   ✅ Vypíše řádek z `.gitignore`. Prázdný výstup = ⛔ stop, soubor by šel do gitu.

   ![key.properties v Poznámkovém bloku (hesla zakrytá)](obrazky/APK-W-06-10-key-properties.png)
4. 💾 Klíč **i** hesla zálohujte na dvě bezpečná místa. Ztráta = žádná další aktualizace přes nainstalovanou appku
   (jen odinstalace a nová instalace — lokální data v telefonu se smažou; data na serveru zůstanou).

Bez `key.properties` se release build **záměrně zastaví** (žádné tiché podepsání ladicím klíčem).

### 🆔 ID aplikace se odvodí z klíče

- Necháte-li `GB_APPLICATION_ID` prázdné, build si ID spočítá sám: `app.glucobite.k` + prvních **12 znaků** otisku
  SHA-256 certifikátu vašeho klíče (malá písmena, bez dvojteček). Příklad (vymyšlený): otisk
  `AB:CD:EF:01:23:45:…` ⇒ `app.glucobite.kabcdef012345`. Každý, kdo si appku sestaví, má tak **vlastní** ID — nic nevyplňujete a účet nikde
  nepotřebujete. Logika je v `mobile/android/gradle/gb-application-id.gradle`.
- ID autora projektu release build **odmítne** (každý má mít vlastní appku, ne stejnou jako autor).
- ⚠️ **Nový klíč = nové ID = druhá appka vedle staré.** Android ji nainstaluje **vedle** původní, bez jejích
  místních dat (přihlášení, nastavení alarmů). ⇒ **Starou appku odinstalujte**, jinak budou běžet dvě a obě
  můžou hlásit alarmy (ta stará podle starých údajů). Po změně ID je potřeba znovu povolit i Health Connect
  (Android bere novou appku jako jinou).
- 💾 Proto klíč **i** hesla zálohujte (bod 4 výš) — se stejným klíčem dostanete vždy stejné ID a aktualizace projde.

## 5 · 🏗️ Sestavení

```
cd mobile
```
```
flutter pub get --enforce-lockfile
```
```
flutter build apk --release --dart-define-from-file=../glucobite.config.json
```

- `--enforce-lockfile` = použijí se přesně verze knihoven z `pubspec.lock` (stejné jako v CI).
- ⏱️ `flutter pub get` trvá asi minutu. První sestavení na čistém počítači trvá **15–20 minut** (ve zkoušce
  15 min 53 s), další asi **5 minut**. Paměť: špička kolem 12–13 GB — proto doporučujeme 16 GB RAM.
- 🆕 **S procenty (doporučeno):** místo dvou příkazů výš spusťte z kořene repa
  `powershell -ExecutionPolicy Bypass -File .\scripts\sestav-apk.ps1` — udělá totéž a ukazuje pruh průběhu
  nahoře v okně a každou minutu řádek *„… 4 min, asi 37 %“*. Při prvním sestavení jsou procenta jen odhad
  (*„asi“*); prvních pár minut může stát na 0 %, než si Gradle stáhne nástroje. Od druhého sestavení jsou přesná.
  ✅ Ve zkoušce 16. 11. 2026: první sestavení 12 min, další 3 min; „HOTOVO“ se vypíše do půl minuty od vzniku APK.

  ![Skript sestav-apk.ps1 — začátek, Gradle se připravuje](obrazky/APK-W-05-50-sestav-apk-pruh-start.png)
  ![Skript sestav-apk.ps1 — pruh průběhu v procentech](obrazky/APK-W-05-51-sestav-apk-prubeh-procenta.png)
  ![Skript sestav-apk.ps1 — HOTOVO](obrazky/APK-W-05-52-sestav-apk-hotovo.png)
  ![Skript sestav-apk.ps1 — druhé sestavení, přesná procenta](obrazky/APK-W-05-53-sestav-apk-teple-hotovo.png)
- Když se objeví červené **BUILD FAILED**, ale okno dál běží, Flutter to zkouší znovu — počkejte. Skončí-li skript
  **STOP**, zkontrolujte internet a spusťte ho znovu.
- 🕐 **Nezasekne se to, jen to trvá.** Procenta sestavení neukazuje: řádek `Running Gradle task 'assembleRelease'...`
  může stát i desítky minut a na konci se jen točí znak. Okno nezavírejte. Že počítač pracuje, poznáte ve Správci
  úloh (Ctrl+Shift+Esc): procesor je vytížený a nahoře je *OpenJDK Platform binary* (Java).
- Při prvním sestavení Gradle vypisuje dlouhé bloky `Checking the license for package …` / `Installing …` —
  sám si stahuje NDK (28.2 a 27.0), CMake 3.22.1, Build-Tools 35 a Platform 34 a 35. To je v pořádku.
- Tyto hlášky (ve Windows Terminálu **červeně**, jinde žlutě) **ignorujte**, sestavení nevadí:
  - `Please migrate your app to Built-in Kotlin…`
  - `…plugins that apply Kotlin Gradle Plugin (KGP): device_info_plus, nfc_manager, package_info_plus, share_plus, …`
    (seznam pluginů může být delší)
  - `Warning: SDK processing. This version only understands SDK XML versions up to 3…`
  - těsně před koncem i několikrát za sebou `warning: [options] source value 8 is obsolete…`,
    `warning: [options] target value 8 is obsolete…`, `… use -Xlint:-options.`, `3 warnings`
  - `Note: Some input files use or override a deprecated API.` a `Note: Recompile with -Xlint:deprecation for details.`
- ✅ Uvidíte na konci `√ Built build\app\outputs\flutter-apk\app-release.apk (…MB)` (Windows; na Linuxu/macOS
  s lomítky `/`).

  ![Konec sestavení — Built app-release.apk](obrazky/APK-W-07-30-built-apk.png)
- 🆔 **ID aplikace** ukáže i běžný výpis — řádek
  `GlucoBite: ID aplikace app.glucobite.k… (odvozeno z podpisoveho klice; otisk SHA-256 …)` kousek po startu
  sestavení. ⭐ Hlavní cesta před instalací serveru zůstává výpočet z klíče (potřebujete ho dřív, než se appka
  přihlásí):
  ```
  keytool -list -v -keystore <složka>/glucobite-release.jks -alias glucobite
  ```
  Řádek `SHA256:` ⇒ ID = `app.glucobite.k` + prvních **12 znaků** otisku malými písmeny bez dvojteček
  (vymyšlený příklad: `SHA256: AB:CD:EF:01:23:45:…` ⇒ `app.glucobite.kabcdef012345`).

  ![keytool -list -v — řádek SHA256](obrazky/APK-W-07-33-keytool-list-sha256.png)

  Po přihlášení k serveru ho
  ukáže i appka: **Nastavení › O aplikaci** (řádek „ID aplikace a otisk podpisu“) — před přihlášením appka
  ukáže jen obrazovku Přihlášení.
  Když se sestavení zastaví a ve výpisu je řádek `RUN9-APP-ID: …`, říká proč (klíč nejde přečíst / ID autora
  projektu).
- Otisk souboru pro vlastní evidenci (Windows / Linux):
  ```
  certutil -hashfile build\app\outputs\flutter-apk\app-release.apk SHA256
  ```
  ```
  sha256sum build/app/outputs/flutter-apk/app-release.apk
  ```

## 6 · 📲 Instalace a kontrola

1. **Přes Google Disk** (bez kabelu; Google účet máte s telefonem s Androidem tak jako tak):
   **a) V počítači — nahrát APK na Disk** (snímky z Edge ve Windows 11):
   - Do adresního řádku napište `drive.google.com` › Enter. Bez přihlášení Disk rovnou chce **přihlášení**: e-mail ›
     **Další** › heslo › **Další**. Dál pokračujte podle pokynů Googlu — každý účet je jiný (potvrzení *Ano*
     v telefonu, kód, SMS…). Použijte **stejný Google účet jako v telefonu**.
     ![Edge — adresa drive.google.com](obrazky/APK-W-09-01-edge-adresa-disku.png)
     ![Přihlášení k Disku Google — e-mail](obrazky/APK-W-09-02-disk-uvodni-stranka.png)
     ![Přihlášení — heslo](obrazky/APK-W-09-04-prihlaseni-heslo.png)
     ![Dvoufázové ověření — potvrzení v telefonu](obrazky/APK-W-09-07-dvoufazove-telefon.png)
   - Edge se zeptá **„Uložit vaše heslo?“** — na svém počítači jak chcete, na cizím **Teď ne**. Po přihlášení může
     vyskočit **„Vyberte si Chrome“** › **Neměnit**.
     ![Disk po přihlášení — nabídka Chrome, Neměnit](obrazky/APK-W-09-08-disk-chrome-nabidka.png)
   - Vlevo nahoře **+ Přidat** › **Nová složka** › název `GlucoBite APK` › **Vytvořit**. Složka se sama neotevře:
     vlevo **Můj disk** › dvojklikem otevřete **GlucoBite APK**.
     ![+ Přidat — Nová složka](obrazky/APK-W-09-11-pridat-nabidka.png)
     ![Nová složka GlucoBite APK](obrazky/APK-W-09-12-nova-slozka-nazev.png)
     ![Otevřená prázdná složka GlucoBite APK](obrazky/APK-W-09-14-slozka-otevrena-prazdna.png)
   - Ve složce **+ Přidat** › **Nahrání souboru** › v okně *Otevřít* vložte do adresního řádku cestu ke složce
     `…\glucobite\mobile\build\app\outputs\flutter-apk` › vyberte **`app-release.apk`** › **Otevřít**.
     ![+ Přidat — Nahrání souboru](obrazky/APK-W-09-15-pridat-nahrani-souboru.png)
     ![Okno Otevřít — cesta ke složce flutter-apk](obrazky/APK-W-09-17-otevrit-cesta.png)
     ![Vybraný soubor app-release.apk](obrazky/APK-W-09-18-otevrit-app-release.png)
   - Vpravo dole běží **Nahrávání 1 položky** (soubor má přes 100 MB; s pomalým internetem klidně několik minut) ›
     ✅ **1 nahrávání bylo dokončeno**.
     ![Průběh nahrávání](obrazky/APK-W-09-19-nahravani-prubeh.png)
     ![Nahráno — soubor ve složce GlucoBite APK](obrazky/APK-W-09-20-nahrano.png)

   **b) V telefonu — stáhnout a nainstalovat** (snímky z telefonu Samsung s One UI; u jiných výrobců a verzí Androidu
   se názvy tlačítek můžou trochu lišit):
   - Otevřete aplikaci **Disk** (Google Drive) › dole **Soubory** › **Můj disk** › složka **GlucoBite APK**.
     ![Disk v telefonu — složka GlucoBite APK (ostatní soubory zakryté)](obrazky/APK-T-09-30-disk-slozka.png)
     ![Ve složce je soubor app-release.apk](obrazky/APK-T-09-31-slozka-apk.png)
   - U souboru `app-release.apk` klepněte na **⋮** › **Stáhnout**. Disk ohlásí *„Stáhne se 1 položka“*.
     ![Nabídka ⋮ u souboru — Stáhnout](obrazky/APK-T-09-32-nabidka-stahnout.png)
     ![Stáhne se 1 položka](obrazky/APK-T-09-33-stahne-se-polozka.png)
   - ℹ️ U souboru nad 100 MB může Google upozornit: *„U souboru se nepodařilo provést antivirovou kontrolu …“* —
     u vlastního APK je to v pořádku › **Přesto stáhnout**. (Snímek je z počítače; v telefonu se to ukázat nemusí.)
     ![Varování o antivirové kontrole u velkého souboru](obrazky/APK-W-09-22-stahnout-varovani.png)
   - Po stažení přijde oznámení **Byl stažen 1 soubor** › **Najít soubor**. Když se telefon zeptá, čím akci dokončit,
     zvolte správce souborů (u Samsungu **Moje soubory**, jinde **Soubory**) › **Pouze jednou**. Ve složce
     **Stažené** klepněte na nejnovější `app-release….apk` (číslo v závorce přidá telefon, když stahujete víckrát).
     ![Oznámení Byl stažen 1 soubor — Najít soubor](obrazky/APK-T-09-34-oznameni-stazeno.png)
     ![Dokončit akci pomocí — Moje soubory](obrazky/APK-T-09-34b-dokoncit-akci-pomoci.png)
     ![Složka Stažené se staženým APK](obrazky/APK-T-09-34c-moje-soubory-stazene.png)
   - Android napoprvé řekne, že z tohoto zdroje instalovat nesmí › **Nastavení** › zapněte **Povolit z tohoto
     zdroje** › zpět. Povolení platí jen pro aplikaci, ze které APK otevíráte (tady **Moje soubory**, případně
     **Disk**). Ručně ho najdete, když v Nastavení vyhledáte *instalace neznámých aplikací*. Po instalaci ho můžete
     zase vypnout.
     ![Hledání v Nastavení — Instalace neznámých aplikací](obrazky/APK-T-09-36a-hledat-instalace.png)
     ![Instalace neznámých aplikací — povolený zdroj](obrazky/APK-T-09-36-instalace-neznamych-aplikaci.png)
     ![Povolený zdroj Moje soubory](obrazky/APK-T-09-36b-moje-soubory-povoleno.png)
   - **Nainstalovat tuto aplikaci?** › **Instalovat**.
     ![Nainstalovat tuto aplikaci? — Instalovat](obrazky/APK-T-09-37-nainstalovat.png)
   - **Google Play Protect** napíše *„Aplikace byla za účelem ochrany zařízení zablokována“* — appku, kterou jste si
     sestavili sami, Play Protect ještě neviděl, je to běžné. Zkontrolujte, že instalujete svůj soubor, klepněte na
     **Další podrobnosti** › **Přesto nainstalovat**. ⚠️ Tlačítko **Rozumím** instalaci zruší (*„Aplikace není
     nainstalována“*) — pak APK otevřete znovu.
     ![Play Protect — Aplikace byla zablokována](obrazky/APK-T-09-38-play-protect-zablokovano.png)
     ![Play Protect — Další podrobnosti, Přesto nainstalovat](obrazky/APK-T-09-38b-play-protect-presto-nainstalovat.png)
     ![Po klepnutí na Rozumím — Aplikace není nainstalována](obrazky/APK-T-09-38c-rozumim-nenainstalovano.png)
   - Telefony Samsung: když je zapnuté **Automatické blokování**, objeví se *„Neznámá aplikace je blokována“*. Na dobu
     instalace ho vypněte: **Nastavení › Zabezpečení a soukromí › Automatické blokování** › vypnout. Telefon se zeptá
     *„Zapnout znovu za 30 minut?“* › **OK** — ochrana se pak sama zapne zpět.
     ![Neznámá aplikace je blokována (Automatické blokování)](obrazky/APK-T-09-41-automaticke-blokovani-hlaska.png)
     ![Zabezpečení a soukromí — Automatické blokování](obrazky/APK-T-09-42-zabezpeceni-automaticke-blokovani.png)
     ![Zapnout znovu za 30 minut? — OK](obrazky/APK-T-09-43-automaticke-blokovani-vypnout.png)
   - ✅ **Aplikace byla nainstalována** › **Otevřít**. Appka začne přihlášením (adresa serveru je na snímku zakrytá).
     ![Aplikace byla nainstalována — Otevřít](obrazky/APK-T-09-39-nainstalovano-otevrit.png)
     ![První obrazovka GlucoBite — Přihlášení](obrazky/APK-T-09-40-prihlaseni.png)
   - ⚠️ Odkaz na soubor **nesdílejte** — v APK je adresa vašeho serveru. Nová verze: nahrajte nový soubor a starý
     na Disku smažte, ať si je nespletete.
   - Jde to i kabelem (v telefonu zvolte *Přenos souborů* a APK zkopírujte do složky `Download`) — vyberte si, co je vám
     pohodlnější.
2. Přihlaste se ke **svému** serveru (adresa z kroku 3).
3. ⭐ **Vyzkoušejte alarmy** (nízká glykémie) podle návodu k aplikaci `docs/navody/aplikace/README.md` — dřív, než
   na ně začnete spoléhat. Aplikace nenahrazuje lékaře ani vlastní kontrolu glykémie.
4. Odkaz na obnovu hesla otevře appku jen tehdy, když váš server vrací `/.well-known/assetlinks.json` s **vaším**
   ID aplikace a otiskem **vašeho** klíče (krok instalace serveru, `deploy/README.md`; vzor
   `deploy/assetlinks.json.template`). ⭐ Po přihlášení **appka ukáže svoje ID i otisk** v **Nastavení › O aplikaci** (řádek
   „ID aplikace a otisk podpisu“, klepnutím se zkopíruje); instalace serveru ho použije. Před přihlášením totéž z klíče v počítači:
   ```
   keytool -list -v -keystore <složka>/glucobite-release.jks -alias glucobite
   ```
   (řádek `SHA256:`; otisk není tajemství, heslo ano). Bez toho se token z e-mailu zadá ručně.

### 6a · 🖥️ Volitelně: vyzkoušet APK v emulátoru (bez telefonu)

Jen pro první pohled, jestli se appka spustí. ⛔ Alarmy zkoušejte na skutečném telefonu.

1. Android Studio › úvodní okno › **More Actions** › **Virtual Device Manager** › u připraveného telefonu
   (např. `Medium Phone API 37.0`, vytvořil ho průvodce Standard) klikněte na ▷ (spustit).

   ![Virtual Device Manager](obrazky/APK-W-08-01-virtual-device-manager.png)
   ![Spuštění virtuálního telefonu](obrazky/APK-W-08-02-device-manager-spustit.png)
2. Může vyskočit okno **Compatibility Warnings** s `Suggested minimum system RAM …` — emulátor chce hodně paměti
   (ideálně víc než 16 GB). Klikněte **OK**. *(Na obrázku je `available: 16382 MiB` z virtuálního počítače;
   s 32 GB RAM okno nejspíš nevyskočí.)* ✅ S **8 GB** emulátor funguje: první spuštění asi 2 minuty, appka se
   otevře za 3–4 s. ⛔ Jen **nesestavujte zároveň APK** — paměť dojde a emulátor ukáže *System UI isn't responding*
   (klikněte **Wait**, po sestavení se vzpamatuje).

   ![Varování emulátoru o paměti RAM](obrazky/APK-W-08-03-emulator-varovani-ram.png)
3. ⚠️ Když emulátor hlásí `Android Emulator hypervisor driver is not installed on this machine`, chybí funkce Windows
   **Platforma hypervisoru Windows** (anglicky *Windows Hypervisor Platform*): Start › napište `funkce` › **Zapnout
   nebo vypnout funkce systému Windows** (Ovládací panel) › zaškrtněte **Platforma hypervisoru Windows** — ⛔ ne
   podobnou **Platforma pro virtuální počítače** hned pod ní › OK › **restartujte** počítač.
   Tahle funkce je i ve **Windows Home** (zkouška běžela na Home), nic nerozbije a dá se zase vypnout. Bez té hlášky
   ji nezapínejte — není potřeba.
   Odhad: s touhle odbočkou zabere emulátor asi půl hodiny navíc, bez ní pár minut.

   💻 **Na vašem PC to může vypadat jinak:** zkouška běžela ve virtuálním počítači (emulátor tam běží „virtuál ve
   virtuálu“). Na běžném PC se tahle hláška nemusí objevit vůbec. **Když emulátor nenaběhne s jinou hláškou**
   (o virtualizaci nebo akceleraci, *VT-x*, *SVM*): Správce úloh (Ctrl+Shift+Esc) › **Výkon** › **Procesor** › řádek
   **Virtualizace**. Je-li *Zakázáno*, je potřeba ji zapnout v BIOSu/UEFI počítače (Intel VT-x, AMD SVM / AMD-V) —
   postup se liší podle výrobce. Emulátor je jen volitelný; APK se dá vyzkoušet i rovnou v telefonu.

   ![Start — „funkce“ › Zapnout nebo vypnout funkce systému Windows](obrazky/APK-W-08-03b-start-funkce.png)
   ![Funkce systému Windows — Platforma hypervisoru Windows zaškrtnutá](obrazky/APK-W-08-03c-platforma-hypervisoru.png)
4. Instalace: přetáhněte `app-release.apk` z Průzkumníka (`mobile\build\app\outputs\flutter-apk\`) myší na okno
   emulátoru.

   ![Přetažení APK na emulátor](obrazky/APK-W-08-04-pretahnout-apk.png)

   Když přetažení nejde (ve zkoušce ve virtuálním počítači nešlo), nainstalujte APK příkazem ve složce `mobile`
   (emulátor musí běžet):
   ```
   & "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install build\app\outputs\flutter-apk\app-release.apk
   ```
   ✅ Uvidíte `Success`.
5. ✅ Uvidíte ikonu GlucoBite mezi aplikacemi; po otevření obrazovku **Přihlášení** s adresou vašeho serveru.

   ![Ikona appky v emulátoru](obrazky/APK-W-08-05-ikona-appky.png)
   ![Obrazovka Přihlášení](obrazky/APK-W-08-06-appka-prihlaseni.png)

## 🪤 Pasti

- **Aktualizace:** vždy stejný klíč a stejné `GB_APPLICATION_ID` (prázdné zůstává prázdné). Jiný klíč ⇒ jiné ID ⇒
  nová appka **vedle** staré (staré odinstalovat, jinak dvojí alarmy); s vyplněným vlastním ID Android aktualizaci
  odmítne.
- **`pubspec.lock` se změnil** po `flutter pub get` bez `--enforce-lockfile` ⇒ vraťte ho (`git checkout -- pubspec.lock`).
- **Adresa serveru z domácí sítě** (IP, `.local`) z mobilních dat nefunguje — server musí mít platný certifikát a
  být dosažitelný z telefonu.
- Hodinky Garmin: samostatné repo `glucobite-garmin` a jeho návod.
