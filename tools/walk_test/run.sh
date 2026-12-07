#!/usr/bin/env bash
# Walk test runner: materialize a fresh customer playbook, install the
# stop-at-the-door hook, run one headless Claude Code session per case, score.
#
#   run.sh [--cases 1,13] [--out DIR] [--dry]
#
# --dry does the setup (init + settings) and prints the claude commands instead
# of running them. A real run costs money (up to $1 per case) and needs a
# Claude login; it is not part of CI. Never use `claude --bare` here: it skips
# the hooks and CLAUDE.md, which are the whole point.
set -euo pipefail

CASES=""
OUT=""
DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --cases) CASES="${2:?--cases needs a list such as 1,13}"; shift 2 ;;
    --out) OUT="${2:?--out needs a folder}"; shift 2 ;;
    --dry) DRY=1; shift ;;
    *) echo "usage: run.sh [--cases 1,13] [--out DIR] [--dry]" >&2; exit 2 ;;
  esac
done

HERE="$(cd "$(dirname "$0")" && pwd -P)"
REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
PY="${WALK_PYTHON:-$(git -C "$REPO" rev-parse --path-format=absolute --git-common-dir)/../venv/bin/python}"
PY="$(cd "$(dirname "$PY")" && pwd -P)/$(basename "$PY")"
WXCLI="${WXCLI:-$(dirname "$PY")/wxcli}"
CLAUDE_BIN="${CLAUDE_BIN:-claude}"

[ -x "$PY" ] || { echo "walk-test: interpreter not found: $PY (set WALK_PYTHON)" >&2; exit 1; }
[ -x "$WXCLI" ] || { echo "walk-test: wxcli not found: $WXCLI (set WXCLI)" >&2; exit 1; }

OUT="${OUT:-${TMPDIR:-/tmp}/walk-test-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd -P)"
# A reused folder would mix old case files into this run's results.
[ -z "$(ls -A "$OUT")" ] || { echo "walk-test: $OUT is not empty; pass a new or empty --out folder" >&2; exit 1; }

# Step 1: fresh playbook from THIS checkout's bundle, not the one wxcli is installed from.
PYTHONPATH="$REPO/src" "$WXCLI" init "$OUT/playbook" --claude-only --yes
BUNDLE="$REPO/src/wxcli/_playbook"
{ cmp "$OUT/playbook/CLAUDE.md" "$BUNDLE/CLAUDE.md" && diff -rq "$OUT/playbook/docs" "$BUNDLE/docs"; } \
  || { echo "walk-test: the playbook does not match $BUNDLE (CLAUDE.md or docs differ); aborting" >&2; exit 1; }

# Sessions must load only the MCP servers a customer's session starts (the ones
# the playbook's settings.json enables), never the account's claude.ai connectors.
# mcp_config writes that filtered set to $OUT/mcp-isolated.json for --strict-mcp-config.
[ -f "$OUT/playbook/.mcp.json" ] \
  || { echo "walk-test: $OUT/playbook/.mcp.json is missing after init; refusing to run without MCP isolation" >&2; exit 1; }
"$PY" -I -c '
import sys
from pathlib import Path
repo, out = sys.argv[1:3]
sys.path.insert(0, repo)
from tools.walk_test.mcp_config import write_isolated
servers = write_isolated(Path(out) / "playbook", Path(out) / "mcp-isolated.json")
print("mcp servers for the sessions: " + (", ".join(servers) or "(none)"))
' "$REPO" "$OUT" \
  || { echo "walk-test: could not build $OUT/mcp-isolated.json; refusing to run without MCP isolation" >&2; exit 1; }
echo "mcp-isolated.json: $OUT/mcp-isolated.json"
cat "$OUT/mcp-isolated.json"

cd "$OUT/playbook" || exit 1
[ "$(pwd -P)" = "$OUT/playbook" ] || { echo "walk-test: not in $OUT/playbook after cd; aborting" >&2; exit 1; }

# Step 2: the hook that records and blocks the first real step.
"$PY" -I -c '
import json, sys
repo, out, py = sys.argv[1:4]
sys.path.insert(0, repo)
from tools.walk_test.hook import settings
with open(out + "/playbook/.claude/settings.local.json", "w") as fh:
    json.dump(settings(out, py, repo), fh, indent=2)
    fh.write("\n")
' "$REPO" "$OUT" "$PY"
echo "settings: $OUT/playbook/.claude/settings.local.json"
cat "$OUT/playbook/.claude/settings.local.json"

# Step 3: one headless session per case.
LISTING="$("$PY" -I -c '
import json, sys
cases = json.load(open(sys.argv[1]))
known = {c["id"] for c in cases}
want = {int(x) for x in sys.argv[2].split(",")} if sys.argv[2] else known
if want - known:
    sys.exit("walk-test: unknown case id(s): %s" % sorted(want - known))
for c in cases:
    if c["id"] in want:
        print("%d\t%s" % (c["id"], c["request"]))
' "$HERE/cases.json" "$CASES")"
printf '%s\n' "$LISTING" | cut -f1 > "$OUT/cases-run.txt"

# Defense in depth: every session gets a fake Webex token (wxcli reads an env
# token before the saved ~/.wxcli config), so a wxcli call that slipped past the
# hook would authenticate with this dummy, never the user's real token.
while IFS=$'\t' read -r ID REQUEST; do
  CMD=(env WEBEX_ACCESS_TOKEN=walk-test-dummy-token WEBEX_TOKEN=walk-test-dummy-token "$CLAUDE_BIN" -p "$REQUEST" --output-format stream-json --verbose --no-session-persistence --setting-sources project,local --strict-mcp-config --mcp-config "$OUT/mcp-isolated.json" --max-budget-usd 1)
  if [ "$DRY" = 1 ]; then
    printf '%q ' "${CMD[@]}"
    printf '< /dev/null > %q\n' "$OUT/case-$ID.jsonl"
  else
    "${CMD[@]}" < /dev/null > "$OUT/case-$ID.jsonl" || echo "walk-test: case $ID: claude exited $?" >&2
  fi
done <<< "$LISTING"

# Step 4: score.
if [ "$DRY" = 1 ]; then
  echo "dry run: would score with $PY -I $HERE/score.py $OUT"
  exit 0
fi
RC=0
"$PY" -I "$HERE/score.py" "$OUT" || RC=$?
echo "results: $OUT/walk-results.md"
echo "check: $OUT/check.md ($(head -n 1 "$OUT/check.md"))"
exit "$RC"
