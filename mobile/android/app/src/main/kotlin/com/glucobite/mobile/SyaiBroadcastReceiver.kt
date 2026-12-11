package com.glucobite.mobile

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.security.MessageDigest

/**
 * SYAI (vlna Syai + R1 + Tvuj server, S1, 27. 10. 2026): prijem glykemie
 * z oficialni aplikace Syai (Android Intent broadcast).
 *
 * Fakta o zprave (akce, extras `collection` / `data`, pole `type` / `date` /
 * `sgv` / `direction`) jsou zjistena z dokumentace AndroidAPS (runbook Syai
 * par. 10.1). Kod je napsany od nuly - z AndroidAPS / xDrip+ se nic nekopiruje.
 *
 * IZOLACE ALARMOVE CESTY (runbook vlny par. 3.5):
 *  - zadny Flutter, zadna databaze, zadna sit, zadne vypocty; jen kontrola
 *    TVARU zpravy a pripsani radku do fronty v `filesDir/syai/` (< 10 ms);
 *  - cokoli selze => nic se nezapise a prijimac skonci (nikdy nespadne);
 *  - rozsah hodnot (0,5-40 mmol/L) a cas z budoucnosti kontroluje az Dart
 *    (`syai_fronta.dart`) STEJNYM pravidlem jako Dexcom - jedno misto pravidla.
 *
 * BRANA: soubor `filesDir/syai/zapnuto` neexistuje => zprava se zahodi
 * a nic se nezapise (ani citac). Zapina / vypina ho Dart (`syai_nastaveni.dart`).
 *
 * FRONTA JEN PRIDAVANIM: kazda polozka = jeden JSON radek, jednim zapisem
 * v rezimu append. Dart frontu NIKDY neprepisuje ani nezkracuje (kurzor podle
 * monotonniho `prijato`). Prekroci-li dil `MAX_BAJTU_DILU`, prejmenuje se
 * (atomicky) na `fronta.<N>.jsonl` (N = nejvyssi existujici + 1, prvni
 * otoceni = `fronta.1.jsonl` jako driv) a zacne novy - Dart cte vsechny dily,
 * nejnovejsi prvni.
 * onReceive bezi na hlavnim vlakne => zapisy z prijimace jsou serializovane.
 *
 * V-1 (KONTROLA vlny Syai, 27. 10. 2026; majitel: "dulezite je hlavne nikdy
 * o zadna data neprijit"):
 *  (a) Syai posila i starsi body znovu => pripise se jen polozka, jejiz `date`
 *      jeste NENI mezi poslednimi pripsanymi (`pripsano.txt`, nejvys
 *      `MAX_PAMATOVANYCH_DATE` cisel). Jedno vyhledani v mnozine, zadny
 *      vypocet. Na rozdil od "jen date > posledni" se neztrati ani pozde
 *      dorucene starsi mereni (backfill). Soubor chybi / nejde precist =>
 *      pripise se vse (duplicity resi Dart klicem idempotence).
 *  (b) Prijimac dily NIKDY nemaze ani neprepisuje (otoceni vzdy na nove
 *      cislo). Potvrzene dily maze az Dart (`SyaiFronta.uklidDilu`) - jen
 *      dily, jejichz vsechny radky jsou za OBEMA kurzory (push i DB).
 *
 * OVERENI ODESILATELE = JEN VAROVANI (rozhodnuti majitele 25. 10. 2026):
 * k radku se pripise `odesilatel` (Android 14+ `sentFromPackage`, jinak null)
 * a `podpis_sha256` NAINSTALOVANE aplikace `com.syai.tag` (null = neni).
 * Hodnota se bere VZDY; nesoulad vyhodnoti Dart (`syai_varovani.dart`).
 *
 * Konstanty MUSI sedet s `lib/core/services/syai/syai_klice.dart`
 * (hlida test `syai_kontrakt_kotlin_dart_2026_10_27_test.dart`).
 * Soukromi: nic se neloguje (ani hodnota, ani cas).
 */
class SyaiBroadcastReceiver : BroadcastReceiver() {

    companion object {
        const val AKCE = "info.nightscout.androidaps.action.SYAI_TAG_APP"
        const val BALICEK_SYAI = "com.syai.tag"
        const val SLOZKA = "syai"
        const val SOUBOR_ZAPNUTO = "zapnuto"
        const val SOUBOR_FRONTA = "fronta.jsonl"
        const val SOUBOR_FRONTA_STARA = "fronta.1.jsonl"
        const val SOUBOR_CITACE = "citace.json"
        const val SOUBOR_PRIPSANO = "pripsano.txt"
        const val PREDPONA_DILU = "fronta."
        const val PRIPONA_DILU = ".jsonl"
        const val MAX_BAJTU_DILU = 200000L

        /** V-1 (a): kolik poslednich pripsanych `date` si pamatovat. */
        const val MAX_PAMATOVANYCH_DATE = 2000

        /** Ochrana proti obri zprave (podvrh): vic znaku `data` => cela zahodit. */
        const val MAX_ZNAKU_DATA = 512 * 1024

        /** Ochrana proti obri zprave: vic polozek => cela zahodit. */
        const val MAX_POLOZEK = 600

        /** Posledni pridelene `prijato` v tomto procesu (monotonnost). */
        @Volatile
        private var posledniPrijato: Long = 0L

        /**
         * SYAI-HC (11. 11. 2026): do fronty pise i ctenar Health Connectu
         * (`SyaiHealthConnect.kt`, vlastni vlakno) => zapis z obou cest
         * VZDY pod timhle zamkem (jinak by se mohl rozejit `prijato`,
         * `pripsano.txt` nebo otoceni dilu).
         */
        val ZAMEK = Any()
    }

    override fun onReceive(context: Context, intent: Intent) {
        try {
            if (intent.action != AKCE) return
            val slozka = File(context.filesDir, SLOZKA)
            // Brana: Syai vypnute => nic nezapisovat (ani citac).
            if (!File(slozka, SOUBOR_ZAPNUTO).exists()) return
            synchronized(ZAMEK) {
                zpracuj(context, slozka, intent)
            }
        } catch (e: Throwable) {
            // Nikdy nespadnout - chyba Syai nesmi ovlivnit nic dalsiho.
        }
    }

    /**
     * SYAI-HC (11. 11. 2026, majitel: "pojdme do toho rovnou to spust a
     * udelej"): appka Syai posila broadcast adresne jen do AndroidAPS, takze
     * k nam nedojde. Do Health Connectu ale glykemii zapisuje. Ctenar HC
     * (`SyaiHealthConnect.kt`) cte JEN zaznamy, ktere tam zapsala appka
     * `com.syai.tag` (puvod overuje sam Health Connect), prevede je na
     * stejny tvar zpravy jako broadcast a preda je SEM => fronta, alarmy,
     * server i kalkulacka beze zmeny.
     *
     * `data` = JSON pole polozek `{"type":"sgv","date":<ms>,"sgv":<mg/dL>}`.
     * Odesilatel = `com.syai.tag` (z `dataOrigin` Health Connectu).
     * Vraci pocet nove pripsanych mereni (0 = nic noveho / Syai vypnute),
     * -1 = chyba zapisu (ctenar to zkusi znovu).
     */
    fun pripisZHealthConnect(context: Context, data: String): Int {
        return try {
            val slozka = File(context.filesDir, SLOZKA)
            // Stejna brana jako u broadcastu: Syai vypnute => nic.
            if (!File(slozka, SOUBOR_ZAPNUTO).exists()) return 0
            synchronized(ZAMEK) {
                zpracujData(context, slozka, "entries", data, BALICEK_SYAI)
            }
        } catch (e: Throwable) {
            -1
        }
    }

    private fun zpracuj(context: Context, slozka: File, intent: Intent) {
        zpracujData(
            context,
            slozka,
            intent.getStringExtra("collection"),
            intent.getStringExtra("data"),
            zjistiOdesilatele(),
        )
    }

    private fun zpracujData(
        context: Context,
        slozka: File,
        collection: String?,
        data: String?,
        odesilatel: String?,
    ): Int {
        var prijato = 0
        var zahozenoTvar = 0
        var duplicit = 0

        val radky = StringBuilder()

        if (collection != "entries" || data == null || data.length > MAX_ZNAKU_DATA) {
            zahozenoTvar++
        } else {
            val pole: JSONArray? = try {
                JSONArray(data)
            } catch (e: Exception) {
                null
            }
            if (pole == null || pole.length() > MAX_POLOZEK) {
                zahozenoTvar++
            } else {
                val podpis = otiskPodpisuSyai(context.packageManager)
                // V-1 (a): uz pripsana mereni (Syai posila i starsi znovu).
                val pamet = nactiPripsano(slozka)
                val videno = HashSet<Long>(pamet)
                for (i in 0 until pole.length()) {
                    val polozka = pole.opt(i)
                    val date = datePolozky(polozka)
                    if (date != null && videno.contains(date)) {
                        duplicit++
                        continue
                    }
                    val radek = radekFronty(polozka, odesilatel, podpis, slozka)
                    if (radek == null || date == null) {
                        zahozenoTvar++
                    } else {
                        radky.append(radek).append('\n')
                        videno.add(date)
                        pamet.add(date)
                        prijato++
                    }
                }
                if (radky.isNotEmpty()) {
                    // Pamet AZ PO pripsani do fronty (pad mezi tim = jen
                    // duplicita priste, nikdy ztrata).
                    pripisDoFronty(slozka, radky.toString())
                    zapisPripsano(slozka, pamet)
                }
            }
        }

        zapisCitace(slozka, prijato, zahozenoTvar, duplicit)
        return prijato
    }

    /** `date` polozky (epoch ms > 0), nebo null (spatny tvar). */
    private fun datePolozky(polozka: Any?): Long? {
        if (polozka !is JSONObject) return null
        val date = polozka.opt("date")
        if (date !is Number) return null
        val ms = date.toLong()
        return if (ms > 0L) ms else null
    }

    /**
     * V-1 (a): posledni pripsane `date` (nejstarsi prvni). Chybi / nejde
     * precist => prazdne (pripise se vse - duplicity resi Dart).
     */
    private fun nactiPripsano(slozka: File): ArrayList<Long> {
        val vysledek = ArrayList<Long>()
        try {
            val soubor = File(slozka, SOUBOR_PRIPSANO)
            if (!soubor.exists()) return vysledek
            for (r in soubor.readText().split('\n')) {
                val v = r.trim().toLongOrNull() ?: continue
                vysledek.add(v)
            }
        } catch (e: Throwable) {
            vysledek.clear()
        }
        return vysledek
    }

    /** Zapise poslednich `MAX_PAMATOVANYCH_DATE` cisel (tmp + prejmenovani). */
    private fun zapisPripsano(slozka: File, pamet: ArrayList<Long>) {
        try {
            val od = if (pamet.size > MAX_PAMATOVANYCH_DATE) {
                pamet.size - MAX_PAMATOVANYCH_DATE
            } else {
                0
            }
            val sb = StringBuilder()
            for (i in od until pamet.size) sb.append(pamet[i]).append('\n')
            val docasny = File(slozka, "$SOUBOR_PRIPSANO.tmp")
            docasny.writeText(sb.toString())
            docasny.renameTo(File(slozka, SOUBOR_PRIPSANO))
        } catch (e: Throwable) {
            // pamet neni dulezita pro alarmy (bez ni jen duplicity)
        }
    }

    /** Jedna polozka zpravy => JSON radek fronty, nebo null (spatny tvar). */
    private fun radekFronty(
        polozka: Any?,
        odesilatel: String?,
        podpis: String?,
        slozka: File,
    ): String? {
        if (polozka !is JSONObject) return null
        if (polozka.optString("type") != "sgv") return null
        val date = polozka.opt("date")
        val sgv = polozka.opt("sgv")
        if (date !is Number || sgv !is Number) return null
        val dateMs = date.toLong()
        val sgvD = sgv.toDouble()
        if (dateMs <= 0L || sgvD.isNaN() || sgvD.isInfinite()) return null

        val radek = JSONObject()
        radek.put("date", dateMs)
        radek.put("sgv", sgvD)
        val direction = polozka.opt("direction")
        if (direction is String && direction.length <= 32) {
            radek.put("direction", direction)
        }
        radek.put("odesilatel", odesilatel ?: JSONObject.NULL)
        radek.put("podpis_sha256", podpis ?: JSONObject.NULL)
        radek.put("prijato", dalsiPrijato(slozka))
        return radek.toString()
    }

    /** Android 14+: balicek odesilatele, pokud ho odesilatel sdili; jinak null. */
    private fun zjistiOdesilatele(): String? {
        return try {
            if (Build.VERSION.SDK_INT >= 34) sentFromPackage else null
        } catch (e: Throwable) {
            null
        }
    }

    /**
     * SHA-256 otisk podpisu nainstalovane `com.syai.tag` (mala hex pismena).
     * Vic podepisujicich => serazene a spojene carkou. null = neni / neni videt.
     */
    private fun otiskPodpisuSyai(pm: PackageManager): String? {
        return try {
            val podpisy: Array<Signature>? = if (Build.VERSION.SDK_INT >= 28) {
                val info = pm.getPackageInfo(
                    BALICEK_SYAI,
                    PackageManager.GET_SIGNING_CERTIFICATES,
                )
                val si = info.signingInfo ?: return null
                if (si.hasMultipleSigners()) {
                    si.apkContentsSigners
                } else {
                    // Historie: puvodni prvni, AKTUALNI posledni.
                    si.signingCertificateHistory?.lastOrNull()?.let { arrayOf(it) }
                }
            } else {
                @Suppress("DEPRECATION")
                pm.getPackageInfo(BALICEK_SYAI, PackageManager.GET_SIGNATURES).signatures
            }
            if (podpisy == null || podpisy.isEmpty()) return null
            podpisy.map { sha256Hex(it.toByteArray()) }.sorted().joinToString(",")
        } catch (e: Throwable) {
            null
        }
    }

    private fun sha256Hex(bajty: ByteArray): String {
        val d = MessageDigest.getInstance("SHA-256").digest(bajty)
        val hex = "0123456789abcdef"
        val sb = StringBuilder(d.size * 2)
        for (b in d) {
            val v = b.toInt() and 0xff
            sb.append(hex[v ushr 4]).append(hex[v and 0x0f])
        }
        return sb.toString()
    }

    /**
     * Monotonni cas prijeti: max(ted, posledni + 1). Po startu procesu se
     * posledni hodnota dohleda z konce fronty (posun hodin zpet tak kurzor
     * v Dartu neprejde).
     */
    private fun dalsiPrijato(slozka: File): Long {
        if (posledniPrijato == 0L) {
            posledniPrijato = posledniPrijatoZFronty(File(slozka, SOUBOR_FRONTA))
            if (posledniPrijato == 0L) {
                // Aktualni dil chybi / je prazdny => nejnovejsi stary dil.
                val n = nejvyssiCisloDilu(slozka)
                if (n > 0) {
                    posledniPrijato = posledniPrijatoZFronty(
                        File(slozka, "$PREDPONA_DILU$n$PRIPONA_DILU"),
                    )
                }
            }
        }
        val ted = System.currentTimeMillis()
        val dalsi = if (ted > posledniPrijato) ted else posledniPrijato + 1
        posledniPrijato = dalsi
        return dalsi
    }

    private fun posledniPrijatoZFronty(soubor: File): Long {
        return try {
            if (!soubor.exists() || soubor.length() == 0L) return 0L
            RandomAccessFile(soubor, "r").use { raf ->
                val delka = raf.length()
                val od = if (delka > 4096) delka - 4096 else 0L
                raf.seek(od)
                val buf = ByteArray((delka - od).toInt())
                raf.readFully(buf)
                val text = String(buf, Charsets.UTF_8)
                val radky = text.split('\n').filter { it.isNotBlank() }
                for (r in radky.asReversed()) {
                    try {
                        return JSONObject(r).optLong("prijato", 0L)
                    } catch (e: Exception) {
                        // neuplny radek - zkusit predchozi
                    }
                }
                0L
            }
        } catch (e: Throwable) {
            0L
        }
    }

    /** Nejvyssi N z `fronta.<N>.jsonl` (0 = zadny stary dil). */
    private fun nejvyssiCisloDilu(slozka: File): Int {
        var max = 0
        try {
            val jmena = slozka.list() ?: return 0
            for (j in jmena) {
                // `fronta.jsonl` ma predponu i priponu (prekryv) => delka.
                if (j.length <= PREDPONA_DILU.length + PRIPONA_DILU.length) continue
                if (!j.startsWith(PREDPONA_DILU) || !j.endsWith(PRIPONA_DILU)) continue
                val stred = j.substring(PREDPONA_DILU.length, j.length - PRIPONA_DILU.length)
                val n = stred.toIntOrNull() ?: continue
                if (n > max) max = n
            }
        } catch (e: Throwable) {
            return max
        }
        return max
    }

    /** Pripise radky JEDNIM zapisem v rezimu append; velky dil nejdriv otoci. */
    private fun pripisDoFronty(slozka: File, text: String) {
        if (!slozka.exists()) slozka.mkdirs()
        val fronta = File(slozka, SOUBOR_FRONTA)
        if (fronta.exists() && fronta.length() > MAX_BAJTU_DILU) {
            // Atomicke prejmenovani (stejny adresar) - Dart vidi bud stary,
            // nebo novy stav, nikdy pul souboru. V-1 (b): VZDY na nove cislo
            // (N + 1) => zadny predchozi dil se neprepise (= nesmaze).
            // Prvni otoceni = SOUBOR_FRONTA_STARA (`fronta.1.jsonl`).
            val cil = File(slozka, "$PREDPONA_DILU${nejvyssiCisloDilu(slozka) + 1}$PRIPONA_DILU")
            if (!cil.exists()) fronta.renameTo(cil)
        }
        FileOutputStream(fronta, true).use { out ->
            // Bez fsync: musi to byt rychle (< 10 ms); zavreni streamu staci.
            out.write(text.toByteArray(Charsets.UTF_8))
            out.flush()
        }
    }

    /** Citace jen pro diagnostiku (zadne hodnoty). Prepis celeho maleho souboru. */
    private fun zapisCitace(slozka: File, prijato: Int, zahozenoTvar: Int, duplicit: Int) {
        try {
            if (!slozka.exists()) slozka.mkdirs()
            val soubor = File(slozka, SOUBOR_CITACE)
            val stare = try {
                if (soubor.exists()) JSONObject(soubor.readText()) else JSONObject()
            } catch (e: Exception) {
                JSONObject()
            }
            val nove = JSONObject()
            nove.put("prijato", stare.optLong("prijato", 0L) + prijato)
            nove.put("zahozeno_tvar", stare.optLong("zahozeno_tvar", 0L) + zahozenoTvar)
            nove.put("duplicit", stare.optLong("duplicit", 0L) + duplicit)
            nove.put("zprav", stare.optLong("zprav", 0L) + 1)
            nove.put("posledni_zprava_ms", System.currentTimeMillis())
            val docasny = File(slozka, "$SOUBOR_CITACE.tmp")
            docasny.writeText(nove.toString())
            docasny.renameTo(soubor)
        } catch (e: Throwable) {
            // citace nejsou dulezite pro alarmy
        }
    }
}
