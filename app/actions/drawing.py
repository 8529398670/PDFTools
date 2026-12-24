"""What the actions that change pages in place share: a page's box and turn,
matrices between the page as stored and as seen, content added around what a
page already draws, and saving the result under its name. The browser twin is
static/js/local/drawing.js.
"""
from __future__ import annotations

import re
from typing import Any

import pikepdf

from app.actions import ActionError, Context
from app.actions.pages import stem
from app.actions.text import STANDARD_WIDTHS

MM = 72 / 25.4
# Paper, upright, in points.
PAPER = {"a3": (841.89, 1190.551), "a4": (595.276, 841.89), "a5": (419.528, 595.276), "letter": (612.0, 792.0), "legal": (612.0, 1008.0)}
_WIDTHS = {font: dict(enumerate(map(int, STANDARD_WIDTHS[font].split()), start=32)) for font in ("Helvetica", "Helvetica-Bold")}
# The advance of a letter past ASCII, near enough for placing a line.
OTHER_WIDTH = 556


def inherited(page: Any, key: str) -> Any:
    """A page's own entry, or the one the page tree gives it."""
    node = page
    for _ in range(64):
        if node is None:
            return None
        value = node.get(key)
        if value is not None:
            return value
        node = node.get("/Parent")
    return None


def own_everything(page: Any) -> None:
    """Give a page the entries it inherits, so it can move or be copied."""
    for key in ("/Resources", "/MediaBox", "/CropBox", "/Rotate"):
        if key not in page:
            value = inherited(page, key)
            if value is not None:
                page[key] = value


def box_of(page: Any) -> tuple[float, float, float, float]:
    """The part of a page that shows: left, bottom, right, top."""
    box = inherited(page, "/CropBox") or inherited(page, "/MediaBox")
    values = [float(value) for value in box]
    return min(values[0], values[2]), min(values[1], values[3]), max(values[0], values[2]), max(values[1], values[3])


def turn_of(page: Any) -> int:
    return int(inherited(page, "/Rotate") or 0) // 90 % 4


def seen_size(page: Any) -> tuple[float, float]:
    x0, y0, x1, y1 = box_of(page)
    return (y1 - y0, x1 - x0) if turn_of(page) % 2 else (x1 - x0, y1 - y0)


def from_seen(page: Any) -> tuple[float, ...]:
    """The matrix from the page as the reader sees it, with 0,0 at its bottom
    left, to the page's own coordinates."""
    x0, y0, x1, y1 = box_of(page)
    return ((1, 0, 0, 1, x0, y0), (0, 1, -1, 0, x1, y0), (-1, 0, 0, -1, x1, y1), (0, -1, 1, 0, x0, y1))[turn_of(page)]


def to_seen(page: Any) -> tuple[float, ...]:
    """from_seen the other way."""
    x0, y0, x1, y1 = box_of(page)
    return ((1, 0, 0, 1, -x0, -y0), (0, -1, 1, 0, -y0, x1), (-1, 0, 0, -1, x1, y1), (0, 1, -1, 0, y1, -x0))[turn_of(page)]


def numbers(*values: float) -> str:
    return " ".join(f"{value:.3f}" for value in values)


def parts_of(page: Any) -> list[Any]:
    contents = page.get("/Contents")
    if contents is None:
        return []
    return list(contents) if isinstance(contents, pikepdf.Array) else [contents]


def wrap(pdf: pikepdf.Pdf, page: Any, before: str, after: str) -> None:
    """Draw before, then what the page draws with its state kept to itself,
    then after."""
    page["/Contents"] = pikepdf.Array([
        pdf.make_stream((before + "\nq\n").encode()), *parts_of(page), pdf.make_stream(("\nQ\n" + after).encode()),
    ])


def add_resource(page: Any, kind: str, name: str, value: Any) -> str:
    """Put value in the page's resources under a name not yet taken there,
    without touching a dictionary other pages share. Answers the name."""
    found = inherited(page, "/Resources")
    resources = pikepdf.Dictionary({key: found[key] for key in found.keys()}) if found is not None else pikepdf.Dictionary()
    old = resources.get(kind)
    group = pikepdf.Dictionary({key: old[key] for key in old.keys()}) if old is not None else pikepdf.Dictionary()
    number = 0
    while f"/{name}{number}" in group:
        number += 1
    group[f"/{name}{number}"] = value
    resources[kind] = group
    page["/Resources"] = resources
    return f"/{name}{number}"


def encode(text: str) -> bytes:
    """text in the one encoding the standard fonts have."""
    try:
        return re.sub(r"\s+", " ", text).strip().encode("cp1252")
    except UnicodeEncodeError:
        raise ActionError("letters") from None


def text_width(data: bytes, font: str) -> float:
    """How far data runs at size 1."""
    return sum(_WIDTHS[font].get(code, OTHER_WIDTH) for code in data) / 1000


def standard_font(pdf: pikepdf.Pdf, font: str) -> Any:
    return pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name("/" + font), Encoding=pikepdf.Name.WinAnsiEncoding))


def save(context: Context, pdf: pikepdf.Pdf, suffix: str) -> int:
    """Write pdf as "<source> - <suffix>.pdf" and hand it over. Answers its
    page count."""
    context.check()
    target = context.work / "changed.pdf"
    pdf.save(target, stream_decode_level=pikepdf.StreamDecodeLevel.none, object_stream_mode=pikepdf.ObjectStreamMode.preserve)
    return hand_over(context, target, len(pdf.pages), suffix)


def hand_over(context: Context, target: Any, page_count: int, suffix: str) -> int:
    name = f"{stem(context.source_name)} - {suffix}.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": context.source_info.get("title", "")})
    context.progress(1.0, name)
    return page_count
