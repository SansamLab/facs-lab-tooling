---
name: facs-analyze
description: Prepare and run a facspseudocolor analysis for one Sansam Lab flow-cytometry experiment -- inventory the FlowJo workspace, confirm channel and gate meanings with the owner, export gated populations with provenance, generate configs, render the pseudocolor panels and EdU quantitation reports, and collect the numbers into one table. Use whenever someone wants an experiment analyzed, plotted, or quantified with facspseudocolor, or asks for EdU percentages and EdU levels by cell-cycle phase. Also use to set up the prepared input directory that the facs-smoke-test skill registers as a dataset.
---

# Prepare and run a facspseudocolor analysis

Takes an experiment folder holding `.fcs` files and a FlowJo `.wsp`, and
produces a dated analysis folder beside the data that anyone can re-run later
without an LLM.

This skill owns the step that `facs-smoke-test` explicitly leaves out: turning
raw acquisitions plus saved gates into a prepared input directory with a
reviewed `config.yml`. Rendering, version pinning and release verification stay
with `facs-smoke-test`.

## Hard rules

- **Never modify, move, rename or delete an `.fcs` or `.wsp` file.** Read only.
- **Never invent a channel meaning, gate meaning, sample-to-condition mapping,
  replicate assignment, or phase boundary.** Filenames are a hint, never
  evidence. Ask the person who ran the experiment.
- **Never overwrite an existing analysis folder.** `prepare_analysis.py`
  refuses; use `--out-name` to analyze alongside it.
- Results go in `<experiment>/<YYYYMMDD>_facspseudocolor/`, dated by the run.

## Workflow

### 1. Find the experiment

If the user names one, use it. Otherwise search the compact FACS catalog at
`.../Experiment_Databases/compact_facs_experiments_catalog/facs_compact.sqlite3`
(table `discovery_files`) for directories holding both `.fcs` and a `.wsp`, and
offer the most recent. Confirm before going further.

### 2. Inventory the workspace and check the acquisitions

```bash
python3 scripts/inventory_workspace.py "<experiment dir>"
```

Prints samples, event counts, gate paths, and the exact column names the
exporter will produce. Writes nothing. Read it carefully: gate names differ
between workspaces (`EDU+`, `EdU positive`, `S phase` ...), and a sample whose
gate set differs from the rest is flagged.

Then check acquisition quality and order:

```bash
python3 scripts/check_acquisitions.py "<experiment dir>" [--mapping mapping.json]
```

It reports, per acquisition, when it was recorded and what fraction of events
passed the Single Cells gate, and it warns about:

- **dirty acquisitions** (under 35% single cells), where the frozen EdU model
  is unreliable;
- **reruns**, which need a decision about which of each pair to use;
- **long gaps**, including per-group spread when given the mapping — comparing
  a sample acquired at the end of a session against references from its start
  is a batch confound.

Both warnings come from real failures; see "Known issues" below.

### 3. Confirm the scientific mapping with the user

Ask, and do not guess:

- Which channel is **DNA**, which is the **target signal**, and (for `edu`)
  which is the **DNA height** channel for doublet discrimination.
- What each **gate** means.
- Each acquisition's **condition label**, and which condition is the
  **reference** that other conditions are expressed relative to.
- **What the groups are.** This is the trap worth slowing down for: the package
  averages across its `replicates:` list. If the groups are different cell
  lines, constructs or clones, averaging them is meaningless, so set
  `"groups_are": "cell_lines"` and each group gets its own quantitation report.
  Only set `"biological_replicates"` when the groups really are repeats of the
  same comparison, which is also the only case that produces error bars.
- Whether a **control acquisition** (unstained, no EdU) exists.

Every group must list the same condition labels in the same order.

### 4. Write `mapping.json` and prepare

```json
{
  "target_name": "EdU",
  "dna_pnn": "FL2-A",
  "dna_height_pnn": "FL2-H",
  "target_pnn": "FL4-A",
  "populations": {"complete": "Single Cells", "g1": "G1", "edu_positive": "EDU+"},
  "groups_are": "cell_lines",
  "groups": [
    {"label": "CloneA", "reference": "CTRL",
     "samples": [
       {"label": "CTRL", "fcs": "CloneA_CTRL.fcs"},
       {"label": "2h Aux", "fcs": "CloneA_2hr_Aux.fcs"}
     ]}
  ]
}
```

Keep `mapping.json` in a scratch directory, then:

```bash
python3 scripts/prepare_analysis.py --experiment "<dir>" --mapping mapping.json \
    --mode edu --repo ~/src/facspseudocolor
```

It validates the mapping against the workspace (unknown channel, missing gate,
mismatched conditions all fail loudly), hashes every FCS file into
`export_contract.json`, exports the gated populations and the ungated
all-events CSVs, writes the configs and a self-contained `run_analysis.sh`, and
copies the report templates.

Modes: `edu` and `poi`. For `ph3`, stop and use the stricter export in
`facs-smoke-test/scripts/export_ph3_populations.py`; pH3 needs the
production identity contract this scaffold does not build.

### 4b. When the workspace has no EdU-positive gate

`edu` mode needs an EdU-positive population for every acquisition. If the
workspace has none, the right answer is almost always to **ask for the gate to
be drawn** — it takes minutes and yields production-grade numbers.

Only if that is not possible, the repository's frozen model can call Single
Cells, G1 and EdU+ from the FCS files directly:

```bash
python3 scripts/prepare_analysis.py --experiment "<dir>" --mapping mapping.json \
    --mode edu --gating model --repo ~/src/facspseudocolor
```

The mapping needs no `populations` block; it does need `dna_height_pnn`, and
`fsc_pnn`/`ssc_pnn` if they are not `FSC-A`/`SSC-A`. A workspace is not
required at all (pass `--fcs-dir`).

**Treat the output as a preview, never a result.**

- The repository labels this profile `EXPERIMENTAL MODEL-DERIVED
  NON-PRODUCTION`. Say so in the README, and name the folder so it is obvious.
- **Validate first wherever ground truth exists.** If a related experiment has
  expert EdU+ gates, run the model there and compare per event. On 2026-11-19
  agreement was 95.7% within the expert Single Cells gate, which is what
  justified using it on a sibling experiment.
- **Check purity first** (step 2). The model fails on dirty acquisitions.
- The model's Single Cells gate is more permissive than a drawn one — 3–13%
  more events on a clean experiment, 40–59% more on a dirty one — so
  percentages are **not** comparable with expert-gated numbers. Compare trends.
- One model run per group is required, and the scaffold does this: the report
  checks that the manifest's acquisitions match the analysis exactly, so one
  run covering several groups cannot feed per-group reports.
- No combined panel figure is produced, because each group has its own
  immutable output directory and a config may name only one `data_dir`.
- There is no `--re-export`: the model refuses to write into a directory that
  exists, so re-calling gates means preparing a new analysis folder.

### 5. Render

```bash
cd "<experiment>/<YYYYMMDD>_facspseudocolor" && bash run_analysis.sh
```

Produces the pseudocolor panel figure, one quantitation report per group, and
`edu_quantitation_summary.csv` holding, per group, condition and region:
percent EdU-positive, event counts, the background-subtracted EdU median, and
that value relative to the reference.

The panel figure is generated with the cell-cycle gate overlay **on**. The
package splits the bands at each acquisition's own fitted EdU boundary, so the
boxes land on the data without anything being derived by hand.

Always look at the result: the boxes should enclose the G1 and 4N clusters and
span the full height of the S arc. If one shared band does not suit every
acquisition, set `negative_y_range` and `s_phase_y_range` explicitly in the
panels config -- an explicit pair overrides the fitted split -- or set
`show_phase_gates: false` and leave the overlay off.

Check `population_counts.csv` in the export folder: it compares FlowKit's
reconstructed counts against FlowJo's saved counts. Differences under a few
tenths of a percent are normal; anything larger deserves a look before the
numbers are used.

### 6. Write the READMEs

Write `README.md` in the analysis folder: software version and commit, the
confirmed mapping, how to re-run, and anything unverified.

If the experiment folder has no `README.md`, write one from
`templates/EXPERIMENT_README.md.tmpl`. Record what the user told you, and mark
everything else **[needs confirmation]** rather than inferring it. Check the
FlowJo workspace layout for a free-text annotation, which often names the
experiment, the person and a related experiment:

```bash
python3 scripts/read_layout_text.py "<experiment>/<workspace>.wsp"
```

## Setup on a new machine

```r
install.packages("pak"); pak::pak("SansamLab/facspseudocolor")
```

Quarto from RStudio's bundled copy or quarto.org; Python needs
`flowkit pandas lxml`. For `--re-export`, clone the repo:

```bash
git clone https://github.com/SansamLab/facspseudocolor.git ~/src/facspseudocolor
```

Record the commit in the analysis README; `pak::pak("SansamLab/facspseudocolor@<sha>")`
pins it.

## Known issues in facspseudocolor

Requires facspseudocolor from `main` at or after 2026-11-29 (PRs #47-#50).
The package version string was not bumped, so an older build cannot be
detected automatically -- if the phase-gate overlay looks wrong or the
`report:` config block errors, the installed package predates these fixes.
Reinstall from `main`.

Two issues remain open upstream and are still worked around here:

1. **Frozen EdU model purity** (SansamLab/facspseudocolor#45, open). The
   `single_g1_edu_frozen_v1` model builds its features over the complete event
   frame, so a mostly-debris acquisition shifts them without the model saying
   so. On a clean experiment it agreed with expert gates on 95.7% of events; on
   an acquisition that was 82% debris it called 36.5% of expert G1 cells
   EdU-positive, and the background fit then failed with a message that points
   at the wrong thing. `check_acquisitions.py` exists to catch this before a
   render -- keep running it.
2. **`quarto render` can segfault** (SansamLab/facspseudocolor#46, open). Exit
   139 with no R error text. If a render dies without a message, run the same
   config through
   `Rscript -e 'facspseudocolor::read_facs_config("config.yml")'` to see the
   real error.

Fixed upstream, workarounds removed:

- Phase-gate bands were drawn on the legacy normalized scale and landed far
  below the data (#42, fixed by #47). The package now splits at the fitted EdU
  boundary, so the scaffold turns `show_phase_gates` on and no longer needs a
  helper script to derive bands. Only the overlay was ever wrong; percentages
  and EdU levels came from the fitted boundary and the DNA regions and were
  correct throughout.
- `facs_edu_standard_v2.qmd` died when its settings came from the documented
  `report:` config block (#44, fixed by #49). Either form works now; this
  scaffold keeps passing `-P` parameters, because `run_analysis.sh` is meant to
  show every setting it uses at the point of use.
- `export_flowjo_populations.py --raw-compatible-columns` crashed on PnS labels
  containing spaces (#43, fixed by #48). The scaffold now passes it, and the
  generated configs reference bare PnN names: `FL2-A` rather than
  `raw__FL2-A Propidium Iodide PE-A`. The flag is additive -- the `raw__` and
  `scaled__` columns are still written, so nothing is lost and the exporter
  still refuses an export whose PnN aliases are not unique. The all-events
  export follows automatically, because its `--dna-column-name` is taken from
  the same `exported_column()` helper.
