"""Panelin canlı izlemesi için her kameranın son karesi."""

import threading
import time
from dataclasses import dataclass

from .engine import Rules
from .plates import match, normalize

_STALE = 5.0  # bu kadar saniye kare gelmezse kamera "görüntü yok" sayılır
_WIDTH = 960


@dataclass(frozen=True)
class Sighting:
    plate: str
    confidence: float
    box: tuple[int, int, int, int] | None


class Live:
    def __init__(self, store, cameras: dict[str, str], rules: Rules | None = None):
        """`cameras`: kamera adı -> yön."""
        self.cameras = dict(cameras)
        self._store = store
        self._rules = rules or Rules()
        self._lock = threading.Lock()
        self._latest: dict[str, tuple] = {}

    def update(self, camera: str, frame, reads) -> None:
        with self._lock:
            self._latest[camera] = (time.monotonic(), frame, list(reads))

    def _get(self, camera: str):
        with self._lock:
            item = self._latest.get(camera)
        if item is None or time.monotonic() - item[0] > _STALE:
            return None
        return item

    def online(self, camera: str) -> bool:
        return self._get(camera) is not None

    def sightings(self, camera: str) -> list[Sighting]:
        """Şu an görüntüde olan plakalar."""
        item = self._get(camera)
        if item is None:
            return []
        residents = self._store.residents()
        found = []
        for read in item[2]:
            text = normalize(read.text)
            if self._rules.trusts(read) and 5 <= len(text) <= 10:
                plate = match(text, residents) or text
                found.append(Sighting(plate, read.confidence, read.box))
        return found

    def jpeg(self, camera: str) -> bytes | None:
        """Son kare; kayıtlı plakalar yeşil, diğerleri kırmızı çerçeveli."""
        item = self._get(camera)
        if item is None:
            return None
        import cv2

        frame = item[1].copy()
        residents = self._store.residents()
        for sighting in self.sightings(camera):
            if sighting.box is None:
                continue
            x1, y1, x2, y2 = sighting.box
            color = (60, 160, 30) if sighting.plate in residents else (40, 40, 210)
            thick = max(2, frame.shape[1] // 320)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, thick)
            cv2.putText(frame, sighting.plate, (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX,
                        max(0.6, frame.shape[1] / 1200), color, thick, cv2.LINE_AA)
        height, width = frame.shape[:2]
        if width > _WIDTH:
            frame = cv2.resize(frame, (_WIDTH, round(height * _WIDTH / width)))
        ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
        return data.tobytes() if ok else None
