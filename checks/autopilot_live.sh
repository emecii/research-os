#!/bin/bash
# Explicit live smoke. One read-only Claude turn using a fixed synthetic example.
# --simulate-wake uses a deterministic process and synthetic sleep notifications.
set -euo pipefail
case "${1:-}" in ""|--simulate-wake) ;; *) echo "usage: $0 [--simulate-wake]" >&2; exit 2 ;; esac
cd "$(dirname "$0")/.."
temp=$(mktemp -d "$PWD/.runs/live.XXXXXXXX")
trap 'rm -rf "$temp"' EXIT
app="$temp/Recovery.app"
mkdir -p "$app/Contents/MacOS"
cp -R ".runs/Research OS.app/Contents/Resources" "$app/Contents/"
cp desktop/Info.plist "$app/Contents/"
if [[ "${1:-}" == --simulate-wake ]]; then
  cat > "$app/Contents/Resources/runner/native_turn.py" <<'PYTHON'
import json
import sys
import time
request = json.load(sys.stdin)
assert "Seasonal sMAPE was 10.0 percent" in request["prompt"]
time.sleep(1.5)
print(json.dumps({"text":"A 10% reduction.\nAutopilot: READY"}))
PYTHON
fi
cp desktop/offline/* "$app/Contents/Resources/offline/"
sed '/func applicationDidFinishLaunching(_ notification: Notification) {/a\
    if CommandLine.arguments.contains("--check-autopilot") { Studio.liveCheck(); return }
' desktop/main.swift > "$temp/main.swift"
cat desktop/Studio.swift checks/autopilot_live.swift > "$temp/Studio.swift"
swiftc -swift-version 5 "$temp/main.swift" "$temp/Studio.swift" desktop/{Recent,RecentCheck,StudioSync,StudioCheck,Vault,LocalTurn,ApprovedPlan,Council}.swift -o "$app/Contents/MacOS/ResearchOS"
"$app/Contents/MacOS/ResearchOS" --check-autopilot "$@" | tee "$temp/result"
grep -q "grant cleared" "$temp/result"
