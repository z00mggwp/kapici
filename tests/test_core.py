from datetime import date

import pytest

from kapici.engine import Engine, Read, Rules
from kapici.gate import GateError
from kapici.plates import is_turkish, match, normalize
from kapici.store import Store


@pytest.fixture
def store(tmp_path):
    result = Store(tmp_path / "t.db")
    yield result
    result.close()


@pytest.mark.parametrize("plate", ["34A1234", "34A12345", "34AB123", "34AB1234", "06ABC12",
                                   "81ZZZ999"])
def test_turkish_plates(plate):
    assert is_turkish(plate)


@pytest.mark.parametrize("plate", ["00A1234", "82AB123", "34Q1234", "34A123", "34ABC1234",
                                   "341234", "ABC123"])
def test_not_turkish(plate):
    assert not is_turkish(plate)


def test_normalize():
    assert normalize(" 34-abc 123 ") == "34ABC123"
    assert normalize("34 şi 12") == "34I12"


def test_lookalikes_fixed_only_when_read_is_impossible():
    # "34ABCI23" Türk plakası olamaz: 1/I karışmış.
    assert match("34ABCI23", ["34ABC123"]) == "34ABC123"
    # "34A8123" gerçek bir plaka olabilir (34 A 8123); 34AB123 sayılmaz.
    assert match("34A8123", ["34AB123"]) is None
    # Farklı rakam asla düzeltilmez.
    assert match("34ABC124", ["34ABC123"]) is None
    # İki aday varsa hiçbiri seçilmez.
    assert match("34ABI23", ["34AB123", "34A8123"]) is None


def test_expired_and_validation(store):
    store.add("34 ABC 123", last_day="2026-01-01")
    resident = store.residents()["34ABC123"]
    assert not resident.expired(date(2026, 1, 1))
    assert resident.expired(date(2026, 1, 2))
    with pytest.raises(ValueError):
        store.add("1")
    with pytest.raises(ValueError):
        store.add("34ABC123", last_day="yarın")


def test_csv_is_all_or_nothing(store):
    with pytest.raises(ValueError, match="3. satır"):
        store.import_csv("plaka,daire,ad,son_gun\n34ABC123,1,,\nx,2,,\n")
    assert store.residents() == {}
    assert store.import_csv("\ufeffplaka,daire\n34ABC123,1\n") == 1


def test_inside_and_purge(store, tmp_path):
    photo = tmp_path / "a.jpg"
    photo.write_bytes(b"x")
    store.log("34ABC123", "g", "giris", "acildi", photo=str(photo), at=1000)
    store.log("06KLM45", "g", "giris", "acildi", at=2000)
    store.log("06KLM45", "c", "cikis", "acildi", at=3000)
    store.log("35TR4096", "g", "giris", "kayitsiz", at=4000)
    assert [e.plate for e in store.inside()] == ["34ABC123"]
    assert store.purge(1, now=1500 + 86400) == 1
    assert not photo.exists()
    assert store.purge(0) == 0


def make_engine(store, fail=False, **kwargs):
    opened = []

    def open_gate():
        if fail:
            raise GateError("yok")
        opened.append(1)

    rules = Rules(min_reads=3, window=3, min_confidence=0.6, cooldown=30)
    return Engine(store, open_gate, "g", "giris", rules=rules, **kwargs), opened


GOOD = [Read("34ABC123", 0.9)]


def test_opens_after_enough_reads_and_only_once(store):
    store.add("34ABC123", flat="5")
    engine, opened = make_engine(store)
    assert engine.feed(GOOD, 0.0) == []
    assert engine.feed(GOOD, 0.2) == []
    assert engine.feed(GOOD, 0.4) == [("34ABC123", "acildi")]
    # Araç görüntüde kaldıkça tekrar açmaz.
    for second in range(1, 200):
        assert engine.feed(GOOD, float(second)) == []
    assert opened == [1]
    assert store.events()[0].flat == "5"
    # Gidip bekleme süresinden sonra dönerse açar.
    for now in (300.0, 300.2, 300.4):
        engine.feed(GOOD, now)
    assert opened == [1, 1]


def test_scattered_or_weak_reads_do_nothing(store):
    store.add("34ABC123")
    engine, opened = make_engine(store)
    for now in (0.0, 5.0, 10.0, 15.0):
        assert engine.feed(GOOD, now) == []
    for now in (20.0, 20.1, 20.2, 20.3):
        assert engine.feed([Read("34ABC123", 0.3)], now) == []
    assert opened == []


def test_unknown_and_expired_stay_closed(store):
    store.add("06KLM45", last_day="2026-01-01")
    engine, opened = make_engine(store)
    reads = [Read("34ZZ999", 0.9), Read("06KLM45", 0.9)]
    for now in (0.0, 0.1):
        engine.feed(reads, now, today=date(2026, 2, 1))
    result = engine.feed(reads, 0.2, today=date(2026, 2, 1))
    assert result == [("06KLM45", "suresi_dolmus"), ("34ZZ999", "kayitsiz")]
    assert opened == []


def test_open_for_all_and_relay_failure(store):
    engine, opened = make_engine(store, open_for_all=True)
    for now in (0.0, 0.1, 0.2):
        engine.feed(GOOD, now)
    assert opened == [1]
    store.add("34ABC123")
    failing, _ = make_engine(store, fail=True)
    results = [r for now in (0.0, 0.1, 0.2) for r in failing.feed(GOOD, now)]
    assert results == [("34ABC123", "role_hatasi")]
    # Kısa süre sonra yeniden dener.
    results = [r for now in (6.0, 6.1, 6.2) for r in failing.feed(GOOD, now)]
    assert results == [("34ABC123", "role_hatasi")]


def test_waiting_car_opens_as_soon_as_it_is_registered(store):
    engine, opened = make_engine(store)
    for step in range(10):
        engine.feed(GOOD, step / 5)
    assert opened == []
    store.add("34ABC123")  # görevli panelden ekledi, araç hâlâ kapıda
    results = [r for step in range(10, 20) for r in engine.feed(GOOD, step / 5)]
    assert results == [("34ABC123", "acildi")]
    assert opened == [1]


def test_relay_failure_retries_while_car_stays_in_view(store):
    store.add("34ABC123")
    engine, _ = make_engine(store, fail=True)
    results = [r for step in range(100) for r in engine.feed(GOOD, step / 5)]  # 20 sn
    assert 3 <= len(results) <= 4
    assert set(results) == {("34ABC123", "role_hatasi")}


def test_backup_round_trip_and_rotation(store, tmp_path):
    folder = tmp_path / "yedek"
    assert store.backup(folder, date(2026, 1, 1)) is None
    store.add("34ABC123", "5", "Şule, Ö.", "2027-01-01")
    for day in range(1, 21):
        store.backup(folder, date(2026, 1, day))
    files = sorted(p.name for p in folder.iterdir())
    assert len(files) == 14 and files[-1] == "sakinler-2026-01-20.csv"
    saved = store.residents()
    store.remove("34ABC123")
    store.import_csv((folder / files[-1]).read_text(encoding="utf-8-sig"))
    assert store.residents() == saved


def test_one_doubtful_letter_discards_the_read(store):
    store.add("34ABC123")
    engine, opened = make_engine(store)
    for step in range(10):
        engine.feed([Read("34ABC123", 0.95, weakest=0.5)], step / 5)
    assert opened == []
