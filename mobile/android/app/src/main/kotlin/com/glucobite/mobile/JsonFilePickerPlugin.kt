package com.glucobite.mobile

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Log
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.embedding.engine.plugins.activity.ActivityAware
import io.flutter.embedding.engine.plugins.activity.ActivityPluginBinding
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.PluginRegistry

/**
 * T2-C (T1-34, 29. 9. 2026): výběr souboru `.json` pro import katalogu jídel.
 *
 * `file_picker` v projektu není (pubspec je sdílený) ⇒ vlastní malý kanál
 * `com.glucobite/json_file`, metoda `pickJson`:
 *  - otevře systémový výběr dokumentu (`ACTION_OPEN_DOCUMENT`, jen ke čtení),
 *  - přečte NEJVÝŠ 1 MiB + 1 bajt (větší ⇒ chyba `TOO_LARGE`, do paměti se
 *    nenačte víc), čte se mimo hlavní vlákno,
 *  - vrátí `{name, bytes}` nebo `null` (zrušeno).
 * ⛔ Nic se neparsuje ani nespouští — obsah jde jako bajty do Dartu, kde se
 * čte jen jako JSON a validuje (`meal_catalog_format.dart`).
 *
 * ⭐ Vlna „Tvůj server" (§3.7 c1, O-2 varianta A, 27. 10. 2026): metoda
 * `saveJson` `{name, bytes}` — TRVALÁ kopie neodeslaných záznamů:
 *  - otevře systémové „Uložit jako" (`ACTION_CREATE_DOCUMENT`), člověk sám
 *    vybere místo (Stažené, Disk Google…) — ⛔ mezipaměť appky,
 *  - zapíše bajty (nejvýš 1 MiB, víc ⇒ `TOO_LARGE` ještě před zápisem),
 *  - ⭐ soubor HNED ZPĚTNĚ PŘEČTE z vrácené URI (stejný `precist`) a vrátí
 *    `{name, bytes}` přečtené z disku ⇒ Dart porovná obsah a teprve pak
 *    smí uvolnit změnu serveru / účtu. `null` = zrušeno.
 *
 * Registrace (jeden řádek v `MainActivity.configureFlutterEngine`):
 *     flutterEngine.plugins.add(JsonFilePickerPlugin())
 * Bez ní Dart dostane `MissingPluginException` a nabídne „Vložit ze schránky".
 */
class JsonFilePickerPlugin :
    FlutterPlugin,
    ActivityAware,
    PluginRegistry.ActivityResultListener {

    companion object {
        const val CHANNEL = "com.glucobite/json_file"
        private const val REQUEST_CODE = 0x4A53 // „JS"
        private const val REQUEST_CODE_SAVE = 0x4A54 // „JT" (saveJson)
        private const val MAX_BYTES = 1024 * 1024
        private const val TAG = "JsonFilePicker"
    }

    private var channel: MethodChannel? = null
    private var activityBinding: ActivityPluginBinding? = null
    private var pending: MethodChannel.Result? = null
    private var pendingSave: MethodChannel.Result? = null
    private var pendingSaveBytes: ByteArray? = null

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        val ch = MethodChannel(binding.binaryMessenger, CHANNEL)
        ch.setMethodCallHandler { call, result ->
            if (call.method == "saveJson") {
                ulozitJson(call.argument<String>("name"), call.argument<ByteArray>("bytes"), result)
                return@setMethodCallHandler
            }
            if (call.method != "pickJson") {
                result.notImplemented()
                return@setMethodCallHandler
            }
            val activity = activityBinding?.activity
            if (activity == null) {
                result.error("NO_ACTIVITY", null, null)
                return@setMethodCallHandler
            }
            if (pending != null || pendingSave != null) {
                result.error("BUSY", null, null)
                return@setMethodCallHandler
            }
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = "*/*"
                putExtra(
                    Intent.EXTRA_MIME_TYPES,
                    arrayOf("application/json", "text/plain", "application/octet-stream"),
                )
            }
            try {
                pending = result
                activity.startActivityForResult(intent, REQUEST_CODE)
            } catch (e: Exception) {
                pending = null
                Log.w(TAG, "výběr souboru nejde otevřít: ${e.message}")
                result.error("NO_PICKER", e.message, null)
            }
        }
        channel = ch
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        channel?.setMethodCallHandler(null)
        channel = null
    }

    override fun onAttachedToActivity(binding: ActivityPluginBinding) {
        activityBinding = binding
        binding.addActivityResultListener(this)
    }

    override fun onDetachedFromActivityForConfigChanges() = onDetachedFromActivity()

    override fun onReattachedToActivityForConfigChanges(binding: ActivityPluginBinding) =
        onAttachedToActivity(binding)

    override fun onDetachedFromActivity() {
        activityBinding?.removeActivityResultListener(this)
        activityBinding = null
    }

    private fun ulozitJson(nazev: String?, bajty: ByteArray?, result: MethodChannel.Result) {
        val activity = activityBinding?.activity
        if (activity == null) {
            result.error("NO_ACTIVITY", null, null)
            return
        }
        if (bajty == null) {
            result.error("BAD_ARGS", null, null)
            return
        }
        if (bajty.size > MAX_BYTES) {
            // ⛔ Uložit soubor, který pak nepůjde naimportovat (O-2).
            result.error("TOO_LARGE", null, null)
            return
        }
        if (pending != null || pendingSave != null) {
            result.error("BUSY", null, null)
            return
        }
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "application/json"
            putExtra(Intent.EXTRA_TITLE, nazev ?: "glucobite-neodeslane.json")
        }
        try {
            pendingSave = result
            pendingSaveBytes = bajty
            activity.startActivityForResult(intent, REQUEST_CODE_SAVE)
        } catch (e: Exception) {
            pendingSave = null
            pendingSaveBytes = null
            Log.w(TAG, "ulozeni souboru nejde otevrit: ${e.message}")
            result.error("NO_PICKER", e.message, null)
        }
    }

    private fun poUlozeni(resultCode: Int, data: Intent?) {
        val result = pendingSave ?: return
        val bajty = pendingSaveBytes
        pendingSave = null
        pendingSaveBytes = null
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null || bajty == null) {
            result.success(null)
            return
        }
        val activity = activityBinding?.activity
        if (activity == null) {
            result.error("NO_ACTIVITY", null, null)
            return
        }
        Thread {
            val odpoved: Any? = try {
                val vystup = activity.contentResolver.openOutputStream(uri, "wt")
                    ?: throw IllegalStateException("nelze zapsat")
                vystup.use { o ->
                    o.write(bajty)
                    o.flush()
                }
                // ⭐ Zpětné čtení z TÉŽE URI — Dart porovná, co je na disku.
                precist(activity, uri)
            } catch (e: TooLarge) {
                e
            } catch (e: Exception) {
                Log.w(TAG, "soubor nejde ulozit: ${e.message}")
                e
            }
            activity.runOnUiThread {
                when (odpoved) {
                    is TooLarge -> result.error("TOO_LARGE", null, null)
                    is Exception -> result.error("WRITE_FAILED", odpoved.message, null)
                    else -> result.success(odpoved)
                }
            }
        }.start()
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode == REQUEST_CODE_SAVE) {
            poUlozeni(resultCode, data)
            return true
        }
        if (requestCode != REQUEST_CODE) return false
        val result = pending ?: return true
        pending = null
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null) {
            result.success(null)
            return true
        }
        val activity = activityBinding?.activity
        if (activity == null) {
            result.error("NO_ACTIVITY", null, null)
            return true
        }
        Thread {
            val odpoved: Any? = try {
                precist(activity, uri)
            } catch (e: TooLarge) {
                e
            } catch (e: Exception) {
                Log.w(TAG, "soubor nejde přečíst: ${e.message}")
                e
            }
            activity.runOnUiThread {
                when (odpoved) {
                    is TooLarge -> result.error("TOO_LARGE", null, null)
                    is Exception -> result.error("READ_FAILED", odpoved.message, null)
                    else -> result.success(odpoved)
                }
            }
        }.start()
        return true
    }

    private class TooLarge : Exception()

    private fun precist(activity: Activity, uri: Uri): Map<String, Any> {
        var nazev = ""
        activity.contentResolver.query(
            uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null,
        )?.use { c ->
            if (c.moveToFirst()) {
                nazev = c.getString(0) ?: ""
            }
            Unit
        }
        val stream = activity.contentResolver.openInputStream(uri)
            ?: throw IllegalStateException("nelze otevřít")
        val bajty = stream.use { vstup ->
            val buf = java.io.ByteArrayOutputStream()
            val kus = ByteArray(16 * 1024)
            var celkem = 0
            while (true) {
                val n = vstup.read(kus)
                if (n < 0) break
                celkem += n
                if (celkem > MAX_BYTES) throw TooLarge()
                buf.write(kus, 0, n)
            }
            buf.toByteArray()
        }
        return mapOf("name" to nazev, "bytes" to bajty)
    }
}
