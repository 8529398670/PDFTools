"""Make comments, stamps, signatures' looks and filled form fields part of the
page, so they print everywhere and can no longer be changed. Links stay. It
is qpdf's own flattening, the same in the browser twin
(static/js/local/flatten.js).
"""
from __future__ import annotations

import msgspec
import pikepdf

from app.actions import Action, Context
from app.actions.drawing import hand_over
from app.actions.pdf import open_pdf

NAME = "flatten"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pass


def run(context: Context, options: Options) -> dict[str, int]:  # noqa: ARG001 -- there is nothing to choose
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    context.check()
    target = context.work / "flat.pdf"
    pikepdf.Job(["pikepdf", str(context.source), "--generate-appearances", "--flatten-annotations=all", str(target)]).run()
    return {"pages": hand_over(context, target, page_count, "flattened")}


ACTION = Action(name=NAME, options=Options, run=run)
