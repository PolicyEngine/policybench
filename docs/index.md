---
title: "PolicyBench"
---

# PolicyBench

**Max Ghenis** (PolicyEngine)

PolicyBench evaluates whether frontier language models can estimate household
tax and benefit outputs from household facts without tools. The canonical
manuscript is maintained in [`paper/index.qmd`](https://github.com/PolicyEngine/policybench/blob/main/paper/index.qmd)
and rendered to [`app/public/paper/policybench.pdf`](https://policybench.org/paper/policybench.pdf)
and [`app/public/paper/web/`](https://policybench.org/paper/web/).

This documentation site is a thin index for operational material that does
not belong in the manuscript:

- [Benchmark card](benchmark_card.md): scope, response contract, snapshot policy,
  naming discipline, and minimum reporting standard.
- [The facts that prompts leave open](open_facts.md): every fact that can change
  an answer and that a prompt doesn't settle, with the answers that count.
- [How PolicyBench decided which answers count](open_facts_method.md): the rule,
  and the maintainer's own decisions.
- [Disclosures](disclosures.md): who did the work behind a release, and what a
  new rule does to the scores.
- [Results runbook](results.md): CLI invocations, output artefacts, and
  interpretation notes for local runs.
- [Reading the paper](paper.md): how the rendered manuscript, snapshot
  artefacts, and reproducibility manifests fit together.

The live leaderboard, scenario explorer, and per-model failure-mode views are
hosted at <https://policybench.org>.

```{tableofcontents}
```
