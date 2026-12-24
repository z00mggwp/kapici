"""İsteğe bağlı bildirim: bir sorun olunca verilen adrese kısa bir metin gönderir.

ntfy (https://ntfy.sh) ya da düz metin POST kabul eden herhangi bir adres olabilir.
"""

import logging
import queue
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("kapici")

KINDS = ("kamera", "role", "kayitsiz")
_QUIET = 600  # aynı konu için en erken kaç saniye sonra tekrar


class Notifier:
    def __init__(self, url: str = "", kinds: tuple[str, ...] = ("kamera", "role")):
        unknown = set(kinds) - set(KINDS)
        if unknown:
            raise ValueError(f"Bilinmeyen bildirim türü: {', '.join(sorted(unknown))}")
        if url and not url.startswith(("http://", "https://")):
            raise ValueError("[bildirim] adres http:// ya da https:// ile başlamalı.")
        self.url, self.kinds = url, set(kinds)
        self._last: dict[tuple[str, str], float] = {}
        self._queue: queue.Queue[str] = queue.Queue(maxsize=50)
        self._lock = threading.Lock()
        if url:
            threading.Thread(target=self._work, daemon=True).start()

    def send(self, kind: str, key: str, message: str, now: float | None = None) -> bool:
        """Kapı döngüsünü bekletmeden sıraya koyar; gönderilmeyecekse False."""
        if not self.url or kind not in self.kinds:
            return False
        now = time.monotonic() if now is None else now
        with self._lock:
            last = self._last.get((kind, key))
            if last is not None and now - last < _QUIET:
                return False
            self._last[(kind, key)] = now
        try:
            self._queue.put_nowait(message)
        except queue.Full:
            return False
        return True

    def forget(self, kind: str, key: str) -> None:
        """Sorun geçti: bir daha olursa beklemeden haber ver."""
        with self._lock:
            self._last.pop((kind, key), None)

    def flush(self, wait: float = 5) -> None:
        deadline = time.monotonic() + wait
        while self._queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)

    def _work(self) -> None:
        while True:
            message = self._queue.get()
            try:
                request = urllib.request.Request(
                    self.url, message.encode(),
                    {"Content-Type": "text/plain; charset=utf-8", "User-Agent": "kapici"})
                urllib.request.urlopen(request, timeout=8).close()
            except (OSError, ValueError) as error:
                # Adres gizli konu adı içerebilir; günlüğe yazılmaz.
                log.warning("Bildirim gönderilemedi: %s", type(error).__name__)
            finally:
                self._queue.task_done()


class CameraWatch:
    """Bir kamera `after` saniye görüntü vermezse haber verir, geri gelince de."""

    def __init__(self, notifier: Notifier, cameras: list[str], after: float = 60,
                 now: float = 0.0):
        self.notifier, self.after = notifier, after
        self._seen = dict.fromkeys(cameras, now)
        self._down: set[str] = set()

    def check(self, online, now: float) -> None:
        for name in self._seen:
            if online(name):
                self._seen[name] = now
                if name in self._down:
                    self._down.discard(name)
                    self.notifier.forget("kamera", name)
                    self.notifier.send("kamera", name + "+", f"Kapıcı: {name} kamerası geri geldi.",
                                       now)
                    self.notifier.forget("kamera", name + "+")
            elif name not in self._down and now - self._seen[name] >= self.after:
                self._down.add(name)
                log.error("%s kamerasından görüntü gelmiyor", name)
                self.notifier.send("kamera", name,
                                   f"Kapıcı: {name} kamerasından görüntü gelmiyor.", now)
