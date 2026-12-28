set -eu
D=$(cd "$(dirname "$0")" && pwd)
make opensbi-jump NPROC=8 dtb_file="$PWD/build/paper-security-v2/model01/hardened/nanhu.dtb" opensbi_builddir="$D/fw" platform-cflags-y=-DNANHU_PMP_BATCH
