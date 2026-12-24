"""Files the tool tests and scripts/check_local_tools.py run on: a PDF in
every kind of colour, pages of text, pictures, and damaged PDFs."""
from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path

import pikepdf
from PIL import Image
from pikepdf import Array, Dictionary, Name


def _picture(pdf: pikepdf.Pdf, data: bytes, width: int, height: int, space: object, **more: object) -> pikepdf.Object:
    return pdf.make_stream(data, Type=Name.XObject, Subtype=Name.Image, Width=width, Height=height, ColorSpace=space, BitsPerComponent=8, **more)


def colours() -> Image.Image:
    """A small picture running through many colours."""
    picture = Image.new("RGB", (48, 32))
    picture.putdata([(x * 5 % 256, y * 8 % 256, (x + y) * 3 % 256) for y in range(32) for x in range(48)])
    return picture


def jpeg(picture: Image.Image, **options: object) -> bytes:
    out = io.BytesIO()
    picture.save(out, format="JPEG", quality=90, **options)
    return out.getvalue()


def colour_pdf(path: Path) -> None:
    """Page 1: colour that can all be rewritten. Page 2: a gradient, which
    cannot. Page 3: grey already."""
    pdf = pikepdf.Pdf.new()
    for _ in range(3):
        pdf.add_blank_page(page_size=(200, 200))
    rgb = colours()
    raw = rgb.tobytes()
    table = bytes(range(0, 48))
    profile = pdf.make_stream(b"not a real profile", N=3)
    form = pdf.make_stream(b"0 0 1 rg 0 0 10 10 re f", Type=Name.XObject, Subtype=Name.Form, BBox=[0, 0, 10, 10])
    tile = pdf.make_stream(b"1 0 0 rg 0 0 4 4 re f", Type=Name.Pattern, PatternType=1, PaintType=1, TilingType=1, BBox=[0, 0, 8, 8], XStep=8, YStep=8, Resources=Dictionary())
    first = pdf.pages[0]
    first.obj.Resources = Dictionary(
        ColorSpace=Dictionary(CS0=Array([Name.ICCBased, profile])),
        Pattern=Dictionary(P0=tile),
        XObject=Dictionary(
            Flat=_picture(pdf, raw, 48, 32, Name.DeviceRGB),
            Photo=_picture(pdf, jpeg(rgb), 48, 32, Name.DeviceRGB, Filter=Name.DCTDecode),
            Ink=_picture(pdf, bytes((x * 7) % 256 for x in range(16 * 16 * 4)), 16, 16, Name.DeviceCMYK),
            Table=_picture(pdf, bytes(x % 16 for x in range(256)), 16, 16, Array([Name.Indexed, Name.DeviceRGB, 15, pikepdf.String(table)])),
            Form=form,
        ),
    )
    first.obj.Contents = pdf.make_stream(
        b"q 1 0 0 rg 0 1 0 RG 10 10 30 30 re B Q\n0 1 1 0 k 50 10 30 30 re f\n"
        b"/CS0 cs 0.2 0.4 0.6 scn 90 10 30 30 re f\n0.5 g 130 10 30 30 re f\n"
        b"/Pattern cs /P0 scn 10 50 40 40 re f\n"
        b"q 40 0 0 30 10 100 cm /Flat Do Q q 40 0 0 30 60 100 cm /Photo Do Q\n"
        b"q 40 0 0 30 110 100 cm /Ink Do Q q 40 0 0 30 10 140 cm /Table Do Q q 1 0 0 1 60 60 cm /Form Do Q")
    first.obj.Annots = Array([pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Square, Rect=[150, 150, 190, 190], C=[1, 0, 0], IC=[0, 0, 1, 0]))])
    second = pdf.pages[1]
    second.obj.Resources = Dictionary(Shading=Dictionary(S0=Dictionary(
        ShadingType=2, ColorSpace=Name.DeviceRGB, Coords=[0, 0, 200, 0],
        Function=Dictionary(FunctionType=2, Domain=[0, 1], C0=[1, 0, 0], C1=[0, 0, 1], N=1))))
    second.obj.Contents = pdf.make_stream(b"0 1 0 rg 0 0 50 50 re f /S0 sh")
    pdf.pages[2].obj.Contents = pdf.make_stream(b"0.25 g 0 0 50 50 re f")
    pdf.save(path)


def text_pdf(path: Path) -> None:
    """Six pages of text laid out the ways PDFs do it; an invoice starts on
    pages 2 and 5."""
    pdf = pikepdf.Pdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, FirstChar=32, LastChar=126,
                                        Widths=[500] * 95, Encoding=Name.WinAnsiEncoding))
    pages = [
        b"BT /F0 12 Tf 20 180 Td (Cover page) Tj 0 -14 Td (Second line) Tj 0 -60 Td (Far below) Tj ET",
        b"BT /F0 12 Tf 20 180 Td [(In) -20 (voice) -400 (number) -400 (1)] TJ T* ET BT /F0 12 Tf 1 0 0 1 20 150 Tm (Total) Tj 1 0 0 1 120 150 Tm (9.50) Tj ET",
        b"q 0.5 0 0 0.5 0 0 cm BT /F0 24 Tf 14 TL 40 300 Td (one) Tj (two) ' 1 0 (three four) \" ET Q",
        b"/Fm0 Do",
        b"BT /F0 12 Tf 20 180 Td (INVOICE NUMBER 2) Tj ET",
        b"0 0 10 10 re f",
    ]
    form = pdf.make_stream(b"BT /F0 10 Tf 10 100 Td (Inside a form) Tj ET", Type=Name.XObject, Subtype=Name.Form, BBox=[0, 0, 200, 200],
                           Resources=Dictionary(Font=Dictionary(F0=font)))
    for index, content in enumerate(pages):
        pdf.add_blank_page(page_size=(200, 200))
        pdf.pages[index].obj.Resources = Dictionary(Font=Dictionary(F0=font), XObject=Dictionary(Fm0=form))
        pdf.pages[index].obj.Contents = pdf.make_stream(content)
    pdf.save(path)


def numbered_pdf(path: Path, first: int, count: int, bookmark: str = "") -> None:
    """Pages told apart by width: first + 100, and so on."""
    pdf = pikepdf.Pdf.new()
    for number in range(first, first + count):
        pdf.add_blank_page(page_size=(100 + number, 200))
    pdf.pages[0].obj.Annots = Array([pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=[0, 0, 9, 9], Dest=[pdf.pages[-1].obj, Name.Fit]))])
    if bookmark:
        with pdf.open_outline() as outline:
            outline.root.append(pikepdf.OutlineItem(bookmark, count - 1))
    pdf.save(path)


def heavy_pdf(path: Path) -> None:
    """Pages of very different sizes: some 10 KB each, but the fourth 60 KB."""
    pdf = pikepdf.Pdf.new()
    for index in range(8):
        pdf.add_blank_page(page_size=(200, 200))
        size = 60_000 if index == 3 else 10_000
        noise = b"".join(struct.pack(">I", (index + 1) * 2654435761 * (at + 1) * (at + 7) % 2**32) for at in range(size // 4))
        pdf.pages[index].obj.Contents = pdf.make_stream(b"% " + noise.hex().encode()[:size] + b"\n")
    pdf.save(path, compress_streams=False)


def png(path: Path, colour: int, bits: int = 8, interlaced: bool = False, trns: bytes = b"") -> None:
    """A 5 by 3 PNG written by hand, for the kinds Pillow does not write."""
    parts = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour]
    width, height = 5, 3

    def row(xs: list[int], y: int) -> bytes:
        values = [(x * 40 + y * 60 + part * 30) % 256 if colour != 3 else (x + y) % 4 for x in xs for part in range(parts)]
        if bits == 16:
            return b"\0" + b"".join(struct.pack(">H", value * 257) for value in values)
        if bits == 8:
            return b"\0" + bytes(values)
        packed = "".join(format(value % (1 << bits), f"0{bits}b") for value in values)
        packed += "0" * (-len(packed) % 8)
        return b"\0" + bytes(int(packed[at:at + 8], 2) for at in range(0, len(packed), 8))

    rows = b""
    passes = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)] if interlaced else [(0, 0, 1, 1)]
    for x0, y0, dx, dy in passes:
        xs = list(range(x0, width, dx))
        if xs:
            rows += b"".join(row(xs, y) for y in range(y0, height, dy))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, colour, 0, 0, int(interlaced)))
    if colour == 3:
        data += chunk(b"PLTE", bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 9, 99, 199]))
    if trns:
        data += chunk(b"tRNS", trns)
    path.write_bytes(data + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def pictures(folder: Path) -> list[Path]:
    """Every kind of picture images_to_pdf reads."""
    colour = colours()
    turned = Image.Exif()
    turned[0x0112] = 6
    (folder / "photo.jpg").write_bytes(jpeg(colour))
    (folder / "turned.jpg").write_bytes(jpeg(colour, exif=turned))
    (folder / "ink.jpg").write_bytes(jpeg(colour.convert("CMYK")))
    (folder / "grey.jpg").write_bytes(jpeg(colour.convert("L")))
    colour.save(folder / "plain.png")
    names = ["photo.jpg", "turned.jpg", "ink.jpg", "grey.jpg", "plain.png"]
    for name, kind in {
        "palette": {"colour": 3, "bits": 2}, "deep": {"colour": 2, "bits": 16}, "bits": {"colour": 0, "bits": 1},
        "alpha": {"colour": 6}, "grey-alpha": {"colour": 4, "bits": 16}, "woven": {"colour": 2, "interlaced": True},
        "woven-palette": {"colour": 3, "bits": 4, "interlaced": True, "trns": b"\x00\x80"}, "key": {"colour": 0, "trns": b"\x00\x28"},
    }.items():
        png(folder / f"{name}.png", **kind)  # type: ignore[arg-type]
        names.append(f"{name}.png")
    return [folder / name for name in names]


def damaged(source: bytes) -> dict[str, bytes]:
    """The ways a PDF is damaged that repair puts right. source keeps its
    objects plain (no object streams)."""
    body = source[:source.rindex(b"xref")]
    body = body[:body.rindex(b"endobj") + 6]
    return {
        "bad-index": source.replace(b"startxref\n", b"startxref\n9"),
        "junk-first": b"HTTP/1.1 200 OK\r\n\r\n" + source,
        "no-header": source[source.index(b"\n") + 1:],
        "no-trailer": body,
        "no-catalog": body.replace(b"/Type /Catalog", b"/Type /Catalux"),
    }


def layered_pdf(path: Path) -> None:
    """Six pages 300 by 200 with one of everything a tool may have to carry
    along or take out: 1 a link, a highlight and a drawing; 2 turned, with an
    offset crop; 3 nothing but white; 4 a form field with no look of its own;
    5 an empty scan; 6 a dark one. Fonts come from the page tree. It has
    details, XMP, a script, two attachments and a bookmark."""
    pdf = pikepdf.Pdf.new()
    for _ in range(6):
        pdf.add_blank_page(page_size=(300, 200))
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding))
    shared = pdf.make_indirect(Dictionary(Font=Dictionary(PtF0=font)))
    for page in pdf.pages:
        page.obj.Resources = shared
    first, second, third, fourth, fifth, sixth = (page.obj for page in pdf.pages)
    first.Contents = pdf.make_stream(b"BT /PtF0 12 Tf 20 150 Td (Left) Tj 150 0 Td (Right) Tj ET")
    look = pdf.make_stream(b"1 1 0 rg 0 0 60 14 re f", Type=Name.XObject, Subtype=Name.Form, BBox=[0, 0, 60, 14])
    first.Annots = Array([pdf.make_indirect(one) for one in (
        Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=[170, 145, 210, 165], P=first, Dest=[sixth, Name.Fit]),
        Dictionary(Type=Name.Annot, Subtype=Name.Highlight, Rect=[20, 148, 80, 162], QuadPoints=[20, 162, 80, 162, 20, 148, 80, 148], AP=Dictionary(N=look)),
        Dictionary(Type=Name.Annot, Subtype=Name.Ink, Rect=[200, 20, 280, 60], InkList=[[200, 20, 280, 60], [200, 60, 280, 20]]),
        Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=[0, 0, 9, 9], A=Dictionary(S=Name.JavaScript, JS="app.alert(1)")),
    )])
    second.Rotate = 90
    second.CropBox = [10, 20, 290, 180]
    second.Contents = Array([pdf.make_stream(b"BT /PtF0 12 Tf 40 100 Td"), pdf.make_stream(b"(Turned) Tj ET 0 0 1 rg 20 30 40 40 re f")])
    third.Contents = pdf.make_stream(b"1 1 1 rg 0 0 300 200 re f BT /PtF0 12 Tf 20 20 Td ( ) Tj ET q 1 g 5 5 10 10 re f Q")
    field = pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Widget, FT=Name.Tx, T="who", V="Ada", DA="/PtF0 12 Tf 0 g", Rect=[20, 20, 120, 40], F=4,
                                         AA=Dictionary(F=Dictionary(S=Name.JavaScript, JS="app.alert(2)"))))
    fourth.Annots = Array([field])
    pdf.Root.AcroForm = Dictionary(Fields=[field], DR=Dictionary(Font=Dictionary(PtF0=font)), DA="/PtF0 12 Tf 0 g", NeedAppearances=True)
    paper = Image.new("L", (80, 60), 250)
    paper.putpixel((3, 3), 0)
    fifth.Resources = Dictionary(XObject=Dictionary(Scan=_picture(pdf, jpeg(paper), 80, 60, Name.DeviceGray, Filter=Name.DCTDecode)))
    fifth.Contents = pdf.make_stream(b"q 300 0 0 200 0 0 cm /Scan Do Q")
    ink = Image.new("1", (80, 60), 1)
    ink.paste(0, (10, 10, 40, 40))
    scan = _picture(pdf, ink.tobytes(), 80, 60, Name.DeviceGray)
    scan.BitsPerComponent = 1
    sixth.Resources = Dictionary(XObject=Dictionary(Scan=scan))
    sixth.Contents = pdf.make_stream(b"q 300 0 0 200 0 0 cm /Scan Do Q")
    pdf.attachments["notes.txt"] = b"some notes"
    pdf.attachments["data.bin"] = bytes(range(256))
    pdf.Root.Names.JavaScript = Dictionary(Names=["start", pdf.make_indirect(Dictionary(S=Name.JavaScript, JS="app.alert(3)"))])
    pdf.Root.OpenAction = Dictionary(S=Name.JavaScript, JS="app.alert(4)")
    pdf.Root.Metadata = pdf.make_stream(b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/></x:xmpmeta>', Type=Name.Metadata, Subtype=Name.XML)
    pdf.docinfo["/Title"] = "Layers"
    pdf.docinfo["/Author"] = "Ada"
    pdf.docinfo["/Producer"] = "A program"
    with pdf.open_outline() as outline:
        outline.root.append(pikepdf.OutlineItem("Second", 1))
    pdf.save(path)
