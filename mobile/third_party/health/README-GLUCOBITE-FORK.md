# ⭐ `health` — vendorovaný fork GlucoBite (proti upstreamu **13.3.1**)

> ⛔ **Tohle NENÍ upstream balíček.** Je to kopie `health` 13.3.1 z pub.dev
> s **jednou cílenou opravou v Kotlinu** (kapitola 2), **jednou úpravou
> buildu** — migrace na built-in Kotlin, kapitola **2b** (od 9. 9. 2026) — a
> **chybou místo prázdného seznamu při selhání čtení** (kapitola **2c**, od 27. 9. 2026).
> `mobile/pubspec.yaml` ji nasazuje přes `dependency_overrides` → `path: third_party/health`.
> ⛔ Nemazat, nepřepisovat čerstvým upstreamem „aby to bylo aktuální" —
> tím se vrátí pád procesu i s alarmy. Upgrade = **kapitola 4**.
>
> 📌 Sourozenecké soubory: `UPSTREAM-VERSION` (co brána buildu porovnává),
> `glucobite-fork.patch` (strojově aplikovatelný rozdíl proti upstreamu),
> upstream `README.md` / `CHANGELOG.md` / `LICENSE` (nedotčené).

---

## 1. Proč fork existuje (2026-09-09)

Upstream `health` 13.3.1 na Androidu staví coroutine scope jako

```kotlin
scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)   // HealthPlugin.kt:65
```

⛔ **bez `CoroutineExceptionHandler`**, a v `HealthDataOperations.kt` má **sedm**
`scope.launch { … }` **bez jakéhokoli `try/catch`** (`hasPermissions`,
`revokePermissions`, `isHealthDataHistoryAvailable/Authorized`,
`isHealthDataInBackgroundAvailable/Authorized`, `isSkinTemperatureAvailable`).
Výjimka z Health Connectu tam neskončí jako chyba pro Dart — doputuje na
`uncaughtExceptionHandler` hlavního vlákna a **shodí celý proces**. A v tom
samém procesu běží `BackgroundService` s **hypo alarmy** (manifest bez
`android:process`, ⛔ záměrně — viz `docs/CLAUDE-KNOWLEDGE-GOTCHAS.md`,
„Alarmová služba do vlastního OS procesu — ZAMÍTNUTO").

- Hlášené pády přesně na téhle cestě: upstream issues #72 („App crash on
  hasPermissions"), #149. Oprava upstream PR **#508** je otevřená a nesloučená;
  **13.3.2 tenhle soubor nemění** (ověřeno porovnáním archivů 4. 9. 2026).
- Dart `try/catch` to **nechytí** — výjimka vzniká v Kotlinu mimo naše volání.
- Appka už má tři vrstvy obrany v `lib/core/services/health_connect_service.dart`
  (vlastní kanál na oprávnění, HC jen z UI isolate, jistič po pádu). Fork
  odstraňuje **zbytek u zdroje**.

Rozbory: `docs/ROZBOR-HEALTH-CONNECT-FABLE-2026-09-04.md`,
`docs/DEN-2026-09-04-KOMPLETNI-ZAZNAM.md`.

## 2. Co přesně se změnilo (⛔ a nic víc)

Celý rozdíl je v `glucobite-fork.patch` (6 souborů: 5× `android/` + `pubspec.yaml`;
`HealthDataReader.kt` přibyl 27. 9. 2026 — kapitola 2c).
Ochrana alarmů (tahle kapitola):

| Soubor | Změna |
|---|---|
| `android/.../GlucoBiteSafety.kt` | **NOVÝ.** `glucoBiteCoroutineExceptionHandler` (záchytná síť scope: zaloguje, nepadá) + `safeReplyError()` (odpoví Flutteru chybou a ⛔ sama nikdy nevyhodí — `Result.error()` po už odeslané odpovědi hází `IllegalStateException`). |
| `android/.../HealthPlugin.kt` | **1 řádek:** `+ glucoBiteCoroutineExceptionHandler` do scope. |
| `android/.../HealthDataOperations.kt` | **7 těl `scope.launch`** obaleno `try { … } catch (e: Throwable) { safeReplyError(result, "…", e) }`. U `revokePermissions` jen log — upstream tam odpovídá synchronně **mimo** launch a druhá odpověď by vyhodila. |

Build (kapitola 2b, ⛔ nemění chování za běhu):

| Soubor | Změna |
|---|---|
| `android/build.gradle` | **Migrace na built-in Kotlin:** pryč řádek aplikující `kotlin-android` + blok `android.kotlinOptions`; nově `kotlin { compilerOptions { jvmTarget = JVM_11 } }`. `buildscript` (vč. `kotlin_version = '1.9.22'`) beze změny. |
| `pubspec.yaml` | Jen `environment:` → `sdk: ^3.12.0`, `flutter: ">=3.44.0"` (fail-fast na starším Flutteru, kde by Kotlin forku nikdo nepřeložil). `version: 13.3.1` a závislosti beze změny. |

Co se **nemění** (vědomě):
- ⭐ `ios/`, `lib/` (Dart), `README.md`, `CHANGELOG.md`, `LICENSE`,
  `analysis_options.yaml` — **byte-identické** s upstreamem. `pubspec.yaml`
  se liší **jen** v `environment:` (viz tabulka výše).
- Zbylých 18 `scope.launch` (3× `HealthDataOperations`, 2× `HealthDataChanges`,
  6× `HealthDataReader`, 7× `HealthDataWriter`) **už upstream má
  `catch (e: Exception)`** (u `HealthDataReader.getData` od 27. 9. 2026
  `catch (e: Throwable)` + `safeReplyError` — kapitola 2c). Nechávám je být — `Error` (NoSuchMethodError,
  OutOfMemoryError…), který `Exception` nechytí, teď zachytí handler scope.
  Cena: v tom vzácném případě Dart Future visí (appka má timeouty), ⛔ ale
  proces žije. Visící Future ≫ mrtvé alarmy.
- Chování při **úspěchu** je identické — try/catch nemění šťastnou cestu.

Co se z upstreamu **nekopíruje**: `example/` (samostatná Flutter appka s vlastním
pubspec — `flutter analyze` v `mobile/` by v ní nenašel závislosti) a `test/`
(táhne `mockito`, který v `mobile/` není). Ani jedno není potřeba k buildu.
`mobile/analysis_options.yaml` navíc `third_party/**` vylučuje.

## 2b. ⭐ Migrace buildu na built-in Kotlin (2026-09-09)

**Proč.** Upstream `build.gradle` aplikuje Kotlin Gradle Plugin (KGP) sám
(`kotlin-android`). Flutter ≥ 3.44 na to při buildu vypisuje
`WARNING: Your app uses the following plugins that apply Kotlin Gradle Plugin (KGP): … health …`
a **plánuje to změnit v chybu** (Flutter 3.50, flutter/flutter#189235; AGP 10 už
built-in Kotlin nedovolí vypnout). Upstream to neřeší: 13.3.2 má stejný soubor,
PR #518 zavřen nesloučený, issue #506 zavřeno jako *not planned*. U cizích
pluginů čekáme na autory — ⭐ tenhle je náš, tak je hotovo tady.

**Co přesně** (recept z oficiální dokumentace, záložka „Legacy apply":
`docs.flutter.dev/release/breaking-changes/migrate-to-built-in-kotlin/for-plugin-authors`):

1. `android/build.gradle`: pryč řádek aplikující `kotlin-android`, pryč
   `android.kotlinOptions { jvmTarget = '11' }`, nově top-level
   `kotlin { compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_11 } }`.
   ⚠️ **JVM 11 zůstává** (ne 17 z ukázky) — stejné jako upstream a `compileOptions`.
2. `pubspec.yaml`: `environment` → `sdk: ^3.12.0`, `flutter: ">=3.44.0"`.

**Kdo teď Kotlin forku překládá.** Flutter Gradle plugin
(`FlutterPluginUtils.detectApplyingKotlinGradlePlugin`, ověřeno ve zdrojácích
tagů 3.44.0 i 3.47.x): každému pluginu, který KGP ve svém build souboru
**nedeklaruje**, ho aplikuje sám (na AGP < 9 vždy; na AGP 9+ když
`android.builtInKotlin=false`); s built-in Kotlin ho překládá AGP. Root
`mobile/android/build.gradle.kts` má `subprojects { evaluationDependsOn(":app") }`,
takže se to stane **dřív**, než Gradle čte `build.gradle` forku.
⭐ Empirický důkaz, že to v našem buildu funguje: `image_picker_android`
0.8.13+19 v `pubspec.lock` je migrovaný přesně takhle (a s KGP 2.3.20 v
`buildscript` vs. 2.2.20 v appce) a staví se.

**Co to NEMĚNÍ.** Jen *kdo* překládá Kotlin, ne *co* se překládá. Try/catch
i handler z kapitoly 2 jsou v `.kt` souborech, tenhle krok se jich nedotýká.
Brána G6 to nově hlídá jako bod **f)**: `build.gradle` bez aplikace KGP
**a** s `kotlin { compilerOptions`.

🪤 **Past pro komentáře v `build.gradle`:** Flutter detekuje KGP **regexem nad
textem souboru**. Řádek začínající `apply plugin: 'kotlin-android'` (i kdyby
to byl „jen" popis) bere jako aplikaci KGP. Komentář musí začínat `//`.

⚠️ **Neověřeno skutečným Gradle buildem** (sandbox bez Flutter SDK) — první
sestavení APK po téhle změně je ta zkouška. Očekávaný výsledek: build
projde, varování už `health` **nevypisuje** (zbývajících 7 cizích pluginů ano).
Kdyby padl, chyba bude v `third_party/health/android/build.gradle` a nejrychlejší
návrat je `git checkout` toho jednoho souboru + `pubspec.yaml` forku.

Rozbor tří cest a proč zrovna tahle: `docs/ROZBOR-HEALTH-KGP-MIGRACE-2026-09-09.md`.

## 2c. ⭐ Selhání čtení ≠ prázdná data (2026-09-27, balík PA-P2)

| Soubor | Změna |
|---|---|
| `android/.../HealthDataReader.kt` | `getData`: `catch (e: Exception) { … result.success(emptyList()) }` → `catch (e: Throwable) { safeReplyError(result, "getData($dataType)", e) }`. ⛔ Žádný nový `scope.launch` ani `try` — brána G6 dál **25/25**. |

**Proč.** Upstream při výjimce čtení (HC restart, kvóta, `SecurityException`…)
odpovídal **úspěchem s prázdným seznamem**. Dart tak nerozeznal „ten den nic
nebylo" od „čtení spadlo": (a) kroky spadly, tep prošel ⇒ tep jako svědek ⇒
na server odešlo „0 kroků" jako měření; (b) den, kde selhala jen část typů,
vypadal jako úplný a marker doplňování ho přeskočil.

**Kontrakt Kotlin × Dart.** Metoda kanálu `flutter_health` → `getData`:
úspěch = `List<Map>` (beze změny, i prázdný = „opravdu nic" nebo typ bez
oprávnění); selhání = `PlatformException(code: "HEALTH_CONNECT_NATIVE",
message: "getData(<TYP>): <Výjimka>: <zpráva>")`. Dart API forku (`lib/`) se
⛔ nemění — výjimka projde `getHealthDataFromTypes` beze změny a appka ji chytá
per skupina (`health_connect_service.dart` → `_readGroup`).

⚠️ Kdo by fork používal jinde a spoléhal na „nikdy nevyhodí": `getHealthDataFromTypes`
teď při chybě HC **vyhazuje** (jako to dělá upstream na iOS).

## 3. Jak poznat, že fork opravdu běží

1. **Při buildu:** sestavení APK (veřejný postup `docs/navody/apk-sestaveni/NAVOD.md`) musí projít
   bez chyby v `third_party/health`; když spadne, čti kapitolu 5.
2. **V `pubspec.lock`** po `flutter pub get`:
   ```
   health:
     dependency: "direct overridden"
     description:
       path: "third_party/health"
       relative: true
     source: path
   ```
   `source: hosted` = fork **NEběží**.
3. **V logcatu** při chybě HC: tag `FLUTTER_HEALTH::GLUCOBITE`, a Dart dostane
   `PlatformException(HEALTH_CONNECT_NATIVE, …)` místo pádu.

## 4. ⭐⭐ Jak fork ZOPAKOVAT po upgradu upstreamu (krok za krokem)

Předpoklad: chceš `health` X.Y.Z (nová verze). ⛔ Nejdřív se podívej, jestli
upstream PR #508 (nebo ekvivalent) není sloučený — pak fork možná už není
potřeba (kapitola 6). Jinak:

1. **Stáhni archiv a OVĚŘ HASH.** Na Windows (PowerShell):
   ```powershell
   $v = 'X.Y.Z'
   $meta = Invoke-RestMethod "https://pub.dev/api/packages/health/versions/$v"
   Invoke-WebRequest $meta.archive_url -OutFile "$env:TEMP\health-$v.tar.gz"
   (Get-FileHash "$env:TEMP\health-$v.tar.gz" -Algorithm SHA256).Hash.ToLower() -eq $meta.archive_sha256
   ```
   Musí vypsat `True`. (Stejný archiv, který si `flutter pub get` dává do
   `%LOCALAPPDATA%\Pub\Cache\hosted\pub.dev\health-X.Y.Z` — můžeš vzít i ten.)
2. **Rozbal do dočasné složky** (`tar -xzf` funguje i ve Windows 10+).
3. **Smaž starý fork a nakopíruj nový** — jen tyhle položky:
   `android/ ios/ lib/ pubspec.yaml LICENSE README.md CHANGELOG.md analysis_options.yaml`.
   ⛔ Bez `example/` a `test/`.
4. **Aplikuj patch:**
   ```powershell
   cd <složka-repa>\mobile\third_party\health
   git apply --check ..\..\..\..\<cesta k ulozenemu>\glucobite-fork.patch   # nebo: patch -p1 --dry-run < glucobite-fork.patch
   git apply glucobite-fork.patch
   ```
   (Patch si předtím zkopíruj stranou — krok 3 ho smazal spolu se složkou.)
   **Když patch neprojde** (upstream soubory přepsal): udělej to ručně podle
   kapitoly 2 — je to 1 nový soubor + 1 řádek + 7 × `try/catch` (+ kapitola 2c:
   jeden `catch` v `HealthDataReader.getData`). Otevři
   `HealthDataOperations.kt`, najdi každý `scope.launch {` **bez** `try {` na
   dalším řádku a obal ho. Hledej i v ostatních `.kt` — nová verze může mít
   **nová** místa (⚠️ 13.3.2 už má 27 `scope.launch`, ne 25 — +2 v
   `HealthDataWriter.kt`; ověřeno 9. 9. 2026).
   ⭐ Patch od 9. 9. 2026 nese i `android/build.gradle` + `pubspec.yaml`
   (kapitola 2b). Kdyby upstream mezitím sám migroval na built-in Kotlin
   (poznáš: v jeho `build.gradle` není `kotlin-android` a v `pubspec.yaml`
   je `flutter: ">=3.44.0"`), ty dva hunky **přeskoč** — upstream to má.
5. **Zapiš verzi:** `UPSTREAM-VERSION` ← `X.Y.Z`; v `mobile/pubspec.yaml`
   zvedni `health: ^X.Y.Z`; v tomhle README nahoře nahraď 13.3.1.
6. **Přegeneruj patch** (ať příště sedí):
   `diff -ruN <cisty-upstream>/android android > glucobite-fork.patch`
   (Git Bash / WSL; nebo si ho nech vygenerovat).
7. **Ověř pozitivně** (ne „nic nespadlo"): v `HealthPlugin.kt` je
   `glucoBiteCoroutineExceptionHandler`; `Select-String -Path android\src\main\kotlin\cachet\plugins\health\*.kt -Pattern 'scope\.launch \{' -Context 0,1`
   ukazuje u **každého** výskytu `try {` na dalším řádku. A `android/build.gradle`
   **neobsahuje** řádek aplikující `kotlin-android` a **obsahuje**
   `kotlin { compilerOptions` (kapitola 2b; brána G6 bod f).
8. `flutter pub get` → `pubspec.lock` musí mít `source: path` (kapitola 3).
9. Povinný blok + sestavení APK (`docs/navody/apk-sestaveni/NAVOD.md`) musí projít.
10. Záznam do `docs/changelog/CHANGELOG-APK.md` (verze upstreamu + že fork
    zopakován).

## 5. Když brána G6 křičí

| Hláška | Co to znamená | Co udělat |
|---|---|---|
| `dependency_overrides na health CHYBI` | někdo smazal override v pubspec | vrátit blok z kapitoly 2 `pubspec.yaml` (vzor je v gitu) |
| `slozka forku chybi` / `patch ve forku NENI` | složka smazaná nebo přepsaná čistým upstreamem | kapitola 4 |
| `pubspec.yaml chce health ^X, fork je proti 13.3.1` | někdo zvedl verzi v `dependencies:`, fork zůstal starý | buď vrátit `^13.3.1`, nebo zopakovat fork proti X (kapitola 4) |
| `pubspec.lock: health je HOSTED` (po `pub get`) | override se neuplatnil | `flutter pub get` znovu; zkontrolovat, že klíč je opravdu `dependency_overrides` (top-level, ne pod `dependencies`) |
| `android/build.gradle forku NENI migrovany na built-in Kotlin` | `build.gradle` přepsaný čistým upstreamem (nebo někdo vrátil `kotlin-android`) | kapitola 2b — 3 úpravy v `build.gradle`; do té doby se vrátí varování KGP a od Flutteru 3.50 / AGP 10 chyba |

⛔ Brána **neblokuje build** (jen varuje) — je to záměr, ať se dá stavět i
v půlce upgradu. Ale APK s `!!` u G6 **nedávej na cizí telefon**.

## 6. Kdy fork zrušit

Fork má od 9. 9. 2026 **dva nezávislé důvody** a zrušit ho jde, až pominou **oba**:

1. **Alarmy (kapitola 2):** upstream **prokazatelně** (diff zdrojáků, ne
   changelog) obalí všechny `scope.launch` v `HealthDataOperations.kt` do
   `try/catch` **a** přidá `CoroutineExceptionHandler` do scope.
2. **Build (kapitola 2b):** upstream vydá verzi, jejíž `android/build.gradle`
   neaplikuje `kotlin-android` (sleduj carp-dk/carp-health-flutter PR #491 /
   issue #506). ⚠️ Kdyby pominul jen tenhle důvod, fork zůstává kvůli 1.

Pak: smazat `dependency_overrides` blok, smazat `third_party/health`,
odstranit kontrolu forku ze sestavení APK a `third_party/**` z
`analysis_options.yaml`, zapsat do changelogu.

## 7. Jak vznikl (reprodukovatelně)

- 2026-09-09, archiv `https://pub.dev/api/archives/health-13.3.1.tar.gz`,
  SHA-256 `2d9e119f3a1d281139f93149b41032b9f80b759960875bc784c5a25dd3c17524`
  = přesně hodnota v `mobile/pubspec.lock` (byte-identický zdroj).
- Kotlin ověřen `kotlinc 2.1.0`: `GlucoBiteSafety.kt` + celý
  `HealthDataOperations.kt` zkompilovány proti stubům Health Connect API;
  handler behaviorálně otestován (launch s `NoSuchMethodError` i
  `IllegalStateException` → scope žije, proces žije).
- ⚠️ **Neověřeno skutečným Gradle buildem** (sandbox bez Flutteru) — první
  `flutter build apk` po tomhle commitu je ta zkouška. Kdyby Kotlin nešel
  přeložit, chyba bude v `third_party/health/android/...` a je to otázka
  importu/signatury, ne logiky.
- Licence upstreamu (MIT, `LICENSE`) fork dovoluje; copyright hlavička zůstává.
- 2026-09-09 (později týž den), **built-in Kotlin** (kapitola 2b): před
  změnou ověřeno, že čistý archiv 13.3.1 + tehdejší `glucobite-fork.patch`
  dává byte-přesný fork; po změně patch přegenerován
  (`diff -ruN a b` nad `android/` + `pubspec.yaml`) a znovu ověřeno totéž.
  Nový `build.gradle` prohnán **přesným regexem Flutteru** (`kgpRegexGroovy`
  z `FlutterPluginUtils.kt`): `hasKgpPlugin=false`, `hasLibPlugin=true`;
  na upstream souboru `hasKgpPlugin=true`. ⚠️ Gradle build opět neověřen
  (sandbox bez SDK).
