"""Give a PDF bookmarks from a typed list, in place of any it has: one a
line, a page number and then the title, indented under the one it belongs to.

    1 Introduction
    5 Methods
      6 Participants
      8 Scanning

The browser twin is static/js/local/add_bookmarks.js.
"""
from __future__ import annotations

import re
from typing import Annotated

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import save
from app.actions.pdf import DEPTH_LIMIT, open_pdf

NAME = "add_bookmarks"
_LINE = re.compile(r"^([ \t]*)([0-9]{1,7})[ \t]+(\S.*)$")


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    outline: Annotated[str, Meta(max_length=100_000, description="One bookmark a line: a page number, a space, the title. Indent a line to put it under the one above.")] = ""


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        top: list[pikepdf.OutlineItem] = []
        # The bookmarks a line may go under, with how far each is indented.
        above: list[tuple[int, pikepdf.OutlineItem]] = []
        count = 0
        for line in options.outline.splitlines():
            if not line.strip():
                continue
            match = _LINE.match(line)
            if match is None:
                raise ActionError("bad_bookmarks")
            page = int(match.group(2))
            if not 1 <= page <= page_count:
                raise ActionError("bad_pages")
            indent = len(match.group(1).replace("\t", "    "))
            while above and above[-1][0] >= indent:
                above.pop()
            if len(above) >= DEPTH_LIMIT:
                raise ActionError("bad_bookmarks")
            item = pikepdf.OutlineItem(match.group(3).strip(), page - 1)
            (above[-1][1].children if above else top).append(item)
            above.append((indent, item))
            count += 1
        if not count:
            raise ActionError("bookmarks_needed")
        with pdf.open_outline() as outline:
            outline.root.clear()
            outline.root.extend(top)
        return {"pages": save(context, pdf, "bookmarked"), "bookmarks": count}


ACTION = Action(name=NAME, options=Options, run=run)
