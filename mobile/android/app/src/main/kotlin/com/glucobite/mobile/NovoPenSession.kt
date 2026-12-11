package com.glucobite.mobile

import net.cacheux.nvplib.DataReader
import net.cacheux.nvplib.applicationSelect
import net.cacheux.nvplib.askInformation
import net.cacheux.nvplib.capabilityContainerSelect
import net.cacheux.nvplib.confirmedAction
import net.cacheux.nvplib.confirmedXfer
import net.cacheux.nvplib.createReadPayload
import net.cacheux.nvplib.eventRequestData
import net.cacheux.nvplib.ndefSelect
import net.cacheux.nvplib.retrieveInformation
import net.cacheux.nvplib.xferAction
import net.cacheux.nvplib.data.AResponse
import net.cacheux.nvplib.data.ARequest
import net.cacheux.nvplib.data.Apdu
import net.cacheux.nvplib.data.ApduDeserializer
import net.cacheux.nvplib.data.ApoepElement
import net.cacheux.nvplib.data.DataApdu
import net.cacheux.nvplib.data.EventReport
import net.cacheux.nvplib.data.FullSpecification
import net.cacheux.nvplib.data.InsulinDose
import net.cacheux.nvplib.data.PhdPacket
import net.cacheux.nvplib.data.SegmentInfoList
import net.cacheux.nvplib.data.T4Update
import java.io.ByteArrayOutputStream

/**
 * ════════════════════════════════════════════════════════════════════════
 * 🩺 Balík P (incident 29. 9. 2026, `docs/tester1/INCIDENT-PERO-ECHO-PLUS-2026-09-29.md`)
 *
 * Jedna relace čtení pera NovoPen 6 / Echo Plus (IEEE 11073-20601 přes NFC Type 4).
 *
 * PROČ vlastní řízení relace místo `NvpController` z nvplib 0.2.0:
 *  1. nvplib **nikdy neukončí asociaci** (žádné `RLRQ`), ani když pero samo pošle
 *     `RLRQ` (neodpoví `RLRE`) — pero pak zůstane v „rozpracované" relaci.
 *  2. Na `RLRQ` / `ABRT` od pera v nečekané chvíli spadne na pevném přetypování
 *     (`as DataApdu`, `as EventReport`, `items.first()`) ⇒ ClassCastException.
 *  3. Záznamy „bez velikosti" (příznak ≠ `0x08000000`) **tiše zahodí** a dávku
 *     záznamů složenou jen z nich považuje za konec přenosu (starší platné dávky
 *     se nepřečtou) — DK11.
 *  4. Nejde zrušit jinak než vypnutím pole uprostřed přenosu.
 *
 * ⭐ Knihovnu NEMĚNÍME (žádný vendoring): z nvplib-core 0.2.0 se používají jen
 * veřejné stavební kameny (APDU příkazy, (de)serializace asociace, konfigurace,
 * MDS a seznamu segmentů). Nahrazeno je jen řízení: `NvpController`,
 * `PhdManager` (transport) a `NfcController` (viz [NovoPenPlugin]).
 *
 * ⚡ RYCHLOST (#169 / NFC-SPEED, 🗣️ „to zrychleni musime zachovat"): pořadí a počet
 * NFC výměn je až do konce přenosu **identický** s nvplib. Při zastavení na
 * watermarku posíláme místo potvrzení poslední dávky (které by jen vyzvedlo další,
 * nepotřebnou dávku) rovnou `RLRQ` — počet výměn se tím NEZVYŠUJE (stejně to dělá
 * xDrip+ `Machine.doCloseDown`). Plné čtení končí žádostí pera o ukončení → +1
 * krátká výměna (`RLRE`).
 *
 * ⛔ Do pera se posílá jen: AARE, přijetí konfigurace, GET MDS, SEG_GET_INFO,
 * SEG_TRIG_XFER, prázdný dotaz, potvrzení dávky záznamů, `RLRQ`, `RLRE`.
 * Nikdy Set-Time, Seg-Clear, SET atributu ani změna konfigurace.
 *
 * Třída je čistě JVM (bez Android API) ⇒ testuje se JUnit testy na falešném peru
 * (`src/test/.../NovoPenSessionTest.kt`).
 * ════════════════════════════════════════════════════════════════════════
 */
class NovoPenSession(
    private val reader: DataReader,
    /** Zastavit přenos? Dostává sériové číslo pera a PLATNÉ záznamy dávky (stejně jako nvplib). */
    private val stopCondition: (serial: String, validBatch: List<PenRecord>) -> Boolean = { _, _ -> false },
    /** Uživatel zrušil čtení (zavřel sheet) — kontroluje se mezi výměnami. */
    private val isCancelled: () -> Boolean = { false },
    private val clock: () -> Long = { System.currentTimeMillis() },
    /** Pojistka proti nekonečné smyčce (800 dávek ≈ 45 dávek záznamů). */
    private val maxBatches: Int = 400,
) {
    companion object {
        /** 11073-20601: release request, reason = normal. */
        val RLRQ_NORMAL: ByteArray = byteArrayOf(0xE4.toByte(), 0x00, 0x00, 0x02, 0x00, 0x00)

        /** 11073-20601: release response, reason = normal. */
        val RLRE_NORMAL: ByteArray = byteArrayOf(0xE5.toByte(), 0x00, 0x00, 0x02, 0x00, 0x00)

        private val T4_ACK = byteArrayOf(0xd0.toByte(), 0x00, 0x00)
        private const val MAX_READ_SIZE = 255
        private const val MDC_NOTI_SEGMENT_DATA = 3361

        /** Stav dávky záznamů: poslední záznam segmentu (SegmDataEventDescr status). */
        const val SEG_STATUS_LAST_ENTRY = 0x4000
    }

    enum class Phase { SELECT, ASSOCIATION, CONFIG, MDS, SEGMENT_INFO, TRANSFER, RELEASE, DONE }

    enum class EndReason(val wire: String) {
        /** Pero poslalo poslední dávku segmentu (a pak obvykle samo požádalo o ukončení). */
        COMPLETE("complete"),
        /** Pero poslalo prázdnou dávku záznamů (konec přenosu podle nvplib). */
        EMPTY_BATCH("empty_batch"),
        /** Inkrementální čtení: došli jsme k už naimportovaným dávkám (#169). */
        WATERMARK("watermark"),
        /** Pero nemá žádný segment dat. */
        NO_SEGMENT("no_segment"),
        /** Pero poslalo něco jiného než záznamy (nvplib to bralo jako konec). */
        NO_EVENT_REPORT("no_event_report"),
        /** Pero samo ukončilo spojení (RLRQ) dřív, než jsme dočetli. */
        RELEASED_BY_PEN("released_by_pen"),
        /** Pero spojení přerušilo (ABRT). */
        ABORTED_BY_PEN("aborted_by_pen"),
        CANCELLED("cancel"),
        MAX_BATCHES("max_batches"),
        ERROR("error"),
    }

    /** Výsledek relace. [error] != null ⇒ čtení se nepovedlo (záznamy se NEimportují). */
    class Result(
        val model: String?,
        val serial: String?,
        val startTime: Long,
        /** Všechny záznamy v pořadí z pera (od nejnovějšího), platné i „bez velikosti". */
        val records: List<PenRecord>,
        val stats: Stats,
        val error: Throwable?,
    ) {
        val isSuccess: Boolean get() = error == null
    }

    /** Diagnostika relace pro trvalý log (⛔ žádné jednotky, jen počty). */
    class Stats {
        var phase: Phase = Phase.SELECT
        var endReason: EndReason = EndReason.ERROR
        /** Počet PHD zpráv (jedna zpráva = zápis + čtení odpovědi). */
        var exchanges: Int = 0
        /** Počet NFC transceive (APDU). */
        var transceives: Int = 0
        var batches: Int = 0
        var validCount: Int = 0
        var unknownSizeCount: Int = 0
        /** Platný příznak, ale exponent jednotek ≠ 0xFF (xDrip+ by záznam odmítl) — jen se počítá. */
        var unitExponentAnomalies: Int = 0
        var nonOkStatusWords: Int = 0
        var releaseSent: Boolean = false
        var releaseConfirmed: Boolean = false
        var releasedByPen: Boolean = false
        var abortedByPen: Boolean = false
        var rlreSent: Boolean = false
        var startedAtMs: Long = 0
        var durationMs: Long = 0
        var errorClass: String? = null
    }

    private val stats = Stats()
    private var sequence = 1
    private var associated = false
    /** Asociace je ukončená (RLRE odesláno/přijato, nebo ABRT) ⇒ už nic neposílat. */
    private var closed = false

    fun run(): Result {
        stats.startedAtMs = clock()
        var model: String? = null
        var serial: String? = null
        var startTime = 0L
        val records = mutableListOf<PenRecord>()
        var error: Throwable? = null

        try {
            // ── SELECT (NFC Forum Type 4) — beze změny proti nvplib ─────────
            stats.phase = Phase.SELECT
            transceive(applicationSelect())
            transceive(capabilityContainerSelect())
            transceive(createReadPayload(0, 15))
            transceive(ndefSelect())

            // ── Asociace: pero čeká se žádostí AARQ v NDEF souboru ─────────
            stats.phase = Phase.ASSOCIATION
            val lengthBytes = transceive(createReadPayload(0, 2))
            val length = u16(lengthBytes, 0)
            val fullRead = transceive(createReadPayload(2, length))
            transceive(T4Update(T4_ACK).toByteArray())
            val first = parsePhdPacket(fullRead).content
            if (handlePenControl(first)) {
                throw PenEndedException(stats.endReason)
            }
            val aRequest = (safeParse(first)?.payload as? ARequest)
                ?: throw NovoPenProtocolException("association: expected AARQ")

            associated = true
            stats.phase = Phase.CONFIG
            var resp = sendPhd(
                Apdu(
                    at = Apdu.AARE,
                    payload = AResponse(result = 3, protocol = ApoepElement.APOEP, apoep = aRequest.apoep),
                ).toByteArray(),
            )
            if (handlePenControl(resp)) throw PenEndedException(stats.endReason)
            val configApdu = safeParse(resp)?.payload as? DataApdu
                ?: throw NovoPenProtocolException("config: expected PRST")
            val configuration = (configApdu.payload as? EventReport)?.configuration
                ?: throw NovoPenProtocolException("config: expected MDC_NOTI_CONFIG")
            val invokeId = configApdu.invokeId

            // ── MDS: model, sériové číslo, relativní čas ─────────────────
            stats.phase = Phase.MDS
            checkCancelled()
            resp = sendPhd(retrieveInformation(invokeId, configuration).toByteArray())
            if (handlePenControl(resp)) throw PenEndedException(stats.endReason)
            resp = sendPhd(askInformation(invokeId, configuration).toByteArray())
            if (handlePenControl(resp)) throw PenEndedException(stats.endReason)
            val info = (safeParse(resp)?.payload as? DataApdu)?.payload as? FullSpecification
                ?: throw NovoPenProtocolException("mds: expected GET response")
            val penSerial: String = info.specification.serial
            model = info.model.joinToString(" ")
            serial = penSerial
            startTime = info.relativeTime

            // ── Segmenty ──────────────────────────────────────────────────
            stats.phase = Phase.SEGMENT_INFO
            checkCancelled()
            resp = sendPhd(confirmedAction(invokeId).toByteArray())
            if (handlePenControl(resp)) throw PenEndedException(stats.endReason)
            val segmentApdu = safeParse(resp)?.payload as? DataApdu
                ?: throw NovoPenProtocolException("segment_info: expected PRST")
            val segmentList = segmentApdu.payload as? SegmentInfoList
                ?: throw NovoPenProtocolException("segment_info: expected SegmentInfoList")
            val segment = segmentList.items.firstOrNull()

            if (segment == null) {
                stats.endReason = EndReason.NO_SEGMENT
            } else {
                // ── Přenos záznamů (newest-first) ────────────────────────
                stats.phase = Phase.TRANSFER
                checkCancelled()
                resp = sendPhd(xferAction(segmentApdu.invokeId, segment.instnum).toByteArray())
                if (handlePenControl(resp)) throw PenEndedException(stats.endReason)
                resp = sendPhd(ByteArray(0))
                var lastEntrySeen = false
                var finished = false
                while (!finished) {
                    if (resp.isEmpty()) {
                        resp = sendPhd(ByteArray(0))
                    }
                    if (handlePenControl(resp)) {
                        // Pero po posledním záznamu samo žádá o ukončení = běžný konec
                        // plného čtení (odpověděli jsme RLRE). Uprostřed přenosu = chyba.
                        if (lastEntrySeen && stats.releasedByPen) {
                            stats.endReason = EndReason.COMPLETE
                            break
                        }
                        throw PenEndedException(stats.endReason)
                    }
                    val batch = parseSegmentData(resp)
                    if (batch == null) {
                        // Stejně jako nvplib: „není to event report" = konec.
                        stats.endReason = if (lastEntrySeen) EndReason.COMPLETE else EndReason.NO_EVENT_REPORT
                        break
                    }
                    stats.batches++
                    records.addAll(batch.records)
                    val valid = batch.records.filter { it.isValid }
                    if ((batch.status and SEG_STATUS_LAST_ENTRY) != 0) lastEntrySeen = true

                    when {
                        batch.count == 0 -> {
                            // nvplib: prázdná dávka = konec; potvrdí ji (beze změny).
                            stats.endReason = EndReason.EMPTY_BATCH
                            resp = sendConfirm(batch)
                            // Pero může hned požádat o ukončení.
                            handlePenControl(resp)
                            finished = true
                        }
                        // Jen PLATNÉ záznamy (jako dnes): čas „bez velikosti" záznamu
                        // nesmí předčasně zastavit čtení.
                        valid.isNotEmpty() && stopCondition(penSerial, valid) -> {
                            // ⚡ #169: dál nečteme. Místo potvrzení (které by jen vyzvedlo
                            // další, už známou dávku) rovnou RLRQ — viz release níže.
                            stats.endReason = EndReason.WATERMARK
                            finished = true
                        }
                        isCancelled() -> {
                            stats.endReason = EndReason.CANCELLED
                            finished = true
                        }
                        stats.batches >= maxBatches -> {
                            stats.endReason = EndReason.MAX_BATCHES
                            finished = true
                        }
                        else -> {
                            resp = sendConfirm(batch)
                        }
                    }
                }
            }
        } catch (t: Throwable) {
            error = t
            if (t !is PenEndedException) {
                stats.endReason = EndReason.ERROR
                stats.errorClass = t.javaClass.simpleName
            }
        }

        // ── Ukončení asociace (i po chybě — best effort, jen jednou) ──────
        releaseIfNeeded()

        if (error == null && stats.endReason == EndReason.CANCELLED) {
            error = PenEndedException(EndReason.CANCELLED)
        }
        stats.phase = if (error == null) Phase.DONE else stats.phase
        stats.durationMs = clock() - stats.startedAtMs
        stats.validCount = records.count { it.isValid }
        stats.unknownSizeCount = records.count { !it.isValid }
        stats.unitExponentAnomalies = records.count { it.isValid && !it.exponentOk }

        return Result(
            model = model,
            serial = serial,
            startTime = startTime,
            records = if (error == null) records else emptyList(),
            stats = stats,
            error = error,
        )
    }

    fun statsSnapshot(): Stats = stats

    // ─────────────────────────────────────────────────────────────────────
    // Ukončení asociace
    // ─────────────────────────────────────────────────────────────────────

    private fun releaseIfNeeded() {
        if (!associated || closed) return
        val previousPhase = stats.phase
        stats.phase = Phase.RELEASE
        try {
            stats.releaseSent = true
            val resp = sendPhd(RLRQ_NORMAL)
            when (atOf(resp)) {
                Apdu.RLRE -> stats.releaseConfirmed = true
                // Kolize: pero ve stejné chvíli žádá o ukončení ⇒ odpověz RLRE.
                Apdu.RLRQ -> handlePenControl(resp)
                Apdu.ABRT -> stats.abortedByPen = true
                // Cokoli jiného (např. opakovaná dávka záznamů): ⛔ nic dalšího
                // neposíláme — minimální stopa v protokolu.
            }
        } catch (t: Throwable) {
            // Pole už nemusí existovat (TagLost) — nic víc nezkoušíme.
            if (stats.errorClass == null && stats.endReason != EndReason.ERROR) {
                stats.errorClass = "release:" + t.javaClass.simpleName
            }
        } finally {
            closed = true
            if (stats.phase == Phase.RELEASE) stats.phase = previousPhase
        }
    }

    /**
     * Obsluha zpráv pera, které ukončují spojení. Vrací true, když relace končí.
     * `RLRQ` → odpovíme `RLRE` (11073-20601), `ABRT` → nic neposíláme (standard).
     */
    private fun handlePenControl(apduBytes: ByteArray): Boolean {
        return when (atOf(apduBytes)) {
            Apdu.RLRQ -> {
                stats.releasedByPen = true
                if (stats.endReason == EndReason.ERROR) stats.endReason = EndReason.RELEASED_BY_PEN
                if (!closed) {
                    closed = true
                    try {
                        stats.rlreSent = true
                        sendPhd(RLRE_NORMAL)
                    } catch (_: Throwable) {
                        // Pero je pryč — nevadí, relace je ukončená.
                    }
                }
                true
            }
            Apdu.ABRT -> {
                stats.abortedByPen = true
                if (stats.endReason == EndReason.ERROR) stats.endReason = EndReason.ABORTED_BY_PEN
                closed = true
                true
            }
            else -> false
        }
    }

    private fun checkCancelled() {
        if (isCancelled()) {
            stats.endReason = EndReason.CANCELLED
            throw PenEndedException(EndReason.CANCELLED)
        }
    }

    private fun sendConfirm(batch: SegmentBatch): ByteArray =
        sendPhd(
            confirmedXfer(
                invokeId = batch.invokeId,
                // Počet = SKUTEČNĚ přijaté záznamy (nvplib posílal jen počet platných).
                data = eventRequestData(batch.instance, batch.index, batch.count, true),
            ).toByteArray(),
        )

    // ─────────────────────────────────────────────────────────────────────
    // Transport (zrcadlí nvplib PhdManager.sendRequest 1:1)
    // ─────────────────────────────────────────────────────────────────────

    private fun transceive(command: ByteArray): ByteArray {
        stats.transceives++
        reader.onDataSent(command)
        val response = reader.readData(command)
        reader.onDataReceived(response)
        if (response.size < 2) throw NovoPenProtocolException("short T4 response")
        val sw = ((response[response.size - 2].toInt() and 0xFF) shl 8) or
            (response[response.size - 1].toInt() and 0xFF)
        if (sw != 0x9000) stats.nonOkStatusWords++
        return response.copyOfRange(0, response.size - 2)
    }

    /** Pošle jednu PHD zprávu a vrátí APDU odpovědi pera (prázdné = pero nic nemá). */
    private fun sendPhd(content: ByteArray): ByteArray {
        stats.exchanges++
        val packet = PhdPacket(seq = sequence++, content = content)
        transceive(T4Update(packet.toByteArray()).toByteArray())

        val len = u16(transceive(createReadPayload(0, 2)), 0)
        if (len == 0) {
            // Pero nemá co poslat (typicky po našem RLRE). nvplib by tu spadl.
            return ByteArray(0)
        }
        val out = ByteArrayOutputStream(len)
        var offset = 0
        var index = 0
        while (offset < len) {
            val chunk = minOf(MAX_READ_SIZE, len - offset)
            out.write(transceive(createReadPayload(2 + index * MAX_READ_SIZE, chunk)))
            offset += chunk
            index++
        }
        val result = parsePhdPacket(out.toByteArray())
        sequence = result.seq + 1
        transceive(T4Update(T4_ACK).toByteArray())
        return result.content
    }

    private class Phd(val seq: Int, val content: ByteArray)

    /** Stejné dekódování NDEF záznamu „PHD" jako nvplib `PhdPacket.fromByteArrayReader`. */
    private fun parsePhdPacket(bytes: ByteArray): Phd {
        var p = 0
        fun ub(): Int {
            if (p >= bytes.size) throw NovoPenProtocolException("truncated PHD packet")
            return bytes[p++].toInt() and 0xFF
        }
        val opcode = ub()
        ub() // type length
        val payloadLen = ub() - 1
        val hasId = opcode and (1 shl 3) != 0
        val headerLen = if (hasId) ub() else 0
        p += 3 // "PHD"
        p += headerLen
        val chk = ub()
        val remaining = bytes.size - p
        val realLen = if (remaining < payloadLen) remaining else maxOf(payloadLen, 0)
        val inner = bytes.copyOfRange(p, p + realLen)
        return Phd(seq = chk and 0x0F, content = inner)
    }

    private fun safeParse(apduBytes: ByteArray): Apdu? =
        if (apduBytes.size < 4) null else try {
            ApduDeserializer.fromByteArray(apduBytes)
        } catch (_: Exception) {
            null
        }

    // ─────────────────────────────────────────────────────────────────────
    // Dávka záznamů (MDC_NOTI_SEGMENT_DATA) — vlastní parser, ať se
    // záznamy „bez velikosti" NEZTRATÍ (nvplib je filtruje uvnitř EventReport).
    // ─────────────────────────────────────────────────────────────────────

    private class SegmentBatch(
        val invokeId: Int,
        val instance: Int,
        val index: Int,
        val count: Int,
        val status: Int,
        val records: List<PenRecord>,
    )

    private fun parseSegmentData(apdu: ByteArray): SegmentBatch? {
        if (apdu.size < 4 || u16(apdu, 0) != Apdu.PRST) return null
        return try {
            var p = 4 // at + length
            p += 2 // olen
            val invokeId = u16(apdu, p); p += 2
            val dchoice = u16(apdu, p); p += 2
            p += 2 // dlen
            if (dchoice != DataApdu.CONFIRMED_EVENT_REPORT_CHOSEN) return null
            p += 2 // handle
            val reportRelTime = s32(apdu, p); p += 4
            val eventType = u16(apdu, p); p += 2
            p += 2 // len
            if (eventType != MDC_NOTI_SEGMENT_DATA) return null
            val instance = u16(apdu, p); p += 2
            val index = s32(apdu, p); p += 4
            val count = s32(apdu, p); p += 4
            val status = u16(apdu, p); p += 2
            p += 2 // bcount
            if (count < 0 || p + count * 12 > apdu.size) {
                throw NovoPenProtocolException("segment data: bad count $count")
            }
            val now = clock()
            val records = ArrayList<PenRecord>(count)
            repeat(count) {
                val doseRel = s32(apdu, p); p += 4
                val rawUnits = s32(apdu, p); p += 4
                val flags = s32(apdu, p); p += 4
                // Stejný výpočet času jako nvplib InsulinDose.withUtcTime.
                val timeMs = now - ((reportRelTime.toLong() - doseRel.toLong()) * 1000L)
                records.add(PenRecord(timeMs = timeMs, rawUnits = rawUnits, flags = flags))
            }
            SegmentBatch(invokeId, instance, index, count, status, records)
        } catch (e: NovoPenProtocolException) {
            throw e
        } catch (_: IndexOutOfBoundsException) {
            throw NovoPenProtocolException("segment data: truncated")
        }
    }

    private fun atOf(apdu: ByteArray): Int? = if (apdu.size >= 2) u16(apdu, 0) else null

    private fun u16(b: ByteArray, o: Int): Int {
        if (o + 2 > b.size) throw NovoPenProtocolException("truncated u16")
        return ((b[o].toInt() and 0xFF) shl 8) or (b[o + 1].toInt() and 0xFF)
    }

    private fun s32(b: ByteArray, o: Int): Int {
        if (o + 4 > b.size) throw IndexOutOfBoundsException("truncated s32")
        return ((b[o].toInt() and 0xFF) shl 24) or ((b[o + 1].toInt() and 0xFF) shl 16) or
            ((b[o + 2].toInt() and 0xFF) shl 8) or (b[o + 3].toInt() and 0xFF)
    }
}

/**
 * Jeden záznam z paměti pera.
 *
 * [isValid] = pero změřilo velikost dávky (příznak `0x08000000`, jednotky ≠ `0xFFFF`).
 * Ostatní záznamy jsou „dávka neznámé velikosti" (Dexcom je ukazuje s „?") —
 * ⛔ nesmí zmizet potichu ani se počítat jako 0 U.
 */
data class PenRecord(val timeMs: Long, val rawUnits: Int, val flags: Int) {
    val isValid: Boolean
        get() = flags == InsulinDose.VALID_FLAG && (rawUnits and 0xFFFF) != 0xFFFF

    /** Jednotky jako dnes (nvplib: `units and 0xFFFF`, 0,1 U). Jen pro [isValid]. */
    val units: Double get() = (rawUnits and 0xFFFF).toDouble() / 10.0

    /** Horní 2 bajty = exponent −1 (`0xFF00`), jak vyžaduje xDrip+. Jen diagnostika. */
    val exponentOk: Boolean get() = (rawUnits ushr 16) == 0xFF00
}

class NovoPenProtocolException(message: String) : Exception(message)

/** Relace skončila na straně pera (RLRQ/ABRT) nebo zrušením — čistá chyba, ne pád. */
class PenEndedException(val reason: NovoPenSession.EndReason) :
    Exception("Pen session ended: ${reason.wire}")

/**
 * NFC-SPEED 2026-07 (#169): inkrementální čtení — ⛔ beze změny chování, jen
 * přesunuto z `NovoPenPlugin` (čistý JVM kód ⇒ testovatelné).
 */
object NovoPenStop {
    /**
     * Read this far PAST the stored watermark before aborting an incremental read.
     * Covers idempotency-key minute rounding and small drift in the pen's
     * reconstructed absolute dose timestamps between scans, so a genuinely-new dose
     * is never skipped. Known doses re-read inside this window are dropped by the
     * Dart idempotency dedup.
     */
    const val WATERMARK_OVERLAP_MS = 5L * 60L * 1000L // 5 minutes

    /**
     * Records stream NEWEST-first; stop once a batch reaches a dose at or below
     * (watermark − overlap), i.e. one we already imported. The batch that trips this
     * is still included, so every dose newer than the watermark is captured. No
     * watermark for a serial (new pen / debug page) → false → full read.
     */
    fun watermark(watermarks: Map<String, Long>): (String, List<PenRecord>) -> Boolean =
        { serial, batch ->
            val watermark = watermarks[serial]
            if (watermark == null) {
                false
            } else {
                val threshold = watermark - WATERMARK_OVERLAP_MS
                batch.any { it.timeMs <= threshold }
            }
        }
}
