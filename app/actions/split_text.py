"""Start a new file at each page where some text appears, such as "Invoice
number" or "Chapter". Pages before the first such page make a file of their
own, so none is lost.

The text is read as extract_text reads it. Spaces are ignored on both sides,
since many PDFs place words apart without any. The browser twin is
static/js/local/split_text.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.cut import cut
from app.actions.pages import stem
from app.actions.pdf import open_pdf
from app.actions.split_pages import file_name
from app.actions.text import PageReader
from app.actions.watermarks.textmap import normalize

NAME = "split_text"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    text: Annotated[str, Meta(max_length=500, description="The text that starts a new file. Required. Spaces do not matter.")] = ""
    match_case: Annotated[bool, Meta(description="Tell capital letters from small ones.")] = False


def bare_text(text: str, match_case: bool) -> str:
    joined = "".join(normalize(text).split())
    return joined if match_case else joined.lower()


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    wanted = bare_text(options.text, options.match_case)
    if not wanted:
        raise ActionError("text_needed")
    found = []
    any_text = False
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        reader = PageReader()
        for index, page in enumerate(pdf.pages):
            context.check()
            text = bare_text(reader.text(page), options.match_case)
            any_text = any_text or bool(text)
            if wanted in text:
                found.append(index)
            context.progress(0.5 * (index + 1) / page_count, "")
    if not found:
        raise ActionError("text_not_found" if any_text else "no_text")
    starts = sorted({0, *found})
    for number, (first, after) in enumerate(zip(starts, [*starts[1:], page_count]), start=1):
        context.check()
        name = file_name(stem(context.source_name), first, after - 1, page_count)
        target = context.work / f"{number:05d}.pdf"
        cut(context.source, list(range(first, after)), target)
        context.add_output(name, target, {"pages": after - first, "first_page": first + 1, "last_page": after, "title": ""})
        context.progress(0.5 + 0.5 * after / page_count, name)
    return {"files": len(starts), "found": len(found)}


ACTION = Action(name=NAME, options=Options, run=run)
