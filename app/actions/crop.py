"""Trim the margins of pages, by setting each page's /CropBox: the part of it
readers show and print. What is trimmed is hidden, not erased.

Sides are as the page is seen, so a page turned with /Rotate is trimmed where
the reader sees its top. The browser twin is static/js/local/crop.js.
"""
from __future__ import annotations

from typing import Annotated, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.pages import parse_pages, stem
from app.actions.pdf import open_pdf

NAME = "crop"
POINTS = {"mm": 72 / 25.4, "in": 72.0, "pt": 1.0}
# What has to be left of a page, in points.
SMALLEST = 9.0

Margin = Annotated[float, Meta(ge=0, le=10_000)]


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    top: Annotated[Margin, Meta(description="How much to trim off the top.")] = 0
    right: Annotated[Margin, Meta(description="How much to trim off the right.")] = 0
    bottom: Annotated[Margin, Meta(description="How much to trim off the bottom.")] = 0
    left: Annotated[Margin, Meta(description="How much to trim off the left.")] = 0
    unit: Annotated[Literal["mm", "in", "pt"], Meta(description="What the four are in: millimetres, inches or points.")] = "mm"
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"


def cropped(box: list[float], turned: int, seen: tuple[float, float, float, float]) -> list[float]:
    """box less the margins seen (top, right, bottom, left, in points) on a
    page turned clockwise by turned degrees."""
    x0, x1 = sorted((box[0], box[2]))
    y0, y1 = sorted((box[1], box[3]))
    quarters = turned // 90 % 4
    top, right, bottom, left = (seen[(side + quarters) % 4] for side in range(4))
    result = [x0 + left, y0 + bottom, x1 - right, y1 - top]
    if result[2] - result[0] < SMALLEST or result[3] - result[1] < SMALLEST:
        raise ActionError("crop_too_much")
    return [round(value, 3) for value in result]


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    scale = POINTS[options.unit]
    seen = (options.top * scale, options.right * scale, options.bottom * scale, options.left * scale)
    if not any(seen):
        raise ActionError("margins_needed")
    target = context.work / "cropped.pdf"
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        chosen = parse_pages(options.pages, page_count)
        for done, index in enumerate(chosen, start=1):
            if done % 200 == 0:
                context.check()
                context.progress(done / len(chosen) * 0.5, "")
            page = pdf.pages[index]
            box = cropped([float(value) for value in page.cropbox], int(page.rotation), seen)
            page.obj.CropBox = pikepdf.Array(box)
        context.check()
        pdf.save(
            target,
            stream_decode_level=pikepdf.StreamDecodeLevel.none,
            object_stream_mode=pikepdf.ObjectStreamMode.preserve,
        )
    name = f"{stem(context.source_name)} - cropped.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": context.source_info.get("title", "")})
    context.progress(1.0, name)
    return {"pages": len(chosen)}


ACTION = Action(name=NAME, options=Options, run=run)
