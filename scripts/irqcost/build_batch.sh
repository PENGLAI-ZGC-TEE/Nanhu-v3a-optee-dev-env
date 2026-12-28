set -eu
for g in hardened baseline; do
 flags=-DNANHU_PMP_BATCH
 if [ "$g" = baseline ]; then flags="$flags -DNANHU_SECURITY_BASELINE_TEST_ONLY"; fi
 make opensbi-jump NPROC=12 dtb_file="$PWD/build/paper-security-v2/model01/$g/nanhu.dtb" opensbi_builddir="$PWD/build/pmprun/$g" "platform-cflags-y=$flags" >build/pmprun/$g.log 2>&1 || { grep -E 'error:|Error' build/pmprun/$g.log|head; exit 1; }
done
