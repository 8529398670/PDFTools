"""Interleave the pages of two PDFs: one from the first, one from the second,
and so on. What the longer one has left goes at the end.

It is for paper scanned on both sides in two passes. The backs of a stack
turned over come out last page first, which reverse puts right. The browser
twin is static/js/local/alternate_mix.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, Context
from app.actions.cut import join
from app.actions.pages import stem
from app.actions.pdf import open_pdf

NAME = "alternate_mix"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    reverse: Annotated[bool, Meta(description="Take the second PDF from its last page to its first.")] = False


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    page_count = 0
    for source in context.sources:
        with open_pdf(source.path) as pdf:
            page_count += len(pdf.pages)
    context.check()
    first, second = context.sources
    target = context.work / "mixed.pdf"
    join([(first.path, "1-z"), (second.path, "z-1" if options.reverse else "1-z")], target, collate=True)
    name = f"{stem(context.source_name)} - mixed.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": ""})
    context.progress(1.0, name)
    return {"pages": page_count}


ACTION = Action(name=NAME, options=Options, run=run, several=(2, 2))
