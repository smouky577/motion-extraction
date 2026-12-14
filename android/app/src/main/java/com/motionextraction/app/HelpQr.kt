package com.motionextraction.app

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel

const val HELP_BG = """MOTION EXTRACTION – как работи
Кадърът се обръща, прави се полупрозрачен и се слага върху по-стар кадър. Неподвижното става сиво, движението остава.

ИЗМЕСТВАНЕ (режим)
• Изместване – с колко кадъра назад се сравнява. Малко = бързо движение, много = бавно.
• Блур за детайл – вляво дребен детайл, вдясно само едрото движение, по-малко шум.
• Сияние – светъл ореол около движението.
• Цветове – разменя цветовете (червено, зелено, синьо).
• Канали – отделно изместване за червено, зелено и синьо: цветни ръбове.

ЕФЕКТИ (режим)
Сравнява с плавна памет вместо с един кадър.
• Капки, Трева, Пара, Луна – готови настройки.
• Черно, Сиво ±, Маска, Добавяне, Сияние, ± цвят, Замразен – вид на картината.
• Бяло / По канали – движението в бяло или в цвят.
• Заключи AE – камерата не мени яркостта (ползвай статив).
• Замрази сега – сравнява със спрян фон.
• Памет – колко секунди се помни фонът.
• Изглаждане – по-малко шум, но по-бавна реакция.
• Усилване – колко ярко е движението.
• Праг – по-слабото движение се скрива.
• Гама – вдига слабото движение.
• Блур – по-мек резултат.
• Оригинал – колко се вижда истинската картина.
• Ореол, Сила на ореола – размер и сила на сиянието.
• Обновяване – през колко секунди се обновява замразеният фон.
• Мащаб – по-малко = по-бързо, по-едро.
• Нулирай – връща всичко.

Запис – записва камерата (със звук) или демото. Експорт – обработва целия клип."""

const val HELP_EN = """MOTION EXTRACTION – how it works
Each frame is inverted, made half transparent and laid over an older frame. Still areas turn gray, motion stays.

DELAY (mode)
• Delay – how many frames back to compare. Few = fast motion, many = slow.
• Detail blur – left fine detail, right only big motion, less noise.
• Glow – bright halo around motion.
• Colors – swaps the colors (red, green, blue).
• Channels – separate delay for red, green and blue: colored edges.

EFFECTS (mode)
Compares with a smooth memory instead of one frame.
• Drops, Grass, Vapor, Moon – ready presets.
• Black, Signed gray, Mask, Add, Glow, ± color, Frozen – picture style.
• White / Per channel – motion in white or in color.
• Lock AE – the camera keeps its brightness (use a tripod).
• Freeze now – compares with a frozen background.
• Memory – how many seconds the background is remembered.
• Smoothing – less noise, slower response.
• Gain – how bright the motion is.
• Threshold – weaker motion is hidden.
• Gamma – lifts weak motion.
• Blur – softer result.
• Original – how much of the real picture shows.
• Halo, Halo strength – size and strength of the glow.
• Refresh – how often the frozen background updates.
• Scale – lower = faster, coarser.
• Reset – back to defaults.

Record – records the camera (with sound) or the demo. Export – processes the whole clip."""

/** QR code with the help text: black on white, [quiet] modules of margin, [cell] px per module. */
fun helpQrBitmap(text: String, cell: Int, quiet: Int = 4): Bitmap {
    val hints = mapOf(
        EncodeHintType.CHARACTER_SET to "UTF-8",
        EncodeHintType.ERROR_CORRECTION to ErrorCorrectionLevel.L,
        EncodeHintType.MARGIN to 0,
    )
    val matrix = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, 0, 0, hints)
    val modules = matrix.width
    val side = (modules + quiet * 2) * cell
    val pixels = IntArray(side * side) { Color.WHITE }
    for (y in 0 until modules) {
        for (x in 0 until modules) {
            if (!matrix.get(x, y)) continue
            val top = (y + quiet) * cell
            val left = (x + quiet) * cell
            for (dy in 0 until cell) {
                val row = (top + dy) * side + left
                for (dx in 0 until cell) pixels[row + dx] = Color.BLACK
            }
        }
    }
    return Bitmap.createBitmap(pixels, side, side, Bitmap.Config.ARGB_8888)
}

/** Saves the QR as a PNG in Pictures/Motion Extraction. Returns true on success. */
fun saveHelpQr(context: Context, english: Boolean): Boolean {
    val bitmap = helpQrBitmap(if (english) HELP_EN else HELP_BG, 8)
    val values = ContentValues().apply {
        put(MediaStore.Images.Media.DISPLAY_NAME, "motion-extraction-help-${if (english) "en" else "bg"}.png")
        put(MediaStore.Images.Media.MIME_TYPE, "image/png")
        if (Build.VERSION.SDK_INT >= 29) {
            put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Motion Extraction")
            put(MediaStore.Images.Media.IS_PENDING, 1)
        } else {
            put(MediaStore.Images.Media.DATA, legacyPath(Environment.DIRECTORY_PICTURES, "png"))
        }
    }
    val resolver = context.contentResolver
    val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: return false
    return try {
        resolver.openOutputStream(uri)?.use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
            ?: error("no stream")
        if (Build.VERSION.SDK_INT >= 29) {
            resolver.update(uri, ContentValues().apply { put(MediaStore.Images.Media.IS_PENDING, 0) }, null, null)
        }
        true
    } catch (_: Exception) {
        resolver.delete(uri, null, null)
        false
    }
}
