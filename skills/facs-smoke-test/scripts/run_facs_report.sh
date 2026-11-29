#!/usr/bin/env bash
set -euo pipefail

# Generalized, reusable version of the reproducible facspseudocolor run
# pattern originally written ad hoc as a single-dataset EdU render
# script. Given one dataset's
# already-prepared analysis input directory, this pins a facspseudocolor
# repo ref, verifies/snapshots the inputs, clones+installs the pinned
# commit into an isolated R library, renders the requested Quarto report
# template, and writes a checksummed provenance record for the run.
#
# It does NOT gate FCS files, choose channels, or pick scientific
# parameters -- it only reproduces a render from an already-approved
# config.yml + gated CSVs. Preparing those inputs (FlowJo gating,
# FlowKit export scripts, choosing phase boundaries, etc.) is a separate,
# dataset-specific step that requires domain judgment.
#
# Usage:
#   run_facs_report.sh INPUT_DIR RUN_DIR TEMPLATE REPO_REF [-P key=value ...]
#
#   INPUT_DIR   Analysis input directory. Must contain config.yml and
#               flowjo_gated_csv/. May contain all_events_csv/, README.md,
#               provenance-manifest.json, flowjo-count-audit.csv, and a
#               checksum ledger named SHA256SUMS.txt or
#               SOURCE_SHA256SUMS.txt (verified if present; generated if
#               absent).
#   RUN_DIR     Destination run directory. Must not already exist.
#   TEMPLATE    Quarto template filename under inst/quarto in the
#               facspseudocolor source tree, e.g. facs_edu_standard_v2.qmd
#   REPO_REF    Branch, tag, or commit SHA to check out. If it looks like
#               a full 40-character SHA, the checked-out commit is
#               verified to match exactly; otherwise whatever commit the
#               ref resolves to is recorded (not pinned in advance).
#   -P key=value  Any number of extra Quarto render parameters, passed
#               through verbatim (same syntax `quarto render` itself uses).
#
# Env vars:
#   FACS_REPO_URL   Override the repository URL
#                   (default: https://github.com/SansamLab/facspseudocolor.git)
#
# Exit status is nonzero on any failure. On failure the run directory is
# left in place with an INCOMPLETE marker for inspection; it is not
# cleaned up automatically, and a subsequent run must use a fresh RUN_DIR.

if [[ $# -lt 4 ]]; then
  echo "Usage: $0 INPUT_DIR RUN_DIR TEMPLATE REPO_REF [-P key=value ...]" >&2
  exit 2
fi

INPUT_DIR=$1; shift
RUN_DIR=$1; shift
TEMPLATE=$1; shift
REPO_REF=$1; shift
EXTRA_PARAMS=("$@")

REPO_URL="${FACS_REPO_URL:-https://github.com/SansamLab/facspseudocolor.git}"

CONFIG_SOURCE="$INPUT_DIR/config.yml"
GATED_SOURCE="$INPUT_DIR/flowjo_gated_csv"
ALL_EVENTS_SOURCE="$INPUT_DIR/all_events_csv"
CONFIG_PATH="$RUN_DIR/config.yml"
GATED_DIR="$RUN_DIR/flowjo_gated_csv"
ALL_EVENTS_DIR="$RUN_DIR/all_events_csv"
SOURCE_DIR="$RUN_DIR/source"
R_LIBRARY="$RUN_DIR/Rlib"
REPORT_DIR="$RUN_DIR/report"

if [[ ! -f "$CONFIG_SOURCE" ]]; then
  echo "Required source config is missing: $CONFIG_SOURCE" >&2
  exit 1
fi
if [[ ! -d "$GATED_SOURCE" ]]; then
  echo "Required FlowJo-gated CSV directory is missing: $GATED_SOURCE" >&2
  exit 1
fi
HAVE_ALL_EVENTS=0
if [[ -d "$ALL_EVENTS_SOURCE" ]]; then
  HAVE_ALL_EVENTS=1
fi

# Refuse symlinks anywhere in the inputs being snapshotted.
if [[ -L "$CONFIG_SOURCE" ]] ||
   [[ -n "$(find "$GATED_SOURCE" \( -type l -o \( ! -type f ! -type d \) \) -print -quit)" ]] ||
   { [[ $HAVE_ALL_EVENTS -eq 1 ]] && [[ -n "$(find "$ALL_EVENTS_SOURCE" \( -type l -o \( ! -type f ! -type d \) \) -print -quit)" ]]; }; then
  echo "Analysis inputs must contain only regular files and directories; links are prohibited." >&2
  exit 1
fi

if [[ -e "$RUN_DIR" ]]; then
  echo "Run directory already exists; refusing to overwrite it: $RUN_DIR" >&2
  echo "Use a fresh RUN_DIR to create another run." >&2
  exit 1
fi

if command -v quarto >/dev/null 2>&1; then
  QUARTO_BIN="$(command -v quarto)"
elif [[ -x /Applications/RStudio.app/Contents/Resources/app/quarto/bin/quarto ]]; then
  QUARTO_BIN="/Applications/RStudio.app/Contents/Resources/app/quarto/bin/quarto"
else
  echo "Quarto was not found on PATH or in the standard RStudio location." >&2
  exit 1
fi

# Verify (or, if absent, generate) a checksum ledger for the source inputs
# actually used, before making a self-contained copy. If INPUT_DIR is itself
# a prior completed run directory (its own source/Rlib/report subtrees still
# present, or since removed), its ledger covers far more than the input
# subset this script cares about -- so filter it down to exactly the paths
# this script treats as inputs before verifying, the same way the original
# hand-written run_edu_standard_v2_59bf444.sh scoped its own INPUT_SHA256SUMS
# ledger out of a broader SOURCE_SHA256SUMS ledger. Verifying the unfiltered
# ledger would fail on files that were never actually inputs.
EXISTING_LEDGER=""
for candidate in "$INPUT_DIR/SHA256SUMS.txt" "$INPUT_DIR/SOURCE_SHA256SUMS.txt"; do
  if [[ -f "$candidate" ]]; then
    EXISTING_LEDGER="$candidate"
    break
  fi
done
if [[ -n "$EXISTING_LEDGER" ]]; then
  echo "Verifying source inputs against existing ledger: $EXISTING_LEDGER"
  (
    cd "$INPUT_DIR"
    awk '$2 == "config.yml" || $2 == "README.md" ||
         $2 == "flowjo-count-audit.csv" || $2 == "provenance-manifest.json" ||
         $2 ~ /^flowjo_gated_csv\// || $2 ~ /^all_events_csv\//' \
        "$(basename "$EXISTING_LEDGER")" > /tmp/facs_input_ledger.$$.txt
    if [[ ! -s /tmp/facs_input_ledger.$$.txt ]]; then
      echo "Existing ledger contained no recognized input paths; nothing to verify against it." >&2
    else
      shasum -a 256 -c /tmp/facs_input_ledger.$$.txt
    fi
    rm -f /tmp/facs_input_ledger.$$.txt
  )
else
  echo "No existing checksum ledger found in $INPUT_DIR; one will be generated for this run only." >&2
fi

mkdir -p "$RUN_DIR" "$R_LIBRARY" "$REPORT_DIR"
echo "Run has not completed." > "$RUN_DIR/INCOMPLETE"

cp "$CONFIG_SOURCE" "$CONFIG_PATH"
cp -R "$GATED_SOURCE" "$GATED_DIR"
if [[ $HAVE_ALL_EVENTS -eq 1 ]]; then
  cp -R "$ALL_EVENTS_SOURCE" "$ALL_EVENTS_DIR"
fi
for metadata_name in README.md flowjo-count-audit.csv provenance-manifest.json; do
  if [[ -f "$INPUT_DIR/$metadata_name" ]]; then
    cp "$INPUT_DIR/$metadata_name" "$RUN_DIR/$metadata_name"
  fi
done

# Record and verify a checksum ledger covering exactly what was copied.
(
  cd "$RUN_DIR"
  find config.yml flowjo_gated_csv $([[ $HAVE_ALL_EVENTS -eq 1 ]] && echo all_events_csv) -type f -print0 \
    | xargs -0 shasum -a 256 | sort -k2 > INPUT_SHA256SUMS.txt
  shasum -a 256 -c INPUT_SHA256SUMS.txt
)

# Obtain and install the requested repository ref from GitHub.
git clone "$REPO_URL" "$SOURCE_DIR"

# Resolve REPO_REF to a commit before detaching.
#
# A fresh clone has only the default branch locally, so any other branch name
# exists solely as origin/<name>. `git checkout --detach <that name>` then takes
# git's DWIM path, which creates a tracking branch and so implies -b:
#
#   fatal: '--detach' cannot be used with '-b/-B/--orphan'
#
# Resolving first accepts a full or short SHA, a tag, and a remote-only branch
# alike. The literal ref is tried before origin/<ref>, matching git's own
# precedence, so a tag shadowing a branch name behaves as it would elsewhere.
RESOLVED_COMMIT="$(
  git -C "$SOURCE_DIR" rev-parse --verify --quiet "${REPO_REF}^{commit}" \
    || git -C "$SOURCE_DIR" rev-parse --verify --quiet "origin/${REPO_REF}^{commit}" \
    || true
)"
if [[ -z "$RESOLVED_COMMIT" ]]; then
  echo "Requested ref not found in $REPO_URL: $REPO_REF" >&2
  exit 1
fi
git -C "$SOURCE_DIR" checkout --detach "$RESOLVED_COMMIT"
CHECKED_OUT_COMMIT="$(git -C "$SOURCE_DIR" rev-parse HEAD)"
if [[ "$REPO_REF" =~ ^[0-9a-fA-F]{40}$ ]] && [[ "$CHECKED_OUT_COMMIT" != "$REPO_REF" ]]; then
  echo "Checked-out repository commit does not match the pinned commit." >&2
  exit 1
fi

R CMD INSTALL -l "$R_LIBRARY" "$SOURCE_DIR"

TEMPLATE_PATH="$R_LIBRARY/facspseudocolor/quarto/$TEMPLATE"
if [[ ! -f "$TEMPLATE_PATH" ]]; then
  echo "Requested template not found in installed package: $TEMPLATE_PATH" >&2
  exit 1
fi

RENDER_ARGS=(render "$TEMPLATE_PATH" --output-dir "$REPORT_DIR" -P "config=$CONFIG_PATH")

# flowjo_all_events_dir must be an ABSOLUTE path: Quarto resolves relative -P
# paths against the .qmd file's own directory (inside the installed package
# library, not RUN_DIR), so any relative value passed in from the caller
# (e.g. a dataset registry entry) would silently point at the wrong place.
# Drop any caller-supplied flowjo_all_events_dir and always inject the real
# absolute path ourselves when an all_events_csv/ directory was copied in --
# this mirrors what the original hand-written script did (it passed
# "$ALL_EVENTS_DIR", already absolute).
if [[ ${#EXTRA_PARAMS[@]} -gt 0 ]]; then
  FILTERED_EXTRA_PARAMS=()
  n=${#EXTRA_PARAMS[@]}
  i=0
  while [[ $i -lt $n ]]; do
    flag="${EXTRA_PARAMS[$i]}"
    value="${EXTRA_PARAMS[$((i+1))]:-}"
    if [[ "$flag" == "-P" && "$value" == flowjo_all_events_dir=* ]]; then
      i=$((i+2))
      continue
    fi
    FILTERED_EXTRA_PARAMS+=("$flag")
    [[ -n "${EXTRA_PARAMS[$((i+1))]+set}" ]] && FILTERED_EXTRA_PARAMS+=("$value")
    i=$((i+2))
  done
  if [[ ${#FILTERED_EXTRA_PARAMS[@]} -gt 0 ]]; then
    RENDER_ARGS+=("${FILTERED_EXTRA_PARAMS[@]}")
  fi
fi
# Only inject flowjo_all_events_dir if the target template actually
# declares that param in its YAML front matter -- Quarto/knitr errors out
# ("render params not declared in YAML") if you pass -P for a param a
# template doesn't declare. Not every template supports the all-events
# display overlay (e.g. the generic facs_pseudocolor.qmd doesn't), even
# when the dataset's input_dir happens to have an all_events_csv/ directory.
if [[ $HAVE_ALL_EVENTS -eq 1 ]] && grep -q '^[[:space:]]*flowjo_all_events_dir:' "$TEMPLATE_PATH"; then
  RENDER_ARGS+=(-P "flowjo_all_events_dir=$ALL_EVENTS_DIR")
fi

R_LIBS="$R_LIBRARY" "$QUARTO_BIN" "${RENDER_ARGS[@]}"

(
  cd "$REPORT_DIR"
  find . -type f -print0 | xargs -0 shasum -a 256 | sort -k2 > "$RUN_DIR/REPORT_SHA256SUMS.txt"
)

{
  echo "facspseudocolor repository: $REPO_URL"
  echo "requested ref: $REPO_REF"
  echo "checked-out commit: $CHECKED_OUT_COMMIT"
  echo "input snapshot source: $INPUT_DIR"
  echo "report template: $TEMPLATE"
  echo "extra render params: ${EXTRA_PARAMS[*]:-(none)}"
  echo "R version: $(R --version | head -n 1)"
  echo "Quarto version: $($QUARTO_BIN --version)"
  echo "run timestamp: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$RUN_DIR/RUN_PROVENANCE.txt"

rm -f "$RUN_DIR/INCOMPLETE"
echo "Run completed successfully." > "$RUN_DIR/COMPLETE"

echo "Self-contained run created: $RUN_DIR"
echo "Report directory: $REPORT_DIR"
