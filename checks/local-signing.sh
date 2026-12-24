#!/bin/bash
# Test helper admission without ever requesting a real Keychain item.
set -euo pipefail
cd "$(dirname "$0")/.."
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
app="$d/Research OS.app"
mkdir -p "$app/Contents/MacOS"
cp desktop/Info.plist "$app/Contents/"
desktop/local-helper.sh "$app" "$d/Pin.swift"
cat > "$d/main.swift" <<'SWIFT'
import Security
let status = StudioKeychain.perform("invalid-probe").0
// An authorized peer gets errSecParam. Other clients cannot call the service.
if CommandLine.arguments.contains("--trusted") {
  guard status == errSecParam else { print("Trusted helper failed",status); exit(1) }
} else {
  guard status == errSecNotAvailable else { print("Untrusted helper was not rejected",status); exit(1) }
}
SWIFT
exe="$app/Contents/MacOS/ResearchOS"
swiftc -swift-version 5 desktop/KeychainChannel.swift "$d/Pin.swift" "$d/main.swift" -o "$exe"
codesign --force --sign - --options runtime "$app"
"$exe"
desktop/local-sign.sh "$app"
"$exe" --trusted
echo "Untrusted app rejected. Pinned app connected. Unknown operation rejected."
