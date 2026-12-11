package com.glucobite.mobile

import android.app.Activity
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.nfc.tech.IsoDep
import android.util.Log
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import net.cacheux.nvplib.nfc.NfcDataReader
import org.json.JSONArray
import org.json.JSONObject

/**
 * M30: NovoPen 6 / Echo Plus NFC platform channel plugin.
 *
 * Dart side calls "startNovoPenScan" / "stopNovoPenScan" via MethodChannel.
 *
 * 🩺 Balík P (incident 29. 9. 2026): čtení řídí [NovoPenSession] (korektní
 * ukončení asociace RLRQ/RLRE, obsluha RLRQ/ABRT od pera, záznamy „bez
 * velikosti", zrušení bez utnutí pole). nvplib-core 0.2.0 zůstává jako knihovna
 * (Maven, beze změny) — z nvplib-nfc se používá jen `NfcDataReader`
 * (`IsoDep.transceive`); reader mode obsluhujeme sami, se STEJNÝMI příznaky
 * jako nvplib `NfcController`.
 *
 * Kanál Kotlin → Dart: `onNovoPenTransferStarted` (pero přiloženo, běží přenos —
 * Dart během něj NESMÍ čtení zrušit timeoutem).
 */
class NovoPenPlugin(
    private val activity: Activity,
    /** Po skončení čtení: znovu zapnout pasivní odchyt NFC (M117) v MainActivity. */
    private val onReaderReleased: () -> Unit = {},
) {

    companion object {
        const val CHANNEL = "com.glucobite/novopen"
        private const val TAG = "NovoPenPlugin"

        /** Stejný timeout IsoDep jako nvplib `NfcController` (beze změny rychlosti). */
        private const val ISO_DEP_TIMEOUT_MS = 1000
    }

    private var channel: MethodChannel? = null
    @Volatile private var pendingResult: MethodChannel.Result? = null
    private var readerModeOn = false

    @Volatile private var cancelRequested = false
    @Volatile private var sessionRunning = false
    @Volatile private var watermarks: Map<String, Long> = emptyMap()

    fun attachChannel(channel: MethodChannel) {
        this.channel = channel
    }

    fun handleMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "startNovoPenScan" -> startScan(call, result)
            "stopNovoPenScan" -> stopScan(result)
            else -> result.notImplemented()
        }
    }

    private fun startScan(call: MethodCall, result: MethodChannel.Result) {
        if (pendingResult != null || sessionRunning) {
            result.error("ALREADY_SCANNING", "A scan is already in progress", null)
            return
        }

        // NFC-SPEED 2026-07: per-pen watermark map (pen serial → epoch ms of the
        // newest dose already imported on the Dart side). Drives the incremental
        // stopCondition. Missing / unparseable serial = full read (safe fallback).
        watermarks = run {
            val raw = call.argument<Map<String, Any?>>("watermarks") ?: emptyMap()
            raw.mapNotNull { (serial, value) ->
                (value as? Number)?.let { serial to it.toLong() }
            }.toMap()
        }
        if (BuildConfig.DEBUG) {
            Log.d(TAG, "Starting NovoPen NFC scan (watermarks=${watermarks.size})")
        }

        val adapter = NfcAdapter.getDefaultAdapter(activity)
        // RUN5-NAL N13 (31. 10. 2026): vlastni kody, at Dart ukaze ceskou
        // radu (pero_texty.dart) misto syrove anglicke hlasky.
        if (adapter == null) {
            result.error("NFC_UNAVAILABLE", "NFC not available", null)
            return
        }
        if (!adapter.isEnabled) {
            result.error("NFC_DISABLED", "NFC is turned off", null)
            return
        }
        pendingResult = result
        cancelRequested = false
        try {
            // ⚠️ Stejné příznaky jako nvplib NfcController (NFC_A | NFC_V |
            // SKIP_NDEF_CHECK) — Android sám do pera nic nečte.
            adapter.enableReaderMode(
                activity,
                { tag -> onTagDiscovered(tag) },
                NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_V or
                    NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK,
                null,
            )
            readerModeOn = true
        } catch (e: Exception) {
            Log.e(TAG, "Failed to start NFC scan: ${e.message}", e)
            pendingResult = null
            result.error("INIT_ERROR", e.message ?: "Failed to initialize NFC", null)
        }
    }

    /** Běží na NFC (binder) vlákně — mimo UI vlákno (NFC-SPEED). */
    private fun onTagDiscovered(tag: Tag) {
        if (sessionRunning || pendingResult == null) return
        sessionRunning = true
        activity.runOnUiThread {
            try {
                channel?.invokeMethod("onNovoPenTransferStarted", null)
            } catch (_: Exception) {
            }
        }

        var outcome: NovoPenSession.Result? = null
        var failure: Exception? = null
        val isoDep = IsoDep.get(tag)
        try {
            if (isoDep == null) throw IllegalStateException("Incorrect tag detected")
            isoDep.connect()
            isoDep.timeout = ISO_DEP_TIMEOUT_MS
            outcome = NovoPenSession(
                reader = NfcDataReader(isoDep),
                stopCondition = NovoPenStop.watermark(watermarks),
                isCancelled = { cancelRequested },
            ).run()
        } catch (e: Exception) {
            failure = e
        } finally {
            // Korektně zavřít NFC spojení (nvplib ho po chybě nechával otevřené).
            try {
                isoDep?.close()
            } catch (_: Exception) {
            }
        }

        val finalOutcome = outcome
        val finalFailure = failure
        activity.runOnUiThread {
            sessionRunning = false
            releaseReader()
            deliver(finalOutcome, finalFailure)
        }
    }

    private fun deliver(outcome: NovoPenSession.Result?, failure: Exception?) {
        val pr = pendingResult
        pendingResult = null
        if (pr == null) {
            Log.w(TAG, "Pen read finished but no pending Flutter result")
            return
        }
        if (outcome == null || !outcome.isSuccess) {
            val err: Throwable? = failure ?: outcome?.error
            val logMap = outcome?.let { readLogMap(it) } ?: mapOf<String, Any?>(
                "phase" to "select",
                "end_reason" to "error",
                "error_class" to (err?.javaClass?.simpleName ?: "unknown"),
            )
            Log.e(TAG, "NFC error: ${err?.message}", err)
            val code = when {
                err is PenEndedException && err.reason == NovoPenSession.EndReason.CANCELLED ->
                    "SCAN_CANCELLED"
                err is PenEndedException -> "PEN_ENDED"
                else -> "SCAN_ERROR"
            }
            pr.error(code, err?.message ?: "Unknown NFC error", logMap)
            return
        }

        val serial = outcome.serial ?: ""
        if (BuildConfig.DEBUG) {
            Log.d(TAG, "Scan success: model=${outcome.model}, serial=${shortHash(serial)}, " +
                "valid=${outcome.stats.validCount}, unknown=${outcome.stats.unknownSizeCount}")
        }
        val json = JSONObject().apply {
            put("model", outcome.model ?: "")
            put("serial", serial)
            put("start_time", outcome.startTime)
            put("doses", JSONArray().apply {
                for (record in outcome.records) {
                    if (!record.isValid) continue
                    // M33: time IS the correct Unix timestamp in ms.
                    put(JSONObject().apply {
                        put("timestamp_ms", record.timeMs)
                        // M31: units in 0.1 IU — divide by 10.0 (beze změny)
                        put("units", record.units)
                        put("pen_serial", serial)
                        put("raw_dose_time", record.timeMs)
                        put("raw_start_time", outcome.startTime)
                    })
                }
            })
            // 🩺 Balík P: dávky „bez velikosti" (DK11) — čas ano, jednotky NE.
            put("unknown_doses", JSONArray().apply {
                for (record in outcome.records) {
                    if (record.isValid) continue
                    put(JSONObject().apply {
                        put("timestamp_ms", record.timeMs)
                        put("pen_serial", serial)
                    })
                }
            })
            put("read_log", JSONObject(readLogMap(outcome)))
        }
        pr.success(json.toString())
    }

    /** Trvalý log čtení (Dart ho uloží) — ⛔ žádné jednotky ani časy dávek. */
    private fun readLogMap(outcome: NovoPenSession.Result): Map<String, Any?> {
        val s = outcome.stats
        return mapOf(
            "phase" to s.phase.name.lowercase(),
            "end_reason" to s.endReason.wire,
            "exchanges" to s.exchanges,
            "transceives" to s.transceives,
            "batches" to s.batches,
            "duration_ms" to s.durationMs,
            "valid_count" to s.validCount,
            "unknown_count" to s.unknownSizeCount,
            "exponent_anomalies" to s.unitExponentAnomalies,
            "non_ok_status" to s.nonOkStatusWords,
            "release_sent" to s.releaseSent,
            "release_confirmed" to s.releaseConfirmed,
            "released_by_pen" to s.releasedByPen,
            "aborted_by_pen" to s.abortedByPen,
            "rlre_sent" to s.rlreSent,
            "error_class" to s.errorClass,
            "model" to (outcome.model ?: ""),
        )
    }

    private fun stopScan(result: MethodChannel.Result) {
        if (BuildConfig.DEBUG) Log.d(TAG, "Stopping NovoPen NFC scan")
        if (sessionRunning) {
            // 🩺 Balík P: přenos běží ⇒ NEvypínat pole uprostřed. Relace se
            // zastaví mezi výměnami, pošle RLRQ a výsledek dojde jako
            // SCAN_CANCELLED přes pendingResult.
            cancelRequested = true
            result.success(null)
            return
        }
        releaseReader()
        val pr = pendingResult
        pendingResult = null
        pr?.error("SCAN_CANCELLED", "Scan was cancelled by user", null)
        result.success(null)
    }

    /** Vypnout reader mode čtení pera a vrátit pasivní odchyt NFC (M117). */
    private fun releaseReader() {
        if (readerModeOn) {
            try {
                NfcAdapter.getDefaultAdapter(activity)?.disableReaderMode(activity)
            } catch (_: Exception) {
            }
            readerModeOn = false
        }
        try {
            onReaderReleased()
        } catch (e: Exception) {
            Log.w(TAG, "re-enable passive NFC failed: ${e.message}")
        }
    }

    // AUD7-026: krátký, nereverzibilní otisk serialu pera pro debug logy — plný
    // serial (identifikátor zdravotnického zařízení) se NIKDY neloguje.
    private fun shortHash(serial: String?): String {
        if (serial.isNullOrEmpty()) return "none"
        return try {
            val digest = java.security.MessageDigest.getInstance("SHA-256")
                .digest(serial.toByteArray(Charsets.UTF_8))
            digest.joinToString("") { "%02x".format(it.toInt() and 0xFF) }.take(8)
        } catch (e: Exception) {
            "err"
        }
    }

    fun cleanup() {
        cancelRequested = true
        if (readerModeOn) {
            try {
                NfcAdapter.getDefaultAdapter(activity)?.disableReaderMode(activity)
            } catch (_: Exception) {
            }
            readerModeOn = false
        }
        pendingResult = null
    }
}
