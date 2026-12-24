"""Taking chosen pages out of a PDF into a new file, shared by every action
that cuts one up: split_bookmarks, split_pages, extract_pages, delete_pages.
The browser twins do the same through static/js/local/cut.js.

Pages are copied by qpdf's own page selection (QPDFJob), which streams page
data from the source as it writes. Copying pages with pikepdf's page list
instead held every stream it copied in memory: a 1.6 GB section took 1.7 GB.
"""
from __future__ import annotations

from pathlib import Path

import pikepdf


def ranges(pages: list[int]) -> str:
    """Pages from 0, in order, as qpdf's page ranges from 1: [0, 1, 2, 6] is
    "1-3,7"."""
    parts: list[list[int]] = []
    for page in pages:
        if parts and page == parts[-1][1] + 1:
            parts[-1][1] = page
        else:
            parts.append([page, page])
    return ",".join(str(first + 1) if first == last else f"{first + 1}-{last + 1}" for first, last in parts)


def copy_pages(source: Path, page_ranges: str, target: Path, keep_document: bool = False) -> None:
    """The pages of source that page_ranges names, into a new file at target.
    keep_document keeps what belongs to the whole document too: its title,
    bookmarks and attachments."""
    start = [str(source), "--pages", "."] if keep_document else ["--empty", "--pages", str(source)]
    pikepdf.Job(["pikepdf", *start, page_ranges, "--", str(target)]).run()


def cut(source: Path, pages: list[int], target: Path, keep_document: bool = False) -> None:
    """copy_pages, then without the links to pages that were left behind."""
    pages_only = target.with_suffix(".pages.pdf")
    copy_pages(source, ranges(pages), pages_only, keep_document)
    try:
        with pikepdf.open(pages_only) as part:
            drop_outside_links(part)
            part.save(
                target,
                stream_decode_level=pikepdf.StreamDecodeLevel.none,
                object_stream_mode=pikepdf.ObjectStreamMode.preserve,
            )
    finally:
        pages_only.unlink(missing_ok=True)


def drop_outside_links(part: pikepdf.Pdf) -> None:
    """A link to a page this file does not have would point at nothing so
    it is removed."""
    inside = {page.obj.objgen for page in part.pages}
    for page in part.pages:
        annots = page.obj.get("/Annots")
        if not isinstance(annots, pikepdf.Array):
            continue
        keep = pikepdf.Array()
        for annot in annots:
            if isinstance(annot, pikepdf.Dictionary) and annot.get("/Subtype") == pikepdf.Name.Link:
                target = annot.get("/Dest")
                action = annot.get("/A")
                if target is None and isinstance(action, pikepdf.Dictionary) and action.get("/S") == pikepdf.Name.GoTo:
                    target = action.get("/D")
                # qpdf turns a page it did not copy into null, so a target
                # that is null, or a page not in this file, goes.
                if isinstance(target, pikepdf.Array) and len(target):
                    first = target[0]
                    if first is None or (isinstance(first, pikepdf.Dictionary) and first.objgen not in inside):
                        continue
            keep.append(annot)
        if len(keep) != len(annots):
            page.obj.Annots = keep
