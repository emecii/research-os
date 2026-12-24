#!/bin/bash
# Reuse the same signed helper bytes across upgrades. No daemon or shared socket.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
cache="$HOME/Library/Application Support/Research OS/LocalSigning"
mkdir -p "$cache"
name=org.research-os.pilot.desktop.Keychain
cert=$(cat "$HOME/.config/research-os/local-signing.sha1")
[[ $cert =~ ^[0-9A-F]{40}$ ]] || exit 1
req="identifier \"$name\" and certificate leaf = H\"$cert\""
tmp=$(mktemp -d "$cache/build.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
printf 'let localSigningCertificate = "%s"\n' "$cert" > "$tmp/Pin.swift"
src=$(shasum -a 256 desktop/{KeychainChannel,KeychainService}.swift desktop/local-helper.sh | shasum -a 256 | cut -d' ' -f1)
dest="$cache/$cert-$src.helper"
if [[ ! -e "$dest" ]]; then
  bundle="$tmp/ResearchOSKeychain"
  for arch in arm64 x86_64; do
    swiftc -swift-version 5 -target "$arch-apple-macosx13.0" -DKEYCHAIN_SERVICE -O \
      desktop/{KeychainChannel,KeychainService}.swift "$tmp/Pin.swift" -o "$tmp/$arch"
  done
  lipo -create "$tmp/arm64" "$tmp/x86_64" -output "$bundle"
  codesign --force --identifier "$name" --sign "$cert" --keychain "$HOME/Library/Keychains/login.keychain-db" \
    --timestamp=none --options runtime --requirements "=designated => $req" "$bundle"
  mv "$bundle" "$dest"
fi
codesign --verify --strict -R "=$req" "$dest"
mkdir -p "$1/Contents/Helpers"
ditto "$dest" "$1/Contents/Helpers/ResearchOSKeychain"
cp "$tmp/Pin.swift" "$2"
