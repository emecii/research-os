#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
swiftc -swift-version 5 -DVAULT_TEST -target "$(uname -m)-apple-macosx13.0" \
  desktop/Vault.swift checks/VaultCheck.swift -o "$tmp/vault-check"
"$tmp/vault-check" "$@"
