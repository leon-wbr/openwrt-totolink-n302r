rpc_exec_process_cb() closes the exec pipes' read ends while they are still registered with uloop. When a child of a concurrent exec call holds a copy of the read end, close() leaves the epoll registration in place, the context is freed in rpc_exec_reply(), and the next write from a process the plugin left behind makes uloop_fetch_events() write into freed memory. The fix deletes the descriptors from uloop before closing them.

### Reproduction

An exec plugin with two methods: `fork` (prints via awk, so it forks) and `bg` (starts `(sleep 1; echo late) &` and returns, like an init script starting a daemon). Eight clients call them in a loop.

```sh
mkdir -p /usr/libexec/rpcd
cat > /usr/libexec/rpcd/crash <<'EOF'
#!/bin/sh
case $1 in
list) echo '{"fork":{},"bg":{}}' ;;
call)
	case $2 in
	fork) awk 'BEGIN { printf "{\"n\":%d}\n", 42 }' ;;
	bg) (sleep 1; echo late) & echo '{}' ;;
	esac
	;;
esac
EOF
chmod 755 /usr/libexec/rpcd/crash
/etc/init.d/rpcd restart; sleep 1; pidof rpcd
for i in 1 2 3 4; do
	(while :; do ubus call crash bg >/dev/null 2>&1; done) &
	(while :; do ubus call crash fork >/dev/null 2>&1; done) &
done
sleep 60; pidof rpcd    # a new pid: procd has restarted a crashed rpcd
```

Results:

- **OpenWrt 25.12.6 armsr-armv8 in QEMU** (the generic EFI image from downloads.openwrt.org, `-M virt`, 2 CPUs, stock rpcd 2026.10.04~d99f703e): rpcd dies with SIGSEGV in libubox within 2 s, 3 of 3 runs of 60 s, and the rpcd that procd restarts crashes again 30 s later. With `fork` calls only (no process left behind) it survives 60 s.
- **The same VM with this patch** (rpcd built with the 25.12.6 SDK, the patch in `patches/`): rpcd alive after 60 s, 3 of 3 runs.
- **rpcd master (469d785) with AddressSanitizer**, against libubox/ubus/uci master, Debian bookworm: heap-use-after-free in `uloop_fetch_events()` (backtrace in the commit message), 3 of 3 runs.
- **The same build with this patch:** rpcd alive after 60 s, 3 of 3 runs.

The AddressSanitizer build (a Dockerfile and a short driver script) is available if you want to reproduce it.

The patch, the commit message and this description were drafted with an LLM. I reviewed all three, and the test runs above are mine.
