"""fast-alpr ile görüntüden plaka okuma."""

import statistics

from .engine import Read


class Recognizer:
    def __init__(self):
        from fast_alpr import ALPR

        self._alpr = ALPR(
            detector_model="yolo-v9-t-384-license-plate-end2end",
            ocr_model="cct-s-v2-global-model",
            ocr_device="cpu",
        )

    def __call__(self, frame) -> list[Read]:
        reads = []
        for result in self._alpr.predict(frame):
            ocr = result.ocr
            if ocr is None or not ocr.text:
                continue
            confidence = ocr.confidence
            if not isinstance(confidence, (int, float)):
                # Listede metinden sonraki doldurma karakterlerinin olasılığı da var.
                used = confidence[: len(ocr.text)]
                confidence = statistics.fmean(used) if used else 0.0
            box = result.detection.bounding_box
            reads.append(Read(ocr.text, float(confidence), (box.x1, box.y1, box.x2, box.y2)))
        return reads
