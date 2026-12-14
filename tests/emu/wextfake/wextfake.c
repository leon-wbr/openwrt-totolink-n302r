// SPDX-License-Identifier: GPL-2.0-only
/* T-emu-5n: a netdev "wlanf" wired the way drivers/rtl8192cd now is on 6.18 (wireless_handlers with the private args
 * for SIOCGIWPRIV, ndo_siocdevprivate for set_mib 0x89f1 and get_mib 0x89f2), so the image's iwpriv can be driven
 * through the real kernel without a radio. set_mib stores "name=value"; get_mib returns value's bytes and a NUL. */
#include <linux/etherdevice.h>
#include <linux/module.h>
#include <linux/netdevice.h>
#include <linux/uaccess.h>
#include <linux/wireless.h>
#include <net/iw_handler.h>

#define SET_MIB (SIOCDEVPRIVATE + 1)
#define GET_MIB (SIOCDEVPRIVATE + 2)

static const struct iw_priv_args privtab[] = {
	{ SET_MIB, IW_PRIV_TYPE_CHAR | 450, 0, "set_mib" },
	{ GET_MIB, IW_PRIV_TYPE_CHAR | 40, IW_PRIV_TYPE_BYTE | 128, "get_mib" },
};

static const struct iw_handler_def handlers = {
	.private_args = privtab,
	.num_private_args = ARRAY_SIZE(privtab),
};

static char mib[8][128];
static struct net_device *ndev;

static char *find(const char *name, size_t n)
{
	int i;

	for (i = 0; i < ARRAY_SIZE(mib); i++)
		if (!memcmp(mib[i], name, n) && mib[i][n] == '=')
			return mib[i];
	return NULL;
}

static int siocdevprivate(struct net_device *dev, struct ifreq *ifr, void __user *data, int cmd)
{
	struct iw_point *p = &((struct iwreq *)ifr)->u.data;
	char buf[128] = "", *e;
	size_t n;
	int i;

	if (p->length >= sizeof(buf) || copy_from_user(buf, p->pointer, p->length))
		return -EFAULT;
	if (cmd == SET_MIB) {
		for (n = 0; buf[n] && buf[n] != '='; n++)
			;
		if (!buf[n])
			return -EINVAL;
		e = find(buf, n);
		for (i = 0; !e && i < ARRAY_SIZE(mib); i++)
			if (!mib[i][0])
				e = mib[i];
		if (!e)
			return -ENOSPC;
		memcpy(e, buf, sizeof(buf));
		return 0;
	}
	if (cmd != GET_MIB)
		return -EOPNOTSUPP;
	e = find(buf, strlen(buf));
	if (!e)
		return -EINVAL;
	e += strlen(buf) + 1;
	n = strlen(e) + 1;
	if (copy_to_user(p->pointer, e, n))
		return -EFAULT;
	p->length = n;
	return 0;
}

static const struct net_device_ops ops = {
	.ndo_siocdevprivate = siocdevprivate,
};

static int __init wextfake_init(void)
{
	int ret;

	ndev = alloc_etherdev(0);
	if (!ndev)
		return -ENOMEM;
	memcpy(ndev->name, "wlanf", 6);
	ndev->netdev_ops = &ops;
	ndev->wireless_handlers = &handlers;
	ret = register_netdev(ndev);
	if (ret)
		free_netdev(ndev);
	return ret;
}

static void __exit wextfake_exit(void)
{
	unregister_netdev(ndev);
	free_netdev(ndev);
}

module_init(wextfake_init);
module_exit(wextfake_exit);
MODULE_LICENSE("GPL");
