"""Set what a PDF says about itself: its title, author, subject and keywords.

A field left empty stays as it was, unless clear is set, which takes out
everything not given here. The same facts kept a second time as XMP are
dropped, so no reader shows the old ones. The browser twin is
static/js/local/edit_metadata.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import save
from app.actions.pdf import open_pdf

NAME = "edit_metadata"
FIELDS = {"title": "/Title", "author": "/Author", "subject": "/Subject", "keywords": "/Keywords"}

Field = Annotated[str, Meta(max_length=500)]


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    title: Annotated[Field, Meta(description="Its title. Empty leaves the one it has.")] = ""
    author: Annotated[Field, Meta(description="Who wrote it.")] = ""
    subject: Annotated[Field, Meta(description="What it is about.")] = ""
    keywords: Annotated[Field, Meta(description="Words to find it by, separated by commas.")] = ""
    clear: Annotated[bool, Meta(description="Take out every other detail: the fields left empty, dates, and the programs that made it.")] = False


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    given = {key: getattr(options, field).strip() for field, key in FIELDS.items() if getattr(options, field).strip()}
    if not given and not options.clear:
        raise ActionError("details_needed")
    with open_pdf(context.source) as pdf:
        info = pdf.docinfo
        if options.clear:
            for key in list(info.keys()):
                del info[key]
        for key, value in given.items():
            info[key] = value
        if "/Metadata" in pdf.Root:
            del pdf.Root["/Metadata"]
        context.source_info["title"] = str(info.get("/Title", ""))[:300]
        return {"pages": save(context, pdf, "details"), "set": len(given)}


ACTION = Action(name=NAME, options=Options, run=run)
