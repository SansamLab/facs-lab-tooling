# sansam-facs plugin

Claude Code plugin for running [facspseudocolor](https://github.com/SansamLab/facspseudocolor)
analyses on Sansam Lab flow-cytometry experiments.

## Skills

| Skill | What it does |
|---|---|
| `facs-analyze` | Inventory a FlowJo workspace, confirm the scientific mapping with the experiment owner, export gated populations with provenance, generate configs, render the pseudocolor panels and EdU quantitation reports, and collect the numbers into one table. |
| `facs-workflow-slide` | Turn an experiment's own notes (README, FlowJo canvas text boxes, sample names, gates) into a one-slide PowerPoint with a BioRender-style cartoon flow chart of what was done. |

The scripts work on their own, without Claude:

```bash
S=skills/facs-analyze/scripts
python3 $S/inventory_workspace.py "<experiment dir>"        # read-only survey
python3 $S/check_acquisitions.py "<experiment dir>"         # purity, order, reruns
python3 $S/read_layout_text.py "<experiment>/<wsp>"         # layout annotations
python3 $S/prepare_analysis.py --experiment "<dir>" \
    --mapping mapping.json --mode edu --repo ~/src/facspseudocolor
cd "<experiment>/<YYYYMMDD>_facspseudocolor" && bash run_analysis.sh

# workflow slide (BioRender step needs Claude + the BioRender connector)
W=skills/facs-workflow-slide/scripts
python3 $W/collect_experiment_facts.py "<experiment dir>"
python3 $W/build_workflow_slide.py spec.json "<experiment dir>/<name>_workflow.pptx"
```

Add `--gating model` to the prepare step when the workspace has no
EdU-positive gate. That path calls the populations with the repository's frozen
model; its output is explicitly experimental, and the skill documents what to
check before trusting it.

## Install

Add this repository as a marketplace, then install the plugin:

```bash
claude plugin marketplace add SansamLab/facs-lab-tooling
```

```bash
claude plugin install sansam-facs@sansam-lab
```

Or, from a clone, symlink the skill so Claude Code picks it up directly:

```bash
ln -s "$PWD/plugins/sansam-facs/skills/facs-analyze" ~/.claude/skills/facs-analyze
```

Requirements: R with `facspseudocolor` installed, Quarto, and Python with
`flowkit pandas lxml`. See the skill's "Setup on a new machine".

## Relationship to the other FACS skills

`facs-smoke-test` and `facs-anonymize` currently live in `~/.claude/skills/`.
They are deliberately **not** copied here yet: two skills with the same name
visible at once is confusing, and `facs-smoke-test` is working tooling that
should not be disturbed mid-flight. Once this plugin is installed and used on a
couple of real experiments, move them in:

```bash
mv ~/.claude/skills/facs-smoke-test skills/
mv ~/.claude/skills/facs-anonymize  skills/
```

The division of labour is already clean:

- **`facs-analyze`** (this plugin) turns raw acquisitions plus FlowJo gates into
  a prepared, reviewed analysis input directory and renders it. This is the step
  `facs-smoke-test`'s own documentation calls out as "out of scope for this
  skill".
- **`facs-smoke-test`** verifies a facspseudocolor commit against registered real
  datasets, with pinned clones, isolated installs and checksummed run
  directories.
- **`facs-anonymize`** produces shareable synthetic fixtures.

An analysis prepared by `facs-analyze` has the layout `facs-smoke-test`'s
`datasets.json` expects, so any newly analyzed experiment can be registered as a
smoke-test dataset. Doing that for one EdU and one POI experiment would have
caught both of the upstream bugs listed in the skill before they reached an
analysis.

## Status

- **`facs-workflow-slide`** (0.6.0, 2026-11-30): built from `2026_08_26_MYB6_B3_siMYBL1_48hrs_EdU`. Fact collection and the slide builder are tested on that experiment; the generated slide has not yet been opened in PowerPoint.

Version 0.2.0, 2026-11-28.

- **FlowJo-gated `edu`** — built from the manual workflow for
  `2026-11-19 Abby RIF1 EDU 2` and verified to reproduce that analysis's
  quantitation exactly.
- **Model-gated `edu`** (`--gating model`) — built from the manual workflow for
  `2026-11-16 Abby RIF1 EDU` and verified to reproduce its numbers. Output is
  explicitly non-production; the skill lists what to validate first.
- **`poi`** — implemented, never run against real data. Treat as untested.
- **`ph3`** — refused; it needs the stricter production identity contract, left
  to `facs-smoke-test`'s exporter.
