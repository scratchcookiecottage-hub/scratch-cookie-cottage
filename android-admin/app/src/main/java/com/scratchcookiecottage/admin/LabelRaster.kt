package com.scratchcookiecottage.admin

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import java.io.File
import java.io.IOException
import kotlin.math.min
import kotlin.math.roundToInt

class LabelPrintException(message: String) : Exception(message)

/**
 * Renders each PDF page at 203 dpi and wraps it in one TSPL label.
 * Page size in points / 72 × 203 is the dot size, so a 4×2 in label and a
 * 2×2 in sticker use the same path.
 */
object LabelRaster {
    /** ITPP130B print width is 108 mm. Letter sheets are refused. */
    const val MAX_WIDTH_MM = 108.5

    fun pdfToJobs(pdfBytes: ByteArray, cacheDir: File): List<ByteArray> {
        if (pdfBytes.size < 5 ||
            pdfBytes[0] != '%'.code.toByte() ||
            pdfBytes[1] != 'P'.code.toByte() ||
            pdfBytes[2] != 'D'.code.toByte() ||
            pdfBytes[3] != 'F'.code.toByte()
        ) {
            throw LabelPrintException("The server did not return a PDF. Refresh the page and log in again.")
        }
        val file = File.createTempFile("scc-label-", ".pdf", cacheDir)
        try {
            file.writeBytes(pdfBytes)
            val pfd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
            try {
                val renderer = PdfRenderer(pfd)
                try {
                    if (renderer.pageCount == 0) {
                        throw LabelPrintException("That PDF has no pages.")
                    }
                    val jobs = ArrayList<ByteArray>(renderer.pageCount)
                    for (i in 0 until renderer.pageCount) {
                        val page = renderer.openPage(i)
                        try {
                            jobs.add(pageToJob(page))
                        } finally {
                            page.close()
                        }
                    }
                    return jobs
                } finally {
                    renderer.close()
                }
            } finally {
                try {
                    pfd.close()
                } catch (_: IOException) {
                }
            }
        } finally {
            file.delete()
        }
    }

    /**
     * One test label. The sticker page asks for 50.8 mm square, which matches
     * the 2 in round roll. The labels page uses 4×2 in.
     */
    fun testLabelJob(widthMm: Double, heightMm: Double): ByteArray {
        val widthDots = (widthMm / 25.4 * TsplEncoder.DPI).roundToInt().coerceAtLeast(1)
        val heightDots = (heightMm / 25.4 * TsplEncoder.DPI).roundToInt().coerceAtLeast(1)
        val bitmap = Bitmap.createBitmap(widthDots, heightDots, Bitmap.Config.ARGB_8888)
        try {
            drawTestLabel(bitmap)
            return bitmapToJob(bitmap, widthMm = widthMm, heightMm = heightMm)
        } finally {
            bitmap.recycle()
        }
    }

    private fun pageToJob(page: PdfRenderer.Page): ByteArray {
        val widthPt = page.width.toDouble()
        val heightPt = page.height.toDouble()
        if (widthPt < 1.0 || heightPt < 1.0) {
            throw LabelPrintException("That PDF page has no printable size.")
        }
        val widthMm = widthPt / 72.0 * 25.4
        val heightMm = heightPt / 72.0 * 25.4
        if (widthMm > MAX_WIDTH_MM) {
            throw LabelPrintException(
                "This PDF page is ${TsplEncoder.formatMm(widthMm)} × ${TsplEncoder.formatMm(heightMm)} mm. " +
                    "The printer only prints labels up to about 108 mm wide. " +
                    "Use Download PDF for a Letter sheet, or a file with one label per page.",
            )
        }
        val widthDots = TsplEncoder.pointsToDots(widthPt)
        val heightDots = TsplEncoder.pointsToDots(heightPt)
        if (widthDots < 1 || heightDots < 1) {
            throw LabelPrintException("That PDF page has no printable size.")
        }
        val bitmap = Bitmap.createBitmap(widthDots, heightDots, Bitmap.Config.ARGB_8888)
        try {
            bitmap.eraseColor(Color.WHITE)
            page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_PRINT)
            return bitmapToJob(bitmap, widthMm, heightMm)
        } finally {
            bitmap.recycle()
        }
    }

    private fun bitmapToJob(bitmap: Bitmap, widthMm: Double, heightMm: Double): ByteArray {
        val width = bitmap.width
        val height = bitmap.height
        val pixels = IntArray(width * height)
        bitmap.getPixels(pixels, 0, width, 0, 0, width, height)
        return TsplEncoder.encode(
            widthDots = width,
            heightDots = height,
            isBlack = { x, y -> TsplEncoder.isBlackArgb(pixels[y * width + x]) },
            widthMm = widthMm,
            heightMm = heightMm,
        )
    }

    private fun drawTestLabel(bitmap: Bitmap) {
        val canvas = Canvas(bitmap)
        canvas.drawColor(Color.WHITE)
        val width = bitmap.width.toFloat()
        val height = bitmap.height.toFloat()
        val black = Paint().apply {
            color = Color.BLACK
            style = Paint.Style.FILL
            isAntiAlias = false
        }
        val bar = (height * 0.14f).coerceIn(24f, 56f)
        canvas.drawRect(0f, 0f, width, bar, black)
        val top = Paint().apply {
            color = Color.WHITE
            textSize = bar * 0.62f
            textAlign = Paint.Align.CENTER
            typeface = Typeface.DEFAULT_BOLD
            isAntiAlias = true
        }
        canvas.drawText("TOP", width / 2f, bar * 0.78f, top)
        val title = Paint().apply {
            color = Color.BLACK
            textAlign = Paint.Align.CENTER
            typeface = Typeface.DEFAULT_BOLD
            isAntiAlias = true
            textSize = (width * 0.11f).coerceIn(20f, 60f)
        }
        var y = bar + title.textSize + 6f
        canvas.drawText("SCC TEST", width / 2f, y, title)
        val body = Paint(title).apply {
            typeface = Typeface.DEFAULT
            textSize = (width * 0.05f).coerceIn(13f, 26f)
        }
        for (line in listOf("Black bar, white page.", "TOP at top = direction.", "One sticker = gap.")) {
            y += body.textSize + 8f
            if (y > height * 0.68f) break
            canvas.drawText(line, width / 2f, y, body)
        }
        val box = (min(width, height) * 0.14f).coerceIn(22f, 64f)
        val left = width / 2f - box * 1.2f
        val markTop = height * 0.74f
        canvas.drawRect(left, markTop, left + box, markTop + box, black)
        val holeLeft = width / 2f + box * 0.2f
        canvas.drawRect(holeLeft, markTop, holeLeft + box, markTop + box, black)
        val inset = box * 0.28f
        canvas.drawRect(
            holeLeft + inset,
            markTop + inset,
            holeLeft + box - inset,
            markTop + box - inset,
            Paint().apply { color = Color.WHITE },
        )
        val ring = Paint().apply {
            color = Color.BLACK
            style = Paint.Style.STROKE
            strokeWidth = (min(width, height) * 0.008f).coerceAtLeast(2f)
            isAntiAlias = true
        }
        canvas.drawCircle(width / 2f, height / 2f, min(width, height) / 2f - ring.strokeWidth, ring)
    }
}
