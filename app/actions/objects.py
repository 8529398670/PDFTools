"""Going through everything a PDF holds, for clean and extract_attachments.
The browser twin is in static/js/local/drawing.js."""
from __future__ import annotations

from typing import Any, Iterator

import pikepdf


def dictionaries(pdf: pikepdf.Pdf) -> Iterator[Any]:
    """Every dictionary in the file, a stream's own included, in the order of
    the objects they are in."""
    def inside(value: Any, depth: int) -> Iterator[Any]:
        if depth > 100:
            return
        if isinstance(value, (pikepdf.Dictionary, pikepdf.Stream)):
            yield value
            children = [value.get(key) for key in sorted(value.keys())]
        elif isinstance(value, pikepdf.Array):
            children = list(value)
        else:
            return
        for child in children:
            if isinstance(child, pikepdf.Object) and not child.is_indirect:
                yield from inside(child, depth + 1)

    for value in sorted(pdf.objects, key=lambda one: one.objgen if isinstance(one, pikepdf.Object) else (0, 0)):
        yield from inside(value, 0)
