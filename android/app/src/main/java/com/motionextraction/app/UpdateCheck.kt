package com.motionextraction.app

import android.content.Context
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject

data class NewVersion(val name: String, val url: String)

private const val LATEST_RELEASE = "https://api.github.com/repos/smouky577/motion-extraction/releases/latest"

/** Asks GitHub for the latest release. Returns it only if it is newer than the installed app. Blocking: call off the main thread. */
fun findNewVersion(context: Context): NewVersion? = try {
    val installed = context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty()
    val connection = (URL(LATEST_RELEASE).openConnection() as HttpURLConnection).apply {
        connectTimeout = 5000
        readTimeout = 5000
        setRequestProperty("Accept", "application/vnd.github+json")
        setRequestProperty("User-Agent", "MotionExtraction-Android")
    }
    try {
        if (connection.responseCode != 200) {
            null
        } else {
            val json = JSONObject(connection.inputStream.bufferedReader().use { it.readText() })
            val latest = json.optString("tag_name").removePrefix("v").trim()
            val page = json.optString("html_url")
            if (latest.isNotEmpty() && page.startsWith("https://github.com/") && isNewer(latest, installed)) {
                NewVersion(latest, page)
            } else {
                null
            }
        }
    } finally {
        connection.disconnect()
    }
} catch (_: Exception) {
    null
}

/** Compares dotted versions number by number: 1.4 > 1.3, and also 1.26 > 1.3 (releases up to 1.26 used the old numbering). */
fun isNewer(candidate: String, current: String): Boolean {
    val a = candidate.split('.').map { it.toIntOrNull() ?: 0 }
    val b = current.split('.').map { it.toIntOrNull() ?: 0 }
    for (i in 0 until maxOf(a.size, b.size)) {
        val x = a.getOrElse(i) { 0 }
        val y = b.getOrElse(i) { 0 }
        if (x != y) return x > y
    }
    return false
}
