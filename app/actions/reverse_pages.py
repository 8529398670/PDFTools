"""Put the pages of a PDF in the opposite order, for a stack scanned back to
front. Bookmarks and links still go to the pages they went to. The browser
twin is static/js/local/reverse_pages.js.
"""
from __future__ import annotations

import msgspec

from app.actions import Action, Context
from app.actions.cut import copy_pages
from app.actions.drawing import hand_over
from app.actions.pdf import open_pdf

NAME = "reverse_pages"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pass


def run(context: Context, options: Options) -> dict[str, int]:  # noqa: ARG001 -- there is nothing to choose
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    context.check()
    target = context.work / "reversed.pdf"
    copy_pages(context.source, "z-1", target, keep_document=True)
    return {"pages": hand_over(context, target, page_count, "reversed")}


ACTION = Action(name=NAME, options=Options, run=run)
