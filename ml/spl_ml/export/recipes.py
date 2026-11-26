"""The models' input recipes and output decoding: moved to spl_recognizer.preprocess.

The recognizer service imports them from there (spec section 16), so the reports and the service run
the same code. This module only re-exports them, so that `spl_ml.export.recipes`, the name the
committed export report gives, still resolves.
"""

from spl_recognizer.preprocess import (
    Letterboxed,
    encoder_pixels,
    letterbox,
    nms_detections,
    plate_detections,
)

__all__ = ["Letterboxed", "encoder_pixels", "letterbox", "nms_detections", "plate_detections"]
