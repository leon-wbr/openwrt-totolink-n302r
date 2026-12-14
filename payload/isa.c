// SPDX-License-Identifier: GPL-2.0-only
/* T1b ISA probe for the stock RLX4181: which instructions outside MIPS-I does the CPU or kernel accept?
 * Each test runs in a forked child; the parent prints "isa NAME ok" or "isa NAME signal N".
 * Only raw syscalls (no errno, no TLS, no stdio), so musl's rdhwr-based thread pointer can't kill the probe itself.
 * T1 hop 20261211-003011: hello died with SIGILL right after 'ok big-endian' (the errno/TLS test). */
#define SYS_exit 4001
#define SYS_fork 4002
#define SYS_write 4004
#define SYS_wait4 4114

static long sc3(long n, long a, long b, long c)
{
	register long v0 __asm__("$2") = n, a0 __asm__("$4") = a, a1 __asm__("$5") = b, a2 __asm__("$6") = c, a3 __asm__("$7");
	__asm__ volatile("syscall" : "+r"(v0), "=r"(a3) : "r"(a0), "r"(a1), "r"(a2)
			 : "$1", "$3", "$8", "$9", "$10", "$11", "$12", "$13", "$14", "$15", "$24", "$25", "hi", "lo", "memory");
	return a3 ? -v0 : v0;
}

static long sc4(long n, long a, long b, long c, long d)
{
	register long v0 __asm__("$2") = n, a0 __asm__("$4") = a, a1 __asm__("$5") = b, a2 __asm__("$6") = c, a3 __asm__("$7") = d;
	__asm__ volatile("syscall" : "+r"(v0), "+r"(a3) : "r"(a0), "r"(a1), "r"(a2)
			 : "$1", "$3", "$8", "$9", "$10", "$11", "$12", "$13", "$14", "$15", "$24", "$25", "hi", "lo", "memory");
	return a3 ? -v0 : v0;
}

static void out(const char *s)
{
	int n = 0;
	while (s[n]) n++;
	sc3(SYS_write, 1, (long)s, n);
}

static volatile unsigned word = 0x01020304;
static volatile unsigned char bytes[8] = { 0, 0xde, 0xad, 0xbe, 0xef };

static void t_rdhwr(void) { unsigned r; __asm__ volatile(".set push; .set mips32r2; rdhwr %0, $29; .set pop" : "=r"(r)); }
static void t_llsc(void) { unsigned t; __asm__ volatile(".set push; .set mips2; ll %0, 0(%1); sc %0, 0(%1); .set pop" : "=&r"(t) : "r"(&word) : "memory"); }
static void t_movn(void) { unsigned d = 1, s = 2, c = 1; __asm__ volatile(".set push; .set mips4; movn %0, %1, %2; .set pop" : "+r"(d) : "r"(s), "r"(c)); }
static void t_movz(void) { unsigned d = 1, s = 2, c = 0; __asm__ volatile(".set push; .set mips4; movz %0, %1, %2; .set pop" : "+r"(d) : "r"(s), "r"(c)); }
static void t_tge(void) { __asm__ volatile(".set push; .set mips2; tge %0, %1; .set pop" :: "r"(0), "r"(1)); }   /* 0 >= 1: no trap */
static void t_teq(void) { __asm__ volatile(".set push; .set mips2; teq %0, %1; .set pop" :: "r"(0), "r"(1)); }   /* 0 == 1: no trap */
static void t_sync(void) { __asm__ volatile(".set push; .set mips2; sync; .set pop" ::: "memory"); }
static void t_mul(void) { unsigned d; __asm__ volatile(".set push; .set mips32; mul %0, %1, %2; .set pop" : "=r"(d) : "r"(3), "r"(5)); }
static void t_lwl(void) { unsigned d; __asm__ volatile(".set push; .set mips1; lwl %0, 1(%1); lwr %0, 4(%1); .set pop" : "=&r"(d) : "r"(bytes)); }

static const struct { const char *name; void (*fn)(void); } tests[] = {
	{ "rdhwr", t_rdhwr }, { "ll/sc", t_llsc }, { "movn", t_movn }, { "movz", t_movz }, { "tge", t_tge },
	{ "teq", t_teq }, { "sync", t_sync }, { "mul", t_mul }, { "lwl/lwr", t_lwl },
};

int main(void)
{
	for (unsigned i = 0; i < sizeof tests / sizeof *tests; i++) {
		long pid = sc3(SYS_fork, 0, 0, 0);
		if (pid == 0) {
			tests[i].fn();
			sc3(SYS_exit, 0, 0, 0);
		}
		int st = 0;
		sc4(SYS_wait4, pid, (long)&st, 0, 0);
		char line[64] = "isa ", *p = line + 4;
		for (const char *n = tests[i].name; *n; ) *p++ = *n++;
		if ((st & 0x7f) == 0) {
			*p++ = ' '; *p++ = 'o'; *p++ = 'k';
		} else {
			const char *s = " signal ";
			while (*s) *p++ = *s++;
			int sig = st & 0x7f;
			if (sig >= 10) *p++ = '0' + sig / 10;
			*p++ = '0' + sig % 10;
		}
		*p++ = '\n'; *p = 0;
		out(line);
	}
	out("isa done\n");
	sc3(SYS_exit, 0, 0, 0);  /* not return: musl's exit path locks stdio, which can reach the thread pointer */
	return 0;
}
