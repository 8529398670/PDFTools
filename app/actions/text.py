"""Reading a page's text in the order it is painted, for extract_text and
split_text. The browser twin is static/js/local/text.js.

A PDF says where glyphs go, not where words and lines are, so both are worked
out from the gaps: each string shown is compared with where the pen was left
by the one before it. A move across the line of writing is a new line (a
large one, a blank line too), and a gap along it wider than SPACE_GAP of the
type size is a space, as is letter spacing past LETTER_GAP. Decoding glyphs to characters is the watermark
remover's (app/actions/watermarks/textmap.py).

Text in a picture, such as a scan, is not text to a PDF: there is none here.
"""
from __future__ import annotations

import math
import re
from typing import Any

import pikepdf

from app.actions.watermarks.pdfdoc import IDENTITY, MAX_DEPTH, Matrix, get_key, matmul
from app.actions.watermarks.textmap import UNKNOWN, FontInfo, _string_bytes, load_font

# Of the type size: how far apart strings are a word apart, how far off the
# line is another line, and how far off that is a blank line between them.
SPACE_GAP = 0.1
LETTER_GAP = 0.2
LINE_GAP = 0.5
BLANK_GAP = 2.0
# A glyph's advance when its font does not say (thousandths of the size).
USUAL_WIDTH = 500.0
# The advances of codes 32 to 126 in the fonts every reader has, which a PDF
# may name without saying (Courier's are all 600).
STANDARD_WIDTHS = {
    "Helvetica": (
        "278 278 355 556 556 889 667 221 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 "
        "556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 "
        "667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 222 556 556 500 556 556 278 556 "
        "556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584"
    ),
    "Helvetica-Bold": (
        "278 333 474 556 556 889 722 278 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 "
        "556 556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 "
        "667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 278 556 611 556 611 556 333 611 "
        "611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584"
    ),
    "Times": (
        "250 333 408 500 500 833 778 333 333 333 500 564 250 333 250 278 500 500 500 500 500 500 500 500 "
        "500 500 278 278 564 564 564 444 921 722 667 667 722 611 556 722 722 333 389 722 611 889 722 722 "
        "556 722 667 556 611 722 722 944 722 722 611 333 278 333 469 500 333 444 500 444 500 444 333 500 "
        "500 278 278 500 278 778 500 500 500 500 333 389 278 500 500 722 500 500 444 480 200 480 541"
    ),
    "Times-Bold": (
        "250 333 555 500 500 1000 833 333 333 333 500 570 250 333 250 278 500 500 500 500 500 500 500 500 "
        "500 500 333 333 570 570 570 500 930 722 667 722 722 667 611 778 778 389 500 778 667 944 722 778 "
        "611 778 722 556 667 722 722 1000 722 722 667 333 278 333 581 500 333 500 556 444 556 444 333 500 "
        "556 278 333 556 278 833 556 500 556 556 444 389 333 556 500 722 500 500 444 394 220 394 520"
    ),
    "Times-Italic": (
        "250 333 420 500 500 833 778 333 333 333 500 675 250 333 250 278 500 500 500 500 500 500 500 500 "
        "500 500 333 333 675 675 675 500 920 611 611 667 722 611 611 722 722 333 444 667 556 833 667 722 "
        "611 722 611 500 556 722 611 833 611 556 556 389 278 389 422 500 333 500 500 444 500 444 278 500 "
        "500 278 278 444 278 722 500 500 500 500 389 389 278 500 444 667 444 444 389 400 275 400 541"
    ),
    "Times-BoldItalic": (
        "250 389 555 500 500 833 778 333 333 333 500 570 250 333 250 278 500 500 500 500 500 500 500 500 "
        "500 500 333 333 570 570 570 500 832 667 667 667 722 667 667 722 778 389 500 667 611 889 722 722 "
        "611 722 667 556 611 722 667 889 667 611 611 333 278 333 570 500 333 500 500 444 500 444 333 500 "
        "556 278 278 500 278 778 556 500 500 500 389 389 278 556 444 667 500 444 389 348 220 348 570"
    ),
}
# Those fonts' own codes past ASCII, for a PDF that names no encoding.
STANDARD_CODES = {
    39: "quoteright", 96: "quoteleft", 169: "quotesingle", 170: "quotedblleft", 174: "fi", 175: "fl", 177: "endash",
    183: "bullet", 185: "quoteright", 186: "quotedblright", 208: "emdash", 245: "dotlessi", 251: "germandbls",
}
_CODE = re.compile(rb"dup\s+(\d{1,3})\s*/([^\s/]+)\s+put")


def standard_name(base: str) -> str:
    """Which of STANDARD_WIDTHS a font called base is, "Courier", or ""."""
    name = base.lstrip("/").split("+")[-1].replace(",", "-")
    bold, slanted = "Bold" in name, "Italic" in name or "Oblique" in name
    if name.startswith("Courier"):
        return "Courier"
    if name.startswith(("Helvetica", "Arial")):
        return "Helvetica-Bold" if bold else "Helvetica"
    if name.startswith("Times"):
        return "Times" + ("-" if bold or slanted else "") + ("Bold" if bold else "") + ("Italic" if slanted else "")
    return ""


def fill_in(info: FontInfo, font: Any) -> None:
    """What load_font leaves unknown in a simple font that says little about
    itself: the encoding inside an embedded Type 1 font, or the standard
    fonts' own, and the standard fonts' widths."""
    if str(font.get("/Subtype")) not in ("/Type1", "/TrueType", "/MMType1"):
        return
    standard = standard_name(str(font.get("/BaseFont") or ""))
    if font.get("/Encoding") is None and not info.tounicode:
        program = get_key(font.get("/FontDescriptor"), "/FontFile")
        if isinstance(program, pikepdf.Stream):
            head = program.read_bytes().split(b"eexec", 1)[0]
            info.differences.update({int(code): name.decode("latin-1") for code, name in _CODE.findall(head)})
        elif standard:
            info.differences.update(STANDARD_CODES)
    if not info.widths and standard == "Courier":
        info.default_width = 600.0
    elif not info.widths and standard:
        info.widths.update(enumerate(map(float, STANDARD_WIDTHS[standard].split()), start=32))


def _numbers(operands: list[Any], count: int) -> list[float] | None:
    try:
        return [float(one) for one in operands[:count]] if len(operands) >= count else None
    except (TypeError, ValueError):
        return None


class _Writer:
    """Puts strings together, with the spaces and line breaks between them."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.pen: tuple[float, float, float, float, float] | None = None

    def add(self, text: str, start: tuple[float, float], end: tuple[float, float], size: float) -> None:
        if not text:
            return
        if self.pen is not None:
            x, y, ux, uy, before = self.pen
            dx, dy = start[0] - x, start[1] - y
            along, across = dx * ux + dy * uy, abs(dx * uy - dy * ux)
            em = max(size, before, 0.001)
            if across > LINE_GAP * em:
                self.parts.append("\n\n" if across > BLANK_GAP * em else "\n")
            elif (along > SPACE_GAP * em or along < -em) and not self.parts[-1].endswith((" ", "\n")) and not text.startswith(" "):
                self.parts.append(" ")
        self.parts.append(text)
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        if length > 0:
            self.pen = (end[0], end[1], (end[0] - start[0]) / length, (end[1] - start[1]) / length, size)
        else:
            self.pen = (end[0], end[1], 1.0, 0.0, size)

    def text(self) -> str:
        lines = [line.strip(" ") for line in "".join(self.parts).split("\n")]
        return "\n".join(lines).strip("\n")


class PageReader:
    """Reads pages of one PDF, keeping each font it has loaded."""

    def __init__(self) -> None:
        self._fonts: dict[tuple[int, int], FontInfo] = {}

    def text(self, page: pikepdf.Page) -> str:
        writer = _Writer()
        self._read(page, page.obj.get("/Resources") or get_key(page, "/Resources"), IDENTITY, writer, 0)
        return writer.text()

    def _font(self, resources: Any, name: str) -> FontInfo:
        found = get_key(get_key(resources, "/Font"), name)
        if found is None:
            return FontInfo(name=name)
        key = found.objgen
        if key[0] and key in self._fonts:
            return self._fonts[key]
        try:
            font = load_font(name, found)
            fill_in(font, found)
        except Exception:  # noqa: BLE001 -- a font that cannot be read is guessed at
            font = FontInfo(name=name)
        if key[0]:
            self._fonts[key] = font
        return font

    def _read(self, stream: Any, resources: Any, ctm: Matrix, writer: _Writer, depth: int) -> None:
        try:
            instructions = pikepdf.parse_content_stream(stream)
        except Exception:  # noqa: BLE001 -- a page that cannot be read has no text
            return
        stack: list[tuple[Any, ...]] = []
        font = FontInfo(name="?")
        size = spacing = word_spacing = leading = rise = 0.0
        stretch = 1.0
        line: Matrix = IDENTITY
        pen: Matrix = IDENTITY

        def show(raw: bytes) -> None:
            nonlocal pen
            glyphs = font.decode(raw)
            if not glyphs:
                return
            across = 0.0
            for _, _, _, code in glyphs:
                width = font.width(code)
                across += ((USUAL_WIDTH if width is None else width) / 1000 * size + spacing
                           + (word_spacing if font.bytes_per_code == 1 and code == 32 else 0.0)) * stretch
            place = matmul((1.0, 0.0, 0.0, 1.0, 0.0, rise), matmul(pen, ctm))
            pen = matmul((1.0, 0.0, 0.0, 1.0, across, 0.0), pen)
            after = matmul((1.0, 0.0, 0.0, 1.0, 0.0, rise), matmul(pen, ctm))
            # Some writers set two words as one string, spaced out so far that
            # the gap between them shows.
            apart = " " if size and spacing > LETTER_GAP * abs(size) else ""
            text = apart.join(char for char, _, _, _ in glyphs if char != UNKNOWN)
            writer.add("".join(" " if char.isspace() else char for char in text if char.isspace() or char.isprintable()),
                       (place[4], place[5]), (after[4], after[5]), abs(size) * math.hypot(place[2], place[3]))

        def next_line(x: float, y: float) -> None:
            nonlocal line, pen
            line = pen = matmul((1.0, 0.0, 0.0, 1.0, x, y), line)

        for instruction in instructions:
            op = str(instruction.operator)
            operands = list(instruction.operands)
            if op == "q":
                stack.append((ctm, font, size, spacing, word_spacing, leading, rise, stretch))
            elif op == "Q":
                if stack:
                    ctm, font, size, spacing, word_spacing, leading, rise, stretch = stack.pop()
            elif op == "cm":
                if values := _numbers(operands, 6):
                    ctm = matmul(tuple(values), ctm)  # type: ignore[arg-type]
            elif op == "BT":
                line = pen = IDENTITY
            elif op == "Tf" and len(operands) >= 2:
                font = self._font(resources, str(operands[0]))
                size = (_numbers(operands[1:], 1) or [size])[0]
            elif op in ("Tc", "Tw", "TL", "Ts", "Tz"):
                if values := _numbers(operands, 1):
                    if op == "Tc":
                        spacing = values[0]
                    elif op == "Tw":
                        word_spacing = values[0]
                    elif op == "TL":
                        leading = values[0]
                    elif op == "Ts":
                        rise = values[0]
                    else:
                        stretch = values[0] / 100
            elif op in ("Td", "TD"):
                if values := _numbers(operands, 2):
                    if op == "TD":
                        leading = -values[1]
                    next_line(values[0], values[1])
            elif op == "Tm":
                if values := _numbers(operands, 6):
                    line = pen = tuple(values)  # type: ignore[assignment]
            elif op == "T*":
                next_line(0.0, -leading)
            elif op in ("Tj", "'", '"'):
                if op == '"' and (values := _numbers(operands, 2)):
                    word_spacing, spacing = values
                if op != "Tj":
                    next_line(0.0, -leading)
                raw = _string_bytes(operands[-1]) if operands else None
                if raw is not None:
                    show(raw)
            elif op == "TJ" and operands and isinstance(operands[0], pikepdf.Array):
                for item in operands[0]:
                    raw = _string_bytes(item) if isinstance(item, pikepdf.String) else None
                    if raw is not None:
                        show(raw)
                    elif values := _numbers([item], 1):
                        pen = matmul((1.0, 0.0, 0.0, 1.0, -values[0] / 1000 * size * stretch, 0.0), pen)
            elif op == "Do" and operands and depth < MAX_DEPTH:
                form = get_key(get_key(resources, "/XObject"), str(operands[0]))
                if isinstance(form, pikepdf.Stream) and form.get("/Subtype") == pikepdf.Name.Form:
                    matrix = _numbers(list(form.get("/Matrix") or []), 6)
                    inner = matmul(tuple(matrix), ctm) if matrix else ctm  # type: ignore[arg-type]
                    own = form.get("/Resources")
                    self._read(form, resources if own is None else own, inner, writer, depth + 1)
