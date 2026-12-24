"""Kare kare gelen okumalardan "kapıyı aç / açma" kararı üretir."""

import logging
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from .gate import GateError
from .plates import match, normalize
from .store import Store

log = logging.getLogger("kapici")


@dataclass(frozen=True)
class Read:
    text: str
    confidence: float
    box: tuple[int, int, int, int] | None = None  # sol, üst, sağ, alt
    weakest: float = 1.0  # en emin olunmayan harfin güveni


@dataclass(frozen=True)
class Rules:
    min_reads: int = 3  # aynı plaka kaç karede okunmalı
    window: float = 3.0  # bu kadar saniye içinde
    min_confidence: float = 0.6
    cooldown: float = 30.0  # araç görüntüden çıktıktan sonra tekrar açmadan önce
    min_char: float = 0.8  # tek bir harf bile bundan şüpheliyse o okuma sayılmaz

    def trusts(self, read: "Read") -> bool:
        return read.confidence >= self.min_confidence and read.weakest >= self.min_char


class Engine:
    """Tek bir kameranın karar mantığı."""

    def __init__(self, store: Store, open_gate: Callable[[], None], camera: str,
                 direction: str, open_for_all: bool = False, rules: Rules = Rules(),
                 on_decision: Callable[[str, str], None] | None = None):
        self.store = store
        self.open_gate = open_gate
        self.camera = camera
        self.direction = direction
        self.open_for_all = open_for_all
        self.rules = rules
        self.on_decision = on_decision
        self._seen: defaultdict[str, deque[float]] = defaultdict(deque)
        self._quiet: dict[str, tuple[float, str]] = {}  # plaka -> (bitiş, son karar)

    def feed(self, reads: list[Read], now: float, photo: Callable[[], str] | None = None,
             clock: datetime | None = None) -> list[tuple[str, str]]:
        """Bir karedeki okumaları işler; verilen (plaka, karar) listesini döndürür."""
        residents = self.store.residents()
        clock = clock or datetime.now()
        plates = set()
        for read in reads:
            text = normalize(read.text)
            if self.rules.trusts(read) and 5 <= len(text) <= 10:
                plates.add(match(text, residents) or text)

        for plate in [p for p, (until, _) in self._quiet.items() if now >= until]:
            del self._quiet[plate]
        for plate, times in list(self._seen.items()):
            while times and now - times[0] > self.rules.window:
                times.popleft()
            if not times:
                del self._seen[plate]

        decisions = []
        for plate in sorted(plates):
            if plate in self._quiet:
                until, last = self._quiet[plate]
                rejected = last in ("kayitsiz", "suresi_dolmus", "saat_disi")
                if rejected and self._allowed(residents.get(plate), clock):
                    del self._quiet[plate]  # beklerken kaydedildi: hemen değerlendir
                else:
                    # Görüntüde durdukça sessizlik uzar; park etmiş araç kapıyı açtırıp
                    # durmaz. Röle hatasında uzamaz, yoksa hiç yeniden denenmez.
                    if last != "role_hatasi":
                        self._quiet[plate] = (now + self.rules.cooldown, last)
                    continue
            times = self._seen[plate]
            times.append(now)
            if len(times) < self.rules.min_reads:
                continue
            del self._seen[plate]
            decisions.append((plate, self._decide(plate, residents, now, photo, clock)))
        return decisions

    def _allowed(self, resident, clock) -> bool:
        return resident is not None and not resident.refusal(clock)

    def _decide(self, plate, residents, now, photo, clock) -> str:
        resident = residents.get(plate)
        quiet = self.rules.cooldown
        if self.open_for_all or self._allowed(resident, clock):
            try:
                self.open_gate()
                decision = "acildi"
            except GateError as error:
                log.error("%s", error)
                decision, quiet = "role_hatasi", 5.0  # kısa süre sonra yeniden dene
        else:
            decision = resident.refusal(clock) if resident else "kayitsiz"
        self._quiet[plate] = (now + quiet, decision)
        path = ""
        if photo:
            try:
                path = photo()
            except OSError as error:
                log.error("Fotoğraf kaydedilemedi: %s", error)
        self.store.log(plate, self.camera, self.direction, decision,
                       resident.flat if resident else "", path,
                       name=resident.name if resident else "")
        log.info("%s %s: %s -> %s", self.camera, self.direction, plate, decision)
        if self.on_decision:
            self.on_decision(plate, decision)
        return decision
