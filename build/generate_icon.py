"""
Generates the AI Kinz Editor application icon (.ico + .png).
Produces: build/icon.ico  (multi-size: 16,32,48,64,128,256 px)
          build/icon_256.png
Run: python build/generate_icon.py
"""

import os
from PIL import Image, ImageDraw, ImageFont

BRAND_RED  = "#e94560"
DARK_BG    = "#0d1117"
DARK_SURF  = "#161b22"
WHITE      = "#f0f6fc"
ACCENT_2   = "#1f6feb"

OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def draw_icon(size: int) -> Image.Image:
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    m  = max(1, size // 12)      # margin
    r  = max(2, size // 6)       # corner radius

    # ── background rounded rect ────────────────────────────────
    draw.rounded_rectangle([m, m, size - m, size - m],
                           radius=r, fill=DARK_BG)

    # ── film strip holes (top row) ────────────────────────────
    hole_h = max(2, size // 8)
    hole_w = max(2, size // 10)
    hole_r = max(1, hole_w // 3)
    hole_gap = (size - 2 * m) // 5
    for i in range(4):
        x0 = m + hole_gap * i + hole_gap // 4
        y0 = m + m // 2
        draw.rounded_rectangle(
            [x0, y0, x0 + hole_w, y0 + hole_h],
            radius=hole_r, fill=BRAND_RED,
        )

    # ── film strip holes (bottom row) ────────────────────────
    for i in range(4):
        x0 = m + hole_gap * i + hole_gap // 4
        y0 = size - m - m // 2 - hole_h
        draw.rounded_rectangle(
            [x0, y0, x0 + hole_w, y0 + hole_h],
            radius=hole_r, fill=BRAND_RED,
        )

    # ── centre panel ──────────────────────────────────────────
    pad    = m + hole_h + m // 2
    cx0, cy0 = m + m, pad
    cx1, cy1 = size - m - m, size - pad
    draw.rounded_rectangle([cx0, cy0, cx1, cy1],
                           radius=max(1, r // 2), fill=DARK_SURF)

    # ── "AK" monogram ─────────────────────────────────────────
    font_size = max(6, int((cy1 - cy0) * 0.55))
    font_loaded = False
    for font_name in ["arialbd.ttf", "arial.ttf", "segoeui.ttf"]:
        font_path = os.path.join(os.environ.get("WINDIR", "C:\\Windows"),
                                 "Fonts", font_name)
        if os.path.exists(font_path):
            try:
                font = ImageFont.truetype(font_path, font_size)
                font_loaded = True
                break
            except Exception:
                pass
    if not font_loaded:
        font = ImageFont.load_default()

    text = "AK"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = cx0 + ((cx1 - cx0) - tw) // 2 - bbox[0]
    ty = cy0 + ((cy1 - cy0) - th) // 2 - bbox[1]

    # Shadow
    if size >= 32:
        draw.text((tx + 1, ty + 1), text, font=font, fill="#00000088")
    draw.text((tx, ty), text, font=font, fill=WHITE)

    # ── accent dot (bottom-right) ─────────────────────────────
    if size >= 48:
        dot_r = max(3, size // 16)
        draw.ellipse(
            [cx1 - dot_r * 2 - m, cy1 - dot_r * 2 - m,
             cx1 - m, cy1 - m],
            fill=BRAND_RED,
        )

    return img


def main():
    sizes  = [256, 128, 64, 48, 32, 16]
    images = [draw_icon(s) for s in sizes]

    ico_path = os.path.join(OUT_DIR, "icon.ico")
    png_path = os.path.join(OUT_DIR, "icon_256.png")

    images[0].save(ico_path, format="ICO",
                   sizes=[(s, s) for s in sizes],
                   append_images=images[1:])
    images[0].save(png_path, format="PNG")

    print(f"Icon saved: {ico_path}")
    print(f"PNG  saved: {png_path}")


if __name__ == "__main__":
    main()
