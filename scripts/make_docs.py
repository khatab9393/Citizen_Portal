"""Draws fake document images from the database, for testing the scan feature."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw, ImageFont

from app.db import q

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo_docs")
FONTS = [os.environ.get("FONT_PATH", ""), "arial.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/tahoma.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf"]
COLORS = {"national_id": "#1d4ed8", "passport": "#1c2f5a", "birth_certificate": "#6b4f1d", "driver_license": "#7a2e2e"}
TITLES = {"national_id": "NATIONAL ID CARD", "passport": "PASSPORT",
          "birth_certificate": "BIRTH CERTIFICATE", "driver_license": "DRIVER LICENSE"}
_cache = {}


def font(size):
    if size in _cache:
        return _cache[size]
    for p in FONTS:
        if p:
            try:
                _cache[size] = ImageFont.truetype(p, size)
                return _cache[size]
            except OSError:
                continue
    _cache[size] = ImageFont.load_default(size)  # Pillow 10.1+ built-in font
    return _cache[size]


def draw_doc(c, d):
    W, H = 1000, 620
    img = Image.new("RGB", (W, H), "#f4f4f1")
    g = ImageDraw.Draw(img)
    g.rectangle([0, 0, W, 110], fill=COLORS[d["type"]])
    g.text((40, 30), TITLES[d["type"]], font=font(46), fill="white")
    g.rectangle([0, 110, W, 150], fill="#b3261e")
    g.text((40, 116), "SAMPLE - NOT A REAL DOCUMENT", font=font(26), fill="white")
    g.rectangle([40, 190, 260, 440], outline="#888", width=3)
    g.text((110, 300), "PHOTO", font=font(30), fill="#888")
    x, y, f = 300, 190, font(34)
    for label, val in [("Name", c["name"]), ("Date of birth", c["birth_date"]), ("Number", d["number"]),
                       ("Issue date", d["issue_date"] or "-"), ("Expiry date", d["expiry_date"] or "-")]:
        g.text((x, y), f"{label}: {val}", font=f, fill="#111")
        y += 52
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    n = 0
    for c in q("SELECT * FROM citizens"):
        for d in q("SELECT * FROM documents WHERE citizen_id=?", (c["id"],)):
            draw_doc(c, d).save(os.path.join(OUT, f"{c['national_no']}_{d['type']}.png"))
            n += 1
    print(f"Created {n} images in {OUT}")


if __name__ == "__main__":
    main()
