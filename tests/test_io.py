import base64
import hashlib
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kapici import config
from kapici.cli import main
from kapici.gate import Gate, GateError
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


def fetch(url, data=None, headers=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers or {})) as reply:
            return reply.status, reply.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


@pytest.fixture
def store(tmp_path):
    result = Store(tmp_path / "w.db")
    yield result
    result.close()


def test_panel_add_delete_open_and_csv(store):
    gates = {"giris": (Gate({"tur": "deneme"}), "giris")}
    with serving(make_server(store, gates, "127.0.0.1", 0)) as url:
        _, page = fetch(url + "/sakinler")
        token = re.search(r'name="token" value="([^"]+)"', page)[1]
        assert fetch(url + "/ekle", {"plaka": "34ABC123"})[0] == 403
        status, page = fetch(url + "/ekle", {"token": token, "plaka": "34 abc 123",
                                             "ad": "<script>"})
        assert status == 200 and "34ABC123" in page and "<script>" not in page
        assert fetch(url + "/ekle", {"token": token, "plaka": "1"})[0] == 400
        assert "açma sinyali" in fetch(url + "/ac", {"token": token, "kapi": "giris"})[1]
        store.log("=1+1", "g", "giris", "acildi")
        csv_text = fetch(url + "/kayitlar.csv")[1]
        assert "'=1+1" in csv_text and "elle" in csv_text
        fetch(url + "/sil", {"token": token, "plaka": "34ABC123"})
        assert store.residents() == {}
        assert fetch(url + "/", headers={"Host": "kotu.example"})[0] == 403


def test_panel_password(store):
    with pytest.raises(ValueError):
        make_server(store, {}, "0.0.0.0", 0)
    with serving(make_server(store, {}, "127.0.0.1", 0, "çok gizli")) as url:
        assert fetch(url + "/")[0] == 401
        good = base64.b64encode("x:çok gizli".encode()).decode()
        assert fetch(url + "/", headers={"Authorization": f"Basic {good}"})[0] == 200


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
