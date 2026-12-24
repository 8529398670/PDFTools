"""Print several pages on each sheet, in rows from the top left, and the
laying out that booklet.py shares.

Each page goes onto its sheet as a form, scaled, so its text stays text.
Links, comments and form fields do not come along, nor bookmarks: they belong
to pages that are no longer there. Flatten first to keep how comments and
fields look. The browser twin is static/js/local/n_up.js.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import MM, PAPER, box_of, inherited, numbers, parts_of, save, seen_size, to_seen
from app.actions.pdf import open_pdf

NAME = "n_up"
# Pages a sheet: across, down, and whether the sheet lies down.
GRIDS = {2: (2, 1, True), 4: (2, 2, False), 6: (3, 2, True), 8: (4, 2, True), 9: (3, 3, False), 16: (4, 4, False)}
SMALLEST = 9.0
# What of the document still means something once its pages are gone.
KEPT = ("/Type", "/Pages", "/Version", "/Extensions", "/Metadata", "/OCProperties", "/OutputIntents", "/Lang")


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    per_sheet: Annotated[Literal[2, 4, 6, 8, 9, 16], Meta(description="How many pages go on each sheet.")] = 2
    size: Annotated[Literal["a3", "a4", "a5", "letter", "legal"], Meta(description="The sheets' paper.")] = "a4"
    margin: Annotated[float, Meta(ge=0, le=50, description="White space around each page, in millimetres.")] = 5
    border: Annotated[bool, Meta(description="Draw a thin line around each page.")] = False


def as_form(pdf: pikepdf.Pdf, page: Any) -> Any:
    data = b"\n".join(part.read_bytes() for part in parts_of(page))
    resources = inherited(page, "/Resources")
    form = pdf.make_stream(data, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=pikepdf.Array(list(box_of(page))))
    form["/Resources"] = resources if resources is not None else pikepdf.Dictionary()
    if page.get("/Group") is not None:
        form["/Group"] = page["/Group"]
    return form


def lay_out(context: Context, pdf: pikepdf.Pdf, sheets: list[list[int | None]], paper: tuple[float, float], across: int, down: int,
            margin: float, border: bool) -> None:
    """Replace the document's pages with sheets, each a list of page numbers
    from 0 (None leaves a place empty)."""
    cell = (paper[0] / across, paper[1] / down)
    room = (cell[0] - 2 * margin, cell[1] - 2 * margin)
    if min(room) < SMALLEST:
        raise ActionError("margins_too_big")
    old = [page.obj for page in pdf.pages]
    made = []
    for done, sheet in enumerate(sheets, start=1):
        context.check()
        forms = pikepdf.Dictionary()
        content = []
        for place, number in enumerate(sheet):
            if number is None:
                continue
            page = old[number]
            width, height = seen_size(page)
            scale = min(room[0] / width, room[1] / height)
            x = place % across * cell[0] + (cell[0] - width * scale) / 2
            y = paper[1] - (place // across + 1) * cell[1] + (cell[1] - height * scale) / 2
            try:
                forms[f"/P{place}"] = as_form(pdf, page)
            except pikepdf.PdfError:
                raise ActionError("damaged") from None
            content.append(f"q {scale:.6f} 0 0 {scale:.6f} {numbers(x, y)} cm {numbers(*to_seen(page))} cm /P{place} Do Q")
            if border:
                content.append(f"q 0.5 w 0.5 G {numbers(x, y, width * scale, height * scale)} re S Q")
        made.append(pikepdf.Dictionary(
            Type=pikepdf.Name.Page, MediaBox=pikepdf.Array([0, 0, *paper]),
            Resources=pikepdf.Dictionary(XObject=forms), Contents=pdf.make_stream("\n".join(content).encode())))
        context.progress(done / len(sheets) * 0.8, "")
    for sheet_page in made:
        pdf.pages.append(pikepdf.Page(pdf.make_indirect(sheet_page)))
    del pdf.pages[:len(old)]
    for key in list(pdf.Root.keys()):
        if key not in KEPT:
            del pdf.Root[key]


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        across, down, lying = GRIDS[options.per_sheet]
        width, height = seen_size(pdf.pages[0].obj)
        if width > height:
            across, down, lying = down, across, not lying
        short, tall = PAPER[options.size]
        sheets: list[list[int | None]] = [list(range(at, min(at + options.per_sheet, page_count))) for at in range(0, page_count, options.per_sheet)]
        lay_out(context, pdf, sheets, (tall, short) if lying else (short, tall), across, down, options.margin * MM, options.border)
        return {"pages": page_count, "sheets": save(context, pdf, f"{options.per_sheet} per sheet")}


ACTION = Action(name=NAME, options=Options, run=run)
