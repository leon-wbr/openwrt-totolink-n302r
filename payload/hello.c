// SPDX-License-Identifier: GPL-2.0-only
/* T1 ABI probe for the stock 2.6.30.9 kernel: static musl, Lexra RLX4181, big-endian MIPS-I.
 * Each line is one check; the last line is HELLO_OK only if all of them passed. */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

static int fails;
static void check(const char *what, int ok) { printf("%s %s\n", ok ? "ok  " : "FAIL", what); fails += !ok; }

struct __attribute__((packed)) wire { uint8_t pad; uint32_t word; };

int main(void)
{
	struct utsname u;
	check("uname", uname(&u) == 0);
	printf("     %s %s %s\n", u.sysname, u.release, u.machine);

	union { uint32_t w; uint8_t b[4]; } e = { .w = 0x01020304 };
	check("big-endian", e.b[0] == 1);

	errno = 0;
	check("errno via TLS", open("/nonexistent", O_RDONLY) < 0 && errno == ENOENT);

	char buf[128] = {0};
	int fd = open("/proc/version", O_RDONLY);
	check("open/read /proc/version", fd >= 0 && read(fd, buf, sizeof buf - 1) > 0);
	if (fd >= 0) close(fd);

	struct timespec t0, t1, nap = { 0, 20 * 1000 * 1000 };
	check("clock_gettime + nanosleep", clock_gettime(CLOCK_MONOTONIC, &t0) == 0 && nanosleep(&nap, 0) == 0
	      && clock_gettime(CLOCK_MONOTONIC, &t1) == 0 && (t1.tv_sec > t0.tv_sec || t1.tv_nsec > t0.tv_nsec));

	uint8_t raw[8] = { 0, 0xde, 0xad, 0xbe, 0xef, 0, 0, 0 };
	volatile struct wire *p = (struct wire *)raw;
	check("packed (unaligned) load", p->word == 0xdeadbeef);
	uint32_t v;
	memcpy(&v, raw + 1, 4);
	check("memcpy unaligned", v == 0xdeadbeef);

	char *m = malloc(64 * 1024);
	check("malloc 64 KiB", m != NULL);
	free(m);

	printf("pid %d, %s\n", getpid(), fails ? "HELLO_FAIL" : "HELLO_OK");
	return fails != 0;
}
