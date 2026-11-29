---
name: facs-anonymize
description: Produce an anonymized, synthetic-but-realistic copy of a real .fcs + FlowJo .wsp flow-cytometry dataset -- scrubbed identifying metadata, calibrated per-channel event noise, renamed samples -- verified by re-gating before it's ever considered for a tests/fixtures commit. Use when the user wants to turn real facspseudocolor data into something safe to commit as a test fixture.
---

# facspseudocolor real-data anonymization

Turns one real dataset (a folder of `.fcs` files + one FlowJo `.wsp`) into a
synthetic-but-realistic dataset that preserves replicate/condition structure
and roughly the same gated-population behavior, without carrying real sample
identities, operator/instrument metadata, or acquisition dates.

## When invoked

1. Confirm with the user: source directory (real `.fcs` files), the real
   `.wsp` gating them, and a destination `--out-dir`.
2. Pick (or ask for) a `--mapping-out` path that is clearly outside the repo
   and outside anything meant to be shared -- this file is the only thing
   that can trace synthetic names back to the real dataset. Never put it in
   `--out-dir`.
3. Run:
   ```bash
   ~/.claude/skills/facs-anonymize/scripts/anonymize_facs_dataset.py \
     --source-dir <real fcs folder> \
     --workspace <real .wsp> \
     --out-dir <anonymized output folder> \
     --mapping-out <private mapping path, outside the repo> \
     --verify --verify-populations "Single Cells" <...any other gate names worth checking>
   ```
4. Read the `--verify` output. It diffs gated population counts
   (original vs. anonymized) per sample per population. Anything flagged
   `OVER TOLERANCE` means the noise level (`--noise-frac`, default 0.02)
   moved real events across a gate boundary by more than `--tolerance`
   (default 5%) -- report this to the user rather than silently lowering
   noise until it passes. A small delta (a few percent) is normal and
   expected even within tolerance; call it out either way.
5. Even after verification passes, tell the user this is not yet
   fixture-ready on its own -- they should render an actual facspseudocolor
   report from the anonymized CSVs (via a per-dataset re-export script, or
   the facs-smoke-test skill) and visually compare it against
   the real report before committing anything.

## What it does and doesn't do

- Keeps: replicate/condition structure and sample count, instrument model
  (`$CYT`) and `$TIMESTEP` by default, gate geometry (untouched), all
  `PnN`/`PnB`/`PnE`/`PnG` channel structure needed for the file to remain
  valid and analyzable.
- Drops by default: operator, instrument serial number, tube/sample GUIDs,
  acquisition date/time, Windows machine info, and the compensation/
  spillover matrix (pass `--keep-instrument-metadata` if a specific fixture
  genuinely needs it -- facspseudocolor's FlowJo-mode exports read raw,
  uncompensated channels, so this is rarely necessary).
- Renames: every `.fcs` file and its `$FIL`/tube-name keyword, and every
  matching reference inside the `.wsp` XML, to a deterministic-per-run
  synthetic name (adjective-noun-index, e.g. `jade-prairie-01.fcs`).
- Perturbs: every non-Time channel's event values with per-channel-
  calibrated multiplicative + additive Gaussian noise (`--noise-frac` of
  that channel's own std dev). Time is left untouched.
- Never touches gate geometry, never downsamples events, never fabricates
  or removes replicate/condition structure.

## Hard rules

- The `--mapping-out` file is the one artifact that re-identifies the
  dataset. Never write it inside `--out-dir`, never suggest committing it,
  and remind the user it exists whenever you produce one.
- Do not lower `--noise-frac` just to make `--verify` pass without telling
  the user you did that and why -- a smaller noise level is a real
  trade-off against re-identification risk, not a free knob.
- If `--verify` fails, report the failure and the specific populations/
  samples affected; do not present the output as fixture-ready.
- This tool anonymizes; it does not certify. A human must look at an
  actual rendered report from the anonymized data before it goes in
  `tests/fixtures/` or anywhere else in the repo.
