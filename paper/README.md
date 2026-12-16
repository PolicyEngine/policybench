# PolicyBench paper

This directory is the single manuscript source for the PolicyBench preprint.

Outputs:
- `app/public/paper/policybench.pdf` for arXiv / SSRN
- `app/public/paper/web/index.html` for the web-paper export
- copied static assets under `app/public/paper/` for `policybench.org/paper`

Suggested workflow:

1. Install app dependencies if `app/node_modules` is absent:

   ```bash
   cd app && bun install --frozen-lockfile && cd ..
   ```

2. Install TeX for the PDF. The PDF needs KOMA-Script 3.49.3 or later, and
   TinyTeX 2026.10 ships 3.49.2, so update KOMA-Script after you install
   TinyTeX:

   ```bash
   quarto install tinytex
   tlmgr update --self
   tlmgr update koma-script
   ```

   Run TinyTeX's own `tlmgr`, from `~/Library/TinyTeX/bin/universal-darwin`
   on macOS or `~/.TinyTeX/bin/x86_64-linux` on x86-64 Linux, when another
   TeX installation such as MacTeX comes first on PATH. PR #209 rebuilt the
   PDF this way, and its LaTeX log read `LaTeX2e <2026-06-01>`,
   `scrartcl 2026/10/19 v3.49.3` and `hyperref 2026-06-17 v7.01r`.

3. Install the render environment and render the manuscript:

   ```bash
   uv sync --extra docs
   uv run python paper/render_paper.py
   ```

Notes:
- This scaffold assumes `quarto` and the app dependencies are installed
  separately. The renderer reads PolicyEngine design-system tokens from
  `app/node_modules/@policyengine/design-system/dist/tokens.css`.
- The render is hermetic: it uses the standard `python3` Jupyter kernel pinned
  to the invoking virtualenv (`render_paper.py` sets `QUARTO_PYTHON` and
  `JUPYTER_PREFER_ENV_PATH=1`), so it always executes this checkout's
  `policybench`. No user-level kernelspec needs to be registered. The render
  environment lives in the `docs` extra (`uv sync --extra docs`): ipykernel,
  nbclient and nbformat, the kernel and notebook runner that Quarto's Jupyter
  engine drives. It does not include jupyter-book, which builds only the
  separate `docs/` site; see "Paper and documentation site" in the top-level
  README.
- `render_paper.py` checks KOMA-Script before it runs Quarto, and refuses to
  render below 3.49.3. KOMA-Script 3.49.2 sets no hyperref anchor for the
  table of contents, Abstract, Appendix A or Competing interests, so the PDF's
  bookmarks and table-of-contents links for the last three point one page
  early. The check asks the TeX installation Quarto renders with: TinyTeX in
  Quarto's default location when that directory holds `tlmgr`, and otherwise
  the TeX on PATH, with `/Library/TeX/texbin` first. A refusal prints the two
  `tlmgr` commands with that installation's `tlmgr`.
  `tests/test_render_paper.py` also requires the committed PDF to carry
  3.49.3's anchors for those headings.
- The manuscript tables and figures read from the frozen source run exports
  under `paper/snapshot/20260501/runs/`.
- `app/src/data.json` is the live site export. For this snapshot it must match
  the committed source-run dashboard exports under `paper/snapshot/20260501/runs/`.
- Frozen manuscript inputs that need to be versioned live under
  `paper/snapshot/`. Keep that directory committed with the manuscript.
- `paper/render_paper.py` generates temporary figures internally, copies the
  retained PDF/web outputs into `app/public/paper/`, and removes temporary
  `paper/out/` and `paper/figures/` outputs before exiting. Those scratch
  directories are ignored; `app/public/paper/` is the served artifact set.
- The app route at `/paper` is a landing page for the manuscript and links to the rendered assets once they exist.
