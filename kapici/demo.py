"""Kamerasız deneme: uydurma plakalı çizim araçlar sırayla kapıya gelir."""

import tempfile
from datetime import date, timedelta
from pathlib import Path

from .config import Camera, Config
from .store import Store

# (plaka, kaç saniye görünür); None: kapı önü boş
CYCLE = [("34 ABC 123", 6), (None, 3), ("16 B 7788", 8), (None, 3), ("06 KLM 45", 6), (None, 4)]


def _rounded(cv2, image, corner, opposite, radius, color):
    (x1, y1), (x2, y2) = corner, opposite
    cv2.rectangle(image, (x1 + radius, y1), (x2 - radius, y2), color, -1)
    cv2.rectangle(image, (x1, y1 + radius), (x2, y2 - radius), color, -1)
    for x in (x1 + radius, x2 - radius):
        for y in (y1 + radius, y2 - radius):
            cv2.circle(image, (x, y), radius, color, -1, cv2.LINE_AA)


def draw(plate: str | None):
    """960x640 BGR kare."""
    import cv2
    import numpy as np

    image = np.full((640, 960, 3), (96, 92, 90), np.uint8)
    if plate is None:
        return image
    _rounded(cv2, image, (180, 120), (780, 520), 70, (52, 44, 40))
    _rounded(cv2, image, (260, 150), (700, 270), 30, (165, 150, 130))
    for x in (215, 665):
        _rounded(cv2, image, (x, 310), (x + 80, 355), 10, (30, 30, 150))
    sign = np.full((112, 520, 3), 255, np.uint8)
    cv2.rectangle(sign, (0, 0), (519, 111), (0, 0, 0), 5)
    cv2.rectangle(sign, (5, 5), (48, 106), (165, 60, 0), -1)
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(sign, "TR", (10, 95), font, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    scale = 2.4
    width = cv2.getTextSize(plate, font, scale, 7)[0][0]
    if width > 440:
        scale *= 440 / width
    (width, height), _ = cv2.getTextSize(plate, font, scale, 7)
    cv2.putText(sign, plate, (284 - width // 2, 56 + height // 2), font, scale, (0, 0, 0), 7,
                cv2.LINE_AA)
    image[390:455, 330:630] = cv2.resize(sign, (300, 65), interpolation=cv2.INTER_AREA)
    return image


def plate_at(seconds: float) -> str | None:
    position = seconds % sum(length for _, length in CYCLE)
    for plate, length in CYCLE:
        if position < length:
            return plate
        position -= length
    return None


def settings(port: int = 8450, folder: Path | None = None) -> Config:
    """Geçici bir veritabanıyla, gerçek röleye dokunmayan ayarlar."""
    folder = folder or Path(tempfile.mkdtemp(prefix="kapici-demo-"))
    store = Store(folder / "demo.db")
    store.add("34ABC123", "5", "Örnek Sakin")
    store.add("06KLM45", "2", "Örnek Misafir", (date.today() + timedelta(days=30)).isoformat())
    store.close()
    camera = Camera("giris", "demo", "giris", False, None, {"tur": "deneme"})
    return Config(database=folder / "demo.db", cameras=[camera], web_port=port,
                  web_password="demo")
