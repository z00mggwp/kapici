"""Tarayıcıdan yönetim paneli: kayıtlar, içerideki araçlar, sakinler, elle açma."""

import base64
import csv
import hmac
import io
import logging
import secrets
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .gate import Gate, GateError
from .store import Store

log = logging.getLogger("kapici")

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
DECISIONS = {
    "acildi": "Açıldı",
    "kayitsiz": "Kayıtsız",
    "suresi_dolmus": "Süresi dolmuş",
    "role_hatasi": "Röle hatası",
    "elle": "Elle açıldı",
}

_STYLE = """
body{font:16px system-ui,sans-serif;margin:0 auto;max-width:56rem;padding:1rem;
color:#1b1f24;background:#fff}
nav a{margin-right:1rem}table{width:100%;border-collapse:collapse;margin:.5rem 0 1.5rem}
td,th{text-align:left;padding:.4rem;border-bottom:1px solid #d0d7de}
input,button{font:inherit;padding:.45rem .6rem;margin:.15rem 0}
.scroll{overflow-x:auto}.msg{padding:.6rem;border:1px solid #d0d7de;border-radius:6px}
@media(prefers-color-scheme:dark){body{color:#e6edf3;background:#0d1117}a{color:#79c0ff}
td,th,.msg{border-color:#30363d}}
"""


def _table(headers: list[str], rows: list[list[str]]) -> str:
    """Hücreler çağıran tarafından kaçışlanmış HTML'dir."""
    if not rows:
        return "<p>Henüz kayıt yok.</p>"
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>'


def _when(stamp: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(stamp))


def make_server(store: Store, gates: dict[str, tuple[Gate, str]], host: str, port: int,
                password: str = "") -> ThreadingHTTPServer:
    """`gates`: düğme adı -> (kapı, yön)."""
    if host not in LOOPBACK and not password:
        raise ValueError("Panel ağa açılacaksa [panel] sifre (ya da KAPICI_SIFRE) zorunlu.")
    token = secrets.token_urlsafe(24)
    gate_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            log.debug("panel: " + fmt, *args)

        def _send(self, code: int, body: bytes, kind: str, extra: dict | None = None):
            self.send_response(code)
            headers = {
                "Content-Type": kind,
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy":
                    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                    "frame-ancestors 'none'",
                **(extra or {}),
            }
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _page(self, content: str, message: str = "", code: int = 200):
            note = f'<p class="msg">{escape(message)}</p>' if message else ""
            html = (
                '<!doctype html><html lang="tr"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f"<title>Kapıcı</title><style>{_STYLE}</style><h1>Kapıcı</h1>"
                '<nav><a href="/">Durum</a><a href="/sakinler">Sakinler</a>'
                '<a href="/kayitlar.csv">Kayıtları indir</a></nav>' + note + content
            )
            self._send(code, html.encode(), "text/html; charset=utf-8")

        def _allowed(self) -> bool:
            if not password:
                # Parolasız panel yalnızca bu bilgisayardan; DNS rebinding'e karşı Host denetimi.
                name = urlsplit("//" + self.headers.get("Host", "")).hostname
                if name in LOOPBACK:
                    return True
                self._send(403, b"Yasak", "text/plain; charset=utf-8")
                return False
            header = self.headers.get("Authorization", "")
            try:
                given = base64.b64decode(header.removeprefix("Basic ")).decode()
                given = given.split(":", 1)[1]
            except (ValueError, IndexError):
                given = ""
            if hmac.compare_digest(given.encode(), password.encode()):
                return True
            if header:
                time.sleep(1)  # parola denemelerini yavaşlat
            self._send(401, b"Parola gerekli", "text/plain; charset=utf-8",
                       {"WWW-Authenticate": 'Basic realm="Kapici", charset="UTF-8"'})
            return False

        def _hidden(self) -> str:
            return f'<input type="hidden" name="token" value="{token}">'

        def _status(self, message: str = "", code: int = 200):
            buttons = "".join(
                f'<form method="post" action="/ac">{self._hidden()}'
                f'<input type="hidden" name="kapi" value="{escape(name)}">'
                f"<button>{escape(name)}: kapıyı aç</button></form>"
                for name in gates
            )
            inside = [[escape(e.plate), escape(e.flat), _when(e.time)] for e in store.inside()]
            events = [
                [_when(e.time), escape(e.plate or "-"), escape(e.flat), escape(e.camera),
                 "Giriş" if e.direction == "giris" else "Çıkış",
                 DECISIONS.get(e.decision, escape(e.decision))]
                for e in store.events(limit=100)
            ]
            self._page(
                buttons
                + f"<h2>İçerideki araçlar ({len(inside)})</h2>"
                + _table(["Plaka", "Daire", "Giriş"], inside)
                + "<h2>Son hareketler</h2>"
                + _table(["Zaman", "Plaka", "Daire", "Kamera", "Yön", "Sonuç"], events),
                message, code,
            )

        def _residents(self, message: str = "", code: int = 200):
            rows = [
                [escape(r.plate), escape(r.flat), escape(r.name), escape(r.last_day or "süresiz"),
                 f'<form method="post" action="/sil">{self._hidden()}'
                 f'<input type="hidden" name="plaka" value="{escape(r.plate)}">'
                 "<button>Sil</button></form>"]
                for r in store.residents().values()
            ]
            self._page(
                "<h2>Sakin ekle</h2>"
                f'<form method="post" action="/ekle">{self._hidden()}'
                '<input name="plaka" placeholder="Plaka" required maxlength="14"> '
                '<input name="daire" placeholder="Daire" maxlength="20"> '
                '<input name="ad" placeholder="Ad" maxlength="60"> '
                '<label>Son gün (misafir için) <input type="date" name="son_gun"></label> '
                "<button>Kaydet</button></form>"
                "<h2>Kayıtlı araçlar</h2>"
                + _table(["Plaka", "Daire", "Ad", "Son gün", ""], rows),
                message, code,
            )

        def do_GET(self):
            if not self._allowed():
                return
            path = urlsplit(self.path).path
            if path == "/":
                self._status()
            elif path == "/sakinler":
                self._residents()
            elif path == "/kayitlar.csv":
                out = io.StringIO()
                writer = csv.writer(out)
                writer.writerow(["zaman", "plaka", "daire", "kamera", "yon", "karar"])
                for e in store.events(limit=100_000):
                    row = [_when(e.time), e.plate, e.flat, e.camera, e.direction, e.decision]
                    # Excel'in hücreyi formül sanmasını önle.
                    writer.writerow(["'" + c if c[:1] in "=+-@\t\r" else c for c in row])
                self._send(200, ("\ufeff" + out.getvalue()).encode(), "text/csv; charset=utf-8",
                           {"Content-Disposition": 'attachment; filename="kayitlar.csv"'})
            else:
                self._page("<p>Sayfa yok.</p>", code=404)

        def do_POST(self):
            if not self._allowed():
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                length = -1
            if not 0 <= length <= 10_000:
                return self._page("", "İstek çok büyük ya da bozuk.", 400)
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
            if not hmac.compare_digest(form.get("token", "").encode(), token.encode()):
                return self._page("", "Sayfa eskimiş, yenileyip tekrar deneyin.", 403)
            path = urlsplit(self.path).path
            if path == "/ekle":
                try:
                    plate = store.add(form.get("plaka", ""), form.get("daire", ""),
                                      form.get("ad", ""), form.get("son_gun", ""))
                except ValueError as error:
                    return self._residents(str(error), 400)
                self._residents(f"{plate} kaydedildi.")
            elif path == "/sil":
                removed = store.remove(form.get("plaka", ""))
                self._residents("Silindi." if removed else "Bulunamadı.")
            elif path == "/ac" and form.get("kapi") in gates:
                gate, direction = gates[form["kapi"]]
                try:
                    with gate_lock:
                        gate.open()
                except GateError as error:
                    return self._status(str(error), 502)
                store.log("", "panel", direction, "elle")
                self._status("Kapıya açma sinyali gönderildi.")
            else:
                self._page("<p>Sayfa yok.</p>", code=404)

    return ThreadingHTTPServer((host, port), Handler)
