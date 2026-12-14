// SPDX-License-Identifier: GPL-2.0-only
/*
 * The stock Realtek bootloader's cs6c firmware (N302R, docs/openwrt.md "M5"): one section at the partition's start,
 * a 16-byte header (magic, load address, burn address, length; big-endian) and then the zboot kernel and the squashfs
 * back to back, the squashfs on a 4 KiB step. "xs6c" is the same image armed by the parachute.
 */
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mtd/mtd.h>
#include <linux/mtd/partitions.h>
#include <linux/of.h>
#include <linux/slab.h>
#include <linux/unaligned.h>

#include "mtdsplit.h"

static int mtdsplit_parse_cs6c(struct mtd_info *master, const struct mtd_partition **pparts,
			       struct mtd_part_parser_data *data)
{
	enum mtdsplit_part_type type;
	struct mtd_partition *parts;
	size_t retlen, off, end, sq;
	u8 hdr[16];

	if (mtd_read(master, 0, sizeof(hdr), &retlen, hdr) || retlen != sizeof(hdr))
		return -EIO;
	if ((hdr[0] != 'c' && hdr[0] != 'x') || memcmp(hdr + 1, "s6c", 3))
		return -ENOENT;
	end = min_t(size_t, sizeof(hdr) + get_unaligned_be32(hdr + 12), master->size);
	for (off = SZ_4K; off < end; off += SZ_4K)
		if (!mtd_check_rootfs_magic(master, off, &type) && type == MTDSPLIT_PART_TYPE_SQUASHFS &&
		    !mtd_get_squashfs_len(master, off, &sq) && off + sq <= end)
			break;
	if (off >= end)
		return -ENOENT;

	parts = kcalloc(2, sizeof(*parts), GFP_KERNEL);
	if (!parts)
		return -ENOMEM;
	parts[0].name = KERNEL_PART_NAME;
	parts[0].size = off;
	parts[1].name = ROOTFS_PART_NAME;
	parts[1].offset = off;
	/* the block device counts whole 1 KiB blocks: a rootfs ending mid-block would cut the squashfs's tail */
	parts[1].size = min_t(size_t, round_up(end, SZ_4K), master->size) - off;
	parts[1].mask_flags = MTD_WRITEABLE;
	*pparts = parts;
	return 2;
}

static const struct of_device_id mtdsplit_cs6c_of_match_table[] = {
	{ .compatible = "realtek,cs6c" },
	{},
};
MODULE_DEVICE_TABLE(of, mtdsplit_cs6c_of_match_table);

static struct mtd_part_parser mtdsplit_cs6c_parser = {
	.owner = THIS_MODULE,
	.name = "cs6c-fw",
	.of_match_table = mtdsplit_cs6c_of_match_table,
	.parse_fn = mtdsplit_parse_cs6c,
	.type = MTD_PARSER_TYPE_FIRMWARE,
};
module_mtd_part_parser(mtdsplit_cs6c_parser);
