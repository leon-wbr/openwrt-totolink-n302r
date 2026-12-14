# Cutting a release

A release is the kiln image (`KILN=1`, docs/openwrt.md "M5 + kiln") of a tagged commit on main. It's built by `.github/workflows/release.yml` and lands on a **draft** GitHub release named after the tag, like `25.12.0-n302r.1`: the OpenWrt base version, then `-n302r.N`, counting up from 1 for each release on the same base. Images ship defaults only: no Wi-Fi key, no password, no ssh key, no host key, no seed. The workflow builds with `RELEASE=1` and fails if any of these is in the rootfs. Publishing, and making the repository public, is the maintainer's call.

The workflow runs only on a tag (`v*` or `*-n302r.*`) or by hand (`gh workflow run release.yml -f tag=TAG`). It never runs on pushes or PRs. A cold run takes about 2.5 hours of runner time. With the host tools, toolchain and downloads cached, it takes about 1.5 hours.

## Once: the kiln deploy key

kiln's repository (the URL in `openwrt/kiln/pins`) isn't public yet, so the workflow checks it out with a read-only deploy key, kept in the secret `KILN_DEPLOY_KEY`. Only the maintainer can set it up, so only the maintainer can cut a release. Once kiln is public, the key and the secret go.

```sh
KILN_REPO=$(awk '$1 == "kiln" { sub("https://github.com/", "", $2); print $2 }' openwrt/kiln/pins)
ssh-keygen -t ed25519 -N '' -C openwrt-totolink-n302r-release -f /tmp/kiln_deploy
gh repo deploy-key add /tmp/kiln_deploy.pub -R "$KILN_REPO" --title openwrt-totolink-n302r-release
gh secret set KILN_DEPLOY_KEY -R leon-wbr/openwrt-totolink-n302r < /tmp/kiln_deploy
rm /tmp/kiln_deploy /tmp/kiln_deploy.pub
```

## Before the tag

- [ ] The image's branch is merged to main, and `openwrt/kiln/feed.sh` is there (the workflow stops without it).
- [ ] Pins agree with docs/openwrt.md: `OWRT`/`OWRT_MAIN` in `openwrt/build.sh`, `toolchain/jnilo1.pin`, and `openwrt/kiln/pins` (kiln, packages-25.12, luci-25.12).
- [ ] A local build of that commit passes its gates through `reeve heavy --express 0`: the ISA gate and `OPENWRT_OK`, the full T-emu-7 (sharded, at most 3 QEMUs) and T-emu-9u. CI doesn't run the emulator.
- [ ] The same image has run on the unit for a few days.
- [ ] A stranger can log in. The release image has no ssh key and no password, so the first login needs a path of its own, and a parachute deadline that doesn't trip on a new owner (docs/upstream.md, section 5). **This blocks the first public release.**
- [ ] Secret scans are clean: `gitleaks git --redact --log-opts=--all .` (the known false positives are code identifiers in `drivers/rtl8192cd/` and `wifi-import.c`), and the exact-value checks below.
- [ ] Nothing that must never ship is tracked: `git ls-files | grep -E '(^|/)backup/|\.(bin|web|dat|img|pcap)$'` lists only the Wi-Fi firmware in `drivers/rtl8192cd/WlanHAL/Data/8192E/`.
- [ ] docs/openwrt.md names the release's image, its sizes and its install path.

## Tag and build

```sh
git tag -a 25.12.0-n302r.1 -m 25.12.0-n302r.1 && git push origin 25.12.0-n302r.1
gh run watch "$(gh run list -w release.yml -L 1 --json databaseId --jq '.[0].databaseId')"
```

## Check the draft

`REPO` is the path of the repository's checkout.

```sh
mkdir -p /tmp/release-TAG && cd /tmp/release-TAG   # outside the checkout
gh release download TAG -R leon-wbr/openwrt-totolink-n302r
shasum -a 256 -c sha256sums
python3 -I "$REPO/tools/webimg.py" openwrt-*-cs6c.bin
```

- [ ] The notes show the ISA gate line, the free bytes before the flash log, the sha256 and `sources.txt`'s pins.
- [ ] The CI image passes T-emu-7 and T-emu-9u locally (`EMU_T7_IMAGE` / `EMU_T9_IMAGE` set to the downloaded file).
- [ ] The exact-value checks below pass on the downloaded image.
- [ ] GPL: the release points to the source of everything in it. The tag holds our part, and `sources.txt` names each upstream commit. If the repository stays private, attach a source archive (`git archive --prefix=openwrt-totolink-n302r-TAG/ -o src.tar.gz TAG`) before publishing. While kiln's repository is private, `sources.txt`'s kiln commit can't be fetched by others: attach kiln's source at that commit too (`git -C KILN archive --prefix=kiln-SHA/ -o kiln-src.tar.gz SHA`).

Publishing is `gh release edit TAG --draft=false`, and only the maintainer runs it.

## When release-freshness fails

README promises a new image within 14 days of each OpenWrt 25.12 point release. `.github/workflows/release-freshness.yml` checks that every Monday while the repository is private, daily once it is public, and on demand with `gh workflow run release-freshness.yml`. It runs `tools/release_freshness.py`, which reads the 25.12 pin in `openwrt/build.sh` (`OWRT`) and fails once a point release the pin lacks is 14 days old. GitHub mails the owner when a scheduled run fails. Locally: `python3 -I tools/release_freshness.py`. It prints, for example, `LATE: v25.12.7 released on DATE, 15 days ago; we pin 5c385de1c688 (v25.12.6)`.

1. Read the point release's notes on openwrt.org, and the security advisories they link.
2. Move `OWRT` to the point release's tag commit (`git ls-remote https://github.com/openwrt/openwrt 'refs/tags/v25.12.N^{}'`), and bump `openwrt/kiln/pins` (packages-25.12, luci-25.12) to commits from the same day. Update the pins in docs/openwrt.md. `OWRT_MAIN` (the 6.18 kernel parts) moves only for a kernel fix.
3. Build and gate it as in [Before the tag](#before-the-tag), then tag `25.12.N-n302r.1` and follow the rest of this file.

The next run goes green once main pins the new release. Each tag of ours is listed with the point release it contains. A tag whose name says another one is flagged.

### Reading the metrics

Each run also prints a table, and puts it in the run's summary on GitHub. `--json` prints the same numbers as JSON instead. They come from history alone, with no state file: the upstream tag dates, the `git log` of `openwrt/build.sh` on the checked-out branch, and our release tags.

- One row per point release. **pinned** is the day a commit on the branch first pinned an `OWRT` that contains it, and **shipped** is the date of our first release tag that contains it. A later point release covers the earlier ones, so one bump can adopt several.
- **days** is the delay from the point release until then. **late** is the number of days the check was red over that release: days beyond the 14-day promise, today included while the release is still missing. Days before the first pin in `openwrt/build.sh` don't count, because this repository didn't exist yet.
- The totals line, once for pinned and once for shipped, gives the point releases, how many were on time, late or still inside their 14 days (pending), the **days failed** (calendar days the check was red, overlapping releases counted once), the longest and median delays, and how late we are now.

Shipped is the promise itself. Pinned is the earlier signal and works before any tag exists.

## Exact-value checks (the maintainer runs these)

They read the Wi-Fi key and the web password from the Keychain into a shell variable and print only found or not found. Run from the main checkout, after `gh release download` for the image part:

```sh
cd "$REPO"   # the main checkout
for s in tt-n302r-wifi tt-n302r-web; do
  v=$(security find-generic-password -s "$s" -w) || { echo "$s: no Keychain item"; continue; }
  git log --all -p --text | grep -qF -- "$v" && echo "$s: FOUND in history" || echo "$s: not in history"
  git grep -qF --text -- "$v" $(git rev-list --all) && echo "$s: FOUND in a tree" || echo "$s: not in any tree"
done; unset v
```

The image's squashfs starts at the first `hsqs` on a 4 KiB step:

```sh
I=/tmp/release-TAG/openwrt-rtl8196e-generic-totolink_n302r-plus-squashfs-cs6c.bin
python3 -I -c 'import sys; d = open(sys.argv[1], "rb").read(); o = next(o for o in range(0, len(d), 4096) if d[o:o+4] == b"hsqs"); open(sys.argv[2], "wb").write(d[o:])' "$I" /tmp/n302r-rootfs.sqfs
rm -rf /tmp/n302r-root && unsquashfs -q -d /tmp/n302r-root /tmp/n302r-rootfs.sqfs 2>/dev/null  # dev/console needs root: skipped
for s in tt-n302r-wifi tt-n302r-web; do
  v=$(security find-generic-password -s "$s" -w) || continue
  grep -rqF -- "$v" /tmp/n302r-root "$I" && echo "$s: FOUND in the image" || echo "$s: not in the image"
done; unset v; rm -rf /tmp/n302r-root /tmp/n302r-rootfs.sqfs
```
