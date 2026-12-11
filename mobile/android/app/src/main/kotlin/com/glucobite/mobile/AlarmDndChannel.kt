package com.glucobite.mobile

import android.app.Activity
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import android.provider.Settings
import android.util.Log
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

/**
 * DND bypass pro hypoglykemický alarm (2026-08-31).
 *
 * `flutter_local_notifications` 17.2.4 `setBypassDnd()` NIKDY nevolá —
 * `AndroidNotificationChannel` takové pole nemá a nativní
 * `setupNotificationChannel` nastavuje jen popis/skupinu/zvuk/vibrace/světla/
 * badge. Tenhle soubor je proto jediná cesta, jak hypo alarm dostat přes
 * režim Nerušit.
 *
 * ⚠️ TŘI PRAVIDLA, KTERÁ SE TU MUSÍ DODRŽET (jinak se to nedá vrátit):
 *
 *  1. `setBypassDnd(true)` se **tiše zahodí**, pokud aplikace nemá přístup
 *     k politice Nerušit. Dokumentace: „Apps with Do Not Disturb policy access
 *     […] can set up their own channels this way […] Otherwise, this value is
 *     only modifiable by the system and the notification ranker."
 *     https://developer.android.com/reference/android/app/NotificationChannel#setBypassDnd(boolean)
 *
 *  2. Vlastnosti kanálu **už nejdou změnit po vytvoření** — „All other fields
 *     are ignored for channels that already exist."
 *     https://developer.android.com/reference/android/app/NotificationManager#createNotificationChannel(android.app.NotificationChannel)
 *
 *  3. Smazat a založit znovu se stejným ID **NEPOMŮŽE** — „If you create a new
 *     channel with this same id, the deleted channel will be un-deleted with
 *     all of the same settings it had before it was deleted."
 *     https://developer.android.com/reference/android/app/NotificationManager#deleteNotificationChannel(java.lang.String)
 *
 * Proto: kanál se založí **jen když je oprávnění UŽ udělené**, a hned po
 * založení se stav **přečte zpátky** přes `canBypassDnd()`. Nikdy nehlásíme
 * úspěch, který jsme neověřili. Kdyby se kanál založil bez bypassu, zůstal by
 * bez něj natrvalo a museli bychom vymýšlet další ID.
 *
 * ⛔ ROZSAH: jediný kanál, který smí přebít Nerušit, je hypoglykémie.
 * Připomínka dávky ve tři ráno je obtěžování; hypoglykémie ne.
 */
object AlarmDndChannel {

    const val CHANNEL = "com.glucobite/alarm_dnd"

    /**
     * ⚠️ ID se NESMÍ recyklovat ani „opravovat" smazáním — viz pravidlo 3.
     * Musí zůstat v souladu s `AlarmDndService.bypassLowChannelId` v Dartu.
     */
    const val BYPASS_CHANNEL_ID = "cgm_alarm_low_dnd"

    private const val CHANNEL_NAME = "Nízká glykémie (přebíjí Nerušit)"
    private const val CHANNEL_DESC =
        "Alarm při nízké glykémii. Zazní i v režimu Nerušit a v hlasitosti " +
            "budíku — aby vás v noci probudil."

    private const val TAG = "AlarmDnd"

    fun register(activity: Activity, messenger: BinaryMessenger) {
        MethodChannel(messenger, CHANNEL).setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "isPolicyAccessGranted" ->
                        result.success(isPolicyAccessGranted(activity))
                    "openPolicyAccessSettings" ->
                        result.success(openPolicyAccessSettings(activity))
                    "ensureBypassChannel" ->
                        result.success(ensureBypassChannel(activity))
                    "isBypassChannelReady" ->
                        result.success(isBypassChannelReady(activity))
                    // M45 (2026-09-25): jen ČTE a UKAZUJE — ⛔ nic nemění.
                    "channelAudibility" ->
                        result.success(
                            channelAudibility(activity, call.argument<String>("channelId")),
                        )
                    "openChannelSettings" ->
                        result.success(
                            openChannelSettings(activity, call.argument<String>("channelId")),
                        )
                    else -> result.notImplemented()
                }
            } catch (e: Exception) {
                // Alarmová cesta: chyba tady nesmí shodit nic dalšího.
                Log.w(TAG, "${call.method} selhalo: ${e.message}", e)
                result.error("ALARM_DND_ERROR", e.message, null)
            }
        }
    }

    private fun manager(context: Context): NotificationManager? =
        context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager

    /** Má aplikace udělený přístup k politice Nerušit? (API 23+) */
    fun isPolicyAccessGranted(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return false
        return try {
            manager(context)?.isNotificationPolicyAccessGranted == true
        } catch (e: Exception) {
            Log.w(TAG, "isNotificationPolicyAccessGranted selhalo: ${e.message}")
            false
        }
    }

    /**
     * Otevři systémovou obrazovku pro udělení přístupu.
     * Dokumentace varuje, že odpovídající Activity nemusí existovat —
     * proto ta kontrola (a `false` místo pádu).
     */
    fun openPolicyAccessSettings(activity: Activity): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return false
        return try {
            val intent = Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS)
            if (intent.resolveActivity(activity.packageManager) == null) {
                Log.w(TAG, "Obrazovka přístupu k Nerušit na tomhle zařízení není")
                return false
            }
            activity.startActivity(intent)
            true
        } catch (e: Exception) {
            Log.w(TAG, "openPolicyAccessSettings selhalo: ${e.message}")
            false
        }
    }

    /** Existuje kanál a PROKAZATELNĚ přebíjí Nerušit? (nic nezakládá) */
    fun isBypassChannelReady(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return false
        return try {
            manager(context)?.getNotificationChannel(BYPASS_CHANNEL_ID)
                ?.canBypassDnd() == true
        } catch (e: Exception) {
            Log.w(TAG, "isBypassChannelReady selhalo: ${e.message}")
            false
        }
    }

    /**
     * M45 (2026-09-25): syrová fakta o tom, jestli kanál [channelId] vůbec
     * může ZAZNÍT. `canBypassDnd()` samo nestačí — uživatel může kanál
     * v systému přepnout na „Tichý" (importance LOW), vzít mu zvuk nebo
     * vypnout oznámení celé aplikace, a bypass pak nic nezachrání.
     *
     * ⛔ JEN ČTENÍ. Kanál se tu nezakládá ani nemění — volbu uživatele
     * nepřepisujeme (Q0 A). Rozhodnutí „slyšitelný ano/ne/nevíme" dělá Dart
     * (`AlarmDndService.evaluateChannelAudible`), tady se jen sbírají fakta:
     *
     *  - `notificationsEnabled` (Boolean?) — `areNotificationsEnabled()`,
     *  - `exists` (Boolean) — kanál na zařízení existuje,
     *  - `importance` (Int?) — `NotificationChannel.getImportance()`,
     *  - `hasSound` (Boolean?) — `NotificationChannel.getSound() != null`.
     */
    fun channelAudibility(context: Context, channelId: String?): Map<String, Any?> {
        val nm = manager(context)
        val enabled: Boolean? = try {
            nm?.areNotificationsEnabled()
        } catch (e: Exception) {
            Log.w(TAG, "areNotificationsEnabled selhalo: ${e.message}")
            null
        }
        var exists = false
        var importance: Int? = null
        var hasSound: Boolean? = null
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
            nm != null &&
            !channelId.isNullOrEmpty()
        ) {
            try {
                val ch = nm.getNotificationChannel(channelId)
                if (ch != null) {
                    exists = true
                    importance = ch.importance
                    hasSound = ch.sound != null
                }
            } catch (e: Exception) {
                Log.w(TAG, "getNotificationChannel($channelId) selhalo: ${e.message}")
            }
        }
        return hashMapOf(
            "notificationsEnabled" to enabled,
            "exists" to exists,
            "importance" to importance,
            "hasSound" to hasSound,
        )
    }

    /**
     * M45: otevři systémové nastavení kanálu [channelId] (když kanál ještě
     * neexistuje nebo jsou vypnutá oznámení celé appky, tak nastavení
     * oznámení aplikace). ⛔ Jen otevře obrazovku — nic nemění za uživatele.
     */
    fun openChannelSettings(activity: Activity, channelId: String?): Boolean {
        return try {
            val nm = manager(activity)
            val channelExists = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
                !channelId.isNullOrEmpty() &&
                nm?.getNotificationChannel(channelId) != null
            val appEnabled = nm?.areNotificationsEnabled() != false
            val intent = if (channelExists && appEnabled) {
                Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).apply {
                    putExtra(Settings.EXTRA_APP_PACKAGE, activity.packageName)
                    putExtra(Settings.EXTRA_CHANNEL_ID, channelId)
                }
            } else {
                Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
                    putExtra(Settings.EXTRA_APP_PACKAGE, activity.packageName)
                }
            }
            if (intent.resolveActivity(activity.packageManager) == null) {
                Log.w(TAG, "Obrazovka nastavení kanálu na tomhle zařízení není")
                return false
            }
            activity.startActivity(intent)
            true
        } catch (e: Exception) {
            Log.w(TAG, "openChannelSettings selhalo: ${e.message}")
            false
        }
    }

    /**
     * Založ kanál s bypassem, pokud ještě není — a vrať OVĚŘENÝ výsledek.
     *
     * Bez uděleného oprávnění se ZÁMĚRNĚ nic nezakládá: kanál by vznikl
     * s `bypassDnd=false` a to už by se nedalo napravit (pravidla 2 a 3).
     */
    fun ensureBypassChannel(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return false
        val nm = manager(context) ?: return false
        try {
            val existing = nm.getNotificationChannel(BYPASS_CHANNEL_ID)
            if (existing != null) {
                // Existuje — vlastnosti už nezměníme, jen řekneme pravdu.
                return existing.canBypassDnd()
            }
            if (!isPolicyAccessGranted(context)) {
                Log.i(TAG, "Bez přístupu k Nerušit kanál NEzakládám (bylo by to nevratné)")
                return false
            }

            val channel = NotificationChannel(
                BYPASS_CHANNEL_ID,
                CHANNEL_NAME,
                NotificationManager.IMPORTANCE_HIGH,
            ).apply {
                description = CHANNEL_DESC
                enableVibration(true)
                enableLights(true)
                setBypassDnd(true)
                setShowBadge(true)
                // USAGE_ALARM = zvuk jde přes hlasitost budíku, ne notifikací.
                // (Dokumentace to popisuje jako vodítko pro „more refined volume
                //  or routing decisions" — DND to samo o sobě NEpřebíjí, to dělá
                //  výhradně setBypassDnd výše.)
                val attrs = AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build()
                val sound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
                    ?: Settings.System.DEFAULT_NOTIFICATION_URI
                setSound(sound, attrs)
            }
            nm.createNotificationChannel(channel)

            // ⭐ Přečti zpátky. Nikdy netvrdit úspěch, který není ověřený.
            val ok = nm.getNotificationChannel(BYPASS_CHANNEL_ID)?.canBypassDnd() == true
            Log.i(TAG, "Kanál $BYPASS_CHANNEL_ID založen, bypassDnd=$ok")
            return ok
        } catch (e: Exception) {
            Log.w(TAG, "ensureBypassChannel selhalo: ${e.message}", e)
            return false
        }
    }
}
