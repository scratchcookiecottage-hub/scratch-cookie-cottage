package com.scratchcookiecottage.admin

import java.util.Locale
import kotlin.math.roundToInt

/**
 * TSC/TSPL bytes for one label.
 *
 * BITMAP mode 0 on this firmware family treats a 1 bit as white and a 0 bit as
 * black. [ONE_BIT_IS_WHITE] is the switch: if a test label prints as a black
 * sheet with white artwork, set it to false.
 *
 * [DEFAULT_DIRECTION] 1 with mirror 0 prints the bitmap top row first, which
 * matches a PDF rendered with its top at y=0. If the test label comes out
 * upside down, use direction 0. If it is mirrored, set mirror to 1.
 *
 * [DEFAULT_GAP_MM] is the gap between die-cut labels. The self-test is gap
 * mode. If the black bar on the test label is clipped or sits on the next
 * label, try 2.0 mm.
 */
object TsplEncoder {
    const val DPI = 203
    const val ONE_BIT_IS_WHITE = true
    const val DEFAULT_GAP_MM = 3.0
    const val DEFAULT_DIRECTION = 1
    const val DEFAULT_MIRROR = 0
    const val DEFAULT_DENSITY = 8
    const val DEFAULT_SPEED = 5
    const val THRESHOLD = 128

    fun widthBytes(widthDots: Int): Int = (widthDots + 7) / 8

    fun pointsToDots(points: Double, dpi: Int = DPI): Int =
        (points / 72.0 * dpi).roundToInt()

    fun formatMm(mm: Double): String = String.format(Locale.US, "%.2f", mm)

    /** Opaque pixels darker than [threshold] print. Transparent pixels do not. */
    fun isBlackArgb(pixel: Int, threshold: Int = THRESHOLD): Boolean {
        val alpha = (pixel ushr 24) and 0xFF
        if (alpha < 128) return false
        val red = (pixel ushr 16) and 0xFF
        val green = (pixel ushr 8) and 0xFF
        val blue = pixel and 0xFF
        val luminance = (red * 77 + green * 150 + blue * 29) ushr 8
        return luminance < threshold
    }

    fun preamble(
        widthMm: Double,
        heightMm: Double,
        gapMm: Double = DEFAULT_GAP_MM,
        direction: Int = DEFAULT_DIRECTION,
        mirror: Int = DEFAULT_MIRROR,
        density: Int = DEFAULT_DENSITY,
        speed: Int = DEFAULT_SPEED,
    ): String = buildString {
        append("SIZE ")
        append(formatMm(widthMm))
        append(" mm,")
        append(formatMm(heightMm))
        append(" mm\r\n")
        append("GAP ")
        append(formatMm(gapMm))
        append(" mm,0 mm\r\n")
        append("DIRECTION ")
        append(direction)
        append(",")
        append(mirror)
        append("\r\n")
        append("DENSITY ")
        append(density)
        append("\r\n")
        append("SPEED ")
        append(speed)
        append("\r\n")
        append("CLS\r\n")
    }

    /**
     * Row-major TSPL bitmap. The leftmost pixel is the high bit of each byte.
     * Width is rounded up to a whole number of bytes; the extra bits are white
     * so a label whose width is not a multiple of 8 does not grow a black stripe.
     */
    fun pack(widthDots: Int, heightDots: Int, isBlack: (x: Int, y: Int) -> Boolean): ByteArray {
        require(widthDots > 0 && heightDots > 0)
        val bytesPerRow = widthBytes(widthDots)
        val out = ByteArray(bytesPerRow * heightDots)
        for (y in 0 until heightDots) {
            for (x in 0 until widthDots) {
                val printBit = if (ONE_BIT_IS_WHITE) !isBlack(x, y) else isBlack(x, y)
                if (!printBit) continue
                val index = y * bytesPerRow + (x ushr 3)
                val mask = 0x80 ushr (x and 7)
                out[index] = (out[index].toInt() or mask).toByte()
            }
        }
        if (ONE_BIT_IS_WHITE) {
            val usedInLastByte = widthDots and 7
            if (usedInLastByte != 0) {
                val whitePadding = 0xFF ushr usedInLastByte
                val lastByteColumn = widthDots ushr 3
                for (y in 0 until heightDots) {
                    val index = y * bytesPerRow + lastByteColumn
                    out[index] = (out[index].toInt() or whitePadding).toByte()
                }
            }
        }
        return out
    }

    fun encode(
        widthDots: Int,
        heightDots: Int,
        isBlack: (x: Int, y: Int) -> Boolean,
        widthMm: Double,
        heightMm: Double,
        gapMm: Double = DEFAULT_GAP_MM,
        direction: Int = DEFAULT_DIRECTION,
        mirror: Int = DEFAULT_MIRROR,
        density: Int = DEFAULT_DENSITY,
        speed: Int = DEFAULT_SPEED,
    ): ByteArray {
        val packed = pack(widthDots, heightDots, isBlack)
        val header = preamble(widthMm, heightMm, gapMm, direction, mirror, density, speed) +
            "BITMAP 0,0,${widthBytes(widthDots)},$heightDots,0,"
        val footer = "\r\nPRINT 1,1\r\n"
        val head = header.toByteArray(Charsets.US_ASCII)
        val tail = footer.toByteArray(Charsets.US_ASCII)
        return ByteArray(head.size + packed.size + tail.size).also { job ->
            head.copyInto(job, 0)
            packed.copyInto(job, head.size)
            tail.copyInto(job, head.size + packed.size)
        }
    }
}
