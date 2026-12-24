"""Cut a PDF into files no bigger than a size, each holding as many pages as
fit.

How big some pages are as a file of their own is only known by writing them
(they share fonts and pictures), so each file is found by trying: a guess
from the size so far, then closing in between the most pages that fitted and
the fewest that did not. A single page bigger than the limit gets a file of
its own and is counted in over. The browser twin is
static/js/local/split_size.js, with the same search.
"""
from __future__ import annotations

from typing import Annotated

import msgspec
from msgspec import Meta

from app.actions import Action, Context
from app.actions.cut import cut
from app.actions.pages import stem
from app.actions.pdf import open_pdf
from app.actions.split_pages import file_name

NAME = "split_size"
# What the page shows sizes in (static/js/library.js Files.size).
MEGABYTE = 1024 * 1024
# How many guesses from the size measured before halving instead.
GUESSES = 3


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    max_mb: Annotated[float, Meta(ge=0.01, le=100_000, description="The most each file may be, in megabytes of 1,048,576 bytes.")] = 10


def next_try(low: int, high: int, tried: int, size: int, limit: int, tries: int) -> int:
    """How many pages to try next: low fitted, high did not, and the last
    try made a file of size bytes."""
    if tries >= GUESSES:
        return (low + high) // 2
    return max(low + 1, min(high - 1, tried * limit // max(size, 1)))


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    limit = int(options.max_mb * MEGABYTE)
    # Pages a file has held so far, to start the next search from.
    likely = max(1, page_count * limit // max(context.source.stat().st_size, 1))
    first = number = over = 0
    while first < page_count:
        number += 1
        left = page_count - first
        low, high = 0, left + 1
        count = min(likely, left)
        kept = context.work / f"{number:05d}-a.pdf"
        spare = context.work / f"{number:05d}-b.pdf"
        tries = 0
        while high - low > 1:
            context.check()
            cut(context.source, list(range(first, first + count)), spare)
            size = spare.stat().st_size
            tries += 1
            if size <= limit or count == 1:
                low = count
                kept, spare = spare, kept
                if size > limit:
                    over += 1
                    break
            else:
                high = count
            count = next_try(low, high, count, size, limit, tries)
        spare.unlink(missing_ok=True)
        last = first + low - 1
        name = file_name(stem(context.source_name), first, last, page_count)
        context.add_output(name, kept, {"pages": low, "first_page": first + 1, "last_page": last + 1, "title": ""})
        first, likely = last + 1, low
        context.progress(first / page_count, name)
    return {"files": number, "over": over}


ACTION = Action(name=NAME, options=Options, run=run)
