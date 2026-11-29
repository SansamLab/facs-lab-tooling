#!/usr/bin/env python3
"""Produce an anonymized, synthetic-but-realistic copy of a real FlowJo/FCS
flow-cytometry dataset, safe to consider committing to the facspseudocolor
repo as a test fixture (only after the verification step below passes and a
human has reviewed the output).

What this does, given a directory of real .fcs files plus one FlowJo .wsp
gating them:

1. Builds a consistent original-name -> synthetic-name mapping (one entry
   per .fcs file, reused everywhere that name appears).
2. For each .fcs file, writes a new FCS file whose TEXT segment keeps ONLY
   an explicit allowlist of scientifically-relevant keywords (instrument
   model, timestep, and -- optionally -- the compensation/spillover matrix)
   plus synthetic replacements for $FIL/tube-name. Every other keyword from
   the real file (operator, instrument serial number, acquisition date/
   time, tube/sample GUIDs, Windows machine info, etc.) is dropped, not
   merely edited -- this was verified empirically against flowio 1.4.0:
   `FlowData.write_fcs(path, metadata=...)` only emits the keywords you
   explicitly pass (plus the structural ones -- PnN/PnB/PnE/PnG/par/mode/
   byteord/tot/tbid-free event-data framing -- which it manages itself from
   the loaded event data and channel table); nothing else round-trips.
   Event data itself is preserved exactly if untouched.
3. Adds small, per-channel-calibrated random jitter to every non-Time
   numeric event value (multiplicative + additive Gaussian noise), sized
   as a fraction of that channel's own standard deviation -- large enough
   to defeat exact-value fingerprinting/re-identification, small enough
   that it should not move events across existing FlowJo gate boundaries.
   This is a *should*, not a guarantee -- always run --verify before
   trusting the result. The Time channel is left untouched (jittering
   acquisition time can create out-of-order events with no privacy
   benefit).
4. Rewrites the .wsp XML: every occurrence of an original .fcs filename or
   sample-node name is replaced with its synthetic counterpart. Gate
   geometry (thresholds, polygon vertices) is left untouched.
5. Writes a private JSON mapping file (original name -> synthetic name,
   per-file noise seed) to a path *outside* the anonymized output
   directory -- never inside it, so it can never be accidentally
   committed.
6. Optionally (--verify), re-runs a FlowKit gate re-evaluation against
   both the original and the anonymized fcs+wsp and prints a per-
   population event-count comparison, flagging anything that moved by
   more than --tolerance (default 5%) so a human can decide whether the
   noise level needs adjusting before this goes anywhere near a commit.

This script does NOT decide the noise level is "safe enough" -- it reports
a diff for a human to judge. It does NOT downsample or drop samples/
conditions -- replicate/condition structure is preserved so the fixture
still exercises the same code paths. It does NOT touch gate geometry.

Requires: flowkit, flowio, numpy.

Usage:
    anonymize_facs_dataset.py \\
        --source-dir /path/to/real/Exp_folder \\
        --workspace /path/to/real/experiment.wsp \\
        --out-dir /path/to/anonymized/output \\
        --mapping-out /path/outside/repo/mapping.json \\
        [--noise-frac 0.02] [--seed 20260914] [--keep-instrument-metadata] [--verify]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------------------
# Name mapping
# ---------------------------------------------------------------------------

_ADJECTIVES = [
    "amber", "azure", "coral", "cedar", "dusty", "ember", "fern", "granite",
    "hazel", "indigo", "jade", "lilac", "maple", "onyx", "pewter", "quartz",
    "russet", "sable", "teal", "umber", "violet", "willow", "cobalt", "birch",
]
_NOUNS = [
    "falcon", "harbor", "meadow", "orchid", "canyon", "delta", "summit",
    "prairie", "glacier", "tundra", "lagoon", "thicket", "ridge", "cove",
    "grove", "basin", "plateau", "reef", "atoll", "mesa", "fjord", "steppe",
]


def synthetic_name(original: str, salt: str, index: int) -> str:
    """Deterministic-per-salt, human-readable, non-identifying replacement
    name. Same (original, salt) always maps to the same synthetic name."""
    h = hashlib.sha256(f"{salt}:{original}".encode()).hexdigest()
    adj = _ADJECTIVES[int(h[0:8], 16) % len(_ADJECTIVES)]
    noun = _NOUNS[int(h[8:16], 16) % len(_NOUNS)]
    return f"{adj}-{noun}-{index:02d}"


def build_mapping(fcs_paths: list[Path], salt: str) -> dict[str, str]:
    mapping = {}
    for i, p in enumerate(sorted(fcs_paths, key=lambda x: x.name), start=1):
        mapping[p.name] = synthetic_name(p.stem, salt, i) + ".fcs"
    return mapping


# ---------------------------------------------------------------------------
# FCS TEXT-segment allowlist + event perturbation (via flowio)
# ---------------------------------------------------------------------------

# Keywords kept verbatim from the original file because they describe the
# instrument/acquisition setup, not identity, and downstream tooling may
# rely on them. Everything NOT in this set (plus the synthetic overrides
# below) is dropped -- default-deny, not a denylist of "bad" keywords.
_SAFE_KEYWORDS_DEFAULT = {"cyt", "timestep"}
_COMPENSATION_KEYWORDS = {
    "spillover", "compchh", "compbgh", "compafh", "comph", "compgainh",
    "compcha", "compbga", "compafa", "compa", "compgaina",
}


def build_synthetic_metadata(original_text: dict, synthetic_stem: str,
                              synthetic_filename: str, keep_instrument_metadata: bool) -> dict:
    keep = set(_SAFE_KEYWORDS_DEFAULT)
    if keep_instrument_metadata:
        keep |= _COMPENSATION_KEYWORDS
    metadata = {k: v for k, v in original_text.items() if k in keep}
    metadata["fil"] = synthetic_filename
    metadata["tbnm"] = synthetic_stem
    return metadata


def perturb_events(arr: np.ndarray, channel_names: list[str], noise_frac: float,
                    rng: np.random.Generator, passthrough_names: tuple[str, ...] = ("Time",)) -> np.ndarray:
    """Add per-channel-calibrated multiplicative + additive Gaussian noise
    to every column whose name isn't in passthrough_names."""
    out = arr.astype(np.float64).copy()
    for col, name in enumerate(channel_names):
        if name in passthrough_names:
            continue
        col_vals = out[:, col]
        std = col_vals.std()
        if std == 0 or not np.isfinite(std):
            continue
        mult_noise = rng.normal(1.0, noise_frac, size=col_vals.shape)
        add_noise = rng.normal(0.0, noise_frac * std, size=col_vals.shape)
        out[:, col] = col_vals * mult_noise + add_noise
    return out


def anonymize_one_fcs(src_path: Path, dst_path: Path, synthetic_filename: str,
                       noise_frac: float, seed: int, keep_instrument_metadata: bool) -> None:
    import flowio

    fd = flowio.FlowData(str(src_path))
    channel_names = [fd.channels[i + 1]["pnn"] for i in range(fd.channel_count)]
    arr = fd.as_array()

    rng = np.random.default_rng(seed)
    perturbed = perturb_events(arr, channel_names, noise_frac, rng)
    fd.events = perturbed.flatten().tolist()

    synthetic_stem = Path(synthetic_filename).stem
    metadata = build_synthetic_metadata(fd.text, synthetic_stem, synthetic_filename, keep_instrument_metadata)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    fd.write_fcs(str(dst_path), metadata=metadata)


# ---------------------------------------------------------------------------
# .wsp XML rewriting (name substitution only; gate geometry untouched)
# ---------------------------------------------------------------------------

def rewrite_workspace(src_wsp: Path, dst_wsp: Path, mapping: dict[str, str]) -> None:
    content = src_wsp.read_text(encoding="utf-8", errors="replace")
    # Longest-original-name-first avoids partial-substring collisions when
    # one filename's stem is a prefix of another's.
    for original, synthetic in sorted(mapping.items(), key=lambda kv: -len(kv[0])):
        stem_orig, stem_syn = Path(original).stem, Path(synthetic).stem
        content = content.replace(original, synthetic)
        content = content.replace(stem_orig, stem_syn)
    dst_wsp.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Verification: compare gated population counts before vs after
# ---------------------------------------------------------------------------

def verify(original_dir: Path, original_wsp: Path, anon_dir: Path, anon_wsp: Path,
           mapping: dict[str, str], tolerance: float,
           populations: tuple[str, ...] = ("Single Cells",)) -> bool:
    import flowkit as fk

    orig_fcs = [str(original_dir / name) for name in mapping.keys()]
    anon_fcs = [str(anon_dir / name) for name in mapping.values()]

    ws_orig = fk.Workspace(str(original_wsp), fcs_samples=orig_fcs, filename_as_id=True)
    ws_orig.analyze_samples(use_mp=False)
    ws_anon = fk.Workspace(str(anon_wsp), fcs_samples=anon_fcs, filename_as_id=True)
    ws_anon.analyze_samples(use_mp=False)

    ok = True
    print(f"{'sample':30s} {'population':16s} {'orig n':>8s} {'anon n':>8s} {'delta%':>8s}")
    for orig_name, anon_name in mapping.items():
        for population in populations:
            try:
                gp_o = ws_orig.find_matching_gate_paths(orig_name, population)[0]
                gp_a = ws_anon.find_matching_gate_paths(anon_name, population)[0]
                n_o = len(ws_orig.get_gate_events(orig_name, population, gp_o, source="raw"))
                n_a = len(ws_anon.get_gate_events(anon_name, population, gp_a, source="raw"))
            except Exception as exc:  # noqa: BLE001 - report, don't crash the whole run
                print(f"  ! {orig_name} / {population}: {exc}")
                ok = False
                continue
            delta_pct = 100.0 * (n_a - n_o) / n_o if n_o else float("nan")
            flag = "  <-- OVER TOLERANCE" if abs(delta_pct) > tolerance * 100 else ""
            print(f"{orig_name:30s} {population:16s} {n_o:8d} {n_a:8d} {delta_pct:7.2f}%{flag}")
            if abs(delta_pct) > tolerance * 100:
                ok = False
    return ok


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source-dir", required=True, type=Path, help="Directory containing the real .fcs files")
    ap.add_argument("--workspace", required=True, type=Path, help="Real FlowJo .wsp gating those files")
    ap.add_argument("--out-dir", required=True, type=Path, help="Destination for anonymized .fcs + .wsp")
    ap.add_argument("--mapping-out", required=True, type=Path,
                     help="Where to write the private original->synthetic name mapping. "
                          "Must NOT be inside --out-dir.")
    ap.add_argument("--noise-frac", type=float, default=0.02,
                     help="Per-channel noise as a fraction of that channel's std dev (default 0.02)")
    ap.add_argument("--seed", type=int, default=None, help="Base RNG seed (default: random, recorded in mapping-out)")
    ap.add_argument("--keep-instrument-metadata", action="store_true",
                     help="Also keep the real compensation/spillover matrix in the output FCS TEXT segment. "
                          "Off by default (facspseudocolor's FlowJo-mode exports read raw, uncompensated "
                          "channels, so this is rarely needed and is one more thing to scrub).")
    ap.add_argument("--verify", action="store_true", help="Re-gate original vs anonymized and diff population counts")
    ap.add_argument("--verify-populations", nargs="+", default=["Single Cells"],
                     help="FlowJo population names to compare during --verify (default: 'Single Cells')")
    ap.add_argument("--tolerance", type=float, default=0.05, help="Verification tolerance as a fraction (default 0.05)")
    args = ap.parse_args()

    if args.mapping_out.resolve().is_relative_to(args.out_dir.resolve()):
        ap.error("--mapping-out must not be inside --out-dir (it would ship with the fixture)")

    fcs_paths = sorted(args.source_dir.glob("*.fcs"))
    if not fcs_paths:
        ap.error(f"no .fcs files found in {args.source_dir}")

    base_seed = args.seed if args.seed is not None else int.from_bytes(np.random.bytes(4), "big")
    salt = hashlib.sha256(str(base_seed).encode()).hexdigest()[:16]
    mapping = build_mapping(fcs_paths, salt)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    per_file_seeds = {}
    for orig_path in fcs_paths:
        synthetic_filename = mapping[orig_path.name]
        file_seed = base_seed ^ int(hashlib.sha256(orig_path.name.encode()).hexdigest()[:8], 16)
        per_file_seeds[orig_path.name] = file_seed
        dst_path = args.out_dir / synthetic_filename
        anonymize_one_fcs(orig_path, dst_path, synthetic_filename, args.noise_frac, file_seed,
                           args.keep_instrument_metadata)
        print(f"  {orig_path.name}  ->  {synthetic_filename}")

    anon_wsp = args.out_dir / (synthetic_name(args.workspace.stem, salt, 0) + ".wsp")
    rewrite_workspace(args.workspace, anon_wsp, mapping)
    print(f"  {args.workspace.name}  ->  {anon_wsp.name}")

    args.mapping_out.parent.mkdir(parents=True, exist_ok=True)
    args.mapping_out.write_text(json.dumps({
        "source_dir": str(args.source_dir),
        "workspace": str(args.workspace),
        "out_dir": str(args.out_dir),
        "anon_workspace": str(anon_wsp),
        "base_seed": base_seed,
        "noise_frac": args.noise_frac,
        "fcs_mapping": mapping,
        "per_file_seeds": per_file_seeds,
    }, indent=2), encoding="utf-8")
    print(f"\nPrivate mapping written to: {args.mapping_out}")
    print("This mapping file traces synthetic names back to the real dataset.")
    print("Keep it OUTSIDE the repo and outside anything you intend to share.")

    if args.verify:
        print("\n--- verification: gated population counts, original vs anonymized ---")
        passed = verify(args.source_dir, args.workspace, args.out_dir, anon_wsp, mapping, args.tolerance,
                         tuple(args.verify_populations))
        if not passed:
            print("\nVERIFICATION FAILED: some population moved beyond tolerance, or a "
                  "gate could not be re-evaluated. Do not treat this output as fixture-ready "
                  "-- inspect the diff above, consider lowering --noise-frac, and re-run.")
            return 1
        print("\nVerification passed within tolerance. Still get a human to look at the "
              "actual anonymized report render before committing anything.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
