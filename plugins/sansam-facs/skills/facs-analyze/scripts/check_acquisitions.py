#!/usr/bin/env python3
"""Flag acquisition problems before they reach an analysis.

Two checks, both learned from real failures:

1. **Purity.** The fraction of recorded events passing the Single Cells gate.
   A dirty acquisition (mostly debris, doublets or aggregates) breaks the
   frozen EdU model, whose features are kernel-density estimates over the
   complete event frame. On 2026-11-16 one sample was 17.9% single cells and
   the model called 36.5% of its G1 cells EdU-positive; the analysis failed to
   fit a background. Needs a workspace with a Single Cells gate.

2. **Timeline.** When each acquisition was recorded. Comparing a sample
   acquired at the end of a session against references from its start is a
   batch confound. On 2026-11-16 a rerun acquired 57 minutes after its group
   had 28% lower EdU in G1, which moved that condition's normalized EdU level
   from 0.99x to 0.70x.

Read-only.

    python3 check_acquisitions.py "<experiment dir>" [--gate "Single Cells"]
"""
from __future__ import annotations

import argparse
import os
import sys
import datetime as dt

PURITY_WARN = 0.35  # below this, the frozen model is unreliable


def acquisition_time(path: str) -> dt.datetime:
    """Best available acquisition time.

    Prefers the FCS $DATE/$BTIM keywords; falls back to the file's modification
    time, which on this cytometer's exports tracks when the tube was recorded.
    The fallback is approximate: a file copied without preserving timestamps
    would mislead, so treat close gaps as unresolved rather than meaningful.
    """
    import flowkit as fk

    meta = fk.Sample(path).get_metadata()
    date, btim = meta.get("date"), meta.get("btim")
    if date and btim:
        for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
            try:
                return dt.datetime.strptime(f"{date} {btim}", fmt)
            except ValueError:
                continue
    return dt.datetime.fromtimestamp(os.path.getmtime(path))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment")
    ap.add_argument("--fcs-dir", default=None)
    ap.add_argument("--workspace", default=None)
    ap.add_argument("--gate", default="Single Cells")
    ap.add_argument("--mapping", default=None,
                    help="mapping.json; enables the per-group spread check")
    args = ap.parse_args()

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from inventory_workspace import find_inputs

    import flowkit as fk

    experiment = os.path.abspath(args.experiment)
    wsp, fcs_dir = find_inputs(experiment)
    wsp = args.workspace or wsp
    fcs_dir = args.fcs_dir or fcs_dir

    ws = fk.Workspace(wsp, fcs_samples=fcs_dir)
    rows = []
    for sid in ws.get_sample_ids():
        path = os.path.join(fcs_dir, sid)
        total = int(ws.get_sample(sid).event_count)
        gated = None
        try:
            ws.analyze_samples(sample_id=sid, verbose=False)
            gated = int(ws.get_gate_membership(sid, args.gate).sum())
        except Exception:
            pass
        rows.append({"sample": sid[:-4] if sid.lower().endswith(".fcs") else sid,
                     "when": acquisition_time(path), "total": total, "gated": gated})

    rows.sort(key=lambda r: r["when"])
    print("Acquisition order\n")
    print(f"{'time':>8}  {'gap':>7}  {'total':>8}  {args.gate:>12}  {'%':>6}  sample")
    previous = None
    dirty, gaps = [], []
    for r in rows:
        gap = "" if previous is None else f"+{int((r['when'] - previous).total_seconds() // 60)}m"
        pct = "" if r["gated"] is None else f"{100 * r['gated'] / r['total']:.1f}%"
        gated = "-" if r["gated"] is None else f"{r['gated']:,}"
        print(f"{r['when']:%H:%M}  {gap:>7}  {r['total']:>8,}  {gated:>12}  {pct:>6}  {r['sample']}")
        if r["gated"] is not None and r["gated"] / r["total"] < PURITY_WARN:
            dirty.append((r["sample"], 100 * r["gated"] / r["total"]))
        if previous is not None and (r["when"] - previous).total_seconds() > 1800:
            gaps.append((r["sample"], int((r["when"] - previous).total_seconds() // 60)))
        previous = r["when"]

    print()
    if dirty:
        print(f"WARNING: below {PURITY_WARN:.0%} single cells -- the frozen EdU model is")
        print("         unreliable on these; draw gates in FlowJo instead:")
        for name, pct in dirty:
            print(f"           {name}  ({pct:.1f}%)")
    if gaps:
        print("WARNING: acquired more than 30 min after the previous sample. Check that")
        print("         each condition is compared against references from its own block:")
        for name, minutes in gaps:
            print(f"           {name}  (+{minutes} min)")
    if args.mapping:
        import json

        with open(args.mapping) as fh:
            groups = json.load(fh).get("groups", [])
        when = {r["sample"]: r["when"] for r in rows}
        spread = []
        for group in groups:
            times = [when[s["fcs"][:-4]] for s in group["samples"]
                     if s["fcs"][:-4] in when]
            if len(times) < 2:
                continue
            minutes = int((max(times) - min(times)).total_seconds() // 60)
            spread.append((group["label"], minutes))
        if spread:
            print("Per-group acquisition spread (first to last sample in the group):")
            for label, minutes in spread:
                flag = "  <-- samples compared across a long gap" if minutes > 30 else ""
                print(f"  {label:<24} {minutes:>4} min{flag}")
            print()

    reruns = [r["sample"] for r in rows if "rerun" in r["sample"].lower()]
    if reruns:
        print("NOTE: these look like reruns. Confirm with the experimenter which of each")
        print("      pair to use, and keep every group's samples from one block:")
        for name in reruns:
            print(f"        {name}")
    if not (dirty or gaps or reruns):
        print("No purity or timing problems found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
