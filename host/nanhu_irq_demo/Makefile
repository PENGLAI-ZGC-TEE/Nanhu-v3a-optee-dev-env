# SPDX-License-Identifier: BSD-2-Clause
CROSS_COMPILE ?= riscv64-linux-gnu-
CC := $(CROSS_COMPILE)gcc
O ?= ../../build/host/nanhu_irq_demo
ROOTFS ?= ../../rootfs
CFLAGS ?= -O2 -g
CFLAGS += -Wall -Wextra -Werror -I../nanhu_irq_test -I../../optee_os/lib/libutee/include
LDFLAGS ?= -L$(ROOTFS)/usr/lib -Wl,-rpath-link,$(ROOTFS)/usr/lib -lteec
.PHONY: all install
all: $(O)/nanhu_irq_demo
all: $(O)/nanhu_irq_security
all: $(O)/nanhu_irq_attack
$(O)/nanhu_irq_attack: nanhu_irq_attack.c ../../linux/include/uapi/linux/nanhu_irq_attack.h
	mkdir -p $(O)
	$(CC) $(CFLAGS) -o $@ $<
$(O)/nanhu_irq_security: nanhu_irq_security.c ../../optee_os/lib/libutee/include/pta_nanhu_irq_security.h
	mkdir -p $(O)
	$(CC) $(CFLAGS) -o $@ $< $(LDFLAGS)
$(O)/nanhu_irq_demo: nanhu_irq_demo.c ../nanhu_irq_test/tee_client_api.h ../../optee_os/lib/libutee/include/pta_nanhu_irq_demo.h Makefile
	mkdir -p $(O)
	$(CC) $(CFLAGS) -o $@ $< $(LDFLAGS)
install: all
	install -m 0755 $(O)/nanhu_irq_demo $(ROOTFS)/usr/bin/nanhu_irq_demo
	install -m 0755 $(O)/nanhu_irq_security $(ROOTFS)/usr/bin/nanhu_irq_security
	install -m 0755 $(O)/nanhu_irq_attack $(ROOTFS)/usr/bin/nanhu_irq_attack
