"""Plaka yazımı, Türk plakası denetimi ve kayıtlı plakayla eşleştirme."""

import re
from collections.abc import Iterable

_TR = re.compile(r"(0[1-9]|[1-7][0-9]|8[01])([A-PR-VYZ]{1,3})([0-9]{2,5})")
# Harf sayısına göre izin verilen rakam sayıları.
_DIGITS = {1: (4, 5), 2: (3, 4), 3: (2, 3)}
# Kameranın karıştırabildiği rakam/harf çiftleri.
_LOOKALIKE = {
    frozenset(pair) for pair in ("0O", "0D", "1I", "2Z", "5S", "6G", "8B")
}


def normalize(text: str) -> str:
    """'34 abc-123' -> '34ABC123'."""
    text = text.replace("i", "I").replace("ı", "I").replace("İ", "I").upper()
    return re.sub(r"[^A-Z0-9]", "", text)


def is_turkish(plate: str) -> bool:
    match = _TR.fullmatch(plate)
    return bool(match) and len(match[3]) in _DIGITS[len(match[2])]


def display(plate: str) -> str:
    """'34ABC123' -> '34 ABC 123'; Türk plakası değilse olduğu gibi."""
    found = _TR.fullmatch(plate)
    return f"{found[1]} {found[2]} {found[3]}" if found and is_turkish(plate) else plate


def match(read: str, registered: Iterable[str]) -> str | None:
    """Okunan plakaya karşılık gelen kayıtlı plaka; yoksa None.

    Birebir eşleşme her zaman geçer. Rakam/harf karışıklığı (0/O, 8/B ...)
    yalnızca okunan metin geçerli bir Türk plakası DEĞİLSE düzeltilir; böylece
    gerçekten var olabilecek başka bir aracın plakası kayıtlıya benzetilmez.
    Rakamı rakamla, harfi harfle karıştırma asla düzeltilmez.
    """
    registered = set(registered)
    if read in registered:
        return read
    if is_turkish(read):
        return None
    found = [
        plate
        for plate in registered
        if len(plate) == len(read)
        and is_turkish(plate)
        and all(a == b or frozenset((a, b)) in _LOOKALIKE for a, b in zip(read, plate, strict=True))
    ]
    return found[0] if len(found) == 1 else None
