// SPDX-License-Identifier: BSD-2-Clause
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include "tee_client_api.h"
#include "pta_nanhu_irq_demo.h"

static uint64_t stamp(void)
{
 uint64_t t;
 __asm__ volatile("fence iorw, iorw\n\trdtime %0" : "=r"(t) :: "memory");
 return t;
}
static TEEC_Result call(TEEC_Session *s, uint32_t cmd, TEEC_Operation *op)
{
 uint32_t origin = 0;
 TEEC_Result r = TEEC_InvokeCommand(s, cmd, op, &origin);
 if (r)
  fprintf(stderr, "DEMO_ERROR cmd=%u res=%#x origin=%u\n", cmd, r, origin);
 return r;
}
static uint32_t checksum(uint32_t seq, uint32_t bytes)
{
 uint32_t c = UINT32_MAX, i, j;
 for (i = 0; i < bytes; i++) {
  c ^= (seq * 131 + i * 17 + 0x5a) & 255;
  for (j = 0; j < 8; j++)
   c = (c >> 1) ^ (0xedb88320U & (0U - (c & 1)));
 }
 return ~c;
}
static unsigned number(const char *s, unsigned max)
{
 char *end;
 unsigned long n;
 errno = 0;
 n = strtoul(s, &end, 10);
 if (errno || !*s || *end || n > max) {
  fprintf(stderr, "Invalid numeric argument: %s\n", s);
  exit(2);
 }
 return n;
}
int main(int argc, char **argv)
{
 TEEC_UUID uuid = PTA_NANHU_IRQ_DEMO_UUID;
 TEEC_Context ctx = {0};
 TEEC_Session sess = {0};
 TEEC_Operation op = {0};
 struct irq_demo_result *r = calloc(1, sizeof(*r));
 uint64_t start[IRQ_DEMO_MAX] = {0}, stop[IRQ_DEMO_MAX] = {0};
 uint64_t pair[32], before, after;
 uint32_t origin = 0, mode, n, bytes, i, errors = 0, credential_before = 0;
 int fd = -1, rc = 1, fixture;
 const char *label;
 void *mmio = MAP_FAILED;
 struct timespec a, b, delay = { .tv_sec = 0, .tv_nsec = 20000000 };
 if (argc < 2 || argc > 4 || (strcmp(argv[1], "ree") && strcmp(argv[1], "tee") && strcmp(argv[1], "ree-fixture"))) {
  fprintf(stderr, "Usage: %s ree|tee [events 1..256] [bytes 0..1024]\n", argv[0]);
  free(r);
  return 2;
 }
 fixture = !strcmp(argv[1], "ree-fixture");
 mode = strcmp(argv[1], "tee") ? IRQ_DEMO_REE : IRQ_DEMO_TEE;
 label = mode == IRQ_DEMO_REE ? "ree" : "tee";
 n = argc > 2 ? number(argv[2], IRQ_DEMO_MAX) : 64;
 bytes = argc > 3 ? number(argv[3], IRQ_DEMO_MAX_BYTES) : 64;
 if (!n || !r)
  goto out;
 if (fixture && n > 128) { free(r); return 2; }
 if (mode == IRQ_DEMO_REE && !fixture) {
  fd = open("/dev/mem", O_RDWR | O_SYNC);
  if (fd < 0) { perror("/dev/mem"); goto out; }
  mmio = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0x30003000);
  if (mmio == MAP_FAILED) { perror("mmap"); goto out; }
 }
 if (TEEC_InitializeContext(NULL, &ctx))
  goto out;
 if (TEEC_OpenSession(&ctx, &sess, &uuid, TEEC_LOGIN_PUBLIC, NULL, NULL, &origin))
  goto finalize;
 /* Calibration is outside measured IRQ intervals. Compare guest CLOCK_MONOTONIC
  * with rdtime; neither is a physical-hardware latency measurement in QEMU. */
 clock_gettime(CLOCK_MONOTONIC, &a); before = stamp();
 nanosleep(&delay, NULL);
 after = stamp(); clock_gettime(CLOCK_MONOTONIC, &b);
 for (i = 0; i < 32; i++) {
  uint64_t x = stamp();
  pair[i] = stamp() - x;
 }
 printf("CALIBRATION tick_delta=%" PRIu64 " monotonic_ns=%" PRIu64 " timebase_hz=10000000\n",
        after-before, (uint64_t)((b.tv_sec-a.tv_sec)*1000000000LL+b.tv_nsec-a.tv_nsec));
 for (i = 0; i < 32; i++)
  printf("CLOCK_PAIR,%u,%" PRIu64 "\n", i, pair[i]);
 op.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_INPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
 op.params[0].value.a = mode;
 op.params[0].value.b = bytes;
 if (call(&sess, IRQ_DEMO_RESET, &op)) goto close;
 memset(&op, 0, sizeof(op));
 op.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_OUTPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
 if (call(&sess, IRQ_DEMO_CREDENTIAL, &op)) goto stop;
 credential_before = op.params[0].value.a;
 if (call(&sess, IRQ_DEMO_USE, &op) ||
     op.params[0].value.a != IRQ_DEMO_PROTECTED_VALUE) goto stop;
 if (mode == IRQ_DEMO_REE) {
  for (i = 0; i < n; i++) {
   start[i] = stamp();
   if (fixture) {
    struct pollfd input = { .fd = STDIN_FILENO, .events = POLLIN };
    char ack;
    printf("FIXTURE_READY %u\n", i + 1);
    fflush(stdout);
    if (poll(&input, 1, 3000) != 1 || read(STDIN_FILENO, &ack, 1) != 1 || ack != '\n')
     goto stop;
   } else {
    *(volatile uint32_t *)mmio = ((i + 1) << 1) | 1;
   }
   __asm__ volatile("fence iorw, iorw" ::: "memory");
   stop[i] = stamp();
   if (fixture) {
    if (call(&sess, IRQ_DEMO_CREDENTIAL, &op) || op.params[0].value.b != i + 1)
     goto stop;
    printf("FIXTURE_ACK %u\n", i + 1);
    fflush(stdout);
   }
  }
 } else {
  memset(&op, 0, sizeof(op));
  op.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_INPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
  op.params[0].value.a = n;
  if (call(&sess, IRQ_DEMO_RUN, &op)) errors++;
 }
 memset(&op, 0, sizeof(op));
 op.paramTypes = TEEC_PARAM_TYPES(TEEC_MEMREF_TEMP_OUTPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
 op.params[0].tmpref.buffer = r;
 op.params[0].tmpref.size = sizeof(*r);
 if (call(&sess, IRQ_DEMO_READ, &op)) goto stop;
 if (r->abi != IRQ_DEMO_ABI || r->count != n || r->errors || r->mode != mode ||
     r->bytes != bytes || !credential_before) errors++;
 if (mode == IRQ_DEMO_REE && (!r->revoked || r->credential_nonzero)) errors++;
 if (mode == IRQ_DEMO_TEE && (!r->background_ok || r->revoked)) errors++;
 puts("SAMPLE,mode,bytes,index,trigger,monitor,handler,work_done,resume,sequence,checksum,origin");
 for (i = 0; i < r->count && i < IRQ_DEMO_MAX; i++) {
  struct irq_demo_sample *s = &r->samples[i];
  if (mode == IRQ_DEMO_REE) { s->trigger = start[i]; s->resume = stop[i]; }
  if (s->sequence != i+1 || s->checksum != checksum(i+1, bytes) ||
      s->origin != mode || s->handler < s->trigger || s->work_done < s->handler ||
      s->resume < s->work_done ||
      (mode == IRQ_DEMO_REE && (s->monitor < s->trigger || s->monitor > s->handler)))
   errors++;
  printf("SAMPLE,%s,%u,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%u,%u,%u\n",
         label,bytes,i,s->trigger,s->monitor,s->handler,s->work_done,s->resume,
         s->sequence,s->checksum,s->origin);
 }
 memset(&op, 0, sizeof(op));
 op.paramTypes = TEEC_PARAM_TYPES(TEEC_VALUE_OUTPUT, TEEC_NONE, TEEC_NONE, TEEC_NONE);
 if (call(&sess, IRQ_DEMO_CREDENTIAL, &op)) goto stop;
 if (op.params[0].value.a != (mode == IRQ_DEMO_TEE)) errors++;
 {
  TEEC_Result access;
  TEEC_Operation use = {0};
  use.paramTypes = op.paramTypes;
  access = TEEC_InvokeCommand(&sess, IRQ_DEMO_USE, &use, &origin);
  if (access != (mode == IRQ_DEMO_REE ? 0xffff0001U : TEEC_SUCCESS) ||
      (!access && use.params[0].value.a != IRQ_DEMO_PROTECTED_VALUE)) errors++;
  printf("PROTECTED_USE before=allowed after=%s status=%#x\n",
         access == 0xffff0001U ? "denied" : access ? "error" : "allowed", access);
 }
 printf("DEMO_RESULT mode=%s events=%u expected=%u bytes=%u errors=%u secure_errors=%u "
        "credential_before=%u credential_after=%u erased_bytes=%u background_ok=%u "
        "background=%" PRIu64 " reference=%" PRIu64 " result=%s\n",
        label,r->count,n,bytes,errors,r->errors,credential_before,op.params[0].value.a,
        32-r->credential_nonzero,r->background_ok,r->background,r->expected_background,
        errors ? "FAIL" : "OK");
 rc = errors ? 1 : 0;
stop:
 if (call(&sess, IRQ_DEMO_STOP, NULL)) rc=1;
close:
 TEEC_CloseSession(&sess);
finalize:
 TEEC_FinalizeContext(&ctx);
out:
 if (mmio != MAP_FAILED) munmap(mmio, 4096);
 if (fd >= 0) close(fd);
 free(r);
 return rc;
}
