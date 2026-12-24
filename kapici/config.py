"""kapici.toml ayar dosyası."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .engine import Rules


@dataclass
class Camera:
    name: str
    source: str
    direction: str
    open_for_all: bool
    crop: tuple[float, float, float, float] | None
    gate: dict


@dataclass
class Config:
    database: Path
    cameras: list[Camera] = field(default_factory=list)
    rules: Rules = field(default_factory=Rules)
    fps: float = 5.0
    keep_days: int = 30
    photo_dir: Path | None = None
    backup_dir: Path | None = None
    web_host: str = "127.0.0.1"
    web_port: int = 8450
    web_password: str = ""
    notify_url: str = ""
    notify_kinds: tuple[str, ...] = ("kamera", "role")
    log_file: Path | None = None


def _only(table: dict, allowed: set[str], where: str) -> None:
    unknown = set(table) - allowed
    if unknown:
        raise ValueError(f"{where} içinde bilinmeyen ayar: {', '.join(sorted(unknown))}")


def load(path: str | Path) -> Config:
    path = Path(path)
    # utf-8-sig: Not Defteri dosyanın başına görünmez bir işaret (BOM) koyabiliyor.
    data = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    _only(data, {"genel", "panel", "kapi", "kamera", "bildirim"}, "Dosya")
    general, web = data.get("genel", {}), data.get("panel", {})
    gates = data.get("kapi", {})
    _only(general, {"veritabani", "en_az_okuma", "pencere", "en_dusuk_guven", "en_dusuk_harf",
                    "bekleme", "kare_hizi", "kayit_gunu", "foto_klasoru",
                    "yedek_klasoru", "gunluk"}, "[genel]")
    _only(web, {"adres", "port", "sifre"}, "[panel]")
    notify = data.get("bildirim", {})
    _only(notify, {"adres", "olaylar"}, "[bildirim]")
    base = path.resolve().parent
    defaults = Rules()

    cameras = []
    for item in data.get("kamera", []):
        _only(item, {"ad", "kaynak", "yon", "kapi", "herkese_ac", "alan"}, "[[kamera]]")
        direction = item.get("yon", "giris")
        if direction not in ("giris", "cikis"):
            raise ValueError("yon 'giris' ya da 'cikis' olmalı.")
        gate_name = item.get("kapi", "")
        if gate_name not in gates:
            raise ValueError(f"[kapi.{gate_name}] tanımlı değil.")
        _only(gates[gate_name], {"tur", "adres", "kanal", "sure", "sifre"}, f"[kapi.{gate_name}]")
        crop = item.get("alan")
        if crop is not None:
            if len(crop) != 4 or not (0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1):
                raise ValueError("alan = [sol, üst, sağ, alt] ve 0 ile 1 arasında olmalı.")
            crop = tuple(float(v) for v in crop)
        cameras.append(Camera(item.get("ad", direction), str(item["kaynak"]), direction,
                              bool(item.get("herkese_ac", False)), crop, gates[gate_name]))

    names = [camera.name for camera in cameras]
    if len(names) != len(set(names)):
        raise ValueError("Her [[kamera]] için farklı bir 'ad' verin.")
    photos = general.get("foto_klasoru", "")
    backups = general.get("yedek_klasoru", "yedek")
    journal = general.get("gunluk", "kapici.log")
    return Config(
        database=base / general.get("veritabani", "kapici.db"),
        cameras=cameras,
        rules=Rules(
            min_reads=int(general.get("en_az_okuma", defaults.min_reads)),
            window=float(general.get("pencere", defaults.window)),
            min_confidence=float(general.get("en_dusuk_guven", defaults.min_confidence)),
            cooldown=float(general.get("bekleme", defaults.cooldown)),
            min_char=float(general.get("en_dusuk_harf", defaults.min_char)),
        ),
        fps=float(general.get("kare_hizi", 5)),
        keep_days=int(general.get("kayit_gunu", 30)),
        photo_dir=base / photos if photos else None,
        backup_dir=base / backups if backups else None,
        web_host=web.get("adres", "127.0.0.1"),
        web_port=int(web.get("port", 8450)),
        web_password=str(web.get("sifre", "")),
        notify_url=str(notify.get("adres", "")),
        notify_kinds=tuple(notify.get("olaylar", ("kamera", "role"))),
        log_file=base / journal if journal else None,
    )
