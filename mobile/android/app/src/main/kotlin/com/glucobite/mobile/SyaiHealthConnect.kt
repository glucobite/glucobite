package com.glucobite.mobile

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.BloodGlucoseRecord
import androidx.health.connect.client.records.metadata.DataOrigin
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.Instant
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/**
 * SYAI-HC (11. 11. 2026): glykemie ze Syai PRES HEALTH CONNECT.
 *
 * PROC: appka Syai posila broadcast `SYAI_TAG_APP` adresne jen do AndroidAPS
 * (overeno na telefonu majitele 11. 11. 2026: bez AAPS ho Android zahodi,
 * k nam nedojde). Do Health Connectu ale glykemii zapisuje prubezne i na
 * pozadi (zpozdeni 2-5 min). Majitel: "normalne se tohle CGM bude chovat
 * stejne jako jakekoliv jine -> jen je treba hlidat Stari hodnoty CGM";
 * cesta je DOCASNA, nez Syai prida sdileni s nami.
 *
 * JAK:
 *  - vlastni vlakno v procesu appky (spousti ho [SyaiHealthConnectStart] pri
 *    kazdem startu procesu - i kdyz proces nastartuje jen monitorovaci
 *    sluzba po restartu telefonu); tik kazdych [TIK_S] s;
 *  - cte JEN zaznamy `BloodGlucoseRecord`, ktere zapsala appka
 *    `com.syai.tag` (`dataOriginFilter`; puvod eviduje sam Health Connect,
 *    jina appka ho nepodvrhne);
 *  - prevede je na tvar zpravy broadcastu a preda
 *    [SyaiBroadcastReceiver.pripisZHealthConnect] => STEJNA fronta, stejne
 *    kontroly, alarmy, server i kalkulacka beze zmeny. Hlidac fronty v Dartu
 *    (60 s) zmenu fronty pozna a hned spusti cyklus (alarm do ~1 min).
 *
 * STARI HODNOTY se hlida tam, kde vzdy (15 min pro alarmy i kalkulacku,
 * nezavisle na zdroji). Do fronty jde CAS MERENI z Health Connectu, ne cas
 * precteni => zpozdeny zaznam se nikdy nevyda za cerstvy.
 *
 * SETRNOST (limity Health Connectu na pocet cteni): kdy cist rozhoduje
 * [SyaiHcRozvrh.maCist] (RUN10 / SYAI-HC-S2: dalsi mereni "na rade" az po
 * 7 min, v tichu jen kazde 3 min). Kazde volani HC ma casovy limit
 * [SyaiHcRozvrh.sLimitem] (S3). Po chybe pauza [PAUZA_PO_CHYBE_MS].
 *
 * BEZPECNOST PROCESU: v tomhle procesu bezi monitorovaci sluzba s hypo
 * alarmem => VSECHNO v try/catch(Throwable), nic se nevyhazuje ven, nic se
 * neloguje (PHI). Bez opravneni / bez Health Connectu / Syai vypnute =>
 * tik nic nedela.
 */
object SyaiHealthConnect {

    const val TIK_S = 60L
    const val PAUZA_PO_CHYBE_MS = 5L * 60 * 1000
    const val OKNO_PRVNI_MS = 24L * 60 * 60 * 1000
    const val OKNO_MS = 3L * 60 * 60 * 1000
    const val MAX_POLOZEK_DAVKY = 500
    const val MAX_STRANEK = 10
    const val SOUBOR_STAV = "hc_stav.json"

    val OPRAVNENI_GLUKOZA: String =
        HealthPermission.getReadPermission(BloodGlucoseRecord::class)
    const val OPRAVNENI_POZADI = "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"

    private var planovac: ScheduledExecutorService? = null

    @Volatile private var posledniMereniMs: Long = 0L
    @Volatile private var posledniCteniMs: Long = 0L
    @Volatile private var posledniChybaMs: Long = 0L

    /** Casy mereni uz predane prijimaci (jen vlakno `syai-hc`). */
    private val predano = object : LinkedHashSet<Long>() {
        override fun add(element: Long): Boolean {
            val r = super.add(element)
            if (size > MAX_PAMATOVANYCH) remove(iterator().next())
            return r
        }
    }
    const val MAX_PAMATOVANYCH = 2000

    /** Spusti tik (jednou za proces; dalsi volani nic nedela). */
    @Synchronized
    fun spust(context: Context) {
        if (planovac != null) return
        try {
            val app = context.applicationContext
            val p = Executors.newSingleThreadScheduledExecutor { r ->
                Thread(r, "syai-hc").apply { isDaemon = true }
            }
            p.scheduleWithFixedDelay({ tik(app) }, 20L, TIK_S, TimeUnit.SECONDS)
            planovac = p
        } catch (e: Throwable) {
            // bez ctenare HC appka bezi dal (Syai jen nedodava)
        }
    }

    fun maOpravneni(context: Context, opravneni: String): Boolean? {
        return try {
            if (Build.VERSION.SDK_INT >= 34) {
                ContextCompat.checkSelfPermission(context, opravneni) ==
                    PackageManager.PERMISSION_GRANTED
            } else {
                // Android 13 a starsi: HC je samostatna appka, dotaz je IPC.
                val klient = HealthConnectClient.getOrCreate(context)
                SyaiHcRozvrh.sLimitem {
                    klient.permissionController.getGrantedPermissions().contains(opravneni)
                }
            }
        } catch (e: Throwable) {
            null
        }
    }

    fun dostupne(context: Context): Boolean {
        return try {
            HealthConnectClient.getSdkStatus(context) == HealthConnectClient.SDK_AVAILABLE
        } catch (e: Throwable) {
            false
        }
    }

    /**
     * RUN10 / SYAI-HC-S4: umi Health Connect v telefonu cteni na pozadi?
     * true / false, null = nevime (chyba). Bez teto funkce nejde opravneni
     * "cteni na pozadi" udelit vubec => obrazovka rekne proc, misto "Povolit".
     */
    fun umiCteniNaPozadi(context: Context): Boolean? {
        return try {
            HealthConnectClient.getOrCreate(context).features.getFeatureStatus(
                HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND,
            ) == HealthConnectFeatures.FEATURE_STATUS_AVAILABLE
        } catch (e: Throwable) {
            null
        }
    }

    /** Stav pro obrazovku Syai (zadne hodnoty glykemie). */
    fun stav(context: Context): Map<String, Any?> {
        val dostupne = dostupne(context)
        val ulozeny = nactiStav(context)
        return mapOf(
            "dostupne" to dostupne,
            "glukoza" to if (dostupne) maOpravneni(context, OPRAVNENI_GLUKOZA) else false,
            "pozadi" to if (dostupne) maOpravneni(context, OPRAVNENI_POZADI) else false,
            "pozadi_umi" to if (dostupne) umiCteniNaPozadi(context) else null,
            "posledni_cteni_ms" to ulozeny.optLong("posledni_cteni_ms", 0L),
            "posledni_mereni_ms" to ulozeny.optLong("posledni_mereni_ms", 0L),
            "chyba" to (if (ulozeny.isNull("chyba")) null else ulozeny.optString("chyba")),
        )
    }

    private fun tik(context: Context) {
        try {
            val slozka = File(context.filesDir, SyaiBroadcastReceiver.SLOZKA)
            // Syai vypnute => nic (stejna brana jako broadcast).
            if (!File(slozka, SyaiBroadcastReceiver.SOUBOR_ZAPNUTO).exists()) return
            val ted = System.currentTimeMillis()
            if (posledniChybaMs > 0L && ted - posledniChybaMs < PAUZA_PO_CHYBE_MS) return
            if (!SyaiHcRozvrh.maCist(ted, posledniMereniMs, posledniCteniMs)) return
            if (!dostupne(context)) {
                zapisStav(context, slozka, ted, "hc_nedostupne")
                return
            }
            if (maOpravneni(context, OPRAVNENI_GLUKOZA) != true) {
                zapisStav(context, slozka, ted, "chybi_opravneni")
                return
            }
            precti(context, ted)
            posledniCteniMs = ted
            posledniChybaMs = 0L
            zapisStav(context, slozka, ted, null)
        } catch (e: Throwable) {
            posledniChybaMs = System.currentTimeMillis()
            try {
                val slozka = File(context.filesDir, SyaiBroadcastReceiver.SLOZKA)
                // Jen druh chyby (napr. SecurityException = chybi cteni na
                // pozadi), ⛔ zadna zprava ani hodnoty.
                zapisStav(context, slozka, posledniChybaMs, e.javaClass.simpleName)
            } catch (e2: Throwable) {
                // nic
            }
        }
    }

    private fun precti(context: Context, ted: Long) {
        val klient = HealthConnectClient.getOrCreate(context)
        val okno = if (posledniMereniMs == 0L) OKNO_PRVNI_MS else OKNO_MS
        val od = Instant.ofEpochMilli(ted - okno)
        // +5 min: hodiny telefonu a Syai se muzou lisit (budoucnost hlida Dart).
        val doCasu = Instant.ofEpochMilli(ted + 5L * 60 * 1000)
        val polozky = ArrayList<JSONObject>()
        var nejnovejsi = posledniMereniMs
        var token: String? = null
        var stranek = 0
        do {
            val odpoved = SyaiHcRozvrh.sLimitem {
                klient.readRecords(
                    ReadRecordsRequest(
                        recordType = BloodGlucoseRecord::class,
                        timeRangeFilter = TimeRangeFilter.between(od, doCasu),
                        dataOriginFilter = setOf(DataOrigin(SyaiBroadcastReceiver.BALICEK_SYAI)),
                        pageToken = token,
                    ),
                )
            }
            for (z in odpoved.records) {
                // Pojistka nad filtrem: jen to, co zapsala appka Syai.
                if (z.metadata.dataOrigin.packageName != SyaiBroadcastReceiver.BALICEK_SYAI) continue
                val ms = z.time.toEpochMilli()
                val mgdl = z.level.inMilligramsPerDeciliter
                if (ms <= 0L || mgdl.isNaN() || mgdl.isInfinite()) continue
                if (ms > nejnovejsi) nejnovejsi = ms
                // Uz predane v tomhle procesu preskocit (citace by jinak
                // hlasily "zprava" kazdou minutu). Podle MNOZINY casu, ⛔ ne
                // "jen novejsi nez posledni": pozde zapsane starsi mereni
                // (Syai dohani po vypadku Bluetooth) se tak neztrati. Po
                // startu procesu se preda cele okno - duplicity odfiltruje
                // `pripsano.txt` v prijimaci.
                if (predano.contains(ms)) continue
                val p = JSONObject()
                p.put("type", "sgv")
                p.put("date", ms)
                p.put("sgv", mgdl)
                polozky.add(p)
            }
            token = odpoved.pageToken
            stranek++
        } while (!token.isNullOrEmpty() && stranek < MAX_STRANEK)

        if (polozky.isNotEmpty()) {
            polozky.sortBy { it.optLong("date") }
            val prijimac = SyaiBroadcastReceiver()
            var i = 0
            while (i < polozky.size) {
                val davka = JSONArray()
                val konec = minOf(i + MAX_POLOZEK_DAVKY, polozky.size)
                for (j in i until konec) davka.put(polozky[j])
                // Za predane se oznaci AZ PO uspesnem zapisu (-1 = chyba =>
                // priste znovu; nikdy ztrata, nanejvys duplicita).
                if (prijimac.pripisZHealthConnect(context, davka.toString()) >= 0) {
                    for (j in i until konec) predano.add(polozky[j].optLong("date"))
                }
                i = konec
            }
        }
        posledniMereniMs = nejnovejsi
    }

    private fun nactiStav(context: Context): JSONObject {
        return try {
            val soubor = File(File(context.filesDir, SyaiBroadcastReceiver.SLOZKA), SOUBOR_STAV)
            if (soubor.exists()) JSONObject(soubor.readText()) else JSONObject()
        } catch (e: Throwable) {
            JSONObject()
        }
    }

    /** Maly soubor pro diagnostiku na obrazovce Syai (casy + druh chyby). */
    private fun zapisStav(context: Context, slozka: File, cteniMs: Long, chyba: String?) {
        try {
            if (!slozka.exists()) return
            val o = JSONObject()
            o.put("posledni_cteni_ms", cteniMs)
            o.put("posledni_mereni_ms", posledniMereniMs)
            o.put("chyba", chyba ?: JSONObject.NULL)
            val docasny = File(slozka, "$SOUBOR_STAV.tmp")
            docasny.writeText(o.toString())
            docasny.renameTo(File(slozka, SOUBOR_STAV))
        } catch (e: Throwable) {
            // jen diagnostika
        }
    }
}

/**
 * Spoustec ctenare Health Connectu pri startu procesu (ContentProvider se
 * vytvori pri KAZDEM startu procesu appky - i kdyz ho po restartu telefonu
 * nastartuje jen monitorovaci sluzba, bez obrazovky). Nic neposkytuje.
 */
class SyaiHealthConnectStart : ContentProvider() {
    override fun onCreate(): Boolean {
        try {
            context?.let { SyaiHealthConnect.spust(it) }
        } catch (e: Throwable) {
            // nikdy neshodit start appky
        }
        return true
    }

    override fun query(
        uri: Uri,
        projection: Array<out String>?,
        selection: String?,
        selectionArgs: Array<out String>?,
        sortOrder: String?,
    ): Cursor? = null

    override fun getType(uri: Uri): String? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0
    override fun update(
        uri: Uri,
        values: ContentValues?,
        selection: String?,
        selectionArgs: Array<out String>?,
    ): Int = 0
}
