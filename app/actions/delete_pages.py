"""Remove chosen pages from a PDF.

The rest of the document stays: its title, bookmarks and attachments. Links
to a removed page go with it. A bookmark to one stays in the outline but no
longer goes anywhere. The browser twin is static/js/local/delete_pages.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.cut import cut
from app.actions.pages import parse_chosen, stem
from app.actions.pdf import open_pdf

NAME = "delete_pages"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pages: Annotated[str, Meta(max_length=500, description='Which pages to remove, such as "1-3, 7, 10-". Required, and at least one page must be left.')] = ""


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    removed = set(parse_chosen(options.pages, page_count))
    kept = [page for page in range(page_count) if page not in removed]
    if not kept:
        raise ActionError("no_pages_left")
    context.check()
    target = context.work / "trimmed.pdf"
    cut(context.source, kept, target, keep_document=True)
    name = f"{stem(context.source_name)} - trimmed.pdf"
    context.add_output(name, target, {"pages": len(kept), "first_page": 1, "last_page": len(kept), "title": context.source_info.get("title", "")})
    context.progress(1.0, name)
    return {"pages": len(kept), "removed": len(removed)}


ACTION = Action(name=NAME, options=Options, run=run)
