"""Small shared validators for free text that ends up on printed documents."""
import re
from typing import Annotated

from pydantic import AfterValidator

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean_line(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())                      # trims and collapses whitespace, newlines included
    if len(v) > 120:
        raise ValueError("Too long (120 characters at most).")
    if _CONTROL.search(v):
        raise ValueError("Contains characters that are not allowed.")
    return v or None


CleanLine = Annotated[str, AfterValidator(_clean_line)]
