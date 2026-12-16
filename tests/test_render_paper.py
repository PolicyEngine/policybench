"""paper/render_paper.py refuses to render with KOMA-Script older than 3.49.3.

KOMA-Script 3.49.2, which TinyTeX 2026.10 ships, sets no hyperref anchor for
the table of contents, Abstract, Appendix A or Competing interests, so the PDF's
bookmarks and table-of-contents links for the last three point one page early
(PR #209). The tests fake kpsewhich and tlmgr with shell scripts, so they need
no TeX installation.
"""

from __future__ import annotations

import datetime
import importlib.util
import re
import stat
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[1]
PAPER_DIR = ROOT / "paper"
PAPER_PDF = ROOT / "app" / "public" / "paper" / "policybench.pdf"
# KOMA-Script 3.49.3's destination names for its unnumbered headings in the
# committed paper, as the review at
# https://github.com/PolicyEngine/policybench/pull/209#issuecomment-6599969598
# lists them. A PDF built with 3.49.2 has only section*.2 and section*.3.
KOMA_SCRIPT_3_49_3_ANCHORS = {f"section*.{n}" for n in (1, 2, 4, 5, 6, 7)}


def _load_render_paper():
    spec = importlib.util.spec_from_file_location(
        "render_paper", PAPER_DIR / "render_paper.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


render_paper = _load_render_paper()


def _class_text(version: str, date: str = "2026/10/19") -> str:
    """The lines around the version in scrartcl.cls, as KOMA-Script ships them."""
    return (
        f"\\@CheckKOMAScriptVersion{{{date} v{version} KOMA-Script}}%\n"
        "\\newcommand*{\\KOMAClassName}{scrartcl}\n"
        "\\newcommand*{\\ClassName}{%\n"
        "  article%\n"
        "}\n"
        "\\ProvidesClass{\\KOMAClassName}[%\n"
        f"  {date} v{version} KOMA-Script\n"
        "  document class (\\ClassName)%\n"
        "]\n"
    )


def _script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _fake_tex(bin_dir: Path, class_text: str | None) -> Path:
    """A bin directory whose kpsewhich finds a scrartcl.cls with class_text.

    With class_text None, kpsewhich finds no scrartcl.cls, as kpsewhich does:
    it prints nothing and exits 1.
    """
    _script(bin_dir / "tlmgr", "exit 0")
    if class_text is None:
        _script(bin_dir / "kpsewhich", "exit 1")
        return bin_dir
    class_file = bin_dir.parent / "texmf-dist" / "scrartcl.cls"
    class_file.parent.mkdir(parents=True, exist_ok=True)
    class_file.write_text(class_text)
    _script(
        bin_dir / "kpsewhich",
        f'[ "$1" = scrartcl.cls ] || exit 2\nprintf "%s\\n" "{class_file}"',
    )
    return bin_dir


@pytest.fixture
def no_tinytex(tmp_path, monkeypatch):
    """Point HOME at an empty directory, so Quarto would find no TinyTeX."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.mark.parametrize(
    ("version", "date", "expected"),
    [
        ("3.49.2", "2026/02/02", (3, 49, 2)),
        ("3.49.3", "2026/10/19", (3, 49, 3)),
        ("3.49", "2025/08/15", (3, 49, 0)),
    ],
)
def test_reads_the_version_scrartcl_declares(version, date, expected):
    assert render_paper.koma_script_version(_class_text(version, date)) == expected


@pytest.mark.parametrize(
    "class_text",
    [
        "",
        "\\ProvidesClass{scrartcl}[\\KOMAScriptVersion\\space document class]\n",
        "\\ProvidesFile{scrartcl.cls}[2026/10/19 v3.49.3 KOMA-Script]\n",
        "\\@CheckKOMAScriptVersion{2026/10/19 v3.49.3 KOMA-Script}%\n",
    ],
)
def test_refuses_a_class_whose_version_it_cannot_read(class_text):
    assert render_paper.koma_script_version(class_text) is None
    refusal = render_paper.koma_script_refusal(class_text, "/tex/scrartcl.cls")
    assert refusal == "Could not read KOMA-Script's version from /tex/scrartcl.cls."


def _older_than_3_49_3(major: int, minor: int, patch: int) -> bool:
    if major != 3:
        return major < 3
    if minor != 49:
        return minor < 49
    return patch < 3


_major = st.one_of(st.integers(0, 20), st.sampled_from([2, 3, 4]))
_minor = st.one_of(st.integers(0, 120), st.sampled_from([48, 49, 50]))
_patch = st.one_of(st.none(), st.integers(0, 120), st.sampled_from([2, 3, 4]))
_date = st.dates(datetime.date(2000, 1, 1), datetime.date(2099, 12, 31))


@settings(max_examples=300, deadline=None, derandomize=True)
@given(major=_major, minor=_minor, patch=_patch, day=_date)
@example(major=3, minor=49, patch=2, day=datetime.date(2026, 2, 2))
@example(major=3, minor=49, patch=3, day=datetime.date(2026, 10, 19))
@example(major=3, minor=49, patch=None, day=datetime.date(2025, 8, 15))
@example(major=3, minor=48, patch=99, day=datetime.date(2025, 1, 1))
@example(major=3, minor=50, patch=0, day=datetime.date(2027, 1, 1))
@example(major=3, minor=50, patch=None, day=datetime.date(2027, 1, 1))
@example(major=2, minor=99, patch=99, day=datetime.date(2020, 1, 1))
@example(major=4, minor=0, patch=0, day=datetime.date(2030, 1, 1))
def test_refuses_iff_the_version_is_older_than_3_49_3(major, minor, patch, day):
    version = f"{major}.{minor}" if patch is None else f"{major}.{minor}.{patch}"
    class_text = _class_text(version, day.strftime("%Y/%m/%d"))
    read = (major, minor, patch or 0)
    assert render_paper.koma_script_version(class_text) == read

    refusal = render_paper.koma_script_refusal(class_text, "/tex/scrartcl.cls")
    if _older_than_3_49_3(*read):
        assert refusal is not None
        assert f"KOMA-Script {'.'.join(map(str, read))}, older than 3.49.3" in (refusal)
    else:
        assert refusal is None


def test_refuses_3_49_2_and_names_both_tlmgr_commands(tmp_path, no_tinytex):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text("3.49.2", "2026/02/02"))

    with pytest.raises(SystemExit) as refused:
        render_paper.check_koma_script({"PATH": str(bin_dir)})

    message = str(refused.value)
    assert "is KOMA-Script 3.49.2, older than 3.49.3" in message
    assert "Abstract, Appendix A or Competing interests" in message
    assert f"{bin_dir / 'tlmgr'} update --self\n" in message
    assert f"{bin_dir / 'tlmgr'} update koma-script\n" in message


def test_renders_with_3_49_3(tmp_path, no_tinytex):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text("3.49.3"))

    assert render_paper.check_koma_script({"PATH": str(bin_dir)}) is None


def test_refuses_when_kpsewhich_finds_no_scrartcl(tmp_path, no_tinytex):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", None)

    with pytest.raises(SystemExit) as refused:
        render_paper.check_koma_script({"PATH": str(bin_dir)})

    message = str(refused.value)
    assert f"{bin_dir / 'kpsewhich'} found no scrartcl.cls." in message
    assert f"{bin_dir / 'tlmgr'} update --self\n" in message
    assert f"{bin_dir / 'tlmgr'} install koma-script\n" in message


def test_refuses_without_a_tex_installation(tmp_path, no_tinytex):
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(SystemExit) as refused:
        render_paper.check_koma_script({"PATH": str(empty)})

    message = str(refused.value)
    assert "quarto install tinytex" in message
    assert "    tlmgr update --self\n" in message
    assert "    tlmgr update koma-script\n" in message


# Where Quarto 1.9 looks for its TinyTeX (tinyTexBinDir in quarto.js).
TINYTEX_BIN = {
    "darwin": Path("Library", "TinyTeX", "bin", "universal-darwin"),
    "linux": Path(".TinyTeX", "bin", "x86_64-linux"),
}


@pytest.fixture(params=sorted(TINYTEX_BIN))
def quarto_platform(request, monkeypatch):
    """Run render_paper's TinyTeX lookup as on macOS or on x86-64 Linux."""
    monkeypatch.setattr(render_paper, "sys", SimpleNamespace(platform=request.param))
    monkeypatch.setattr(render_paper.platform, "machine", lambda: "x86_64")
    return request.param


@pytest.mark.parametrize(
    ("tinytex", "on_path", "refused"),
    [
        # A Mac with TinyTeX updated and MacTeX's /Library/TeX/texbin on PATH
        # renders with TinyTeX, so the check passes.
        ("3.49.3", "3.49.2", False),
        ("3.49.2", "3.49.3", True),
    ],
)
def test_checks_the_tinytex_quarto_prefers_over_path(
    tmp_path, no_tinytex, quarto_platform, tinytex, on_path, refused
):
    tinytex_bin = _fake_tex(
        no_tinytex / TINYTEX_BIN[quarto_platform], _class_text(tinytex)
    )
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text(on_path))
    env = {"PATH": str(path_bin)}

    assert render_paper.quarto_tinytex_bin_dir() == tinytex_bin
    assert render_paper.find_kpsewhich(env) == str(tinytex_bin / "kpsewhich")
    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    with pytest.raises(SystemExit) as refusal:
        render_paper.check_koma_script(env)
    assert f"{tinytex_bin / 'tlmgr'} update koma-script\n" in str(refusal.value)


def test_ignores_a_tinytex_without_tlmgr(tmp_path, no_tinytex, quarto_platform):
    """Quarto counts a TinyTeX only when its bin directory holds tlmgr."""
    tinytex_bin = _fake_tex(
        no_tinytex / TINYTEX_BIN[quarto_platform], _class_text("3.49.2")
    )
    (tinytex_bin / "tlmgr").unlink()
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text("3.49.3"))
    env = {"PATH": str(path_bin)}

    assert render_paper.quarto_tinytex_bin_dir() is None
    assert render_paper.find_kpsewhich(env) == str(path_bin / "kpsewhich")
    assert render_paper.check_koma_script(env) is None


@pytest.mark.parametrize(
    ("appdata", "made", "expected"),
    [
        ("Roaming", ["Roaming/TinyTeX/bin/windows"], "Roaming/TinyTeX/bin/windows"),
        (
            "Roaming",
            ["Roaming/TinyTeX/bin/win32", "Roaming/TinyTeX/bin/windows"],
            "Roaming/TinyTeX/bin/win32",
        ),
        # Quarto skips an APPDATA outside printable ASCII or with a space.
        (
            "App Data",
            ["ProgramData/TinyTeX/bin/windows"],
            "ProgramData/TinyTeX/bin/windows",
        ),
    ],
)
def test_finds_tinytex_where_quarto_does_on_windows(
    tmp_path, monkeypatch, appdata, made, expected
):
    monkeypatch.setattr(render_paper, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("APPDATA", str(tmp_path / appdata))
    monkeypatch.setenv("ProgramData", str(tmp_path / "ProgramData"))
    for bin_dir in made:
        _script(tmp_path / bin_dir / "tlmgr", "exit 0")

    assert render_paper.quarto_tinytex_bin_dir() == tmp_path / expected


def test_main_checks_koma_script_before_it_runs_anything(monkeypatch):
    checked = []
    ran = []

    def refuse(env):
        checked.append(env)
        raise SystemExit("KOMA-Script check")

    monkeypatch.setattr(render_paper, "find_executable", lambda *_: "/bin/quarto")
    monkeypatch.setattr(render_paper, "check_koma_script", refuse)
    monkeypatch.setattr(
        render_paper.subprocess, "run", lambda *args, **kw: ran.append(args)
    )

    with pytest.raises(SystemExit, match="KOMA-Script check"):
        render_paper.main()

    assert ran == []
    # The check reads the environment main() hands Quarto.
    assert checked[0]["QUARTO_PYTHON"] == sys.executable
    assert checked[0]["JUPYTER_PREFER_ENV_PATH"] == "1"


def test_paper_leaves_quarto_tex_selection_at_its_defaults():
    """The check reads the TeX that Quarto runs only under Quarto's defaults.

    With latex-tinytex set to false, Quarto ignores its TinyTeX. With
    latex-auto-mk set to false, it hands LaTeX to pandoc, which runs the engine
    from PATH. Either would leave quarto_tinytex_bin_dir reading the wrong TeX.
    """
    for source in (PAPER_DIR / "_quarto.yml", PAPER_DIR / "index.qmd"):
        text = source.read_text(encoding="utf-8")
        assert "latex-tinytex" not in text, source.name
        assert "latex-auto-mk" not in text, source.name


def _pdf_name_tree_keys(pdf: bytes) -> set[str]:
    """Keys in the leaves of the PDF's name trees, read with zlib alone.

    LuaTeX writes the /Dests name tree into Flate-compressed object streams,
    so every stream is inflated and searched for /Names [(key) n 0 R ...]
    arrays. The paper's catalog holds no name tree but /Dests.
    """
    texts = [pdf]
    view = memoryview(pdf)
    for start in re.finditer(rb"stream\r?\n", pdf):
        try:
            texts.append(zlib.decompressobj().decompress(view[start.end() :]))
        except zlib.error:
            continue
    keys = set()
    for text in texts:
        for leaf in re.finditer(rb"/Names\s*\[(.*?)\]", text, re.S):
            for key in re.findall(rb"\(([^()\\]*)\)\s*\d+\s+\d+\s+R", leaf.group(1)):
                keys.add(key.decode("latin-1"))
    return keys


def test_committed_pdf_has_the_koma_script_3_49_3_anchors():
    keys = _pdf_name_tree_keys(PAPER_PDF.read_bytes())

    assert "Doc-Start" in keys
    assert KOMA_SCRIPT_3_49_3_ANCHORS <= keys, sorted(KOMA_SCRIPT_3_49_3_ANCHORS - keys)
