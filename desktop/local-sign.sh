#!/bin/bash
# One developer Mac only. Never export this identity or bundle it in releases.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
config="$HOME/.config/research-os"
pin="$config/local-signing.sha1"
keychain="$HOME/Library/Keychains/login.keychain-db"
name="Research OS Local Development"
identifier=org.research-os.pilot.desktop
if [[ ${1:-} == --setup ]]; then
  mkdir -p "$config"
  if [[ ! -f "$pin" ]]; then
    if security find-certificate -c "$name" "$keychain" >/dev/null 2>&1; then
      echo "Existing certificate found. Verify its fingerprint before restoring $pin." >&2
      exit 1
    fi
    dir=$(mktemp -d "${TMPDIR:-/tmp}/research-os-sign.XXXXXXXX")
    trap 'rm -rf "$dir"' EXIT
    # Keep the ephemeral private key in a pipe. Import the encrypted container
    # as non-exportable, allowing only Apple's codesign tool unattended access.
    pass=$(openssl rand -hex 32)
    openssl req -new -x509 -newkey rsa:3072 -nodes -days 3650 -subj "/CN=$name/" \
      -addext 'basicConstraints=critical,CA:FALSE' -addext 'keyUsage=critical,digitalSignature' \
      -addext 'extendedKeyUsage=critical,codeSigning' -keyout /dev/stdout -out /dev/stdout 2>"$dir/req.log" |
      openssl pkcs12 -export -in /dev/stdin -name "$name" \
        -out "$dir/import.p12" -passout fd:3 3<<<"$pass"
    openssl pkcs12 -in "$dir/import.p12" -passin fd:3 -nokeys -out "$dir/cert.pem" 3<<<"$pass"
    security import "$dir/import.p12" -k "$keychain" -f pkcs12 -x -P "$pass" -T /usr/bin/codesign
    unset pass
    openssl x509 -in "$dir/cert.pem" -noout -sha1 -fingerprint | cut -d= -f2 | tr -d : > "$pin"
  fi
fi
cert=$(cat "$pin")
[[ $cert =~ ^[0-9A-F]{40}$ ]] || { echo "Invalid local signing fingerprint" >&2; exit 1; }
security find-identity -p codesigning "$keychain" | grep -F "$cert" >/dev/null || {
  echo "Pinned signing identity unavailable. Restore the original login Keychain." >&2
  exit 1
}
[[ ${1:-} != --setup ]] || { echo "Local signing identity ready."; exit 0; }
app=${1:?Pass an app bundle or --setup}
[[ $(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist") == "$identifier" ]]
# Bind continuity to this exact signing certificate and bundle identifier.
req="identifier \"$identifier\" and certificate leaf = H\"$cert\""
codesign --force --sign "$cert" --keychain "$keychain" --timestamp=none --options runtime \
  --requirements "=designated => $req" "$app"
codesign --verify --deep --strict -R "=$req" "$app"
