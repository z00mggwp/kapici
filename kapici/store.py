"""Sakin listesi ve giriş-çıkış kayıtları (SQLite)."""

import csv
import io
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .plates import normalize

_COLUMNS = "zaman, plaka, kamera, yon, karar, daire, foto, ad"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS sakinler (
    plaka TEXT PRIMARY KEY,
    daire TEXT NOT NULL DEFAULT '',
    ad TEXT NOT NULL DEFAULT '',
    son_gun TEXT NOT NULL DEFAULT ''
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


@dataclass(frozen=True)
class Resident:
    plate: str
    flat: str = ""
    name: str = ""
    last_day: str = ""  # YYYY-AA-GG; boşsa süresiz

    def expired(self, today: date) -> bool:
        return bool(self.last_day) and today > date.fromisoformat(self.last_day)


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

    def close(self) -> None:
        self._db.close()

    def _query(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    def add(self, plate: str, flat: str = "", name: str = "", last_day: str = "") -> str:
        plate = normalize(plate)
        if not 4 <= len(plate) <= 10:
            raise ValueError("Plaka 4 ile 10 harf/rakam arasında olmalı.")
        if last_day:
            last_day = date.fromisoformat(last_day).isoformat()
        self._query(
            "INSERT OR REPLACE INTO sakinler VALUES (?, ?, ?, ?)",
            (plate, flat.strip(), name.strip(), last_day),
        )
        return plate

    def remove(self, plate: str) -> bool:
        with self._lock, self._db:
            cur = self._db.execute("DELETE FROM sakinler WHERE plaka = ?", (normalize(plate),))
            return cur.rowcount > 0

    def residents(self) -> dict[str, Resident]:
        rows = self._query("SELECT * FROM sakinler ORDER BY daire, plaka")
        return {row[0]: Resident(*row) for row in rows}

    def import_csv(self, text: str) -> int:
        """Sütunlar: plaka,daire,ad,son_gun. Hatalı satır varsa hiçbiri eklenmez."""
        rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
        for number, row in enumerate(rows, start=2):
            plate = normalize(row.get("plaka") or "")
            try:
                if not 4 <= len(plate) <= 10:
                    raise ValueError("plaka geçersiz")
                if row.get("son_gun"):
                    date.fromisoformat(row["son_gun"])
            except ValueError as error:
                raise ValueError(f"{number}. satır: {error}") from None
        for row in rows:
            self.add(row["plaka"], row.get("daire") or "", row.get("ad") or "",
                     row.get("son_gun") or "")
        return len(rows)

    def export_csv(self) -> str:
        """Sakin listesi; `import_csv` ile geri yüklenebilir."""
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["plaka", "daire", "ad", "son_gun"])
        for r in self.residents().values():
            writer.writerow([r.plate, r.flat, r.name, r.last_day])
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
