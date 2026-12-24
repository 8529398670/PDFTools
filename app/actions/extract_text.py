"""Save the text of a PDF as a plain text file (UTF-8), pages in order, read
as app/actions/text.py reads them. A PDF with no text in it, such as a scan,
fails with no_text. The browser twin is static/js/local/extract_text.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.pages import parse_pages, stem
from app.actions.pdf import open_pdf
from app.actions.text import PageReader

NAME = "extract_text"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"
    page_marks: Annotated[bool, Meta(description='Put a line such as "--- Page 3 ---" before each page.')] = True


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    target = context.work / "text.txt"
    found = 0
    with open_pdf(context.source) as pdf, target.open("w", encoding="utf-8", newline="\n") as writer:
        chosen = parse_pages(options.pages, len(pdf.pages))
        reader = PageReader()
        for done, index in enumerate(chosen, start=1):
            context.check()
            text = reader.text(pdf.pages[index])
            found += len(text)
            if done > 1:
                writer.write("\n")
            if options.page_marks:
                writer.write(f"--- Page {index + 1} ---\n")
            writer.write(text + "\n")
            context.progress(done / len(chosen) * 0.99, "")
    if not found:
        raise ActionError("no_text")
    name = f"{stem(context.source_name)}.txt"
    context.add_output(name, target, {"pages": len(chosen), "first_page": chosen[0] + 1, "last_page": chosen[-1] + 1, "title": ""})
    context.progress(1.0, name)
    return {"pages": len(chosen), "characters": found}


ACTION = Action(name=NAME, options=Options, run=run, makes_pdf=False)
