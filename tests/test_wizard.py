import os
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from kapici import config, wizard

TEMPLATE = Path(__file__).parent.parent / "ornek" / "kapici.toml"
FRAME = np.zeros((480, 640, 3), np.uint8)


def answers(*values):
    values = iter(values)
    return lambda prompt: next(values)


def run(path, replies, capture, password="p@ss#1"):
    said = []
    saved = wizard.setup(path, said.append, answers(*replies), lambda p: password, capture)
    return saved, "\n".join(said)


def test_usb_camera_is_probed_and_only_the_source_changes(tmp_path):
    path = tmp_path / "kapici.toml"
    path.write_bytes(TEMPLATE.read_bytes())
    saved, _ = run(path, ["1"], lambda source: FRAME if source == "1" else None)
    assert saved and config.load(path).cameras[0].source == "1"
    before, after = TEMPLATE.read_text("utf-8").splitlines(), path.read_text("utf-8").splitlines()
    assert [a for a, b in zip(before, after, strict=True) if a != b] == [
        line for line in before if line.startswith("kaynak = ")][:1]
    assert (tmp_path / "kontrol-kamera.jpg").stat().st_size > 0


def test_ip_camera_password_is_encoded_and_never_printed(tmp_path):
    path = tmp_path / "kapici.toml"
    saved, said = run(path, ["2", "http://192.168.1.64/", "admin"], lambda source: FRAME)
    assert saved
    assert config.load(path).cameras[0].source == (
        "rtsp://admin:p%40ss%231@192.168.1.64:554/Streaming/Channels/101")
    assert "p@ss" not in said and "p%40ss" not in said


def test_nothing_is_written_when_the_camera_fails_and_user_declines(tmp_path):
    path = tmp_path / "kapici.toml"
    saved, _ = run(path, ["4", "192.168.1.50", "u", "h"], lambda source: None)
    assert not saved and not path.exists()


def test_bad_input_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path / "k.toml", ["3", "kamera adresi", "u"], lambda source: FRAME)
    with pytest.raises(ValueError):
        run(tmp_path / "k.toml", ["5", "http://x"], lambda source: FRAME)


def test_windows_line_endings_and_bom_survive(tmp_path):
    path = tmp_path / "kapici.toml"
    text = TEMPLATE.read_text("utf-8").replace("\n", "\r\n")
    path.write_bytes(b"\xef\xbb\xbf" + text.encode())
    assert config.load(path).cameras[0].source.startswith("rtsp://")
    run(path, ["5", 'rtsp://a/"b'], lambda source: FRAME)
    raw = path.read_bytes()
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert tomllib.loads(raw.decode())["kamera"][0]["kaynak"] == 'rtsp://a/"b'


def test_unreachable_camera_never_prints_its_password():
    # Ayrı süreç: OpenCV'nin uyarı düzeyi ilk yüklemede belli oluyor.
    code = ("from kapici.check import grab; "
            "assert grab('rtsp://admin:cok%40gizli-parola@127.0.0.1:1/yol', 1) is None")
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENCV")}
    env["PYTHONPATH"] = os.getcwd()
    run_ = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          check=True, timeout=60)
    assert b"gizli-parola" not in run_.stdout + run_.stderr
