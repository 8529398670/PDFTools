"""Order a PDF's insides so a browser can show the first page before the rest
has arrived ("fast web view"). Nothing it shows changes. The browser twin is
static/js/local/linearize.js.
"""
from __future__ import annotations

import msgspec
import pikepdf

from app.actions import Action, Context
from app.actions.drawing import hand_over
from app.actions.pdf import open_pdf

NAME = "linearize"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pass


def run(context: Context, options: Options) -> dict[str, int]:  # noqa: ARG001 -- there is nothing to choose
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    context.check()
    target = context.work / "web.pdf"
    pikepdf.Job(["pikepdf", str(context.source), "--linearize", str(target)]).run()
    return {"pages": hand_over(context, target, page_count, "fast web view")}


ACTION = Action(name=NAME, options=Options, run=run)
