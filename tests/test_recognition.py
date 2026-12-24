"""Gerçek modellerle uçtan uca: sentetik video -> okuma -> kapı sinyali.

İlk çalıştırmada modeller indirilir (yaklaşık 13 MB).
"""

import threading
import time

import pytest
from scene import scene

from kapici import config, demo
from kapici.check import check
from kapici.cli import main, run
from kapici.notify import Notifier
from kapici.store import Store

pytest.importorskip("fast_alpr")
cv2 = pytest.importorskip("cv2")


@pytest.fixture(scope="module")
def recognizer():
    from kapici.recognizer import Recognizer

    return Recognizer()


@pytest.mark.parametrize("plate", ["34 ABC 123", "06 KLM 45", "35 TR 4096", "16 B 7788",
                                   "81 ZZZ 99", "41 DOS 808"])
def test_reads_synthetic_plate(recognizer, plate):
    reads = recognizer(scene(plate))
    assert [r.text for r in reads] == [plate.replace(" ", "")]
    assert reads[0].confidence > 0.8


def test_video_opens_gate_for_resident_only(recognizer, tmp_path):
    video = tmp_path / "giris.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (960, 640))
    for plate in ("34 ABC 123", "35 TR 4096"):
        for _ in range(20):
            writer.write(scene(plate))
    writer.release()
    path = tmp_path / "k.toml"
    path.write_text(
        '[genel]\nfoto_klasoru="f"\n[panel]\nport=0\n[kapi.k]\ntur="deneme"\n'
        f"[[kamera]]\nad=\"giris\"\nkaynak='{video}'\nkapi=\"k\"\n"
    )
    settings = config.load(path)
    store = Store(settings.database)
    store.add("34ABC123", flat="3")
    run(settings, recognizer)
    events = {e.plate: e for e in store.events()}
    assert {p: e.decision for p, e in events.items()} == {
        "34ABC123": "acildi", "35TR4096": "kayitsiz"}
    assert len(store.events()) == 2
    assert cv2.imread(events["34ABC123"].photo) is not None
    store.close()


def test_setup_check_reports_camera_plate_and_relay(recognizer, tmp_path):
    video = tmp_path / "giris.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (960, 640))
    writer.write(scene("34 ABC 123"))
    writer.release()
    path = tmp_path / "k.toml"
    path.write_text(
        f"[kapi.k]\ntur=\"deneme\"\n[[kamera]]\nad=\"giris\"\nkaynak='{video}'\nkapi=\"k\"\n"
    )
    said = []
    assert check(config.load(path), recognizer, tmp_path, said.append)
    assert any("34 ABC 123" in line for line in said)
    assert (tmp_path / "kontrol-giris.jpg").is_file()
    video.unlink()
    path.write_text(path.read_text().replace(str(video), str(tmp_path / "yok.avi")))
    said.clear()
    assert not check(config.load(path), recognizer, tmp_path, said.append, wait=1)
    assert said[0].startswith("HATA")


def test_far_plate_needs_the_second_detector(recognizer):
    image = scene("34 ABC 123")
    small = cv2.resize(image, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA)
    canvas = image.copy()
    canvas[:] = (90, 92, 96)
    canvas[192:192 + small.shape[0], 288:288 + small.shape[1]] = small
    assert recognizer(canvas, wide=False) == []
    assert [r.text for r in recognizer(canvas)] == ["34ABC123"]


def test_demo_mode_runs_without_a_camera(recognizer, tmp_path):
    settings = demo.settings(port=0, folder=tmp_path)
    stop = threading.Event()
    worker = threading.Thread(target=run, args=(settings, recognizer, stop))
    worker.start()
    store = Store(settings.database)
    try:
        deadline = time.monotonic() + 30
        while not store.events() and time.monotonic() < deadline:
            time.sleep(0.2)
        assert [(e.plate, e.decision) for e in store.events()] == [("34ABC123", "acildi")]
    finally:
        stop.set()
        worker.join(timeout=20)
        store.close()


def test_every_demo_plate_is_readable(recognizer):
    for plate, _ in demo.CYCLE:
        if plate:
            assert [r.text for r in recognizer(demo.draw(plate))] == [plate.replace(" ", "")]


def test_run_writes_journal_and_reports_relay_failure(recognizer, tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(Notifier, "send", lambda self, kind, key, message: sent.append(kind))
    video = tmp_path / "giris.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (960, 640))
    for _ in range(20):
        writer.write(scene("34 ABC 123"))
    writer.release()
    path = tmp_path / "k.toml"
    path.write_text(
        '[panel]\nport=0\n[kapi.k]\ntur="http"\nadres="http://127.0.0.1:1"\n'
        f"[[kamera]]\nad=\"giris\"\nkaynak='{video}'\nkapi=\"k\"\n"
    )
    store = Store(tmp_path / "kapici.db")
    store.add("34ABC123")
    store.close()
    monkeypatch.setattr("kapici.recognizer.Recognizer", lambda: recognizer)
    assert main(["-c", str(path), "calistir"]) == 0
    assert "role" in sent
    assert "34ABC123 -> role_hatasi" in (tmp_path / "kapici.log").read_text(encoding="utf-8")
