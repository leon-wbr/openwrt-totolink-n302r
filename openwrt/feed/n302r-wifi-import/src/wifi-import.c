// SPDX-License-Identifier: GPL-2.0-only
/* wifi-import BOOT OUT: the stock firmware's Wi-Fi settings (wlan0: SSID, WPA/WPA2-PSK, ciphers, key, channel) into
 * OpenWrt's /etc/config/wireless, for M4's rtl8192cd `wifi` (docs/openwrt.md "Wi-Fi after the flash").
 *
 * BOOT is the boot partition (mtd0, read-only): stock keeps its current settings at 0xc000 as "COMPCS", a 12-byte
 * header (magic, ratio, compressed length) and Realtek's LZSS (N 4096, F 18), which unpacks to "6g" + version + length
 * and apmib's TLVs (u16 id, u16 length, value; ids with bit 15 set hold a table) and a checksum byte (byte sum 0). The wlan settings are table 0x8065;
 * its first row, up to the second SSID, is wlan0.
 *
 * Only WPA/WPA2-PSK with a valid key is written (mode 600, via OUT.tmp and rename); an open, WEP or RADIUS AP, or
 * anything unreadable, exits 1 with the reason on stderr and writes nothing, so Wi-Fi stays off. The key goes only into
 * OUT, never to stdout or stderr.
 *
 * wifi-import -p BOOT prints stock's web admin password (apmib USER_PASSWORD, top level) on stdout for the first
 * boot's `passwd root`, so root's password is the one the owner already knows; exit 1 and nothing on stdout when it's
 * empty or has a control character. */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define CS_OFF 0xc000
#define CS_MAX 0x4000 /* COMPCS ends where the boot block does */
#define BODY_MAX 0x20000

enum { SSID = 0x0001, CHANNEL = 0x0002, HIDDEN = 0x0015, DISABLED = 0x0016, ENCRYPT = 0x0019, WPA_AUTH = 0x001c,
       WPA_CIPHER = 0x001d, WPA_PSK = 0x001e, PSK_FORMAT = 0x0024, WPA2_CIPHER = 0x0026, BAND = 0x004a,
       WMM = 0x0059, BONDING = 0x011c, USER_PASSWORD = 0x00b7, WLAN_TBL = 0x8065 };

struct field { const unsigned char *v; unsigned len; };
static struct field row[0x200];

__attribute__((noreturn, format(printf, 1, 2))) static void fail(const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	fputs("wifi-import: ", stderr);
	vfprintf(stderr, fmt, ap);
	fputc('\n', stderr);
	va_end(ap);
	exit(1);
}

static unsigned be(const unsigned char *p, unsigned n)
{
	unsigned v = 0;
	while (n--)
		v = v << 8 | *p++;
	return v;
}

static size_t lzss(const unsigned char *in, size_t n, unsigned char *out, size_t max)
{
	unsigned char ring[4096];
	unsigned r = 4096 - 18, flags = 0;
	size_t pos = 0, o = 0;

	memset(ring, ' ', sizeof ring);
	for (;;) {
		if (!((flags >>= 1) & 256)) {
			if (pos >= n)
				break;
			flags = in[pos++] | 0xff00;
		}
		if (flags & 1) {
			if (pos >= n || o >= max)
				break;
			out[o++] = ring[r] = in[pos++];
			r = (r + 1) & 4095;
		} else {
			unsigned i, j, k;
			if (pos + 1 >= n)
				break;
			i = in[pos] | (in[pos + 1] & 0xf0) << 4;
			j = (in[pos + 1] & 0x0f) + 2;
			pos += 2;
			for (k = 0; k <= j; k++) {
				if (o >= max)
					return o;
				out[o++] = ring[r] = ring[(i + k) & 4095];
				r = (r + 1) & 4095;
			}
		}
	}
	return o;
}

static int num(unsigned id, int dflt)
{
	return row[id].v ? (int)be(row[id].v, row[id].len > 4 ? 4 : row[id].len) : dflt;
}

/* the text up to the NUL, at most cap bytes */
static size_t text(unsigned id, char *dst, size_t cap)
{
	size_t n = 0;
	if (row[id].v)
		while (n < row[id].len && n + 1 < cap && row[id].v[n])
			dst[n] = row[id].v[n], n++;
	dst[n] = 0;
	return n;
}

static void opt(FILE *f, const char *k, const char *v)
{
	fprintf(f, "\toption %s '", k);
	for (; *v; v++)
		*v == '\'' ? fputs("'\\''", f) : fputc(*v, f);
	fputs("'\n", f);
}

int main(int argc, char **argv)
{
	static unsigned char cs[CS_MAX], body[BODY_MAX];
	unsigned char *tbl = NULL;
	char ssid[34], key[66], tmp[4096], buf[32];
	const char *enc, *suite;
	size_t got, n, pos, tlen = 0;
	int fd, encrypt, cipher, band, rows = 0, admin = 0;
	unsigned seen_ssid = 0, sum;
	FILE *f;

	if (argc != 3)
		fail("usage: wifi-import BOOT OUT | wifi-import -p BOOT");
	if (!strcmp(argv[1], "-p"))
		argv++, admin = 1;
	if ((fd = open(argv[1], O_RDONLY)) < 0)
		fail("%s: %s", argv[1], strerror(errno));
	got = pread(fd, cs, sizeof cs, CS_OFF);
	close(fd);
	if (got < 12 || memcmp(cs, "COMPCS", 6))
		fail("no COMPCS at %#x of %s", CS_OFF, argv[1]);
	n = be(cs + 8, 4);
	if (n > got - 12)
		fail("COMPCS says %zu bytes, %zu there", n, got - 12);
	got = lzss(cs + 12, n, body, sizeof body);
	if (got < 8 || body[0] != '6' || body[1] != 'g')
		fail("COMPCS doesn't unpack to current settings (6g)");
	n = be(body + 4, 4);
	if (n < 1 || n > got - 8)
		fail("COMPCS settings say %zu bytes, %zu unpacked", n, got - 8);
	for (sum = 0, pos = 8; pos < 8 + n; pos++)
		sum += body[pos];
	if (sum & 0xff)
		fail("COMPCS checksum bad");
	got = 8 + n - 1; /* the TLVs end at the checksum byte */

	if (admin) {
		for (pos = 8; pos + 4 <= got; pos += 4 + be(body + pos + 2, 2))
			if (be(body + pos, 2) == USER_PASSWORD && pos + 4 + be(body + pos + 2, 2) <= got)
				row[0] = (struct field){ body + pos + 4, be(body + pos + 2, 2) };
		if (!text(0, tmp, sizeof tmp))
			fail("no stock admin password");
		for (n = 0; tmp[n]; n++)
			if ((unsigned char)tmp[n] < 0x20 || tmp[n] == 0x7f)
				fail("the stock admin password has a control character");
		puts(tmp);
		memset(tmp, 0, sizeof tmp);
		return fflush(stdout) != 0;
	}
	for (pos = 8; pos + 4 <= got; pos += 4 + be(body + pos + 2, 2))
		if (be(body + pos, 2) == WLAN_TBL) {
			tbl = body + pos + 4;
			tlen = be(body + pos + 2, 2);
			break;
		}
	if (!tbl || tbl + tlen > body + got)
		fail("no wlan table in the stock settings");
	for (pos = 0; pos + 4 <= tlen; pos += 4 + be(tbl + pos + 2, 2)) {
		unsigned id = be(tbl + pos, 2), len = be(tbl + pos + 2, 2);
		if (pos + 4 + len > tlen)
			fail("wlan table truncated");
		if (id == SSID && seen_ssid++)
			break; /* wlan1's row starts */
		if (id < sizeof row / sizeof *row)
			row[id] = (struct field){ tbl + pos + 4, len }, rows++;
	}
	if (!rows || !text(SSID, ssid, sizeof ssid))
		fail("no wlan0 SSID in the stock settings");

	encrypt = num(ENCRYPT, -1); /* apmib: 0 open, 1 WEP, 2 WPA, 4 WPA2, 6 both */
	if (encrypt == 0)
		fail("stock wlan0 is open: no open AP");
	if (encrypt != 2 && encrypt != 4 && encrypt != 6)
		fail("stock wlan0 encryption %d is not WPA/WPA2-PSK", encrypt);
	if (num(WPA_AUTH, 0) != 2)
		fail("stock wlan0 uses RADIUS, not a PSK");
	enc = encrypt == 2 ? "psk" : encrypt == 4 ? "psk2" : "psk-mixed";
	cipher = num(encrypt & 4 ? WPA2_CIPHER : WPA_CIPHER, 0); /* TKIP 1, AES 2 */
	suite = cipher == 1 ? "+tkip" : cipher == 2 ? "+ccmp" : cipher == 3 ? "+tkip+ccmp" : NULL;
	if (!suite)
		fail("stock wlan0 cipher suite %d is not TKIP/AES", cipher);
	n = text(WPA_PSK, key, sizeof key);
	if (num(PSK_FORMAT, 0) == 1) {
		if (n != 64 || strspn(key, "0123456789abcdefABCDEF") != 64)
			fail("stock wlan0 key is marked hex but isn't 64 hex digits");
	} else if (n < 8 || n > 63) {
		fail("stock wlan0 key has %zu characters, not 8-63", n);
	}

	snprintf(tmp, sizeof tmp, "%s.tmp", argv[2]);
	umask(077);
	if ((fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0600)) < 0 || !(f = fdopen(fd, "w")))
		fail("%s: %s", tmp, strerror(errno));
	band = num(BAND, 0); /* apmib bits: b 1, g 2, n 8 */
	fputs("config wifi-device 'radio0'\n", f);
	opt(f, "type", "rtl8192cd");
	opt(f, "band", "2g");
	snprintf(buf, sizeof buf, "%d", num(CHANNEL, 0));
	opt(f, "channel", num(CHANNEL, 0) ? buf : "auto");
	opt(f, "htmode", band & 8 ? (num(BONDING, 0) ? "HT40" : "HT20") : "NOHT");
	opt(f, "legacy_rates", band & 1 ? "1" : "0");
	fputs("\nconfig wifi-iface 'default_radio0'\n", f);
	opt(f, "device", "radio0");
	opt(f, "network", "lan");
	opt(f, "mode", "ap");
	opt(f, "ssid", ssid);
	snprintf(buf, sizeof buf, "%s%s", enc, suite);
	opt(f, "encryption", buf);
	opt(f, "key", key);
	opt(f, "hidden", num(HIDDEN, 0) ? "1" : "0");
	opt(f, "wmm", num(WMM, 1) ? "1" : "0");
	if (num(DISABLED, 0))
		opt(f, "disabled", "1");
	memset(key, 0, sizeof key);
	if (fflush(f) || fsync(fd) || fclose(f))
		fail("%s: %s", tmp, strerror(errno));
	if (rename(tmp, argv[2]))
		fail("%s: %s", argv[2], strerror(errno));
	return 0;
}
