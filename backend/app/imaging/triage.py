"""
Chest X-ray "AI second look" using TorchXRayVision (pretrained DenseNet-121 trained on several large
public chest X-ray datasets). It is a RESEARCH model: it is used here only to help the technician/queue
(flag a study for faster human review), never to diagnose and never shown to the patient as a result.
torch is imported lazily so the rest of the backend stays light (important on small hosting plans).
"""
import numpy as np
from PIL import Image

MODEL_NAME = "densenet121-res224-all"
FLAG_THRESHOLD = 0.5
_state: dict = {}


def available() -> bool:
    try:
        import torch, torchvision, torchxrayvision  # noqa: F401
        return True
    except Exception:
        return False


def _load():
    if "model" not in _state:
        import torchxrayvision as xrv
        m = xrv.models.DenseNet(weights=MODEL_NAME)
        m.eval()
        _state["model"] = m
    return _state["model"]


def run_triage(img: Image.Image) -> dict:
    import torch, torchvision, torchxrayvision as xrv
    model = _load()
    arr = np.asarray(img.convert("L"), dtype=np.float32)
    arr = xrv.datasets.normalize(arr, 255)[None, ...]
    arr = torchvision.transforms.Compose([xrv.datasets.XRayCenterCrop(), xrv.datasets.XRayResizer(224)])(arr)
    with torch.no_grad():
        out = model(torch.from_numpy(arr).unsqueeze(0))[0].numpy()
    scores = {name: float(v) for name, v in zip(model.pathologies, out) if name}
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    flagged = [n for n, p in ranked if p >= FLAG_THRESHOLD]
    return {
        "model": f"TorchXRayVision {MODEL_NAME}",
        "findings": [{"name": n, "probability": round(p, 3)} for n, p in ranked[:6]],
        "flagged": bool(flagged), "flag_reasons": flagged,
        "disclaimer": "Research-grade AI second look for prioritisation only. Not a diagnosis; not validated for clinical decisions.",
    }
