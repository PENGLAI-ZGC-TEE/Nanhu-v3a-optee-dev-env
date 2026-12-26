"""Build an isolated OP-TEE trace from the exact v2 model source snapshot."""
import shutil
import subprocess as sp
from pathlib import Path
from paper_v2.build import ROOT, edit, put, sha
from paper_v2.collect import profile

HERE = Path(__file__).resolve().parent
DEFAULT = ROOT/'build/paper-security-v2/model01'


def build(out, base=DEFAULT):
    profiles = {g: profile(base, g) for g in ('baseline', 'hardened')}
    out.mkdir(parents=True)
    src = out/'optee'
    shutil.copytree(base/'optee', src, symlinks=True)
    tee = src/'core/tee'
    shutil.copy(HERE/'trace.h', tee/'e9_trace.h')
    call = 'res = tee_ta_invoke_command(&err_orig, s, NSAPP_IDENTITY,'
    edit(tee/'entry_std.c', [
        ('static void entry_invoke_command(', '''#include "e9_trace.h"
volatile uint64_t e9[E9_ROWS + 1][7];

static void entry_invoke_command('''),
        (call, '''volatile uint64_t *row = e9_current();

    row[1] = row[2] = row[4] = row[5] = row[6] = 0;
    row[0] = read_time();
    '''+call),
        ('TEE_TIMEOUT_INFINITE, arg->func, &param);', '''TEE_TIMEOUT_INFINITE, arg->func, &param);
    row[3] = read_time();
    e9[0][0]++;''')])
    changes = []
    for kind, name in enumerate(('hash_final', 'cipher_update', 'cipher_final'), 1):
        args = ('unsigned long state, const void *chunk, size_t chunk_size, '
                'void *hash, uint64_t *hash_len' if kind == 1 else
                'unsigned long state, const void *src, size_t src_len, '
                'void *dst, uint64_t *dst_len')
        params = 'chunk, chunk_size, hash, hash_len' if kind == 1 else 'src, src_len, dst, dst_len'
        length = 'chunk_size' if kind == 1 else 'src_len'
        pre = '#include "e9_trace.h"\n' if kind == 1 else ''
        changes.append(('TEE_Result syscall_'+name+'(',pre+f'''static TEE_Result e9_{name}({args});

TEE_Result syscall_{name}({args})
{{
    e9_begin({kind}, {length});
    return e9_end(e9_{name}(state, {params}));
}}

static TEE_Result e9_{name}('''))
    edit(tee/'tee_svc_cryp.c',changes)
    target = out/'tee-build'
    command = ['make','-C',str(src),'O='+str(target),'-j12','ARCH=riscv','PLATFORM=nanhu',
               'CFG_NANHU_IRQ_SECURITY_TEST=y','CROSS_COMPILE=riscv64-linux-gnu-']
    put(out/'compile.json',dict(command=command,files={f.name:sha(f) for f in
        [tee/'entry_std.c',tee/'tee_svc_cryp.c',tee/'e9_trace.h']}))
    with (out/'build.log').open('w') as log:
        sp.run(command,check=True,stdout=log,stderr=sp.STDOUT)
    syms = sp.check_output(['riscv64-linux-gnu-nm', target/'core/tee.elf'],text=True)
    symbols = {s.split()[-1]:int(s.split()[0],16) for s in syms.splitlines()
               if s.endswith((' e9',' paper_v2'))}
    image = target/'core/tee.bin'
    for group,m in profiles.items():
        m['snapshot'] = symbols['paper_v2']
        m['trace'] = symbols['e9']
        m['images']['tee'] = dict(path=str(image.relative_to(ROOT)),sha256=sha(image))
        (out/group).mkdir()
        put(out/group/'manifest.json',m)
