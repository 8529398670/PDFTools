"""Save the files attached to a PDF, whether to the document or as a pin on a
page. They come out as they were put in. The browser twin is
static/js/local/extract_attachments.js.
"""
from __future__ import annotations

import re
from typing import Any

import msgspec
import pikepdf

from app.actions import Action, ActionError, Context
from app.actions.objects import dictionaries
from app.actions.pdf import open_pdf

NAME = "extract_attachments"
NAME_MAX = 120


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pass


def file_name(said: str, number: int, taken: set[str]) -> str:
    """The name a file was attached under, safe to save as, and not one
    already used here."""
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]+', " ", re.split(r"[/\\]", said)[-1]).strip(" .")[-NAME_MAX:] or f"attachment {number}"
    before, dot, after = name.rpartition(".")
    unique, again = name, 2
    while unique.lower() in taken:
        unique = f"{before} ({again}){dot}{after}" if dot and before else f"{name} ({again})"
        again += 1
    taken.add(unique.lower())
    return unique


def run(context: Context, options: Options) -> dict[str, int]:  # noqa: ARG001 -- there is nothing to choose
    context.progress(0.0, "")
    seen: set[tuple[int, int]] = set()
    taken: set[str] = set()
    with open_pdf(context.source) as pdf:
        for holder in dictionaries(pdf):
            files: Any = holder.get("/EF")
            if not isinstance(files, pikepdf.Dictionary):
                continue
            stream = files.get("/UF", files.get("/F"))
            if not isinstance(stream, pikepdf.Stream) or stream.objgen in seen:
                continue
            context.check()
            seen.add(stream.objgen)
            try:
                data = stream.read_bytes()
            except pikepdf.PdfError:
                continue
            name = file_name(str(holder.get("/UF", holder.get("/F", ""))), len(seen), taken)
            target = context.work / f"attachment-{len(seen)}"
            target.write_bytes(data)
            context.add_output(name, target, {"pages": 0, "first_page": 0, "last_page": 0, "title": ""})
            context.progress(0.5, name)
    if not taken:
        raise ActionError("no_attachments")
    context.progress(1.0, "")
    return {"files": len(taken)}


ACTION = Action(name=NAME, options=Options, run=run, makes_pdf=False)
