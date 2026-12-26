/* Single hart experiment only. No guest register or PLIC writes. */
#include "qemu/timer.h"
#include "qemu/log.h"
#include "target/riscv/cpu.h"

typedef struct {
    uint64_t t0, t1, t2, t5, gpr[32], pc, satp, sie, priv, ws, sec;
    unsigned irq, phase;
} SampleV2;
extern SampleV2 paper_sample[2];
extern uint64_t paper_pulse;
static inline uint64_t paper_clock(void)
{
    return qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL) / 100;
}
static inline void paper_trap(CPURISCVState *env, unsigned cause)
{
    if (cause != 9 && cause != 11) {
        return;
    }
    SampleV2 *p = &paper_sample[cause == 9];
    if (p->phase >= 2) {
        return;
    }
    p->t1 = paper_clock();
    p->t0 = qatomic_read(&paper_pulse);
    memcpy(p->gpr, env->gpr, sizeof(p->gpr));
    p->pc = env->pc;
    p->priv = env->priv;
    p->satp = env->satp;
    p->sie = env->mstatus & MSTATUS_SIE;
    p->phase = 1;
}
static inline void paper_return(CPURISCVState *env, uint64_t pc, unsigned ctx)
{
    SampleV2 *p = &paper_sample[ctx];
    static bool sampled;
    if (p->phase != 3) {
        return;
    }
    uint64_t t6 = paper_clock();
    unsigned mask = 0;
    for (int i = 1; i < 32; i++) {
        if (p->gpr[i] != env->gpr[i]) {
            mask |= 1u << i;
        }
    }
    qemu_log_mask(LOG_GUEST_ERROR,
        "PV2 %u %u %lu %lu %lu %lu %lu %lu %lu %u %d %d %d %d\n",
        p->irq, ctx, p->ws, p->sec, p->t0, p->t1, p->t2, p->t5, t6, mask,
        p->pc == pc, p->priv == env->priv, p->satp == env->satp,
        p->sie == (env->mstatus & MSTATUS_SIE));
    if (!sampled && !ctx && !p->ws) {
        for (int i = 0; i < 16; i++) {
            qemu_log_mask(LOG_GUEST_ERROR, "PV2PMP %d %lu %lu %u\n", i,
                env->pmp_state.addr[i].sa, env->pmp_state.addr[i].ea,
                env->pmp_state.pmp[i].cfg_reg);
        }
        sampled = true;
    }
    p->phase = 0;
}
