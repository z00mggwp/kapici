"""Komut satırı."""

import argparse
import getpass
import logging
import logging.handlers
import os
import sys
import threading
import time
from datetime import date
from pathlib import Path

from . import __version__, config
from .auth import hash_password
from .camera import frames
from .engine import Engine
from .gate import Gate, GateError
from .live import Live
from .notify import CameraWatch, Notifier
from .plates import display, is_turkish
from .store import Store
from .web import DECISIONS, make_server

log = logging.getLogger("kapici")


def _photo_saver(folder: Path, frame):
    def save() -> str:
        import cv2

        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.monotonic_ns()}.jpg"
        ok, data = cv2.imencode(".jpg", frame)
        if not ok:
            raise OSError(f"{path} yazılamadı")
        path.write_bytes(data.tobytes())  # imwrite, Windows'ta Türkçe yollarda başarısız olur
        return str(path)

    return save


def _crop(frame, area):
    if area is None:
        return frame
    height, width = frame.shape[:2]
    left, top, right, bottom = area
    return frame[int(top * height):int(bottom * height), int(left * width):int(right * width)]


def _journal(path: Path, keep_days: int) -> logging.Handler:
    """Günde bir dosya; plakalar içerdiği için kayıtlarla aynı süre saklanır."""
    handler = logging.handlers.TimedRotatingFileHandler(
        path, when="midnight", backupCount=keep_days if keep_days > 0 else 30, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    return handler


def run(settings: config.Config, recognizer=None, stop: threading.Event | None = None) -> None:
    if not settings.cameras:
        raise ValueError("Ayar dosyasında hiç [[kamera]] yok.")
    if recognizer is None:
        from .recognizer import Recognizer

        recognizer = Recognizer()
    stop = stop or threading.Event()
    notifier = Notifier(settings.notify_url, settings.notify_kinds)
    store = Store(settings.database)

    def housekeeping() -> None:
        store.purge(settings.keep_days)
        if settings.backup_dir:
            try:
                store.backup(settings.backup_dir, date.today())
            except OSError as error:
                log.error("Yedek alınamadı: %s", error)

    housekeeping()
    model_lock = threading.Lock()

    gates = {camera.name: (Gate(camera.gate), camera.direction) for camera in settings.cameras}
    password = os.environ.get("KAPICI_SIFRE") or settings.web_password
    live = Live(store, {c.name: c.direction for c in settings.cameras}, settings.rules)
    server = make_server(store, gates, settings.web_host, settings.web_port, password, live)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("Panel: http://%s:%s", settings.web_host, server.server_address[1])

    def report(camera: str):
        def on_decision(plate: str, decision: str) -> None:
            if decision == "role_hatasi":
                notifier.send("role", camera, f"Kapıcı: {camera} kapısının rölesine ulaşılamıyor.")
            elif decision == "kayitsiz":
                notifier.send("kayitsiz", plate,
                              f"Kapıcı: {camera} kapısında kayıtsız araç {display(plate)}.")
            elif decision == "acildi":
                notifier.forget("role", camera)

        return on_decision

    def watch(camera: config.Camera) -> None:
        engine = Engine(store, gates[camera.name][0].open, camera.name, camera.direction,
                        camera.open_for_all, settings.rules,
                        report(camera.name))
        stream = frames(camera.source, settings.fps, stop)
        for number, (now, frame) in enumerate(stream):
            try:
                view = _crop(frame, camera.crop)
                with model_lock:
                    reads = recognizer(view, wide=number % 2 == 0)
                live.update(camera.name, view, reads)
                photo = _photo_saver(settings.photo_dir, view) if settings.photo_dir else None
                engine.feed(reads, now, photo)
            except Exception:  # tek bir bozuk kare sistemi durdurmasın
                log.exception("Kare işlenemedi")

    threads = [threading.Thread(target=watch, args=(c,), daemon=True) for c in settings.cameras]
    for thread in threads:
        thread.start()
    last_purge = time.monotonic()
    health = CameraWatch(notifier, list(live.cameras), now=last_purge)
    try:
        while any(thread.is_alive() for thread in threads) and not stop.is_set():
            stop.wait(0.5)
            health.check(live.online, time.monotonic())
            if time.monotonic() - last_purge > 3600:
                housekeeping()
                last_purge = time.monotonic()
    finally:
        stop.set()
        housekeeping()  # o gün eklenenler de yedeğe girsin
        for thread in threads:
            thread.join(timeout=5)
        server.shutdown()
        server.server_close()
        notifier.flush()
        store.close()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kapici", description="Plaka tanımayla kapı açma.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-c", "--ayar", default="kapici.toml", help="ayar dosyası")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("calistir", help="kameraları izle, paneli aç")
    add = sub.add_parser("ekle", help="araç kaydet")
    add.add_argument("plaka")
    add.add_argument("--daire", default="")
    add.add_argument("--ad", default="")
    add.add_argument("--son-gun", default="", help="misafir için, YYYY-AA-GG")
    add.add_argument("--gunler", default="", help="ör. 12345 = hafta içi (1 pazartesi)")
    add.add_argument("--saat", default="", help="ör. 09:00-18:00")
    remove = sub.add_parser("sil", help="araç kaydını sil")
    remove.add_argument("plaka")
    sub.add_parser("liste", help="kayıtlı araçlar")
    bulk = sub.add_parser("ice-aktar", help="CSV'den sakin listesi yükle")
    bulk.add_argument("dosya")
    history = sub.add_parser("kayitlar", help="giriş-çıkış geçmişi")
    history.add_argument("--plaka", default="")
    history.add_argument("-n", type=int, default=30)
    read = sub.add_parser("oku", help="fotoğraftaki plakayı oku (deneme)")
    read.add_argument("foto")
    sub.add_parser("kamera", help="sorularla kamerayı bağla (dosya düzenlemeden)")
    sub.add_parser("kontrol", help="kurulumu denetle (kapıyı açmaz)")
    demo = sub.add_parser("demo", help="kamerasız deneme (uydurma araçlar, şifre: demo)")
    demo.add_argument("--port", type=int, default=8450)
    sub.add_parser("sifre", help="panel yönetici şifresini belirle ya da değiştir")
    sub.add_parser("bildirim-test", help="bildirim adresine deneme iletisi gönder")
    test = sub.add_parser("kapi-test", help="kamera tanımındaki kapıya sinyal gönder")
    test.add_argument("kamera")
    return parser


def _utf8_output() -> None:
    """Windows'ta çıktı dosyaya ya da boruya giderken Türkçe harfler programı düşürmesin."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        if args.command == "oku":
            import cv2
            import numpy as np

            from .recognizer import Recognizer

            data = np.frombuffer(Path(args.foto).read_bytes(), np.uint8)
            image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
            if image is None:
                raise ValueError(f"Fotoğraf açılamadı: {args.foto}")
            reads = Recognizer()(image)
            for item in reads:
                kind = "Türk plakası" if is_turkish(item.text) else "biçim tanınmadı"
                print(f"{item.text}  güven %{item.confidence * 100:.0f}  ({kind})")
            if not reads:
                print("Plaka bulunamadı.")
            return 0 if reads else 1

        if args.command == "demo":
            from .demo import settings as demo_settings

            log.info("Deneme modu: panel http://127.0.0.1:%s, şifre: demo", args.port)
            run(demo_settings(args.port))
            return 0

        if args.command == "kamera":  # ayar dosyası henüz yoksa da çalışır
            from .wizard import setup

            return 0 if setup(Path(args.ayar)) else 1

        settings = config.load(args.ayar)
        if args.command == "calistir":
            journal = _journal(settings.log_file, settings.keep_days) if settings.log_file else None
            if journal:
                logging.getLogger().addHandler(journal)
                log.setLevel(logging.INFO)
            try:
                run(settings)
            except Exception:
                log.exception("Kapıcı durdu")  # pencere kapanırsa neden dosyada kalsın
                raise
            finally:
                if journal:
                    logging.getLogger().removeHandler(journal)
                    journal.close()
            return 0
        if args.command == "kontrol":
            from .check import check
            from .recognizer import Recognizer

            folder = Path(args.ayar).resolve().parent
            return 0 if check(settings, Recognizer(), folder) else 1
        if args.command == "bildirim-test":
            if not settings.notify_url:
                raise ValueError("Ayar dosyasında [bildirim] adres boş.")
            notifier = Notifier(settings.notify_url, ("kamera",))
            notifier.send("kamera", "test", "Kapıcı: deneme bildirimi.")
            notifier.flush(10)
            print("Gönderildi. Telefona gelmediyse yukarıdaki uyarıya bakın.")
            return 0
        if args.command == "kapi-test":
            chosen = [c for c in settings.cameras if c.name == args.kamera]
            if not chosen:
                raise ValueError(f"'{args.kamera}' adlı kamera yok.")
            Gate(chosen[0].gate).open()
            print("Sinyal gönderildi.")
            return 0

        store = Store(settings.database)
        if args.command == "sifre":
            first = getpass.getpass("Yeni şifre: ")
            if first != getpass.getpass("Tekrar: "):
                raise ValueError("Şifreler aynı değil.")
            store.set_setting("sifre", hash_password(first))
            print("Şifre kaydedildi.")
        elif args.command == "ekle":
            print(store.add(args.plaka, args.daire, args.ad, args.son_gun, args.gunler, args.saat),
                  "kaydedildi.")
        elif args.command == "sil":
            if not store.remove(args.plaka):
                print("Bulunamadı.")
                return 1
            print("Silindi.")
        elif args.command == "liste":
            for r in store.residents().values():
                print(f"{r.plate:11} daire {r.flat or '-':6} {r.name} {r.last_day} "
                      f"{r.schedule()}".rstrip())
        elif args.command == "ice-aktar":
            count = store.import_csv(Path(args.dosya).read_text(encoding="utf-8-sig"))
            print(count, "araç yüklendi.")
        elif args.command == "kayitlar":
            for e in store.events(args.n, args.plaka):
                when = time.strftime("%d.%m %H:%M:%S", time.localtime(e.time))
                print(f"{when}  {e.plate or '-':11} {e.direction:6} {e.camera:8} "
                      f"{DECISIONS.get(e.decision, e.decision)}")
        return 0
    except (KeyboardInterrupt, EOFError):
        return 0
    except (OSError, ValueError, GateError) as error:
        print(f"Hata: {error}", file=sys.stderr)
        return 2
