# facspseudocolor real-data smoke test — handoff document

**Purpose:** manually verify that a given `facspseudocolor` commit/branch
still produces correct-looking reports against real flow-cytometry data,
before release. This is deliberately **not** CI and **not** a unit test —
real patient/experiment data never enters the `facspseudocolor` git repo or
its history. It lives permanently in local Dropbox folders on this Mac, and
each test run writes a new, self-contained, checksummed output directory
next to its source dataset.

This document is written to be usable by any agent (human, Claude, ChatGPT,
etc.) with shell access on **this specific Mac** (`sansamc`'s machine) — it
does not depend on Claude Code or any Claude-specific tooling. Everything
referenced below is a plain file on disk.

---

## 1. What you need on this machine

Already confirmed present as of 2026-09-21:

| Tool | Path / version |
|---|---|
| R | `/usr/local/bin/R`, `/usr/local/bin/Rscript` — R 4.5.0 |
| Quarto | **not** on `PATH`; found at `/Applications/RStudio.app/Contents/Resources/app/quarto/bin/quarto` (bundled with RStudio). The run script auto-detects `PATH` first, then falls back to this exact path. If RStudio isn't installed, install Quarto CLI directly or update `run_facs_report.sh`'s fallback path. |
| git | `/usr/bin/git` — 2.39.5 |
| Python 3 | `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` — 3.13.2, with `flowkit` 1.3.2 and `flowio` 1.4.0 installed (needed only for the pH3 export script and the anonymizer, not for `run_all.sh` itself beyond small JSON-handling one-liners) |
| gh (GitHub CLI) | used only for checking PR/CI status when investigating a specific ref, not required to run the tests themselves |

The test scripts are plain POSIX-ish bash written to work under **bash 3.2**
(macOS's default `/bin/bash` — this machine has no Homebrew bash installed).
If you port this to a machine with a newer bash, it will still work, but
don't "modernize" the scripts with bash-4+ syntax (`mapfile`, etc.) without
re-testing on bash 3.2 too, since that's the actual runtime here.

---

## 2. Where everything lives

```
~/.claude/skills/facs-smoke-test/
├── SKILL.md                              # Claude-Code-specific skill description (safe to ignore if not using Claude Code)
├── HANDOFF.md                            # this file
└── scripts/
    ├── datasets.json                     # THE REGISTRY — source of truth for what gets tested
    ├── run_all.sh                        # orchestrator: loops over datasets.json, calls run_facs_report.sh per dataset
    ├── run_facs_report.sh                # does one dataset's clone+install+render+checksum+provenance
    └── export_ph3_populations.py         # FlowKit export script for the pH3 dataset (already run; kept for re-export if needed)
```

Real data and test outputs live in Dropbox, in the paths recorded in
`datasets.json` (see below) — never under this `~/.claude/skills/` directory
and never inside a `facspseudocolor` git checkout.

---

## 3. Running the tests

From a shell on this Mac:

```bash
~/.claude/skills/facs-smoke-test/scripts/run_all.sh <REPO_REF> [DATASET_ID|all]
```

- `REPO_REF` — required. A branch name (`main`), a PR head branch, or a full
  40-character commit SHA. If you pass a full SHA, the script verifies the
  actual checked-out commit matches exactly and fails loudly if not; for a
  branch name, it just records whatever commit that branch resolves to at
  clone time.
- `DATASET_ID` — optional, defaults to `all`. Pass one of the ids from
  `datasets.json` (see §4) to run just that one dataset.

Example — test `main` across every registered dataset:

```bash
~/.claude/skills/facs-smoke-test/scripts/run_all.sh main all
```

Example — test PR #33's branch against just the pH3 dataset:

```bash
~/.claude/skills/facs-smoke-test/scripts/run_all.sh <pr-branch-name> <dataset_id>
```

**What happens per dataset**, fully isolated from every other dataset and
every other run (nothing is shared or cached between runs — each one does a
fresh `git clone` and a fresh R package install into its own throwaway
library):

1. Verifies the dataset's prepared input files (see §4) against an existing
   checksum ledger if one exists (filtered to just the recognized input
   paths — see the comment block in `run_facs_report.sh` around line 104 for
   why that filtering matters).
2. Copies `config.yml`, `flowjo_gated_csv/`, and (if present)
   `all_events_csv/` into a new run directory named
   `<UTC timestamp>_<dataset_id>_<ref>/`, created **next to the dataset**
   under its registered `runs_root` — e.g.
   `.../<experiment>/20260921-153000_<dataset_id>_main/`.
3. `git clone`s `facspseudocolor` fresh and checks out `REPO_REF`.
4. `R CMD INSTALL`s it into an isolated `Rlib/` inside the run directory.
5. Renders the dataset's registered Quarto template with its `config.yml`
   and any extra `render_params`, into `<run dir>/report/`.
6. Writes `INPUT_SHA256SUMS.txt`, `REPORT_SHA256SUMS.txt`, and
   `RUN_PROVENANCE.txt` (repo URL, requested ref, actual checked-out commit,
   template, extra params, R/Quarto versions, UTC timestamp) into the run
   directory.
7. Marks the run `COMPLETE` (or leaves an `INCOMPLETE` marker plus whatever
   partial output exists, if something failed).

At the end, `run_all.sh` prints a summary table:

```
DATASET                  STATUS     REPORT / DETAIL
<edu dataset>            PASS       /path/.../report/facs_edu_standard_v2.html
<relabelled dataset>     PASS       /path/.../report/facs_cdc45_standard_v1.html
<ph3 dataset>            PASS       /path/.../report/facs_ph3_standard_v1.html
<poi dataset>            PASS       /path/.../report/facs_pseudocolor.html
```

Exit code is `0` only if every non-blocked dataset passed.

### On FAILURE

Look at:
- The full stdout/stderr of `run_all.sh` (it's verbose — `R CMD INSTALL` and
  `quarto render` output is not suppressed).
- The failing run directory: an `INCOMPLETE` marker plus whatever files got
  written before the failure.

**Do not** "fix" a failure by editing a dataset's `config.yml` to make the
render succeed, and don't silently retry with different parameters — a
failure here means either (a) a real regression in the `facspseudocolor`
code being tested, or (b) a real bug in these test scripts. Report which one
it looks like and why.

### Cleanup

Failed/incomplete run directories are left in place deliberately, for
inspection — they are not cleaned up automatically. Delete them once
you've diagnosed the failure, or leave them; either way, never delete a
prior **passing** run's directory without explicit sign-off, since it's the
audit trail for that version having worked.

---

## 4. The dataset registry (`scripts/datasets.json`)

Each entry:

| Field | Meaning |
|---|---|
| `id` | Short identifier, used as the `DATASET_ID` CLI arg and in run-directory names |
| `status` | `"ready"` or `"blocked"`. `run_all.sh` skips `"blocked"` entries and prints their `blocked_reason`. |
| `template` | Quarto `.qmd` filename under `inst/quarto/` in the `facspseudocolor` source tree |
| `input_dir` | Prepared analysis-input directory: must contain `config.yml` and `flowjo_gated_csv/`, may contain `all_events_csv/` |
| `runs_root` | Directory under which new timestamped run directories are created |
| `render_params` | Extra `-P key=value` Quarto parameters (beyond the always-included `config=...`) |
| `notes` | Free-text context — read these, they carry real gotchas (see below) |

`scripts/datasets.json` is gitignored, because it names unpublished
experiments and holds absolute paths specific to one machine. Start from
`scripts/datasets.example.json`.

Aim to keep all three `plot_type` modes represented — `edu`, `ph3` and
`poi` each take a different code path through the package, and a registry
covering only one of them will pass while the others are broken.

Read each entry's `notes` field. That is where per-dataset gotchas are
recorded: inputs that are referenced by absolute path instead of being
copied into the run snapshot, export quirks worked around after the fact,
and sub-experiments deliberately excluded. A workaround recorded there is
a candidate bug to report upstream, not something to keep working around
forever.

**Adding a new dataset:** don't hardcode a one-off path when asked to test
something new — add a proper entry to `datasets.json` so it keeps getting
exercised on every future run. Never fabricate scientific gating parameters
(phase boundaries, channel mappings, positivity methods) to make a dataset
runnable — if something's missing, mark the entry `"status": "blocked"`
with a specific `"blocked_reason"` and surface it rather than guessing.

---

## 5. Hard rules (apply regardless of which agent/human is running this)

- **Never** copy, move, or reference real `.fcs`/`.wsp` files or gated CSVs
  into the `facspseudocolor` git repository or its worktree. These scripts
  only ever *read* prepared inputs from Dropbox and *write* run outputs back
  to Dropbox.
- **Never** invent scientific gating parameters, phase boundaries, or
  channel mappings to make a blocked dataset "work."
- Each run gets a fresh run directory; never overwrite or delete a prior
  run's directory without explicit sign-off from the dataset owner (Chris
  Sansam).
- If you're driving this from a different tool/session than Claude Code
  (e.g. ChatGPT), the same rules apply — the scripts don't care who invokes
  them, but the data-handling constraints are unchanged.

---

## 6. Related, separate tool: anonymization

Not part of "running the tests," but adjacent and worth knowing about:
`~/.claude/skills/facs-anonymize/scripts/anonymize_facs_dataset.py` produces
a synthetic-but-realistic copy of a real `.fcs`+`.wsp` dataset (scrubbed
identifying metadata, calibrated per-channel noise, renamed samples,
verified by re-gating) — intended for eventually building real
`tests/fixtures/` for the `facspseudocolor` repo itself, once a human has
reviewed the output. See `~/.claude/skills/facs-anonymize/SKILL.md` for
full usage; it's a separate concern from the real-data smoke test above and
should not be conflated with it.
