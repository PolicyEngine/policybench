"""Checks that read the committed paper PDF itself: its bookmarks, its table of
contents, its text and its one figure.

They call poppler's ``pdftotext`` and ``pdfimages`` and ``qpdf``, which the CI
test job installs (.github/workflows/ci.yml). Where a tool is missing they skip,
except under GitHub Actions, where a missing tool fails the test: a skip there
would leave the PDF unread, as it was before CI installed the tools.
"""

from __future__ import annotations

import difflib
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
PAPER_QMD = ROOT / "paper" / "index.qmd"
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
    # The PDF prints an apostrophe as a curly one.
    return " ".join(text.replace("\u2019", "'").split())


def _with_included(line: str) -> list[str]:
    """The lines of the file that a line includes, or the line itself."""
    match = re.fullmatch(r"\{\{< include (\S+) >\}\}", line.rstrip())
    if match is None:
        return [line]
    return (PAPER_QMD.parent / match[1]).read_text(encoding="utf-8").splitlines()


def qmd_prose_lines() -> list[str]:
    """The manuscript's lines outside its YAML front matter and code fences, with
    the files that it includes."""
    source = PAPER_QMD.read_text(encoding="utf-8").splitlines()
    lines = [line for outer in source for line in _with_included(outer)]
    if lines and lines[0].rstrip() == "---":
        closers = ("---", "...")
        end = next(i for i in range(1, len(lines)) if lines[i].rstrip() in closers)
        lines = lines[end + 1 :]
    prose, fence = [], ""
    for line in lines:
        marker = re.match(r"(`{3,}|~{3,})", line)
        if fence:
            closes = (
                marker
                and marker.group(1)[0] == fence[0]
                and len(marker.group(1)) >= len(fence)
                and not line[marker.end() :].strip()
            )
            if closes:
                fence = ""
        elif marker:
            fence = marker.group(1)
        else:
            prose.append(line)
    return prose


def qmd_headings() -> list[str]:
    """The manuscript's headings in order, without their {...} attributes. One
    marked ``.unlisted`` has no place in the contents, and no bookmark."""
    headings = []
    for line in qmd_prose_lines():
        match = re.match(r"#{1,6}\s+(.*?)\s*(?:\{([^}]*)\})?\s*$", line)
        if match and ".unlisted" not in (match.group(2) or "").split():
            headings.append(_words(match.group(1)))
    return headings


def qmd_le_formulas() -> list[str]:
    """The manuscript's inline-code spans that contain a "≤"."""
    return [
        _words(span)
        for line in qmd_prose_lines()
        for span in re.findall(r"`([^`]*≤[^`]*)`", line)
    ]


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


def checked_outline(pdf: Path) -> list[dict]:
    """The bookmarks, once they name the manuscript's headings, each once and in
    order, and each opens further down the paper than the one before. The
    navigation checks take their headings from here, so a missing, repeated or
    stray bookmark fails them instead of dropping out of the check, and two
    bookmarks can't share one heading (such as a wrapped "United States
    leaderboard" serving "United States" too)."""
    entries = outline_entries(pdf)
    backwards = [
        f"{before['title']!r} (page {before['page']}, y={before['top']:.1f}) "
        f"then {after['title']!r} (page {after['page']}, y={after['top']:.1f})"
        for before, after in zip(entries, entries[1:])
        if (after["page"], -after["top"]) <= (before["page"], -before["top"])
    ]
    assert not backwards, "bookmarks that don't move down the paper:\n" + "\n".join(
        backwards
    )
    titles = [entry["title"] for entry in entries]
    expected = qmd_headings()
    assert expected, f"found no headings in {PAPER_QMD}"
    repeated = sorted({title for title in titles if titles.count(title) > 1})
    assert not repeated, f"{pdf.name} repeats bookmarks: {repeated}"
    if titles != expected:
        diff = difflib.unified_diff(
            expected,
            titles,
            "paper/index.qmd headings",
            f"{pdf.name} bookmarks",
            lineterm="",
        )
        raise AssertionError(
            "the bookmarks are not the manuscript's headings:\n" + "\n".join(diff)
        )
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


def page_rows(pdf: Path, page: int) -> list[tuple[float, str]]:
    """The page's printed rows, top down, as (top in PDF points, text).

    pdftotext can split one printed row into several lines (a contents row's
    number, title and page), so lines whose top edges lie within 1 pt of a
    row's highest piece join that row, left to right."""
    _, lines = page_lines(pdf, page)
    rows: list[list[tuple[float, float, str]]] = []
    for line in sorted(lines, key=lambda line: -line[0]):
        if rows and rows[-1][0][0] - line[0] <= 1.0:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [
        (row[0][0], " ".join(piece[2] for piece in sorted(row, key=lambda p: p[1])))
        for row in rows
    ]


def rows_from_point(pdf: Path, page: int, top: float) -> list[str]:
    """The page's rows from the first whose top edge sits just below a
    bookmark's /XYZ point."""
    rows = page_rows(pdf, page)
    for i, (row_top, _) in enumerate(rows):
        if top - HEADING_BELOW_PT <= row_top <= top + HEADING_ABOVE_PT:
            return [text for _, text in rows[i:]]
    return []


def _strip_number(text: str) -> str:
    return re.sub(r"^\d+(\.\d+)*\s+", "", text)


def heading_text(rows: list[str], title: str) -> str:
    """The heading that starts the first row, without its section number. A
    heading that wraps continues on the next rows, so they join it while the
    joined text is still the start of the bookmark's title."""
    if not rows:
        return ""
    found = _strip_number(rows[0])
    for row in rows[1:]:
        if found == title or not title.startswith(found + " "):
            break
        found = f"{found} {row}"
    return found


def bookmark_problem(pdf: Path, entry: dict) -> str | None:
    rows = rows_from_point(pdf, entry["page"], entry["top"])
    if heading_text(rows, entry["title"]) == entry["title"]:
        return None
    return (
        f"{entry['title']!r} -> page {entry['page']} "
        f"at y={entry['top']:.1f} lands on {rows[0] if rows else None!r}"
    )


def bookmark_mismatches(pdf: Path) -> list[str]:
    problems = (bookmark_problem(pdf, entry) for entry in checked_outline(pdf))
    return [problem for problem in problems if problem]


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
    entries = checked_outline(pdf)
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
    lines = [_words(line) for line in front.splitlines() if line.strip()]
    # An entry whose title wraps prints on two or three lines, its page number
    # on the last; so each line is tried alone and joined with the next ones,
    # and the shortest join that reads as a whole entry counts.
    joins = [
        [" ".join(lines[i : i + n]) for n in (1, 2, 3) if i + n <= len(lines)]
        for i in range(len(lines))
    ]
    problems = []
    for entry in entries:
        pattern = re.compile(
            r"^(?:\d+(?:\.\d+)*\s+)?"
            + re.escape(entry["title"])
            + r"(?:\s*\.)*\s+(\d+)$"
        )
        printed = []
        for candidates in joins:
            match = next(filter(None, map(pattern.match, candidates)), None)
            if match:
                printed.append(int(match.group(1)))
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
    """Decode an opaque, 8-bit, non-interlaced RGB PNG with the standard library
    alone, and refuse any other kind rather than misread it."""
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
        elif kind == b"tRNS":
            raise AssertionError(f"{path}: transparency (tRNS) is not supported")
        elif kind == b"IEND":
            break
    assert header is not None, f"{path} has no IHDR chunk"
    width, height, depth, color, compression, filtering, interlace = header
    assert (depth, color, compression, filtering, interlace) == (8, 2, 0, 0, 0), (
        f"{path}: expected 8-bit RGB, standard compression and filtering, "
        f"no interlace; got {header}"
    )
    raw = zlib.decompress(bytes(idat))
    bpp, stride = 3, width * 3
    assert len(raw) == height * (stride + 1), (
        f"{path}: {len(raw)} bytes of pixel data, expected {height * (stride + 1)}"
    )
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
    pixels = data[match.end() :]
    assert len(pixels) == width * height * 3, f"{path}: truncated pixel data"
    return width, height, pixels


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
    table. Comparing pages alone catches those three. Reading the row at each
    bookmark's point also catches one that opens on the right page at the
    wrong heading."""
    problems = bookmark_mismatches(PAPER_PDF)
    assert not problems, "\n".join(problems)


def test_table_of_contents_prints_each_headings_page():
    """With too few LuaLaTeX passes the contents print the pages from the pass
    before the contents themselves took up space, one page low."""
    problems = toc_mismatches(PAPER_PDF)
    assert not problems, "\n".join(problems)


def test_pdf_text_has_no_missing_glyphs():
    """pdftotext returns U+FFFD where the PDF set a character its font lacks,
    such as a "≤" set in Latin Modern Roman. A sign the PDF dropped without
    a U+FFFD would still be missing, so each formula with a "≤" in the
    manuscript must also print whole, as a whole token ("|pred| ≤ 1" is not
    found in "|pred| ≤ 10"), and the PDF must print as many "≤" as the
    manuscript holds."""
    text = _run(_tool("pdftotext"), str(PAPER_PDF), "-")
    assert text.strip(), "pdftotext found no text in the PDF"
    missing = [line for line in text.splitlines() if "�" in line]
    assert not missing, "\n".join(missing)
    formulas = qmd_le_formulas()
    assert formulas, f'found no inline formula with a "≤" in {PAPER_QMD}'
    flat = _words(text)
    absent = [
        formula
        for formula in formulas
        if not re.search(r"(?<!\w)" + re.escape(formula) + r"(?!\w|\.\d)", flat)
    ]
    assert not absent, f"formulas missing from the PDF text: {absent}"
    # Counted over the whole manuscript, code included, so a "≤" that a code
    # cell prints counts on both sides.
    in_manuscript = PAPER_QMD.read_text(encoding="utf-8").count("≤")
    assert text.count("≤") == in_manuscript, (
        f'the PDF prints {text.count("≤")} "≤" and {PAPER_QMD.name} holds '
        f"{in_manuscript}: the PDF is stale, or a sign is lost"
    )


def test_pdf_figure_is_the_committed_web_figure(tmp_path):
    """The PDF's one raster is the committed web PNG, pixel for pixel, so the
    PDF and the web paper show the same figure. This catches a PDF rendered
    apart from the web paper on a host without Arial, which rasterizes the
    figure's labels in another font. It cannot catch a full render on such a
    host: paper/render_paper.py draws the figure once for both formats, so the
    committed PNG changes with it, in the pull request's diff."""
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
