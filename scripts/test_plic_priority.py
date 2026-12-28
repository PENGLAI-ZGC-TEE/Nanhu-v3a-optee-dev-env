"""Compile the actual Nanhu arbiter with a fixed hart instead of a QEMU CPU."""
import subprocess
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]/'qemu/hw/intc/sifive_plic.c'

STUB = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
typedef enum { PLICMode_M, PLICMode_S } PLICMode;
typedef struct {
    struct { PLICMode mode; } addr_config[1];
    struct { bool in_service; } irq_track[1];
    uint32_t enable[2], pending[2], claimed[2], sec_src[2];
    uint32_t target_priority[1], source_priority[64], ws;
    int bitfield_words, num_sources;
} SiFivePLICState;
static uint32_t plic_world_state(SiFivePLICState *p, uint32_t ctx) { return p->ws; }
"""

TEST = r"""
int main(void)
{
    SiFivePLICState p = { .bitfield_words = 2, .num_sources = 64 };
    const int id[] = { 12, 45 }; /* span both enable words */
    unsigned count = 0;
    for (int mode=0; mode<2; mode++)
    for (int ws=0; ws<2; ws++)
    for (int sec=0; sec<4; sec++)
    for (int th=0; th<8; th++)
    for (int a=0; a<8; a++)
    for (int b=0; b<8; b++)
    for (int state=0; state<=16; state++) {
        p.addr_config[0].mode = mode ? PLICMode_S : PLICMode_M;
        p.ws = ws;
        p.target_priority[0] = th;
        p.irq_track[0].in_service = state == 16;
        int score = 0, expected = 0;
        for (int i=0; i<2; i++) {
            unsigned bit = 1u << (id[i] % 32);
            int attr = (sec >> i) & 1, prio = i ? b : a;
            int status = (state >> (2*i)) & 3;
            p.sec_src[i] = attr ? bit : 0;
            p.enable[i] = status == 1 ? 0 : bit;
            p.pending[i] = status == 2 ? 0 : bit;
            p.claimed[i] = status == 3 ? bit : 0;
            p.source_priority[id[i]] = prio;
            /* Independent oracle: target S for TEE or ordinary, M otherwise. */
            int target = ws || !attr;
            int rank = attr * 8 + prio;
            if (state != 16 && !status && target == mode && prio > th && rank > score) {
                score = rank;
                expected = id[i];
            }
        }
        unsigned actual = sifive_plic_claimed(&p, 0);
        if (actual != expected) {
            fprintf(stderr, "mode=%d ws=%d sec=%d th=%d a=%d b=%d state=%d want=%d got=%u\\n",
                    mode, ws, sec, th, a, b, state, expected, actual);
            return 1;
        }
        count++;
    }
    printf("%u", count);
}
"""


class Arbitration(unittest.TestCase):
    def test_selection(self):
        src = SRC.read_text()
        sec = src[src.index('static uint32_t plic_sec_src('):src.index('static uint32_t plic_world_state(')]
        arb = src[src.index('static bool plic_irq_allowed('):src.index('static void sifive_plic_update(SiFivePLICState *plic)\n{')]
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'test'
            subprocess.run(['cc','-std=c11','-O2','-x','c','-o',exe,'-'],
                           input=STUB+sec+arb+TEST, text=True, check=True)
            self.assertEqual(int(subprocess.check_output([exe])), 139264)


if __name__ == '__main__':
    unittest.main()
