#!/bin/bash
# Build an ad hoc signed pilot for this Mac, without downloading executable code.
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
cp static/delegation.js desktop/continuation.js desktop/offline/{index.html,studio.css,studio.js,roundtrip.js} static/{session-import.js,research-text.js,markdown-it.min.js,katex.min.js} "$app/Contents/Resources/offline/"
cp desktop/{local_turn,native_turn,research_memory}.py "$app/Contents/Resources/runner/"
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
mkdir "$stage/ResearchOS.iconset"
swift desktop/icon.swift "$stage/ResearchOS.iconset"
iconutil -c icns -o "$app/Contents/Resources/ResearchOS.icns" "$stage/ResearchOS.iconset"
for arch in arm64 x86_64; do
  swiftc -swift-version 5 -target "$arch-apple-macosx13.0" -O desktop/main.swift desktop/Recent.swift desktop/RecentCheck.swift desktop/{Studio,StudioSync,StudioCheck,Vault,LocalTurn}.swift -o "$stage/$arch"
done
lipo -create "$stage/arm64" "$stage/x86_64" -output "$app/Contents/MacOS/ResearchOS"
codesign --force --sign - --options runtime "$app"
codesign --verify --deep --strict "$app"
if [[ -e "$out" ]]; then mv "$out" "$stage/previous.app"; fi
mv "$app" "$out"
echo "$out"
