// SPDX-License-Identifier: GPL-2.0-only
/* T2 tiny transfer tool, small enough to paste in over telnet (static musl, Lexra).
 *   xfer get HOST PORT PATH > FILE   HTTP/1.0 GET, body to stdout, exit 1 unless status 200
 *   xfer send HOST PORT < FILE       raw TCP upload (Mac side: nc -l PORT > FILE)
 *   xfer crc32 FILE                  same value as `crc32 FILE` on macOS
 *   xfer hex FILE OFF LEN            LEN bytes from OFF as hex lines, then "crc CRC32 LEN" (T3c over telnet)
 * HOST is a dotted IPv4 address: the stock box has no resolver worth trusting. */
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static char buf[16384];

static int writeall(int fd, const char *p, ssize_t n)
{
	for (ssize_t w; n > 0; p += w, n -= w)
		if ((w = write(fd, p, n)) <= 0) return -1;
	return 0;
}

static int dial(const char *host, const char *port)
{
	struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(atoi(port)) };
	int s = socket(AF_INET, SOCK_STREAM, 0);
	if (s < 0 || inet_pton(AF_INET, host, &a.sin_addr) != 1 || connect(s, (void *)&a, sizeof a) < 0) {
		perror("connect");
		exit(2);
	}
	return s;
}

static int get(int s, const char *host, const char *path)
{
	int n = snprintf(buf, sizeof buf, "GET %s HTTP/1.0\r\nHost: %s\r\n\r\n", path, host);
	if (writeall(s, buf, n)) return 2;
	size_t have = 0;
	char *body = 0;
	ssize_t r;
	while (!body && have < sizeof buf - 1 && (r = read(s, buf + have, sizeof buf - 1 - have)) > 0) {
		have += r;
		buf[have] = 0;
		body = strstr(buf, "\r\n\r\n");
	}
	if (!body || strncmp(buf + 8, " 200", 4)) {
		fprintf(stderr, "bad response: %.40s\n", buf);
		return 1;
	}
	body += 4;
	if (writeall(1, body, buf + have - body)) return 2;
	while ((r = read(s, buf, sizeof buf)) > 0)
		if (writeall(1, buf, r)) return 2;
	return r < 0 ? 2 : 0;
}

static unsigned t[256];

static unsigned crc(unsigned c, const char *p, ssize_t n)
{
	if (!t[1])
		for (unsigned i = 0; i < 256; i++) {
			unsigned k = i;
			for (int j = 0; j < 8; j++) k = k & 1 ? 0xedb88320 ^ k >> 1 : k >> 1;
			t[i] = k;
		}
	while (n-- > 0) c = t[(c ^ (unsigned char)*p++) & 0xff] ^ c >> 8;
	return c;
}

/* With hex: LEN bytes from OFF, printed as hex, 32 bytes per line. Without: the whole file. */
static int dump(const char *file, long off, long len, int hex)
{
	unsigned c = ~0u, done = 0;
	int fd = open(file, O_RDONLY);
	ssize_t r = 0;
	if (fd < 0 || lseek(fd, off, SEEK_SET) != off) { perror(file); return 2; }
	while ((len < 0 || done < len) && (r = read(fd, buf, len < 0 || len - done > 4096 ? 4096 : len - done)) > 0) {
		c = crc(c, buf, r);
		for (ssize_t i = 0; hex && i < r; i++) printf("%02x%s", (unsigned char)buf[i], (done + i) % 32 == 31 ? "\n" : "");
		done += r;
	}
	if (hex) printf("%scrc %08x %u\n", done % 32 ? "\n" : "", ~c, done);
	else printf("%08x %u %s\n", ~c, done, file);
	return r < 0 ? 2 : 0;
}

int main(int argc, char **argv)
{
	if (argc == 5 && !strcmp(argv[1], "get")) return get(dial(argv[2], argv[3]), argv[2], argv[4]);
	if (argc == 4 && !strcmp(argv[1], "send")) {
		int s = dial(argv[2], argv[3]);
		ssize_t r;
		while ((r = read(0, buf, sizeof buf)) > 0)
			if (writeall(s, buf, r)) return 2;
		return r < 0 ? 2 : close(s);
	}
	if (argc == 3 && !strcmp(argv[1], "crc32")) return dump(argv[2], 0, -1, 0);
	if (argc == 5 && !strcmp(argv[1], "hex")) return dump(argv[2], atol(argv[3]), atol(argv[4]), 1);
	fputs("usage: xfer get HOST PORT PATH | xfer send HOST PORT | xfer crc32 FILE | xfer hex FILE OFF LEN\n", stderr);
	return 64;
}
