import java.util.Properties
import java.io.FileInputStream

plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// M137: Load release signing config from key.properties (if present).
// key.properties is in .gitignore — NEVER committed to git.
// AUD8-023: Without it, release builds FAIL FAST (see the guard below the
// android {} block). Dřív tiše spadly na debug klíč → „release" APK s debug
// certifikátem, který nejde nainstalovat přes existující produkční instalaci.
val keystorePropertiesFile = rootProject.file("key.properties")
val keystoreProperties = Properties()
val hasKeystore = keystorePropertiesFile.exists()
if (hasKeystore) {
    keystoreProperties.load(FileInputStream(keystorePropertiesFile))
}

// VV-B8 + VV-B5 (28. 10. 2026, majitel rozhodl 20. 10.): applicationId a host
// App Linku z glucobite.config.json v KORENI repa (mimo git; vzor
// glucobite.config.example.json). Soubor se jen CTE - zadne tajemstvi v nem
// neni (adresa serveru + volitelne ID aplikace).
//   GB_APPLICATION_ID  volitelny. RUN9-APP-ID varianta D (majitel 9. 11. 2026):
//                      chybi / prazdny => ID ODVOZENE z otisku podpisoveho
//                      klice app.glucobite.k<12 hex> (kazdy stavitel vlastni).
//                      Logika + straze: android/gradle/gb-application-id.gradle.
//                      Neplatny tvar => build ZASTAVI.
//                      namespace ani Kotlin package se NEMENI.
//   GB_API_BASE_URL    host => App Link /reset-password (manifestPlaceholders
//                      "gbAppLinkHost"). Bez souboru / bez platne https adresy
//                      => NEUTRALNI host "glucobite.example" (+ varovani).
//   A2 / VV-B5 (29. 10. 2026): drive byla zaloha domena majitele - ta do
//   verejneho repa nepatri. Release build (mobile/build-apk.ps1) bez platneho
//   GB_API_BASE_URL ZASTAVI (stejny tvar https://host[:port]), takze release
//   bere host VZDY z konfigurace => pro majitele beze zmeny. Zaloha plati jen
//   pro debug / zkusebni buildy; App Link na glucobite.example se neoveri
//   (zadny assetlinks.json) => reset hesla tam vede pres glucobite:// .
// RUN9-APP-ID: skript je v GROOVY (android/gradle/gb-application-id.gradle).
// Aplikovany Kotlin skript (*.gradle.kts) shazuje Android lint
// (lintVitalAnalyzeRelease: "Cannot find a KaModule for the VirtualFile" - chyba
// samotneho lintu, at skript lezi kdekoli) - 11. 11. 2026 to shodilo release
// 1.45.0+59. NEVRACET na .kts.
apply(from = "../gradle/gb-application-id.gradle")
val gbApplicationId: String = extra["gbApplicationId"] as String
val gbVychoziAppLinkHost = "glucobite.example"
val gbConfigFile = rootProject.file("../../glucobite.config.json")
val gbConfig: Map<*, *> = if (gbConfigFile.exists()) {
    try {
        groovy.json.JsonSlurper().parse(gbConfigFile) as? Map<*, *> ?: emptyMap<Any, Any>()
    } catch (e: Exception) {
        throw GradleException(
            "glucobite.config.json neni platny JSON (${e.message}). " +
                "Oprav ho podle glucobite.config.example.json."
        )
    }
} else {
    emptyMap<Any, Any>()
}
val gbAppLinkHost: String = run {
    val url = (gbConfig["GB_API_BASE_URL"] as? String)?.trim().orEmpty()
    val m = Regex("^https://([A-Za-z0-9.-]+)(:[0-9]{1,5})?$").find(url)
    if (m == null) {
        logger.warn(
            "glucobite.config.json: GB_API_BASE_URL chybi nebo neni https://host - " +
                "App Link /reset-password zustava na $gbVychoziAppLinkHost."
        )
        gbVychoziAppLinkHost
    } else {
        m.groupValues[1].lowercase()
    }
}

android {
    namespace = "com.glucobite.mobile"
    // M135: Health Connect + other plugins require compileSdk 36
    compileSdk = 36
    ndkVersion = flutter.ndkVersion

    compileOptions {
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_17.toString()
    }

    // GB-019 fix: MainActivity.kt používá BuildConfig.DEBUG pro debug-only logy.
    // AGP 8+ negeneruje BuildConfig, dokud to není explicitně zapnuté.
    buildFeatures {
        buildConfig = true
    }

    defaultConfig {
        // VV-B8 + RUN9-APP-ID: z glucobite.config.json (GB_APPLICATION_ID),
        // prazdne = odvozene z podpisoveho klice - viz android/gradle/gb-application-id.gradle.
        applicationId = gbApplicationId
        // VV-B5: host App Linku (AndroidManifest.xml ${gbAppLinkHost}).
        manifestPlaceholders["gbAppLinkHost"] = gbAppLinkHost
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        // M135: Health Connect requires minSdk 26 (was flutter default 24)
        minSdk = 26
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // M137: Release signing — key.properties pattern
    signingConfigs {
        if (hasKeystore) {
            create("release") {
                keyAlias = keystoreProperties["keyAlias"] as String
                keyPassword = keystoreProperties["keyPassword"] as String
                storeFile = file(keystoreProperties["storeFile"] as String)
                storePassword = keystoreProperties["storePassword"] as String
            }
        }
    }

    buildTypes {
        // U11 Zkušebna (17. 10. 2026, podmínka auditora Z-B): JEN ladicí build
        // (zkusebna/build-zkusebni-apk.ps1, emulátor) dostane jiný applicationId
        // com.glucobite.mobile.zkusebna ⇒ nikdy nepřepíše skutečnou appku.
        // Název „GlucoBite ZKUŠEBNA" a http na 10.0.2.2 jsou v src/debug/.
        // Release (build-apk.ps1) beze změny.
        debug {
            applicationIdSuffix = ".zkusebna"
        }
        release {
            // M137 + AUD8-023: Use release signing if key.properties exists.
            // Bez key.properties se signingConfig NEnastaví (žádný tichý
            // fallback na debug klíč) a release task selže s jasnou chybou —
            // viz guard `tasks.configureEach` pod android {} blokem.
            // Debug buildy nejsou dotčené.
            signingConfig = if (hasKeystore) {
                signingConfigs.getByName("release")
            } else {
                null
            }
            // K6 (severka: ochrana IP) — keep-rules připraveny v proguard-rules.pro
            // a zadrátovány níže. BUILD ZATÍM NEZMĚNĚN: minify/shrink jsou false, takže
            // proguardFiles se NEAPLIKUJÍ. Aktivace až PO device-regresi — přepni obě
            // na true a otestuj NFC/BLE/notifikace/CGM na zařízení (viz
            // docs/severka/K6-IP-hardening-proguard.md).
            isMinifyEnabled = false
            isShrinkResources = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    // M81: Resolve BouncyCastle META-INF conflict
    packaging {
        resources {
            excludes += "META-INF/versions/9/OSGI-INF/MANIFEST.MF"
        }
    }
}

// AUD8-023: Release build bez podpisových údajů musí SELHAT, ne tiše vyrobit
// APK s debug/žádným certifikátem (čistý clone / CI by jinak vyprodukoval
// „release“, který nejde nainstalovat přes existující instalaci).
// Guard je navěšený jen na release tasky (doFirst = selže až při jejich
// SPUŠTĚNÍ), takže konfigurace projektu, `flutter run` a debug buildy
// fungují beze změny i bez key.properties.
if (!hasKeystore) {
    tasks.configureEach {
        if (name == "assembleRelease" || name == "bundleRelease" || name == "packageRelease") {
            doFirst {
                throw GradleException(
                    "AUD8-023: key.properties nenalezen (${keystorePropertiesFile.absolutePath}). " +
                        "Release build vyžaduje podpisový klíč — bez něj by vznikl APK podepsaný " +
                        "špatným certifikátem. Vytvoř android/key.properties s keyAlias/keyPassword/" +
                        "storeFile/storePassword (viz M137), nebo builduj debug variantu."
                )
            }
        }
    }
}

dependencies {
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")
    // M93: AppCompat + Fragment required for FlutterFragmentActivity
    implementation("androidx.appcompat:appcompat:1.6.1")
    implementation("androidx.fragment:fragment-ktx:1.6.2")
    implementation("com.google.android.material:material:1.11.0")
    // M30: nvplib — NovoPen 6 NFC protocol (Apache 2.0)
    // 🩺 Balík P (29. 9. 2026): verze beze změny, knihovna NEvendorovaná.
    // Relaci řídí náš NovoPenSession.kt (RLRQ/RLRE, záznamy bez velikosti);
    // z nvplib se berou jen veřejné stavební kameny (APDU, (de)serializace).
    implementation("net.cacheux.nvplib:nvplib-core:0.2.0")
    implementation("net.cacheux.nvplib:nvplib-nfc-android:0.2.0")
    // 🩺 Balík P: JVM unit testy relace pera (src/test, falešné pero).
    // Spuštění: cd mobile/android ; .\gradlew :app:testDebugUnitTest
    testImplementation("junit:junit:4.13.2")
    // M81: BouncyCastle — AES-CMAC for BLE session key derivation
    implementation("org.bouncycastle:bcprov-jdk18on:1.78.1")
    // Health Connect client — native permission request via ActivityResultLauncher
    implementation("androidx.health.connect:connect-client:1.1.0-rc01")
}

flutter {
    source = "../.."
}
