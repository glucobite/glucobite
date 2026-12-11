package com.glucobite.mobile

import net.cacheux.nvplib.DataReader
import java.io.IOException

/**
 * Falešné pero NovoPen pro JVM testy: simuluje NFC Forum Type 4 tag s NDEF
 * souborem jako „poštovní schránkou" PHDC (tak pero skutečně komunikuje).
 *
 * - `SELECT` → 90 00, `READ BINARY` z CC / NDEF souboru.
 * - `UPDATE BINARY` = zpráva od čtečky (appky). Potvrzení `d0 00 00` se jen
 *   zaznamená; jinak se zpráva uloží do [sent] a pero připraví odpověď:
 *   `RLRQ` → `RLRE`, `RLRE` → nic, jinak další zpráva ze [script].
 *
 * Implementuje rozhraní `DataReader` z nvplib ⇒ stejné pero jde přehrát i starým
 * `NvpController` (srovnání „dnes × po opravě" a počtu NFC výměn).
 */
class FakePen(
    private val script: MutableList<ByteArray> = CapturedPen.script(),
    /** Číslo transceive (od 1), na kterém pero „vypadne" (IOException), −1 = nikdy. */
    private val failAtTransceive: Int = -1,
) : DataReader {

    /** APDU (obsah PHD), které appka peru poslala — bez T4 potvrzení. */
    val sent = mutableListOf<ByteArray>()
    var transceives = 0
        private set
    var acks = 0
        private set

    private val cc = CapturedPen.hex("000F20010C010C0406E104010C0000")
    private var ccSelected = false
    private var outgoing: ByteArray = ByteArray(2) // NLEN = 0

    init {
        if (script.isNotEmpty()) setOutgoing(script.removeAt(0), seq = 0)
    }

    override fun readData(input: ByteArray): ByteArray {
        transceives++
        if (transceives == failAtTransceive) throw IOException("Tag was lost.")
        val ins = input[1].toInt() and 0xFF
        return when (ins) {
            0xA4 -> {
                // SELECT: E1 03 = Capability Container, jinak aplikace / NDEF soubor.
                val lc = input[4].toInt() and 0xFF
                val data = input.copyOfRange(5, 5 + lc)
                ccSelected = data.size == 2 && data[0] == 0xE1.toByte() && data[1] == 0x03.toByte()
                ok()
            }
            0xB0 -> {
                val offset = ((input[2].toInt() and 0xFF) shl 8) or (input[3].toInt() and 0xFF)
                val len = input[4].toInt() and 0xFF
                val file = if (ccSelected) cc else outgoing
                val end = minOf(file.size, offset + len)
                val slice = if (offset >= end) ByteArray(0) else file.copyOfRange(offset, end)
                slice + byteArrayOf(0x90.toByte(), 0x00)
            }
            0xD6 -> {
                val payload = input.copyOfRange(7, input.size) // CLA INS P1 P2 Lc NLEN(2)
                if (payload.size == 3 && payload[0] == 0xd0.toByte()) {
                    acks++
                } else {
                    onManagerMessage(payload)
                }
                ok()
            }
            else -> byteArrayOf(0x6D, 0x00)
        }
    }

    private fun onManagerMessage(ndefRecord: ByteArray) {
        // D1 03 len 'P' 'H' 'D' chk content…
        val chk = ndefRecord[6].toInt() and 0xFF
        val apdu = ndefRecord.copyOfRange(7, ndefRecord.size)
        sent.add(apdu)
        val seq = (chk and 0x0F) + 1
        val at = if (apdu.size >= 2) ((apdu[0].toInt() and 0xFF) shl 8) or (apdu[1].toInt() and 0xFF) else -1
        when (at) {
            0xE400 -> setOutgoing(NovoPenSession.RLRE_NORMAL, seq) // RLRQ → RLRE
            0xE500 -> outgoing = ByteArray(2) // po RLRE pero nic neposílá
            else -> if (script.isNotEmpty()) setOutgoing(script.removeAt(0), seq) else outgoing = ByteArray(2)
        }
    }

    private fun setOutgoing(apdu: ByteArray, seq: Int) {
        val record = byteArrayOf(
            0xD1.toByte(), 0x03, (apdu.size + 1).toByte(),
            'P'.code.toByte(), 'H'.code.toByte(), 'D'.code.toByte(),
            (0x80 or (seq and 0x0F)).toByte(),
        ) + apdu
        val nlen = byteArrayOf(((record.size shr 8) and 0xFF).toByte(), (record.size and 0xFF).toByte())
        outgoing = nlen + record
    }

    private fun ok() = byteArrayOf(0x90.toByte(), 0x00)

    fun sentAt(i: Int): Int = u16(sent[i], 0)

    fun lastSentAt(): Int = u16(sent.last(), 0)

    companion object {
        // REVIZE 30. 9.: `sent` obsahuje i PRÁZDNÉ zprávy (prázdný dotaz = vyzvednutí
        // zprávy pera, jako nvplib) ⇒ krátké pole = −1 místo IndexOutOfBounds.
        fun u16(b: ByteArray, o: Int): Int =
            if (b.size < o + 2) -1 else ((b[o].toInt() and 0xFF) shl 8) or (b[o + 1].toInt() and 0xFF)
    }
}
