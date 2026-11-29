---
name: facs-smoke-test
description: Fresh-clone the facspseudocolor repo (SansamLab/facspseudocolor) at a given ref and render real flow-cytometry reports for each registered real-data smoke-test dataset, covering all three plot_type modes (edu, ph3, poi) across their available report tiers. Produces pinned, checksummed, provenance-tracked run directories -- never commits real data to the repo. Use whenever a new facspseudocolor version needs to be manually verified against real data before release.
---

# facspseudocolor real-data smoke test

Manual (not CI, not a unit test) verification that a given facspseudocolor
commit/branch still produces correct-looking reports against real
flow-cytometry data. Real data never enters the facspseudocolor repo or any
git history -- it lives permanently in the Dropbox folders registered in
`scripts/datasets.json`, and each run creates a new, self-contained,
checksummed output directory next to its source dataset.

## When invoked

The user will typically say something like "smoke-test the new version" or
give a branch/PR/commit to test. Ask for the ref if it isn't given (default
to `main`).

1. Read `scripts/datasets.json` to see the current dataset registry --
   which datasets are `"ready"` vs `"blocked"`, and why.
2. Run:
   ```bash
   ~/.claude/skills/facs-smoke-test/scripts/run_all.sh <REPO_REF> [DATASET_ID|all]
   ```
   This clones the repo fresh at `<REPO_REF>` for *each* dataset run (full
   isolation between runs -- no shared install), installs it into an
   isolated `Rlib/`, renders the dataset's template with its `config.yml`,
   and writes `RUN_PROVENANCE.txt` + checksums into a new
   `<timestamp>_<dataset_id>_<ref>/` directory under that dataset's
   `runs_root`.
3. Report back: for each dataset, PASS/FAIL/SKIPPED and the path to the
   rendered HTML report. On FAIL, look at the failing run directory (an
   `INCOMPLETE` marker plus whatever got written) and the `quarto render`
   / `R CMD INSTALL` output to diagnose -- do not silently retry with
   different parameters or "fix" the dataset's config.yml to make it pass.
4. If the user wants to see a report, open the HTML file in the run
   directory or offer to send it via SendUserFile -- do not paste large
   report contents into chat.

## Registry maintenance

`scripts/datasets.json` is the source of truth for what gets tested. Each
entry has `id`, `status` (`"ready"` or `"blocked"`), `template`,
`input_dir` (a prepared analysis-input directory -- `config.yml` +
`flowjo_gated_csv/` + optional `all_events_csv/`, produced by a
dataset-specific FlowJo/FlowKit export step that is out of scope for this
skill), `runs_root` (where new run directories get created), and
`render_params` (extra `-P key=value` Quarto arguments).

When the user adds a new real dataset:
- Confirm a real, already-approved `input_dir` exists (this skill does not
  gate FCS files or choose scientific parameters -- that is a separate,
  reviewed step, e.g. an export script like
  `scripts/export_ph3_populations_template.py`, adapted per-dataset).
- Add a new entry to `datasets.json` rather than hardcoding a one-off path
  in conversation, so future smoke-test runs keep exercising it.
- If a dataset can't run yet (missing gate, undetermined scientific
  parameters, etc.), set `"status": "blocked"` with a specific
  `"blocked_reason"` rather than leaving it half-configured -- `run_all.sh`
  will skip it and report why.

## Dataset registry

`scripts/datasets.json` is gitignored: it names unpublished experiments and
holds absolute paths that are specific to one machine. Copy
`scripts/datasets.example.json` to `scripts/datasets.json` and fill it in.

Between them the registered datasets should cover all three `plot_type`
modes, since each exercises a different code path:

| `plot_type` | typical template |
|---|---|
| `edu` | `facs_edu_standard_v2.qmd` (Standard tier: cards, toggles, PDF downloads) |
| `edu` + `target_display_mode` | the matching relabelled Standard template |
| `ph3` | `facs_ph3_standard_v1.qmd` |
| `poi` | `facs_pseudocolor.qmd` (generic, `plot_type`-agnostic) |

When adding a dataset, prefer the existing Standard-tier report for its
`plot_type` if one exists. If none does, the generic `facs_pseudocolor.qmd`
works for any `plot_type` as a fallback, just without cards, toggles and
downloads.

## Hard rules

- Never copy, move, or reference real `.fcs`/`.wsp` files or gated CSVs
  into the facspseudocolor git repository or its worktree -- this skill
  only ever *reads* prepared inputs from Dropbox and *writes* run outputs
  back to Dropbox.
- Never invent scientific gating parameters, phase boundaries, or channel
  mappings to make a blocked dataset "work" -- surface the gap and ask.
- Each run gets a fresh `RUN_DIR`; never overwrite or delete a prior run's
  directory without the user's explicit go-ahead.
