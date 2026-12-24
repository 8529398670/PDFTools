"""Draw each page as a picture, JPEG or PNG, comments and form fields
included. PDFium (Chrome's PDF engine) draws them here; the browser twin,
static/js/local/pdf_to_images.js, draws with PDF.js, so the two agree on size
and names but not on every pixel.
"""
from __future__ import annotations

import threading
from typing import Annotated, Literal

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.pages import parse_pages, stem
from app.actions.pdf import open_pdf

NAME = "pdf_to_images"
JPEG_QUALITY = 90
# The most pixels one page is drawn with.
MAX_PIXELS = 100_000_000
# PDFium is one library with one state: only one thread may be in it.
_LOCK = threading.Lock()


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    format: Annotated[Literal["jpg", "png"], Meta(description="jpg is smaller; png keeps text and lines crisp.")] = "jpg"
    dpi: Annotated[int, Meta(ge=36, le=600, description="Pixels an inch: 150 reads well on screen, 300 prints well.")] = 150
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"


def run(context: Context, options: Options) -> dict[str, int]:
    import pypdfium2

    context.progress(0.0, "")
    # Refuses what every other tool refuses, in the same words.
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    chosen = parse_pages(options.pages, page_count)
    scale = options.dpi / 72
    digits = len(str(page_count))
    with _LOCK:
        try:
            document = pypdfium2.PdfDocument(context.source)
        except pypdfium2.PdfiumError:
            raise ActionError("damaged") from None
        try:
            document.init_forms()
            for done, index in enumerate(chosen, start=1):
                context.check()
                page = document[index]
                width, height = page.get_size()
                if width * height * scale * scale > MAX_PIXELS:
                    raise ActionError("image_too_big")
                picture = page.render(scale=scale).to_pil().convert("RGB")
                page.close()
                name = f"{stem(context.source_name)} - page {index + 1:0{digits}d}.{options.format}"
                target = context.work / f"page-{index + 1}.{options.format}"
                if options.format == "jpg":
                    picture.save(target, format="JPEG", quality=JPEG_QUALITY, dpi=(options.dpi, options.dpi))
                else:
                    picture.save(target, format="PNG", dpi=(options.dpi, options.dpi))
                context.add_output(name, target, {"pages": 1, "first_page": index + 1, "last_page": index + 1, "title": ""})
                context.progress(done / len(chosen), name)
        except pypdfium2.PdfiumError:
            raise ActionError("damaged") from None
        finally:
            document.close()
    return {"images": len(chosen)}


ACTION = Action(name=NAME, options=Options, run=run, makes_pdf=False)
