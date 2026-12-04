"""One icon for both apps: the Windows exe and the Android launcher.

    C:\\Python314\\python.exe make_icon.py      # writes the Android mipmaps
build_exe.py calls write_ico() for the exe.
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ANDROID_RES = os.path.join(HERE, "android", "app", "src", "main", "res")
ANDROID_SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def draw_icon(size: int = 256) -> Image.Image:
    big = 1024
    k = big / 256
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * k, 8 * k, big - 8 * k, big - 8 * k), radius=48 * k, fill="#10120f")
    d.ellipse((50 * k, 70 * k, 170 * k, 190 * k), outline="#808080", width=round(14 * k))
    d.ellipse((90 * k, 66 * k, 210 * k, 186 * k), outline="#d6f25c", width=round(14 * k))
    return img.resize((size, size), Image.LANCZOS)


def write_ico(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    draw_icon(256).save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def write_android() -> None:
    for density, size in ANDROID_SIZES.items():
        folder = os.path.join(ANDROID_RES, f"mipmap-{density}")
        os.makedirs(folder, exist_ok=True)
        draw_icon(size).save(os.path.join(folder, "ic_launcher.png"))


if __name__ == "__main__":
    write_android()
    print("android icons written")
