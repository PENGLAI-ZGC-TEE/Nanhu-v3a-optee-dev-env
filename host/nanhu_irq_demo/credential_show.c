// SPDX-License-Identifier: BSD-2-Clause
/* Keep the same demo credential across the three consecutive observations. */
#include <stdio.h>
#include <stdint.h>
#include "tee_client_api.h"
#include "pta_nanhu_irq_demo.h"

static TEEC_Session session;
static struct irq_demo_result result;

static TEEC_Result invoke(uint32_t cmd, TEEC_Operation *op)
{
    uint32_t origin = 0;
    return TEEC_InvokeCommand(&session, cmd, op, &origin);
}

static int observe(unsigned step)
{
    TEEC_Operation read = {0}, use = {0};
    int alarm = step == 3;
    TEEC_Result access;

    read.paramTypes = TEEC_PARAM_TYPES(TEEC_MEMREF_TEMP_OUTPUT, TEEC_NONE,
                                       TEEC_NONE, TEEC_NONE);
    read.params[0].tmpref.buffer = &result;
    read.params[0].tmpref.size = sizeof(result);
    if (invoke(IRQ_DEMO_READ, &read) || read.params[0].tmpref.size != sizeof(result))
        return 1;
    use.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_OUTPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
    access = invoke(IRQ_DEMO_USE, &use);
    printf("POLICY step=%u events=%u revoked=%u nonzero=%u access=0x%08x errors=%u\n",
           step, result.count, result.revoked, result.credential_nonzero, access, result.errors);
    if (result.abi != IRQ_DEMO_ABI || result.mode != IRQ_DEMO_REE ||
        result.errors || result.count != (unsigned)alarm ||
        result.revoked != (unsigned)alarm || result.credential_nonzero != (alarm ? 0u : 32u))
        return 1;
    if (alarm)
        return access != 0xffff0001U || result.samples[0].origin != IRQ_DEMO_REE ||
               result.samples[0].sequence != 1 || !result.samples[0].monitor;
    return access || use.params[0].value.a != IRQ_DEMO_PROTECTED_VALUE;
}

int main(void)
{
    TEEC_Context ctx = {0};
    TEEC_UUID uuid = PTA_NANHU_IRQ_DEMO_UUID;
    TEEC_Operation reset = {0};
    uint32_t origin = 0;
    int rc = 1;

    setvbuf(stdout, NULL, _IONBF, 0);
    if (TEEC_InitializeContext(NULL, &ctx))
        return 1;
    if (TEEC_OpenSession(&ctx, &session, &uuid, TEEC_LOGIN_PUBLIC, NULL, NULL, &origin))
        goto done;
    reset.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_INPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
    reset.params[0].value.a = IRQ_DEMO_REE;
    reset.params[0].value.b = 64;
    if (invoke(IRQ_DEMO_RESET, &reset))
        goto close;
    if (observe(0))
        goto stop;
    for (unsigned step = 1; step <= 3; step++) {
        printf("OBSERVE_READY %u\n", step);
        if (getchar() != '\n' || observe(step))
            goto stop;
    }
    rc = 0;
stop:
    if (invoke(IRQ_DEMO_STOP, NULL))
        rc = 1;
close:
    TEEC_CloseSession(&session);
done:
    TEEC_FinalizeContext(&ctx);
    return rc;
}
