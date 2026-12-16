"""Render the PolicyBench paper and publish static assets into the app."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER_DIR = ROOT / "paper"
PUBLIC_PAPER_DIR = ROOT / "app" / "public" / "paper"
PUBLIC_WEB_DIR = PUBLIC_PAPER_DIR / "web"
DESIGN_SYSTEM_TOKEN_CANDIDATES = (
    ROOT
    / "app"
    / "node_modules"
    / "@policyengine"
    / "design-system"
    / "dist"
    / "tokens.css",
    PAPER_DIR / "pe-tokens.css",
)
# KOMA-Script before 3.49.3 (scrartcl 2026/10/19) sets no hyperref anchor for
# four unnumbered headings: the table of contents, Abstract, Appendix A and
# Competing interests. In a PDF built with it, the bookmarks and
# table-of-contents links for the last three point one page early. TinyTeX
# 2026.10 ships 3.49.2 (PR #209).
KOMA_SCRIPT_MINIMUM = (3, 49, 3)
# scrartcl.cls declares its date and version on the lines after
# \ProvidesClass{\KOMAClassName}[%, e.g. "2026/10/19 v3.49.3 KOMA-Script". The
# LaTeX log prints the same words after "Document Class: scrartcl".
_KOMA_SCRIPT_CLASS_VERSION = re.compile(
    r"\\ProvidesClass\{[^}]*\}\[%?\s*\d{4}/\d{2}/\d{2}\s+v(\d+)\.(\d+)(?:\.(\d+))?"
)


def find_executable(name: str, fallbacks: list[Path]) -> str | None:
    path = shutil.which(name)
    if path is not None:
        return path
    for candidate in fallbacks:
        if candidate.exists():
            return str(candidate)
    return None


def koma_script_version(class_text: str) -> tuple[int, int, int] | None:
    """Read KOMA-Script's version from the text of scrartcl.cls.

    A version with two parts, such as v3.49, reads as v3.49.0. Returns None
    when the file declares no dated version.
    """
    match = _KOMA_SCRIPT_CLASS_VERSION.search(class_text)
    if match is None:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def koma_script_refusal(class_text: str, class_file: str) -> str | None:
    """Say why the render must not use this scrartcl.cls, or return None."""
    version = koma_script_version(class_text)
    if version is None:
        return f"Could not read KOMA-Script's version from {class_file}."
    if version < KOMA_SCRIPT_MINIMUM:
        found = ".".join(str(part) for part in version)
        return (
            f"{class_file} is KOMA-Script {found}, older than 3.49.3. Before "
            "3.49.3, KOMA-Script sets no hyperref anchor for the table of "
            "contents, Abstract, Appendix A or Competing interests, so the "
            "PDF's bookmarks and table-of-contents links for the last three "
            "point one page early."
        )
    return None


def quarto_tinytex_bin_dir() -> Path | None:
    """Return the TinyTeX bin directory Quarto renders PDFs with, if any.

    Quarto 1.9 runs LaTeX from a TinyTeX in its default location whenever
    that directory holds tlmgr, ahead of any TeX on PATH, unless the format
    sets latex-tinytex to false (tinyTexBinDir, hasTinyTex and texLiveCmd in
    quarto.js). The paper leaves latex-tinytex unset. So on a Mac with both
    MacTeX and TinyTeX, Quarto renders with TinyTeX, though main() puts
    /Library/TeX/texbin first on PATH.
    """
    if sys.platform == "darwin":
        bin_dir = Path.home() / "Library" / "TinyTeX" / "bin" / "universal-darwin"
    elif sys.platform.startswith("linux"):
        bin_dir = Path.home() / ".TinyTeX" / "bin" / f"{platform.machine()}-linux"
    elif sys.platform == "win32":
        app_dir = os.environ.get("APPDATA", "")
        if not re.fullmatch(r"[!-~]+", app_dir):
            app_dir = os.environ.get("ProgramData", "")
        bin_root = Path(app_dir) / "TinyTeX" / "bin"
        bin_dir = bin_root / "win32"
        if not bin_dir.exists():
            bin_dir = bin_root / "windows"
    else:
        return None
    if shutil.which("tlmgr", path=str(bin_dir)) is None:
        return None
    return bin_dir


def find_kpsewhich(env: dict[str, str]) -> str | None:
    """Find kpsewhich in the TeX installation Quarto renders PDFs with."""
    tinytex = quarto_tinytex_bin_dir()
    if tinytex is not None:
        return shutil.which("kpsewhich", path=str(tinytex))
    return shutil.which("kpsewhich", path=env.get("PATH"))


def check_koma_script(env: dict[str, str]) -> None:
    """Refuse to render when Quarto's TeX has KOMA-Script older than 3.49.3."""
    kpsewhich = find_kpsewhich(env)
    tlmgr = "tlmgr"
    install = "update"
    if kpsewhich is None:
        problem = (
            "Found no kpsewhich in the TeX installation Quarto would use. "
            "Install TinyTeX with `quarto install tinytex`."
        )
    else:
        tlmgr = shutil.which("tlmgr", path=str(Path(kpsewhich).parent)) or tlmgr
        found = subprocess.run(
            [kpsewhich, "scrartcl.cls"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        class_file = found.stdout.strip()
        if found.returncode != 0 or not class_file:
            problem = f"{kpsewhich} found no scrartcl.cls."
            install = "install"
        else:
            problem = koma_script_refusal(
                Path(class_file).read_text(encoding="utf-8", errors="replace"),
                class_file,
            )
    if problem is None:
        return
    raise SystemExit(
        f"{problem}\n"
        "The PDF needs KOMA-Script 3.49.3 or later. Run\n\n"
        f"    {tlmgr} update --self\n"
        f"    {tlmgr} {install} koma-script\n\n"
        "then rerun `uv run python paper/render_paper.py`. paper/README.md "
        "lists the TeX setup."
    )


def copy_if_exists(source: Path, destination: Path) -> None:
    if not source.exists():
        return
    if source.resolve() == destination.resolve():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def copy_tree(source: Path, destination: Path) -> None:
    if not source.exists():
        return
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def ensure_web_index(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    index_path = destination / "index.html"
    if index_path.exists():
        return

    index_path.write_text(
        """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>PolicyBench paper</title>
    <style>
      :root {
        color-scheme: dark;
        --bg: #0a1013;
        --panel: #10181d;
        --border: rgba(255,255,255,0.1);
        --text: #f3f7fa;
        --muted: #a9b8c2;
        --accent: #7dd3a7;
      }
      * { box-sizing: border-box; }
      body {
        margin: 0;
        font-family: Inter, ui-sans-serif, system-ui, sans-serif;
        background: var(--bg);
        color: var(--text);
      }
      header {
        position: sticky;
        top: 0;
        z-index: 10;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
        padding: 0.9rem 1.25rem;
        border-bottom: 1px solid var(--border);
        background: rgba(10,16,19,0.92);
        backdrop-filter: blur(14px);
      }
      header a {
        color: inherit;
        text-decoration: none;
      }
      .brand {
        font-size: 1.2rem;
        font-weight: 700;
        letter-spacing: -0.02em;
      }
      .meta {
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.14em;
        color: var(--muted);
      }
      main {
        padding: 1rem;
      }
      .card {
        max-width: 1100px;
        margin: 0 auto;
        border: 1px solid var(--border);
        border-radius: 20px;
        background: var(--panel);
        overflow: hidden;
      }
      .actions {
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        padding: 1rem 1.25rem;
        border-bottom: 1px solid var(--border);
      }
      .actions p {
        margin: 0;
        color: var(--muted);
        font-size: 0.95rem;
      }
      .actions .links {
        display: flex;
        gap: 1rem;
        flex-wrap: wrap;
      }
      .actions .links a {
        color: var(--accent);
      }
      iframe {
        display: block;
        width: 100%;
        height: calc(100vh - 170px);
        border: 0;
        background: white;
      }
      @media (max-width: 640px) {
        .actions {
          flex-direction: column;
        }
        iframe {
          height: calc(100vh - 220px);
        }
      }
    </style>
  </head>
  <body>
    <header>
      <a class="brand" href="/">PolicyBench</a>
      <div class="meta">Paper</div>
    </header>
    <main>
      <section class="card">
        <div class="actions">
          <p>Browser paper view. Download the PDF if the embed
is slow on your device.</p>
          <div class="links">
            <a href="/paper/policybench.pdf">Download PDF</a>
            <a href="/paper">Paper landing</a>
          </div>
        </div>
        <iframe src="/paper/policybench.pdf" title="PolicyBench paper PDF"></iframe>
      </section>
    </main>
  </body>
</html>
""",
        encoding="utf-8",
    )


def remove_public_web_extras(destination: Path) -> None:
    """Keep only the public manuscript files that the app serves."""
    for filename in [
        "index-preview.html",
        "index.embed.ipynb",
        "index.out.ipynb",
        "index.qmd",
    ]:
        path = destination / filename
        if path.exists():
            path.unlink()


def set_public_web_base_href(destination: Path) -> None:
    """Make paper-relative assets work at both /paper/web and index.html."""
    index_path = destination / "index.html"
    html = index_path.read_text(encoding="utf-8")
    base_href = '<base href="/paper/web/">'
    if base_href in html:
        return
    index_path.write_text(
        html.replace("<head>", f"<head>\n{base_href}", 1),
        encoding="utf-8",
    )


def main() -> None:
    quarto = find_executable(
        "quarto",
        [
            Path.home() / "quarto" / "bin" / "quarto",
            Path("/opt/homebrew/bin/quarto"),
            Path("/usr/local/bin/quarto"),
        ],
    )
    if quarto is None:
        raise SystemExit(
            "Quarto is not installed. Install it first, then rerun "
            "`uv run python paper/render_paper.py`."
        )

    env = dict(os.environ)
    tex_bin = Path("/Library/TeX/texbin")
    if tex_bin.exists():
        env["PATH"] = f"{tex_bin}:{env.get('PATH', '')}"
    # Pin the Jupyter engine to the invoking virtualenv so the render always
    # executes this checkout's policybench. QUARTO_PYTHON selects the
    # interpreter; QUARTO_PYTHON alone is not enough because Quarto resolves the
    # `python3` kernel by name and a user-level kernelspec
    # (~/Library/Jupyter/kernels/python3) can shadow the venv's own kernel and
    # point at an unrelated checkout. JUPYTER_PREFER_ENV_PATH=1 makes Jupyter
    # search the venv's share/jupyter ahead of the user directory, so the
    # `python3` kernelspec resolves to this venv. On a clean machine (e.g. CI)
    # the venv kernelspec wins anyway; setting it here keeps every invocation
    # hermetic.
    env["QUARTO_PYTHON"] = sys.executable
    env["JUPYTER_PREFER_ENV_PATH"] = "1"
    check_koma_script(env)

    snapshot_runs = ROOT / "paper" / "snapshot" / "20260501" / "runs"
    if not snapshot_runs.exists():
        raise SystemExit("Missing paper/snapshot/20260501/runs for manuscript tables.")
    subprocess.run(
        [sys.executable, str(PAPER_DIR / "generate_figures.py")],
        check=True,
        cwd=ROOT,
        env=env,
    )
    design_system_tokens = next(
        (
            candidate
            for candidate in DESIGN_SYSTEM_TOKEN_CANDIDATES
            if candidate.exists()
        ),
        None,
    )
    if design_system_tokens is None:
        raise SystemExit(
            "Missing PolicyEngine design tokens. Checked "
            f"{', '.join(str(path) for path in DESIGN_SYSTEM_TOKEN_CANDIDATES)}. "
            "Run `bun install --frozen-lockfile` in app first."
        )
    copy_if_exists(design_system_tokens, PAPER_DIR / "pe-tokens.css")

    html_out_dir = PAPER_DIR / "out" / "web"
    pdf_out_dir = PAPER_DIR / "out" / "pdf"
    if html_out_dir.exists():
        shutil.rmtree(html_out_dir)
    if pdf_out_dir.exists():
        shutil.rmtree(pdf_out_dir)

    subprocess.run(
        [
            quarto,
            "render",
            "index.qmd",
            "--to",
            "html",
            "--output-dir",
            str(html_out_dir),
        ],
        check=True,
        cwd=PAPER_DIR,
        env=env,
    )
    subprocess.run(
        [
            quarto,
            "render",
            "index.qmd",
            "--to",
            "pdf",
            "--output-dir",
            str(pdf_out_dir),
        ],
        check=True,
        cwd=PAPER_DIR,
        env=env,
    )

    copy_tree(html_out_dir, PUBLIC_WEB_DIR)
    ensure_web_index(PUBLIC_WEB_DIR)
    set_public_web_base_href(PUBLIC_WEB_DIR)
    remove_public_web_extras(PUBLIC_WEB_DIR)

    pdf_candidates = [
        pdf_out_dir / "policybench.pdf",
        pdf_out_dir / "index.pdf",
    ]
    for candidate in pdf_candidates:
        if candidate.exists():
            copy_if_exists(candidate, PUBLIC_PAPER_DIR / "policybench.pdf")
            break

    shutil.rmtree(PAPER_DIR / "out", ignore_errors=True)
    shutil.rmtree(PAPER_DIR / "figures", ignore_errors=True)

    print("Rendered paper assets into app/public/paper")


if __name__ == "__main__":
    main()
