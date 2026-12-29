"""paper/render_paper.py refuses to render with KOMA-Script older than 3.49.3.

KOMA-Script 3.49.2, which TinyTeX 2026.10 ships, sets no hyperref anchor for
the table of contents, Abstract, Appendix A or Competing interests, so the PDF's
bookmarks and table-of-contents links for the last three point one page early
(PR #209). The tests fake lualatex, kpsewhich and tlmgr with shell scripts, so
they need no TeX installation.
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
# The committed paper's section* destinations under KOMA-Script 3.49.3, as the
# hand-off at
# https://github.com/PolicyEngine/policybench/pull/209#issuecomment-6598733406
# lists them: .1, .2, .5 and .6 are the new anchors for the table of contents,
# Abstract, Appendix A and Competing interests, and .4 and .7 are the
# \phantomsection anchors for open-weight-lag and refs, which 3.49.2 numbered
# .2 and .3. A PDF built with 3.49.2 has only section*.2 and section*.3.
# Each unnumbered heading inside an appendix counts too, as subsection*.N, so the
# numbers of Competing interests and refs grow with the appendices. They are the
# last two, one after the other. Since release dashboard-data-20261229 .6 is
# Appendix B, the facts that prompts leave open.
KOMA_SCRIPT_3_49_3_ANCHORS = [1, 2, 4, 5, 6]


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


_EXECUTE = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH


def _script(path: Path, body: str, executable: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n")
    mode = path.stat().st_mode
    path.chmod(mode | _EXECUTE if executable else mode & ~_EXECUTE)
    return path


def _fake_tex(
    bin_dir: Path,
    class_text: str | None,
    *,
    engine: bool = True,
    kpsewhich: bool = True,
) -> Path:
    """A TeX bin directory whose kpsewhich finds a scrartcl.cls with class_text.

    Like kpsewhich, the fake prefers ./scrartcl.cls in its working directory
    and answers only `-progname=lualatex scrartcl.cls`. With class_text None,
    it finds no scrartcl.cls: it prints nothing and exits 1. Returns the
    directory with symlinks resolved, as the check names it.
    """
    _script(bin_dir / "tlmgr", "exit 0")
    bin_dir = bin_dir.resolve()
    if engine:
        _script(bin_dir / "lualatex", "exit 0")
    if not kpsewhich:
        return bin_dir
    if class_text is None:
        _script(bin_dir / "kpsewhich", "exit 1")
        return bin_dir
    class_file = bin_dir.parent / "texmf-dist" / "scrartcl.cls"
    class_file.parent.mkdir(parents=True, exist_ok=True)
    class_file.write_text(class_text)
    _script(
        bin_dir / "kpsewhich",
        '[ "$1" = -progname=lualatex ] && [ "$2" = scrartcl.cls ] || exit 2\n'
        "if [ -f ./scrartcl.cls ]; then echo ./scrartcl.cls; exit 0; fi\n"
        f'printf "%s\\n" "{class_file}"',
    )
    return bin_dir


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """An empty HOME, so Quarto would find no TinyTeX, and an empty paper/."""
    home = tmp_path / "home"
    home.mkdir()
    home = home.resolve()
    paper = tmp_path / "paper"
    paper.mkdir()
    paper = paper.resolve()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(render_paper, "PAPER_DIR", paper)
    return SimpleNamespace(home=home, paper=paper)


def _refusal(env: dict[str, str]) -> str:
    with pytest.raises(SystemExit) as refused:
        render_paper.check_koma_script(env)
    return str(refused.value)


@pytest.mark.parametrize(
    ("version", "date", "expected"),
    [
        ("3.49.2", "2026/02/02", (3, 49, 2)),
        ("3.49.3", "2026/10/19", (3, 49, 3)),
        ("3.49", "2025/08/15", (3, 49, 0)),
        ("3.26b", "2019/02/15", (3, 26, 0)),
        ("3.49.3a", "2026/11/01", (3, 49, 3)),
    ],
)
def test_reads_the_version_scrartcl_declares(version, date, expected):
    assert render_paper.koma_script_version(_class_text(version, date)) == expected


@pytest.mark.parametrize(
    ("class_text", "expected"),
    [
        # A commented-out declaration doesn't count.
        (
            "% \\ProvidesClass{\\KOMAClassName}[2026/10/19 v3.49.3 KOMA-Script]\n"
            + _class_text("3.49.2", "2026/02/02"),
            (3, 49, 2),
        ),
        # \\% is a control symbol and then a comment, so this one doesn't
        # count either.
        (
            "\\let\\savedcr\\\\% \\ProvidesClass{scrartcl}"
            "[2026/10/19 v3.49.3 KOMA-Script]\n" + _class_text("3.49.2", "2026/02/02"),
            (3, 49, 2),
        ),
        # \% and \\\% are escaped percent signs, so a declaration after them
        # counts.
        (
            "\\typeout{100\\%} \\ProvidesClass{scrartcl}"
            "[2026/10/19 v3.49.3 KOMA-Script]\n",
            (3, 49, 3),
        ),
        (
            "\\typeout{a\\\\\\%} \\ProvidesClass{scrartcl}"
            "[2026/10/19 v3.49.3 KOMA-Script]\n",
            (3, 49, 3),
        ),
        # Two active declarations are ambiguous, whichever comes first.
        (_class_text("3.49.2") + _class_text("3.49.3"), None),
        (_class_text("3.49.3") + _class_text("3.49.2"), None),
        (
            "\\ProvidesClass{other}[2026/10/19 v3.49.3 KOMA-Script]\n"
            + _class_text("3.49.2", "2026/02/02"),
            None,
        ),
        # Another class's declaration doesn't count.
        ("\\ProvidesClass{other}[2026/10/19 v3.49.3 KOMA-Script]\n", None),
        # The literal class name counts as \KOMAClassName does.
        ("\\ProvidesClass{scrartcl}[2026/10/19 v3.49.3 KOMA-Script]\n", (3, 49, 3)),
        # The optional argument must close.
        ("\\ProvidesClass{scrartcl}[2026/10/19 v3.49.3 KOMA-Script\n", None),
        # A beta of 3.49.3 isn't a release.
        (
            "\\ProvidesClass{\\KOMAClassName}[%\n"
            "  2026/10/07 v3.49.3 BETA KOMA-Script\n]\n",
            None,
        ),
        # An undated declaration isn't a release.
        (
            "\\ProvidesClass{\\KOMAClassName}[\\KOMAScriptVersion\\space class]\n",
            None,
        ),
    ],
)
def test_reads_the_one_active_scrartcl_release(class_text, expected):
    assert render_paper.koma_script_version(class_text) == expected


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
    assert refusal == (
        "Could not read a KOMA-Script release version from /tex/scrartcl.cls."
    )


def _older_than_3_49_3(major: int, minor: int, patch: int) -> bool:
    if major != 3:
        return major < 3
    if minor != 49:
        return minor < 49
    return patch < 3


_major = st.one_of(st.integers(0, 20), st.sampled_from([2, 3, 4]))
_minor = st.one_of(st.integers(0, 120), st.sampled_from([48, 49, 50]))
_patch = st.one_of(st.none(), st.integers(0, 120), st.sampled_from([2, 3, 4]))
_letter = st.sampled_from(["", "a", "b", "z"])
_date = st.dates(datetime.date(2000, 1, 1), datetime.date(2099, 12, 31))


@settings(max_examples=300, deadline=None, derandomize=True)
@given(major=_major, minor=_minor, patch=_patch, letter=_letter, day=_date)
@example(major=3, minor=49, patch=2, letter="", day=datetime.date(2026, 2, 2))
@example(major=3, minor=49, patch=3, letter="", day=datetime.date(2026, 10, 19))
@example(major=3, minor=49, patch=None, letter="", day=datetime.date(2025, 8, 15))
@example(major=3, minor=49, patch=2, letter="z", day=datetime.date(2026, 3, 1))
@example(major=3, minor=48, patch=99, letter="", day=datetime.date(2025, 1, 1))
@example(major=3, minor=50, patch=0, letter="", day=datetime.date(2027, 1, 1))
@example(major=3, minor=50, patch=None, letter="", day=datetime.date(2027, 1, 1))
@example(major=2, minor=99, patch=99, letter="", day=datetime.date(2020, 1, 1))
@example(major=4, minor=0, patch=0, letter="", day=datetime.date(2030, 1, 1))
def test_refuses_iff_the_version_is_older_than_3_49_3(major, minor, patch, letter, day):
    version = f"{major}.{minor}" if patch is None else f"{major}.{minor}.{patch}"
    class_text = _class_text(version + letter, day.strftime("%Y/%m/%d"))
    read = (major, minor, patch or 0)
    assert render_paper.koma_script_version(class_text) == read

    refusal = render_paper.koma_script_refusal(class_text, "/tex/scrartcl.cls")
    if _older_than_3_49_3(*read):
        assert refusal is not None
        assert f"KOMA-Script {'.'.join(map(str, read))}, older than 3.49.3" in (refusal)
    else:
        assert refusal is None


def test_refuses_3_49_2_and_names_both_tlmgr_commands(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text("3.49.2", "2026/02/02"))

    message = _refusal({"PATH": str(bin_dir)})

    assert "is KOMA-Script 3.49.2, older than 3.49.3" in message
    assert "Abstract, Appendix A or Competing interests" in message
    assert f"{bin_dir / 'tlmgr'} update --self\n" in message
    assert f"{bin_dir / 'tlmgr'} update koma-script\n" in message


def test_renders_with_3_49_3(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text("3.49.3"))

    assert render_paper.check_koma_script({"PATH": str(bin_dir)}) is None


@pytest.mark.parametrize(
    ("installed", "in_paper", "refused"),
    [("3.49.3", "3.49.2", True), ("3.49.2", "3.49.3", False)],
)
def test_reads_a_scrartcl_in_paper_as_latex_would(
    tmp_path, isolated, installed, in_paper, refused
):
    """LaTeX runs in paper/, so a scrartcl.cls there wins over the installed one."""
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text(installed))
    (isolated.paper / "scrartcl.cls").write_text(_class_text(in_paper))
    env = {"PATH": str(bin_dir)}

    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    message = _refusal(env)
    assert f"{isolated.paper / 'scrartcl.cls'} is KOMA-Script 3.49.2" in message
    assert "this copy in paper/ ahead of the installed class" in message
    assert "remove or update it" in message
    assert f"{bin_dir / 'tlmgr'} update koma-script\n" in message


def test_names_only_a_copy_in_paper_as_a_copy_to_remove(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text("3.49.2"))

    assert "remove or update it" not in _refusal({"PATH": str(bin_dir)})


def test_names_a_linked_copy_in_paper_as_a_copy_to_remove(tmp_path, isolated):
    """paper/scrartcl.cls shadows the installed class even as a symlink to a
    file elsewhere, so the advice goes by where LaTeX finds it."""
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", _class_text("3.49.3"))
    stale = tmp_path / "stale" / "scrartcl.cls"
    stale.parent.mkdir()
    stale.write_text(_class_text("3.49.2"))
    (isolated.paper / "scrartcl.cls").symlink_to(stale)

    message = _refusal({"PATH": str(bin_dir)})

    assert f"{isolated.paper / 'scrartcl.cls'} is KOMA-Script 3.49.2" in message
    assert "remove or update it" in message


@pytest.mark.parametrize(
    ("in_paper", "in_cwd", "refused"),
    [("3.49.2", "3.49.3", True), ("3.49.3", "3.49.2", False)],
)
@pytest.mark.parametrize("entry", ["tex/bin", ""])
def test_reads_relative_path_entries_from_paper(
    tmp_path, isolated, monkeypatch, entry, in_paper, in_cwd, refused
):
    """Quarto runs LaTeX in paper/, so a relative or empty PATH entry names a
    directory there, wherever render_paper.py itself was started."""
    elsewhere = tmp_path / "caller" / "elsewhere"
    in_paper_bin = _fake_tex(isolated.paper / entry, _class_text(in_paper))
    _fake_tex(elsewhere / entry, _class_text(in_cwd))
    monkeypatch.chdir(elsewhere)
    env = {"PATH": entry}

    assert render_paper.quarto_tex_bin_dir(env) == in_paper_bin
    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    message = _refusal(env)
    assert f"{in_paper_bin / 'tlmgr'} update koma-script\n" in message
    # An installation under paper/ isn't a copy of the class to remove.
    assert "remove or update it" not in message


@pytest.mark.parametrize(
    ("engine_version", "linked_kpsewhich_version", "refused"),
    [("3.49.2", "3.49.3", True), ("3.49.3", "3.49.2", False)],
)
def test_reads_the_installation_a_linked_lualatex_belongs_to(
    tmp_path, isolated, engine_version, linked_kpsewhich_version, refused
):
    """A bin directory of symlinks can mix installations. Kpathsea finds its
    files from where lualatex really lives, so that installation decides."""
    engine_tex = _fake_tex(tmp_path / "a" / "bin", _class_text(engine_version))
    other_tex = _fake_tex(tmp_path / "b" / "bin", _class_text(linked_kpsewhich_version))
    shared = tmp_path / "shared" / "bin"
    shared.mkdir(parents=True)
    (shared / "lualatex").symlink_to(engine_tex / "lualatex")
    (shared / "kpsewhich").symlink_to(other_tex / "kpsewhich")
    (shared / "tlmgr").symlink_to(other_tex / "tlmgr")
    env = {"PATH": str(shared)}

    assert render_paper.quarto_tex_bin_dir(env) == engine_tex
    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    assert f"{engine_tex / 'tlmgr'} update koma-script\n" in _refusal(env)


def test_quotes_a_tlmgr_path_with_a_space(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "Te X" / "bin", _class_text("3.49.2"))

    message = _refusal({"PATH": str(bin_dir)})

    assert f"    '{bin_dir / 'tlmgr'}' update --self\n" in message


@pytest.mark.parametrize(
    ("output", "status", "expected"),
    [
        (b"\\377\\376 not UTF-8", 1, "found no scrartcl.cls."),
        (b"/tex/\\377\\376/scrartcl.cls", 0, "Could not read /tex/"),
    ],
)
def test_refuses_on_kpsewhich_output_that_is_not_utf8(
    tmp_path, isolated, output, status, expected
):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", None)
    _script(
        bin_dir / "kpsewhich",
        f"printf '{output.decode('ascii')}\\n'; printf '\\377\\n' >&2; exit {status}",
    )

    message = _refusal({"PATH": str(bin_dir)})

    assert expected in message
    assert f"{bin_dir / 'tlmgr'} update --self\n" in message


def test_refuses_when_looking_fails(tmp_path, isolated, monkeypatch):
    """An error while looking refuses, rather than ending in a traceback."""

    def no_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(render_paper.Path, "home", staticmethod(no_home))

    message = _refusal({"PATH": str(tmp_path)})

    assert message.startswith(
        "Could not check the KOMA-Script that Quarto would use: "
        "Could not determine home directory.\n"
    )
    assert "    tlmgr update --self\n" in message


@pytest.mark.parametrize(
    ("kpsewhich_only", "with_engine", "refused"),
    [("3.49.3", "3.49.2", True), ("3.49.2", "3.49.3", False)],
)
def test_reads_the_tex_of_the_first_lualatex_on_path(
    tmp_path, isolated, kpsewhich_only, with_engine, refused
):
    """Quarto runs the first lualatex on PATH, so its kpsewhich is the one to ask,
    not an earlier kpsewhich from an installation without lualatex."""
    partial = _fake_tex(
        tmp_path / "partial" / "bin", _class_text(kpsewhich_only), engine=False
    )
    full = _fake_tex(tmp_path / "full" / "bin", _class_text(with_engine))
    env = {"PATH": f"{partial}:{full}"}

    assert render_paper.quarto_tex_bin_dir(env) == full
    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    assert f"{full / 'tlmgr'} update koma-script\n" in _refusal(env)


def test_refuses_when_kpsewhich_finds_no_scrartcl(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", None)

    message = _refusal({"PATH": str(bin_dir)})

    assert f"{bin_dir / 'kpsewhich'} found no scrartcl.cls." in message
    assert f"{bin_dir / 'tlmgr'} update --self\n" in message
    assert f"{bin_dir / 'tlmgr'} install koma-script\n" in message


def test_refuses_when_the_class_kpsewhich_names_is_gone(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", None)
    gone = tmp_path / "gone" / "scrartcl.cls"
    _script(bin_dir / "kpsewhich", f'printf "%s\\n" "{gone}"')

    message = _refusal({"PATH": str(bin_dir)})

    assert message.startswith(f"Could not read {gone}: ")
    assert f"{bin_dir / 'tlmgr'} update koma-script\n" in message


def test_refuses_when_kpsewhich_cannot_run(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", None)
    kpsewhich = bin_dir / "kpsewhich"
    kpsewhich.write_bytes(b"\x7fELF not a program\n")

    message = _refusal({"PATH": str(bin_dir)})

    assert message.startswith(f"Could not run {kpsewhich}: ")
    assert f"{bin_dir / 'tlmgr'} update koma-script\n" in message


def test_refuses_when_the_engine_has_no_kpsewhich(tmp_path, isolated):
    bin_dir = _fake_tex(tmp_path / "tex" / "bin", None, kpsewhich=False)

    message = _refusal({"PATH": str(bin_dir)})

    assert f"Found no kpsewhich in {bin_dir}, where Quarto runs LaTeX." in message
    assert f"{bin_dir / 'tlmgr'} update koma-script\n" in message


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


def test_refuses_without_a_tex_installation(tmp_path, isolated, quarto_platform):
    """With no engine at all, the message points at TinyTeX's future tlmgr."""
    empty = tmp_path / "empty"
    empty.mkdir()

    message = _refusal({"PATH": str(empty)})

    tlmgr = isolated.home / TINYTEX_BIN[quarto_platform] / "tlmgr"
    assert "Found no lualatex for Quarto's PDF render." in message
    assert "quarto install tinytex" in message
    assert f"    {tlmgr} update --self\n" in message
    assert f"    {tlmgr} update koma-script\n" in message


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
    tmp_path, isolated, quarto_platform, tinytex, on_path, refused
):
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], _class_text(tinytex)
    )
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text(on_path))
    env = {"PATH": str(path_bin)}

    assert render_paper.quarto_tinytex_bin_dir() == tinytex_bin
    assert render_paper.quarto_tex_bin_dir(env) == tinytex_bin
    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    assert f"{tinytex_bin / 'tlmgr'} update koma-script\n" in _refusal(env)


def test_counts_a_tinytex_whose_tlmgr_exists_but_cannot_run(
    tmp_path, isolated, quarto_platform
):
    """Quarto's hasTinyTex checks only that tlmgr exists."""
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], _class_text("3.49.2")
    )
    _script(tinytex_bin / "tlmgr", "exit 0", executable=False)
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text("3.49.3"))
    env = {"PATH": str(path_bin)}

    assert render_paper.quarto_tex_bin_dir(env) == tinytex_bin
    assert "is KOMA-Script 3.49.2" in _refusal(env)


@pytest.mark.parametrize(
    ("tinytex", "on_path", "refused"),
    [("3.49.2", "3.49.3", True), ("3.49.3", "3.49.2", False)],
)
def test_counts_a_tinytex_tlmgr_it_may_not_stat_as_present(
    tmp_path, isolated, quarto_platform, tinytex, on_path, refused
):
    """Quarto's existsSync answers true when stat is denied permission: the
    tlmgr is there, though it can't be read. TinyTeX's tlmgr is a symlink
    into texmf-dist, so a directory there that can't be read does this."""
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], _class_text(tinytex)
    )
    locked = tmp_path / "locked"
    _script(locked / "tlmgr.pl", "exit 0")
    (tinytex_bin / "tlmgr").unlink()
    (tinytex_bin / "tlmgr").symlink_to(locked / "tlmgr.pl")
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text(on_path))
    env = {"PATH": str(path_bin)}

    locked.chmod(0)
    try:
        assert render_paper.quarto_tinytex_bin_dir() == tinytex_bin
        if refused:
            message = _refusal(env)
            assert f"{tinytex_bin / 'tlmgr'} update koma-script\n" in message
        else:
            assert render_paper.check_koma_script(env) is None
    finally:
        locked.chmod(0o755)


def test_treats_a_tinytex_tlmgr_that_loops_as_absent(
    tmp_path, isolated, quarto_platform
):
    """Any stat error but a permission error counts as absence in Quarto."""
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], _class_text("3.49.2")
    )
    (tinytex_bin / "tlmgr").unlink()
    (tinytex_bin / "tlmgr").symlink_to(tinytex_bin / "tlmgr")
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text("3.49.3"))
    env = {"PATH": str(path_bin)}

    assert render_paper.quarto_tinytex_bin_dir() is None
    assert render_paper.check_koma_script(env) is None


@pytest.mark.parametrize(
    ("linked_engine", "tinytex_kpsewhich", "refused"),
    [("3.49.2", "3.49.3", True), ("3.49.3", "3.49.2", False)],
)
def test_reads_the_installation_a_tinytex_lualatex_links_to(
    tmp_path, isolated, quarto_platform, linked_engine, tinytex_kpsewhich, refused
):
    """Quarto runs TinyTeX's lualatex by its path, and kpathsea follows it
    through any symlink, as for a lualatex on PATH."""
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], _class_text(tinytex_kpsewhich)
    )
    other = _fake_tex(tmp_path / "other" / "bin", _class_text(linked_engine))
    (tinytex_bin / "lualatex").unlink()
    (tinytex_bin / "lualatex").symlink_to(other / "lualatex")
    env = {"PATH": str(tmp_path / "home")}

    assert render_paper.quarto_tinytex_bin_dir() == tinytex_bin
    assert render_paper.quarto_tex_bin_dir(env) == other
    if not refused:
        assert render_paper.check_koma_script(env) is None
        return
    assert f"{other / 'tlmgr'} update koma-script\n" in _refusal(env)


def test_ignores_a_tinytex_without_tlmgr(tmp_path, isolated, quarto_platform):
    """Quarto counts a TinyTeX only when its bin directory holds tlmgr."""
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], _class_text("3.49.2")
    )
    (tinytex_bin / "tlmgr").unlink()
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text("3.49.3"))
    env = {"PATH": str(path_bin)}

    assert render_paper.quarto_tinytex_bin_dir() is None
    assert render_paper.quarto_tex_bin_dir(env) == path_bin
    assert render_paper.check_koma_script(env) is None


def test_names_tinytex_tlmgr_when_tinytex_lacks_kpsewhich(
    tmp_path, isolated, quarto_platform
):
    """A partial TinyTeX still picks the tlmgr the message names."""
    tinytex_bin = _fake_tex(
        isolated.home / TINYTEX_BIN[quarto_platform], None, kpsewhich=False
    )
    path_bin = _fake_tex(tmp_path / "texlive" / "bin", _class_text("3.49.3"))

    message = _refusal({"PATH": str(path_bin)})

    assert f"Found no kpsewhich in {tinytex_bin}" in message
    assert f"    {tinytex_bin / 'tlmgr'} update --self\n" in message


@pytest.mark.parametrize(
    ("appdata", "made", "expected"),
    [
        (
            "Roaming",
            ["Roaming/TinyTeX/bin/windows/tlmgr.bat"],
            "Roaming/TinyTeX/bin/windows",
        ),
        (
            "Roaming",
            [
                "Roaming/TinyTeX/bin/win32/tlmgr.bat",
                "Roaming/TinyTeX/bin/windows/tlmgr.bat",
            ],
            "Roaming/TinyTeX/bin/win32",
        ),
        # Quarto skips an APPDATA outside printable ASCII or with a space.
        (
            "App Data",
            ["ProgramData/TinyTeX/bin/windows/tlmgr.bat"],
            "ProgramData/TinyTeX/bin/windows",
        ),
        # On Windows, Quarto looks for tlmgr.bat, not tlmgr.
        ("Roaming", ["Roaming/TinyTeX/bin/windows/tlmgr"], None),
    ],
)
def test_finds_tinytex_where_quarto_does_on_windows(
    tmp_path, monkeypatch, appdata, made, expected
):
    monkeypatch.setattr(render_paper, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("APPDATA", str(tmp_path / appdata))
    monkeypatch.setenv("ProgramData", str(tmp_path / "ProgramData"))
    for tlmgr in made:
        _script(tmp_path / tlmgr, "exit 0")

    found = render_paper.quarto_tinytex_bin_dir()

    assert found == (None if expected is None else tmp_path / expected)


class _FirstSubprocess(Exception):
    pass


def test_main_checks_koma_script_with_quartos_environment_first(monkeypatch):
    """main() checks before its first subprocess, with the env dict it passes on."""
    events = []

    def check(env):
        events.append(("check", env))

    def run(args, **kwargs):
        events.append(("run", kwargs["env"]))
        raise _FirstSubprocess

    monkeypatch.setattr(render_paper, "find_executable", lambda *_: "/bin/quarto")
    monkeypatch.setattr(render_paper, "check_koma_script", check)
    monkeypatch.setattr(render_paper.subprocess, "run", run)

    with pytest.raises(_FirstSubprocess):
        render_paper.main()

    assert [kind for kind, _ in events] == ["check", "run"]
    assert events[1][1] is events[0][1]
    assert events[0][1]["QUARTO_PYTHON"] == sys.executable


def test_main_runs_nothing_when_the_check_refuses(monkeypatch):
    """A refusal stops main() before its first subprocess.

    The fake subprocess raises, so main() stops there even without the check
    and never reaches the steps that delete or rewrite files in the checkout.
    """

    def refuse(env):
        raise SystemExit("KOMA-Script check")

    def run(*args, **kwargs):
        raise _FirstSubprocess

    monkeypatch.setattr(render_paper, "find_executable", lambda *_: "/bin/quarto")
    monkeypatch.setattr(render_paper, "check_koma_script", refuse)
    monkeypatch.setattr(render_paper.subprocess, "run", run)

    with pytest.raises(SystemExit, match="KOMA-Script check"):
        render_paper.main()


def test_paper_leaves_quarto_tex_selection_at_its_defaults():
    """The check reads the TeX that Quarto runs only under Quarto's defaults.

    With latex-tinytex set to false, Quarto ignores its TinyTeX. With
    latex-auto-mk set to false, it hands LaTeX to pandoc, which runs the engine
    from PATH. Another pdf-engine changes the engine, and latex-input-paths
    changes TEXINPUTS. Each would leave the check reading the wrong file.
    """
    for source in (PAPER_DIR / "_quarto.yml", PAPER_DIR / "index.qmd"):
        text = source.read_text(encoding="utf-8")
        for option in ("latex-tinytex", "latex-auto-mk", "pdf-engine"):
            assert option not in text, (source.name, option)
        assert "latex-input-paths" not in text, source.name


def _pdf_texts(pdf: bytes) -> list[bytes]:
    """The PDF's bytes, then each of its streams inflated with zlib.

    LuaTeX writes the /Dests name tree into Flate-compressed object streams.
    """
    texts = [pdf]
    view = memoryview(pdf)
    for start in re.finditer(rb"stream\r?\n", pdf):
        try:
            texts.append(zlib.decompressobj().decompress(view[start.end() :]))
        except zlib.error:
            continue
    return texts


def _dests_keys(pdf: bytes) -> set[str]:
    """Keys in the leaves of the PDF's /Dests name tree.

    The search takes every /Names [(key) n 0 R ...] array, so it first
    requires /Dests to be the PDF's only name tree, and the file to carry no
    incremental update that could leave an old tree behind.
    """
    assert pdf.count(b"%%EOF") == 1
    texts = _pdf_texts(pdf)
    blob = b"\n".join(texts)
    assert len(re.findall(rb"/Dests\b", blob)) == 1
    assert len(re.findall(rb"<<\s*/Dests\s+\d+\s+\d+\s+R\s*>>", blob)) == 1
    keys = set()
    for text in texts:
        for leaf in re.finditer(rb"/Names\s*\[(.*?)\]", text, re.S):
            for key in re.findall(rb"\(([^()\\]*)\)\s*\d+\s+\d+\s+R", leaf.group(1)):
                keys.add(key.decode("latin-1"))
    return keys


def test_committed_pdf_has_the_koma_script_3_49_3_anchors():
    keys = _dests_keys(PAPER_PDF.read_bytes())

    assert "Doc-Start" in keys
    anchors = sorted(
        int(key.removeprefix("section*."))
        for key in keys
        if key.startswith("section*.")
    )
    *before, competing, refs = anchors
    assert before == KOMA_SCRIPT_3_49_3_ANCHORS, anchors
    assert refs == competing + 1, anchors
