# Environment Variables
CURRENT_DIR := $(shell pwd)
BUILD_DIR := $(CURRENT_DIR)/build
CONFIG_DIR := $(CURRENT_DIR)/config
NPROC := $(shell nproc)
CROSS_COMPILE ?= riscv64-linux-gnu-

# Qemu Variables
qemu_srcdir := $(CURRENT_DIR)/qemu
qemu_builddir := $(BUILD_DIR)/qemu
qemu_target := $(qemu_builddir)/qemu-system-riscv64
qemu_config_args := --target-list=riscv64-softmmu
qemu_machine := -machine bosc-nanhu
qemu_args := -cpu bosc-nanhu -smp 1 -m 8G

# Linux Variables
linux_srcdir := $(CURRENT_DIR)/linux
linux_builddir := $(BUILD_DIR)/linux
linux_config := $(CONFIG_DIR)/xiangshan.config
linux_vmlinux := $(linux_builddir)/vmlinux
linux_image := $(linux_builddir)/arch/riscv/boot/Image
linux_start := 0x82000000
linux_offset := 0x2000000
# Keep OpenSBI's relocated FDT outside the Linux Image.
fdt_start := 0x88000000


# Rootfs Variables
rootfs_srcdir := $(CURRENT_DIR)/rootfs
rootfs_target := $(CONFIG_DIR)/rootfs_nopasswd.cpio

# Host Tool Variables
nanhu_irq_test_srcdir := $(CURRENT_DIR)/host/nanhu_irq_test
nanhu_irq_test_builddir := $(BUILD_DIR)/host/nanhu_irq_test
nanhu_irq_test_bin := $(nanhu_irq_test_builddir)/nanhu_irq_test
nanhu_irq_test_rootfs := $(rootfs_srcdir)/usr/bin/nanhu_irq_test

# Device Tree Variables
dts_file := $(CONFIG_DIR)/nanhu-v3a.dts
dtb_file := $(BUILD_DIR)/nanhu-v3a.dtb

# OP-TEE Variables
optee_os_srcdir := $(CURRENT_DIR)/optee_os
optee_os_builddir := $(BUILD_DIR)/optee_os
optee_os_platdir := $(CONFIG_DIR)/plat-nanhu/
optee_os_bin := $(optee_os_builddir)/core/tee.bin
optee_os_elf := $(optee_os_builddir)/core/tee.elf
optee_os_start := 0x81000000
optee_os_offset := 0x1000000


# OpenSBI Variables
opensbi_srcdir := $(CURRENT_DIR)/opensbi
opensbi_builddir := $(BUILD_DIR)/opensbi
opensbi_bindir := $(opensbi_builddir)/platform/generic/firmware
opensbi_jump_bin := $(opensbi_bindir)/fw_jump.bin
opensbi_jump_elf := $(opensbi_bindir)/fw_jump.elf
opensbi_payload_bin := $(opensbi_bindir)/fw_payload.bin
opensbi_start := 0x80000000

# merged payload
merge_payload_bin := $(BUILD_DIR)/merge_payload.bin

###########
# help
###########
.PHONY: all help
all: help

.PHONY: irq-security-build irq-security-baseline irq-security-hardened irq-security-report irq-security-examples irq-security-in-service
IRQ_SECURITY_OUT ?= $(BUILD_DIR)/irq-security/results
IRQ_SECURITY_OVERRIDES ?=
IRQ_IN_SERVICE_OUT ?= $(BUILD_DIR)/irq-security/in-service-check
.PHONY: irq-security-verify
irq-security-verify:
	/usr/bin/python3 scripts/verify_irq_security.py --out $(IRQ_SECURITY_OUT)/positive-verification
irq-security-build:
	/usr/bin/python3 scripts/build_irq_security.py
irq-security-baseline:
	/usr/bin/python3 scripts/run_irq_security.py --profile security-baseline --out $(IRQ_SECURITY_OUT)/baseline
irq-security-hardened:
	/usr/bin/python3 scripts/run_irq_security.py --profile security-hardened --out $(IRQ_SECURITY_OUT)/hardened
irq-security-report:
	/usr/bin/python3 scripts/report_irq_security.py $(IRQ_SECURITY_OUT)/baseline/attack_results.json $(IRQ_SECURITY_OUT)/hardened/attack_results.json --out $(IRQ_SECURITY_OUT)/report.md
irq-security-examples:
	/usr/bin/python3 scripts/irq_security_examples.py $(IRQ_SECURITY_OUT)/baseline/attack_results.json $(IRQ_SECURITY_OUT)/hardened/attack_results.json $(foreach f,$(IRQ_SECURITY_OVERRIDES),--override $(f)) --out $(IRQ_SECURITY_OUT)/paper-examples
irq-security-in-service:
	/usr/bin/python3 scripts/run_irq_security.py --profile security-hardened --cases 11 --out $(IRQ_IN_SERVICE_OUT)

help:
	@echo "Makefile for developing and testing the OP-TEE OS on BOSC Xiangshan Nanhu-v3a platform"
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@echo "  help             Display help messages"
	@echo "  qemu             Build QEMU"
	@echo "  linux            Build Linux kernel"
	@echo "  optee_os         Build OP-TEE OS"
	@echo "  opensbi-jump     Build OpenSBI with jump pattern"
	@echo "  opensbi-payload  Build OpensSBI with payload pattern"
	@echo "  dtb              Generate Device Tree Blob (DTB)"
	@echo "  rootfs-extract   Extract root filesystem from cpio archive"
	@echo "  rootfs-pack      Pack root filesystem into cpio archive"
	@echo "  nanhu_irq_test   Build REE userspace IRQ trigger tool"
	@echo "  run-jump         Run QEMU with one built images, but it's just a jump, won't be packaged together"
	@echo "  run-secirq       Build OpenSBI+DTB and run QEMU to see secure-IRQ logs"
	@echo "  run-payload      Run QEMU with one built images, it will be packaged together"
	@echo "  run-fpga         Run QEMU with two built images, opensbi + Linux + optee will be merged"
	@echo "  secirq           Build OpenSBI+DTB for secure-IRQ debug"
	@echo "  irq-demo-build   Build both secure IRQ demos and matching guest images"
	@echo "  irq-demo-smoke   Run demos and four existing IRQ scenarios"
	@echo "  irq-demo-bench   Run repeated secure IRQ measurements"
	@echo "  irq-demo-analyze Validate measurements and generate tables (set IRQ_DEMO_ANALYSIS)"
	@echo "  irq-security-in-service  Independently validate the PLIC in-service state machine"
	@echo "  merge            Merge OpensSBI Linux Op-TEE into one bin according to the specified address range"
	@echo "  debug            Run QEMU with debugging enabled"
	@echo "  qemu-clean       Clean QEMU build directory"
	@echo "  qemu-distclean   Clean QEMU build directory and remove all generated files"
	@echo "  linux-clean      Clean Linux kernel build directory"
	@echo "  linux-distclean  Clean Linux kernel build directory and remove all generated files"
	@echo "  optee_os-clean   Clean OP-TEE OS build directory"
	@echo "  dtb-clean        Clean generated Device Tree Blob (DTB)"
	@echo "  opensbi-clean    Clean OpenSBI build directory"
	@echo "  merge-clean      Clean OpenSBI Linux Op-TEE merge file"
	@echo "  clean-all        Clean all generated file"

###########
# qemu
###########
.PHONY: qemu
qemu: $(qemu_builddir)/config-host.mak
	$(MAKE) -C $(qemu_builddir) O=$(qemu_builddir) -j $(NPROC)

$(qemu_builddir)/config-host.mak:
	mkdir -p $(dir $@)
	cd $(qemu_builddir) && \
	$(qemu_srcdir)/configure $(qemu_config_args)

###########
# rootfs
###########
.PHONY: rootfs-extract rootfs-pack nanhu_irq_test nanhu_irq_test-install host-tools
rootfs-extract: $(rootfs_target)
	rm -rf $(rootfs_srcdir)
	mkdir -p $(rootfs_srcdir)
	fakeroot sh -c 'cd $(rootfs_srcdir) && cpio -imdv < $(rootfs_target)'

rootfs-pack: $(rootfs_srcdir) $(nanhu_irq_test_rootfs)
	rm -rf $(rootfs_target)
	fakeroot sh -c 'cd $(rootfs_srcdir) && find . | cpio -o -H newc > $(rootfs_target)'

host-tools: nanhu_irq_test

nanhu_irq_test: $(nanhu_irq_test_bin)

$(nanhu_irq_test_bin): $(nanhu_irq_test_srcdir)/nanhu_irq_test.c $(nanhu_irq_test_srcdir)/tee_client_api.h $(nanhu_irq_test_srcdir)/Makefile
	$(MAKE) -C $(nanhu_irq_test_srcdir) O=$(nanhu_irq_test_builddir) CROSS_COMPILE=$(CROSS_COMPILE) ROOTFS=$(rootfs_srcdir)

$(nanhu_irq_test_rootfs): $(nanhu_irq_test_bin)
	$(MAKE) -C $(nanhu_irq_test_srcdir) O=$(nanhu_irq_test_builddir) CROSS_COMPILE=$(CROSS_COMPILE) ROOTFS=$(rootfs_srcdir) DESTDIR=$(rootfs_srcdir) install

nanhu_irq_test-install: $(nanhu_irq_test_rootfs)

###########
# linux
###########
.PHONY: linux
linux: $(linux_builddir)/.config $(rootfs_target)
	cp -f $(rootfs_target) $(linux_srcdir)/
	$(MAKE) -C $(linux_srcdir) O=$(linux_builddir) -j $(NPROC) \
	ARCH=riscv CROSS_COMPILE=$(CROSS_COMPILE)
	rm -f $(linux_srcdir)/rootfs_nopasswd.cpio

$(linux_builddir)/.config:
	mkdir -p $(dir $@)
	cp -f $(linux_config) $(linux_srcdir)/arch/riscv/configs/
	$(MAKE) -C $(linux_srcdir) O=$(linux_builddir) -j $(NPROC) \
	ARCH=riscv CROSS_COMPILE=$(CROSS_COMPILE) defconfig xiangshan.config
	rm -f $(linux_srcdir)/arch/riscv/configs/xiangshan.config

###########
# DTB
###########
.PHONY: dtb
dtb:
	dtc -I dts -O dtb -o $(dtb_file) $(dts_file)

###########
# OT-TEE
###########
.PHONY: optee_os
optee_os:
	mkdir -p $(optee_os_builddir)
	cp -rf $(optee_os_platdir) $(optee_os_srcdir)/core/arch/riscv/
	$(MAKE) -C $(optee_os_srcdir) O=$(optee_os_builddir) -j $(NPROC) \
	ARCH=riscv PLATFORM=nanhu
	rm -rf $(optee_os_srcdir)/core/arch/riscv/plat-nanhu

###########
# merge
###########
.PHONY: merge
merge: $(merge_payload_bin)

$(merge_payload_bin): $(opensbi_jump_bin) $(optee_os_bin) $(linux_image) 
	rm -rf $@
	dd if=/dev/zero of=$@ bs=1M count=128 status=none
	dd if=$(opensbi_jump_bin) of=$@ conv=notrunc
	dd if=$(optee_os_bin) of=$@ bs=1M seek=$$(($(optee_os_offset) / 0x100000)) conv=notrunc
	dd if=$(linux_image) of=$@ bs=1M seek=$$(($(linux_offset) / 0x100000)) conv=notrunc


###########
# opensbi
###########
.PHONY: opensbi-jump opensbi-payload
opensbi-jump: $(dtb_file) 
	mkdir -p $(opensbi_builddir)
	$(MAKE) -C $(opensbi_srcdir) O=$(opensbi_builddir) -j $(NPROC) \
	CROSS_COMPILE=$(CROSS_COMPILE) \
	PLATFORM=generic \
	FW_TEXT_START=$(opensbi_start) \
	FW_FDT_PATH=$(dtb_file) \
	FW_JUMP_FDT_ADDR=$(fdt_start) \
	FW_JUMP_ADDR=$(optee_os_start)

opensbi-payload: $(dtb_file)
	mkdir -p $(opensbi_builddir)
	$(MAKE) -C $(opensbi_srcdir) O=$(opensbi_builddir) -j $(NPROC) \
	CROSS_COMPILE=$(CROSS_COMPILE) \
	PLATFORM=generic \
	FW_TEXT_START=$(opensbi_start) \
	FW_FDT_PATH=$(dtb_file) \
	FW_PAYLOAD=y \
	FW_PAYLOAD_PATH=$(linux_image) \
	FW_PAYLOAD_ALIGN=0x100000 \
	FW_PAYLOAD_FDT_ADDR=$(fdt_start) \
	FW_PAYLOAD_OFFSET=0x2000000


##########
# run
##########
.PHONY: run-jump run-payload run-fpga
run-jump: qemu $(opensbi_jump_bin) $(optee_os_bin) $(linux_image)
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-bios $(opensbi_jump_bin) \
	-device loader,file=$(optee_os_bin),addr=$(optee_os_start) \
	-device loader,file=$(linux_image),addr=$(linux_start) \
	-nographic

.PHONY: secirq run-secirq
secirq: opensbi-jump dtb optee_os
	@echo "OpenSBI+DTB built. Run: make run-secirq"

run-secirq: opensbi-jump dtb optee_os
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-bios $(opensbi_jump_bin) \
	-device loader,file=$(optee_os_bin),addr=$(optee_os_start) \
	-device loader,file=$(linux_image),addr=$(linux_start) \
	-nographic

run-secirq-gdb: opensbi-jump dtb optee_os
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-s -S \
	-bios $(opensbi_jump_bin) \
	-device loader,file=$(optee_os_bin),addr=$(optee_os_start) \
	-device loader,file=$(linux_image),addr=$(linux_start) \
	-nographic

run-jump-gdb: qemu $(opensbi_jump_bin) $(optee_os_bin) $(linux_image)
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-s -S \
	-bios $(opensbi_jump_bin) \
	-device loader,file=$(optee_os_bin),addr=$(optee_os_start) \
	-device loader,file=$(linux_image),addr=$(linux_start) \
	-nographic

run-payload: $(opensbi_payload_bin)
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-bios $(opensbi_payload_bin) \
	-nographic

run-fpga: $(merge_payload_bin)
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-bios $(merge_payload_bin) \
	-nographic



##########
# debug
##########
.PHONY: debug
debug: $(merge_payload_bin)
	$(qemu_target) $(qemu_machine) $(qemu_args) \
	-d guest_errors -D guest_log.txt \
	-bios $(merge_payload_bin) \
	-nographic \
	-s -S \
	# -bios $(opensbi_jump_elf) \
	# -device loader,file=$(optee_os_bin),addr=$(optee_os_start) \
	# -device loader,file=$(linux_image),addr=$(linux_start) \

###########
# clean
###########
.PHONY: qemu-clean qemu-distclean linux-clean linux-distclean optee_os-clean dtb-clean opensbi-clean merge-clean clean-all
qemu-clean:
	$(MAKE) -C $(qemu_builddir) clean

qemu-distclean:
	rm -rf $(qemu_builddir)

linux-clean:
	$(MAKE) -C $(linux_builddir) clean

linux-distclean:
	rm -rf $(linux_builddir)

optee_os-clean:
	rm -rf $(optee_os_builddir)
	rm -rf $(optee_os_srcdir)/core/arch/riscv/plat-nanhu

dtb-clean:
	rm -f $(dtb_file)

opensbi-clean:
	rm -rf $(opensbi_builddir)

merge-clean:
	rm -rf $(merge_payload_bin)

clean-all:
	rm -rf $(qemu_builddir)
	rm -rf $(linux_builddir)
	rm -rf $(optee_os_builddir)
	rm -rf $(optee_os_srcdir)/core/arch/riscv/plat-nanhu
	rm -f $(dtb_file)
	rm -rf $(opensbi_builddir)
	rm -rf $(merge_payload_bin)

# Reproducible secure IRQ application demos (single hart)
IRQ_DEMO_OUT ?= $(BUILD_DIR)/irq-demo-results
IRQ_DEMO_ANALYSIS ?= $(IRQ_DEMO_OUT)/analysis
.PHONY: irq-demo-build irq-demo-smoke irq-demo-bench irq-demo-analyze
irq-demo-build:
	/usr/bin/python3 scripts/build_secure_irq_demos.py --jobs $(NPROC)
irq-demo-smoke:
	/usr/bin/python3 scripts/run_secure_irq_demos.py --smoke --out $(IRQ_DEMO_OUT)/smoke
irq-demo-bench:
	/usr/bin/python3 scripts/run_secure_irq_demos.py --out $(IRQ_DEMO_OUT)/performance
irq-demo-analyze:
	/usr/bin/python3 scripts/analyze_secure_irq_demos.py $(IRQ_DEMO_OUT)/performance --out $(IRQ_DEMO_ANALYSIS) --no-plots

# Positive-path paper experiments. Each stage requires a fresh output directory.
IRQ_PAPER_OUT ?= $(BUILD_DIR)/irq-paper/$(shell date -u +%Y%m%dT%H%M%S)-$(shell bash -c 'echo $$$$')
IRQ_PAPER_BUILD ?= $(BUILD_DIR)/irq-paper-build
IRQ_PAPER_INPUT ?= $(IRQ_PAPER_OUT)
.PHONY: irq-paper-build irq-paper-demo irq-paper-config-check irq-paper-bench irq-paper-report irq-paper-all
irq-paper-build irq-paper-demo irq-paper-config-check irq-paper-bench irq-paper-report irq-paper-all:
	/usr/bin/python3 scripts/irq_paper.py $(patsubst irq-paper-%,%,$@) --out "$(IRQ_PAPER_OUT)" --build-dir "$(IRQ_PAPER_BUILD)" --input "$(IRQ_PAPER_INPUT)" --jobs $(NPROC)
