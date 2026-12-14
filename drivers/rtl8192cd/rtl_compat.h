/* SPDX-License-Identifier: GPL-2.0-only */
/* Linux 6.18 shims for the 2015 rtl8192cd, force-included by the Makefile. */
#ifndef RTL_COMPAT_H
#define RTL_COMPAT_H
/* Kernel headers first: the driver's own BIT(x) (1 << (x)) would otherwise break their static asserts. */
#include <linux/module.h>
#include <linux/netdevice.h>
#include <linux/etherdevice.h>
#include <linux/skbuff.h>
#include <linux/timer.h>
#include <linux/io.h>
#include <linux/dma-direction.h>

/* The RTL8196E is a non-coherent MIPS with bus == physical; the driver syncs caches itself (as on stock, through
 * the _dma_cache_* hooks that toolchain/kernel/patches exports) and hands the chip physical addresses. */
#define virt_to_bus(p)		virt_to_phys((void *)(p))
#define bus_to_virt(a)		phys_to_virt(a)
#define PCI_DMA_TODEVICE	DMA_TO_DEVICE
#define PCI_DMA_FROMDEVICE	DMA_FROM_DEVICE
#define PCI_DMA_BIDIRECTIONAL	DMA_BIDIRECTIONAL

/* The driver's timer callbacks take an unsigned long (init_timer, .data, .function); 6.18's take the timer. */
struct rtl_timer {
	struct timer_list t;
	void (*function)(unsigned long);
	unsigned long data;
};

static inline void rtl_timer_fn(struct timer_list *t)
{
	struct rtl_timer *r = container_of(t, struct rtl_timer, t);

	r->function(r->data);
}

#define rtl_init_timer(r)	timer_setup(&(r)->t, rtl_timer_fn, 0)
#define rtl_mod_timer(r, e)	mod_timer(&(r)->t, e)
#define rtl_add_timer(r)	add_timer(&(r)->t)
#define rtl_del_timer(r)	timer_delete(&(r)->t)
#define rtl_del_timer_sync(r)	timer_delete_sync(&(r)->t)
#define rtl_timer_pending(r)	timer_pending(&(r)->t)
#endif
