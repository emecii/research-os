#!/bin/bash
# Exercise the production consent and encrypted vault helpers in a throwaway bundle.
# No provider binaries, account state, real notebook, network, or Keychain required.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .runs
temp=$(mktemp -d "$PWD/.runs/consent.XXXXXXXX")
trap 'rm -rf "$temp"' EXIT
app="$temp/Consent.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources/offline"
printf '<!doctype html><title>Consent fixture</title>' > "$app/Resources/offline/index.html"
cp desktop/Info.plist "$app/"
mkdir -p "$app/Resources/runner"
cat > "$app/Resources/runner/native_turn.py" <<'PYTHON'
import json, sys
request = json.load(sys.stdin)
assert request["provider"] == "codex" and request["prompt"] == "Synthetic follow-up"
assert request["executable"] == "/usr/bin/false"
print(json.dumps({"sessionId": request["sessionId"], "text": "Synthetic answer"}))
PYTHON
# Keep the production types but replace application startup with the fixture.
sed -e '/^signal(SIGPIPE, SIG_IGN)/,$d' -e 's/    dirs.map { /    if tool == "codex" { return ["\/usr\/bin\/false"] }; return dirs.map { /' desktop/main.swift > "$temp/main.swift"
cat >> "$temp/main.swift" <<'SWIFT'
_ = NSApplication.shared
DispatchQueue.global().asyncAfter(deadline:.now()+20) { exit(46) }
Task { @MainActor in
  do { try await Studio.checkChatConsent(); exit(0) }
  catch { print("Chat consent test failed:",error); exit(1) }
}
RunLoop.main.run()
SWIFT
cat desktop/Studio.swift checks/consent_live.swift > "$temp/Studio.swift"
swiftc -swift-version 5 "$temp/main.swift" "$temp/Studio.swift" \
  desktop/{Recent,RecentCheck,StudioSync,StudioCheck,Vault,LocalTurn,ApprovedPlan,Council}.swift \
  -o "$app/MacOS/ResearchOS"
"$app/MacOS/ResearchOS" "$temp" | tee "$temp/result"
grep -q "Chat consent passed" "$temp/result"
