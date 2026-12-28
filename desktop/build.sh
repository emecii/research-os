#!/bin/bash
# Prefer this Mac’s pinned signing identity for private builds.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .runs
out="$PWD/.runs/Research OS.app"
if [[ "${1:-}" == --recent-preview ]]; then out="$PWD/.runs/Research OS Recent.app"; fi
stage="$(mktemp -d "$PWD/.runs/desktop.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/Research OS.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/runner"
mkdir "$app/Contents/Resources/offline"
cp static/delegation.js desktop/continuation.js desktop/offline/{index.html,studio.css,studio.js,venues.js,venue-index.js,venues-license.txt,experiments.js,auto-lab.js,live-review.js,workflow.js,evidence.js,planner.js,decisions.js,memory.js,review.js,project.js,timeline.css,timeline.js,activity.js,briefs.js,steering.js,campaign.js,autopilot.js,roundtrip.js} static/{session-import.js,research-text.js,markdown-it.min.js,katex.min.js} "$app/Contents/Resources/offline/"
cp desktop/{local_turn,native_turn,workspace_turn,autonomous,experiment_turn,monty_run,compute_profiles,metal_run,research_memory}.py "$app/Contents/Resources/runner/"
mkdir "$app/Contents/Resources/recent"
cp desktop/continuation.js desktop/recent/{index.html,picker.css,picker.js} static/session-import.js "$app/Contents/Resources/recent/"
cp desktop/recent-bridge.js "$app/Contents/Resources/"
cp desktop/Info.plist "$app/Contents/"
python3 -I -B - "$app/Contents/Resources/runner" <<'PY'
import io, pathlib, shutil, sys, zipfile
sys.path.insert(0, str(pathlib.Path.cwd()))
import pairing
with zipfile.ZipFile(io.BytesIO(pairing.runner())) as archive:
    for name in archive.namelist():
        if name != "__main__.py" and name.endswith(".py") and pathlib.Path(name).name == name:
            archive.extract(name, sys.argv[1])
shutil.copyfile("desktop_runner.py", pathlib.Path(sys.argv[1])/"desktop_runner.py")
PY
python3 -I -B desktop/bundle_monty.py "$app/Contents/Helpers/monty" "$app/Contents/Resources/Monty-LICENSE"
mkdir "$stage/ResearchOS.iconset"
swift desktop/icon.swift "$stage/ResearchOS.iconset"
iconutil -c icns -o "$app/Contents/Resources/ResearchOS.icns" "$stage/ResearchOS.iconset"
flags=(-swift-version 5)
if [[ "${1:-}" != --distribution && ( -f "$HOME/.config/research-os/local-signing.sha1" || "${1:-}" == --local ) ]]; then
  desktop/local-helper.sh "$app" "$stage/Pin.swift"
  flags+=(-DLOCAL_SIGNING desktop/KeychainChannel.swift "$stage/Pin.swift")
fi
for arch in arm64 x86_64; do
  swiftc -swift-version 5 -target "$arch-apple-macosx13.0" -O desktop/MetalCompute.swift -o "$stage/metal-$arch"
  swiftc "${flags[@]}" -target "$arch-apple-macosx13.0" -O desktop/main.swift desktop/Recent.swift desktop/RecentCheck.swift desktop/{Studio,StudioSync,StudioCheck,Vault,LocalTurn,ApprovedPlan,Council}.swift -o "$stage/$arch"
done
lipo -create "$stage/metal-arm64" "$stage/metal-x86_64" -output "$app/Contents/Helpers/metal-compute"
codesign --force --sign - --options runtime "$app/Contents/Helpers/metal-compute"
lipo -create "$stage/arm64" "$stage/x86_64" -output "$app/Contents/MacOS/ResearchOS"
if [[ "${1:-}" == --distribution ]]; then
  # Never ship the local notebook identity to other Macs.
  codesign --force --sign - --options runtime "$app"
elif [[ -f "$HOME/.config/research-os/local-signing.sha1" || "${1:-}" == --local ]]; then
  desktop/local-sign.sh "$app"
else
  echo "No pinned identity. For repeatable local upgrades run desktop/local-sign.sh --setup." >&2
  codesign --force --sign - --options runtime "$app"
fi
codesign --verify --deep --strict "$app"
if [[ -e "$out" ]]; then mv "$out" "$stage/previous.app"; fi
mv "$app" "$out"
echo "$out"
