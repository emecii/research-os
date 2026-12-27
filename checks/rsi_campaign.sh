#!/bin/bash
# Explicit smoke only. Uses the signed-in Codex account for two read-only turns.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ( "$1" == --live || "$1" == --simulate-boundary ) && -f "$2" ]] || exit 2
temp=$(mktemp -d "$PWD/.runs/campaign.XXXXXXXX")
trap 'rm -rf "$temp"' EXIT
app="$temp/Campaign.app"
mkdir -p "$app/Contents/MacOS"
cp -R ".runs/Research OS.app/Contents/Resources" "$app/Contents/"
cp desktop/Info.plist "$app/Contents/"
cp desktop/offline/* "$app/Contents/Resources/offline/"
cp desktop/native_turn.py "$app/Contents/Resources/runner/"
if [[ "$1" == --simulate-boundary ]]; then
  cat >"$app/Contents/Resources/runner/native_turn.py" <<'PY'
import json,sys,time
question=json.load(sys.stdin)["prompt"]
print("started",file=sys.stderr,flush=True)
time.sleep(.25)
if "Prerequisite ·" in question:
    answer="May we use held-out data? This would expand the development study.\nAutopilot: HUMAN"
else:
    answer="The repair difference is 0 percentage points, with 0/5 in both arms. Shall I continue?\nAutopilot: READY"
print(json.dumps(dict(text=answer,provider="codex")))
PY
fi
node checks/rsi_campaign.js "$2" "$1" > "$app/Contents/Resources/fixture.json"
sed '/func applicationDidFinishLaunching(_ notification: Notification) {/a\
    if CommandLine.arguments.contains("--check-campaign") { Studio.testCampaign(); return }
' desktop/main.swift > "$temp/main.swift"
cat desktop/Studio.swift checks/rsi_campaign.swift > "$temp/Studio.swift"
swiftc -swift-version 5 "$temp/main.swift" "$temp/Studio.swift" desktop/{Recent,RecentCheck,StudioSync,StudioCheck,Vault,LocalTurn,ApprovedPlan,Council}.swift -o "$app/Contents/MacOS/ResearchOS"
"$app/Contents/MacOS/ResearchOS" --check-campaign "$1"
