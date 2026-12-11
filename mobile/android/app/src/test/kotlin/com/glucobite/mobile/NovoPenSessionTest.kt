package com.glucobite.mobile

import net.cacheux.nvplib.NvpController
import net.cacheux.nvplib.data.PenResult
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * 🩺 Balík P (incident NovoPen Echo Plus 29. 9. 2026) — relace čtení pera.
 *
 * Falešné pero [FakePen] přehrává skutečný záznam z nvplib ([CapturedPen]).
 * Každý test „dnes spadne → po opravě projde" porovnává i původní nvplib
 * `NvpController` na STEJNÉM peru (charakterizace dnešního chování).
 *
 * Spuštění (Windows): cd mobile\android ; .\gradlew :app:testDebugUnitTest
 */
class NovoPenSessionTest {

    private val rlrq = 0xE400
    private val rlre = 0xE500
    private val aare = 0xE300
    private val prst = 0xE700

    private fun nvplibBaseline(
        pen: FakePen,
        stop: (String, List<net.cacheux.nvplib.data.InsulinDose>) -> Boolean = { _, _ -> false },
    ): PenResult = NvpController(pen).dataRead(stop)

    // ── Plné čtení ───────────────────────────────────────────────────────

    @Test
    fun fullRead_sameDosesAsNvplib_andAnswersPenReleaseWithRlre() {
        val oldPen = FakePen()
        val old = nvplibBaseline(oldPen) as PenResult.Success

        val pen = FakePen()
        val result = NovoPenSession(pen).run()

        assertTrue(result.isSuccess)
        assertEquals("ABERGX", result.serial)
        assertEquals(96, result.records.size)
        assertEquals(96, result.stats.validCount)
        assertEquals(0, result.stats.unknownSizeCount)
        // Stejné dávky (jednotky v 0,1 U) jako nvplib, ve stejném pořadí.
        assertArrayEquals(
            old.data.doseList.map { it.units }.toIntArray(),
            result.records.map { it.rawUnits and 0xFFFF }.toIntArray(),
        )
        // Stejný čas (±5 s — každá knihovna volá hodiny v jiném okamžiku).
        old.data.doseList.zip(result.records).forEach { (a, b) ->
            assertTrue(kotlin.math.abs(a.time - b.timeMs) < 5_000)
        }
        assertEquals(old.data.model, result.model)

        // Dnes: pero po posledním záznamu žádá o ukončení (RLRQ) a nvplib mu
        // NEODPOVÍ — poslední zpráva nvplib je potvrzení dávky (PRST).
        assertEquals(prst, oldPen.lastSentAt())
        // Po opravě: odpovíme RLRE a nic dalšího nepošleme.
        assertEquals(rlre, pen.lastSentAt())
        assertTrue(result.stats.releasedByPen)
        assertTrue(result.stats.rlreSent)
        assertFalse("po RLRE pera už neposíláme vlastní RLRQ", result.stats.releaseSent)
        assertEquals(NovoPenSession.EndReason.COMPLETE, result.stats.endReason)

        // ⚡ Rychlost: jen +1 krátká výměna (zápis RLRE + čtení délky 0).
        assertEquals(oldPen.transceives + 2, pen.transceives)
    }

    // ── Inkrementální čtení (#169 watermark) — rychlost ──────────────────

    @Test
    fun incrementalRead_stopsAtWatermark_withRlrq_andNoMoreNfcExchangesThanBefore() {
        val oldPen = FakePen()
        val old = nvplibBaseline(oldPen) { _, _ -> true } as PenResult.Success

        val pen = FakePen()
        val result = NovoPenSession(pen, stopCondition = { _, _ -> true }).run()

        assertTrue(result.isSuccess)
        assertEquals(NovoPenSession.EndReason.WATERMARK, result.stats.endReason)
        // Přečte se jen PRVNÍ dávka záznamů (18) — stejně jako dnes.
        assertEquals(old.data.doseList.size, result.records.size)
        assertEquals(18, result.records.size)
        assertEquals(1, result.stats.batches)

        // Po opravě: korektní ukončení RLRQ → RLRE.
        assertEquals(rlrq, pen.lastSentAt())
        assertTrue(result.stats.releaseSent)
        assertTrue(result.stats.releaseConfirmed)
        // Dnes: nvplib potvrdí dávku a utne přenos bez RLRQ.
        assertEquals(prst, oldPen.lastSentAt())

        // ⚡ „to zrychleni musime zachovat": NFC výměn NENÍ víc než dnes.
        assertTrue(
            "transceive po opravě ${pen.transceives} > dnes ${oldPen.transceives}",
            pen.transceives <= oldPen.transceives,
        )
    }

    @Test
    fun watermarkStop_stillStopsAtStoredWatermark() {
        // Skutečná podmínka z pluginu (#169): watermark = čas nejnovější známé dávky.
        val now = 1_000_000_000_000L
        // Časy záznamů dávky 1 jsou „teď − x"; watermark těsně pod nejnovější dávkou
        // ⇒ zastaví se už na 1. dávce záznamů.
        val pen = FakePen()
        val newestKnown = now - 60_000L
        val result = NovoPenSession(
            pen,
            stopCondition = NovoPenStop.watermark(mapOf("ABERGX" to newestKnown)),
            clock = { now },
        ).run()
        assertTrue(result.isSuccess)
        assertEquals(NovoPenSession.EndReason.WATERMARK, result.stats.endReason)
        assertEquals(1, result.stats.batches)

        // Jiné pero (bez watermarku) ⇒ plné čtení (bezpečný fallback beze změny).
        val full = NovoPenSession(
            FakePen(),
            stopCondition = NovoPenStop.watermark(mapOf("JINE-PERO" to newestKnown)),
            clock = { now },
        ).run()
        assertEquals(96, full.records.size)
    }

    // ── Dávky neznámé velikosti ──────────────────────────────────────────

    @Test
    fun unknownSizeRecords_areReturned_notDropped_andNotCountedAsDoses() {
        val script = CapturedPen.script()
        val batch1 = script.indexOf(CapturedPen.BATCH_1)
        script[batch1] = CapturedPen.withUnknownSize(CapturedPen.BATCH_1, 0..1)

        val oldPen = FakePen(CapturedPen.script().also {
            it[batch1] = CapturedPen.withUnknownSize(CapturedPen.BATCH_1, 0..1)
        })
        val old = nvplibBaseline(oldPen) as PenResult.Success
        // Dnes: 2 záznamy tiše zmizí.
        assertEquals(94, old.data.doseList.size)

        val result = NovoPenSession(FakePen(script)).run()
        assertTrue(result.isSuccess)
        assertEquals(96, result.records.size)
        assertEquals(94, result.stats.validCount)
        assertEquals(2, result.stats.unknownSizeCount)
        val unknown = result.records.filter { !it.isValid }
        assertEquals(2, unknown.size)
        // Čas záznamu bez velikosti je zachovaný (nejnovější záznamy dávky 1).
        assertEquals(result.records[0].timeMs, unknown[0].timeMs)
    }

    @Test
    fun batchWithOnlyUnknownSizeRecords_doesNotEndTransferEarly() {
        fun script() = CapturedPen.script().also {
            it[it.indexOf(CapturedPen.BATCH_1)] = CapturedPen.withUnknownSize(CapturedPen.BATCH_1, 0..17)
        }
        // Dnes: nvplib po dávce „samých neplatných" skončí ⇒ 0 dávek („nic nového").
        val old = nvplibBaseline(FakePen(script())) as PenResult.Success
        assertEquals(0, old.data.doseList.size)

        // Po opravě: čte dál, starší platné dávky se načtou.
        val pen = FakePen(script())
        val result = NovoPenSession(pen, stopCondition = { _, _ -> false }).run()
        assertTrue(result.isSuccess)
        assertEquals(78, result.stats.validCount)
        assertEquals(18, result.stats.unknownSizeCount)
        assertEquals(6, result.stats.batches)
    }

    @Test
    fun confirmation_countsAllReceivedRecords_includingUnknownSize() {
        val script = CapturedPen.script()
        script[script.indexOf(CapturedPen.BATCH_1)] =
            CapturedPen.withUnknownSize(CapturedPen.BATCH_1, 0..1)
        val pen = FakePen(script)
        NovoPenSession(pen).run()
        // Zprávy: AARE, GET-config, GET MDS, SEG_GET_INFO, TRIG_XFER, prázdná,
        // prázdná, potvrzení dávky 1 (index 7).
        val confirm = pen.sent[7]
        assertEquals(prst, FakePen.u16(confirm, 0))
        assertEquals(0x0201, FakePen.u16(confirm, 8)) // SCONFIRMED_EVENT_REPORT_CHOSEN
        assertEquals(18, FakePen.u16(confirm, 30)) // počet potvrzených záznamů
    }

    // ── Ukončení ze strany pera ──────────────────────────────────────────

    @Test
    fun penReleaseRequestDuringConfig_isAnsweredWithRlre_insteadOfCrash() {
        fun script() = mutableListOf(CapturedPen.AARQ, NovoPenSession.RLRQ_NORMAL)
        // Dnes: nvplib spadne na přetypování (ClassCastException) a peru neodpoví.
        try {
            nvplibBaseline(FakePen(script()))
            fail("nvplib měl spadnout na přetypování")
        } catch (e: ClassCastException) {
            // očekávané (dnešní chování)
        }

        val pen = FakePen(script())
        val result = NovoPenSession(pen).run()
        assertFalse(result.isSuccess)
        val error = result.error
        assertTrue(error is PenEndedException)
        assertEquals(NovoPenSession.EndReason.RELEASED_BY_PEN, (error as PenEndedException).reason)
        assertEquals(listOf(aare, rlre), pen.sent.map { FakePen.u16(it, 0) })
        assertTrue(result.records.isEmpty())
    }

    @Test
    fun penAbortDuringTransfer_endsCleanly_withoutPartialImport_andWithoutReply() {
        fun script() = CapturedPen.script().also {
            it[it.indexOf(CapturedPen.BATCH_3)] = byteArrayOf(0xE6.toByte(), 0x00, 0x00, 0x02, 0x00, 0x00)
        }
        // Dnes: nvplib vezme ABRT jako „konec" a vrátí ÚSPĚCH s 36 dávkami —
        // neúplná historie (s watermarkem by se starší dávky už nenačetly).
        val old = nvplibBaseline(FakePen(script())) as PenResult.Success
        assertEquals(36, old.data.doseList.size)

        val pen = FakePen(script())
        val sentBeforeAbort = 9 // AARE … potvrzení dávky 2
        val result = NovoPenSession(pen).run()
        assertFalse(result.isSuccess)
        assertEquals(
            NovoPenSession.EndReason.ABORTED_BY_PEN,
            (result.error as PenEndedException).reason,
        )
        assertTrue(result.records.isEmpty())
        // Na ABRT se podle 11073-20601 neodpovídá ⇒ po něm nic neposíláme.
        assertEquals(sentBeforeAbort, pen.sent.size)
        assertEquals(prst, pen.lastSentAt())
    }

    // ── Chyba a zrušení ──────────────────────────────────────────────────

    @Test
    fun transportErrorMidTransfer_stillSendsRlrqOnce() {
        // Transceive č. 45 = uprostřed čtení dávky záznamů (po dávce 1).
        val pen = FakePen(failAtTransceive = 45)
        val result = NovoPenSession(pen).run()
        assertFalse(result.isSuccess)
        assertNotNull(result.error)
        assertEquals(NovoPenSession.EndReason.ERROR, result.stats.endReason)
        assertTrue(result.records.isEmpty())
        assertTrue(result.stats.releaseSent)
        assertEquals(rlrq, pen.lastSentAt())
        assertEquals(1, pen.sent.count { FakePen.u16(it, 0) == rlrq })
    }

    @Test
    fun cancel_duringTransfer_releasesInsteadOfCuttingTheField() {
        val pen = FakePen()
        // Zrušit, jakmile appka poslala potvrzení dávky 1 (8 zpráv).
        val result = NovoPenSession(pen, isCancelled = { pen.sent.size >= 8 }).run()
        assertFalse(result.isSuccess)
        assertEquals(
            NovoPenSession.EndReason.CANCELLED,
            (result.error as PenEndedException).reason,
        )
        assertEquals(rlrq, pen.lastSentAt())
        assertTrue(result.stats.releaseConfirmed)
        assertTrue(result.records.isEmpty())
    }

    @Test
    fun beforeAssociation_errorDoesNotSendAnything() {
        val pen = FakePen(failAtTransceive = 2)
        val result = NovoPenSession(pen).run()
        assertFalse(result.isSuccess)
        assertTrue(pen.sent.isEmpty())
        assertFalse(result.stats.releaseSent)
        assertEquals(NovoPenSession.Phase.SELECT, result.stats.phase)
    }

    // ── ⛔ Nikdy nic nezapisovat ────────────────────────────────────────

    @Test
    fun neverSendsAnythingButReadingAndReleaseMessages() {
        val pens = listOf(
            FakePen().also { NovoPenSession(it).run() },
            FakePen().also { p -> NovoPenSession(p, stopCondition = { _, _ -> true }).run() },
            FakePen(failAtTransceive = 45).also { NovoPenSession(it).run() },
        )
        for (pen in pens) {
            for (apdu in pen.sent) {
                // Prázdný dotaz (vyzvednutí další zprávy pera) — nvplib ho posílá stejně.
                if (apdu.isEmpty()) continue
                when (val at = FakePen.u16(apdu, 0)) {
                    aare, rlrq, rlre -> Unit
                    prst -> {
                        when (val dchoice = FakePen.u16(apdu, 8)) {
                            0x0201 -> Unit // odpověď na event report (config / potvrzení dávky)
                            0x0103 -> Unit // GET MDS
                            0x0107 -> {
                                val action = FakePen.u16(apdu, 14)
                                assertTrue(
                                    "nepovolená akce 0x${action.toString(16)}",
                                    action == 0x0C0D || action == 0x0C1C, // SEG_GET_INFO, SEG_TRIG_XFER
                                )
                            }
                            else -> fail("nepovolený PRST dchoice 0x${dchoice.toString(16)}")
                        }
                    }
                    else -> fail("nepovolená zpráva 0x${at.toString(16)}")
                }
            }
        }
    }

    @Test
    fun penRecord_validity() {
        assertTrue(PenRecord(0, 0xFF000014.toInt(), 0x08000000).isValid)
        assertEquals(2.0, PenRecord(0, 0xFF000014.toInt(), 0x08000000).units, 1e-9)
        assertEquals(0.5, PenRecord(0, 0xFF000005.toInt(), 0x08000000).units, 1e-9)
        assertFalse(PenRecord(0, 0xFF00FFFF.toInt(), 0x08000000).isValid)
        assertFalse(PenRecord(0, 0xFF000014.toInt(), 0).isValid)
        assertTrue(PenRecord(0, 0xFF000014.toInt(), 0x08000000).exponentOk)
        assertFalse(PenRecord(0, 0x00000014, 0x08000000).exponentOk)
    }
}
