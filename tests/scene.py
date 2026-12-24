"""Uydurma plakalarla sentetik test görüntüsü üretir (gerçek araç fotoğrafı yok)."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def scene(text: str) -> np.ndarray:
    """Araç arkasını andıran gri bir sahnede TR plakası; BGR döndürür."""
    font_path = next((f for f in FONTS if Path(f).exists()), None)
    if font_path is None:
        raise FileNotFoundError("DejaVu ya da Arial yazı tipi yok")
    plate = Image.new("RGB", (520, 112), "white")
    draw = ImageDraw.Draw(plate)
    draw.rectangle((0, 0, 519, 111), outline="black", width=5)
    draw.rectangle((5, 5, 48, 106), fill=(0, 60, 165))
    draw.text((27, 84), "TR", font=ImageFont.truetype(font_path, 26), fill="white", anchor="mm")
    size = 80
    while ImageFont.truetype(font_path, size).getlength(text) > 440:
        size -= 2
    draw.text((284, 58), text, font=ImageFont.truetype(font_path, size), fill="black",
              anchor="mm")
    image = Image.new("RGB", (960, 640), (90, 92, 96))
    body = ImageDraw.Draw(image)
    body.rounded_rectangle((180, 120, 780, 520), radius=70, fill=(40, 44, 52))
    body.rounded_rectangle((260, 150, 700, 270), radius=30, fill=(130, 150, 165))
    for x in (215, 665):
        body.rounded_rectangle((x, 310, x + 80, 355), radius=10, fill=(150, 30, 30))
    image.paste(plate.resize((300, 65)), (330, 390))
    return np.asarray(image)[:, :, ::-1].copy()
