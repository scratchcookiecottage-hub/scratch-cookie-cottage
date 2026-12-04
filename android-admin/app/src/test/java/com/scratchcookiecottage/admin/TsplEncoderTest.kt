package com.scratchcookiecottage.admin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TsplEncoderTest {
    @Test
    fun widthBytes_and_pointsToDots_forLabelAndStickerPages() {
        assertEquals(1, TsplEncoder.widthBytes(1))
        assertEquals(1, TsplEncoder.widthBytes(8))
        assertEquals(2, TsplEncoder.widthBytes(9))
        // 4 in × 203 dpi = 812 dots, which is not a whole number of bytes.
        assertEquals(102, TsplEncoder.widthBytes(812))
        // 2 in × 203 dpi = 406 dots (a 2×2 in sticker page is 406×406).
        assertEquals(51, TsplEncoder.widthBytes(406))
        assertEquals(812, TsplEncoder.pointsToDots(288.0))
        assertEquals(406, TsplEncoder.pointsToDots(144.0))
    }

    @Test
    fun preamble_usesMmGapDirectionDensityAndSpeed() {
        assertEquals(
            "SIZE 101.60 mm,50.80 mm\r\n" +
                "GAP 3.00 mm,0 mm\r\n" +
                "DIRECTION 1,0\r\n" +
                "DENSITY 8\r\n" +
                "SPEED 5\r\n" +
                "CLS\r\n",
            TsplEncoder.preamble(101.6, 50.8),
        )
        assertEquals(
            "SIZE 50.80 mm,50.80 mm\r\n" +
                "GAP 2.00 mm,0 mm\r\n" +
                "DIRECTION 0,1\r\n" +
                "DENSITY 8\r\n" +
                "SPEED 5\r\n" +
                "CLS\r\n",
            TsplEncoder.preamble(
                widthMm = 50.8,
                heightMm = 50.8,
                gapMm = 2.0,
                direction = 0,
                mirror = 1,
            ),
        )
    }

    @Test
    fun pack_oneBitIsWhite_msbIsTheLeftPixel_paddingBitsAreWhite() {
        // Only the leftmost pixel is black. That clears the high bit; the rest stay white.
        val leftBlack = TsplEncoder.pack(8, 1) { x, _ -> x == 0 }
        assertEquals(0x7F, leftBlack[0].toInt() and 0xFF)

        // B W B W B W B W → 0b01010101 when a 1 bit is white.
        val checker = TsplEncoder.pack(8, 1) { x, _ -> x % 2 == 0 }
        assertEquals(0x55, checker[0].toInt() and 0xFF)

        // 10 black pixels. The last byte holds 2 black bits and 6 white padding bits.
        val paddedBlack = TsplEncoder.pack(10, 1) { _, _ -> true }
        assertEquals(2, paddedBlack.size)
        assertEquals(0x00, paddedBlack[0].toInt() and 0xFF)
        assertEquals(0x3F, paddedBlack[1].toInt() and 0xFF)

        val paddedWhite = TsplEncoder.pack(10, 1) { _, _ -> false }
        assertEquals(0xFF, paddedWhite[0].toInt() and 0xFF)
        assertEquals(0xFF, paddedWhite[1].toInt() and 0xFF)

        val twoRows = TsplEncoder.pack(8, 2) { _, y -> y == 0 }
        assertEquals(2, twoRows.size)
        assertEquals(0x00, twoRows[0].toInt() and 0xFF)
        assertEquals(0xFF, twoRows[1].toInt() and 0xFF)
    }

    @Test
    fun encode_writesRawBitmapBytesBetweenTheHeaderAndPrint() {
        val job = TsplEncoder.encode(
            widthDots = 8,
            heightDots = 2,
            isBlack = { _, y -> y == 0 },
            widthMm = 10.0,
            heightMm = 2.5,
        )
        val header = "SIZE 10.00 mm,2.50 mm\r\n" +
            "GAP 3.00 mm,0 mm\r\n" +
            "DIRECTION 1,0\r\n" +
            "DENSITY 8\r\n" +
            "SPEED 5\r\n" +
            "CLS\r\n" +
            "BITMAP 0,0,1,2,0,"
        val head = header.toByteArray(Charsets.US_ASCII)
        assertEquals(head.size + 2 + "\r\nPRINT 1,1\r\n".length, job.size)
        assertTrue(job.copyOfRange(0, head.size).contentEquals(head))
        assertEquals(0x00, job[head.size].toInt() and 0xFF)
        assertEquals(0xFF, job[head.size + 1].toInt() and 0xFF)
        assertEquals(
            "\r\nPRINT 1,1\r\n",
            job.copyOfRange(head.size + 2, job.size).toString(Charsets.US_ASCII),
        )
    }

    @Test
    fun threshold_countsDarkOpaquePixelsAsBlack() {
        assertTrue(TsplEncoder.isBlackArgb(0xFF000000.toInt()))
        assertFalse(TsplEncoder.isBlackArgb(0xFFFFFFFF.toInt()))
        assertFalse(TsplEncoder.isBlackArgb(0x00000000))
        assertTrue(TsplEncoder.isBlackArgb(0xFF7F7F7F.toInt()))
        assertFalse(TsplEncoder.isBlackArgb(0xFF808080.toInt()))
    }
}
