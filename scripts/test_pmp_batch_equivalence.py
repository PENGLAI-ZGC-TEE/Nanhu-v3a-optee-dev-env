"""Host-side comparison of the actual RV64 Nanhu packing and legacy PMP configuration.
Mock only the capability queries, CSR file and fence. Not a CPU model.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

SBI = Path(__file__).resolve().parents[1] / 'opensbi/lib/sbi'

MOCK = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#define __riscv_xlen 64
#define NANHU_PMP_BATCH
#define PMP_COUNT 16
#define PMP_SHIFT 2
#define PMP_A 24UL
#define PMP_A_NA4 16UL
#define PMP_A_NAPOT 24UL
#define PMP_L 128
#define PMP_R 1
#define PMP_W 2
#define PMP_X 4
#define SBI_OK 0
#define SBI_EINVAL -3
#define CSR_PMPCFG0 0
#define CSR_PMPCFG2 2
#define CSR_PMPADDR0 4
#define SBI_DOMAIN_MEMREGION_SU_READABLE 8
#define SBI_DOMAIN_MEMREGION_SU_WRITABLE 16
#define SBI_DOMAIN_MEMREGION_SU_EXECUTABLE 32
#define SBI_DOMAIN_MEMREGION_ENF_PERMISSIONS 64
struct sbi_domain_memregion {unsigned long base, order, flags;};
struct sbi_domain {struct sbi_domain_memregion regions[18];};
struct sbi_scratch {int count,gran,bits,smepmp,h,s;};
#define sbi_domain_for_each_memregion(d,r) for ((r)=(d)->regions;(r)->order;(r)++)
#define sbi_hart_pmp_count(s) ((s)->count)
#define sbi_hart_pmp_log2gran(s) ((s)->gran)
#define sbi_hart_pmp_addrbits(s) ((s)->bits)
#define sbi_hart_has_extension(s,e) ((s)->smepmp)
#define misa_extension(x) ((x)=='S' ? scratch->s : scratch->h)
static struct sbi_domain *current;
#define sbi_domain_thishart_ptr() current
#define sbi_printf(...) assert(0)
static unsigned long csr[20];
static unsigned writes, fences;
#define csr_read_num(n) csr[n]
#define csr_read(n) csr[n]
static void csr_write_num(int n, unsigned long v) {
    assert(n>=0 && n<20 && !fences); csr[n]=v; writes++;
}
#define csr_write(n,v) csr_write_num(n,v)
'''
RUN = r'''
static uint64_t seed=123;
static uint64_t rnd(void) { seed=seed*6364136223846793005ULL+1; return seed; }
int main(void) {
    struct sbi_scratch ok={16,2,54,0,0,1}, s;
    struct sbi_domain d;
    unsigned long expected[20], init[20];
    current=&d;
    const int rwx[]={0,1,3,4,5,7};
    for (int k=0;k<16000;k++) {
        int n=1+k%16;
        memset(&d,0,sizeof(d));
        for (int i=0;i<20;i++) init[i]=rnd()&0x7f7f7f7f7f7f7f7fUL;
        writes=fences=0;
        memcpy(csr,init,sizeof(csr));
        for(int i=0;i<16;i++) assert(!pmp_disable(i));
        for(int i=0;i<n;i++) {
            unsigned order=3+(rnd()>>32)%62;
            unsigned long base=order==64?0:(rnd()&((1UL<<56)-1))>>order<<order;
            int perm=rwx[(rnd()>>32)%6];
            d.regions[i]=(struct sbi_domain_memregion){base,order,perm<<3};
        }
        assert(!sbi_hart_oldpmp_configure(&ok,16,2,(1UL<<54)-1));
        memcpy(expected,csr,sizeof(csr));
        memcpy(csr,init,sizeof(csr));
        writes=fences=0;
        assert(nanhu_pmp_switch(&ok,&d));
        assert(fences==1 && writes==(unsigned)n+3+(n>8));
        assert(!memcmp(expected,csr,sizeof(csr)));
    }
    for (int i=0;i<13;i++) {
        s=ok;
        memset(&d,0,sizeof(d));
        memset(csr,0,sizeof(csr));
        for(int j=0;j<16;j++) d.regions[j].order=12;
        switch (i) {
            case 0:s.count=8;break;
            case 1:s.gran=3;break;
            case 2:s.bits=53;break;
            case 3:s.smepmp=1;break;
            case 4:s.h=1;break;
            case 5:s.s=0;break;
            case 6:csr[0]=128;break;
            case 7:csr[2]=128UL<<56;break;
            case 8:d.regions[15].flags=64;break;
            case 9:d.regions[15].order=2;break;
            case 10:d.regions[15].order=65;break;
            case 11:d.regions[15].base=1UL<<56;break;
            case 12:d.regions[16].order=12;break;
        }
        writes=fences=0;
        assert(!nanhu_pmp_switch(&s,&d));
        assert(writes==0 && fences==0);
    }
    puts("16000 encodings and 13 fallback cases passed");
}
'''

def function(path,signature):
    text=(SBI/path).read_text()
    start=text.index(signature)
    return text[start:text.index('\n}',start)+2]+'\n'

class PmpBatch(unittest.TestCase):
    def test_packing(self):
        fast=function('sbi_domain_context.c','static bool nanhu_pmp_switch(')
        fence='__asm__ __volatile__("sfence.vma" ::: "memory");'
        self.assertEqual(fast.count(fence),1)
        code=MOCK+function('riscv_asm.c','int pmp_disable(')+function('riscv_asm.c','int pmp_set(')
        code+=function('sbi_hart.c','static int sbi_hart_oldpmp_configure(')
        code+=fast.replace(fence,'fences++;')+RUN
        with tempfile.TemporaryDirectory() as tmp:
            exe=str(Path(tmp)/'compare')
            subprocess.run(['gcc','-O2','-Wall','-Werror','-fsanitize=undefined','-fsanitize-undefined-trap-on-error',
                            '-fno-sanitize-recover=all','-x','c','-','-o',exe],
                           input=code,text=True,check=True)
            subprocess.run([exe],check=True)

if __name__=='__main__':
    unittest.main()
