package com.glucobite.mobile

import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout

/**
 * RUN10 (13. 11. 2026): kdy cist Health Connect a jak dlouho smi volani trvat.
 * Ciste funkce bez Androidu => testuje je JVM unit test
 * (`SyaiHcRozvrhTest`).
 *
 * SYAI-HC-S2 (auditor, setrnost): Health Connect ma periodicky i denni limit
 * poctu cteni (na pozadi prisnejsi). Driv se po kazdem mereni zacinalo cist
 * uz po 4 min a v tichu (Syai v noci nemeri) kazdou minutu => ~1 440 cteni
 * denne. Ted:
 *  - Syai meri po 5 min a do HC zapisuje se zpozdenim 2-5 min => dalsi
 *    mereni muze byt videt nejdriv [CEKAT_PO_MERENI_MS] (7 min) po case
 *    posledniho mereni; od te chvile se cte kazdy tik (1 min) jako dosud
 *    => nova hodnota se pozna do 1 min od zapisu do HC (stejne jako driv);
 *  - kdyz Syai mlci dele nez [TICHO_PO_MS] (15 min), cte se jen kazde
 *    [PAUZA_V_TICHU_MS] (3 min). Stari hodnoty hlida Dart jako vzdy (15 min)
 *    - alarm "chybi data" se tim nezpozdi; po navratu mereni prijde prvni
 *    hodnota nanejvys o 2 min pozdeji nez driv.
 *  - pojistka: aspon jedno cteni za [MAX_PAUZA_CTENI_MS] (5 min) i v okne
 *    "jeste neni na rade" (dozapsana starsi mereni, posun hodin).
 *
 * SYAI-HC-S3 (auditor): `runBlocking` bez limitu => kdyby volani HC viselo,
 * vlakno `syai-hc` by stalo do restartu procesu. Ted [sLimitem] ([LIMIT_VOLANI_MS]
 * = 30 s); vyprseni = vyjimka => tik ji chyti a da pauzu po chybe (5 min).
 *
 * Vypocet davky ani prahy alarmu se tu nemeni - jen kdy se cte zdroj Syai.
 */
object SyaiHcRozvrh {

    const val CEKAT_PO_MERENI_MS = 7L * 60 * 1000
    const val MAX_PAUZA_CTENI_MS = 5L * 60 * 1000
    const val TICHO_PO_MS = 15L * 60 * 1000
    const val PAUZA_V_TICHU_MS = 3L * 60 * 1000
    const val LIMIT_VOLANI_MS = 30L * 1000

    /**
     * Ma tik ted cist Health Connect?
     * [posledniMereniMs] = cas MERENI nejnovejsi nalezene hodnoty (0 = zadna),
     * [posledniCteniMs] = kdy se naposledy cetlo (0 = jeste nikdy).
     */
    fun maCist(ted: Long, posledniMereniMs: Long, posledniCteniMs: Long): Boolean {
        if (posledniCteniMs <= 0L) return true
        val odCteni = ted - posledniCteniMs
        if (odCteni < 0L) return true // hodiny telefonu sly zpet => radeji cist
        if (posledniMereniMs <= 0L || ted - posledniMereniMs > TICHO_PO_MS) {
            return odCteni >= PAUZA_V_TICHU_MS
        }
        if (ted - posledniMereniMs < CEKAT_PO_MERENI_MS) {
            return odCteni >= MAX_PAUZA_CTENI_MS
        }
        return true
    }

    /** Blokujici volani s casovym limitem; vyprseni = TimeoutCancellationException. */
    fun <T> sLimitem(limitMs: Long = LIMIT_VOLANI_MS, blok: suspend () -> T): T =
        runBlocking { withTimeout(limitMs) { blok() } }
}
