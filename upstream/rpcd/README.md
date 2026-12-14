# rpcd: exec crash fix

rpcd frees an exec call's context while its stdout/stderr pipes are still registered with epoll; a process the plugin left behind then writes, and uloop writes into the freed context. The fix deletes the descriptors from uloop before closing them.

- **Target:** [openwrt/rpcd](https://github.com/openwrt/rpcd), branch `master`. It takes GitHub PRs (#34, #38 and #43 were merged from there); the openwrt-devel list takes patches too.
- **Base:** `469d7852316ef692805396d8af744ec43604b842` ("session: enforce session ACLs for non-root ubus callers"); `git am --3way` applies the patch cleanly.
- **Title:** `exec: unregister exec pipe descriptors before closing them`
- **Patch:** [0001-exec-unregister-exec-pipe-descriptors-before-closing.patch](0001-exec-unregister-exec-pipe-descriptors-before-closing.patch). **PR text:** [pr-body.md](pr-body.md).
- **Status:** ready to send. After the merge, ask for the bump of `package/system/rpcd` in 25.12 and 24.10.

## Send

The generic steps are in [../README.md](../README.md#sending). From a clone of openwrt/rpcd:

```sh
git switch -c exec-uloop-delete 469d7852316ef692805396d8af744ec43604b842
git am --3way /path/to/upstream/rpcd/0001-exec-unregister-exec-pipe-descriptors-before-closing.patch
git commit --amend -s --reset-author --no-edit   # with your own user.email set
gh repo fork openwrt/rpcd --remote --remote-name fork
git push fork exec-uloop-delete
gh pr create --repo openwrt/rpcd --base master --head <you>:exec-uloop-delete \
  --title "exec: unregister exec pipe descriptors before closing them" \
  --body-file /path/to/upstream/rpcd/pr-body.md
```

Or by mail: `git format-patch -1` after the amend, then `git send-email --to openwrt-devel@lists.openwrt.org`.

## Tested

- **OpenWrt 25.12.6 r33311 armsr-armv8 in QEMU** (the generic ext4 EFI image from downloads.openwrt.org, `-M virt` with hvf, 2 CPUs, 512 MB; the PR's plugin and 8 clients, 60 s per run): stock rpcd 2026.10.04~d99f703e segfaults in libubox within 2 s in 3 of 3 runs, and the rpcd procd restarts crashes again 30 s later. Control with `fork` calls only: alive after 60 s.
- **The same VM with the patch** (rpcd built with the 25.12.6 SDK, the patch in `patches/`, installed into a fresh boot): alive after 60 s in 3 of 3 runs.
- **rpcd master with AddressSanitizer** (Debian bookworm, libubox/ubus/uci master, 60 s, 8 clients): heap-use-after-free in `uloop_fetch_events()` in 3 of 3 runs; with the patch alive after 60 s in 3 of 3.
- **Stock OpenWrt 25.12.6 rootfs in a container** (rpcd started by hand): segfault in 3 of 3 runs; `fork` calls only, alive after 90 s in 2 of 2.

A stock run in the VM, as `run.sh` logs it:

```
pid before: 26743
pid changed at 2s: ''
pid changed at 6s: '32381'
pid changed at 32s: ''
pid changed at 37s: '5438'
pid after 60s: 5438
rpcd[26743]: unhandled exception: DABT (lower EL), ESR 0x0000000092000007, level 3 translation fault in libubox.so.20260213[673c,ffff9afac000+10000]
rpcd[32381]: unhandled exception: DABT (lower EL), ESR 0x0000000092000007, level 3 translation fault in libubox.so.20260213[6864,ffff9c5de000+10000]
```

## Reproduce

**AddressSanitizer build** ([repro/](repro/)), from this folder:

```sh
docker build -t rpcd-repro -f repro/Dockerfile .
docker build -t rpcd-fixed -f repro/Dockerfile --build-arg PATCH=0001-exec-unregister-exec-pipe-descriptors-before-closing.patch .
docker run --rm rpcd-repro 60 8    # FAIL: rpcd died, with the ASan report
docker run --rm rpcd-fixed 60 8    # PASS: rpcd alive after 60s with 8 clients
```

**Stock rootfs in a container:** start a container from OpenWrt 25.12.6's armsr-armv8 rootfs with this folder at `/p` and run `sh /p/repro/stock.sh 60 8` (`stock.sh 90 8 fork` is the control).

**QEMU** ([qemu/](qemu/)), in a scratch directory `$D` outside the repository, with `openwrt-25.12.6-armsr-armv8-generic-ext4-combined-efi.img.gz` and `openwrt-sdk-25.12.6-armsr-armv8_gcc-14.3.0_musl.Linux-x86_64.tar.zst` from downloads.openwrt.org (check them against its `sha256sums`):

```sh
gunzip -c openwrt-25.12.6-armsr-armv8-generic-ext4-combined-efi.img.gz > $D/base.img
ssh-keygen -t ed25519 -N '' -f $D/key
qemu/vm.sh $D stock &                        # boot a fresh copy, serial on $D/stock.sock
python3 -I qemu/serial.py $D/stock.sock $D/key.pub
qemu/run.sh $D stock-run1 full               # qemu/repro.sh in the VM; "fork" is the control
# patched: build rpcd with the patch in the SDK, then boot a fresh copy and install it
docker run --rm --platform linux/amd64 -v $D:/dl:ro -v "$PWD":/src:ro -v $D/out:/out debian:bookworm bash /src/qemu/sdk-build.sh
scp -O -i $D/key -P 2222 $D/out/rpcd-2026*.apk root@127.0.0.1:/tmp/
ssh -i $D/key -p 2222 root@127.0.0.1 'apk add --allow-untrusted /tmp/rpcd-2026*.apk'
qemu/run.sh $D patched-run1 full
```

`repro.sh` turns on `/proc/sys/debug/exception-trace`, since arm64 OpenWrt doesn't log user segfaults by default, and samples `pidof rpcd` every second. In patched runs the extra pids are rpcd's short-lived forks for exec calls; the daemon's pid stays the same.
