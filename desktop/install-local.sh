#!/bin/bash
# Install only a local build signed with this Mac's previously pinned certificate.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
cert=$(cat "$HOME/.config/research-os/local-signing.sha1")
[[ $cert =~ ^[0-9A-F]{40}$ ]] || exit 1
req="identifier \"org.research-os.pilot.desktop\" and certificate leaf = H\"$cert\""
if [[ ${1:-} != --built ]]; then desktop/build.sh --local; fi
root="$HOME/Applications"
mkdir -p "$root"
dest="$root/Research OS.app"
stage=$(mktemp -d "$root/.studio-upgrade.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
ditto ".runs/Research OS.app" "$stage/Research OS.app"
codesign --verify --deep --strict -R "=$req" "$stage/Research OS.app"
if pgrep -x -u "$(id -u)" ResearchOS >/dev/null; then
  echo "Quit Research OS normally before installing." >&2
  exit 1
fi
if [[ -e "$dest" ]]; then
  backup=$(mktemp -d "$HOME/Library/Application Support/Research OS rollback.XXXXXXXX")
  mv "$dest" "$backup/Previous.app"
  echo "Previous app saved in $backup"
fi
if ! mv "$stage/Research OS.app" "$dest"; then
  if [[ -n ${backup:-} ]]; then mv "$backup/Previous.app" "$dest"; fi
  exit 1
fi
echo "Installed $dest"
