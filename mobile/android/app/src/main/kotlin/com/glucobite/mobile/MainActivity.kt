package com.glucobite.mobile

// GlucoBite Open - VEREJNA NAHRADA souboru MainActivity.kt (tools/export/nahrady-core.toml).
// Bez primych ovladacu Libre NFC / BLE (odemceni, aktivace, BLE krypto a jejich kanaly) -
// rozhodnuti 4. 11. 2026. Ostatni (Health Connect, NovoPen, sdileni, alarm) beze zmeny.

import android.content.Intent
import android.content.pm.PackageManager
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Build
import android.os.Bundle
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsControllerCompat
import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.plugin.common.MethodChannel
import java.io.File

// Health Connect
import androidx.activity.result.ActivityResultLauncher
import androidx.activity.result.contract.ActivityResultContracts
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.PermissionController
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.RestingHeartRateRecord
import androidx.health.connect.client.records.OxygenSaturationRecord
import androidx.health.connect.client.records.TotalCaloriesBurnedRecord
import androidx.health.connect.client.records.ExerciseSessionRecord

class MainActivity : FlutterFragmentActivity() {

    private var novoPenPlugin: NovoPenPlugin? = null
    private var nfcAdapter: NfcAdapter? = null

    // Health Connect permission launcher + pending result
    private lateinit var hcPermissionLauncher: ActivityResultLauncher<Set<String>>
    private var hcPermissionResult: MethodChannel.Result? = null

    companion object {
        private const val UTIL_CHANNEL = "com.glucobite/util"
        private const val HC_CHANNEL = "com.glucobite.mobile/health_connect"
        private const val TAG = "Libre3NFC"
    }

    // M93: onCreate — only window setup, no method channels here.
    // Method channels MUST go in configureFlutterEngine() because
    // flutterEngine is null in onCreate() with FlutterFragmentActivity.
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        try {
            // Draw behind system bars (edge-to-edge)
            WindowCompat.setDecorFitsSystemWindows(window, false)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                window.isNavigationBarContrastEnforced = false
            }
            WindowInsetsControllerCompat(window, window.decorView).apply {
                systemBarsBehavior =
                    WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } catch (e: Exception) {
            Log.e(TAG, "onCreate window setup error: ${e.message}", e)
        }

        // Health Connect: register permission launcher BEFORE activity is started.
        // registerForActivityResult MUST be called in onCreate, not later.
        try {
            val contract = PermissionController.createRequestPermissionResultContract()
            hcPermissionLauncher = registerForActivityResult(contract) { granted: Set<String> ->
                // ⭐ 2026-09-04: dřív se vracelo `granted.isNotEmpty()` jako
                // „povedlo se". To LHALO: Android dialog VŮBEC neotevře, pokud
                // je kterékoli žádané oprávnění dvakrát odmítnuté (USER_FIXED),
                // a přesto vrátí množinu už dřív udělených oprávnění. Appka
                // tedy hlásila „Oprávnění uděleno ✅" i tehdy, když se nic
                // nestalo — a při dalším otevření zase „Oprávnění potřeba".
                // Nově se vrací SUROVÝ seznam a závěr dělá Dart tím, že si
                // stav přečte znovu ze systému.
                Log.d(TAG, "HC permissions granted: ${granted.count()}")
                val pending = hcPermissionResult
                hcPermissionResult = null
                pending?.success(granted.toList())
            }
            Log.d(TAG, "HC permission launcher registered")
        } catch (e: Exception) {
            Log.w(TAG, "HC launcher registration failed: ${e.message}")
        }
    }

    /**
     * Oprávnění, která SKUTEČNĚ čteme (6 kusů; čtyři spánkové Dart typy jsou
     * jeden `SleepSessionRecord`). ⚠️ Musí sedět s `HealthPermissionGroup`
     * v `health_connect_service.dart` — hlídá to test.
     */
    private fun hcReadPermissions(): List<String> = listOf(
        HealthPermission.getReadPermission(StepsRecord::class),
        HealthPermission.getReadPermission(SleepSessionRecord::class),
        HealthPermission.getReadPermission(HeartRateRecord::class),
        HealthPermission.getReadPermission(RestingHeartRateRecord::class),
        HealthPermission.getReadPermission(OxygenSaturationRecord::class),
        HealthPermission.getReadPermission(TotalCaloriesBurnedRecord::class),
    )

    // M93: configureFlutterEngine — register ALL method channels here.
    // This is the correct lifecycle hook for FlutterFragmentActivity.
    override fun configureFlutterEngine(flutterEngine: io.flutter.embedding.engine.FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        val messenger = flutterEngine.dartExecutor.binaryMessenger

        // 2026-08-31: hypo alarm musí přebít režim Nerušit. Plugin
        // flutter_local_notifications setBypassDnd() neumí → vlastní kanál.
        // Registrace tady (hlavní isolate) je záměrná: background isolate na
        // MethodChannel nedosáhne a čte jen výsledek ze SharedPreferences.
        AlarmDndChannel.register(this, messenger)

        // NEW22 (O2, 26. 9. 2026): most Juggluco odstraněn. Úklid po starší
        // verzi: app-private cache poslední glykémie z bývalého přijímače
        // (`juggluco_cache`) se smaže, ať v telefonu nezůstane osobní údaj.
        // ⛔ Úklid ponechat aspoň jednu generaci (vzor account_switch_cleanup).
        try {
            deleteSharedPreferences("juggluco_cache")
        } catch (e: Exception) {
            Log.w("GlucoBite", "NEW22 úklid juggluco_cache: ${e.message}")
        }

        // M30: NovoPen 6 platform channel (nvplib)
        // 🩺 Balík P: po skončení čtení pera znovu zapnout pasivní odchyt NFC
        // (M117) — dřív ho zapínaly jen Libre cesty a do dalšího onResume platil
        // systémový NFC dispatch (NDEF čtení pera Androidem).
        val plugin = NovoPenPlugin(this) { enablePassiveNfcInterceptor() }
        novoPenPlugin = plugin
        val novoPenChannel = MethodChannel(messenger, NovoPenPlugin.CHANNEL)
        plugin.attachChannel(novoPenChannel)
        novoPenChannel.setMethodCallHandler { call, result ->
            plugin.handleMethodCall(call, result)
        }

        // T2-C (T1-34): výběr souboru .json pro import katalogu jídel
        // (kanál `com.glucobite/json_file`). Bez registrace Dart nabídne schránku.
        flutterEngine.plugins.add(JsonFilePickerPlugin())

        // RUN9-APP-ID (9. 11. 2026): ID aplikace + otisk podpisu pro
        // Nastaveni > O aplikaci (kanal `com.glucobite/identita_aplikace`).
        flutterEngine.plugins.add(IdentitaAplikacePlugin())

        // M32: Utility channel for file sharing
        MethodChannel(messenger, UTIL_CHANNEL).setMethodCallHandler { call, result ->
            when (call.method) {
                "shareFile" -> {
                    val path = call.argument<String>("path")
                    if (path != null) {
                        shareFile(path)
                        result.success(null)
                    } else {
                        result.error("INVALID_ARG", "path is required", null)
                    }
                }
                // RUN5-NAL TZ-N5 / TZ-N6 (31. 10. 2026): skutecne IANA id
                // pasma z Androidu (America/New_York misto "prvni zony se
                // stejnymi pravidly") a aktualni posun. Android ho po zmene
                // pasma aktualizuje hned, Dart az po novem spusteni.
                "timeZoneId" -> {
                    val zona = java.util.TimeZone.getDefault()
                    result.success(
                        mapOf(
                            "id" to zona.id,
                            "offsetMs" to zona.getOffset(System.currentTimeMillis()),
                        ),
                    )
                }
                else -> result.notImplemented()
            }
        }

        // Health Connect native permission channel
        MethodChannel(messenger, HC_CHANNEL).setMethodCallHandler { call, result ->
            when (call.method) {
                "requestPermissions" -> {
                    try {
                        if (hcPermissionResult != null) {
                            // Dvojklik: druhá odpověď na týž `Result` by shodila
                            // MethodChannel („Reply already submitted").
                            result.error("HC_BUSY", "Dialog už běží", null)
                        } else if (!::hcPermissionLauncher.isInitialized) {
                            result.error("HC_NO_LAUNCHER", "Launcher není registrován", null)
                        } else {
                            // Žádáme SEDM (READ_EXERCISE navíc), kontrolujeme šest,
                            // které opravdu čteme — viz hcReadPermissions().
                            val permissions = (
                                hcReadPermissions() +
                                    HealthPermission.getReadPermission(ExerciseSessionRecord::class)
                                ).toSet()
                            hcPermissionResult = result
                            hcPermissionLauncher.launch(permissions)
                        }
                    } catch (e: Throwable) {
                        Log.e(TAG, "HC requestPermissions error: ${e.message}", e)
                        hcPermissionResult = null
                        result.error("HC_ERROR", e.message, null)
                    }
                }
                // ⭐ 2026-09-04: kontrola oprávnění UŽ NEJDE PŘES BALÍČEK `health`.
                //
                // Ten volá Health Connect v `scope.launch { … }` BEZ try/catch
                // (`HealthDataOperations.kt:57–64`, upstream PR #508 otevřený) —
                // nativní chyba tam neskončí jako `false`, ale SHODÍ CELÝ PROCES,
                // a v tom procesu běží monitorovací služba s hypo alarmem.
                //
                // Od Androidu 14 jsou oprávnění Health Connectu běžná runtime
                // oprávnění, takže jejich stav je čistý lokální dotaz do
                // PackageManageru — přesně to, co uvnitř dělá i AndroidX
                // (`HealthConnectClientUpsideDownImpl`). Žádné IPC, žádná
                // korutina, nic, co by mohlo „přechodně selhat", a celé to je
                // v našem try/catch.
                //
                // Vrací SEZNAM udělených oprávnění, ⛔ ne `true/false` — teprve
                // tak umí appka říct, co konkrétně chybí. Chyba se vrací jako
                // chyba (`result.error`), aby ji Dart vyhodnotil jako ❔ „nevíme",
                // ⛔ nikdy jako „oprávnění odebráno".
                "getGrantedPermissions" -> {
                    try {
                        if (Build.VERSION.SDK_INT < 34) {
                            result.error(
                                "HC_UNSUPPORTED_SDK",
                                "Per-oprávnění dotaz je až od Androidu 14",
                                null,
                            )
                        } else if (HealthConnectClient.getSdkStatus(this) !=
                            HealthConnectClient.SDK_AVAILABLE
                        ) {
                            result.error("HC_UNAVAILABLE", "Health Connect není k dispozici", null)
                        } else {
                            val granted = hcReadPermissions().filter {
                                ContextCompat.checkSelfPermission(this, it) ==
                                    PackageManager.PERMISSION_GRANTED
                            }
                            Log.d(TAG, "HC granted ${granted.size}/${hcReadPermissions().size}")
                            result.success(granted)
                        }
                    } catch (e: Throwable) {
                        Log.w(TAG, "HC getGrantedPermissions failed: ${e.message}")
                        result.error("HC_ERROR", e.message, null)
                    }
                }
                "isAvailable" -> {
                    try {
                        val status = HealthConnectClient.getSdkStatus(this)
                        result.success(status == HealthConnectClient.SDK_AVAILABLE)
                    } catch (e: Throwable) {
                        result.success(false)
                    }
                }
                // SYAI-HC (11. 11. 2026): stav čtení Syai z Health Connect
                // (oprávnění glukóza / na pozadí + čas posledního čtení a
                // měření). Mimo hlavní vlákno: pod Androidem 14 je dotaz IPC.
                "syaiHcStav" -> {
                    val app = applicationContext
                    val hlavni = android.os.Handler(android.os.Looper.getMainLooper())
                    Thread {
                        val stav = try {
                            SyaiHealthConnect.stav(app)
                        } catch (e: Throwable) {
                            null
                        }
                        hlavni.post {
                            if (stav != null) {
                                result.success(stav)
                            } else {
                                result.error("HC_ERROR", "stav nejde zjistit", null)
                            }
                        }
                    }.start()
                }
                // SYAI-HC: žádost o čtení glukózy + čtení na pozadí (jen tyhle
                // dvě; ostatní HC oprávnění appky beze změny). Výsledek = surový
                // seznam udělených, závěr dělá Dart novým dotazem na stav.
                "syaiHcPozadat" -> {
                    try {
                        if (hcPermissionResult != null) {
                            result.error("HC_BUSY", "Dialog už běží", null)
                        } else if (!::hcPermissionLauncher.isInitialized) {
                            result.error("HC_NO_LAUNCHER", "Launcher není registrován", null)
                        } else {
                            hcPermissionResult = result
                            hcPermissionLauncher.launch(
                                setOf(
                                    SyaiHealthConnect.OPRAVNENI_GLUKOZA,
                                    SyaiHealthConnect.OPRAVNENI_POZADI,
                                ),
                            )
                        }
                    } catch (e: Throwable) {
                        hcPermissionResult = null
                        result.error("HC_ERROR", e.message, null)
                    }
                }
                else -> result.notImplemented()
            }
        }
    }

    // M32: Share a file via Android share sheet
    private fun shareFile(path: String) {
        val file = File(path)
        val uri = FileProvider.getUriForFile(
            this,
            "${applicationContext.packageName}.fileprovider",
            file,
        )
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        startActivity(Intent.createChooser(intent, "Export debug log"))
    }

    // M117: Passive NFC Reader Mode — intercepts NFC tags while GlucoBite is
    // in the foreground, preventing Android from launching the FreeStyle Libre app.
    //
    // Uses enableReaderMode() instead of enableForegroundDispatch() (M46/M52)
    // because enableReaderMode is the same API used by active scan code.
    // When an active scan starts, it calls enableReaderMode() with its own
    // callback, which automatically overrides this passive interceptor.
    // After the scan ends (disableReaderMode), we re-enable the interceptor
    // via enablePassiveNfcInterceptor().
    //
    // The passive callback just logs the tag UID — it does NOT read glucose data.
    // To read glucose, user must use the debug page scan buttons.

    override fun onResume() {
        super.onResume()
        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
        enablePassiveNfcInterceptor()
    }

    override fun onPause() {
        super.onPause()
        try {
            nfcAdapter?.disableReaderMode(this)
        } catch (_: Exception) {}
    }

    /**
     * M117: Enable passive NFC reader mode that intercepts NFC tags
     * without doing anything. This prevents Android from launching
     * the FreeStyle Libre app when user taps sensor to phone.
     *
     * The callback logs only redacted metadata in debug builds and does NOT
     * perform any data reads or sensor communication.
     */
    fun enablePassiveNfcInterceptor() {
        val adapter = nfcAdapter ?: return
        try {
            adapter.enableReaderMode(
                this,
                { tag: Tag ->
                    // Passive interception — don't read or log tag identifiers.
                    if (BuildConfig.DEBUG) {
                        Log.d(TAG, "M117: NFC tag intercepted (passive, redacted)")
                    }
                },
                // 🩺 Balík P: + SKIP_NDEF_CHECK — Android při přiložení pera
                // (nebo senzoru) sám NEčte NDEF soubor. Pasivní odchyt tím s
                // perem nekomunikuje (dřív SELECT + READ BINARY čekající zprávy
                // pera bez odpovědi). Callback dál nic nečte.
                NfcAdapter.FLAG_READER_NFC_V
                    or NfcAdapter.FLAG_READER_NFC_A
                    or NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK
                    or NfcAdapter.FLAG_READER_NO_PLATFORM_SOUNDS,
                null
            )
            Log.d(TAG, "M117: Passive NFC interceptor enabled")
        } catch (e: Exception) {
            Log.w(TAG, "M117: Failed to enable passive NFC interceptor: ${e.message}")
        }
    }

    override fun onDestroy() {
        // Aktivita může zemřít s otevřeným dialogem Health Connectu. Bez téhle
        // odpovědi by Dart future nikdy nedoběhl a obrazovka zůstala v kolečku.
        // (Dart má navíc vlastní timeout — tohle je jen rychlejší cesta ven.)
        try {
            hcPermissionResult?.error("HC_CANCELLED", "Aktivita skončila", null)
        } catch (_: Exception) {
        }
        hcPermissionResult = null
        novoPenPlugin?.cleanup()
        novoPenPlugin = null
        super.onDestroy()
    }
}
