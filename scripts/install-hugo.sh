#!/usr/bin/env bash
# Installs the Hugo version pinned in .hugo-version (extended, linux-amd64) into DEST and verifies the download
# against the release's published checksums. Used by scripts/cloudflare-build.sh.
#
#   scripts/install-hugo.sh DEST
set -euo pipefail

dest="${1:?usage: install-hugo.sh DEST}"
version="$(tr -d '[:space:]' < "$(dirname "$0")/../.hugo-version")"
file="hugo_extended_${version}_linux-amd64.tar.gz"
url="https://github.com/gohugoio/hugo/releases/download/v${version}"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL -o "$tmp/$file" "$url/$file"
curl -fsSL -o "$tmp/checksums.txt" "$url/hugo_${version}_checksums.txt"
(cd "$tmp" && grep " $file\$" checksums.txt | sha256sum -c -)

mkdir -p "$dest"
tar -C "$dest" -xzf "$tmp/$file" hugo
"$dest/hugo" version
