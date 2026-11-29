#!/usr/bin/env python3
"""Read-only inventory of a flow-cytometry experiment folder.

Finds the FlowJo workspace and the FCS directory, then reports every sample,
its gate paths, event count, and the detector channels -- including the exact
column names the facspseudocolor population exporter will produce.

Nothing is written to the experiment folder. Use --json to save the inventory
elsewhere for prepare_analysis.py.

    python3 inventory_workspace.py "/path/to/experiment" [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def exported_column(pnn: str, pns: str) -> str:
    """Column name the analysis configs reference for a detector.

    FlowKit labels a channel "<PnN> <PnS>" when a PnS label exists, and the
    exporter writes those under "raw__"/"scaled__" prefixes. Passing
    --raw-compatible-columns additionally copies each raw measurement under
    its bare PnN alias, which is what the configs use: "FL2-A" rather than
    "raw__FL2-A Propidium Iodide PE-A". The prefixed columns are still
    written, so nothing is lost.

    That flag was unusable on this cytometer until
    SansamLab/facspseudocolor#48, because every channel here carries a
    multi-word PnS.

    The exporter refuses an export whose PnN aliases are not unique, so these
    names cannot silently collide.
    """
    del pns  # the PnS half is not part of the alias
    return pnn


def find_inputs(
    experiment: str,
    fcs_dir: str | None = None,
    workspace: str | None = None,
) -> tuple[str, str]:
    """Locate the workspace and FCS directory for an experiment.

    An explicit `fcs_dir` or `workspace` short-circuits the corresponding
    search. Without that, an experiment folder that has accumulated analysis
    run directories holding their own FCS copies is ambiguous, and the
    ambiguity error fires before the caller's override can be applied.
    """
    if workspace is not None:
        wsp = [workspace]
    else:
        wsp = [
            os.path.join(experiment, f)
            for f in sorted(os.listdir(experiment))
            if f.lower().endswith(".wsp") and not f.startswith("._")
        ]
        if not wsp:
            sys.exit(f"No .wsp file directly inside {experiment}")
        if len(wsp) > 1:
            wsp.sort(key=os.path.getmtime, reverse=True)
            print(
                "NOTE: several workspaces present; using the most recently modified:\n  "
                + "\n  ".join(os.path.basename(w) for w in wsp),
                file=sys.stderr,
            )
    if fcs_dir is not None:
        return wsp[0], fcs_dir
    fcs_dirs = []
    for root, dirs, files in os.walk(experiment, followlinks=True):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        if any(f.lower().endswith(".fcs") and not f.startswith("._") for f in files):
            fcs_dirs.append(root)
    if not fcs_dirs:
        sys.exit(f"No .fcs files found under {experiment}")
    if len(fcs_dirs) > 1:
        sys.exit(
            "Several directories contain .fcs files; pass --fcs-dir explicitly:\n  "
            + "\n  ".join(fcs_dirs)
        )
    return wsp[0], fcs_dirs[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment")
    ap.add_argument("--fcs-dir", default=None)
    ap.add_argument("--workspace", default=None)
    ap.add_argument("--json", default=None, help="write the inventory here")
    args = ap.parse_args()

    import flowkit as fk  # imported late so --help works without it

    experiment = os.path.abspath(args.experiment)
    wsp, fcs_dir = find_inputs(experiment, args.fcs_dir, args.workspace)

    ws = fk.Workspace(wsp, fcs_samples=fcs_dir)
    sample_ids = ws.get_sample_ids()
    if not sample_ids:
        sys.exit("The workspace resolved no samples against this FCS directory.")

    samples = []
    gate_sets = {}
    for sid in sample_ids:
        gates = []
        for gid in ws.get_gate_ids(sid):
            name, path = gid if isinstance(gid, tuple) else (gid, ())
            gates.append("/".join(tuple(path) + (name,)))
        gates.sort()
        gate_sets.setdefault(tuple(gates), []).append(sid)
        samples.append(
            {
                "sample_id": sid,
                "prefix": sid[:-4] if sid.lower().endswith(".fcs") else sid,
                "event_count": int(ws.get_sample(sid).event_count),
                "gates": gates,
            }
        )

    smp = ws.get_sample(sample_ids[0])
    channels = [
        {"pnn": n, "pns": s, "exported_column": exported_column(n, s)}
        for n, s in zip(smp.pnn_labels, smp.pns_labels)
    ]

    inventory = {
        "experiment_dir": experiment,
        "workspace": wsp,
        "fcs_dir": fcs_dir,
        "sample_count": len(samples),
        "samples": samples,
        "channels": channels,
        "gate_sets_consistent": len(gate_sets) == 1,
    }

    print(f"Experiment : {experiment}")
    print(f"Workspace  : {os.path.basename(wsp)}")
    print(f"FCS dir    : {os.path.relpath(fcs_dir, experiment)}")
    print(f"\nSamples ({len(samples)}):")
    for s in samples:
        print(f"  {s['prefix']:<28} {s['event_count']:>8,} events")
    if inventory["gate_sets_consistent"]:
        print(f"\nGates (identical for every sample):")
        for g in samples[0]["gates"]:
            print(f"  {g}")
    else:
        print("\nWARNING: samples do NOT share one gate set:")
        for gates, ids in gate_sets.items():
            print(f"  {len(ids)} sample(s): {', '.join(gates) or '(none)'}")
            print(f"    {', '.join(ids)}")
    print("\nChannels (PnN | PnS -> exported column):")
    for c in channels:
        print(f"  {c['pnn']:<12} | {c['pns']:<26} -> {c['exported_column']}")
    print(
        "\nNothing was written to the experiment folder."
        "\nConfirm with the person who ran the experiment which channel is DNA,"
        "\nwhich is the target signal, and what each gate means, before preparing an analysis."
    )

    if args.json:
        with open(args.json, "w") as fh:
            json.dump(inventory, fh, indent=2)
        print(f"\nInventory written to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
