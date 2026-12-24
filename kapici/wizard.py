"""`kapici kamera`: ayar dosyasını elle düzenlemeden kamerayı bağlar."""

import getpass
import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import quote

from .check import grab

# Marka: (menüdeki ad, RTSP yolu)
BRANDS = {
    "2": ("IP kamera, Hikvision", "/Streaming/Channels/101"),
    "3": ("IP kamera, Dahua", "/cam/realmonitor?channel=1&subtype=0"),
    "4": ("IP kamera, TP-Link Tapo", "/stream1"),
}

NEW_FILE = """[kapi.bariyer]
tur = "deneme"

[[kamera]]
ad = "giris"
kaynak = "0"
yon = "giris"
kapi = "bariyer"
"""


def rtsp_url(host: str, user: str, password: str, path: str) -> str:
    """Paroladaki @ # : / gibi işaretleri adresi bozmayacak biçimde yazar."""
    host = re.sub(r"^[a-z]+://", "", host.strip(), flags=re.IGNORECASE).rstrip("/")
    if not host or any(c in host for c in " /@"):
        raise ValueError("IP adresi 192.168.1.64 gibi yazılmalı.")
    if ":" not in host:
        host += ":554"
    login = f"{quote(user, safe='')}:{quote(password, safe='')}@" if user else ""
    return f"rtsp://{login}{host}{path}"


def set_source(text: str, source: str) -> str:
    """İlk [[kamera]] bölümünün `kaynak` satırını değiştirir; gerisine dokunmaz."""
    lines = text.splitlines(keepends=True)
    inside = False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            if inside:
                break
            inside = stripped.startswith("[[kamera]]")
        elif inside and re.match(r"kaynak\s*=", stripped):
            ending = line[len(line.rstrip("\r\n")):]
            lines[index] = f"kaynak = {json.dumps(source)}{ending}"
            return "".join(lines)
    raise ValueError("Ayar dosyasında [[kamera]] altında 'kaynak' satırı bulunamadı.")


def _save(path: Path, source: str) -> None:
    if path.exists():
        text = path.read_bytes().decode("utf-8-sig")
    else:
        text = NEW_FILE
    temporary = path.with_name(path.name + ".yeni")
    temporary.write_bytes(set_source(text, source).encode("utf-8"))
    temporary.replace(path)


def _picture(path: Path, frame, say) -> None:
    import cv2

    ok, data = cv2.imencode(".jpg", frame)
    if not ok:
        return
    path.write_bytes(data.tobytes())
    say(f"Kameranın gördüğü kare: {path}")
    if hasattr(os, "startfile") and not os.environ.get("CI"):
        try:
            os.startfile(path)  # Windows'ta resmi açar
        except OSError:
            pass


def _find(sources, say, capture):
    for source in sources:
        frame = capture(source)
        if frame is not None:
            return source, frame
    say("Görüntü alınamadı.")
    return None, None


def setup(path: Path, say=print, ask=input, secret=getpass.getpass, capture=None) -> bool:
    """Sorular sorar, görüntüyü dener, `path` dosyasını yazar. Kaydedildiyse True."""
    log = logging.getLogger("kapici")
    capture = capture or (lambda source: grab(source, 8))
    say("Kameranız hangisi?")
    say("  1) USB kamera (bilgisayara kabloyla takılı)")
    for key, (name, _) in BRANDS.items():
        say(f"  {key}) {name}")
    say("  5) Başka IP kamera (RTSP adresini biliyorum)")
    say("  0) Vazgeç")
    choice = ask("Numara: ").strip()
    if choice == "1":
        sources = ["0", "1", "2"]
    elif choice in BRANDS:
        say("IP adresi kameranın uygulamasında ya da modemin cihaz listesinde yazar.")
        host = ask("IP adresi: ")
        user = ask("Kamera kullanıcı adı: ").strip()
        password = secret("Kamera parolası (yazarken görünmez): ")
        sources = [rtsp_url(host, user, password, BRANDS[choice][1])]
    elif choice == "5":
        address = ask("RTSP adresi (rtsp://...): ").strip()
        if not address.lower().startswith(("rtsp://", "rtsps://")):
            raise ValueError("Adres rtsp:// ile başlamalı.")
        sources = [address]
    else:
        say("Değişiklik yapılmadı.")
        return False

    say("Görüntü deneniyor, biraz bekleyin...")
    # Olmayan USB numaraları için OpenCV'nin İngilizce uyarıları kullanıcıyı şaşırtmasın.
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
    level = log.level
    log.setLevel(logging.ERROR)  # deneme sırasında "yeniden bağlanılıyor" uyarıları gereksiz
    try:
        source, frame = _find(sources, say, capture)
    finally:
        log.setLevel(level)
    if frame is not None:
        _save(path, source)
        say(f"TAMAM kamera çalışıyor ({frame.shape[1]}x{frame.shape[0]}), {path.name} yazıldı.")
        _picture(path.resolve().parent / "kontrol-kamera.jpg", frame, say)
        say("Sıradaki adım: baslat.bat (ya da `kapici calistir`).")
        return True
    say("Kamera açık mı, parola doğru mu, bilgisayarla aynı ağda mı bakın.")
    if choice != "1" and ask("Yine de kaydedilsin mi? (e/h): ").strip().lower() == "e":
        _save(path, sources[0])
        say(f"{path.name} yazıldı. `kapici kontrol` ile tekrar deneyebilirsiniz.")
        return True
    say("Değişiklik yapılmadı.")
    return False
