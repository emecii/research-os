#!/bin/bash
# Production packaging is the default. A preview must be requested explicitly.
set -euo pipefail
cd "$(dirname "$0")/.."
kind=${1:-notarized}
case "$kind" in
  notarized)
    : "${DEVELOPER_ID:?Set DEVELOPER_ID to the full Developer ID Application identity}"
    [[ "$DEVELOPER_ID" == "Developer ID Application: "* ]] || exit 2
    security find-identity -v -p codesigning | grep -Fq "\"$DEVELOPER_ID\"" || { echo "Signing identity unavailable" >&2; exit 1; }
    ;;
  preview) ;;
  *) exit 2 ;;
esac
desktop/build.sh --distribution
app="$PWD/.runs/Research OS.app"
exe="$app/Contents/MacOS/ResearchOS"
lipo "$exe" -verify_arch arm64 x86_64
stage=$(mktemp -d "$PWD/.runs/package.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
if [[ "$kind" == notarized ]]; then
  codesign --force --sign "$DEVELOPER_ID" --timestamp --options runtime "$app"
  codesign --verify --deep --strict "$app"
  ditto -c -k --keepParent "$app" "$stage/submit.zip"
  xcrun notarytool submit "$stage/submit.zip" --keychain-profile "${NOTARY_PROFILE:-ResearchOS}" --wait --output-format json > "$stage/result.json"
  [[ "$(plutil -extract status raw "$stage/result.json")" == Accepted ]] || { cat "$stage/result.json" >&2; exit 1; }
  xcrun stapler staple "$app"
fi
zip="Research-OS-$kind.zip"
ditto -c -k --keepParent "$app" "$stage/$zip"
ditto -x -k "$stage/$zip" "$stage/extracted"
check="$stage/extracted/Research OS.app"
codesign --verify --deep --strict "$check"
if [[ "$kind" == notarized ]]; then
  xcrun stapler validate "$check"
  spctl --assess --type execute --verbose=2 "$check"
fi
mv "$stage/$zip" ".runs/$zip"
shasum -a 256 ".runs/$zip"
