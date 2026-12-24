"""Build a PDF page by page from one or more PDFs: any pages, in any order,
each turned if wanted. The page (static/js/arrange.js) is where they are
dragged about; this takes the list it ends up with. The browser twin is
static/js/local/visual_combine.js.
"""
from __future__ import annotations

from typing import Annotated, Literal

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.cut import join, ranges
from app.actions.pages import stem
from app.actions.pdf import open_pdf

NAME = "visual_combine"
MAX_FILES = 100
MAX_PAGES = 20_000


class Pick(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    file: Annotated[int, Meta(ge=1, description="Which of the run's files, from 1.")]
    page: Annotated[int, Meta(ge=1, description="Which page of it, from 1.")]
    turn: Annotated[Literal[0, 90, 180, 270], Meta(description="How far to turn it, clockwise, in degrees.")] = 0


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pages: Annotated[list[Pick], Meta(max_length=MAX_PAGES, description="The new PDF's pages, in order. A page may be used more than once. Empty is every page of every file.")] = []


def runs_of(picks: list[Pick]) -> list[tuple[int, str]]:
    """The picks as (file, qpdf page range), pages that follow on together."""
    parts: list[list[int]] = []
    for pick in picks:
        if parts and parts[-1][0] == pick.file and pick.page == parts[-1][2] + 1:
            parts[-1][2] = pick.page
        else:
            parts.append([pick.file, pick.page, pick.page])
    return [(file, str(first) if first == last else f"{first}-{last}") for file, first, last in parts]


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    counts = []
    for source in context.sources:
        with open_pdf(source.path) as pdf:
            counts.append(len(pdf.pages))
    picks = options.pages or [Pick(file=file, page=page) for file, count in enumerate(counts, start=1) for page in range(1, count + 1)]
    if any(pick.file > len(counts) or pick.page > counts[pick.file - 1] for pick in picks):
        raise ActionError("bad_pages")
    turned: dict[int, list[int]] = {}
    for index, pick in enumerate(picks):
        if pick.turn:
            turned.setdefault(pick.turn, []).append(index)
    context.check()
    target = context.work / "combined.pdf"
    join([(context.sources[file - 1].path, pages) for file, pages in runs_of(picks)], target,
         turns={angle: ranges(pages) for angle, pages in turned.items()})
    name = f"{stem(context.source_name)} - combined.pdf"
    context.add_output(name, target, {"pages": len(picks), "first_page": 1, "last_page": len(picks), "title": ""})
    context.progress(1.0, name)
    return {"files": len(counts), "pages": len(picks)}


ACTION = Action(name=NAME, options=Options, run=run, several=(1, MAX_FILES))
