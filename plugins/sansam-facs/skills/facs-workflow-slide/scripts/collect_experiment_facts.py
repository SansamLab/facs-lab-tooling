#!/usr/bin/env python3
"""Collect what an experiment folder says about how the experiment was done.

Gathers, in order of trust:

1. Written notes: *.md / *.txt anywhere under the experiment folder (the
   facs-analyze EXPERIMENT_README is one of these). Pass the top-level
   experiment folder, not the Exp_* acquisition subfolder.
2. FlowJo canvas text boxes: free text typed onto a layout. FlowJo stores
   these as <StyledText> elements, not as <Annotation>; the per-plot
   <Annotation> boxes are almost always just a {fj.anno.samplename}
   placeholder. Reuses facs-analyze/scripts/read_layout_text.py.
3. Workspace structure: sample names, gate tree with the channels each gate
   is drawn on, axis labels (often carry the dye, e.g. "EdU Intensity
   (AF647)"), and cytometer/date keywords.

Read-only. Prints a human-readable report; --json writes the same facts to a
file outside the experiment folder.

    python3 collect_experiment_facts.py "/path/to/experiment" [--json facts.json]
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
from collections import Counter, OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
LAYOUT_READER = os.path.normpath(
    os.path.join(HERE, "..", "..", "facs-analyze", "scripts", "read_layout_text.py")
)
NOTE_EXT = (".md", ".txt")
SKIP_DIRS = {"Backup", ".claude", "flowjo_export", "all_events", "results"}


def find_workspaces(root: str) -> list[str]:
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.endswith("_facspseudocolor")]
        out += [os.path.join(d, f) for f in files if f.lower().endswith(".wsp")]
    return sorted(out)


def find_notes(root: str) -> list[str]:
    seen = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.endswith("_facspseudocolor")]
        for f in files:
            if f.lower().endswith(NOTE_EXT) and not f.startswith("."):
                seen.append(os.path.join(d, f))
    return sorted(seen)


def layout_text(wsp: str) -> list[str]:
    if not os.path.exists(LAYOUT_READER):
        return [f"(read_layout_text.py not found at {LAYOUT_READER})"]
    r = subprocess.run([sys.executable, "-I", LAYOUT_READER, wsp], capture_output=True, text=True)
    return [l[len("[TEXT] "):] for l in r.stdout.splitlines() if l.startswith("[TEXT] ")]


def workspace_structure(wsp: str) -> dict:
    s = open(wsp, encoding="utf-8", errors="ignore").read()
    samples = OrderedDict()
    for m in re.finditer(r'<SampleNode\b[^>]*\bname="([^"]+)"', s):
        samples[html.unescape(m.group(1))] = None
    # Gate tree: population name -> channels its gate is drawn on.
    gates = OrderedDict()
    for m in re.finditer(r'<Population\b[^>]*\bname="([^"]+)"[^>]*>(.*?)</Gate>', s, re.S):
        name = html.unescape(m.group(1)).strip()
        dims = re.findall(r'data-type:name="([^"]+)"', m.group(2))[:2]
        if name not in gates and dims:
            gates[name] = dims
    axes = Counter(
        f'{n} = "{html.unescape(l)}"'
        for n, l in re.findall(r'<Axis\b[^>]*\bname="([^"]+)"[^>]*\blabel="([^"]+)"', s)
    )
    kw = {}
    for k in ("$CYT", "$DATE", "$OP", "$SRC", "$PROJ"):
        vals = set(re.findall(r'name="%s"\s+value="([^"]*)"' % re.escape(k), s))
        if vals:
            kw[k] = sorted(vals)
    layouts = re.findall(r'<Layout name="([^"]+)"', s)
    return {
        "samples": list(samples),
        "gates": gates,
        "axis_labels": [a for a, _ in axes.most_common()],
        "keywords": kw,
        "layouts": layouts,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("experiment")
    ap.add_argument("--json", help="write facts here (must be outside the experiment folder)")
    a = ap.parse_args()
    root = os.path.abspath(a.experiment)
    if not os.path.isdir(root):
        sys.exit(f"Not a directory: {root}")

    facts = {"experiment": root, "notes": {}, "workspaces": {}}
    for p in find_notes(root):
        try:
            facts["notes"][p] = open(p, encoding="utf-8", errors="replace").read()
        except OSError as e:
            facts["notes"][p] = f"(unreadable: {e})"
    for w in find_workspaces(root):
        st = workspace_structure(w)
        st["canvas_text"] = layout_text(w)
        facts["workspaces"][w] = st

    print(f"# Experiment: {root}\n")
    print("## Written notes")
    if not facts["notes"]:
        print("(none)")
    for p, t in facts["notes"].items():
        print(f"\n### {os.path.relpath(p, root)}\n{t.strip()}")
    for w, st in facts["workspaces"].items():
        print(f"\n## Workspace: {os.path.relpath(w, root)}")
        print("\n### Canvas text boxes (protocol notes usually live here)")
        print("\n".join(f"- {t}" for t in st["canvas_text"]) or "(none)")
        print(f"\n### Samples ({len(st['samples'])})")
        print("\n".join(f"- {x}" for x in st["samples"]))
        print("\n### Gates (population: channels)")
        print("\n".join(f"- {g}: {' vs '.join(d)}" for g, d in st["gates"].items()) or "(none)")
        print("\n### Axis labels")
        print("\n".join(f"- {x}" for x in st["axis_labels"]) or "(none)")
        print("\n### Keywords")
        print("\n".join(f"- {k}: {', '.join(v)}" for k, v in st["keywords"].items()) or "(none)")
    if not facts["workspaces"]:
        print("\n(no .wsp found)")

    if a.json:
        out = os.path.abspath(a.json)
        if out.startswith(root + os.sep):
            sys.exit("Refusing to write inside the experiment folder; pick another --json path.")
        with open(out, "w") as f:
            json.dump(facts, f, indent=2)
        print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
