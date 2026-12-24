"""Gerçek modellerle uçtan uca: sentetik video -> okuma -> kapı sinyali.

İlk çalıştırmada modeller indirilir (yaklaşık 13 MB).
"""

import pytest
from scene import scene

from kapici import config
from kapici.cli import run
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
