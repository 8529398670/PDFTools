"""Extract pages, delete pages and split by pages on the server: the right
pages, names that sort, and page lists that make no sense refused."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pikepdf

from app.actions import ActionError
from app.tests.test_rotate_compress import run


class PageToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.book = Path(self.temp.name) / "book.pdf"
        # Ten pages, each as wide as 100 plus its number, to tell them apart.
        pdf = pikepdf.Pdf.new()
        for number in range(1, 11):
            pdf.add_blank_page(page_size=(100 + number, 200))
        pdf.docinfo["/Title"] = "Ten"
        with pdf.open_outline() as outline:
            outline.root.append(pikepdf.OutlineItem("Last", 9))
        pdf.save(self.book)

    def pages(self, path: Path) -> list[int]:
        with pikepdf.open(path) as pdf:
            return [int(page.mediabox[2]) - 100 for page in pdf.pages]

    def test_extract(self) -> None:
        result, made = run("extract_pages", self.book, {"pages": "8-, 2"})
        self.assertEqual(result, {"pages": 4})
        self.assertEqual(made[0][0], "Book - extracted.pdf")
        self.assertEqual(self.pages(made[0][1]), [2, 8, 9, 10])

    def test_delete_keeps_the_document(self) -> None:
        result, made = run("delete_pages", self.book, {"pages": "1, 4-6"})
        self.assertEqual(result, {"pages": 6, "removed": 4})
        self.assertEqual(self.pages(made[0][1]), [2, 3, 7, 8, 9, 10])
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(str(pdf.docinfo["/Title"]), "Ten")
            item = pdf.open_outline().root[0]
            self.assertEqual(item.destination[0].objgen, pdf.pages[5].obj.objgen)

    def test_split_every(self) -> None:
        result, made = run("split_pages", self.book, {"every": 4})
        self.assertEqual(result, {"files": 3})
        self.assertEqual([name for name, _, _ in made], ["Book - pages 01-04.pdf", "Book - pages 05-08.pdf", "Book - pages 09-10.pdf"])
        self.assertEqual([self.pages(path) for _, path, _ in made], [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10]])

    def test_split_at(self) -> None:
        _, made = run("split_pages", self.book, {"mode": "at", "pages": "10, 3"})
        self.assertEqual([name for name, _, _ in made], ["Book - pages 01-02.pdf", "Book - pages 03-09.pdf", "Book - page 10.pdf"])

    def test_refused(self) -> None:
        for tool, options, code in (
            ("extract_pages", {}, "pages_needed"),
            ("extract_pages", {"pages": "11"}, "bad_pages"),
            ("delete_pages", {"pages": " "}, "pages_needed"),
            ("delete_pages", {"pages": "all"}, "no_pages_left"),
            ("split_pages", {"mode": "at"}, "pages_needed"),
        ):
            with self.subTest(tool=tool, options=options), self.assertRaises(ActionError) as caught:
                run(tool, self.book, options)
            self.assertEqual(str(caught.exception), code)


if __name__ == "__main__":
    unittest.main()
