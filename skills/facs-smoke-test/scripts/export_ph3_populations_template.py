#!/usr/bin/env python3
"""Template: export Single Cells / G1 / pH3+ populations from a FlowJo
workspace to per-acquisition CSVs, for a plot_type: ph3 facspseudocolor
analysis.

This calls the package's general-purpose exporter
(python/export_flowjo_populations.py) rather than reimplementing gating --
see facs-smoke-test/SKILL.md for why. Copy this file, fill in the TEMPLATE
block below, and keep the copy next to the dataset it belongs to.

Before filling it in, read the gate and channel facts out of the
workspace's own XML rather than assuming them:

  - Identify which detector carries DNA and which carries pH3, from the
    RectangleGate/PolygonGate dimensions. They differ between instruments.
  - Check whether the workspace's G1 gate is a 1D DNA range or a 2D polygon
    on (DNA, pH3). A biaxial G1 that excludes pH3-positive mitotic events
    is common and behaves differently from a plain DNA-range gate.
  - Check whether the workspace holds sub-experiments that should not be
    exported, and record in the dataset registry why they are excluded.

Confirm the replicate/condition mapping with the person who ran the
experiment before treating the output as fixture-ready. Filenames are
suggestive, not authoritative: a single inconsistent clone name in one
filename can silently pair two acquisitions that are not replicates.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Use FACS_REPO_ROOT if set and it looks like a real checkout (has
# python/export_flowjo_populations.py); otherwise clone main fresh into a
# throwaway temp dir. This script only needs the exporter, which has no
# dependency on any installed/built version of the R package.
_env_root = os.environ.get("FACS_REPO_ROOT")
if _env_root and (Path(_env_root) / "python" / "export_flowjo_populations.py").is_file():
    REPO_ROOT = Path(_env_root)
else:
    _clone_dir = Path(tempfile.mkdtemp(prefix="facspseudocolor_"))
    subprocess.run(
        ["git", "clone", "--depth", "1",
         "https://github.com/SansamLab/facspseudocolor.git", str(_clone_dir)],
        check=True,
    )
    REPO_ROOT = _clone_dir
# ---------------------------------------------------------------------------
# TEMPLATE: fill these in for your experiment, then run.
#
# This is a worked example of a per-dataset FlowKit export, not a general
# tool. Every value below is specific to one workspace: the gate names, the
# sample prefixes, and the condition/replicate reading of the filenames.
# Copy this file, edit the block, and keep the copy next to the dataset.
#
# Choosing these values is a scientific judgement, not a mechanical one.
# Confirm the replicate/condition mapping with the person who ran the
# experiment before trusting the output -- filenames alone are not enough.
# ---------------------------------------------------------------------------

# Absolute path to the FlowJo workspace (.wsp) for this experiment.
WORKSPACE = Path("/absolute/path/to/<experiment>/<workspace>.wsp")

# Directory holding the .fcs acquisitions the workspace references.
FCS_DIR = WORKSPACE.parent / "<fcs-subdirectory>"

OUT_DIR = WORKSPACE.parent / "facspseudocolor_analysis_ph3" / "flowjo_gated_csv"

# (config.yml prefix, FCS filename) for each acquisition to export.
# The prefixes are what this dataset's config.yml will reference.
SAMPLES = [
    ("rep1_none",       "<replicate 1, untreated>.fcs"),
    ("rep1_treated",    "<replicate 1, treated>.fcs"),
    ("rep2_none",       "<replicate 2, untreated>.fcs"),
    ("rep2_treated",    "<replicate 2, treated>.fcs"),
]

# Name of the G1 gate in the workspace. For pH3 this is typically a 2D
# polygon on (DNA, pH3) that excludes pH3-positive mitotic events from G1.
G1_GATE_NAME = "G1"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Run the general exporter for all 3 populations, across every FCS
    #    file in FCS_DIR (it will also pick up the 4 Cyclin E samples and
    #    2 Neg controls in the same folder -- harmless, they're just extra
    #    unused CSVs; only the SAMPLES prefixes below get referenced by
    #    config.yml).
    raw_dir = OUT_DIR.parent / "flowjo_gated_csv_raw"
    if raw_dir.exists():
        raise SystemExit(f"refusing to overwrite existing directory: {raw_dir}")
    subprocess.run(
        [
            sys.executable, str(REPO_ROOT / "python" / "export_flowjo_populations.py"),
            str(WORKSPACE),
            "--fcs-dir", str(FCS_DIR),
            "--output-dir", str(raw_dir),
            "--populations", "Single Cells", G1_GATE_NAME, "pH3+",
            "--population-keys", "complete", "g1", "ph3_positive",
            "--output-suffixes", "_single_cells.csv", "_g1.csv", "_ph3_positive.csv",
            "--profile", "legacy_count_only_unverified_v1",
        ],
        check=True,
    )

    # 2. The general exporter names files after a sanitized version of the
    #    original FCS filename (including ".fcs"), not a chosen prefix --
    #    rename to the clean SAMPLES prefixes config.yml will reference.
    import re

    def safe_filename(value: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("_")

    for prefix, fcs in SAMPLES:
        stem = safe_filename(fcs)
        for suffix in ("_single_cells.csv", "_g1.csv", "_ph3_positive.csv"):
            src = raw_dir / f"{stem}{suffix}"
            if not src.exists():
                raise SystemExit(f"expected export missing: {src}")
            src.rename(OUT_DIR / f"{prefix}{suffix}")
        print(f"  {fcs}  ->  {prefix}{{_single_cells,_g1,_ph3_positive}}.csv")

    print(f"\nDone. Gated CSVs for {len(SAMPLES)} samples in: {OUT_DIR}")
    print(f"(Extra CSVs for other workspace samples remain in: {raw_dir})")


if __name__ == "__main__":
    main()
