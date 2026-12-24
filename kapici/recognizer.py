"""fast-alpr ile görüntüden plaka okuma."""

import statistics

from .engine import Read

_OCR = "cct-s-v2-global-model"


class Recognizer:
    """Önce hızlı algılayıcı; hiçbir şey bulamazsa büyük girdili olan denenir.

    İkincisi küçük (uzaktaki) plakaları yakalar, birincisi karanlık ve yağmurda daha iyidir
    (ölçüm: tests/olcum.py).
    """

    def __init__(self):
        from fast_alpr import ALPR

        self._near = ALPR(detector_model="yolo-v9-t-384-license-plate-end2end",
                          ocr_model=_OCR, ocr_device="cpu")
        self._far = ALPR(detector_model="yolo-v9-t-640-license-plate-end2end",
                         ocr=self._near.ocr)

    def __call__(self, frame, wide: bool = True) -> list[Read]:
        """`wide=False`: boş karede ikinci algılayıcıyı atla (işlemciyi yormamak için)."""
        results = self._near.predict(frame)
        if not results and wide:
            results = self._far.predict(frame)
        reads = []
        for result in results:
            ocr = result.ocr
            if ocr is None or not ocr.text:
                continue
            scores = ocr.confidence
            if isinstance(scores, (int, float)):
                scores = [scores]
            # Listede metinden sonraki doldurma karakterlerinin olasılığı da var.
            used = [float(x) for x in scores[: len(ocr.text)]] or [0.0]
            box = result.detection.bounding_box
            reads.append(Read(ocr.text, statistics.fmean(used),
                              (box.x1, box.y1, box.x2, box.y2), min(used)))
        return reads
