package com.scratchcookiecottage.admin

import android.content.Context

/** Remembers the printer the owner picked. Kept out of [Prefs] so the push secret stays untouched. */
class PrinterStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    data class Saved(val name: String, val address: String)

    fun get(): Saved? {
        val address = prefs.getString(KEY_ADDRESS, "").orEmpty()
        if (address.isBlank()) return null
        return Saved(name = prefs.getString(KEY_NAME, "").orEmpty(), address = address)
    }

    fun save(name: String, address: String) {
        prefs.edit().putString(KEY_NAME, name).putString(KEY_ADDRESS, address).apply()
    }

    fun forget() {
        prefs.edit().remove(KEY_NAME).remove(KEY_ADDRESS).apply()
    }

    companion object {
        private const val FILE = "scc_printer"
        private const val KEY_NAME = "name"
        private const val KEY_ADDRESS = "address"
    }
}
