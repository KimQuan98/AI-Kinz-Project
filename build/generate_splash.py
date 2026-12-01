"""
Generates the PyInstaller splash screen image.
Output: build/splash.png  (760 x 400 px)
Run: python build/generate_splash.py
"""

import os
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

BRAND_RED  = (233, 69, 96)
DARK_BG    = (13, 17, 23)
DARK_SURF  = (22, 27, 34)
BORDER     = (48, 54, 61)
WHITE      = (240, 246, 252)
GREY       = (139, 148, 158)


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for fname in [name, "arialbd.ttf", "arial.ttf", "segoeui.ttf"]:
        p = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", fname)
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def main():
    W, H = 760, 400
    img  = Image.new("RGB", (W, H), DARK_BG)
    draw = ImageDraw.Draw(img)

    # Background gradient strips
    for y in range(H):
        alpha = y / H
        c = tuple(int(DARK_BG[i] + (DARK_SURF[i] - DARK_BG[i]) * alpha) for i in range(3))
        draw.line([(0, y), (W, y)], fill=c)

    # Top accent line
    draw.rectangle([0, 0, W, 3], fill=BRAND_RED)

    # Film strip decoration (left side)
    strip_w = 14
    hole_h, hole_w = 22, 8
    hole_gap = 34
    for row in range(12):
        y0 = 20 + row * hole_gap
        draw.rounded_rectangle(
            [24, y0, 24 + hole_w, y0 + hole_h],
            radius=2, fill=(*BRAND_RED, 140),
        )
    draw.rectangle([0, 0, strip_w * 2, H], fill=(*DARK_SURF,))
    for row in range(12):
        y0 = 20 + row * hole_gap
        draw.rounded_rectangle(
            [6, y0, 6 + hole_w, y0 + hole_h],
            radius=2, fill=BRAND_RED,
        )

    # Film strip (right side)
    draw.rectangle([W - strip_w * 2, 0, W, H], fill=(*DARK_SURF,))
    for row in range(12):
        y0 = 20 + row * hole_gap
        draw.rounded_rectangle(
            [W - 14, y0, W - 14 + hole_w, y0 + hole_h],
            radius=2, fill=BRAND_RED,
        )

    # Main logo text  "AI KINZ"
    title_font = _font("arialbd.ttf", 72)
    title      = "AI KINZ"
    bbox       = draw.textbbox((0, 0), title, font=title_font)
    tx = (W - (bbox[2] - bbox[0])) // 2 - bbox[0]
    ty = H // 2 - (bbox[3] - bbox[1]) // 2 - 40 - bbox[1]
    # Shadow
    draw.text((tx + 2, ty + 2), title, font=title_font, fill=(0, 0, 0, 120))
    draw.text((tx, ty), title, font=title_font, fill=WHITE)

    # Subtitle
    sub_font = _font("segoeui.ttf", 22)
    subtitle  = "Video & Image Editor"
    bbox2     = draw.textbbox((0, 0), subtitle, font=sub_font)
    sx = (W - (bbox2[2] - bbox2[0])) // 2
    sy = ty + (bbox[3] - bbox[1]) + 12
    draw.text((sx, sy), subtitle, font=sub_font, fill=GREY)

    # Version tag
    ver_font = _font("arial.ttf", 14)
    draw.text((W // 2 - 30, sy + 38), "v1.0.0", font=ver_font, fill=BRAND_RED)

    # Loading bar outline (PyInstaller will overlay real progress here)
    bar_w, bar_h = 360, 6
    bar_x = (W - bar_w) // 2
    bar_y = H - 60
    draw.rounded_rectangle(
        [bar_x, bar_y, bar_x + bar_w, bar_y + bar_h],
        radius=3, fill=BORDER,
    )

    # Loading label (shown by PyInstaller)
    draw.text((bar_x, bar_y + 14), "Loading…",
              font=_font("arial.ttf", 13), fill=GREY)

    out = os.path.join(OUT_DIR, "splash.png")
    img.save(out, "PNG")
    print(f"Splash saved: {out}")


if __name__ == "__main__":
    main()
