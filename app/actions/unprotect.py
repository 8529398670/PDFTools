"""Take the password off a PDF whose password is known: the same file, not
encrypted. A PDF that opens without one but limits what a reader may do needs
none here either. The browser twin is static/js/local/unprotect.js.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.pages import stem
from app.actions.pdf import NotAPDFError, open_pdf

NAME = "unprotect"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    password: Annotated[str, Meta(max_length=500, description="The PDF's password, either one. Empty for a PDF that opens without.")] = ""


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    target = context.work / "unlocked.pdf"
    try:
        pdf = open_pdf(context.source, options.password)
    except NotAPDFError as refusal:
        if str(refusal) == "password":
            raise ActionError("wrong_password" if options.password else "password_needed") from None
        raise
    with pdf:
        if not pdf.is_encrypted:
            raise ActionError("not_protected")
        page_count = len(pdf.pages)
        context.check()
        pdf.save(
            target,
            stream_decode_level=pikepdf.StreamDecodeLevel.none,
            object_stream_mode=pikepdf.ObjectStreamMode.preserve,
            encryption=False,
        )
    name = f"{stem(context.source_name)} - unlocked.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": ""})
    context.progress(1.0, name)
    return {"pages": page_count}


ACTION = Action(name=NAME, options=Options, run=run, accepts=("password",), secrets=("password",))
