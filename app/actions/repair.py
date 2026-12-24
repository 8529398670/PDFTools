"""Rewrite a damaged PDF so readers open it.

qpdf rebuilds a lost or wrong cross-reference table by itself, and writing
the file out again is then the whole repair. Two kinds of damage it gives up
on are put right first, in a copy:

- the %PDF- header is missing, or has something in front of it;
- the trailer is gone, so nothing says where the document starts. The file is
  searched for its catalog, or failing that its pages, and a trailer (and a
  catalog and page list) for them is added at the end.

What was cut off or overwritten is gone; the pages that can still be read are
kept. The browser twin is static/js/local/repair.js.
"""
from __future__ import annotations

import mmap
import re
import shutil
from pathlib import Path

import msgspec
import pikepdf

from app.actions import Action, ActionError, Context
from app.actions.pages import stem

NAME = "repair"
# How far in a header is looked for, as readers do.
HEADER_WITHIN = 64 * 1024
HEADER = b"%PDF-1.7\n"
_OBJECT = re.compile(rb"(?<!\d)(\d{1,10})\s+(\d{1,5})\s+obj\b")
_TYPE = re.compile(rb"/Type\s*/(Catalog|Page)(?![A-Za-z])")
# How much of an object is looked at for its /Type.
OBJECT_HEAD = 4096


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pass


def with_header(source: Path, target: Path) -> bool:
    """A copy of source at target that starts with a PDF header, when source
    does not. False when it does, and nothing was written."""
    with source.open("rb") as reader:
        at = reader.read(HEADER_WITHIN).find(b"%PDF-")
        if at == 0:
            return False
        with target.open("wb") as writer:
            if at < 0:
                writer.write(HEADER)
            reader.seek(max(at, 0))
            shutil.copyfileobj(reader, writer, 1024 * 1024)
    return True


def find_objects(path: Path) -> tuple[str, list[str], int]:
    """The last catalog's reference ("" for none), each page's in file order,
    and the highest object number, read off the raw bytes."""
    catalog, pages, highest = "", {}, 0
    if not path.stat().st_size:
        return catalog, [], highest
    with path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for match in _OBJECT.finditer(data):
            highest = max(highest, int(match.group(1)))
            head = data[match.end():match.end() + OBJECT_HEAD]
            end = head.find(b"endobj")
            kind = _TYPE.search(head if end < 0 else head[:end])
            if kind is None:
                continue
            reference = f"{int(match.group(1))} {int(match.group(2))} R"
            if kind.group(1) == b"Catalog":
                catalog = reference
            else:
                pages[reference] = True
    return catalog, list(pages), highest


def add_trailer(path: Path, use_catalog: bool) -> bool:
    """Add a trailer to the file at path, for its catalog or for the pages
    found in it. False when it has neither."""
    catalog, pages, highest = find_objects(path)
    added = b"\n"
    if not use_catalog or not catalog:
        if not pages:
            return False
        catalog = f"{highest + 1} 0 R"
        added += (f"{highest + 1} 0 obj\n<< /Type /Catalog /Pages {highest + 2} 0 R >>\nendobj\n"
                  f"{highest + 2} 0 obj\n<< /Type /Pages /Count {len(pages)} /Kids [ {' '.join(pages)} ] >>\nendobj\n").encode()
        highest += 2
    added += f"trailer\n<< /Size {highest + 1} /Root {catalog} >>\nstartxref\n0\n%%EOF\n".encode()
    with path.open("ab") as writer:
        writer.write(added)
    return True


def rewrite(source: Path, target: Path) -> tuple[int, bool] | None:
    """source written out whole at target: its pages, and whether qpdf had
    anything to put right. None when there is no document to be read."""
    try:
        with pikepdf.open(source, suppress_warnings=True) as pdf:
            page_count = len(pdf.pages)
            if not page_count:
                return None
            pdf.save(target, object_stream_mode=pikepdf.ObjectStreamMode.generate)
            warned = bool(pdf.get_warnings())
        # qpdf can list the pages of a file with no catalog, and writes it
        # out as unusable as it was: only one that opens again counts.
        with pikepdf.open(target, suppress_warnings=True) as made:
            return (page_count, warned) if len(made.pages) == page_count else None
    except pikepdf.PasswordError:
        raise ActionError("password") from None
    except (pikepdf.PdfError, RuntimeError, ValueError):
        return None


def run(context: Context, options: Options) -> dict[str, object]:
    context.progress(0.0, "")
    target = context.work / "repaired.pdf"
    copy = context.work / "copy.pdf"
    headed = with_header(context.source, copy)
    done = rewrite(copy if headed else context.source, target)
    damaged = headed
    for use_catalog in (True, False):
        if done is not None:
            break
        context.check()
        damaged = True
        context.progress(0.5, "")
        if not with_header(context.source, copy):
            shutil.copyfile(context.source, copy)
        if add_trailer(copy, use_catalog):
            done = rewrite(copy, target)
    copy.unlink(missing_ok=True)
    if done is None:
        raise ActionError("cannot_repair")
    page_count, warned = done
    name = f"{stem(context.source_name)} - repaired.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": ""})
    context.progress(1.0, name)
    return {"pages": page_count, "damaged": damaged or warned}


ACTION = Action(name=NAME, options=Options, run=run, accepts=("damaged", "not_pdf"))
