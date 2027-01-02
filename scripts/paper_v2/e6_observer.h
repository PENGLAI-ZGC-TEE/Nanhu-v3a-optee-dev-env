#include "qemu/log.h"
/* E6, RV64 single hart. This file extends the existing PV2 observer in the
 * out-of-tree measurement binary only. Layout offsets pinned to fw_jump. */
#include "exec/cpu-common.h"
#include "hw/intc/sifive_plic.h"
#include "e6_symbols.h"
typedef struct {
    uint64_t csr[10], bad, pmp[16][4], ws, owner, ree, tee, active, claimed;
    uint64_t pending, source, count, msg, size, high;
    uint8_t page[4096];
} E6State;
extern SiFivePLICState *e6_device;
extern E6State e6_start[2];
extern bool e6_relay_seen;

static inline uint64_t e6_word(uint64_t addr)
{
    uint64_t x = 0;
    if (addr >= 0x80000000ULL && addr <= 0x27ffffff8ULL) {
        cpu_physical_memory_read(addr, &x, sizeof(x));
    }
    return le64_to_cpu(x);
}
static inline void e6_read(CPURISCVState *env, E6State *a, int ctx)
{
    static const int csrs[] = {CSR_SSTATUS, CSR_SIE, CSR_STVEC, CSR_SSCRATCH,
        CSR_SEPC, CSR_SCAUSE, CSR_STVAL, CSR_SATP, CSR_SCOUNTEREN, CSR_SENVCFG};
    a->bad = 0;
    for (int i = 0; i < 10; i++) {
        target_ulong v = 0;
        if (riscv_csrrw_debug(env, csrs[i], &v, 0, 0) != RISCV_EXCP_NONE) {
            a->bad |= 1u << i;
        }
        a->csr[i] = v;
    }
    for (int i = 0; i < 16; i++) {
        a->pmp[i][0] = env->pmp_state.pmp[i].cfg_reg;
        a->pmp[i][1] = env->pmp_state.pmp[i].addr_reg;
        a->pmp[i][2] = env->pmp_state.addr[i].sa;
        a->pmp[i][3] = env->pmp_state.addr[i].ea;
    }
    a->ws = env->ws_csr & 1;
    a->ree = e6_word(E6_udomain);
    a->tee = e6_word(E6_tdomain);
    a->owner = e6_word(e6_word(E6_hartindex_to_scratch_table) +
                       e6_word(E6_domain_hart_ptr_offset));
    a->active = e6_device->irq_track[0].in_service |
                (e6_device->irq_track[1].in_service << 1);
    a->claimed = (e6_device->claimed[1] >> 12) & 3;
    a->pending = e6_word(E6_sec_irq_records + 16) >> 32;
    a->source = (uint32_t)e6_word(E6_sec_irq_records);
    a->count = e6_word(E6_sec_irq_records + 24);
    if (!ctx) {
        uint64_t idx = e6_word(E6_dmspriv + 16);
        uint64_t table = idx < 32 ? e6_word(a->ree + 16 + 8 * idx) : 0;
        uint64_t ms = e6_word(table);
        a->size = e6_word(ms + 8);
        a->msg = e6_word(ms + 16);
        a->high = e6_word(ms + 24);
        if (a->size == sizeof(a->page) && !a->high && a->msg >= 0x80000000ULL &&
            a->msg <= 0x27ffff000ULL && !(a->msg & 4095)) {
            cpu_physical_memory_read(a->msg, a->page, sizeof(a->page));
        } else {
            a->bad |= 1024;
        }
    }
}
static inline void e6_emit(const char *name, E6State *a)
{
    GString *s = g_string_new(name);
#define E6_VAL(v) g_string_append_printf(s, " %" PRIx64, (uint64_t)(v))
    E6_VAL(a->bad); E6_VAL(a->ws); E6_VAL(a->owner); E6_VAL(a->ree); E6_VAL(a->tee);
    E6_VAL(a->active); E6_VAL(a->claimed); E6_VAL(a->pending);
    E6_VAL(a->source); E6_VAL(a->count); E6_VAL(a->size); E6_VAL(a->msg);
    for (int i = 0; i < 10; i++) {
        E6_VAL(a->csr[i]);
    }
    for (int i = 0; i < 16; i++) {
        for (int j = 0; j < 4; j++) {
            E6_VAL(a->pmp[i][j]);
        }
    }
#undef E6_VAL
    qemu_log_mask(LOG_GUEST_ERROR, "%s\n", s->str);
    g_string_free(s, true);
}
static inline void e6_return(CPURISCVState *env, int ctx, int phase)
{
    E6State b = {0};
    if (phase == 2 && !ctx && !e6_relay_seen) {
        e6_relay_seen = true;
        e6_read(env, &b, ctx);
        e6_emit("E6MID", &b);
        qemu_log_mask(LOG_GUEST_ERROR, "E6ARGS %lu %lu\n", env->gpr[10], env->gpr[11]);
    } else if (phase == 3) {
        E6State *a = &e6_start[ctx];
        e6_read(env, &b, ctx);
        e6_emit("E6IN", a);
        e6_emit("E6OUT", &b);
        qemu_log_mask(LOG_GUEST_ERROR, "E6PAGE %d\n",
                      ctx ? -1 : !memcmp(a->page, b.page, sizeof(b.page)));
    }
}
