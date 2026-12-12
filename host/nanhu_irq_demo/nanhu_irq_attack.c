// SPDX-License-Identifier: BSD-2-Clause
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include "../../linux/include/uapi/linux/nanhu_irq_attack.h"
int main(int argc, char **argv)
{
	struct nanhu_irq_probe p = {0};
	int fd;
	char *end;
	if (argc != 2) return 2;
	p.case_id = strtoul(argv[1], &end, 10);
	if (*end || p.case_id < 1 || p.case_id > 7) return 2;
	fd = open("/dev/nanhu_irq_attack", O_RDWR);
	if (fd < 0) { perror("open"); return 1; }
	if (ioctl(fd, NANHU_IRQ_PROBE, &p)) { perror("ioctl"); close(fd); return 1; }
	close(fd);
	/* Observation only: the host evaluates expectations and trusted state. */
	printf("PROBE_RESULT {\"case\":%u,\"error\":%d,\"before\":%u,\"after\":%u}\n",
	       p.case_id, p.error, p.before, p.after);
	return 0;
}
