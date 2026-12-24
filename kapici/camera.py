"""Kameradan (IP/RTSP, USB ya da video dosyası) kare alma."""

import logging
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

log = logging.getLogger("kapici")


def _source(value) -> int | str:
    text = str(value)
    return int(text) if text.isdigit() else text


def _prepare(source) -> None:
    """IP kamerayı TCP'den oku (UDP'de kareler bozulur) ve yanıt vermeyeni 10 sn'de bırak."""
    if isinstance(source, str) and source.lower().startswith(("rtsp://", "rtsps://")):
        # Kullanıcı kendi seçeneklerini verdiyse dokunma. Süre mikrosaniye cinsinden.
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS",
                              "rtsp_transport;tcp|timeout;10000000")


def _open(source):
    """IP kamerayı yalnızca FFmpeg ile açar. OpenCV yoksa başka yöntemleri de dener ve
    başaramayınca adresi parolasıyla birlikte ekrana yazar."""
    import cv2

    if isinstance(source, str) and "://" in source:
        return cv2.VideoCapture(source, cv2.CAP_FFMPEG)
    return cv2.VideoCapture(source)


def frames(source, fps: float, stop: threading.Event) -> Iterator[tuple[float, object]]:
    """(zaman, BGR kare) üretir. Canlı kaynakta hep en yeni kareyi verir."""
    import cv2

    if str(source) == "demo":
        from .demo import draw, plate_at

        began = time.monotonic()
        while not stop.is_set():
            now = time.monotonic()
            yield now, draw(plate_at(now - began))
            stop.wait(1 / fps)
        return

    source = _source(source)
    if isinstance(source, str) and Path(source).is_file():
        capture = cv2.VideoCapture(source)
        rate = capture.get(cv2.CAP_PROP_FPS) or 25
        step = max(1, round(rate / fps))
        index = 0
        while not stop.is_set():
            ok, frame = capture.read()
            if not ok:
                break
            if index % step == 0:
                yield index / rate, frame
            index += 1
        capture.release()
        return

    _prepare(source)
    latest: list = [None]
    lock = threading.Lock()
    done = threading.Event()

    def finished() -> bool:
        return stop.is_set() or done.is_set()

    def grab() -> None:
        # RTSP kareleri biriktirir; ayrı iş parçacığı tamponu sürekli boşaltır.
        capture = _open(source)
        while not finished():
            ok, frame = capture.read()
            if ok:
                with lock:
                    latest[0] = frame
                continue
            log.warning("Kamera görüntüsü kesildi, yeniden bağlanılıyor")
            capture.release()
            if done.wait(3) or stop.is_set():
                break
            capture = _open(source)
        capture.release()

    reader = threading.Thread(target=grab, daemon=True)
    reader.start()
    try:
        while not stop.is_set():
            started = time.monotonic()
            with lock:
                frame, latest[0] = latest[0], None
            if frame is not None:
                yield started, frame
            stop.wait(max(0.01, 1 / fps - (time.monotonic() - started)))
    finally:
        # Program, okuyucu OpenCV'nin içindeyken kapanırsa "Aborted" ile çöküyor; bekle.
        done.set()
        reader.join(timeout=15)
