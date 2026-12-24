"""Encrypt a PDF (AES-256) with a password to open it, and say what a reader
who opened it may do.

Permissions are asked of the reader's program, not enforced by the file: only
the opening password keeps anyone out. Lifting them takes the owner password;
when none is given, one is made up and thrown away. The browser twin is
static/js/local/protect.js.
"""
from __future__ import annotations

import secrets
from typing import Annotated

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.pages import stem
from app.actions.pdf import open_pdf

NAME = "protect"
# The most a password can be: PDF 2.0 reads 127 bytes of UTF-8.
PASSWORD_BYTES = 127

Password = Annotated[str, Meta(max_length=PASSWORD_BYTES)]


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    open_password: Annotated[Password, Meta(description="Asked for to open the PDF. Empty: anyone can open it.")] = ""
    owner_password: Annotated[Password, Meta(description="Lifts the limits below. Empty: a random one nobody knows. One of the two is required.")] = ""
    allow_print: Annotated[bool, Meta(description="Printing.")] = True
    allow_copy: Annotated[bool, Meta(description="Copying text and pictures.")] = True
    allow_edit: Annotated[bool, Meta(description="Changing pages, comments and form fields.")] = True


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    passwords = (options.open_password, options.owner_password)
    if not any(passwords):
        raise ActionError("password_needed")
    if any(len(password.encode()) > PASSWORD_BYTES for password in passwords):
        raise ActionError("password_too_long")
    if options.open_password == options.owner_password:
        # The opening password would then lift every limit.
        raise ActionError("passwords_same")
    allow = pikepdf.Permissions(
        accessibility=True,
        extract=options.allow_copy,
        modify_annotation=options.allow_edit,
        modify_assembly=options.allow_edit,
        modify_form=options.allow_edit,
        modify_other=options.allow_edit,
        print_lowres=options.allow_print,
        print_highres=options.allow_print,
    )
    target = context.work / "protected.pdf"
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        context.check()
        pdf.save(
            target,
            object_stream_mode=pikepdf.ObjectStreamMode.preserve,
            encryption=pikepdf.Encryption(user=options.open_password, owner=options.owner_password or secrets.token_urlsafe(32), R=6, allow=allow),
        )
    name = f"{stem(context.source_name)} - protected.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": context.source_info.get("title", "")})
    context.progress(1.0, name)
    return {"pages": page_count}


ACTION = Action(name=NAME, options=Options, run=run, secrets=("open_password", "owner_password"))
