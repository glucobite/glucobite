# GlucoBite — ProGuard/R8 keep-rules (K6 severka: ochrana IP).
#
# AKTIVUJE SE, teprve až v android/app/build.gradle.kts přepneš release na
# isMinifyEnabled=true + isShrinkResources=true. DO TÉ DOBY je tenhle soubor
# INERTNÍ (proguardFiles je zadrátováno, ale bez minify se neaplikuje).
#
# Účel: ztížit dekompilaci/kopírování klienta. Hlavní hodnota appky je ale na
# SERVERU (model, business logika) — tohle je doplněk, ne 100% ochrana.
#
# !!! PO ZAPNUTÍ VŽDY DEVICE-REGRESE (viz docs/severka/K6-IP-hardening-proguard.md):
# NFC pero, BLE senzor, notifikace (vč. background/zonedSchedule), CGM Libre+Dexcom,
# login, share, scanner. Keep-rules umí POTICHU rozbít reflexi → appka se postaví,
# ale funkce spadne až za běhu. Pravidla jsou proto ZÁMĚRNĚ KONZERVATIVNÍ (raději
# nechat víc, než rozbít plugin).

# ── Flutter (jistota nad rámec default plugin konfigurace) ──────────────
-keep class io.flutter.** { *; }
-keep class io.flutter.plugins.** { *; }
-keep class io.flutter.embedding.** { *; }
-dontwarn io.flutter.**

# ── NovoPen 6 NFC (nvplib) — protokol pera, čte se nativně/reflexí ──────
-keep class net.cacheux.nvplib.** { *; }
-dontwarn net.cacheux.nvplib.**
-keep class android.nfc.** { *; }

# ── BLE / kryptografie senzoru (BouncyCastle AES-CMAC) ─────────────────
-keep class org.bouncycastle.** { *; }
-dontwarn org.bouncycastle.**

# ── Health Connect (reflexe přes androidx.health) ──────────────────────
-keep class androidx.health.** { *; }
-dontwarn androidx.health.**

# ── flutter_local_notifications (Gson deserializace scheduled notifikací) ─
-keep class com.dexterous.** { *; }
-dontwarn com.dexterous.**
-keep class com.google.gson.** { *; }
-keep class * implements com.google.gson.TypeAdapterFactory
-keep class * implements com.google.gson.JsonSerializer
-keep class * implements com.google.gson.JsonDeserializer

# ── workmanager (background isolate registrace přes reflexi) ────────────
-keep class dev.fluttercommunity.workmanager.** { *; }
-keep class be.tramckrijte.workmanager.** { *; }
-dontwarn dev.fluttercommunity.workmanager.**

# ── Kotlin runtime / coroutines / metadata ─────────────────────────────
-keep class kotlin.Metadata { *; }
-keepclassmembers class kotlinx.coroutines.** { volatile <fields>; }
-dontwarn kotlinx.coroutines.**

# ── Naše Kotlin vrstva (MainActivity dle Manifestu, platform-channel mosty) ─
-keep class com.glucobite.mobile.** { *; }

# ── Obecné bezpečné keep (nativní metody, enumy, Parcelable, anotace) ──
-keepclasseswithmembernames class * { native <methods>; }
-keepclassmembers enum * {
    public static **[] values();
    public static ** valueOf(java.lang.String);
}
-keep class * implements android.os.Parcelable { *; }
-keepclassmembers class * implements android.os.Parcelable {
    public static final ** CREATOR;
}

# ── Atributy (crash deobfuskace + reflexe/generika/anotace) ────────────
-keepattributes InnerClasses,EnclosingMethod,Signature,*Annotation*,SourceFile,LineNumberTable
