#!/usr/bin/env bash
# GitHub Actions: bash .github/scripts/csound-linux.sh
# Local shell: vars=$(bash .github/scripts/csound-linux.sh /tmp/ggsynth-csound) && eval "$vars"
# The destination must be new and outside the checkout and any Patch.
set -euo pipefail

if [[ $(uname -sm) != "Linux x86_64" || $# -gt 1 ]]; then
    echo "Usage on Linux x86_64: bash $0 [new-install-directory]" >&2
    exit 2
fi

asset=csound-linux-minimal-x86_64-7.0.0
url="https://github.com/csound/csound/releases/download/7.0.0/$asset.zip"
sha=f74e897cbd1f266d85aaa0dc9d331dfb8fe4b976d8724b44aefe7eb5f4f6a43f
target=${1:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/$asset}
target=$(realpath -ms -- "$target")
if [[ -e "$target" || -L "$target" ]]; then
    echo "Destination already exists: $target" >&2
    exit 2
fi
# OPCODE7DIR64 is colon-separated. GITHUB_ENV uses one line per variable.
if [[ "$target" == *[:$'\r\n']* ]]; then
    echo "The destination cannot contain colons or line breaks" >&2
    exit 2
fi

parent=$(dirname -- "$target")
mkdir -p -- "$parent"
stage=$(mktemp -d -- "$parent/.csound.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
curl -fsSL --retry 3 --proto '=https' -o "$stage/runtime.zip" "$url"
printf '%s  %s\n' "$sha" "$stage/runtime.zip" | sha256sum --check >&2
python3 -m zipfile -e "$stage/runtime.zip" "$stage"
test -f "$stage/$asset/libcsound64.so.7.0"
test -d "$stage/$asset/plugins"
mv -Tn -- "$stage/$asset" "$target"
test ! -d "$stage/$asset"

lib="$target/libcsound64.so.7.0"
plugins="$target/plugins"
if [[ -n ${GITHUB_ENV:-} ]]; then
    printf 'GGSYNTH_CSOUND_LIB=%s\nOPCODE7DIR64=%s\n' "$lib" "$plugins" >> "$GITHUB_ENV"
else
    printf 'export GGSYNTH_CSOUND_LIB=%q\nexport OPCODE7DIR64=%q\n' "$lib" "$plugins"
fi
