"""
Technical image-quality check for radiograph-type images (PNG/JPEG/DICOM-converted).
Heuristic, deterministic (numpy only): exposure, contrast, sharpness, resolution. Its goal is to
help the technician decide on a *retake while the patient is still in the room* — fewer
repeat exposures means less radiation. Thresholds are starting points calibrated on a small
public chest X-ray sample; tune them on your own equipment.
"""
import io

import numpy as np
from PIL import Image

MAX_SIDE = 512

# thresholds (on a 0..1 grey scale after resizing the long side to 512 px)
MIN_BRIGHT_P99 = 0.45       # brightest 1% of pixels should reach at least this -> else underexposed
MAX_SATURATED = 0.20        # fraction of pixels >= 0.98 -> else overexposed / burnt out
MIN_DYN_RANGE = 0.30        # p99 - p1 -> else low contrast
MIN_SHARPNESS = 0.0004      # variance of Laplacian -> else blurry / motion
MIN_SIDE_PX = 500           # shorter side of the ORIGINAL image


def _to_gray_array(img: Image.Image) -> tuple[np.ndarray, tuple[int, int]]:
    orig_size = img.size
    g = img.convert("L")
    w, h = g.size
    scale = MAX_SIDE / max(w, h)
    if scale < 1:
        g = g.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    return np.asarray(g, dtype=np.float32) / 255.0, orig_size


def _laplacian_variance(a: np.ndarray) -> float:
    if a.shape[0] < 3 or a.shape[1] < 3:
        return 0.0
    lap = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    return float(lap.var())


def analyze_image(img: Image.Image) -> dict:
    a, (ow, oh) = _to_gray_array(img)
    p1, p99 = float(np.percentile(a, 1)), float(np.percentile(a, 99))
    metrics = {
        "width": ow, "height": oh,
        "mean": round(float(a.mean()), 3),
        "p1": round(p1, 3), "p99": round(p99, 3),
        "dynamic_range": round(p99 - p1, 3),
        "saturated_fraction": round(float((a >= 0.98).mean()), 3),
        "sharpness": round(_laplacian_variance(a), 5),
    }
    issues: list[dict] = []
    if min(ow, oh) < MIN_SIDE_PX:
        issues.append({"code": "low_resolution", "severity": "warn", "message": f"Low resolution ({ow}×{oh}px) — fine detail may be lost."})
    if metrics["p99"] < MIN_BRIGHT_P99:
        issues.append({"code": "underexposed", "severity": "retake", "message": "Image looks underexposed/too dark overall."})
    if metrics["saturated_fraction"] > MAX_SATURATED:
        issues.append({"code": "overexposed", "severity": "retake", "message": "Large burnt-out (pure white) areas — possible overexposure."})
    if metrics["dynamic_range"] < MIN_DYN_RANGE:
        issues.append({"code": "low_contrast", "severity": "retake", "message": "Low contrast — structures may be hard to distinguish."})
    if metrics["sharpness"] < MIN_SHARPNESS:
        issues.append({"code": "blurry", "severity": "retake", "message": "Image looks blurred (possible patient motion or focus problem)."})

    verdict = "consider_retake" if any(i["severity"] == "retake" for i in issues) else \
              "check" if issues else "acceptable"
    return {"verdict": verdict, "issues": issues, "metrics": metrics,
            "note": "Automated heuristic check — the technician makes the final retake decision."}


def analyze_bytes(data: bytes) -> dict:
    return analyze_image(Image.open(io.BytesIO(data)))
