#!/usr/bin/env bash
set -uo pipefail

# Orchestrates run_facs_report.sh across every "ready" dataset registered in
# datasets.json (skipping any marked "blocked"), for a single facspseudocolor
# repo ref. Prints a pass/fail summary and the report path for each dataset.
#
# Usage:
#   run_all.sh REPO_REF [DATASET_ID|all]
#
#   REPO_REF     Branch, tag, or commit SHA to test.
#   DATASET_ID   Run only this dataset id from datasets.json. Default: all.

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REGISTRY="$SCRIPT_DIR/datasets.json"
RUNNER="$SCRIPT_DIR/run_facs_report.sh"

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 REPO_REF [DATASET_ID|all]" >&2
  exit 2
fi
REPO_REF=$1
FILTER=${2:-all}

# The registry is deliberately not in the repository: it names unpublished
# experiments and holds absolute paths specific to one machine.
if [[ ! -f "$REGISTRY" ]]; then
  cat >&2 <<MSG
No dataset registry at:
  $REGISTRY

It is gitignored, so a fresh clone does not have one. Create yours from the
example and fill in each dataset's input_dir and runs_root:

  cp "$SCRIPT_DIR/datasets.example.json" "$REGISTRY"

Aim to cover all three plot_type modes (edu, ph3, poi) -- each takes a
different path through the package.
MSG
  exit 2
fi
export FACS_REPO_URL="${FACS_REPO_URL:-$(python3 -c "import json;print(json.load(open('$REGISTRY'))['repo_url'])")}"

TS="$(date -u +%Y%m%d-%H%M%S)"
REF_TAG="$(echo "$REPO_REF" | tr -c 'A-Za-z0-9._-' '_' | cut -c1-16)"

# Extract dataset rows as TSV: id\tstatus\ttemplate\tinput_dir\truns_root\tparams_json
# (Portable bash 3.2 read loop -- macOS ships bash 3.2 by default, which has
# no `mapfile`/`readarray` builtin.)
ROWS=()
while IFS= read -r __row; do
  ROWS+=("$__row")
done < <(python3 - "$REGISTRY" "$FILTER" <<'PY'
import json, sys
registry_path, filt = sys.argv[1], sys.argv[2]
data = json.load(open(registry_path))
for ds in data["datasets"]:
    if filt != "all" and ds["id"] != filt:
        continue
    print("\t".join([
        ds["id"],
        ds.get("status", "ready"),
        ds.get("template") or "",
        ds.get("input_dir") or "",
        ds.get("runs_root") or "",
        json.dumps(ds.get("render_params") or {}),
        ds.get("blocked_reason") or "",
    ]))
PY
)

if [[ ${#ROWS[@]} -eq 0 ]]; then
  echo "No dataset matched id '$FILTER' in $REGISTRY" >&2
  exit 2
fi

declare -a SUMMARY_LINES=()
OVERALL_STATUS=0

for row in "${ROWS[@]}"; do
  IFS=$'\t' read -r id status template input_dir runs_root params_json blocked_reason <<< "$row"

  if [[ "$status" == "blocked" ]]; then
    echo "=== $id: SKIPPED (blocked) ==="
    echo "  $blocked_reason"
    SUMMARY_LINES+=("$id	SKIPPED	$blocked_reason")
    continue
  fi

  RUN_DIR="$runs_root/${TS}_${id}_${REF_TAG}"
  echo "=== $id: running against ref '$REPO_REF' ==="
  echo "  input:    $input_dir"
  echo "  run dir:  $RUN_DIR"

  EXTRA_ARGS=()
  while IFS='=' read -r k v; do
    [[ -z "$k" ]] && continue
    EXTRA_ARGS+=("-P" "$k=$v")
  done < <(python3 -c "import json,sys; [print(f'{k}={v}') for k,v in json.loads(sys.argv[1]).items()]" "$params_json")

  # Guard against bash 3.2's "unbound variable" on "${ARRAY[@]}" when the
  # array is empty (e.g. a dataset with no extra render_params) under set -u.
  RUNNER_STATUS=0
  if [[ ${#EXTRA_ARGS[@]} -gt 0 ]]; then
    "$RUNNER" "$input_dir" "$RUN_DIR" "$template" "$REPO_REF" "${EXTRA_ARGS[@]}" || RUNNER_STATUS=$?
  else
    "$RUNNER" "$input_dir" "$RUN_DIR" "$template" "$REPO_REF" || RUNNER_STATUS=$?
  fi
  if [[ $RUNNER_STATUS -eq 0 ]]; then
    REPORT_HTML="$(find "$RUN_DIR/report" -maxdepth 1 -name '*.html' | head -n1)"
    echo "  RESULT: PASS -> ${REPORT_HTML:-$RUN_DIR/report}"
    SUMMARY_LINES+=("$id	PASS	${REPORT_HTML:-$RUN_DIR/report}")
  else
    echo "  RESULT: FAIL (see $RUN_DIR)"
    SUMMARY_LINES+=("$id	FAIL	$RUN_DIR")
    OVERALL_STATUS=1
  fi
  echo
done

echo "==================== SUMMARY ===================="
printf '%-24s %-10s %s\n' "DATASET" "STATUS" "REPORT / DETAIL"
for line in "${SUMMARY_LINES[@]}"; do
  IFS=$'\t' read -r id status detail <<< "$line"
  printf '%-24s %-10s %s\n' "$id" "$status" "$detail"
done

exit $OVERALL_STATUS
