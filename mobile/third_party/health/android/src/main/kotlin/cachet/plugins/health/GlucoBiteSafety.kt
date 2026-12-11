package cachet.plugins.health

import android.util.Log
import io.flutter.plugin.common.MethodChannel.Result
import kotlinx.coroutines.CoroutineExceptionHandler

/*
 * ⭐⭐ GLUCOBITE-FORK — tenhle soubor v upstreamu `health` NENÍ.
 *
 * PROČ EXISTUJE (2026-09-09):
 *   Upstream (`health` 13.3.1) staví scope jako
 *   `CoroutineScope(SupervisorJob() + Dispatchers.Main)` — ⛔ BEZ
 *   `CoroutineExceptionHandler`. Každá výjimka, která uteče z těla
 *   `scope.launch { … }`, tím pádem doputuje na `Thread.uncaughtExceptionHandler`
 *   hlavního vlákna = ⛔ SMRT CELÉHO PROCESU. A v tom samém procesu běží
 *   `BackgroundService` s hypo alarmy (manifest bez `android:process` —
 *   ⛔ záměrně, viz docs/CLAUDE-KNOWLEDGE-GOTCHAS.md „Alarmová služba do
 *   vlastního OS procesu — ZAMÍTNUTO").
 *
 * CO TU JE:
 *   1. `glucoBiteCoroutineExceptionHandler` — POSLEDNÍ záchytná síť pro scope.
 *      S `SupervisorJob` se neošetřená výjimka dítěte nepropaguje na rodiče,
 *      ale předá se handleru z kontextu. Bez handleru → pád procesu.
 *      S handlerem → zalogovat a žít dál. ⭐ Chytá i to, co upstream
 *      `catch (e: Exception)` NEchytí (`Error`: NoSuchMethodError,
 *      NoClassDefFoundError při nesouladu HC SDK, OutOfMemoryError…).
 *      ⚠️ Cena: když se sem výjimka dostane, Flutter `result` už NIKDO
 *      neodpoví → Dart Future visí (appka má na volání timeouty). Visící
 *      Future je HORŠÍ než chyba, ale ⛔ NESROVNATELNĚ lepší než mrtvé alarmy.
 *      Proto je handler jen síť; primární cesta je bod 2.
 *   2. `safeReplyError` — odpověď Flutteru z `catch (e: Throwable)`, která
 *      ⛔ sama nesmí vyhodit. `Result.error()` vyhazuje IllegalStateException
 *      „Reply already submitted", když už se odpovědělo — a výjimka uvnitř
 *      `catch` by šla rovnou do bodu 1 (přežije se, ale Dart by dostal nic).
 *
 * ⛔ CO TU NENÍ A NEBUDE: `Thread.setDefaultUncaughtExceptionHandler` se
 *    spolknutím výjimky. Výjimka přichází na main thread přes
 *    `Dispatchers.Main`; spolknout ji tam = mrtvý Looper = ANR, ne záchrana.
 *
 * 🪤 PŘI UPGRADU UPSTREAMU: tenhle soubor jen zkopíruj do nové verze
 *    (package `cachet.plugins.health` musí zůstat). Návod:
 *    mobile/third_party/health/README-GLUCOBITE-FORK.md
 */

/** Tag do logcatu — hledej `FLUTTER_HEALTH::GLUCOBITE`. */
internal const val GLUCOBITE_TAG = "FLUTTER_HEALTH::GLUCOBITE"

/** Kód chyby, který přijde do Dartu jako `PlatformException.code`. */
internal const val GLUCOBITE_ERROR_CODE = "HEALTH_CONNECT_NATIVE"

/**
 * ⭐ Záchytná síť scope. Loguje a NEPADÁ. Viz hlavičku souboru.
 *
 * Používá se v `HealthPlugin.onAttachedToEngine`:
 * `CoroutineScope(SupervisorJob() + Dispatchers.Main + glucoBiteCoroutineExceptionHandler)`.
 */
internal val glucoBiteCoroutineExceptionHandler =
        CoroutineExceptionHandler { _, throwable ->
            Log.e(
                    GLUCOBITE_TAG,
                    "Uncaught exception in health plugin coroutine (process kept alive): " +
                            "${throwable.javaClass.name}: ${throwable.message}"
            )
            Log.e(GLUCOBITE_TAG, throwable.stackTraceToString())
        }

/**
 * ⭐ Odpoví Flutteru chybou a ⛔ nikdy sama nevyhodí.
 *
 * @param result Flutter callback, který má být zodpovězen
 * @param where jméno operace do logu (např. "hasPermissions")
 * @param e co se stalo
 */
internal fun safeReplyError(result: Result, where: String, e: Throwable) {
    Log.e(GLUCOBITE_TAG, "$where failed: ${e.javaClass.name}: ${e.message}")
    Log.e(GLUCOBITE_TAG, e.stackTraceToString())
    try {
        result.error(GLUCOBITE_ERROR_CODE, "$where: ${e.javaClass.simpleName}: ${e.message}", null)
    } catch (replyError: Throwable) {
        // Typicky IllegalStateException "Reply already submitted" — odpověď už
        // odešla (nebo kanál umřel). Nemáme komu odpovídat; jen to zapíšeme.
        Log.w(GLUCOBITE_TAG, "$where: could not deliver error to Flutter: ${replyError.message}")
    }
}
