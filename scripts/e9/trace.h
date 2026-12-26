/* Single-hart, test-only OP-TEE trace. No arguments or crypto data exported.
 * e9[0][0] is the number of committed rows; only host qtest reads this buffer.
 * Each command can hold one measured crypto syscall (xtest -l 1). */
#include <riscv.h>
#define E9_ROWS 512
extern volatile uint64_t e9[E9_ROWS + 1][7];
static inline volatile uint64_t *e9_current(void)
{
    return e9[1 + e9[0][0] % E9_ROWS];
}
static inline void e9_begin(uint64_t kind, size_t length)
{
    volatile uint64_t *row = e9_current();

    row[4] = kind;
    row[5] = length;
    row[6]++;
    row[1] = read_time();
}
static inline TEE_Result e9_end(TEE_Result rc)
{
    e9_current()[2] = read_time();
    return rc;
}
