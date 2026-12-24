"""Copy chosen pages into a new PDF, in the order they have in the source.

The new file stands alone: the source's bookmarks stay behind, and so do
links to pages that were not chosen. The browser twin is
static/js/local/extract_pages.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, Context
from app.actions.cut import cut
from app.actions.pages import parse_chosen, stem
from app.actions.pdf import open_pdf

NAME = "extract_pages"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pages: Annotated[str, Meta(max_length=500, description='Which pages to copy, such as "1-3, 7, 10-". Required.')] = ""


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        chosen = parse_chosen(options.pages, len(pdf.pages))
    context.check()
    target = context.work / "extracted.pdf"
    cut(context.source, chosen, target)
    name = f"{stem(context.source_name)} - extracted.pdf"
    context.add_output(name, target, {"pages": len(chosen), "first_page": chosen[0] + 1, "last_page": chosen[-1] + 1, "title": context.source_info.get("title", "")})
    context.progress(1.0, name)
    return {"pages": len(chosen)}


ACTION = Action(name=NAME, options=Options, run=run)
