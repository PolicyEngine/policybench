"""Checks that read the committed paper PDF itself: its bookmarks, its table of
contents, its text and its one figure.

They call poppler's ``pdftotext`` and ``pdfimages`` and ``qpdf``, which the CI
test job installs (.github/workflows/ci.yml). Where a tool is missing they skip,
except under GitHub Actions, where a missing tool fails the test: a skip there
would leave the PDF unread, as it was before CI installed the tools.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAPER_PDF = ROOT / "app" / "public" / "paper" / "policybench.pdf"
WEB_FIGURE = (
    ROOT / "app" / "public" / "paper" / "web" / "figures" / "positive_zero_scatter.png"
)

# Where a heading's top edge may sit relative to its bookmark's /XYZ point.
# Mid-page headings sit about 6 pt below theirs. At the top of a page hyperref
# moves the point down to the text block's top (y = 720), about 5 pt below the
# heading's top edge. The nearest other lines sit at least 13 pt away.
HEADING_BELOW_PT = 10.0
HEADING_ABOVE_PT = 8.0


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail(f"{name} is missing; the CI test job installs it")
        pytest.skip(f"{name} is not installed")
    return path


def _run(*args: str) -> str:
    return subprocess.run(list(args), check=True, capture_output=True, text=True).stdout


def _words(text: str) -> str:
    return " ".join(text.split())


def outline_entries(pdf: Path) -> list[dict]:
    """Every bookmark, depth first: its title, 1-based target page and /XYZ top."""
    data = json.loads(_run(_tool("qpdf"), "--json", "--json-key=outlines", str(pdf)))
    entries: list[dict] = []

    def walk(items: list[dict]) -> None:
        for item in items:
            dest = item.get("dest")
            if not (isinstance(dest, list) and len(dest) >= 4 and dest[1] == "/XYZ"):
                raise AssertionError(f"{item['title']!r} has no /XYZ target: {dest!r}")
            entries.append(
                {
                    "title": _words(item["title"]),
                    "page": item["destpageposfrom1"],
                    "top": float(dest[3]),
                }
            )
            walk(item.get("kids", []))

    walk(data["outlines"])
    return entries


def page_lines(pdf: Path, page: int) -> tuple[float, list[tuple[float, float, str]]]:
    """The page's height and its text lines as (top in PDF points, left, text)."""
    xhtml = _run(
        _tool("pdftotext"),
        "-bbox-layout",
        "-f",
        str(page),
        "-l",
        str(page),
        str(pdf),
        "-",
    )
    root = ET.fromstring(xhtml)
    ns = {"x": "http://www.w3.org/1999/xhtml"}
    page_el = root.find(".//x:page", ns)
    height = float(page_el.get("height"))
    lines = []
    for line in page_el.iterfind(".//x:line", ns):
        text = _words(" ".join(w.text or "" for w in line.iterfind("x:word", ns)))
        lines.append((height - float(line.get("yMin")), float(line.get("xMin")), text))
    return height, lines


def heading_at(pdf: Path, page: int, top: float) -> str | None:
    """The text line whose top edge sits just below a bookmark's /XYZ point."""
    _, lines = page_lines(pdf, page)
    near = [
        line
        for line in lines
        if top - HEADING_BELOW_PT <= line[0] <= top + HEADING_ABOVE_PT
    ]
    if not near:
        return None
    # pdftotext can split one printed line into several (a contents row's
    # number, title and page), so join every piece at the highest line's height.
    highest = max(line[0] for line in near)
    pieces = sorted(
        (line for line in lines if abs(line[0] - highest) <= 1.0),
        key=lambda line: line[1],
    )
    return " ".join(piece[2] for piece in pieces)


def _strip_number(text: str) -> str:
    return re.sub(r"^\d+(\.\d+)*\s+", "", text)


def bookmark_mismatches(pdf: Path) -> list[str]:
    problems = []
    for entry in outline_entries(pdf):
        line = heading_at(pdf, entry["page"], entry["top"])
        found = _strip_number(line or "")
        if not found or not entry["title"].startswith(found):
            problems.append(
                f"{entry['title']!r} -> page {entry['page']} "
                f"at y={entry['top']:.1f} lands on {line!r}"
            )
    return problems


def folio(pdf: Path, page: int) -> int:
    """The page number printed in the page's footer."""
    text = _run(
        _tool("pdftotext"), "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"
    )
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    assert lines and lines[-1].isdigit(), f"page {page} ends without a page number"
    return int(lines[-1])


def toc_mismatches(pdf: Path) -> list[str]:
    """Each table-of-contents entry's printed page against its heading's page."""
    entries = outline_entries(pdf)
    first_heading_page = min(entry["page"] for entry in entries)
    front = _run(
        _tool("pdftotext"),
        "-layout",
        "-f",
        "1",
        "-l",
        str(first_heading_page),
        str(pdf),
        "-",
    )
    lines = [_words(line) for line in front.splitlines()]
    problems = []
    for entry in entries:
        pattern = re.compile(
            r"^(?:\d+(?:\.\d+)*\s+)?"
            + re.escape(entry["title"])
            + r"(?:\s*\.)*\s+(\d+)$"
        )
        printed = [int(m.group(1)) for m in map(pattern.match, lines) if m]
        if len(printed) != 1:
            problems.append(f"{entry['title']!r}: {len(printed)} contents lines")
            continue
        actual = folio(pdf, entry["page"])
        if printed[0] != actual:
            problems.append(
                f"{entry['title']!r}: contents say {printed[0]}, heading is on {actual}"
            )
    return problems


def png_rgb_pixels(path: Path) -> tuple[int, int, bytes]:
    """Decode an 8-bit, non-interlaced RGB PNG with the standard library alone."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    pos, idat, header = 8, bytearray(), None
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
    width, height, depth, color, _, _, interlace = header
    assert (depth, color, interlace) == (8, 2, 0), (
        f"{path}: expected 8-bit RGB without interlace, got {header}"
    )
    raw = zlib.decompress(bytes(idat))
    bpp, stride = 3, width * 3
    out = bytearray(height * stride)
    prev = bytearray(stride)
    for row in range(height):
        start = row * (stride + 1)
        kind = raw[start]
        line = bytearray(raw[start + 1 : start + 1 + stride])
        if kind == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif kind == 2:
            line = bytearray((a + b) & 0xFF for a, b in zip(line, prev))
        elif kind == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif kind == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif kind != 0:
            raise AssertionError(f"{path}: unknown PNG filter {kind} in row {row}")
        out[row * stride : (row + 1) * stride] = line
        prev = line
    return width, height, bytes(out)


def ppm_pixels(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    match = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
    assert match, f"{path} is not an 8-bit binary PPM"
    width, height = int(match.group(1)), int(match.group(2))
    return width, height, data[match.end() :]


def pdf_images(pdf: Path) -> list[dict]:
    rows = _run(_tool("pdfimages"), "-list", str(pdf)).splitlines()[2:]
    images = []
    for row in rows:
        cols = row.split()
        images.append(
            {
                "page": int(cols[0]),
                "type": cols[2],
                "width": int(cols[3]),
                "height": int(cols[4]),
                "color": cols[5],
                "bpc": int(cols[7]),
            }
        )
    return images


def test_each_bookmark_opens_at_its_heading():
    """KOMA-Script 3.49.2 sets no anchor for unnumbered headings, so three
    bookmarks (and the matching contents links) open on the page and position
    of whatever anchor came before: the title page, the Conclusion heading and a
    table. A page-only check misses two of those three."""
    problems = bookmark_mismatches(PAPER_PDF)
    assert not problems, "\n".join(problems)


def test_table_of_contents_prints_each_headings_page():
    """With too few LuaLaTeX passes the contents print the pages from the pass
    before the contents themselves took up space, one page low."""
    problems = toc_mismatches(PAPER_PDF)
    assert not problems, "\n".join(problems)


def test_pdf_text_has_no_missing_glyphs():
    """pdftotext returns U+FFFD where the PDF set a character its font lacks,
    such as a "≤" set in Latin Modern Roman."""
    text = _run(_tool("pdftotext"), str(PAPER_PDF), "-")
    missing = [line for line in text.splitlines() if "�" in line]
    assert not missing, "\n".join(missing)


def test_pdf_figure_is_the_committed_web_figure(tmp_path):
    """The PDF's one raster is the committed web PNG, pixel for pixel. A render
    on a host without Arial rasterizes the figure's labels in another font."""
    images = pdf_images(PAPER_PDF)
    assert [image["type"] for image in images] == ["image"], images
    (image,) = images
    assert (image["color"], image["bpc"]) == ("rgb", 8), image
    prefix = tmp_path / "figure"
    _run(
        _tool("pdfimages"),
        "-f",
        str(image["page"]),
        "-l",
        str(image["page"]),
        str(PAPER_PDF),
        str(prefix),
    )
    (extracted,) = sorted(tmp_path.glob("figure-*.ppm"))
    assert ppm_pixels(extracted) == png_rgb_pixels(WEB_FIGURE)
