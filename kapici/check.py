"""Kurulum denetimi: kameralar görüntü veriyor mu, plaka okunuyor mu, röle ulaşılır mı."""

import re
import threading
from pathlib import Path

from .camera import frames
from .config import Config
from .gate import Gate
from .plates import display


def grab(source, wait: float):
    """Kaynaktan tek kare; `wait` saniyede gelmezse None."""
    stop = threading.Event()
    timer = threading.Timer(wait, stop.set)
    timer.start()
    stream = frames(source, 5, stop)
    try:
        return next((frame for _, frame in stream), None)
    finally:
        stop.set()
        timer.cancel()
        stream.close()


def check(settings: Config, recognizer, folder: Path, say=print, wait: float = 10) -> bool:
    """Her kameradan bir kare alır ve `folder` içine kaydeder; sorun yoksa True."""
    import cv2

    good = bool(settings.cameras)
    if not good:
        say("HATA  Ayar dosyasında hiç [[kamera]] yok.")
    for camera in settings.cameras:
        frame = grab(camera.source, wait)
        if frame is None:
            good = False
            say(f"HATA  {camera.name}: görüntü alınamadı "
                "(kamera adresini ve parolayı kontrol edin)")
        else:
            height, width = frame.shape[:2]
            say(f"TAMAM {camera.name}: görüntü {width}x{height}")
            if camera.crop:
                left, top, right, bottom = camera.crop
                frame = frame[int(top * height):int(bottom * height),
                              int(left * width):int(right * width)]
            path = folder / f"kontrol-{re.sub(r'[^A-Za-z0-9_-]', '_', camera.name)}.jpg"
            path.write_bytes(cv2.imencode(".jpg", frame)[1].tobytes())
            say(f"      Kameranın gördüğü: {path}")
            for read in recognizer(frame):
                size = read.box[2] - read.box[0] if read.box else 0
                note = " (küçük: kamerayı yaklaştırın)" if 0 < size < 120 else ""
                say(f"      Okunan: {display(read.text)}  güven %{read.confidence * 100:.0f}"
                    f"  genişlik {size} piksel{note}")
        ok, detail = Gate(camera.gate).check()
        good = good and ok
        say(f"{'TAMAM' if ok else 'HATA '} {camera.name} kapısı: {detail}")
    return good
