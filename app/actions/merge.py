"""Join several PDFs into one, in the order given.

With bookmarks, the new file gets one bookmark per source, named after it,
with the source's own bookmarks under it. A link inside a source that names
its target rather than pointing at the page is lost, since names belong to
the document they came from. The browser twin is static/js/local/merge.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, Context
from app.actions.cut import join
from app.actions.pages import stem
from app.actions.pdf import Mark, open_pdf, outline_marks

NAME = "merge"
MAX_FILES = 500


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    bookmarks: Annotated[bool, Meta(description="Give the new file a bookmark per PDF, with that PDF's own bookmarks under it.")] = True


def _first_page(mark: Mark) -> int | None:
    """Where a bookmark goes, or where the first under it does."""
    if mark.page is not None:
        return mark.page
    return next((page for page in map(_first_page, mark.children) if page is not None), None)


def _items(marks: list[Mark], offset: int) -> list[pikepdf.OutlineItem]:
    items = []
    for mark in marks:
        page = _first_page(mark)
        if page is None:
            continue
        item = pikepdf.OutlineItem(mark.title, page + offset)
        item.children.extend(_items(mark.children, offset))
        items.append(item)
    return items


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    outline: list[pikepdf.OutlineItem] = []
    page_count = 0
    for source in context.sources:
        context.check()
        with open_pdf(source.path) as pdf:
            if options.bookmarks and len(pdf.pages):
                item = pikepdf.OutlineItem(stem(source.name), page_count)
                item.children.extend(_items(outline_marks(pdf), page_count))
                outline.append(item)
            page_count += len(pdf.pages)

    def write_outline(pdf: pikepdf.Pdf) -> None:
        with pdf.open_outline() as written:
            written.root.extend(outline)

    context.progress(0.1, "")
    target = context.work / "merged.pdf"
    join([(source.path, "1-z") for source in context.sources], target, bookmarks=write_outline if outline else None)
    name = f"{stem(context.source_name)} - merged.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": ""})
    context.progress(1.0, name)
    return {"files": len(context.sources), "pages": page_count}


ACTION = Action(name=NAME, options=Options, run=run, several=(2, MAX_FILES))
