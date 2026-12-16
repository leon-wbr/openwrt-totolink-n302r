#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Only the dependency needs a Git checkout. The firmware can be a source archive.
set -euo pipefail
read -r url commit tag < "$(dirname "$0")/jnilo1.pin"
src=$1/src/rtl8196e-linux
if [ ! -d "$src/.git" ]; then
  git clone --depth 1 --branch "$tag" "$url" "$src"
elif [ "$(git -C "$src" rev-parse HEAD)" != "$commit" ]; then
  git -C "$src" fetch --depth 1 "$url" "refs/tags/$tag"
  git -C "$src" checkout -q --detach FETCH_HEAD
fi
[ "$(git -C "$src" rev-parse HEAD)" = "$commit" ] || { echo "$tag does not match $commit" >&2; exit 1; }
