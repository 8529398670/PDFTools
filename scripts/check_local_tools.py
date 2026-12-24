"""Check that the browser's tools make the same files as the server's: the
same names, pages, boxes, bookmarks, links, pictures and permissions, the same
page content once decoded, and the same refusals. The browser side is static/js/local/<tool>.js
on the real static/vendor/qpdf/qpdf.wasm, run under node
(scripts/local_tool.js). Sizes are not compared: both use qpdf 12.3.2, but
pikepdf and the command line can order objects differently.

  .venv/bin/python scripts/check_local_tools.py            # built-in test book
  .venv/bin/python scripts/check_local_tools.py a.pdf ...  # and these too

  .venv/bin/python scripts/check_local_tools.py --part 1/3 # a third of the cases

A long PDF takes a while to split page by page; give each its own run. Parts
do not depend on each other, so they can run side by side.

Exits 1 if anything differs, saying what.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pikepdf  # noqa: E402
from PIL import Image  # noqa: E402

from app.actions import ACTIONS, ActionError, Context, Source, parse_options  # noqa: E402
from app.tests import tool_fixtures as make  # noqa: E402

CASES = [
    ("rotate", {}),
    ("rotate", {"angle": 180, "pages": "2-4, 9"}),
    ("rotate", {"angle": 270, "pages": "-2,10-"}),
    ("compress", {}),
    ("extract_pages", {"pages": "2-4, 9"}),
    ("extract_pages", {"pages": "12"}),
    ("delete_pages", {"pages": "1, 5-7"}),
    ("split_pages", {}),
    ("split_pages", {"every": 5}),
    ("split_pages", {"mode": "at", "pages": "4, 10"}),
    ("split_size", {"max_mb": 100}),
    ("extract_text", {}),
    ("extract_text", {"pages": "2-3", "page_marks": False}),
    ("split_text", {"text": "page 1 line 2"}),
    ("grayscale", {}),
    ("crop", {"top": 10, "left": 5, "pages": "2-5"}),
    ("merge", {}),
    ("repair", {}),
    ("protect", {"open_password": "s\u00e9same", "allow_copy": False}),
    ("reverse_pages", {}),
    ("add_blank_pages", {}),
    ("add_blank_pages", {"where": "after", "pages": "2, 5", "count": 2}),
    ("remove_blank_pages", {}),
    ("resize_pages", {}),
    ("split_spreads", {"cut": "sides"}),
    ("n_up", {"per_sheet": 4}),
    ("booklet", {}),
    ("page_numbers", {}),
    ("add_watermark", {"text": "DRAFT"}),
    ("edit_metadata", {"title": "New"}),
    ("add_bookmarks", {"outline": "1 One\n  2 Two"}),
    ("flatten", {}),
    ("clean", {}),
    ("linearize", {}),
    ("extract_attachments", {}),
    ("extract_images", {}),
]
# The largest difference between two grey JPEGs of the same picture: the two
# engines do not share an encoder.
JPEG_SLACK = 24


def fixture_cases(folder: Path) -> list[tuple[str, dict, list[Path]]]:
    """Cases with files made for them: (tool, options, files)."""
    names = ("one", "two", "colour", "text", "heavy", "plain", "locked", "junk", "layers")
    one, two, colour, text, heavy, plain, locked, junk, layers = (folder / f"{name}.pdf" for name in names)
    make.numbered_pdf(one, 1, 4, "Inside")
    make.numbered_pdf(two, 11, 2)
    make.colour_pdf(colour)
    make.text_pdf(text)
    make.heavy_pdf(heavy)
    make.layered_pdf(layers)
    with pikepdf.open(one) as pdf:
        pdf.save(plain, object_stream_mode=pikepdf.ObjectStreamMode.disable)
        pdf.save(locked, encryption=pikepdf.Encryption(user="open me", owner="owner", R=6))
    junk.write_bytes(b"hello" * 100)
    pictures = make.pictures(folder)
    broken = []
    for kind, data in make.damaged(plain.read_bytes()).items():
        (folder / f"{kind}.pdf").write_bytes(data)
        broken.append(folder / f"{kind}.pdf")
    picks = [{"file": 2, "page": 2}, {"file": 1, "page": 1}, {"file": 1, "page": 2, "turn": 90}, {"file": 2, "page": 2, "turn": 180}]
    return [
        ("merge", {}, [one, two, text]), ("merge", {"bookmarks": False}, [one, two]),
        ("alternate_mix", {}, [one, two]), ("alternate_mix", {"reverse": True}, [one, two]),
        ("visual_combine", {"pages": picks}, [one, two]), ("visual_combine", {}, [one, two]),
        ("visual_combine", {"pages": [{"file": 1, "page": 5}]}, [one]),
        ("split_size", {"max_mb": 0.012}, [heavy]), ("split_size", {"max_mb": 5}, [heavy]),
        ("split_text", {"text": "invoice  number"}, [text]), ("split_text", {"text": "INVOICE", "match_case": True}, [text]),
        ("split_text", {"text": "receipt"}, [text]), ("split_text", {"text": " "}, [text]), ("split_text", {"text": "x"}, [one]),
        ("extract_text", {}, [text]), ("extract_text", {}, [one]),
        ("grayscale", {}, [colour]),
        ("images_to_pdf", {}, pictures), ("images_to_pdf", {"page": "a4", "margin": 10}, pictures),
        ("images_to_pdf", {"page": "letter", "margin": 100}, [pictures[0]]), ("images_to_pdf", {}, [pictures[1]]), ("images_to_pdf", {}, [one]),
        ("crop", {}, [one]), ("crop", {"left": 5, "unit": "in"}, [one]), ("crop", {"right": 0.5, "unit": "in"}, [one]),
        ("protect", {}, [one]), ("protect", {"open_password": "a", "owner_password": "a"}, [one]), ("protect", {"open_password": "\u00e9" * 100}, [one]),
        ("protect", {"owner_password": "boss", "allow_print": False, "allow_edit": False}, [one]),
        ("unprotect", {}, [locked]), ("unprotect", {"password": "no"}, [locked]), ("unprotect", {"password": "open me"}, [locked]),
        ("unprotect", {"password": "owner"}, [locked]), ("unprotect", {"password": "x"}, [one]),
        ("repair", {}, [one]), ("repair", {}, [junk]), ("repair", {}, [locked]),
        *(("repair", {}, [path]) for path in broken),
        ("reverse_pages", {}, [layers]), ("flatten", {}, [layers]), ("linearize", {}, [layers]),
        *(("add_blank_pages", {"where": where, "count": 2}, [layers]) for where in ("each", "start", "end", "even", "after")),
        ("add_blank_pages", {"where": "even"}, [text]),
        ("remove_blank_pages", {}, [layers]), ("remove_blank_pages", {"scans": False}, [layers]), ("remove_blank_pages", {}, [text]),
        ("remove_blank_pages", {}, [one]), ("remove_blank_pages", {}, [colour]),
        ("resize_pages", {"size": "letter", "margin": 10}, [layers]), ("resize_pages", {"size": "a5", "margin": 100}, [layers]),
        ("resize_pages", {"size": "a3", "pages": "2"}, [layers]),
        *(("split_spreads", {"cut": cut, "right_first": right}, [layers]) for cut in ("wide", "sides", "stacked") for right in (False, True)),
        *(("n_up", {"per_sheet": count, "border": True}, [layers]) for count in (2, 4, 6, 9)), ("n_up", {"size": "letter", "margin": 0}, [text]),
        ("booklet", {}, [layers]), ("booklet", {"right_to_left": True, "size": "letter"}, [text]), ("booklet", {"margin": 50, "size": "a4"}, [colour]),
        *(("page_numbers", {"text": "\u2013 {page} / {pages} \u00e9", "position": f"{up}-{side}", "start": 7, "pages": "2-"}, [layers])
          for up in ("top", "bottom") for side in ("left", "center", "right")),
        ("page_numbers", {"text": " "}, [one]), ("page_numbers", {"text": "\u0416"}, [one]), ("page_numbers", {"size": 10.5, "margin": 0}, [text]),
        ("add_watermark", {}, [one]), ("add_watermark", {"text": "Draft copy", "color": "red", "opacity": 40}, [layers]),
        ("add_watermark", {"text": "A", "direction": "straight", "behind": True, "pages": "2"}, [layers]),
        ("edit_metadata", {}, [layers]), ("edit_metadata", {"title": "\u0416 (x) \\", "keywords": "a, b"}, [layers]),
        ("edit_metadata", {"author": "Bo", "clear": True}, [layers]), ("edit_metadata", {"title": "First"}, [one]),
        ("add_bookmarks", {"outline": "1 One\n  2 Tw\u00f6 \u0416\n    3 Three\n  3 Again\n\n4 Four"}, [one]), ("add_bookmarks", {"outline": "2 Only"}, [layers]),
        ("add_bookmarks", {}, [one]), ("add_bookmarks", {"outline": "One 1"}, [one]), ("add_bookmarks", {"outline": "9 Nine"}, [one]),
        ("clean", {}, [layers]), ("clean", {"comments": True}, [layers]), ("clean", {"details": False, "attachments": False}, [layers]),
        ("clean", {"details": False, "attachments": False, "scripts": False}, [layers]),
        ("extract_attachments", {}, [layers]),
        ("extract_images", {"smallest": 0}, [colour]), ("extract_images", {}, [colour]), ("extract_images", {"pages": "5-"}, [layers]), ("extract_images", {}, [one]),
    ]


def make_book(path: Path) -> None:
    """Twelve pages with text streams written loosely (so there is something
    to compress) and a page already turned."""
    pdf = pikepdf.Pdf.new()
    for index in range(12):
        pdf.add_blank_page(page_size=(300, 400))
        text = " ".join(f"BT /F1 12 Tf 20 {20 + line * 14} Td (Page {index + 1} line {line}) Tj ET" for line in range(25))
        pdf.pages[index].Contents = pdf.make_stream(text.encode())
    pdf.pages[3].Rotate = 90
    # Links to a page near by and one far off, and a bookmark on every page.
    pdf.pages[1].Annots = pikepdf.Array([
        pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, 9, 9],
                                             Dest=pikepdf.Array([pdf.pages[to].obj, pikepdf.Name.Fit])))
        for to in (2, 6)
    ])
    pdf.docinfo["/Title"] = "Twelve"
    with pdf.open_outline() as outline:
        outline.root.extend(pikepdf.OutlineItem(f"Page {index + 1}", index) for index in range(12))
    pdf.save(path, compress_streams=False, object_stream_mode=pikepdf.ObjectStreamMode.disable)


def server_run(tool: str, sources: list[Path], out: Path, options: dict) -> dict:
    out.mkdir(parents=True)
    files = []

    def add(name: str, made: Path, meta: dict) -> None:
        made.rename(out / name)
        files.append({"name": name, "pages": meta["pages"]})

    action = ACTIONS[tool]
    context = Context(run_id="check", source=sources[0], source_name=sources[0].name, work=out, source_info={},
                      progress=lambda *_: None, cancelled=lambda: False, add_output=add,
                      sources=[Source(path, path.name) for path in sources])
    try:
        return {"result": action.run(context, parse_options(action, options)), "files": files}
    except ActionError as refusal:
        return {"refused": str(refusal)}


def local_run(tool: str, sources: list[Path], out: Path, options: dict) -> dict:
    answer = subprocess.run(["node", str(ROOT / "scripts" / "local_tool.js"), tool, str(sources[0]), str(out), json.dumps(options), *map(str, sources[1:])],
                            capture_output=True, text=True)
    if answer.returncode != 0:
        return {"refused": answer.stderr.strip()}
    made = json.loads(answer.stdout)
    made["files"] = [{"name": f["name"], "pages": f["pages"]} for f in made["files"]]
    return made


def drawn(page: pikepdf.Page | pikepdf.Object) -> list:
    """A page's instructions, its numbers as numbers: 0.5 and .5 are one."""
    def plain(value: object) -> object:
        if isinstance(value, pikepdf.Array):
            return [plain(one) for one in value]
        try:
            return round(float(value), 3)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return bytes(value).hex() if isinstance(value, pikepdf.String) else str(value)

    if isinstance(page, pikepdf.Page) and "/Contents" not in page.obj:
        return []
    return [[str(one.operator), *(["inline"] if str(one.operator) == "INLINE IMAGE" else map(plain, one.operands))]
            for one in pikepdf.parse_content_stream(page)]


def pictures(page: pikepdf.Page) -> dict:
    found = {}
    for name, image in (page.obj.get("/Resources", {}).get("/XObject") or {}).items():
        if image.get("/Subtype") != pikepdf.Name.Image:
            continue
        space = image.get("/ColorSpace")
        entry = {"size": [int(image.Width), int(image.Height)], "filter": str(image.get("/Filter")), "decode": str(image.get("/Decode")),
                 "space": space.unparse(resolved=True).hex() if space is not None else ""}
        try:
            entry["data"] = image.read_bytes(pikepdf.StreamDecodeLevel.all)
        except pikepdf.PdfError:
            entry["data"] = image.read_raw_bytes()
        if "/SMask" in image:
            entry["mask"] = image.SMask.read_bytes().hex()
        found[name] = entry
    return found


def close(a: object, b: object) -> bool:
    """Equal, but for how two JPEG encoders round."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(close, a, b))
    if isinstance(a, bytes) and isinstance(b, bytes):
        return len(a) == len(b) and max((abs(x - y) for x, y in zip(a, b)), default=0) <= JPEG_SLACK
    return a == b


def summary(path: Path, password: str) -> dict:
    if path.suffix == ".png":
        with Image.open(path) as picture:
            return {"kind": [picture.mode, *picture.size], "pixels": picture.convert("RGB").tobytes()}
    if path.suffix != ".pdf":
        return {"bytes": path.read_bytes().hex()}
    with pikepdf.open(path, password=password) as pdf:
        numbers = {page.obj.objgen: index for index, page in enumerate(pdf.pages)}

        def where(target: object) -> object:
            first = target[0] if isinstance(target, pikepdf.Array) and len(target) else None
            return numbers.get(first.objgen) if isinstance(first, pikepdf.Dictionary) else None

        def marks(items: list) -> list:
            return [[item.title, where(item.destination), marks(item.children)] for item in items]

        def look(annot: pikepdf.Object) -> object:
            return [str(annot.get("/Subtype")), "/AA" in annot, "/A" in annot, *(
                [round(float(one), 2) for one in annot[key]] for key in ("/Rect", "/QuadPoints") if key in annot)]

        def forms(page: pikepdf.Page) -> list:
            group = (page.obj.get("/Resources") or {}).get("/XObject") or {}
            return [[name, drawn(form), [round(float(one), 2) for one in form.BBox]] for name, form in group.items() if form.get("/Subtype") == pikepdf.Name.Form]

        return {
            "info": {key: str(value) for key, value in (pdf.trailer.get("/Info") or {}).items()},
            "root": sorted(key for key in pdf.Root.keys() if key != "/Pages"),
            "names": sorted((pdf.Root.get("/Names") or {}).keys()),
            "linearized": pdf.is_linearized,
            "annotations": [[look(annot) for annot in page.obj.get("/Annots", [])] for page in pdf.pages],
            "forms": [forms(page) for page in pdf.pages],
            "title": str(pdf.docinfo.get("/Title", "")),
            "links": [[where(annot.get("/Dest")) for annot in page.obj.get("/Annots", [])] for page in pdf.pages],
            "colours": [[[round(float(one), 3) for one in annot.get(key, [])] for key in ("/C", "/IC")]
                        for page in pdf.pages for annot in page.obj.get("/Annots", [])],
            "bookmarks": marks(pdf.open_outline().root),
            "pages": len(pdf.pages),
            "boxes": [[round(float(one), 2) for one in (*page.mediabox, *page.cropbox)] for page in pdf.pages],
            "rotate": [int(page.rotation) for page in pdf.pages],
            "contents": [drawn(page) for page in pdf.pages],
            "states": [sorted((page.obj.get("/Resources") or {}).get("/ExtGState", {}).keys()) for page in pdf.pages],
            "pictures": [pictures(page) for page in pdf.pages],
            "allowed": [pdf.is_encrypted, pdf.encryption.R if pdf.is_encrypted else 0, *pdf.allow],
        }


def compare(tool: str, sources: list[Path], options: dict, work: Path) -> str:
    label = f"{tool} {', '.join(path.name for path in sources[:3])} {json.dumps(options)}"
    server = server_run(tool, sources, work / "server", options)
    local = local_run(tool, sources, work / "local", options)
    if "refused" in server or "refused" in local:
        if server.get("refused") != local.get("refused"):
            raise SystemExit(f"{label}: one refused\n  server {server}\n  local  {local}")
        return f"ok  {label}: both refuse, {server['refused']}"
    same = {key: value for key, value in server["result"].items() if key not in ("after",)}
    theirs = {key: value for key, value in local["result"].items() if key not in ("after",)}
    if same != theirs:
        raise SystemExit(f"{label}: result differs\n  server {server['result']}\n  local  {local['result']}")
    if server["files"] != local["files"]:
        raise SystemExit(f"{label}: files differ\n  server {server['files']}\n  local  {local['files']}")
    password = options.get("open_password", "") if tool == "protect" else ""
    for made in server["files"]:
        a, b = (summary(work / side / made["name"], password) for side in ("server", "local"))
        for key in a:
            if not close(a[key], b[key]):
                raise SystemExit(f"{label}: {made['name']}: {key} differs\n  server {str(a[key])[:3000]}\n  local  {str(b[key])[:3000]}")
    sizes = ""
    if tool == "compress":
        sizes = f" ({server['result']['before']} -> server {server['result']['after']}, browser {local['result']['after']})"
    return f"ok  {label}{sizes}"


def main() -> None:
    arguments = sys.argv[1:]
    part, parts = 1, 1
    if arguments[:1] == ["--part"]:
        part, parts = (int(number) for number in arguments[1].split("/"))
        arguments = arguments[2:]
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        books = [temp_dir / "book.pdf"]
        make_book(books[0])
        make_book(temp_dir / "second.pdf")
        books += [Path(arg).resolve() for arg in arguments]
        cases = [(tool, options, [book, temp_dir / "second.pdf"] if tool == "merge" else [book]) for book in books for tool, options in CASES]
        (temp_dir / "made").mkdir()
        cases += fixture_cases(temp_dir / "made")
        cases = cases[part - 1::parts]
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            jobs = [pool.submit(compare, tool, files, options, temp_dir / f"run-{index}") for index, (tool, options, files) in enumerate(cases)]
        failed = [str(job.exception()) for job in jobs if job.exception() is not None]
        for job in jobs:
            if job.exception() is None:
                print(job.result())
    if failed:
        raise SystemExit("\n".join(failed))
    print("The browser and the server make the same files.")


if __name__ == "__main__":
    main()
