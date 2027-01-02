#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
D="$(realpath -m "${1:-build/retest1231}")"
K="$D/kbuild"
mkdir -p "$K/arch/riscv" "$D/mod"
cmp build/linux-security/arch/riscv/boot/Image build/irq-security/security-hardened/images/linux
cp -a build/linux-security/{.config,include,scripts,Makefile,source} "$K/"
cp -a build/linux-security/arch/riscv/include "$K/arch/riscv/"
cp build/linux-security/vmlinux.symvers "$K/Module.symvers"
args=(-C linux ARCH=riscv CROSS_COMPILE=riscv64-linux-gnu- O="$K")
make "${args[@]}" -j2 modules_prepare
# Use the recorded build headers of the exact Image compared above.
cp build/linux-security/include/generated/utsrelease.h "$K/include/generated/"
cp build/linux-security/include/config/kernel.release "$K/include/config/"
cp scripts/e2_context/e2_context.c "$D/mod/"
echo 'obj-m := e2_context.o' > "$D/mod/Makefile"
make "${args[@]}" M="$D/mod" modules
riscv64-linux-gnu-strip -g "$D/mod/e2_context.ko"
sha256sum "$D/mod/e2_context.ko"
