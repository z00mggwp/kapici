import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kapici import config
from kapici.cli import main
from kapici.engine import Read
from kapici.gate import Gate, GateError
from kapici.live import Live
from kapici.notify import CameraWatch, Notifier
from kapici.store import Store
from kapici.web import make_server


@contextmanager
def serving(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@contextmanager
def fake_shelly(password=""):
    """Gen2 Shelly'nin digest davranışını taklit eder."""
    calls = []

    def sha(text):
        return hashlib.sha256(text.encode()).hexdigest()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if password:
                header = self.headers.get("Authorization", "")
                got = dict(re.findall(r'(\w+)="?([^",]+)"?', header))
                expected = sha(":".join([
                    sha(f"admin:shelly:{password}"), "abc", got.get("nc", ""),
                    got.get("cnonce", ""), "auth", sha(f"GET:{self.path}")]))
                if got.get("response") != expected:
                    self.send_response(401)
                    self.send_header("WWW-Authenticate",
                                     'Digest qop="auth", realm="shelly", nonce="abc", '
                                     "algorithm=SHA-256")
                    self.end_headers()
                    return
            calls.append(self.path)
            self.send_response(200)
            self.end_headers()

    with serving(ThreadingHTTPServer(("127.0.0.1", 0), Handler)) as url:
        yield url, calls


@pytest.mark.parametrize("password", ["", "gizli"])
def test_shelly_pulse(password):
    with fake_shelly(password) as (url, calls):
        Gate({"tur": "shelly", "adres": url, "sifre": password}).open()
    assert calls == ["/rpc/Switch.Set?id=0&on=true&toggle_after=1"]


def test_shelly_gen1_and_errors():
    with fake_shelly() as (url, calls):
        Gate({"tur": "shelly1", "adres": url}).open()
    assert calls == ["/relay/0?turn=on&timer=1"]
    with fake_shelly("gizli") as (url, _), pytest.raises(GateError):
        Gate({"tur": "shelly", "adres": url, "sifre": "yanlis"}).open()
    with pytest.raises(GateError):
        Gate({"tur": "http", "adres": "http://127.0.0.1:1"}).open()
    with pytest.raises(ValueError):
        Gate({"tur": "shelly"})
    with pytest.raises(ValueError):
        Gate({"tur": "roket"})


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def fetch(url, data=None, headers=None):
    """(durum, gövde, başlıklar); yönlendirme takip edilmez."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        with OPENER.open(urllib.request.Request(url, body, headers or {})) as reply:
            return reply.status, reply.read(), reply.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


def text(reply):
    return reply[1].decode()


def login(url, password):
    status, _, headers = fetch(url + "/giris", {"sifre": password})
    assert status == 303
    cookie = headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    return {"Cookie": cookie.split(";")[0]}


def token_of(url, session):
    return re.search(r'name="token" value="([^"]+)"', text(fetch(url + "/", headers=session)))[1]


@pytest.fixture
def store(tmp_path):
    result = Store(tmp_path / "w.db")
    yield result
    result.close()


def gates():
    return {"giris": (Gate({"tur": "deneme"}), "giris")}


def test_nothing_is_visible_without_login(store):
    with serving(make_server(store, gates(), "127.0.0.1", 0, "gizli-sifre")) as url:
        for path in ("/", "/sakinler", "/gecmis", "/kayitlar.csv"):
            status, _, headers = fetch(url + path)
            assert (status, headers["Location"]) == (303, "/giris")
        assert fetch(url + "/durum.json")[0] == 401
        assert fetch(url + "/kare?k=0")[0] == 401
        assert fetch(url + "/ekle", {"plaka": "34ABC123"})[0] == 303
        assert store.residents() == {}
        assert 'name="sifre"' in text(fetch(url + "/giris"))
        assert fetch(url + "/kurulum", {"sifre": "yeni-sifre", "tekrar": "yeni-sifre"})[0] == 403


def test_first_password_setup(store):
    with serving(make_server(store, gates(), "127.0.0.1", 0)) as url:
        assert "belirleyin" in text(fetch(url + "/giris"))
        remote = {"Host": "kotu.example"}
        assert fetch(url + "/giris", headers=remote)[0] == 403
        data = {"sifre": "abc123", "tekrar": "abc123"}
        assert fetch(url + "/kurulum", data, remote)[0] == 403
        assert fetch(url + "/kurulum", {"sifre": "abc", "tekrar": "abc"})[0] == 400
        assert fetch(url + "/kurulum", data)[0] == 303
        assert store.setting("sifre").startswith("scrypt$") and "abc123" not in store.setting(
            "sifre")
        login(url, "abc123")


def test_wrong_password_locks_out(store):
    with serving(make_server(store, gates(), "127.0.0.1", 0, "gizli-sifre")) as url:
        codes = [fetch(url + "/giris", {"sifre": "yanlis"})[0] for _ in range(6)]
        assert codes[:4] == [401] * 4 and codes[-1] == 429
        assert fetch(url + "/giris", {"sifre": "gizli-sifre"})[0] == 429


def test_panel_add_open_history_logout(store):
    with serving(make_server(store, gates(), "127.0.0.1", 0, "gizli-sifre")) as url:
        session = login(url, "gizli-sifre")
        token = token_of(url, session)

        def post(path, data, **headers):
            return fetch(url + path, data, {**session, **headers})

        assert post("/ekle", {"plaka": "34ABC123"})[0] == 403
        good = {"token": token, "plaka": "34 abc 123", "daire": "5", "ad": "<script>x"}
        assert post("/ekle", good, Origin="http://kotu.example")[0] == 403
        status, body, _ = post("/ekle", good)
        assert status == 200 and b"34 ABC 123" in body and b"<script>x" not in body
        assert post("/ekle", {"token": token, "plaka": "1"})[0] == 400
        assert 'value="5"' in text(fetch(url + "/sakinler?plaka=34ABC123", headers=session))
        assert "açma sinyali" in text(post("/ac", {"token": token, "kapi": "giris"}))

        store.log("34ABC123", "giris", "giris", "acildi", "5", name="Şule")
        store.log("=1+1", "g", "giris", "acildi")
        state = json.loads(text(fetch(url + "/durum.json", headers=session)))
        assert state["inside"][-1]["name"] == "Şule"
        history = text(fetch(url + "/gecmis?ara=34+abc", headers=session))
        assert "Şule" in history and "=1+1" not in history
        assert "Şule" in text(fetch(url + "/gecmis?ara=%C5%9Eule", headers=session))
        csv_text = text(fetch(url + "/kayitlar.csv", headers=session))
        assert "'=1+1" in csv_text and "elle" in csv_text

        post("/sil", {"token": token, "plaka": "34ABC123"})
        assert store.residents() == {}
        post("/cikis", {"token": token})
        assert fetch(url + "/", headers=session)[0] == 303


def test_live_view_shows_owner(store):
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    store.add("34ABC123", "7", "Ayşe")
    live = Live(store, {"giris": "giris"})
    with serving(make_server(store, gates(), "127.0.0.1", 0, "gizli-sifre", live)) as url:
        session = login(url, "gizli-sifre")
        assert fetch(url + "/kare?k=0", headers=session)[0] == 404
        live.update("giris", np.zeros((720, 1280, 3), np.uint8),
                    [Read("34ABC123", 0.9, (10, 40, 200, 90)), Read("06KLM45", 0.95),
                     Read("35TR4096", 0.2)])
        status, image, headers = fetch(url + "/kare?k=0", headers=session)
        assert status == 200 and headers["Content-Type"] == "image/jpeg"
        assert image[:2] == b"\xff\xd8"
        seen = json.loads(text(fetch(url + "/durum.json", headers=session)))["cameras"][0]["seen"]
        assert [(s["shown"], s["flat"], s["name"], s["label"]) for s in seen] == [
            ("34 ABC 123", "7", "Ayşe", "Kayıtlı"), ("06 KLM 45", "", "", "Kayıtsız")]
        assert fetch(url + "/kare?k=9", headers=session)[0] == 404


def test_example_config_loads():
    settings = config.load("ornek/kapici.toml")
    assert settings.cameras[0].direction == "giris"
    assert settings.web_host == "127.0.0.1"


def test_config_rejects_typos(tmp_path):
    path = tmp_path / "k.toml"
    path.write_text("[genel]\nbekelme = 3\n")
    with pytest.raises(ValueError, match="bekelme"):
        config.load(path)


def test_cli(tmp_path, capsys):
    path = tmp_path / "k.toml"
    path.write_text('[kapi.k]\ntur="deneme"\n[[kamera]]\nad="giris"\nkaynak="0"\nkapi="k"\n')
    base = ["-c", str(path)]
    assert main([*base, "ekle", "34 abc 123", "--daire", "7"]) == 0
    assert main([*base, "liste"]) == 0
    assert "34ABC123" in capsys.readouterr().out
    assert main([*base, "kapi-test", "giris"]) == 0
    assert main([*base, "sil", "99XX999"]) == 1
    assert main([*base, "ekle", "1"]) == 2
    assert json.dumps(main([*base, "ice-aktar", "ornek/sakinler.csv"])) == "0"


def test_guest_button_allows_today_only(store):
    store.add("06KLM45", "2", "Eski Misafir", "2020-01-01")
    store.add("34ABC123", "1", "Sakin")
    with serving(make_server(store, gates(), "127.0.0.1", 0, "gizli-sifre")) as url:
        assert fetch(url + "/misafir", {"plaka": "35TR4096"})[0] == 303
        session = login(url, "gizli-sifre")
        token = token_of(url, session)

        def allow(plate, flat="", token=token):
            data = {"token": token, "plaka": plate, "daire": flat}
            return fetch(url + "/misafir", data, session)[0]

        assert allow("35TR4096", token="x") == 403
        assert allow("35TR4096", "9") == 204
        assert allow("06KLM45") == 204
        assert allow("34ABC123", "9") == 204
        assert allow("1") == 400
    today = date.today().isoformat()
    found = store.residents()
    assert (found["35TR4096"].flat, found["35TR4096"].last_day) == ("9", today)
    assert (found["06KLM45"].flat, found["06KLM45"].name) == ("2", "Eski Misafir")
    # Sürekli sakin misafire çevrilmez.
    assert (found["34ABC123"].flat, found["34ABC123"].last_day) == ("1", "")


def test_gate_check_never_opens():
    with fake_shelly("gizli") as (url, calls):
        assert Gate({"tur": "shelly", "adres": url, "sifre": "gizli"}).check()[0]
    assert calls == ["/rpc/Switch.GetStatus?id=0"]
    assert not Gate({"tur": "shelly", "adres": "http://127.0.0.1:1"}).check()[0]


def test_panel_schedule_import_export_and_password(store):
    with serving(make_server(store, gates(), "127.0.0.1", 0)) as url:
        fetch(url + "/kurulum", {"sifre": "ilk-sifre", "tekrar": "ilk-sifre"})
        session, other = login(url, "ilk-sifre"), login(url, "ilk-sifre")
        token = token_of(url, session)

        def post(path, data):
            return fetch(url + path, {"token": token, **data}, session)

        body = urllib.parse.urlencode(
            [("token", token), ("plaka", "34ABC123"), ("gun", "1"), ("gun", "3"),
             ("bas", "09:00"), ("son", "18:00")]).encode()
        with OPENER.open(urllib.request.Request(url + "/ekle", body, session)) as reply:
            assert "Pzt Çar 09:00-18:00" in reply.read().decode()
        assert post("/ekle", {"plaka": "34ABC123", "bas": "09:00"})[0] == 400

        rows = "plaka;daire\n" + "".join(f"34 AB {n};{n}\n" for n in range(100, 900))
        assert "800 araç" in text(post("/ice-aktar", {"csv": rows}))
        assert post("/ice-aktar", {"csv": "yanlis\n1"})[0] == 400
        exported = text(fetch(url + "/sakinler.csv", headers=session))
        assert "34AB100,100" in exported and "09:00-18:00" in exported

        change = {"eski": "yanlis", "yeni": "yeni-sifre", "tekrar": "yeni-sifre"}
        assert post("/sifre", change)[0] == 400
        assert post("/sifre", {**change, "eski": "ilk-sifre"})[0] == 200
        assert fetch(url + "/", headers=session)[0] == 200
        assert fetch(url + "/", headers=other)[0] == 303
        login(url, "yeni-sifre")


@contextmanager
def fake_inbox():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
            self.send_response(200)
            self.end_headers()

    with serving(ThreadingHTTPServer(("127.0.0.1", 0), Handler)) as url:
        yield url, received


def test_camera_down_and_back_notifies_once_each():
    with fake_inbox() as (url, received):
        notifier = Notifier(url)
        watch = CameraWatch(notifier, ["giris"], after=60)
        up = {"giris": False}
        for now in range(0, 300, 5):
            watch.check(up.get, now)
        up["giris"] = True
        for now in range(300, 320, 5):
            watch.check(up.get, now)
        up["giris"] = False
        for now in range(320, 420, 5):
            watch.check(up.get, now)
        notifier.flush()
    assert [m.split()[-1] for m in received] == ["gelmiyor.", "geldi.", "gelmiyor."]


def test_notifier_limits_kinds_and_repeats(caplog):
    with fake_inbox() as (url, received):
        notifier = Notifier(url)
        assert notifier.send("role", "giris", "Şule", now=0)
        assert not notifier.send("role", "giris", "x", now=599)
        assert notifier.send("role", "giris", "y", now=601)
        assert not notifier.send("kayitsiz", "34ABC123", "z", now=0)
        notifier.flush()
    assert received == ["Şule", "y"]
    assert not Notifier("").send("role", "g", "x")
    broken = Notifier("http://127.0.0.1:1/gizli-konu")
    broken.send("role", "g", "x")
    broken.flush()
    assert "gönderilemedi" in caplog.text and "gizli-konu" not in caplog.text
    for bad in ({"url": "ftp://x"}, {"kinds": ("hepsi",)}):
        with pytest.raises(ValueError):
            Notifier(**bad)


def test_turkish_output_survives_a_western_pipe(tmp_path):
    path = tmp_path / "k.toml"
    path.write_text('[kapi.k]\ntur="deneme"\n')
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": os.getcwd()}
    base = [sys.executable, "-m", "kapici", "-c", str(path)]
    subprocess.run([*base, "ekle", "34ABC123", "--ad", "Işıl Şahin"], env=env, check=True)
    listed = subprocess.run([*base, "liste"], env=env, check=True, capture_output=True)
    assert "Işıl Şahin" in listed.stdout.decode("utf-8")
