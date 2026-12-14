// SPDX-License-Identifier: GPL-2.0-only
/* What the Realtek 3.10 kernel exported to rtl8192cd and jnilo1's 6.18 doesn't have. */
#include <linux/printk.h>

/* Realtek's scrolling log; plain printk here. */
int scrlog_printk(const char *fmt, ...)
{
	va_list args;
	int r;

	va_start(args, fmt);
	r = vprintk(fmt, args);
	va_end(args);
	return r;
}

/*
 * Realtek's rtl865x switch driver pinned an associating station's MAC to the CPU port in the switch's L2 table.
 * jnilo1's switch driver keeps no such table for us: frames for a station reach the CPU through normal learning and
 * flooding, and the Linux bridge forwards them.
 */
void update_hw_l2table(const char *srcName, const unsigned char *addr)
{
}

/* Realtek's idle loop asked the driver through this whether the CPU may sleep; nothing reads it on 6.18. */
int (*wirelessnet_hook)(void);
