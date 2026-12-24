"""The tools that arrange pages, stamp them, edit a document's details, clean
it and take pictures out of it, on the server. That the browser makes the same
files is scripts/check_local_tools.py's job (test_local_split.py)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pikepdf
from PIL import Image

from app.actions import ACTIONS, TOOL_IDS, ActionError
from app.actions.booklet import sides
from app.tests import tool_fixtures as make
from app.tests.test_more_tools import widths
from app.tests.test_rotate_compress import run


def text_of(path: Path) -> list[str]:
    from app.actions.text import PageReader

    with pikepdf.open(path) as pdf:
        reader = PageReader()
        return [reader.text(page) for page in pdf.pages]


class ArrangeToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.book, self.layers = self.dir / "book.pdf", self.dir / "layers.pdf"
        make.numbered_pdf(self.book, 1, 5, "Inside")
        make.layered_pdf(self.layers)

    def refused(self, code: str, tool: str, source: Path, options: dict) -> None:
        with self.assertRaises(ActionError) as caught:
            run(tool, source, options)
        self.assertEqual(str(caught.exception), code)

    def test_every_action_is_a_listed_tool(self) -> None:
        self.assertEqual(set(ACTIONS) | {"chain"}, set(TOOL_IDS))

    # -- arranging -------------------------------------------------------------

    def test_reverse(self) -> None:
        _, made = run("reverse_pages", self.book, {})
        self.assertEqual(made[0][0], "Book - reversed.pdf")
        self.assertEqual(widths(made[0][1]), [5, 4, 3, 2, 1])
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(pdf.open_outline().root[0].destination[0].objgen, pdf.pages[0].obj.objgen)

    def test_add_blank(self) -> None:
        for options, expected in (
            ({}, [1, 1, 2, 2, 3, 3, 4, 4, 5, 5]), ({"where": "start", "count": 2}, [1, 1, 1, 2, 3, 4, 5]),
            ({"where": "end"}, [1, 2, 3, 4, 5, 5]), ({"where": "even", "count": 9}, [1, 2, 3, 4, 5, 5]),
            ({"where": "after", "pages": "2, 4"}, [1, 2, 2, 3, 4, 4, 5]),
        ):
            _, made = run("add_blank_pages", self.book, options)
            self.assertEqual(widths(made[0][1]), expected, options)
        self.refused("pages_needed", "add_blank_pages", self.book, {"where": "after"})

    def test_remove_blank(self) -> None:
        result, _ = run("remove_blank_pages", self.layers, {})
        self.assertEqual(result, {"pages": 4, "removed": 2})
        result, made = run("remove_blank_pages", self.layers, {"scans": False})
        self.assertEqual(result, {"pages": 5, "removed": 1})
        self.assertEqual(text_of(made[0][1])[:2], ["Left Right", "Turned"])
        self.refused("all_blank", "remove_blank_pages", self.book, {})

    def test_resize(self) -> None:
        _, made = run("resize_pages", self.layers, {"size": "letter", "margin": 10})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual({tuple(map(int, page.mediabox)) for page in pdf.pages}, {(0, 0, 792, 612)})
            # The highlight still lies on its word.
            rect = [float(value) for value in pdf.pages[0].obj.Annots[1].Rect]
            self.assertAlmostEqual((rect[2] - rect[0]) / (rect[3] - rect[1]), 60 / 14, places=2)
            self.assertGreater(rect[0], 28)
        self.refused("margins_too_big", "resize_pages", self.layers, {"size": "a5", "margin": 100})

    def test_split_spreads(self) -> None:
        result, made = run("split_spreads", self.layers, {"pages": "1-2"})
        # Page 2 is turned, so it is seen taller than wide.
        self.assertEqual(result, {"pages": 7, "cut": 1})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual([[float(v) for v in page.mediabox] for page in pdf.pages][:2], [[0, 0, 150, 200], [150, 0, 300, 200]])
            self.assertEqual([len(page.obj.Annots) for page in pdf.pages[:2]], [2, 2])
        _, made = run("split_spreads", self.layers, {"pages": "2", "cut": "sides"})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual([[float(v) for v in pdf.pages[at].mediabox] for at in (1, 2)], [[10, 20, 290, 100], [10, 100, 290, 180]])
        _, made = run("split_spreads", self.layers, {"pages": "1", "right_first": True})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(float(pdf.pages[0].mediabox[0]), 150)

    def test_n_up_and_booklet(self) -> None:
        result, made = run("n_up", self.layers, {"per_sheet": 4, "border": True})
        self.assertEqual(result, {"pages": 6, "sheets": 2})
        words = text_of(made[0][1])
        self.assertIn("Left", words[0])
        self.assertIn("Turned", words[0])
        self.assertEqual(sides(6, False), [[None, 0], [1, None], [5, 2], [3, 4]])
        self.assertEqual(sides(4, True), [[0, 3], [2, 1]])
        result, _ = run("booklet", self.layers, {})
        self.assertEqual(result, {"pages": 6, "sheets": 2})

    # -- stamping ----------------------------------------------------------------

    def test_page_numbers(self) -> None:
        _, made = run("page_numbers", self.layers, {"text": "Page {page} of {pages}", "start": 5, "pages": "1-3", "position": "top-right"})
        words = text_of(made[0][1])
        self.assertIn("Page 5 of 7", words[0])
        self.assertIn("Page 7 of 7", words[2])
        self.assertNotIn("Page", words[3])
        self.refused("letters", "page_numbers", self.layers, {"text": "\u0416 {page}"})
        self.refused("words_needed", "page_numbers", self.layers, {"text": " "})

    def test_added_watermark_can_be_removed(self) -> None:
        text = self.dir / "text.pdf"
        make.text_pdf(text)
        before = text_of(text)
        _, made = run("add_watermark", text, {"text": "CONFIDENTIAL"})
        marked = self.dir / "marked.pdf"
        made[0][1].rename(marked)
        self.assertTrue(all("CONFIDENTIAL" in page for page in text_of(marked)))
        _, made = run("remove_watermarks", marked, {})
        self.assertEqual(text_of(made[0][1]), before)
        self.refused("words_needed", "add_watermark", text, {})

    # -- the document --------------------------------------------------------------

    def test_metadata(self) -> None:
        _, made = run("edit_metadata", self.layers, {"title": "\u0416 new"})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual((str(pdf.docinfo["/Title"]), str(pdf.docinfo["/Author"])), ("\u0416 new", "Ada"))
            self.assertNotIn("/Metadata", pdf.Root)
        _, made = run("edit_metadata", self.layers, {"author": "Bo", "clear": True})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(list(pdf.docinfo.keys()), ["/Author"])
        self.refused("details_needed", "edit_metadata", self.layers, {})

    def test_bookmarks(self) -> None:
        result, made = run("add_bookmarks", self.book, {"outline": "1 One\n  2 Two\n    3 Three\n  4 Four\n\n5 Five"})
        self.assertEqual(result["bookmarks"], 5)
        with pikepdf.open(made[0][1]) as pdf:
            root = pdf.open_outline().root
            self.assertEqual([item.title for item in root], ["One", "Five"])
            self.assertEqual([item.title for item in root[0].children], ["Two", "Four"])
            self.assertEqual([item.title for item in root[0].children[0].children], ["Three"])
        self.refused("bookmarks_needed", "add_bookmarks", self.book, {"outline": " \n"})
        self.refused("bad_bookmarks", "add_bookmarks", self.book, {"outline": "One 1"})
        self.refused("bad_pages", "add_bookmarks", self.book, {"outline": "9 Nine"})

    def test_flatten(self) -> None:
        _, made = run("flatten", self.layers, {})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertNotIn("/Widget", [str(annot.Subtype) for page in pdf.pages for annot in page.obj.get("/Annots", [])])
            self.assertIn("/Link", [str(annot.Subtype) for annot in pdf.pages[0].obj.Annots])
        self.assertEqual(text_of(made[0][1])[3], "Ada")

    def test_clean(self) -> None:
        _, made = run("clean", self.layers, {"comments": True})
        raw = made[0][1].read_bytes()
        with pikepdf.open(made[0][1]) as pdf:
            self.assertNotIn("/Info", pdf.trailer)
            self.assertNotIn("/Metadata", pdf.Root)
            self.assertNotIn("/OpenAction", pdf.Root)
            self.assertEqual(len(pdf.attachments), 0)
            self.assertEqual([str(annot.Subtype) for annot in pdf.pages[0].obj.Annots], ["/Link", "/Link"])
            self.assertFalse([one for one in pdf.objects if isinstance(one, pikepdf.Dictionary) and one.get("/S") == pikepdf.Name.JavaScript])
            self.assertNotIn(b"alert", b"".join(one.unparse(resolved=False) for one in pdf.objects if isinstance(one, pikepdf.Dictionary)))
        self.assertNotIn(b"alert", raw)
        self.refused("nothing_chosen", "clean", self.layers, {"details": False, "attachments": False, "scripts": False})

    def test_linearize(self) -> None:
        _, made = run("linearize", self.layers, {})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertTrue(pdf.is_linearized)

    # -- taking out ------------------------------------------------------------------

    def test_attachments(self) -> None:
        _, made = run("extract_attachments", self.layers, {})
        self.assertEqual({name: path.read_bytes() for name, path, _ in made}, {"notes.txt": b"some notes", "data.bin": bytes(range(256))})
        self.refused("no_attachments", "extract_attachments", self.book, {})

    def test_images(self) -> None:
        colour = self.dir / "colour.pdf"
        make.colour_pdf(colour)
        result, made = run("extract_images", colour, {"smallest": 0})
        self.assertEqual(result, {"images": 4, "skipped": 0})
        sizes = {}
        for name, path, _ in made:
            with Image.open(path) as picture:
                picture.load()
                sizes[name.rsplit(" ", 1)[-1]] = picture.size
                if picture.size == (48, 32) and path.suffix == ".png":
                    self.assertEqual(picture.tobytes(), make.colours().tobytes())
        self.assertEqual(sorted(sizes.values()), [(16, 16), (16, 16), (48, 32), (48, 32)])
        self.refused("no_images", "extract_images", self.book, {})

    def test_pages_as_pictures(self) -> None:
        result, made = run("pdf_to_images", self.layers, {"dpi": 72, "format": "png"})
        self.assertEqual(result, {"images": 6})
        self.assertEqual(made[0][0], "Book - page 1.png")
        with Image.open(made[1][1]) as turned, Image.open(made[3][1]) as field, Image.open(made[2][1]) as white:
            self.assertEqual(turned.size, (160, 280))
            self.assertEqual(white.getextrema(), ((255, 255),) * 3)
            self.assertNotEqual(field.getextrema(), ((255, 255),) * 3)


if __name__ == "__main__":
    unittest.main()
