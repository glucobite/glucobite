package com.glucobite.mobile

import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.delay
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * RUN10 (13. 11. 2026) SYAI-HC-S2 / S3: setrnost cteni Health Connect
 * a casovy limit volani. Dnes spadne (SyaiHcRozvrh neexistuje, stara
 * logika cetla v tichu kazdou minutu) -> po oprave projde.
 *
 *   cd mobile\android ; .\gradlew.bat :app:testDebugUnitTest --tests com.glucobite.mobile.SyaiHcRozvrhTest
 */
class SyaiHcRozvrhTest {

    private val min = 60_000L
    private val zaklad = 1_000_000L * min // "skutecne" casy (0 = zadne mereni)

    /** Pravidlo pred RUN10 (pro srovnani): cekat 4 min po mereni. */
    private fun staraPravidla(ted: Long, pm: Long, pc: Long): Boolean =
        !(pm > 0L && ted - pm < 4 * min && ted - pc < 5 * min)

    /**
     * Simulace dne po minutovych ticich: Syai meri po 5 min, do HC zapise
     * se zpozdenim [zpozdeniMin]. Vrati (pocet cteni, nejhorsi zpozdeni
     * nalezeni od zapisu do HC v min).
     */
    private fun simulujDen(
        zpozdeniMin: Int,
        maCist: (Long, Long, Long) -> Boolean = SyaiHcRozvrh::maCist,
        beznyStart: Boolean = true,
        mericiOkna: (Int) -> Boolean,
    ): Pair<Int, Int> {
        var posledniMereni = 0L
        var posledniCteni = 0L
        var cteni = 0
        var nejhorsi = 0
        val zapsane = ArrayList<Pair<Long, Long>>() // (cas mereni, kdy videt v HC)
        for (m in 0 until 24 * 60 step 5) {
            if (mericiOkna(m)) zapsane.add(zaklad + m * min to zaklad + (m + zpozdeniMin) * min)
        }
        var dalsi = 0
        for (t in 0 until 24 * 60) {
            val ted = zaklad + t * min
            if (!maCist(ted, posledniMereni, posledniCteni)) continue
            cteni++
            posledniCteni = ted
            while (dalsi < zapsane.size && zapsane[dalsi].second <= ted) {
                // Zpozdeni se meri az od prvniho nalezeneho mereni (start
                // simulace = "zatim nic nevime" = rezim ticha, to hlida
                // test ticha zvlast).
                if (posledniMereni > 0L || !beznyStart) {
                    nejhorsi = maxOf(nejhorsi, ((ted - zapsane[dalsi].second) / min).toInt())
                }
                posledniMereni = maxOf(posledniMereni, zapsane[dalsi].first)
                dalsi++
            }
        }
        return cteni to nejhorsi
    }

    @Test
    fun beznyDen_mene_cteni_a_nova_hodnota_do_minuty_2026_11_13() {
        for (zpozdeni in 2..5) {
            val (cteni, nejhorsi) = simulujDen(zpozdeni) { true }
            val (stara, _) = simulujDen(zpozdeni, ::staraPravidla) { true }
            assertTrue("zpozdeni $zpozdeni: $cteni < $stara cteni/den", cteni < stara)
            assertTrue("zpozdeni $zpozdeni: nalezeno az po $nejhorsi min", nejhorsi <= 1)
        }
        // Typicky stav (zapis do HC po 3 min): ~2 cteni na mereni.
        val (cteni3, _) = simulujDen(3) { true }
        assertTrue("$cteni3", cteni3 <= 600)
    }

    @Test
    fun ticho_v_noci_cte_jen_kazde_3_min_2026_11_13() {
        // Syai mlci cely den (napr. vybity / v noci prestal merit).
        val (cteni, _) = simulujDen(3) { false }
        assertTrue("$cteni cteni/den v tichu", cteni <= 24 * 60 / 3 + 1)
        val (stara, _) = simulujDen(3, ::staraPravidla) { false }
        assertEquals(24 * 60, stara) // driv kazdou minutu
        // Mereni jen dopoledne: po navratu se hodnota najde do 3 min.
        val (_, nejhorsi) = simulujDen(3, beznyStart = false) { it in 360..720 }
        assertTrue("po tichu nalezeno az po $nejhorsi min", nejhorsi <= 3)
    }

    @Test
    fun hranice_rozhodnuti_2026_11_13() {
        val ted = 1_000L * min
        assertTrue(SyaiHcRozvrh.maCist(ted, 0L, 0L)) // poprve vzdy
        assertTrue(SyaiHcRozvrh.maCist(ted, ted - 7 * min, ted - min)) // na rade
        assertEquals(false, SyaiHcRozvrh.maCist(ted, ted - 6 * min, ted - min))
        assertTrue(SyaiHcRozvrh.maCist(ted, ted - 6 * min, ted - 5 * min)) // pojistka
        assertEquals(false, SyaiHcRozvrh.maCist(ted, ted - 20 * min, ted - 2 * min))
        assertTrue(SyaiHcRozvrh.maCist(ted, ted - 20 * min, ted - 3 * min))
        assertTrue(SyaiHcRozvrh.maCist(ted, ted - 6 * min, ted + min)) // hodiny zpet
    }

    @Test
    fun viselo_volani_skonci_vyjimkou_2026_11_13() {
        val zacatek = System.currentTimeMillis()
        try {
            SyaiHcRozvrh.sLimitem(200L) { delay(Long.MAX_VALUE) }
            fail("volani, ktere nevrati, musi skoncit vyjimkou")
        } catch (e: TimeoutCancellationException) {
            // ocekavane => tik da pauzu po chybe
        }
        assertTrue(System.currentTimeMillis() - zacatek < 5_000L)
        assertEquals(42, SyaiHcRozvrh.sLimitem(1_000L) { 42 })
        assertEquals(30_000L, SyaiHcRozvrh.LIMIT_VOLANI_MS)
    }
}
