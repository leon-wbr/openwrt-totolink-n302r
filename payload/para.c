// SPDX-License-Identifier: GPL-2.0-only
/* U3b parachute: para arm | disarm | status [MTDDEV]
 * The stock bootloader boots the kernel at flash 0x60000 only if its header starts with "cr6c" (or "cs6c", M5's one
 * section with kernel and squashfs). arm rewrites the first erase block of the "firmware" (M5) or "kernel" MTD
 * partition with "xr6c"/"xs6c", so the next reset lands in the bootloader's TFTP download mode; disarm writes the "c"
 * back. Each write is erase, write, read back and compare. Between the erase and
 * the write the block holds 0xff, which the bootloader also rejects: a power cut there still ends in download mode.
 * Exit 0 when the block ends in the wanted state (also when it already was), 1 on any failure.
 * PARA_TEST_KILL_AFTER_ERASE=1 makes the process SIGKILL itself between erase and write (the QEMU test).
 * para log FILE [MTDDEV] (U5) puts FILE's last bytes into the partition's last LOG_SIZE bytes (flash 0x178000, which
 * the TFTP recovery's cr6c write never reaches), so stock can read it back from /dev/mtdblock0 after a recovery:
 * `ssh … 'tail -c 32768 /dev/mtdblock0' | strings` (stock has no dd or strings). Every 4 KiB sector starts with a 16-byte "N5LG k/8"
 * text line, so no 4 KiB step holds the cr6c magic the bootloader scans for. It refuses when the kernel section in
 * block 0 reaches into the log area. Each erase block that holds part of the log is read, patched, erased, written and
 * read back (U6). With the unit's 64 KiB blocks the log's block also holds the kernel's last bytes (0x170000 up to
 * the log): they go back unchanged, and a power cut between erase and write leaves a kernel that fails the
 * bootloader's checksum, so download mode (T-emu-5o). */
#include <fcntl.h>
#include <mtd/mtd-user.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define LOG_SIZE 0x8000
#define LOG_SECTOR 0x1000
#define LOG_HDR 16
#define MAX_ERASE 0x10000
#define ACC_SIZE 64

/* "cr6c" or M5's "cs6c" (kernel and squashfs in one section), or armed with an "x": byte 0 is what para flips */
static int is_header(const unsigned char *b)
{
	return (b[0] == 'c' || b[0] == 'x') && (b[1] == 'r' || b[1] == 's') && !memcmp(b + 2, "6c", 2);
}

static int find_kernel(char *dev, size_t n)
{
	FILE *f = fopen("/proc/mtd", "r");
	char line[128];
	int idx;

	if (!f)
		return -1;
	while (fgets(line, sizeof(line), f))
		if (sscanf(line, "mtd%d:", &idx) == 1 && (strstr(line, "\"firmware\"") || strstr(line, "\"kernel\""))) {
			snprintf(dev, n, "/dev/mtd%d", idx);
			fclose(f);
			return 0;
		}
	fclose(f);
	return -1;
}

/* puts len bytes at off (in the partition's last LOG_SIZE bytes): each erase block it touches is read, patched, erased,
 * written and read back; a block that already holds them is left alone */
static int put(int fd, const struct mtd_info_user *info, unsigned int off, const unsigned char *data, unsigned int len)
{
	unsigned int es = info->erasesize, at;
	static unsigned char buf[MAX_ERASE], back[MAX_ERASE];
	struct erase_info_user erase = { 0, es };

	for (at = off / es * es; at < off + len; at += es) {
		unsigned int from = at > off ? at : off, to = at + es < off + len ? at + es : off + len;

		if (pread(fd, buf, es, at) != (ssize_t)es) {
			perror("read");
			return 1;
		}
		if (!memcmp(buf + from - at, data + from - off, to - from))
			continue;
		memcpy(buf + from - at, data + from - off, to - from);
		erase.start = at;
		if (ioctl(fd, MEMERASE, &erase) || pwrite(fd, buf, es, at) != (ssize_t)es ||
		    pread(fd, back, es, at) != (ssize_t)es || memcmp(buf, back, es)) {
			fprintf(stderr, "para: write at %#x failed\n", at);
			return 1;
		}
	}
	return 0;
}

/* the image's identity for the accept record: the header's start, burn address and length, and the section's checksum */
static int image_id(int fd, const struct mtd_info_user *info, const unsigned char *blk, char *id)
{
	unsigned int klen = (unsigned)blk[12] << 24 | blk[13] << 16 | blk[14] << 8 | blk[15], k;
	unsigned char sum[2];

	if (!is_header(blk) || klen > info->size - LOG_SIZE - 18 || pread(fd, sum, 2, 16 + klen) != 2)
		return 1;
	for (k = 0; k < 12; k++)
		sprintf(id + 2 * k, "%02x", blk[4 + k]);
	sprintf(id + 24, "%02x%02x", sum[0], sum[1]);
	return 0;
}

static int accept_record(int fd, const struct mtd_info_user *info, const unsigned char *blk, int write)
{
	unsigned char rec[ACC_SIZE] = { 0 }, now[ACC_SIZE];
	char id[29];

	if (image_id(fd, info, blk, id)) {
		fprintf(stderr, "para: no image header to accept\n");
		return 1;
	}
	snprintf((char *)rec, sizeof(rec), "N5AC %s\n", id);
	if (write)
		return put(fd, info, info->size - ACC_SIZE, rec, ACC_SIZE);
	if (pread(fd, now, ACC_SIZE, info->size - ACC_SIZE) != ACC_SIZE)
		return 1;
	printf("image %s %s\n", id, memcmp(now, rec, ACC_SIZE) ? "not accepted" : "accepted");
	return memcmp(now, rec, ACC_SIZE) != 0;
}

static int write_log(int fd, const struct mtd_info_user *info, const unsigned char *blk, const char *path)
{
	unsigned int klen = (unsigned)blk[12] << 24 | blk[13] << 16 | blk[14] << 8 | blk[15];
	unsigned int base = info->size - LOG_SIZE, room = LOG_SIZE / LOG_SECTOR * (LOG_SECTOR - LOG_HDR) - ACC_SIZE;
	unsigned int es = info->erasesize, k;
	static char text[LOG_SIZE];
	static unsigned char img[LOG_SIZE];
	FILE *f = fopen(path, "r");
	size_t n = 0, got;

	if (es < LOG_SECTOR || es > MAX_ERASE || info->size % es || !is_header(blk) || klen > base - 18) {
		fprintf(stderr, "para: no room for the log (erase %u, kernel section %#x, log at %#x)\n",
			es, 16 + klen + 2, base);
		if (f)
			fclose(f);
		return 1;
	}
	if (!f) {
		perror(path);
		return 1;
	}
	while ((got = fread(text + n, 1, room - n, f)) > 0)
		if ((n += got) == room) {  /* keep the tail: drop the older half */
			memmove(text, text + room / 2, room - room / 2);
			n = room - room / 2;
		}
	fclose(f);
	memset(img, 0, sizeof(img));
	for (k = 0; k < LOG_SIZE / LOG_SECTOR; k++) {
		size_t from = k * (LOG_SECTOR - LOG_HDR), len = from < n ? n - from : 0;
		unsigned char *sec = img + k * LOG_SECTOR;

		memcpy(sec, "N5LG 1/8       \n", LOG_HDR);
		sec[5] += k;
		memcpy(sec + LOG_HDR, text + from, len > LOG_SECTOR - LOG_HDR ? LOG_SECTOR - LOG_HDR : len);
	}
	/* the accept record in the log's last ACC_SIZE bytes stays as it is */
	if (pread(fd, img + LOG_SIZE - ACC_SIZE, ACC_SIZE, info->size - ACC_SIZE) != ACC_SIZE) {
		perror("log read");
		return 1;
	}
	return put(fd, info, base, img, LOG_SIZE);
}

int main(int argc, char **argv)
{
	char dev[32];
	const char *want = NULL, *cmd = argc > 1 ? argv[1] : "";
	struct mtd_info_user info;
	struct erase_info_user erase;
	unsigned char *blk, *back;
	int fd, logging = !strcmp(cmd, "log"), accept = !strcmp(cmd, "accept"), accepted = !strcmp(cmd, "accepted");

	if (accept || accepted)
		;
	else if (logging) {
		if (argc < 3)
			goto usage;
		argv++, argc--;
	} else if (!strcmp(cmd, "arm"))
		want = "x";
	else if (!strcmp(cmd, "disarm"))
		want = "c";
	else if (strcmp(cmd, "status")) {
usage:
		fprintf(stderr, "usage: para arm|disarm|status|accept|accepted [/dev/mtdN] | para log FILE [/dev/mtdN]\n");
		return 1;
	}
	if (argc > 2)
		snprintf(dev, sizeof(dev), "%s", argv[2]);
	else if (find_kernel(dev, sizeof(dev))) {
		fprintf(stderr, "para: no \"firmware\" or \"kernel\" partition in /proc/mtd\n");
		return 1;
	}
	fd = open(dev, want || logging || accept ? O_RDWR | O_SYNC : O_RDONLY);
	if (fd < 0 || ioctl(fd, MEMGETINFO, &info)) {
		perror(dev);
		return 1;
	}
	blk = malloc(info.erasesize);
	back = malloc(info.erasesize);
	if (!blk || !back || pread(fd, blk, info.erasesize, 0) != (ssize_t)info.erasesize) {
		perror("read");
		return 1;
	}
	if (logging)
		return write_log(fd, &info, blk, argv[1]);
	if (accept || accepted)
		return accept_record(fd, &info, blk, accept);
	printf("%s: %.4s (erase block %u)\n", dev, blk, info.erasesize);
	if (!want)
		return !is_header(blk);
	if (!is_header(blk)) {
		fprintf(stderr, "para: %s doesn't start with cr6c, cs6c, xr6c or xs6c, not touching it\n", dev);
		return 1;
	}
	if (blk[0] == want[0])
		return 0;
	blk[0] = want[0];
	erase.start = 0;
	erase.length = info.erasesize;
	if (ioctl(fd, MEMERASE, &erase)) {
		perror("erase");
		return 1;
	}
	if (getenv("PARA_TEST_KILL_AFTER_ERASE"))
		kill(getpid(), SIGKILL);
	if (pwrite(fd, blk, info.erasesize, 0) != (ssize_t)info.erasesize ||
	    pread(fd, back, info.erasesize, 0) != (ssize_t)info.erasesize || memcmp(blk, back, info.erasesize)) {
		fprintf(stderr, "para: write or read-back of %s failed\n", dev);
		return 1;
	}
	printf("%s: %.4s written and read back\n", dev, back);
	return 0;
}
