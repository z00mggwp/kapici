"""Yönetim paneli: şifreyle giriş, canlı izleme, sakinler, geçmiş."""

import csv
import io
import json
import logging
import threading
import time
from datetime import date, datetime
from html import escape
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .assets import CSS, JS
from .auth import SESSION_SECONDS, Auth, hash_password
from .gate import Gate, GateError
from .live import Live
from .plates import display, is_turkish, normalize
from .store import DAY_NAMES, Event, Store

log = logging.getLogger("kapici")

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
DECISIONS = {
    "acildi": "Açıldı",
    "kayitsiz": "Kayıtsız",
    "suresi_dolmus": "Süresi dolmuş",
    "saat_disi": "Saat dışı",
    "role_hatasi": "Röle hatası",
    "elle": "Elle açıldı",
}
DIRECTIONS = {"giris": "giriş", "cikis": "çıkış"}


def _when(stamp: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(stamp))


def _plate(plate: str) -> str:
    if not plate:
        return "-"
    kind = "plate" if is_turkish(plate) else "plate other"
    return f'<span class="{kind}"><span>{escape(display(plate))}</span></span>'


def _table(headers: list[str], rows: list[list[str]]) -> str:
    """Hücreler çağıran tarafından kaçışlanmış HTML'dir."""
    if not rows:
        return '<p class="dim">Henüz kayıt yok.</p>'
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>'


def make_server(store: Store, gates: dict[str, tuple[Gate, str]], host: str, port: int,
                password: str = "", live: Live | None = None) -> ThreadingHTTPServer:
    """`gates`: kamera adı -> (kapı, yön)."""
    auth = Auth(store, password)
    live = live or Live(store, {name: direction for name, (_, direction) in gates.items()})
    cameras = list(live.cameras)
    gate_lock = threading.Lock()

    def person(plate: str, residents: dict) -> dict:
        resident = residents.get(plate)
        return {
            "plate": plate,
            "shown": display(plate),
            "turkish": is_turkish(plate),
            "registered": resident is not None,
            "flat": resident.flat if resident else "",
            "name": resident.name if resident else "",
        }

    def event_json(event: Event, residents: dict) -> dict:
        item = person(event.plate, residents)
        # Geçiş anındaki daire ve ad; sakin sonradan silinse de geçmişte kalır.
        item.update(
            flat=event.flat or item["flat"], name=event.name or item["name"],
            when=_when(event.time), camera=event.camera,
            direction=DIRECTIONS.get(event.direction, event.direction),
            label=DECISIONS.get(event.decision, event.decision),
            good=event.decision in ("acildi", "elle"),
        )
        return item

    def state() -> dict:
        residents = store.residents()
        seen = []
        for name in cameras:
            items = []
            for sighting in live.sightings(name):
                item = person(sighting.plate, residents)
                resident = residents.get(sighting.plate)
                refusal = resident.refusal(datetime.now()) if resident else "kayitsiz"
                item.update(label=DECISIONS[refusal] if refusal else "Kayıtlı",
                            good=not refusal, refusal=refusal)
                items.append(item)
            seen.append({"name": name, "online": live.online(name), "seen": items})
        return {
            "cameras": seen,
            "events": [event_json(e, residents) for e in store.events(limit=20)],
            "inside": [event_json(e, residents) for e in store.inside()],
        }

    class Handler(BaseHTTPRequestHandler):
        timeout = 30  # yarım bırakılan istek iş parçacığını sonsuza dek tutmasın

        def log_message(self, fmt, *args):
            log.debug("panel: " + fmt, *args)

        def _send(self, code: int, body: bytes, kind: str, extra: dict | None = None):
            self.send_response(code)
            headers = {
                "Content-Type": kind,
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy":
                    "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; "
                    "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; "
                    "base-uri 'none'",
                **(extra or {}),
            }
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, where: str, cookie: str = ""):
            extra = {"Location": where}
            if cookie:
                extra["Set-Cookie"] = cookie
            self._send(303, b"", "text/plain", extra)

        def _page(self, content: str, message: str = "", code: int = 200, active: str = ""):
            header = ""
            if active:
                links = "".join(
                    f'<a href="{url}"{" class=on" if url == active else ""}>{text}</a>'
                    for url, text in (("/", "Canlı"), ("/sakinler", "Sakinler"),
                                      ("/gecmis", "Geçmiş"), ("/ayarlar", "Ayarlar"))
                )
                header = (
                    f"<header><b>Kapıcı</b>{links}"
                    f'<form method="post" action="/cikis">{self._hidden()}'
                    "<button>Çıkış yap</button></form></header>"
                )
            note = f'<p class="card msg">{escape(message)}</p>' if message else ""
            html = (
                '<!doctype html><html lang="tr"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>Kapıcı</title><link rel="stylesheet" href="/stil.css">'
                f"{header}<main>{note}{content}</main>"
                '<script src="/panel.js"></script></html>'
            )
            self._send(code, html.encode(), "text/html; charset=utf-8")

        def _host_ok_for_setup(self) -> bool:
            # İlk şifre yalnızca kapıcının çalıştığı bilgisayardan belirlenir.
            name = urlsplit("//" + self.headers.get("Host", "")).hostname
            return self.client_address[0] in LOOPBACK and name in LOOPBACK

        def _session(self) -> str:
            try:
                morsel = SimpleCookie(self.headers.get("Cookie", "")).get("kapici")
            except CookieError:
                return ""
            return morsel.value if morsel else ""

        def _hidden(self) -> str:
            token = auth.csrf(self._session()) or ""
            return f'<input type="hidden" name="token" value="{token}">'

        def _login_page(self, message: str = "", code: int = 200):
            if not auth.configured():
                if not self._host_ok_for_setup():
                    return self._page(
                        '<div class="card login">Önce Kapıcı\'nın çalıştığı bilgisayarda '
                        "paneli açıp yönetici şifresini belirleyin.</div>", code=403)
                return self._page(
                    '<form class="card login" method="post" action="/kurulum">'
                    "<b>Yönetici şifresi belirleyin</b>"
                    '<input type="password" name="sifre" placeholder="Şifre (en az 6)" required>'
                    '<input type="password" name="tekrar" placeholder="Şifre tekrar" required>'
                    '<button class="main">Kaydet ve gir</button></form>', message, code)
            self._page(
                '<form class="card login" method="post" action="/giris"><b>Kapıcı yönetici</b>'
                '<input type="password" name="sifre" placeholder="Şifre" required autofocus '
                'autocomplete="current-password"><button class="main">Giriş</button></form>',
                message, code)

        def _enter(self, password_given: str):
            session = auth.login(self.client_address[0], password_given)
            if session is None:
                if auth.locked(self.client_address[0]):
                    return self._login_page("Çok fazla deneme. Bir dakika bekleyin.", 429)
                time.sleep(0.5)
                return self._login_page("Şifre yanlış.", 401)
            self._redirect("/", f"kapici={session}; Path=/; HttpOnly; SameSite=Strict; "
                                f"Max-Age={SESSION_SECONDS}")

        def _live_page(self, message: str = "", code: int = 200):
            blocks = []
            for index, name in enumerate(cameras):
                button = ""
                if name in gates:
                    button = (
                        f'<form method="post" action="/ac" data-confirm="Kapı açılsın mı?">'
                        f'{self._hidden()}<input type="hidden" name="kapi" value="{escape(name)}">'
                        '<button class="main">Kapıyı aç</button></form>'
                    )
                direction = DIRECTIONS.get(live.cameras[name], "")
                blocks.append(
                    f'<section class="card"><div class="title"><b>{escape(name)} '
                    f'<span class="dim">{direction}</span></b>{button}</div>'
                    f'<div class="view" data-camera="{index}"><img alt="Canlı görüntü" hidden>'
                    f'<p>Görüntü bekleniyor</p></div><div class="seen" id="seen{index}"></div>'
                    "</section>"
                )
            self._page(
                '<p class="card msg bad" id="stale" hidden>Kapıcı\'ya ulaşılamıyor.</p>'
                f'<div class="cameras" data-token="{auth.csrf(self._session())}">'
                f'{"".join(blocks)}</div>'
                '<h2>İçerideki araçlar (<span id="count">0</span>)</h2>'
                '<div class="card scroll" id="inside"></div>'
                '<h2>Son hareketler</h2><div class="card scroll" id="events"></div>',
                message, code, active="/",
            )

        def _residents(self, message: str = "", code: int = 200, query: dict | None = None):
            query = query or {}
            residents = store.residents()
            current = residents.get(query.get("plaka", ""))
            fill = {
                "plaka": query.get("plaka", ""),
                "daire": current.flat if current else "",
                "ad": current.name if current else "",
                "son_gun": current.last_day if current else "",
            }
            wanted = query.get("ara", "").casefold()
            rows = [
                [_plate(r.plate), escape(r.flat), escape(r.name), escape(r.last_day or "süresiz"),
                 escape(r.schedule() or "her zaman"),
                 f'<div class="row"><a href="/sakinler?plaka={escape(r.plate)}">Düzenle</a>'
                 f'<form method="post" action="/sil" data-confirm="{escape(r.plate)} silinsin mi?">'
                 f'{self._hidden()}<input type="hidden" name="plaka" value="{escape(r.plate)}">'
                 "<button>Sil</button></form></div>"]
                for r in residents.values()
                if wanted in f"{r.plate} {r.flat} {r.name}".casefold()
            ]
            value = {k: escape(v) for k, v in fill.items()}
            days = current.days if current else ""
            boxes = "".join(
                f'<label><input type="checkbox" name="gun" value="{number}"'
                f'{" checked" if str(number) in days else ""}> {name}</label>'
                for number, name in enumerate(DAY_NAMES, start=1)
            )
            start, _, end = (current.hours if current else "").partition("-")
            self._page(
                f"<h2>{'Aracı düzenle' if current else 'Araç ekle'}</h2>"
                f'<form class="card" method="post" action="/ekle">{self._hidden()}<div class="row">'
                f'<input name="plaka" placeholder="Plaka" required maxlength="14" '
                f'value="{value["plaka"]}">'
                f'<input name="daire" placeholder="Daire" maxlength="20" value="{value["daire"]}">'
                f'<input name="ad" placeholder="Ad soyad" maxlength="60" value="{value["ad"]}">'
                '<label class="row">Misafirse son gün <input type="date" name="son_gun" '
                f'value="{value["son_gun"]}"></label></div>'
                f"<details{' open' if current and current.schedule() else ''}>"
                "<summary>Yalnızca belirli gün ve saatlerde girsin</summary>"
                f'<div class="row">{boxes}</div><div class="row">Saat '
                f'<input type="time" name="bas" value="{escape(start)}"> – '
                f'<input type="time" name="son" value="{escape(end)}">'
                '<span class="dim">Boş bırakılan sınır uygulanmaz.</span></div></details>'
                '<button class="main">Kaydet</button></form>'
                f"<h2>Kayıtlı araçlar ({len(residents)})</h2>"
                '<form class="row" method="get"><input name="ara" placeholder="Plaka, daire, ad" '
                f'value="{escape(query.get("ara", ""))}"><button>Ara</button></form>'
                '<div class="card">'
                + _table(["Plaka", "Daire", "Ad", "Son gün", "Gün / saat", ""], rows) + "</div>"
                "<h2>Toplu yükleme</h2>"
                f'<form class="card" method="post" action="/ice-aktar">{self._hidden()}'
                '<p class="dim">Excel\'den başlık satırıyla kopyalayıp yapıştırın ya da CSV seçin. '
                "Sütunlar: plaka, daire, ad, son_gun, gunler, saat. Yalnızca plaka zorunlu.</p>"
                '<input type="file" accept=".csv,.txt" data-into="csv">'
                '<textarea id="csv" name="csv" rows="5" required '
                'placeholder="plaka;daire;ad"></textarea>'
                '<div class="row"><button>Yükle</button>'
                '<a href="/sakinler.csv">Listeyi indir</a></div></form>',
                message, code, active="/sakinler",
            )

        def _settings(self, message: str = "", code: int = 200):
            if auth.fixed:
                form = '<p class="card">Şifre ayar dosyasında tanımlı; oradan değiştirilir.</p>'
            else:
                fields = "".join(
                    f'<input type="password" name="{name}" placeholder="{label}" required>'
                    for name, label in (("eski", "Eski şifre"), ("yeni", "Yeni şifre (en az 6)"),
                                        ("tekrar", "Yeni şifre tekrar"))
                )
                form = (f'<form class="card row" method="post" action="/sifre">{self._hidden()}'
                        f'{fields}<button class="main">Değiştir</button></form>')
            self._page("<h2>Yönetici şifresi</h2>" + form, message, code, active="/ayarlar")

        def _history(self, query: dict):
            wanted = query.get("ara", "")
            rows = [
                [_when(e.time), _plate(e.plate), escape(e.flat), escape(e.name), escape(e.camera),
                 DIRECTIONS.get(e.direction, escape(e.direction)),
                 DECISIONS.get(e.decision, escape(e.decision))]
                for e in store.events(limit=500, search=wanted)
            ]
            self._page(
                '<form class="row" method="get"><input name="ara" placeholder="Plaka, daire, ad" '
                f'value="{escape(wanted)}"><button>Ara</button>'
                '<a href="/kayitlar.csv">Tümünü Excel için indir</a></form>'
                "<h2>Geçmiş (en yeni 500)</h2><div class='card'>"
                + _table(["Zaman", "Plaka", "Daire", "Ad", "Kamera", "Yön", "Sonuç"], rows)
                + "</div>",
                active="/gecmis",
            )

        def _download(self, name: str, content: str):
            self._send(200, ("\ufeff" + content).encode(), "text/csv; charset=utf-8",
                       {"Content-Disposition": f'attachment; filename="{name}"'})

        def _csv(self):
            out = io.StringIO()
            writer = csv.writer(out)
            writer.writerow(["zaman", "plaka", "daire", "ad", "kamera", "yon", "karar"])
            for e in store.events(limit=100_000):
                row = [_when(e.time), e.plate, e.flat, e.name, e.camera, e.direction, e.decision]
                # Excel'in hücreyi formül sanmasını önle.
                writer.writerow(["'" + c if c[:1] in "=+-@\t\r" else c for c in row])
            self._download("kayitlar.csv", out.getvalue())

        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if path == "/stil.css":
                return self._send(200, CSS.encode(), "text/css; charset=utf-8")
            if path == "/panel.js":
                return self._send(200, JS.encode(), "text/javascript; charset=utf-8")
            if path == "/giris":
                return self._login_page()
            if auth.csrf(self._session()) is None:
                if path in ("/durum.json", "/kare"):
                    return self._send(401, b"", "text/plain")
                return self._redirect("/giris")
            if path == "/":
                self._live_page()
            elif path == "/durum.json":
                body = json.dumps(state(), ensure_ascii=False).encode()
                self._send(200, body, "application/json; charset=utf-8")
            elif path == "/kare":
                index = query.get("k", "")
                image = None
                if index.isdigit() and int(index) < len(cameras):
                    image = live.jpeg(cameras[int(index)])
                if image is None:
                    return self._send(404, b"", "text/plain")
                self._send(200, image, "image/jpeg")
            elif path == "/sakinler":
                self._residents(query=query)
            elif path == "/gecmis":
                self._history(query)
            elif path == "/kayitlar.csv":
                self._csv()
            elif path == "/sakinler.csv":
                self._download("sakinler.csv", store.export_csv())
            elif path == "/ayarlar":
                self._settings()
            else:
                self._page("<p>Sayfa yok.</p>", code=404, active="?")

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                length = -1
            limit = 300_000 if urlsplit(self.path).path == "/ice-aktar" else 10_000
            if not 0 <= length <= limit:
                return self._page("", "İstek çok büyük ya da bozuk.", 400)
            raw = self.rfile.read(length).decode(errors="replace")
            fields = parse_qs(raw)
            form = {k: v[0] for k, v in fields.items()}
            path = urlsplit(self.path).path
            # Başka bir siteden gönderilen formları reddet.
            origin = self.headers.get("Origin")
            if origin and origin != "null" and urlsplit(origin).netloc != self.headers.get("Host"):
                return self._send(403, b"Yasak", "text/plain; charset=utf-8")
            if path == "/giris":
                return self._enter(form.get("sifre", ""))
            if path == "/kurulum":
                if auth.configured() or not self._host_ok_for_setup():
                    return self._send(403, b"Yasak", "text/plain; charset=utf-8")
                if form.get("sifre") != form.get("tekrar"):
                    return self._login_page("Şifreler aynı değil.", 400)
                try:
                    store.set_setting("sifre", hash_password(form.get("sifre", "")))
                except ValueError as error:
                    return self._login_page(str(error), 400)
                return self._enter(form["sifre"])

            token = auth.csrf(self._session())
            if token is None:
                return self._redirect("/giris")
            if form.get("token") != token:
                return self._page("", "Sayfa eskimiş, yenileyip tekrar deneyin.", 403)
            if path == "/cikis":
                auth.logout(self._session())
                self._redirect("/giris", "kapici=; Path=/; Max-Age=0")
            elif path == "/ekle":
                start, end = form.get("bas", ""), form.get("son", "")
                try:
                    if bool(start) != bool(end):
                        raise ValueError("Saatin hem başını hem sonunu girin.")
                    plate = store.add(form.get("plaka", ""), form.get("daire", ""),
                                      form.get("ad", ""), form.get("son_gun", ""),
                                      "".join(fields.get("gun", [])),
                                      f"{start}-{end}" if start else "")
                except ValueError as error:
                    return self._residents(str(error), 400)
                self._residents(f"{display(plate)} kaydedildi.")
            elif path == "/ice-aktar":
                try:
                    count = store.import_csv(form.get("csv", ""))
                except ValueError as error:
                    return self._residents(str(error), 400)
                self._residents(f"{count} araç yüklendi.")
            elif path == "/sifre":
                if form.get("yeni") != form.get("tekrar"):
                    return self._settings("Yeni şifreler aynı değil.", 400)
                try:
                    auth.change(self._session(), form.get("eski", ""), form.get("yeni", ""))
                except ValueError as error:
                    return self._settings(str(error), 400)
                self._settings("Şifre değişti. Diğer cihazlardaki oturumlar kapatıldı.")
            elif path == "/misafir":
                plate = normalize(form.get("plaka", ""))
                known = store.residents().get(plate)
                if known and not known.expired(date.today()):
                    return self._send(204, b"", "text/plain")
                try:
                    # Süresi dolmuş kayıtta daire ve ad korunur.
                    store.add(plate,
                              form.get("daire", "") or (known.flat if known else ""),
                              known.name if known and known.name else "Misafir",
                              date.today().isoformat())
                except ValueError as error:
                    return self._send(400, str(error).encode(), "text/plain; charset=utf-8")
                self._send(204, b"", "text/plain")
            elif path == "/sil":
                removed = store.remove(form.get("plaka", ""))
                self._residents("Silindi." if removed else "Bulunamadı.")
            elif path == "/ac" and form.get("kapi") in gates:
                gate, direction = gates[form["kapi"]]
                try:
                    with gate_lock:
                        gate.open()
                except GateError as error:
                    return self._live_page(str(error), 502)
                store.log("", "panel", direction, "elle")
                self._live_page("Kapıya açma sinyali gönderildi.")
            else:
                self._page("<p>Sayfa yok.</p>", code=404, active="?")

    return ThreadingHTTPServer((host, port), Handler)
