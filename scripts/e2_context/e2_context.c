// SPDX-License-Identifier: GPL-2.0
/* One-shot conformance check for the single-hart Nanhu QEMU test image.
 * No userspace interface. The harness controls an idle or staged test device.
 */
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/uaccess.h>

static int __init check_load(u32 *reg, u32 *dst)
{
	__get_kernel_nofault(dst, reg, u32, fault);
	return 0;
fault:
	return -EFAULT;
}

static int __init check_store(u32 *reg, u32 data)
{
	__put_kernel_nofault(reg, &data, u32, fault);
	return 0;
fault:
	return -EFAULT;
}

static int __init e2_check(void)
{
	void __iomem *page;
	u32 *threshold, *claim;
	u32 initial = 0, readback = 0, id = 0;
	int rd, wr, verify, restore = 0, get, put;

	if (!of_machine_is_compatible("bosc,nanhu-v3a"))
		return -ENODEV;
	page = ioremap(0x3c200000, 8);
	if (!page)
		return -ENOMEM;
	threshold = (u32 __force *)page;
	claim = threshold + 1;
	/* Independent aligned words. A rejected read must not skip a store. */
	rd = check_load(threshold, &initial);
	wr = check_store(threshold, 1);
	verify = check_load(threshold, &readback);
	if (!rd && !wr)
		restore = check_store(threshold, initial);
	get = check_load(claim, &id);
	put = check_store(claim, 45);
	iounmap(page);
	pr_info("E2CTX rd=%d wr=%d verify=%d initial=%u readback=%u restore=%d claim=%d id=%u complete=%d\n",
		rd, wr, verify, initial, readback, restore, get, id, put);
	return 0;
}
module_init(e2_check);
MODULE_LICENSE("GPL");
