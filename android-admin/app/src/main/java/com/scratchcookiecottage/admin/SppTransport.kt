package com.scratchcookiecottage.admin

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothSocket
import java.io.IOException
import java.io.OutputStream
import java.util.UUID

/**
 * Bluetooth Classic SPP. BLE GATT is not implemented: the ITPP130B is dual-mode,
 * and Classic SPP is the path that accepts a raw TSPL stream. If every attempt
 * below fails, the failure is reported to the page; there is no GATT fallback.
 *
 * Discovery is not cancelled and BLUETOOTH_SCAN is not requested. The printer
 * must already be paired.
 */
object SppTransport {
    val SPP_UUID: UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")

    @SuppressLint("MissingPermission")
    fun send(
        device: BluetoothDevice,
        jobs: List<ByteArray>,
        onPage: (index: Int, total: Int) -> Unit,
    ) {
        if (jobs.isEmpty()) return
        val socket = open(device)
        try {
            Thread.sleep(150)
            val out = socket.outputStream
            jobs.forEachIndexed { index, job ->
                onPage(index + 1, jobs.size)
                writeAll(out, job)
                out.flush()
                if (index != jobs.lastIndex) Thread.sleep(250)
            }
        } catch (e: InterruptedException) {
            throw IOException("Print cancelled.", e)
        } finally {
            try {
                socket.close()
            } catch (_: IOException) {
            }
        }
    }

    @SuppressLint("MissingPermission")
    private fun open(device: BluetoothDevice): BluetoothSocket {
        val attempts = listOf<() -> BluetoothSocket>(
            { device.createRfcommSocketToServiceRecord(SPP_UUID) },
            { device.createInsecureRfcommSocketToServiceRecord(SPP_UUID) },
            { channelOne(device) },
        )
        var last: Exception? = null
        for (factory in attempts) {
            val socket = try {
                factory()
            } catch (e: Exception) {
                last = e
                continue
            }
            if (connect(socket)) return socket
            last = IOException("connect failed")
            try {
                socket.close()
            } catch (_: IOException) {
            }
        }
        throw IOException("Turn the printer on and stay close to it.", last)
    }

    private fun connect(socket: BluetoothSocket): Boolean {
        var failure: Exception? = null
        val thread = Thread {
            try {
                socket.connect()
            } catch (e: Exception) {
                failure = e
            }
        }
        thread.start()
        try {
            thread.join(12_000)
        } catch (_: InterruptedException) {
            try {
                socket.close()
            } catch (_: IOException) {
            }
            return false
        }
        if (thread.isAlive) {
            try {
                socket.close()
            } catch (_: IOException) {
            }
            thread.join(500)
            return false
        }
        return failure == null && socket.isConnected
    }

    /** Some paired printers do not advertise the SPP UUID. Channel 1 is the usual RFCOMM port. */
    private fun channelOne(device: BluetoothDevice): BluetoothSocket {
        val method = device.javaClass.getMethod("createRfcommSocket", Integer.TYPE)
        return method.invoke(device, 1) as BluetoothSocket
    }

    private fun writeAll(out: OutputStream, data: ByteArray) {
        var offset = 0
        while (offset < data.size) {
            val count = minOf(1024, data.size - offset)
            out.write(data, offset, count)
            offset += count
        }
    }
}
