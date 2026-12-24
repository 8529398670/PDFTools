"""The tools that join, split by size or text, convert, crop, lock, unlock and
repair, on the server. That the browser makes the same files is
scripts/check_local_tools.py's job (test_local_split.py)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pikepdf
from PIL import Image

from app.actions import ActionError
from app.tests import tool_fixtures as make
from app.tests.test_rotate_compress import run


def widths(path: Path) -> list[int]:
    with pikepdf.open(path) as pdf:
        return [int(page.mediabox[2]) - 100 for page in pdf.pages]


class MoreToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.book, self.other = self.dir / "book.pdf", self.dir / "Other.pdf"
        make.numbered_pdf(self.book, 1, 4, "Inside")
        make.numbered_pdf(self.other, 11, 2)

    def refused(self, code: str, tool: str, source: Path, options: dict, *more: Path) -> None:
        with self.assertRaises(ActionError) as caught:
            run(tool, source, options, *more)
        self.assertEqual(str(caught.exception), code)

    # -- joining ---------------------------------------------------------------

    def test_merge(self) -> None:
        result, made = run("merge", self.book, {}, self.other)
        self.assertEqual(result, {"files": 2, "pages": 6})
        self.assertEqual(widths(made[0][1]), [1, 2, 3, 4, 11, 12])
        with pikepdf.open(made[0][1]) as pdf:
            pages = [page.obj.objgen for page in pdf.pages]
            root = pdf.open_outline().root
            self.assertEqual([(item.title, pages.index(item.destination[0].objgen)) for item in root], [("Book", 0), ("Other", 4)])
            self.assertEqual([(item.title, pages.index(item.destination[0].objgen)) for item in root[0].children], [("Inside", 3)])
            self.assertEqual(pages.index(pdf.pages[4].obj.Annots[0].Dest[0].objgen), 5)
        _, made = run("merge", self.book, {"bookmarks": False}, self.other)
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(len(pdf.open_outline().root), 0)

    def test_alternate(self) -> None:
        _, made = run("alternate_mix", self.book, {}, self.other)
        self.assertEqual(widths(made[0][1]), [1, 11, 2, 12, 3, 4])
        _, made = run("alternate_mix", self.book, {"reverse": True}, self.other)
        self.assertEqual(widths(made[0][1]), [1, 12, 2, 11, 3, 4])

    def test_visual_combine(self) -> None:
        picks = [{"file": 2, "page": 2}, {"file": 1, "page": 1}, {"file": 1, "page": 2, "turn": 90}, {"file": 2, "page": 2, "turn": 180}]
        result, made = run("visual_combine", self.book, {"pages": picks}, self.other)
        self.assertEqual(result, {"files": 2, "pages": 4})
        self.assertEqual(widths(made[0][1]), [12, 1, 2, 12])
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual([int(page.rotation) for page in pdf.pages], [0, 0, 90, 180])
        self.refused("bad_pages", "visual_combine", self.book, {"pages": [{"file": 1, "page": 5}]})
        self.refused("bad_pages", "visual_combine", self.book, {"pages": [{"file": 2, "page": 1}]})

    # -- splitting ---------------------------------------------------------------

    def test_split_size(self) -> None:
        heavy = self.dir / "heavy.pdf"
        make.heavy_pdf(heavy)
        result, made = run("split_size", heavy, {"max_mb": 0.012})
        self.assertEqual(result, {"files": 5, "over": 1})
        self.assertEqual([info["pages"] for _, _, info in made], [2, 1, 1, 2, 2])
        self.assertTrue(all(path.stat().st_size <= 0.012 * 1024 * 1024 for _, path, info in made if info["first_page"] != 4))
        _, made = run("split_size", heavy, {"max_mb": 5})
        self.assertEqual([info["pages"] for _, _, info in made], [8])

    def test_split_text(self) -> None:
        text = self.dir / "text.pdf"
        make.text_pdf(text)
        result, made = run("split_text", text, {"text": "invoice  number"})
        self.assertEqual(result, {"files": 3, "found": 2})
        self.assertEqual([name for name, _, _ in made], ["Book - page 1.pdf", "Book - pages 2-4.pdf", "Book - pages 5-6.pdf"])
        result, _ = run("split_text", text, {"text": "INVOICE", "match_case": True})
        self.assertEqual(result["found"], 1)
        self.refused("text_not_found", "split_text", text, {"text": "receipt"})
        self.refused("text_needed", "split_text", text, {"text": " "})
        self.refused("no_text", "split_text", self.book, {"text": "x"})

    # -- converting ----------------------------------------------------------------

    def test_extract_text(self) -> None:
        text = self.dir / "text.pdf"
        make.text_pdf(text)
        _, made = run("extract_text", text, {})
        self.assertEqual(made[0][0], "Book.txt")
        self.assertEqual(made[0][1].read_text(), """--- Page 1 ---
Cover page
Second line

Far below

--- Page 2 ---
Invoice number 1

Total 9.50

--- Page 3 ---
one
two
three four

--- Page 4 ---
Inside a form

--- Page 5 ---
INVOICE NUMBER 2

--- Page 6 ---

""")
        _, made = run("extract_text", text, {"pages": "5", "page_marks": False})
        self.assertEqual(made[0][1].read_text(), "INVOICE NUMBER 2\n")
        self.refused("no_text", "extract_text", self.book, {})

    def test_grayscale(self) -> None:
        source = self.dir / "colour.pdf"
        make.colour_pdf(source)
        result, made = run("grayscale", source, {})
        self.assertEqual(result, {"pages": 3, "images": 4, "covered": 1})
        with pikepdf.open(made[0][1]) as pdf:
            first = pdf.pages[0]
            drawn = first.obj.Contents.read_bytes().decode()
            for colour in (" rg", " RG", " k\n", "/CS0"):
                self.assertNotIn(colour, drawn)
            self.assertIn("0.299 g", drawn)
            pictures = first.obj.Resources.XObject
            expected = make.colours().convert("L")
            self.assertEqual(pictures.Flat.read_bytes(), expected.tobytes())
            self.assertEqual(pictures.Photo.Filter, pikepdf.Name.DCTDecode)
            photo = pikepdf.PdfImage(pictures.Photo).as_pil_image()
            self.assertEqual(photo.mode, "L")
            self.assertLess(max(abs(a - b) for a, b in zip(photo.tobytes(), expected.tobytes())), 40)
            self.assertEqual(pictures.Table.ColorSpace[1], pikepdf.Name.DeviceGray)
            self.assertIn(b" g", pictures.Form.read_bytes())
            self.assertEqual(len(first.obj.Annots[0].C), 1)
            self.assertIn("/PTGrey", pdf.pages[1].obj.Resources.ExtGState)
            self.assertNotIn("/Group", pdf.pages[2].obj)
        # Again on what it made: only the gradient's page has anything left.
        again = made[0][1].rename(self.dir / "again.pdf")
        result, _ = run("grayscale", again, {})
        self.assertEqual(result["images"], 0)

    def test_images(self) -> None:
        paths = make.pictures(self.dir)
        result, made = run("images_to_pdf", paths[0], {}, *paths[1:])
        self.assertEqual(result, {"pages": len(paths)})
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(pdf.check_pdf_syntax() if hasattr(pdf, "check_pdf_syntax") else pdf.check(), [])
            sizes = [tuple(round(float(value)) for value in page.mediabox[2:]) for page in pdf.pages]
            self.assertEqual(sizes[:2], [(792, 528), (528, 792)])
            for path, page in zip(paths, pdf.pages):
                image = page.obj.Resources.XObject.Im0
                if path.suffix != ".png":
                    self.assertEqual(image.read_raw_bytes(), path.read_bytes())
                    continue
                with Image.open(path) as original:
                    if original.mode.startswith("I;16") or path.stem in ("deep", "grey-alpha"):
                        continue
                    self.assertEqual(pikepdf.PdfImage(image).as_pil_image().convert("RGB").tobytes(), original.convert("RGBA").convert("RGB").tobytes(), path.name)
                    self.assertEqual("/SMask" in image, path.stem in ("alpha", "woven-palette", "key"), path.name)
        _, made = run("images_to_pdf", paths[1], {"page": "a4", "margin": 10})
        self.assertEqual(made[0][0], "Book.pdf")
        with pikepdf.open(made[0][1]) as pdf:
            self.assertEqual(round(float(pdf.pages[0].mediabox[3])), 842)
        self.refused("not_image", "images_to_pdf", self.book, {})

    # -- the rest ------------------------------------------------------------------

    def test_crop(self) -> None:
        with pikepdf.open(self.book, allow_overwriting_input=True) as pdf:
            pdf.pages[1].Rotate = 90
            pdf.save(self.book)
        _, made = run("crop", self.book, {"top": 10, "left": 20, "unit": "pt", "pages": "1-2"})
        with pikepdf.open(made[0][1]) as pdf:
            boxes = [[float(value) for value in page.cropbox] for page in pdf.pages]
        self.assertEqual(boxes[0], [20, 0, 101, 190])
        # Turned clockwise, the page's left is seen on top and its bottom on the left.
        self.assertEqual(boxes[1], [10, 20, 102, 200])
        self.assertEqual(boxes[2], [0, 0, 103, 200])
        self.refused("margins_needed", "crop", self.book, {})
        self.refused("crop_too_much", "crop", self.book, {"left": 5, "unit": "in"})

    def test_protect_and_back(self) -> None:
        _, made = run("protect", self.book, {"open_password": "sésame", "allow_copy": False})
        locked = made[0][1]
        with self.assertRaises(pikepdf.PasswordError):
            pikepdf.open(locked)
        with pikepdf.open(locked, password="sésame") as pdf:
            self.assertEqual((pdf.encryption.R, pdf.allow.extract, pdf.allow.print_highres), (6, False, True))
        self.refused("password_needed", "unprotect", locked, {})
        self.refused("wrong_password", "unprotect", locked, {"password": "sesame"})
        _, made = run("unprotect", locked, {"password": "sésame"})
        self.assertEqual(widths(made[0][1]), [1, 2, 3, 4])
        self.refused("not_protected", "unprotect", self.book, {})
        self.refused("password_needed", "protect", self.book, {})
        self.refused("passwords_same", "protect", self.book, {"open_password": "a", "owner_password": "a"})

    def test_repair(self) -> None:
        with pikepdf.open(self.book) as pdf:
            pdf.save(self.dir / "plain.pdf", object_stream_mode=pikepdf.ObjectStreamMode.disable)
        for kind, data in make.damaged((self.dir / "plain.pdf").read_bytes()).items():
            with self.subTest(kind):
                source = self.dir / f"{kind}.pdf"
                source.write_bytes(data)
                result, made = run("repair", source, {})
                self.assertEqual(result, {"pages": 4, "damaged": True})
                self.assertEqual(widths(made[0][1]), [1, 2, 3, 4])
                with pikepdf.open(made[0][1]) as pdf:
                    self.assertEqual(pdf.get_warnings(), [])
        self.assertEqual(run("repair", self.book, {})[0], {"pages": 4, "damaged": False})
        junk = self.dir / "junk.pdf"
        junk.write_bytes(b"hello" * 100)
        self.refused("cannot_repair", "repair", junk, {})


if __name__ == "__main__":
    unittest.main()
