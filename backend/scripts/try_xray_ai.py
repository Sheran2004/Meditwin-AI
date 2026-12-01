"""
Smoke test for the optional AI chest X-ray second look. Run it where torch + torchxrayvision are installed
(the Docker backend image has them):

    docker compose exec backend python scripts/try_xray_ai.py /path/to/chest_xray.png

First run downloads the pretrained weights (~30 MB) from the TorchXRayVision GitHub releases, so it needs internet.
It prints the top findings. Use a few known-normal and known-abnormal public chest X-rays to sanity-check it before
you demo it, and treat the output as a research-grade prioritisation aid, never a diagnosis.
"""
import json
import sys

from PIL import Image

from app.imaging import triage

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/try_xray_ai.py <image.png|jpg>")
    if not triage.available():
        sys.exit("torch / torchxrayvision are not installed in this environment.")
    print(json.dumps(triage.run_triage(Image.open(sys.argv[1])), indent=2))
