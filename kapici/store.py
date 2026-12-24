"""Sakin listesi ve giriş-çıkış kayıtları (SQLite)."""

import csv
import io
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .plates import normalize

_COLUMNS = "zaman, plaka, kamera, yon, karar, daire, foto, ad"
# Eski sürümlerin veritabanına sonradan eklenen sütunlar.
_ADDED = {"sakinler": ("gunler", "saat"), "kayitlar": ("ad",)}
_RESIDENT = "plaka, daire, ad, son_gun, gunler, saat"
_FIELDS = tuple(_RESIDENT.split(", "))
_SCHEMA = """
CREATE TABLE IF NOT EXISTS sakinler (
    plaka TEXT PRIMARY KEY,
    daire TEXT NOT NULL DEFAULT '',
    ad TEXT NOT NULL DEFAULT '',
    son_gun TEXT NOT NULL DEFAULT '',
    gunler TEXT NOT NULL DEFAULT '',
    saat TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS kayitlar (
    id INTEGER PRIMARY KEY,
    zaman REAL NOT NULL,
    plaka TEXT NOT NULL,
    kamera TEXT NOT NULL,
    yon TEXT NOT NULL,
    karar TEXT NOT NULL,
    daire TEXT NOT NULL DEFAULT '',
    foto TEXT NOT NULL DEFAULT '',
    ad TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ayarlar (anahtar TEXT PRIMARY KEY, deger TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kayit_zaman ON kayitlar (zaman);
"""


DAY_NAMES = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")


def _date(text: str) -> str:
    """'2027-01-15' ya da '15.01.2027' -> '2027-01-15'."""
    text = text.strip()
    if not text:
        return ""
    if "." in text:
        return datetime.strptime(text, "%d.%m.%Y").date().isoformat()
    return date.fromisoformat(text).isoformat()


def _days(text: str) -> str:
    """'1,3,5' ya da '135' -> '135' (1 = pazartesi). Yedisi de seçiliyse boş (her gün)."""
    found = text.replace(",", "").replace(" ", "")
    if any(c not in "1234567" for c in found):
        raise ValueError("Günler 1 (pazartesi) ile 7 (pazar) arasında olmalı.")
    days = "".join(sorted(set(found)))
    return "" if len(days) == 7 else days


def _hours(text: str) -> str:
    """'9:00 - 18:00' -> '09:00-18:00'. Bitiş başlangıçtan küçükse gece yarısını aşar."""
    text = text.replace(" ", "")
    if not text:
        return ""
    try:
        start, end = (datetime.strptime(part, "%H:%M").strftime("%H:%M")
                      for part in text.split("-"))
    except ValueError:
        raise ValueError("Saat aralığı 09:00-18:00 biçiminde olmalı.") from None
    if start == end:
        raise ValueError("Saat aralığının başı ve sonu aynı olamaz.")
    return f"{start}-{end}"


def _clean(plate: str, flat: str, name: str, last_day: str, days: str, hours: str) -> tuple:
    plate = normalize(plate)
    if not 4 <= len(plate) <= 10:
        raise ValueError("Plaka 4 ile 10 harf/rakam arasında olmalı.")
    return (plate, flat.strip(), name.strip(), _date(last_day), _days(days), _hours(hours))


@dataclass(frozen=True)
class Resident:
    plate: str
    flat: str = ""
    name: str = ""
    last_day: str = ""  # YYYY-AA-GG; boşsa süresiz
    days: str = ""  # "12345" = hafta içi; boşsa her gün
    hours: str = ""  # "09:00-18:00"; boşsa her saat

    def expired(self, today: date) -> bool:
        return bool(self.last_day) and today > date.fromisoformat(self.last_day)

    def refusal(self, now: datetime) -> str:
        """Şu an girebiliyorsa boş, değilse kayda geçecek karar."""
        if self.expired(now.date()):
            return "suresi_dolmus"
        day, clock = now.isoweekday(), now.strftime("%H:%M")
        if self.hours:
            start, end = self.hours.split("-")
            if start < end:
                inside = start <= clock < end
            else:  # gece yarısını aşan aralık; sabah kısmı bir önceki güne aittir
                inside = clock >= start or clock < end
                if clock < end:
                    day = 7 if day == 1 else day - 1
            if not inside:
                return "saat_disi"
        if self.days and str(day) not in self.days:
            return "saat_disi"
        return ""

    def schedule(self) -> str:
        """Paneldeki özet, ör. 'Pzt Çar 09:00-18:00'."""
        days = " ".join(DAY_NAMES[int(d) - 1] for d in self.days)
        return " ".join(part for part in (days, self.hours) if part)


@dataclass(frozen=True)
class Event:
    time: float
    plate: str
    camera: str
    direction: str
    decision: str
    flat: str
    photo: str
    name: str = ""


class Store:
    def __init__(self, path: str | Path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        with self._lock, self._db:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(_SCHEMA)
            for table, columns in _ADDED.items():
                have = {row[1] for row in self._db.execute(f"PRAGMA table_info({table})")}
                for column in columns:
                    if column not in have:
                        self._db.execute(
                            f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

    def close(self) -> None:
        self._db.close()

    def _query(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    def add(self, plate: str, flat: str = "", name: str = "", last_day: str = "",
            days: str = "", hours: str = "") -> str:
        row = _clean(plate, flat, name, last_day, days, hours)
        self._query(f"INSERT OR REPLACE INTO sakinler ({_RESIDENT}) VALUES (?, ?, ?, ?, ?, ?)",
                    row)
        return row[0]

    def remove(self, plate: str) -> bool:
        with self._lock, self._db:
            cur = self._db.execute("DELETE FROM sakinler WHERE plaka = ?", (normalize(plate),))
            return cur.rowcount > 0

    def residents(self) -> dict[str, Resident]:
        rows = self._query(f"SELECT {_RESIDENT} FROM sakinler ORDER BY daire, plaka")
        return {row[0]: Resident(*row) for row in rows}

    def import_csv(self, text: str) -> int:
        """Sütunlar: plaka,daire,ad,son_gun,gunler,saat (yalnızca plaka zorunlu).

        Ayraç virgül, noktalı virgül (Türkçe Excel) ya da sekme olabilir.
        Hatalı satır varsa hiçbiri eklenmez.
        """
        text = text.lstrip("\ufeff").strip()
        header = text.split("\n", 1)[0]
        delimiter = max(",;\t", key=header.count)
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        reader.fieldnames = [f.strip().lower() for f in reader.fieldnames or []]
        if "plaka" not in reader.fieldnames:
            raise ValueError("İlk satır sütun adları olmalı ve 'plaka' içermeli.")
        rows = []
        for number, row in enumerate(reader, start=2):
            try:
                rows.append(_clean(*(row.get(field) or "" for field in _FIELDS)))
            except ValueError as error:
                raise ValueError(f"{number}. satır: {error}") from None
        for row in rows:
            self.add(*row)
        return len(rows)

    def export_csv(self) -> str:
        """Sakin listesi; `import_csv` ile geri yüklenebilir."""
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(_FIELDS)
        for r in self.residents().values():
            writer.writerow([r.plate, r.flat, r.name, r.last_day, r.days, r.hours])
        return out.getvalue()

    def backup(self, folder: Path, today: date, keep: int = 14) -> Path | None:
        """Günlük sakin listesi yedeği. Liste boşsa eski yedeklere dokunmaz."""
        if not self.residents():
            return None
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"sakinler-{today.isoformat()}.csv"
        path.write_text(self.export_csv(), encoding="utf-8-sig", newline="")
        for old in sorted(folder.glob("sakinler-*.csv"))[:-keep]:
            old.unlink()
        return path

    def log(self, plate: str, camera: str, direction: str, decision: str,
            flat: str = "", photo: str = "", at: float | None = None,
            name: str = "") -> None:
        self._query(
            "INSERT INTO kayitlar (zaman, plaka, kamera, yon, karar, daire, foto, ad)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (time.time() if at is None else at, plate, camera, direction, decision, flat, photo,
             name),
        )

    def events(self, limit: int = 100, plate: str = "", search: str = "") -> list[Event]:
        """`search`: plakada (boşluksuz), dairede ya da adda geçen metin."""
        where, args = [], []
        if plate:
            where.append("plaka = ?")
            args.append(normalize(plate))
        if search.strip():
            clause = ["instr(daire, ?) > 0", "instr(ad, ?) > 0"]
            args += [search.strip(), search.strip()]
            if normalize(search):
                clause.append("instr(plaka, ?) > 0")
                args.append(normalize(search))
            where.append(f"({' OR '.join(clause)})")
        condition = f"WHERE {' AND '.join(where)}" if where else ""
        rows = self._query(
            f"SELECT {_COLUMNS} FROM kayitlar {condition} ORDER BY zaman DESC, id DESC LIMIT ?",
            (*args, limit),
        )
        return [Event(*row) for row in rows]

    def inside(self) -> list[Event]:
        """Son açılan geçişi giriş olan araçlar."""
        rows = self._query(
            f"SELECT {_COLUMNS} FROM kayitlar "
            "WHERE id IN (SELECT MAX(id) FROM kayitlar WHERE karar = 'acildi' "
            "AND plaka != '' GROUP BY plaka) AND yon = 'giris' ORDER BY zaman DESC"
        )
        return [Event(*row) for row in rows]

    def setting(self, key: str) -> str:
        rows = self._query("SELECT deger FROM ayarlar WHERE anahtar = ?", (key,))
        return rows[0][0] if rows else ""

    def set_setting(self, key: str, value: str) -> None:
        self._query("INSERT OR REPLACE INTO ayarlar VALUES (?, ?)", (key, value))

    def purge(self, days: int, now: float | None = None) -> int:
        """`days` günden eski kayıtları ve fotoğraflarını siler (0: hiç silme)."""
        if days <= 0:
            return 0
        limit = (time.time() if now is None else now) - days * 86400
        for (photo,) in self._query(
            "SELECT foto FROM kayitlar WHERE zaman < ? AND foto != ''", (limit,)
        ):
            Path(photo).unlink(missing_ok=True)
        with self._lock, self._db:
            return self._db.execute("DELETE FROM kayitlar WHERE zaman < ?", (limit,)).rowcount
