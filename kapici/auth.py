"""Yalnızca parolayla yönetici girişi: parola özeti, oturumlar, deneme sınırı."""

import hashlib
import hmac
import secrets
import threading
import time

MIN_LENGTH = 6
SESSION_SECONDS = 12 * 3600
_MAX_FAILS = 5
_LOCK_SECONDS = 60


def hash_password(password: str) -> str:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Şifre en az {MIN_LENGTH} karakter olmalı.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_hash(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    except ValueError:
        return False
    return hmac.compare_digest(found.hex(), digest)


class Auth:
    """Sabit parola (ayar dosyası / ortam) varsa o, yoksa veritabanındaki özet geçerlidir."""

    def __init__(self, store, fixed_password: str = ""):
        self.store = store
        self.fixed = fixed_password
        self._lock = threading.Lock()
        self._sessions: dict[str, tuple[float, str]] = {}  # oturum -> (bitiş, csrf)
        self._fails: dict[str, list[float]] = {}

    def configured(self) -> bool:
        return bool(self.fixed or self.store.setting("sifre"))

    def locked(self, client: str) -> bool:
        limit = time.monotonic() - _LOCK_SECONDS
        with self._lock:
            recent = [t for t in self._fails.get(client, []) if t > limit]
            self._fails[client] = recent
            return len(recent) >= _MAX_FAILS

    def login(self, client: str, password: str) -> str | None:
        """Doğruysa yeni oturum anahtarı."""
        if self.locked(client):
            return None
        if self.fixed:
            good = hmac.compare_digest(password.encode(), self.fixed.encode())
        else:
            good = verify_hash(password, self.store.setting("sifre"))
        if not good:
            with self._lock:
                self._fails.setdefault(client, []).append(time.monotonic())
            return None
        session = secrets.token_urlsafe(32)
        with self._lock:
            self._fails.pop(client, None)
            now = time.monotonic()
            self._sessions = {k: v for k, v in self._sessions.items() if v[0] > now}
            self._sessions[session] = (now + SESSION_SECONDS, secrets.token_urlsafe(24))
        return session

    def csrf(self, session: str) -> str | None:
        """Oturum geçerliyse form anahtarı."""
        with self._lock:
            entry = self._sessions.get(session)
        return entry[1] if entry and entry[0] > time.monotonic() else None

    def change(self, session: str, old: str, new: str) -> None:
        """Şifreyi değiştirir ve diğer oturumları kapatır."""
        if self.fixed:
            raise ValueError("Şifre ayar dosyasında tanımlı; oradan değiştirin.")
        if not verify_hash(old, self.store.setting("sifre")):
            time.sleep(1)
            raise ValueError("Eski şifre yanlış.")
        self.store.set_setting("sifre", hash_password(new))
        with self._lock:
            self._sessions = {k: v for k, v in self._sessions.items() if k == session}

    def logout(self, session: str) -> None:
        with self._lock:
            self._sessions.pop(session, None)
