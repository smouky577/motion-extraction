"""Help text as a QR code for the Windows app (same idea as HelpQr.kt on the phone)."""

from __future__ import annotations

import os
from functools import lru_cache

from PIL import Image

HELP_BG = """MOTION EXTRACTION – как работи (Windows)
Кадърът се обръща, прави се полупрозрачен и се слага върху по-стар кадър. Неподвижното става сиво, движението остава.

ДОЛУ
• Отвори клип – избира видео. Пусни/Пауза – пуска и спира клипа (или Интервал).
• Камера – картина на живо. Демо – пробна картина. Второ натискане спира.
• Експорт – обработва целия клип (със звука от оригинала).
• Запис – записва камерата или демото (без звук).

ИЗМЕСТВАНЕ (режим)
• Изместване – с колко кадъра назад се сравнява. Малко = бързо движение, много = бавно. Стрелки ← → го местят.
• Блур за детайл – вляво дребен детайл, вдясно само едрото движение. Колелцето на мишката върху картината също го мени.
• Сияние – светъл ореол около движението.
• Цветове – разменя цветовете (червено, зелено, синьо).
• Канално време – отделно изместване за червено, зелено и синьо: цветни ръбове. Нулирай ги връща.

ЕФЕКТИ (режим)
Сравнява с плавна памет вместо с един кадър. Второ натискане го изключва.
• Капки, Трева, Пара, Луна – готови настройки.
• Менюто с вида: Черно, Сиво ±, Маска, Добавяне, Сияние, ± цвят, Замразен.
• Бяло / По канали – движението в бяло или в цвят.
• Заключи AE – камерата не мени яркостта (ползвай статив).
• Замрази сега – сравнява със спрян фон.
• Памет, Изглаждане, Усилване, Праг, Гама, Блур, Оригинал, Ореол, Сила на ореола, Обновяване, Мащаб – фини настройки.
• Нулирай – връща всичко.

Знаменцето горе сменя езика."""

HELP_EN = """MOTION EXTRACTION – how it works (Windows)
Each frame is inverted, made half transparent and laid over an older frame. Still areas turn gray, motion stays.

BOTTOM
• Open clip – picks a video. Play/Pause – plays and stops the clip (or Space).
• Camera – live picture. Demo – test picture. Press again to stop.
• Export – processes the whole clip (with the original sound).
• Record – records the camera or the demo (no sound).

DELAY (mode)
• Delay – how many frames back to compare. Few = fast motion, many = slow. Arrow keys ← → move it.
• Detail blur – left fine detail, right only big motion. The mouse wheel over the picture changes it too.
• Glow – bright halo around motion.
• Colors – swaps the colors (red, green, blue).
• Channel time – separate delay for red, green and blue: colored edges. Reset clears them.

EFFECTS (mode)
Compares with a smooth memory instead of one frame. Press again to turn it off.
• Drops, Grass, Vapor, Moon – ready presets.
• The style menu: Black, Signed gray, Mask, Add, Glow, ± color, Frozen.
• White / Per channel – motion in white or in color.
• Lock AE – the camera keeps its brightness (use a tripod).
• Freeze now – compares with a frozen background.
• Memory, Smoothing, Gain, Threshold, Gamma, Blur, Original, Halo, Halo strength, Refresh, Scale – fine tuning.
• Reset – back to defaults.

The flag at the top switches the language."""


def help_text(english: bool) -> str:
    return HELP_EN if english else HELP_BG


@lru_cache(maxsize=8)
def help_qr_image(english: bool, cell: int, quiet: int = 4) -> Image.Image:
    """QR with the help text: black on white, [quiet] modules of margin, [cell] px per module."""
    import segno

    code = segno.make_qr(help_text(english), error="l", boost_error=False, encoding="utf-8")
    matrix = code.matrix
    modules = len(matrix)
    side = (modules + quiet * 2) * cell
    image = Image.new("L", (modules + quiet * 2, modules + quiet * 2), 255)
    pixels = image.load()
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                pixels[x + quiet, y + quiet] = 0
    return image.resize((side, side), Image.NEAREST).convert("RGB")


def pictures_dir() -> str:
    pictures = os.path.join(os.path.expanduser("~"), "Pictures")
    if not os.path.isdir(pictures):
        pictures = os.path.expanduser("~")
    return os.path.join(pictures, "Motion Extraction")


def save_help_qr(english: bool) -> str:
    """Saves the QR as a PNG in Pictures/Motion Extraction. Returns the path."""
    folder = pictures_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"motion-extraction-help-{'en' if english else 'bg'}.png")
    help_qr_image(english, 8).save(path)
    return path
