"""Take out what a PDF carries that its pages do not show, before it is sent
to someone: who made it and with what, attached files, scripts, and, when
asked, comments. Older versions kept inside the file go too, since it is
written anew.

It does not look at what the pages themselves say, nor under black boxes:
text covered by one is still there. The browser twin is
static/js/local/clean.js.
"""
from __future__ import annotations

from typing import Annotated, Any

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import save
from app.actions.objects import dictionaries
from app.actions.pdf import open_pdf

NAME = "clean"
# Actions that run something: a script, or a program on the reader's computer.
RISKY = {"/JavaScript", "/Launch", "/Rendition", "/ImportData", "/SubmitForm"}


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    details: Annotated[bool, Meta(description="Title, author, dates, programs used, and what editing programs left behind.")] = True
    attachments: Annotated[bool, Meta(description="Files attached to it.")] = True
    scripts: Annotated[bool, Meta(description="Scripts, and actions that start programs or send data.")] = True
    comments: Annotated[bool, Meta(description="Comments, highlights, stamps and drawings added on top. Links and form fields stay.")] = False


def risky(action: Any) -> bool:
    if isinstance(action, pikepdf.Array):
        return any(risky(one) for one in action)
    return isinstance(action, pikepdf.Dictionary) and str(action.get("/S")) in RISKY


def drop(holder: Any, key: str) -> int:
    if key not in holder:
        return 0
    del holder[key]
    return 1


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    if not (options.details or options.attachments or options.scripts or options.comments):
        raise ActionError("nothing_chosen")
    removed = 0
    with open_pdf(context.source) as pdf:
        names = pdf.Root.get("/Names")
        if isinstance(names, pikepdf.Dictionary):
            removed += drop(names, "/EmbeddedFiles") if options.attachments else 0
            removed += drop(names, "/JavaScript") if options.scripts else 0
        for holder in list(dictionaries(pdf)):
            if options.details:
                if isinstance(holder.get("/Metadata"), pikepdf.Stream):
                    removed += drop(holder, "/Metadata")
                if isinstance(holder.get("/PieceInfo"), pikepdf.Dictionary):
                    removed += drop(holder, "/PieceInfo")
                if holder.get("/Type") == pikepdf.Name.Page:
                    removed += drop(holder, "/Thumb")
            if options.attachments and isinstance(holder.get("/AF"), pikepdf.Array):
                removed += drop(holder, "/AF")
            if options.scripts:
                if isinstance(holder.get("/AA"), pikepdf.Dictionary):
                    removed += drop(holder, "/AA")
                for key in ("/A", "/OpenAction", "/Next"):
                    if risky(holder.get(key)):
                        removed += drop(holder, key)
        if options.scripts and isinstance(pdf.Root.get("/AcroForm"), pikepdf.Dictionary):
            removed += drop(pdf.Root["/AcroForm"], "/XFA")
        gone = {"/FileAttachment"} if options.attachments else set()
        for page in pdf.pages:
            annots = page.obj.get("/Annots")
            if not isinstance(annots, pikepdf.Array):
                continue
            keep = [annot for annot in annots if not isinstance(annot, pikepdf.Dictionary) or not (
                str(annot.get("/Subtype")) in gone or (options.comments and str(annot.get("/Subtype")) not in ("/Link", "/Widget")))]
            if len(keep) != len(annots):
                removed += len(annots) - len(keep)
                page.obj["/Annots"] = pikepdf.Array(keep)
        if options.details and "/Info" in pdf.trailer:
            del pdf.trailer["/Info"]
            removed += 1
            context.source_info["title"] = ""
        return {"pages": save(context, pdf, "cleaned"), "removed": removed}


ACTION = Action(name=NAME, options=Options, run=run)
