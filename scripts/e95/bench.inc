/* Test-only callbacks on a realized single-hart device, before guest execution. */
static uint64_t bench_ns(clockid_t id)
{
    struct timespec ts;
    if (clock_gettime(id, &ts)) {
        abort();
    }
    return ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}

static void bench_batch(SiFivePLICState *p, int arm, int scenario, int n)
{
    uint32_t (*volatile pick)(SiFivePLICState *, uint32_t) =
        arm ? sifive_plic_claimed : ref_claimed;
    void (*volatile pulse)(void *, int, int) =
        arm ? sifive_plic_irq_request : ref_irq_request;
    uint64_t (*volatile read_cb)(void *, hwaddr, unsigned) =
        arm ? sifive_plic_read : ref_read;
    void (*volatile write_cb)(void *, hwaddr, uint64_t, unsigned) =
        arm ? sifive_plic_write : ref_write;
    const int irq = 45, ctx = 1;
    hwaddr addr = p->context_base + p->context_stride + 4;
    uint64_t cpu, wall, errors = 0;
    int i;

    sifive_plic_reset(DEVICE(p));
    g_assert(p->num_addrs == 2 && p->num_sources > irq && qemu_get_cpu(0));
    g_assert(p->addr_config[ctx].mode == PLICMode_S && !plic_world_state(p, ctx));
    p->source_priority[irq] = 1;
    p->enable[p->bitfield_words + irq / 32] = 1u << (irq % 32);
    if (scenario == 1) {
        sifive_plic_set_pending(p, irq, true);
    }
    wall = bench_ns(CLOCK_MONOTONIC_RAW);
    cpu = bench_ns(CLOCK_THREAD_CPUTIME_ID);
    if (scenario == 2) {
        for (i = 0; i < n; i++) {
            uint64_t got;
            pulse(p, irq, 1);
            pulse(p, irq, 0);
            got = read_cb(p, addr, 4);
            errors += got != irq;
            write_cb(p, addr, got, 4);
        }
    } else {
        for (i = 0; i < n; i++) {
            errors += pick(p, ctx) != (scenario ? irq : 0);
        }
    }
    cpu = bench_ns(CLOCK_THREAD_CPUTIME_ID) - cpu;
    wall = bench_ns(CLOCK_MONOTONIC_RAW) - wall;
    for (i = 0; i < p->bitfield_words; i++) {
        uint32_t expected = scenario == 1 && i == irq / 32 ? 1u << (irq % 32) : 0;
        errors += p->pending[i] != expected || p->claimed[i] != 0;
    }
    if (errors || p->irq_track[ctx].in_service) {
        abort();
    }
    if (n > 10000) {
        printf("E95 %d %d %d %" PRIu64 " %" PRIu64 "\n", scenario, arm, n, cpu, wall);
    }
}

static void bench_run(SiFivePLICState *p)
{
    int i, j, start = atoi(g_getenv("E95_START"));
    int first = atoi(g_getenv("E95_FIRST"));
    int control = atoi(g_getenv("E95_CONTROL"));

    for (i = 0; i < 3; i++) {
        int scenario = (i + start) % 3;
        for (j = 0; j < 2; j++) {
            bench_batch(p, control ? 0 : (first ^ j), scenario, 10000);
            bench_batch(p, control ? 0 : (first ^ j), scenario, 200000);
        }
    }
    exit(0);
}
