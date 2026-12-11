package com.glucobite.mobile

import android.content.Context
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.os.Build
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.plugin.common.MethodChannel
import java.security.MessageDigest

/**
 * RUN9-APP-ID varianta D (majitel 9. 11. 2026): appka ukaze SVOJE ID aplikace
 * a otisk SVEHO podpisoveho certifikatu (Nastaveni > O aplikaci).
 *
 * Proc: verejne sestaveni ma ID odvozene z otisku klice
 * (`app.glucobite.k<12 hex>`, android/gradle/gb-application-id.gradle) a
 * instalace serveru stejny otisk potrebuje do `assetlinks.json` (odkaz z e-mailu
 * pro obnovu hesla). Otisk je verejny udaj (stoji v assetlinks.json na serveru),
 * heslo ke klici ne - to tu nikde neni.
 *
 * Kanal `com.glucobite/identita_aplikace`, metoda `identita` =>
 * `{id: packageName, otisk: "<64 mala hex>" | null}`. Otisk = SHA-256 DER
 * certifikatu (stejna hodnota jako `keytool -list -v`, jen bez dvojtecek).
 * Vic podepisujicich => null (nevime, ktery - Dart ukaze "nevime").
 * Cokoli selze => otisk null, nikdy vyjimka.
 *
 * Registrace (jeden radek v `MainActivity.configureFlutterEngine`):
 *     flutterEngine.plugins.add(IdentitaAplikacePlugin())
 */
class IdentitaAplikacePlugin : FlutterPlugin {

    companion object {
        const val CHANNEL = "com.glucobite/identita_aplikace"
    }

    private var channel: MethodChannel? = null

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        val kontext = binding.applicationContext
        val ch = MethodChannel(binding.binaryMessenger, CHANNEL)
        ch.setMethodCallHandler { call, result ->
            if (call.method == "identita") {
                result.success(
                    mapOf(
                        "id" to kontext.packageName,
                        "otisk" to otiskPodpisu(kontext),
                    ),
                )
            } else {
                result.notImplemented()
            }
        }
        channel = ch
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        channel?.setMethodCallHandler(null)
        channel = null
    }

    private fun otiskPodpisu(kontext: Context): String? {
        return try {
            val pm = kontext.packageManager
            val podpisy: Array<Signature>? = if (Build.VERSION.SDK_INT >= 28) {
                val si = pm.getPackageInfo(
                    kontext.packageName,
                    PackageManager.GET_SIGNING_CERTIFICATES,
                ).signingInfo ?: return null
                if (si.hasMultipleSigners()) {
                    si.apkContentsSigners
                } else {
                    // Historie rotace klice: AKTUALNI je posledni.
                    si.signingCertificateHistory?.lastOrNull()?.let { arrayOf(it) }
                }
            } else {
                @Suppress("DEPRECATION")
                pm.getPackageInfo(kontext.packageName, PackageManager.GET_SIGNATURES).signatures
            }
            if (podpisy == null || podpisy.size != 1) return null
            val d = MessageDigest.getInstance("SHA-256").digest(podpisy[0].toByteArray())
            d.joinToString("") { "%02x".format(it) }
        } catch (e: Throwable) {
            null
        }
    }
}
