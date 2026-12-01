"""
DICOM -> 8-bit preview image + *technical* metadata only.
Patient name / ID / birth date / institution tags are never read or stored: our own database
already links the study to the patient, and keeping PHI inside image files we pass around is a
needless privacy risk.
"""
import io

import numpy as np
from PIL import Image

SAFE_TAGS = ["Modality", "BodyPartExamined", "Rows", "Columns", "PhotometricInterpretation", "KVP", "ExposureInuAs",
             "Exposure", "XRayTubeCurrent", "ImageAndFluoroscopyAreaDoseProduct", "CTDIvol", "StudyDescription"]


def is_dicom(data: bytes) -> bool:
    return len(data) > 132 and data[128:132] == b"DICM"


def dicom_to_image(data: bytes) -> tuple[Image.Image, dict]:
    import pydicom
    ds = pydicom.dcmread(io.BytesIO(data), force=True)
    arr = ds.pixel_array.astype(np.float32)
    if arr.ndim > 2:                       # multi-frame / colour: take first frame/channel set
        arr = arr[0] if arr.shape[-1] not in (3, 4) else arr.mean(axis=-1)
    slope = float(getattr(ds, "RescaleSlope", 1) or 1)
    intercept = float(getattr(ds, "RescaleIntercept", 0) or 0)
    arr = arr * slope + intercept

    def _first(v):
        try:
            return float(v[0])
        except Exception:
            return float(v)

    wc, ww = getattr(ds, "WindowCenter", None), getattr(ds, "WindowWidth", None)
    if wc is not None and ww is not None:
        c, w = _first(wc), max(_first(ww), 1.0)
        lo, hi = c - w / 2, c + w / 2
    else:
        lo, hi = np.percentile(arr, 0.5), np.percentile(arr, 99.5)
    arr = np.clip((arr - lo) / max(hi - lo, 1e-6), 0, 1)
    if str(getattr(ds, "PhotometricInterpretation", "")) == "MONOCHROME1":
        arr = 1 - arr
    img = Image.fromarray((arr * 255).astype(np.uint8), mode="L")

    meta = {}
    for t in SAFE_TAGS:
        if hasattr(ds, t):
            v = getattr(ds, t)
            try:
                meta[t] = float(v) if t in ("KVP", "Exposure", "XRayTubeCurrent", "ExposureInuAs", "ImageAndFluoroscopyAreaDoseProduct", "CTDIvol") else str(v)
            except Exception:
                meta[t] = str(v)
    return img, meta
