---
name: facs-workflow-slide
description: Make a one-slide PowerPoint showing what was done in a Sansam Lab flow-cytometry experiment -- a BioRender-style cartoon flow chart (cells, siRNA/drug treatments, EdU pulse, staining, cytometer, FlowJo gates) built from the experiment's own notes (README, FlowJo canvas text boxes, sample names, gates). Use whenever someone wants a workflow/schematic/cartoon/summary slide, a "what did we do" figure, or a BioRender illustration for any FACS experiment folder, even if they only name the experiment.
---

# Experiment workflow slide

Takes one experiment folder (FCS files + FlowJo `.wsp`, optionally a README)
and produces, beside the data:

- `<YYYY_MM_DD>_<short_name>_workflow.pptx`: one 16:9 slide
- `<YYYY_MM_DD>_<short_name>_workflow_biorender.jpg`: the illustration alone
- an editable figure in the user's BioRender account (link reported back)
- optionally `<YYYY_MM_DD>_<short_name>_workflow_biorender_export.pptx`: if the
  user exports the figure from BioRender as .pptx, rename it to this (BioRender
  names exports after the prompt text)

All of these go in the top-level experiment folder, beside `Exp_*`, so they
sort together.

Built from the first worked example, `2026_08_26_MYB6_B3_siMYBL1_48hrs_EdU`
(Chris Sansam, 2026-11-30). The style and organization below are the choices
made and accepted on that example; keep them unless the user asks otherwise.

## Hard rules

- **Never modify, move, rename or delete an `.fcs` or `.wsp` file.** Read only.
- **Never invent a protocol value** (dose, time, pulse length, dye, which
  protein carries which tag). If no source states it, label the step
  generically and say so in the slide's source line and in the reply.
- **Use the reagent name exactly as written in the notes.** The worked example
  used dTAG-V1; a first draft that assumed dTAG-13 was wrong.
- **Never overwrite an existing slide** without asking; the builder refuses
  without `--force`.

## Workflow

### 1. Find the experiment

Use the folder the user names. Otherwise search the compact FACS catalog
(`facs_compact.sqlite3`, see facs-analyze step 1). Use the **top-level
experiment folder** (the one holding `Exp_*`), not a copy in an analysis
scratch area. Lab data usually lives in Dropbox under
`.../Krishanu_Dhar_Files/Sansam Lab/Projects and Data/<project>/Flow cytometry/<year>/`.

### 2. Collect the facts

```bash
python3 scripts/collect_experiment_facts.py "<experiment dir>" --json "$TMPDIR/facts.json"
```

Read-only. It prints, in order of trust:

1. **Written notes:** any `.md`/`.txt` (including a facs-analyze README).
2. **FlowJo canvas text boxes:** the protocol is usually here. FlowJo
   stores these as `<StyledText>`, not `<Annotation>`; the many per-plot
   `<Annotation>` boxes are only `{fj.anno.samplename}` placeholders. A first
   pass that grepped `<Annotation>` alone wrongly concluded there were no notes.
   (Uses `facs-analyze/scripts/read_layout_text.py`.)
3. **Sample names:** the condition matrix (siRNA × drug × time).
4. **Gates with their channels:** draw the gating cartoon from these. The
   singlet gate in the worked example was FL2-A vs FL2-H, not FSC vs SSC.
5. **Axis labels:** usually give the dye ("EdU Intensity (AF647)").
6. **Keywords:** cytometer (`$CYT`) and acquisition date (`$DATE`).

### 3. Ask only for what is missing

List what the sources established, then ask the owner only for the gaps,
in one message. Typical gaps: which protein carries each degron tag, pulse
length, doses, DNA dye, whether treatments were the last N h of the
knockdown. Say where you looked before asking. If they answer "I don't
know, is it on the canvas?", re-check step 2's canvas text before
proceeding.

### 4. Generate the illustration in BioRender

Use the BioRender connector (`custom-figure-create-session` → poll
`custom-figure-get-preview-job` → `custom-figure-get-session`). Retrieving
the session saves the figure to the user's BioRender account; report the
figure URL. For a revision, pass the previous figure as
`canvasContext: {"type": "figure", "figureId": ...}` so the layout carries
over.

Compose the prompt from the template below and fill in only sourced values.

```text
Horizontal left-to-right experimental workflow schematic, clean BioRender style,
white background, flat vector icons, soft pastel colors, minimal legible text.
Two rows if needed. Steps, each with an icon and a short label:
1) "Plate <N> <cell line> cells / well (<plate format>)" -> arrow "<interval>"
2) "<perturbation, e.g. siRNA transfection (~48 h)>" splitting into arms "<arm A>", "<arm B>"
3) "<handling + drugs, e.g. Split to 6-well + add degraders>": a plate,
   one row per arm, one column per treatment: <columns in sample-number order>;
   droppers adding drugs. Legend under the plate:
   "<drug dose> -> <TAGGED-PROTEIN-tag> degraded; ..."
4) "<label pulse, e.g. EdU pulse 20 uM, 30 min, then harvest>"
5) "<detection, e.g. Click-iT: EdU-AF647 (FL4) + PI DNA stain (FL2)>": tubes
6) "<cytometer>" then FlowJo gating: "Single cells" plot on <singlet-gate axes>
   -> <y label (channel)> vs <x label (channel)> plot with gates <gate names>.
```

Check the preview before building the slide: every label must match a
source, and the singlet-plot axes must match the workspace's gate. BioRender
draws FSC/SSC by default. If a label is wrong, revise with `canvasContext`;
don't patch it in PowerPoint (the image isn't editable there).

### 5. Build the slide

Write a spec JSON (outside the experiment folder) and run:

```bash
python3 scripts/build_workflow_slide.py "$TMPDIR/spec.json" "<experiment dir>/<YYYY_MM_DD>_<short>_workflow.pptx"
```

Standard library only; the script checks that every XML part is well-formed. Copy the
BioRender preview (`.jpg`) alongside as `<...>_workflow_biorender.jpg`.

If the session can't write to the experiment folder (sandbox, Dropbox
permissions), write both files to a scratch folder and give the user one
`cp -n` command to put them in place. Never move the experiment data instead.

### 6. Report

Give the paths, the BioRender link, where each fact came from, and a short
**Things to check** list. In the worked example these were: figure labels
that are BioRender's guesses (gate axes), inferred timing ("last 2 h / 20 h of
the knockdown"), and image resolution.

## Slide style (keep consistent across experiments)

- **One slide, 16:9, white background, Arial.** No template, no logo.
- **Title** (28 pt bold, `#1F2937`): `<cell line> · <perturbation> + <treatment> <readout> experiment`.
  Example: "MYB6 B3 · siMYBL1 (48 h) + degron EdU experiment".
- **Subtitle** (15 pt, `#4B5563`): `<Exp_ id> · <date> · <cytometer> · <tagged
  targets> · <design, e.g. 2 siRNAs × 6 treatments>`.
- **Figure**: centred, as large as fits (about 4.5 in tall) between subtitle and notes.
- **Details** (12 pt, `#374151`), up to two lines under the figure:
  1. doses · timings · label pulse · detection dye (channel) · DNA dye (channel)
  2. `Gating (FlowJo): Single Cells → G1, S (EdU+), G2/M` (actual gate names)
- **Source line** (10 pt, `#6B7280`): where the facts came from, what the owner
  confirmed, what is unrecorded, and "Illustration: BioRender AI draft."

## Flow-chart organization (what the accepted figure does)

- **Reads left to right in bench order:** plate → knockdown → treat → pulse →
  stain → acquire → gate. Wrap to two rows rather than shrink text.
- **Condition matrix as a plate:** rows = siRNA/genotype arms, columns =
  treatments in the sample-number order from the FCS names (NT first).
- **Drug → target legend under the plate**, written as cause → effect:
  "Auxin 500 µM → MTBP-AID degraded; dTAG-V1 500 nM → MYBL2-dTAG degraded".
- **Every stain names dye and channel:** "EdU-AF647 (FL4)", "PI (FL2)".
- **Ends on the gating cartoon** using the workspace's real gate names and
  axes, labelled "FlowJo".
- Protocol numbers go in the figure labels and are repeated in the slide's
  details line, so the slide reads correctly even if the image is cropped.

## Known limits

- The image on the slide is the BioRender **preview (~1024 px wide)**. The
  full-resolution URL is often unreachable from a sandbox. For print, export
  a PNG from BioRender and use PowerPoint's Change Picture.
- The slide has not been opened in PowerPoint by the skill; the builder only
  checks that the XML is well-formed. Ask the user to open it once.
- Without the BioRender connector, stop after step 3 and give the user the filled
  prompt to paste into BioRender's AI figure tool.
