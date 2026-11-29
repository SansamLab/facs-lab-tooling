#!/usr/bin/env python3
"""Prepare a facspseudocolor analysis directory for one experiment.

Reads a confirmed mapping (which channel is DNA, which gate is which, which
acquisition is which condition) and produces, inside the experiment folder:

    <YYYYMMDD>_facspseudocolor/
        export_contract.json      SHA-256 of every FCS file + channel mapping
        plan.json                 sample -> population plan
        flowjo_export/flowjo-*/   exported per-sample CSVs + manifest
        all_events/               ungated CSVs for the gating card (edu only)
        config_panels.yml         pseudocolor panel figure
        config_quant_*.yml        quantitation report(s)
        appearance.yml            presentation-only overrides
        run_analysis.sh           re-run everything without an LLM
        README.md                 what ran, how to re-run, what is unconfirmed

The .fcs and .wsp files are only ever read.

    python3 prepare_analysis.py --experiment DIR --mapping mapping.json \
        --repo ~/src/facspseudocolor
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(os.path.dirname(HERE), "templates")
sys.path.insert(0, HERE)
from inventory_workspace import exported_column, find_inputs  # noqa: E402

MODE_POPULATIONS = {
    "edu": ["complete", "g1", "edu_positive"],
    "poi": ["complete"],
}
SUFFIXES = {
    "complete": "_single_cells.csv",
    "g1": "_g1.csv",
    "edu_positive": "_edu_positive.csv",
}


def q(value: str) -> str:
    """YAML double-quoted scalar."""
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def safe(label: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", label).strip("_")


def fail(message: str) -> None:
    sys.exit("ERROR: " + message)


def load_inventory_without_workspace(fcs_dir: str) -> dict:
    """Channels and acquisition names straight from the FCS files.

    Model gating reads no workspace, so an experiment that has none can still
    be analyzed. No gate names are available, and none are needed.
    """
    import flowkit as fk

    names = sorted(f for f in os.listdir(fcs_dir)
                   if f.lower().endswith(".fcs") and not f.startswith("._"))
    if not names:
        fail(f"no .fcs files in {fcs_dir}")
    smp = fk.Sample(os.path.join(fcs_dir, names[0]))
    return {
        "workspace": None,
        "fcs_dir": fcs_dir,
        "samples": {n: set() for n in names},
        "columns": {n: exported_column(n, s)
                    for n, s in zip(smp.pnn_labels, smp.pns_labels)},
    }


def load_inventory(experiment: str, fcs_dir: str | None, workspace: str | None) -> dict:
    import flowkit as fk

    wsp, fcs_dir = find_inputs(experiment, fcs_dir, workspace)
    ws = fk.Workspace(wsp, fcs_samples=fcs_dir)
    samples = {}
    for sid in ws.get_sample_ids():
        gates = set()
        for gid in ws.get_gate_ids(sid):
            name, path = gid if isinstance(gid, tuple) else (gid, ())
            gates.add(name)
        samples[sid] = gates
    smp = ws.get_sample(ws.get_sample_ids()[0])
    columns = {n: exported_column(n, s) for n, s in zip(smp.pnn_labels, smp.pns_labels)}
    return {"workspace": wsp, "fcs_dir": fcs_dir, "samples": samples, "columns": columns}


def validate(mapping: dict, inv: dict, mode: str, gating: str = "flowjo") -> None:
    for key in ("target_name", "dna_pnn", "target_pnn", "groups", "groups_are"):
        if not mapping.get(key):
            fail(f"mapping.json is missing `{key}`")
    if mapping["groups_are"] not in ("cell_lines", "biological_replicates"):
        fail("`groups_are` must be \"cell_lines\" or \"biological_replicates\". "
             "This decides whether groups may be averaged together; the package "
             "averages across its `replicates:` list, so a wrong value silently "
             "pools unlike samples.")
    channels = [mapping["dna_pnn"], mapping["target_pnn"], mapping.get("dna_height_pnn")]
    if gating == "model":
        channels += [mapping.get("fsc_pnn", "FSC-A"), mapping.get("ssc_pnn", "SSC-A")]
    for pnn in channels:
        if pnn and pnn not in inv["columns"]:
            fail(f"channel {pnn!r} is not in the workspace. Available: "
                 + ", ".join(inv["columns"]))
    if mode == "edu" and not mapping.get("dna_height_pnn"):
        fail("`dna_height_pnn` is required for edu mode (the quantitation report's "
             "DNA-A vs DNA-H gating card).")

    if gating == "model":
        if mode != "edu":
            fail("model gating implements the EdU profile only; use --mode edu.")
        # The model calls Single Cells, G1 and EdU+ itself, so no gate names are
        # needed -- and none are read, even if the workspace has them.
    else:
        needed = MODE_POPULATIONS[mode]
        populations = mapping.get("populations") or {}
        missing_keys = [k for k in needed if not populations.get(k)]
        if missing_keys:
            fail("mapping.json `populations` must name a gate for: "
                 + ", ".join(missing_keys))

    labels_seen = None
    for group in mapping["groups"]:
        if not group.get("label") or not group.get("samples"):
            fail("every group needs a `label` and `samples`")
        labels = [s["label"] for s in group["samples"]]
        if labels_seen is None:
            labels_seen = labels
        elif labels != labels_seen:
            fail(f"group {group['label']!r} has conditions {labels}, but an earlier "
                 f"group has {labels_seen}. facspseudocolor requires identical "
                 "condition labels, in the same order, in every group.")
        reference = group.get("reference")
        if reference and reference not in labels:
            fail(f"group {group['label']!r} names reference {reference!r}, which is "
                 f"not one of its conditions {labels}")
        for sample in group["samples"]:
            fcs = sample.get("fcs")
            if fcs not in inv["samples"]:
                fail(f"{fcs!r} is not an acquisition here. Available: "
                     + ", ".join(sorted(inv["samples"])))
            if gating == "model":
                continue
            have = inv["samples"][fcs]
            for key in needed:
                if populations[key] not in have:
                    fail(f"sample {fcs!r} has no gate named {populations[key]!r} "
                         f"(it has: {', '.join(sorted(have)) or 'none'})")


MODEL_PROFILE = "single_g1_edu_frozen_v1"
MODEL_STATUS = "EXPERIMENTAL MODEL-DERIVED NON-PRODUCTION"
MODEL_ROLES = ("fsc_area", "ssc_area", "dna_area", "dna_height", "edu")
# apply_frozen_gate_models.py renames the two analysis roles in its output CSVs.
MODEL_DNA_COLUMN = "DNA content"
MODEL_TARGET_COLUMN = "EdU"


def frozen_artifacts(repo: str) -> dict:
    """Paths and approved hashes of the three frozen model artifacts."""
    manifest = os.path.join(repo, "inst", "models", "frozen_edu_models_v1", "MANIFEST.json")
    if not os.path.exists(manifest):
        fail(f"frozen model collection not found at {manifest}")
    with open(manifest) as fh:
        models = json.load(fh)["models"]
    base = os.path.dirname(manifest)
    return {
        "single_cells": {
            "path": os.path.join(base, "single_cells_frozen_development_rule.json"),
            "byte_sha256": models["single_cells"]["byte_sha256"],
            "semantic_sha256": models["single_cells"]["semantic_sha256"]},
        "g1": {
            "path": os.path.join(base, "g1_frozen_development_rule.json"),
            "byte_sha256": models["g1"]["byte_sha256"],
            "semantic_sha256": models["g1"]["semantic_sha256"]},
        "edu_positive": {
            "path": os.path.normpath(os.path.join(base, models["edu_positive"]["path"])),
            "byte_sha256": models["edu_positive"]["byte_sha256"]},
    }


def model_gating_config(group: dict, mapping: dict, inv: dict, repo: str,
                        out: str, label: str) -> dict:
    """Frozen-profile config for exactly one group's acquisitions.

    One run per group is required: the EdU report checks that the manifest's
    acquisitions match the analysis exactly, so a single run covering several
    groups cannot feed per-group reports.
    """
    roles = {
        "fsc_area": mapping.get("fsc_pnn", "FSC-A"),
        "ssc_area": mapping.get("ssc_pnn", "SSC-A"),
        "dna_area": mapping["dna_pnn"],
        "dna_height": mapping["dna_height_pnn"],
        "edu": mapping["target_pnn"],
    }
    assert tuple(roles) == MODEL_ROLES
    acquisition_dir = os.path.basename(inv["fcs_dir"])
    return {
        "mode": "model_experimental",
        "profile": MODEL_PROFILE,
        "status_label": MODEL_STATUS,
        "output_dir": os.path.join(out, f"model_gated_{label}"),
        "artifacts": frozen_artifacts(repo),
        "acquisitions": [
            {"prefix": s["fcs"][:-4],
             "acquisition_id": f"{acquisition_dir}/{s['fcs'][:-4]}",
             "fcs_path": os.path.join(inv["fcs_dir"], s["fcs"]),
             "fcs_sha256": sha256(os.path.join(inv["fcs_dir"], s["fcs"])),
             "channel_roles": dict(roles)}
            for s in group["samples"]],
    }


def prepare_model_gated(out: str, mapping: dict, inv: dict, repo: str,
                        python: str) -> list[str]:
    """Call the frozen model for each group and write one config per group."""
    import yaml

    applier = os.path.join(repo, "python", "apply_frozen_gate_models.py")
    if not os.path.exists(applier):
        fail(f"frozen-model applier not found: {applier}")
    names: list[str] = []
    for group in mapping["groups"]:
        label = safe(group["label"])
        gating = model_gating_config(group, mapping, inv, repo, out, label)
        config_path = os.path.join(out, f"model_gating_{label}.json")
        with open(config_path, "w") as fh:
            json.dump(gating, fh, indent=1)
        print(f"Calling Single Cells, G1 and EdU+ for {group['label']} ...")
        run([python, applier, config_path], f"model gating for {group['label']}")

        header = [
            f"# {MODEL_STATUS} -- see README.md.",
            "# Single Cells, G1 and EdU+ are called by the frozen model, not by",
            "# FlowJo gates. These are not production numbers.",
            'plot_type: "edu"',
        ]
        body = yaml.safe_dump({"gating": gating}, sort_keys=False, width=10 ** 6)
        tail = [
            f"data_dir: {q(os.path.relpath(gating['output_dir'], out))}",
            f"dna_channel: {q(MODEL_DNA_COLUMN)}",
            f"target_channel: {q(MODEL_TARGET_COLUMN)}",
            f"target_name: {q(mapping['target_name'])}",
            "quant_show_points: true",
            'quant_error_bar: "none"',
            f'output_pdf: "quant_{label}/pseudocolor_panels.pdf"',
            f'output_png: "quant_{label}/pseudocolor_panels.png"',
            "replicates:",
            f"  - label: {q(group['label'])}",
        ]
        if group.get("reference"):
            tail.append(f"    reference: {q(group['reference'])}")
        tail.append("    samples:")
        for sample in group["samples"]:
            tail.append(f"      - {{ label: {q(sample['label'])}, "
                        f"prefix: {q(sample['fcs'][:-4])} }}")
        with open(os.path.join(out, f"config_quant_{label}.yml"), "w") as fh:
            fh.write("\n".join(header) + "\n" + body + "\n".join(tail) + "\n")
        names.append(label)
    return names


def installed_template(name: str) -> str:
    path = subprocess.run(
        ["Rscript", "-e",
         f'cat(system.file("quarto", "{name}", package="facspseudocolor"))'],
        capture_output=True, text=True).stdout.strip()
    if not path or not os.path.exists(path):
        fail("facspseudocolor is not installed in R; see SKILL.md setup")
    return path


def finish_model(out: str, quant: list[str]) -> None:
    """Copy the report template and write the model-mode run script.

    No combined panel figure is written: each group has its own immutable model
    output directory, and a config may point at only one `data_dir`.
    """
    shutil.copy(installed_template("facs_edu_standard_v2.qmd"),
                os.path.join(out, "quant_report.qmd"))
    shutil.copy(os.path.join(HERE, "quant_summary.R"),
                os.path.join(out, "quant_summary.R"))
    with open(os.path.join(TEMPLATES, "run_analysis_model.sh.tmpl")) as fh:
        script = fh.read().replace("@@QUANT@@", " ".join(quant))
    path = os.path.join(out, "run_analysis.sh")
    with open(path, "w") as fh:
        fh.write(script)
    os.chmod(path, 0o755)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], what: str) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        fail(f"{what} failed")
    return proc.stdout


def write_configs(out: str, mapping: dict, mode: str, data_dir: str, inv: dict) -> list[str]:
    cols = inv["columns"]
    dna = cols[mapping["dna_pnn"]]
    target = cols[mapping["target_pnn"]]
    common = [
        f'plot_type: {q(mode)}',
        "gating:",
        '  mode: "flowjo"',
        f"data_dir: {q(data_dir)}",
        f"dna_channel: {q(dna)}",
        f"target_channel: {q(target)}",
        f"target_name: {q(mapping['target_name'])}",
    ]

    def group_block(groups: list[dict], with_fcs: bool) -> list[str]:
        lines = ["replicates:"]
        for group in groups:
            lines.append(f"  - label: {q(group['label'])}")
            if group.get("reference"):
                lines.append(f"    reference: {q(group['reference'])}")
            lines.append("    samples:")
            for sample in group["samples"]:
                prefix = sample["fcs"][:-4]
                entry = f"      - {{ label: {q(sample['label'])}, prefix: {q(prefix)}"
                if with_fcs:
                    entry += f", fcs: {q(sample['fcs'])}"
                lines.append(entry + " }")
        return lines

    header = [
        "# Generated by the sansam-facs plugin (facs-analyze skill).",
        "# Channel and gate meanings and the sample-to-condition mapping were",
        "# confirmed by the experiment owner; see README.md.",
    ]
    # The figure is one column per condition, so the page has to widen with them.
    columns = len(mapping["groups"][0]["samples"])
    panels = header + [
        f"# Groups in `replicates:` are {mapping['groups_are'].replace('_', ' ')}.",
    ] + common + [
        "# The package derives the band split from each acquisition's own fitted",
        "# EdU boundary (SansamLab/facspseudocolor#42, merged), so the overlay",
        "# lands on the data. Requires facspseudocolor at or after that fix.",
        "# Set negative_y_range / s_phase_y_range here only to override it.",
        "show_phase_gates: true",
        f"pdf_width: {max(7, 2 * columns)}",
        "pdf_height_per_row: 2.3",
        'output_pdf: "results/pseudocolor_panels.pdf"',
        'output_png: "results/pseudocolor_panels.png"',
    ] + group_block(mapping["groups"], with_fcs=False)
    with open(os.path.join(out, "config_panels.yml"), "w") as fh:
        fh.write("\n".join(panels) + "\n")

    with open(os.path.join(out, "appearance.yml"), "w") as fh:
        fh.write(
            "# Presentation-only overrides; no effect on analysis values.\n"
            f"target_axis_label: {q(mapping['target_name'])}\n"
        )

    quant_configs: list[str] = []
    if mode != "edu":
        return quant_configs

    if mapping["groups_are"] == "biological_replicates":
        batches = [("combined", mapping["groups"])]
    else:
        batches = [(safe(g["label"]), [g]) for g in mapping["groups"]]
    for name, groups in batches:
        note = (
            "# One report per group: groups are different cell lines or constructs,\n"
            "# so they must not be averaged together.\n"
            if mapping["groups_are"] == "cell_lines"
            else "# One combined report: groups are biological replicates.\n"
        )
        body = header + [note.rstrip("\n")] + common + [
            "quant_show_points: true",
            f'quant_error_bar: {q("none" if len(groups) == 1 else "sd")}',
            f'output_pdf: "quant_{name}/pseudocolor_panels.pdf"',
            f'output_png: "quant_{name}/pseudocolor_panels.png"',
        ] + group_block(groups, with_fcs=True)
        path = os.path.join(out, f"config_quant_{name}.yml")
        with open(path, "w") as fh:
            fh.write("\n".join(body) + "\n")
        quant_configs.append(name)
    return quant_configs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--mode", default="edu", choices=sorted(MODE_POPULATIONS))
    ap.add_argument("--repo", default=os.path.expanduser("~/src/facspseudocolor"))
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--out-name", default=None)
    ap.add_argument("--fcs-dir", default=None)
    ap.add_argument("--workspace", default=None)
    ap.add_argument("--gating", default="flowjo", choices=("flowjo", "model"),
                    help="flowjo: use the saved gates (production). "
                         "model: call Single Cells, G1 and EdU+ with the repo's "
                         "frozen model when the workspace has no EdU+ gate "
                         "(EXPERIMENTAL, see SKILL.md).")
    args = ap.parse_args()

    experiment = os.path.abspath(args.experiment)
    repo = os.path.abspath(os.path.expanduser(args.repo))
    exporter = os.path.join(repo, "python", "export_flowjo_populations.py")
    all_events_exporter = os.path.join(repo, "python", "export_flowjo_all_events.py")
    if not os.path.exists(exporter):
        fail(f"no facspseudocolor clone at {repo} (pass --repo)")

    with open(args.mapping) as fh:
        mapping = json.load(fh)
    has_workspace = args.workspace or any(
        f.lower().endswith(".wsp") and not f.startswith("._")
        for f in os.listdir(experiment))
    if args.gating == "model" and not has_workspace:
        if not args.fcs_dir:
            fail("model gating without a workspace needs --fcs-dir")
        inv = load_inventory_without_workspace(os.path.abspath(args.fcs_dir))
    else:
        inv = load_inventory(experiment, args.fcs_dir, args.workspace)
    validate(mapping, inv, args.mode, args.gating)

    out_name = args.out_name or dt.date.today().strftime("%Y%m%d") + "_facspseudocolor"
    out = os.path.join(experiment, out_name)
    if os.path.exists(out):
        fail(f"{out} already exists. Pass --out-name to analyze alongside it; "
             "existing analyses are never overwritten.")
    os.makedirs(out)

    import flowkit

    if args.gating == "model":
        quant = prepare_model_gated(out, mapping, inv, repo, args.python)
        finish_model(out, quant)
        print(f"\nPrepared {out}  (EXPERIMENTAL MODEL-DERIVED)")
        print("Next: bash run_analysis.sh   (inside that folder)")
        print("Then write README.md, stating that these are not production numbers.")
        return 0

    populations = mapping["populations"]
    keys = MODE_POPULATIONS[args.mode]
    prefixes = [s["fcs"][:-4] for g in mapping["groups"] for s in g["samples"]]
    fcs_names = [s["fcs"] for g in mapping["groups"] for s in g["samples"]]

    contract = {
        "software": {"supported_flowkit_version": flowkit.__version__},
        "analysis_mapping": {
            "dna_channel": mapping["dna_pnn"],
            "target_channel": mapping["target_pnn"],
        },
        "acquisitions": [
            {
                "acquisition_id": f"{os.path.basename(inv['fcs_dir'])}/{name[:-4]}",
                "sample_id": name,
                "prefix": name[:-4],
                "source_fcs_reference": name,
                "source_fcs_sha256": sha256(os.path.join(inv["fcs_dir"], name)),
            }
            for name in fcs_names
        ],
    }
    with open(os.path.join(out, "export_contract.json"), "w") as fh:
        json.dump(contract, fh, indent=2)
    with open(os.path.join(out, "plan.json"), "w") as fh:
        json.dump({name: keys for name in fcs_names}, fh, indent=2)

    print("Exporting gated populations ...")
    stdout = run(
        [args.python, exporter, inv["workspace"],
         "--fcs-dir", inv["fcs_dir"],
         "--output-dir", os.path.join(out, "flowjo_export"),
         "--populations", *[populations[k] for k in keys],
         "--population-keys", *keys,
         "--output-suffixes", *[SUFFIXES[k] for k in keys],
         "--sample-population-plan", os.path.join(out, "plan.json"),
         "--contract-metadata", os.path.join(out, "export_contract.json"),
         "--analysis-channels", mapping["dna_pnn"], mapping["target_pnn"],
         # Copies each raw measurement under its bare PnN alias, which is what
         # the generated configs reference. Needs facspseudocolor#48.
         "--raw-compatible-columns",
         "--profile", "minimal_provenance_v1"],
        "population export")
    op = [l for l in stdout.splitlines() if l.startswith("FLOWJO_OPERATION_DIR=")]
    if len(op) != 1:
        fail("the exporter did not report exactly one operation directory")
    data_dir = os.path.relpath(op[0].split("=", 1)[1], out)

    if args.mode == "edu":
        print("Exporting ungated all-events CSVs ...")
        run([args.python, all_events_exporter,
             "--fcs-dir", inv["fcs_dir"],
             "--output-dir", os.path.join(out, "all_events"),
             *sum([["--sample", f"{n[:-4]}:{n}"] for n in fcs_names], []),
             "--dna-channel", mapping["dna_pnn"],
             "--dna-height-channel", mapping["dna_height_pnn"],
             "--dna-column-name", inv["columns"][mapping["dna_pnn"]],
             "--dna-height-column-name", inv["columns"][mapping["dna_height_pnn"]]],
            "all-events export")

    quant = write_configs(out, mapping, args.mode, data_dir, inv)

    # Report templates: copy from the installed package so renders do not depend
    # on the clone staying where it is.
    r_lib = subprocess.run(
        ["Rscript", "-e",
         'cat(system.file("quarto", "facs_edu_standard_v2.qmd", package="facspseudocolor"))'],
        capture_output=True, text=True).stdout.strip()
    if args.mode == "edu":
        if not r_lib or not os.path.exists(r_lib):
            fail("facspseudocolor is not installed in R; see SKILL.md setup")
        shutil.copy(r_lib, os.path.join(out, "quant_report.qmd"))
    shutil.copy(os.path.join(repo, "pseudocolor_plots.qmd"),
                os.path.join(out, "panels_report.qmd"))
    with open(os.path.join(out, "panels_report.qmd")) as fh:
        panels_qmd = fh.read()
    with open(os.path.join(out, "panels_report.qmd"), "w") as fh:
        fh.write(panels_qmd.replace(
            "plot_pseudocolor_panels(analysis)",
            'plot_pseudocolor_panels(analysis, appearance_file = "appearance.yml")'))
    shutil.copy(os.path.join(HERE, "quant_summary.R"), os.path.join(out, "quant_summary.R"))

    with open(os.path.join(TEMPLATES, "run_analysis.sh.tmpl")) as fh:
        script = fh.read()
    script = (script
              .replace("@@WORKSPACE@@", os.path.basename(inv["workspace"]))
              .replace("@@FCS_SUBDIR@@", os.path.relpath(inv["fcs_dir"], experiment))
              .replace("@@MODE@@", args.mode)
              .replace("@@DNA_PNN@@", mapping["dna_pnn"])
              .replace("@@DNA_H_PNN@@", mapping.get("dna_height_pnn", ""))
              .replace("@@TARGET_PNN@@", mapping["target_pnn"])
              .replace("@@DNA_COL@@", inv["columns"][mapping["dna_pnn"]])
              .replace("@@DNA_H_COL@@", inv["columns"].get(mapping.get("dna_height_pnn"), ""))
              .replace("@@POPULATIONS@@", " ".join(f'"{populations[k]}"' for k in keys))
              .replace("@@POP_KEYS@@", " ".join(keys))
              .replace("@@SUFFIXES@@", " ".join(SUFFIXES[k] for k in keys))
              .replace("@@QUANT@@", " ".join(quant)))
    script_path = os.path.join(out, "run_analysis.sh")
    with open(script_path, "w") as fh:
        fh.write(script)
    os.chmod(script_path, 0o755)

    print(f"\nPrepared {out}")
    print("Next: bash run_analysis.sh   (inside that folder)")
    print("Then write README.md there, and an experiment README if none exists.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
