#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Only the dependency needs a Git checkout. The firmware can be a source archive.
# jnilo1.pin: URL COMMIT LABEL; the commit is what counts, the label (a tag or main-<short>) is for people.
set -euo pipefail
read -r url commit label < "$(dirname "$0")/jnilo1.pin"
src=$1/src/rtl8196e-linux
[ -d "$src/.git" ] || git init -q "$src"
if [ "$(git -C "$src" rev-parse -q --verify HEAD || true)" != "$commit" ]; then
  git -C "$src" fetch -q --depth 1 "$url" "$commit"
  git -C "$src" checkout -q --detach FETCH_HEAD
fi
[ "$(git -C "$src" rev-parse HEAD)" = "$commit" ] || { echo "$label does not match $commit" >&2; exit 1; }
