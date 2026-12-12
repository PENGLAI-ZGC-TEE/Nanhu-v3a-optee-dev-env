// SPDX-License-Identifier: BSD-2-Clause
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "tee_client_api.h"
#include "pta_nanhu_irq_security.h"

int main(int argc, char **argv)
{
	TEEC_UUID uuid = PTA_NANHU_IRQ_SECURITY_UUID;
	TEEC_Context ctx = {0};
	TEEC_Session session = {0};
	TEEC_Operation op = {0};
	struct irq_security_status status = {0};
	uint32_t origin = 0;
	TEEC_Result rc;
	if (argc != 2 || (strcmp(argv[1], "status") && strcmp(argv[1], "workload")))
		return 2;
	rc = TEEC_InitializeContext(NULL, &ctx);
	if (rc)
		return 1;
	rc = TEEC_OpenSession(&ctx, &session, &uuid, TEEC_LOGIN_PUBLIC,
			      NULL, NULL, &origin);
	if (rc)
		goto done;
	if (!strcmp(argv[1], "workload")) {
		op.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_INPUT, TEEC_NONE,
					       TEEC_NONE, TEEC_NONE);
		op.params[0].value.a = 100000000;
		puts("SECURITY_WORKLOAD_READY");
		fflush(stdout);
		rc = TEEC_InvokeCommand(&session, IRQ_SECURITY_WORKLOAD, &op, &origin);
		if (rc)
			goto close;
	}
	memset(&op, 0, sizeof(op));
	op.paramTypes = TEEC_PARAM_TYPES(TEEC_MEMREF_TEMP_OUTPUT, TEEC_NONE,
				       TEEC_NONE, TEEC_NONE);
	op.params[0].tmpref.buffer = &status;
	op.params[0].tmpref.size = sizeof(status);
	rc = TEEC_InvokeCommand(&session, IRQ_SECURITY_STATUS, &op, &origin);
	if (!rc)
		printf("SECURITY_STATUS {\"abi\":%u,\"events\":%u,\"last_sequence\":%u,"
		       "\"digest\":%u,\"memory_errors\":%u,\"unexpected_events\":%u,"
		       "\"workload_errors\":%u,\"workloads\":%u,\"last_handler_tick\":%" PRIu64 ","
		       "\"workload_start_tick\":%" PRIu64 ",\"workload_end_tick\":%" PRIu64 ","
		       "\"ns_interrupts\":%u}\n",
		       status.abi, status.events, status.last_sequence, status.digest,
		       status.memory_errors, status.unexpected_events,
		       status.workload_errors, status.workloads, status.last_handler_tick,
		       status.workload_start_tick, status.workload_end_tick, status.ns_interrupts);
close:
	TEEC_CloseSession(&session);
done:
	TEEC_FinalizeContext(&ctx);
	if (rc)
		fprintf(stderr, "SECURITY_ERROR rc=%#x origin=%u\n", rc, origin);
	return rc ? 1 : 0;
}
