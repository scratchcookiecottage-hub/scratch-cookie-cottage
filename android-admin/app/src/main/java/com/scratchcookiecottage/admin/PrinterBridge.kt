package com.scratchcookiecottage.admin

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothManager
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.WebView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.lang.ref.WeakReference
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * window.SCCPrinter. Work happens on [io]. The page hears progress through
 * window.sccPrinterEvent({type, message, ...}).
 */
class PrinterBridge(
    activity: AppCompatActivity,
    private val webView: WebView,
    private val requestConnectPermission: () -> Unit,
) {
    private val appContext = activity.applicationContext
    private val activityRef = WeakReference(activity)
    private val store = PrinterStore(appContext)
    private val main = Handler(Looper.getMainLooper())
    private val io: ExecutorService = Executors.newSingleThreadExecutor()

    @Volatile
    var pageUrl: String = ""

    @Volatile
    private var printing = false

    private var pendingAfterPermission: (() -> Unit)? = null
    private var dialog: AlertDialog? = null

    fun shutdown() {
        io.shutdownNow()
        main.post { dialog?.dismiss() }
    }

    fun onConnectPermissionResult(granted: Boolean) {
        val next = pendingAfterPermission
        pendingAfterPermission = null
        if (!granted) {
            printing = false
            emit(
                "error",
                "Bluetooth permission is needed. Allow Bluetooth when Android asks, " +
                    "or turn it on under Settings → Apps → SCC Admin → Permissions.",
            )
            return
        }
        next?.invoke()
    }

    @JavascriptInterface
    fun printerJson(): String {
        val saved = store.get()
        return JSONObject()
            .put("name", saved?.name ?: "")
            .put("address", saved?.address ?: "")
            .toString()
    }

    @JavascriptInterface
    fun forgetPrinter() {
        if (printing) {
            emit("error", "Already printing. Wait until this job finishes.")
            return
        }
        store.forget()
        emit("printer", "Printer forgotten.", mapOf("name" to "", "address" to ""))
    }

    @JavascriptInterface
    fun choosePrinter() {
        if (printing) {
            emit("error", "Already printing. Wait until this job finishes.")
            return
        }
        withBondedDevices(forPrint = false, onAddress = {})
    }

    @JavascriptInterface
    fun testPrint() {
        // 4×2 in cookie-label stock.
        startTest(4 * 25.4, 2 * 25.4)
    }

    /** Square test for the 2 in round sticker roll. Width and height are millimetres. */
    @JavascriptInterface
    fun testPrintMm(widthMm: Double, heightMm: Double) {
        if (
            widthMm < 20.0 ||
            heightMm < 20.0 ||
            widthMm > LabelRaster.MAX_WIDTH_MM ||
            heightMm > 200.0
        ) {
            emit("error", "That test label does not fit this printer.")
            return
        }
        startTest(widthMm, heightMm)
    }

    private fun startTest(widthMm: Double, heightMm: Double) {
        beginJob { address ->
            io.execute {
                try {
                    val job = LabelRaster.testLabelJob(widthMm, heightMm)
                    send(address, listOf(job), "Test label sent.")
                } catch (e: Exception) {
                    emit("error", messageOf(e))
                } finally {
                    printing = false
                }
            }
        }
    }

    @JavascriptInterface
    fun printUrl(url: String?) {
        val target = url?.trim().orEmpty()
        if (target.isBlank()) {
            emit("error", "Nothing to print.")
            return
        }
        beginJob { address ->
            io.execute {
                try {
                    emit("progress", "Fetching labels…")
                    val pdf = fetchPdf(target)
                    val jobs = LabelRaster.pdfToJobs(pdf, appContext.cacheDir)
                    send(address, jobs, "Printed ${jobs.size}.")
                } catch (e: Exception) {
                    emit("error", messageOf(e))
                } finally {
                    printing = false
                }
            }
        }
    }

    @JavascriptInterface
    fun printBase64(data: String?) {
        val raw = data?.trim().orEmpty()
        if (raw.isBlank()) {
            emit("error", "Nothing to print.")
            return
        }
        beginJob { address ->
            io.execute {
                try {
                    emit("progress", "Preparing labels…")
                    val pdf = decodePdf(raw)
                    val jobs = LabelRaster.pdfToJobs(pdf, appContext.cacheDir)
                    send(address, jobs, "Printed ${jobs.size}.")
                } catch (e: Exception) {
                    emit("error", messageOf(e))
                } finally {
                    printing = false
                }
            }
        }
    }

    private fun beginJob(start: (address: String) -> Unit) {
        if (printing) {
            emit("error", "Already printing. Wait until this job finishes.")
            return
        }
        printing = true
        withBondedDevices(forPrint = true, onAddress = start, onAbortExtra = { printing = false })
    }

    private fun withBondedDevices(
        forPrint: Boolean,
        onAddress: (String) -> Unit,
        onAbortExtra: () -> Unit = {},
    ) {
        ensurePermission {
            io.execute {
                val devices = try {
                    bondedDevices()
                } catch (e: Exception) {
                    if (forPrint) printing = false
                    emit("error", messageOf(e))
                    return@execute
                }
                main.post {
                    val activity = activityRef.get()
                    if (activity == null || activity.isDestroyed) {
                        if (forPrint) printing = false
                        return@post
                    }
                    resolve(devices, forPrint, onAddress) { message ->
                        onAbortExtra()
                        if (message.isNotBlank()) emit("error", message)
                    }
                }
            }
        }
    }

    private fun ensurePermission(then: () -> Unit) {
        if (hasConnectPermission()) {
            then()
            return
        }
        pendingAfterPermission = then
        main.post { requestConnectPermission() }
    }

    private fun hasConnectPermission(): Boolean {
        if (Build.VERSION.SDK_INT < 31) return true
        return androidx.core.content.ContextCompat.checkSelfPermission(
            appContext,
            android.Manifest.permission.BLUETOOTH_CONNECT,
        ) == android.content.pm.PackageManager.PERMISSION_GRANTED
    }

    private fun resolve(
        devices: List<Bonded>,
        forPrint: Boolean,
        onAddress: (String) -> Unit,
        onAbort: (String) -> Unit,
    ) {
        val saved = store.get()
        val savedDevice = saved?.let { item ->
            devices.find { it.address.equals(item.address, ignoreCase = true) }
        }
        if (forPrint && savedDevice != null) {
            onAddress(savedDevice.address)
            return
        }
        val preferred = devices.filter { it.preferred }
        if (forPrint && saved == null && preferred.size == 1) {
            remember(preferred[0])
            onAddress(preferred[0].address)
            return
        }
        if (devices.isEmpty()) {
            onAbort(
                "Printer not found. Pair ITPP130B-A373 in Android Bluetooth settings " +
                    "(PIN 0000 if it asks), then try again.",
            )
            return
        }
        val message = when {
            saved != null && savedDevice == null ->
                "Saved printer is not paired anymore. Choose a paired device."
            preferred.isEmpty() ->
                "None of the paired devices is named ITPP130B or MUNBYN. " +
                    "Pair that printer, or pick another device."
            preferred.size > 1 && saved == null ->
                "More than one label printer is paired. Choose one."
            else -> "Choose the printer to use."
        }
        showPicker(devices, message, forPrint, onAddress, onAbort)
    }

    private fun showPicker(
        devices: List<Bonded>,
        message: String,
        forPrint: Boolean,
        onAddress: (String) -> Unit,
        onAbort: (String) -> Unit,
    ) {
        val activity = activityRef.get()
        if (activity == null || activity.isDestroyed) {
            onAbort(if (forPrint) "Print cancelled." else "")
            return
        }
        val labels = devices.map { "${it.name} (${it.address})" }.toTypedArray()
        val saved = store.get()
        var initial = devices.indexOfFirst { it.address.equals(saved?.address, ignoreCase = true) }
        if (initial < 0) initial = devices.indexOfFirst { it.preferred }
        if (initial < 0) initial = 0
        val chosen = intArrayOf(initial)
        val handled = booleanArrayOf(false)
        fun finish(address: String?, abortMessage: String) {
            if (handled[0]) return
            handled[0] = true
            if (address != null) onAddress(address) else onAbort(abortMessage)
        }
        val builder = AlertDialog.Builder(activity)
            .setTitle("Choose printer")
            .setMessage(message)
            .setSingleChoiceItems(labels, initial) { _, which -> chosen[0] = which }
            .setPositiveButton("Use this printer") { _, _ ->
                val device = devices[chosen[0]]
                remember(device)
                if (forPrint) finish(device.address, "") else finish(null, "")
            }
            .setNegativeButton("Cancel") { _, _ ->
                finish(null, if (forPrint) "Print cancelled." else "")
            }
            .setOnCancelListener {
                finish(null, if (forPrint) "Print cancelled." else "")
            }
        if (saved != null) {
            builder.setNeutralButton("Forget") { _, _ ->
                store.forget()
                emit("printer", "Printer forgotten.", mapOf("name" to "", "address" to ""))
                finish(null, if (forPrint) "Print cancelled." else "")
            }
        }
        dialog?.dismiss()
        dialog = builder.create()
        dialog?.show()
    }

    private fun remember(device: Bonded) {
        store.save(device.name, device.address)
        emit("printer", "", mapOf("name" to device.name, "address" to device.address))
    }

    @SuppressLint("MissingPermission")
    private fun bondedDevices(): List<Bonded> {
        val adapter = adapter() ?: throw LabelPrintException("Bluetooth is not available on this phone.")
        if (!adapter.isEnabled) throw LabelPrintException("Bluetooth off")
        return adapter.bondedDevices.orEmpty().map { device ->
            val raw = device.name?.trim().orEmpty()
            Bonded(
                name = raw.ifBlank { "Unnamed device" },
                address = device.address,
                preferred = nameMatches(raw),
            )
        }.sortedWith(
            compareByDescending<Bonded> { it.preferred }.thenBy { it.name.lowercase(Locale.US) },
        )
    }

    @SuppressLint("MissingPermission")
    private fun device(address: String): BluetoothDevice {
        val adapter = adapter() ?: throw LabelPrintException("Bluetooth is not available on this phone.")
        if (!adapter.isEnabled) throw LabelPrintException("Bluetooth off")
        return try {
            adapter.getRemoteDevice(address)
        } catch (_: IllegalArgumentException) {
            throw LabelPrintException("Printer not found. Choose the printer again.")
        }
    }

    private fun adapter(): BluetoothAdapter? {
        val manager = appContext.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
        return manager?.adapter
    }

    private fun nameMatches(name: String): Boolean {
        val normalized = name.trim().uppercase(Locale.US)
        return normalized.startsWith("ITPP130B") || normalized.startsWith("MUNBYN")
    }

    private fun send(address: String, jobs: List<ByteArray>, done: String) {
        SppTransport.send(device(address), jobs) { index, total ->
            emit(
                "progress",
                "Printing $index of $total",
                mapOf("index" to index, "total" to total),
            )
        }
        emit("done", done)
    }

    private fun fetchPdf(url: String): ByteArray {
        val uri = Uri.parse(url)
        val scheme = uri.scheme?.lowercase(Locale.US)
        if (scheme != "http" && scheme != "https") {
            throw LabelPrintException("That file is not a PDF on this admin site.")
        }
        val pageHost = Uri.parse(pageUrl).host
        if (pageHost.isNullOrBlank()) {
            throw LabelPrintException("Open the labels page and try again.")
        }
        if (!pageHost.equals(uri.host, ignoreCase = true)) {
            throw LabelPrintException("That file is not on this admin site.")
        }
        val cookie = cookieHeader(url)
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000
            readTimeout = 60_000
            instanceFollowRedirects = true
            setRequestProperty("Accept", "application/pdf")
            setRequestProperty("X-SCC-App", Prefs.pushSecret(appContext))
            if (cookie.isNotBlank()) setRequestProperty("Cookie", cookie)
        }
        try {
            val code = connection.responseCode
            if (code !in 200..299) {
                throw LabelPrintException(
                    "The label file could not be downloaded (HTTP $code). Refresh and log in again.",
                )
            }
            val bytes = connection.inputStream.use { readCapped(it, MAX_PDF_BYTES) }
            if (bytes.size < 5 || bytes[0] != '%'.code.toByte()) {
                throw LabelPrintException("The server did not return a PDF. Refresh the page and log in again.")
            }
            return bytes
        } catch (e: LabelPrintException) {
            throw e
        } catch (_: IOException) {
            throw LabelPrintException("Could not download the labels. Check the internet connection.")
        } finally {
            connection.disconnect()
        }
    }

    private fun cookieHeader(url: String): String {
        val box = arrayOfNulls<String>(1)
        val latch = CountDownLatch(1)
        main.post {
            try {
                box[0] = CookieManager.getInstance().getCookie(url)
            } finally {
                latch.countDown()
            }
        }
        latch.await(2, TimeUnit.SECONDS)
        return box[0].orEmpty()
    }

    private fun decodePdf(raw: String): ByteArray {
        val payload = raw.substringAfter("base64,", raw)
        val bytes = try {
            Base64.decode(payload, Base64.DEFAULT)
        } catch (_: IllegalArgumentException) {
            throw LabelPrintException("That PDF data could not be read.")
        }
        if (bytes.size > MAX_PDF_BYTES) {
            throw LabelPrintException("That PDF is too large to print from the phone.")
        }
        return bytes
    }

    private fun readCapped(input: InputStream, cap: Int): ByteArray {
        val out = ByteArrayOutputStream()
        val buffer = ByteArray(8192)
        var total = 0
        while (true) {
            val count = input.read(buffer)
            if (count < 0) break
            total += count
            if (total > cap) {
                throw LabelPrintException("That PDF is too large to print from the phone.")
            }
            out.write(buffer, 0, count)
        }
        return out.toByteArray()
    }

    private fun messageOf(error: Exception): String {
        if (error is LabelPrintException) return error.message ?: "Could not print."
        if (error is SecurityException) {
            return "Bluetooth permission is needed. Allow Bluetooth for SCC Admin, then try again."
        }
        val detail = error.message?.trim().orEmpty()
        if (detail.equals("Bluetooth off", ignoreCase = true)) return "Bluetooth off"
        if (error is IOException) {
            return if (detail.isBlank()) {
                "Could not connect to the printer."
            } else {
                "Could not connect to the printer. $detail"
            }
        }
        return detail.ifBlank { "Could not print." }
    }

    private fun emit(type: String, message: String, extras: Map<String, Any?> = emptyMap()) {
        val payload = JSONObject()
        payload.put("type", type)
        payload.put("message", message)
        for ((key, value) in extras) {
            payload.put(key, value)
        }
        val argument = JSONObject.quote(payload.toString())
        main.post {
            val activity = activityRef.get() ?: return@post
            if (activity.isDestroyed) return@post
            webView.evaluateJavascript(
                "window.sccPrinterEvent && window.sccPrinterEvent($argument);",
                null,
            )
        }
    }

    private data class Bonded(val name: String, val address: String, val preferred: Boolean)

    companion object {
        private const val MAX_PDF_BYTES = 15 * 1024 * 1024
    }
}
