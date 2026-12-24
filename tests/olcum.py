"""Zor koşullarda okuma oranını sentetik görüntülerle ölçer:  python tests/olcum.py

Her koşulda aynı 60 uydurma plaka kullanılır. "doğru": karede plaka doğru okundu.
"yanlış": güvenilir sayılan ama hatalı bir okuma çıktı. Gerçek kamera yerine geçmez;
değişiklikleri karşılaştırmak içindir.
"""

import random
import sys
from pathlib import Path

import cv2
import numpy as np
from scene import scene

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kapici.engine import Rules  # noqa: E402
from kapici.plates import normalize  # noqa: E402
from kapici.recognizer import Recognizer  # noqa: E402

LETTERS = "ABCDEFGHIJKLMNOPRSTUVYZ"
GREY = (90, 92, 96)


def random_plate(r):
    letters = r.choice([1, 2, 3])
    digits = r.choice({1: (4, 5), 2: (3, 4), 3: (2, 3)}[letters])
    return (f"{r.randint(1, 81):02d} {''.join(r.choice(LETTERS) for _ in range(letters))} "
            f"{''.join(str(r.randint(0, 9)) for _ in range(digits))}")


def angle(image, yaw, pitch):
    """Kameranın plakaya yandan ve yukarıdan bakması."""
    h, w = image.shape[:2]
    f = w * 1.2
    a, b = np.radians(yaw), np.radians(pitch)
    turn = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    tilt = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    camera = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]])
    corners = np.array([[-w / 2, -h / 2, 0], [w / 2, -h / 2, 0], [w / 2, h / 2, 0],
                        [-w / 2, h / 2, 0]])
    seen = (camera @ ((turn @ tilt @ corners.T).T + [0, 0, f]).T).T
    target = (seen[:, :2] / seen[:, 2:]).astype(np.float32)
    source = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    matrix = cv2.getPerspectiveTransform(source, target)
    return cv2.warpPerspective(image, matrix, (w, h), borderValue=GREY)


def night(image, light, noise, r):
    dim = image * light + np.random.default_rng(r.randrange(1 << 30)).normal(0, noise, image.shape)
    return np.clip(dim, 0, 255).astype(np.uint8)


def motion(image, length):
    kernel = np.zeros((length, length))
    kernel[length // 2] = 1 / length
    return cv2.filter2D(image, -1, kernel)


def rain(image, r):
    out = image.copy()
    for _ in range(900):
        x, y = r.randrange(960), r.randrange(640)
        cv2.line(out, (x, y), (x + 4, y + r.randint(10, 28)), (200, 200, 205), 1, cv2.LINE_AA)
    for _ in range(60):  # mercek ve plaka üstündeki damlalar
        x, y, size = r.randrange(300, 660), r.randrange(370, 480), r.randint(2, 6)
        drop = out[y - size:y + size, x - size:x + size]
        out[y - size:y + size, x - size:x + size] = cv2.GaussianBlur(drop, (7, 7), 3)
    return cv2.GaussianBlur(out, (3, 3), 0.8)


def far(image, scale):
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    out = np.full_like(image, GREY)
    h, w = small.shape[:2]
    top, left = (image.shape[0] - h) // 2, (image.shape[1] - w) // 2
    out[top:top + h, left:left + w] = small
    return out


def glare(image, r):
    y, x = np.mgrid[0:640, 0:960]
    spot = 230 * np.exp(-(((x - r.randint(350, 610)) / 45) ** 2 + ((y - 420) / 30) ** 2))
    return np.clip(image + spot[..., None], 0, 255).astype(np.uint8)


CONDITIONS = {
    "temiz": lambda f, r: f,
    "karanlık": lambda f, r: night(f, 0.12, 6, r),
    "çok karanlık": lambda f, r: night(f, 0.05, 7, r),
    "30 derece açı": lambda f, r: angle(f, r.choice([-30, 30]), 12),
    "50 derece açı": lambda f, r: angle(f, r.choice([-50, 50]), 20),
    "yağmur": rain,
    "hareket bulanıklığı": lambda f, r: motion(f, 15),
    "küçük plaka (120 px)": lambda f, r: far(f, 0.4),
    "küçük plaka (75 px)": lambda f, r: far(f, 0.25),
    "far parlaması": glare,
    "gece, hareket ve açı": lambda f, r: night(
        motion(angle(f, r.choice([-25, 25]), 10), 9), 0.15, 6, r),
}


def main():
    r = random.Random(1)
    plates = [random_plate(r) for _ in range(60)]
    base = [scene(p) for p in plates]
    recognizer, rules = Recognizer(), Rules()
    print(f"{'koşul':24} doğru yanlış")
    for name, change in CONDITIONS.items():
        right = wrong = 0
        for plate, image in zip(plates, base, strict=True):
            truth = normalize(plate)
            found = [normalize(x.text) for x in recognizer(change(image.copy(), r))
                     if rules.trusts(x)]
            right += truth in found
            wrong += any(x != truth for x in found)
        print(f"{name:24} {right / 60:5.0%} {wrong / 60:6.0%}", flush=True)


if __name__ == "__main__":
    main()
