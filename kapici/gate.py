"""Kapı/bariyer rölesi sürücüleri. Hepsi motora kısa bir "butona basıldı" darbesi verir."""

import hashlib
import logging
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("kapici")


class GateError(RuntimeError):
    pass


def _digest_header(challenge: str, url: str, password: str) -> str:
    """Shelly Gen2 parola koruması (HTTP digest, SHA-256, kullanıcı 'admin')."""
    fields = urllib.request.parse_keqv_list(
        urllib.request.parse_http_list(challenge.removeprefix("Digest ").strip())
    )

    def sha(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    parts = urllib.parse.urlsplit(url)
    uri = parts.path + (f"?{parts.query}" if parts.query else "")
    cnonce, nc = secrets.token_hex(8), "00000001"
    ha1 = sha(f"admin:{fields['realm']}:{password}")
    ha2 = sha(f"GET:{uri}")
    response = sha(f"{ha1}:{fields['nonce']}:{nc}:{cnonce}:auth:{ha2}")
    return (
        f'Digest username="admin", realm="{fields["realm"]}", nonce="{fields["nonce"]}", '
        f'uri="{uri}", algorithm=SHA-256, qop=auth, nc={nc}, cnonce="{cnonce}", '
        f'response="{response}"'
    )


def _get(url: str, password: str = "") -> None:
    """İsteği gönderir; başarısızsa GateError."""
    request = urllib.request.Request(url)
    try:
        try:
            urllib.request.urlopen(request, timeout=3).close()
        except urllib.error.HTTPError as error:
            challenge = error.headers.get("WWW-Authenticate", "")
            if error.code != 401 or not password or not challenge.startswith("Digest"):
                raise
            request.add_header("Authorization", _digest_header(challenge, url, password))
            urllib.request.urlopen(request, timeout=3).close()
    except (OSError, KeyError) as error:
        raise GateError(f"Röleye ulaşılamadı: {error}") from error


class Gate:
    def __init__(self, settings: dict):
        self.kind = settings.get("tur", "deneme")
        self.address = settings.get("adres", "").rstrip("/")
        self.channel = int(settings.get("kanal", 0))
        self.pulse = float(settings.get("sure", 1))
        self.password = os.environ.get("KAPICI_ROLE_SIFRE") or settings.get("sifre", "")
        if self.kind not in ("deneme", "shelly", "shelly1", "http", "seri", "gpio"):
            raise ValueError(f"Bilinmeyen kapı türü: {self.kind}")
        if self.kind in ("shelly", "shelly1", "http", "seri") and not self.address:
            raise ValueError(f"'{self.kind}' kapı türü için 'adres' gerekli.")
        if self.kind == "shelly1" and self.password:
            raise ValueError("Eski (Gen1) Shelly'de parola desteklenmiyor; Gen2+ kullanın.")

    def open(self) -> None:
        if self.kind == "deneme":
            log.info("DENEME: kapı açma sinyali (gerçek röle yok)")
        elif self.kind == "shelly":
            query = urllib.parse.urlencode(
                {"id": self.channel, "on": "true", "toggle_after": f"{self.pulse:g}"}
            )
            _get(f"{self.address}/rpc/Switch.Set?{query}", self.password)
        elif self.kind == "shelly1":
            _get(f"{self.address}/relay/{self.channel}?turn=on&timer={max(1, round(self.pulse))}")
        elif self.kind == "http":
            _get(self.address)
        elif self.kind == "seri":
            self._serial()
        else:
            self._gpio()

    def check(self) -> tuple[bool, str]:
        """Kapıyı AÇMADAN röleyi yoklar: (sorun yok mu, açıklama)."""
        try:
            if self.kind == "deneme":
                return True, "deneme modu: gerçek röle yok, kapı açılmaz"
            if self.kind == "shelly":
                _get(f"{self.address}/rpc/Switch.GetStatus?id={self.channel}", self.password)
                if not self.password:
                    return True, "Shelly yanıt veriyor (UYARI: parola yok, ağdaki herkes açabilir)"
                return True, "Shelly yanıt veriyor"
            if self.kind == "shelly1":
                _get(f"{self.address}/relay/{self.channel}")
                return True, "Shelly yanıt veriyor"
            if self.kind == "seri":
                import serial

                serial.Serial(self.address, 9600, timeout=1).close()
                return True, "USB röle portu açılıyor"
        except (GateError, OSError, ImportError) as error:
            return False, str(error)
        return True, "kapıyı açmadan yoklanamıyor; 'kapi-test' ile deneyin"

    def _serial(self) -> None:
        """LCUS tipi USB röle: A0 <kanal> <0/1> <toplam>."""
        try:
            import serial
        except ImportError:
            raise GateError("pyserial kurulu değil: pip install 'kapici[seri]'") from None

        channel = self.channel or 1

        def command(state: int) -> bytes:
            return bytes((0xA0, channel, state, (0xA0 + channel + state) & 0xFF))

        try:
            with serial.Serial(self.address, 9600, timeout=1) as port:
                port.write(command(1))
                try:
                    time.sleep(self.pulse)
                finally:
                    port.write(command(0))
        except (OSError, serial.SerialException) as error:
            raise GateError(f"USB röle hatası: {error}") from error

    def _gpio(self) -> None:
        try:
            from gpiozero import OutputDevice
        except ImportError:
            raise GateError("gpiozero kurulu değil: pip install 'kapici[gpio]'") from None
        try:
            with OutputDevice(self.channel) as pin:
                pin.on()
                time.sleep(self.pulse)
                pin.off()
        except Exception as error:  # gpiozero'nun hata türleri donanıma göre değişir
            raise GateError(f"GPIO hatası: {error}") from error
