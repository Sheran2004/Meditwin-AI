"""Tube label with a Code 128 barcode of the accession number."""
import io
from datetime import datetime
from html import escape

import barcode
from barcode.writer import SVGWriter


def label_svg(lab_name: str, patient_name: str, accession_no: str, panels: list[str], created_at: datetime | None) -> bytes:
    buf = io.BytesIO()
    barcode.get("code128", accession_no, writer=SVGWriter()).write(buf, {"module_height": 12.0, "font_size": 0, "text_distance": 0, "quiet_zone": 2.0, "write_text": False})
    inner = buf.getvalue().decode("utf-8")
    start = inner.index("<svg")
    bars = inner[inner.index(">", start) + 1: inner.rindex("</svg>")]
    when = (created_at or datetime.utcnow()).strftime("%d %b %Y")
    # A 60 x 34 mm label, so it prints at actual size.
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="60mm" height="34mm" viewBox="0 0 60 34" font-family="Arial, sans-serif">'
            f'<rect width="60" height="34" fill="white"/>'
            f'<text x="3" y="5" font-size="2.6" font-weight="700">{escape(lab_name[:34])}</text>'
            f'<text x="3" y="9.5" font-size="3.2" font-weight="700">{escape(patient_name[:30])}</text>'
            f'<text x="3" y="13.5" font-size="2.4">{escape(", ".join(panels)[:40])}  {when}</text>'
            f'<g transform="translate(3,15) scale(0.5,1)">{bars}</g>'
            f'<text x="30" y="31.5" text-anchor="middle" font-size="3" font-family="monospace" font-weight="700">{escape(accession_no)}</text></svg>').encode("utf-8")
