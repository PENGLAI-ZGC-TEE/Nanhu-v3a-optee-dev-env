"""Build a separate single-hart dynamic instruction counter. No guest changes."""
import json
import shlex
import subprocess as sp
from pathlib import Path
from paper_v2.build import ROOT, sha, put, edit

MODEL=ROOT/'build/paper-security-v2/model01'
COUNT=ROOT/'build/irqcost/counter'
TREE=ROOT/'build/qemu'


def build(out=COUNT):
    out.mkdir(parents=True)
    commands=json.loads((MODEL/'commands.json').read_text())['commands']
    link=commands[-1]
    header=out/'counter.h'
    header.write_text((ROOT/'scripts/paper_v2/observer.h').read_text())
    edit(header,[
        ('typedef struct {','extern uint64_t cost_insns[4];\ntypedef struct {\n    uint64_t counter[4];'),
        ('p->t1 = paper_clock();','p->t1 = paper_clock();\n    memcpy(p->counter, cost_insns, sizeof(p->counter));'),
        ('unsigned mask = 0;', '''qemu_log_mask(LOG_GUEST_ERROR,
        "COST %u %lu %lu %lu %lu %lu %lu\\n", p->irq, p->t1, t6,
        cost_insns[0]-p->counter[0], cost_insns[1]-p->counter[1],
        cost_insns[2]-p->counter[2], cost_insns[3]-p->counter[3]);
    unsigned mask = 0;''')])
    cmds=[]
    # Rebuild all consumers because SampleV2 now has a wider stride.
    for cmd in commands[:-1]:
        obj=cmd[cmd.index('-o')+1]
        new=str(out/Path(obj).name)
        link[link.index(obj)]=new
        cmds.append([{cmd[-1]:str(header),obj:new,obj+'.d':new+'.d'}.get(x,x) for x in cmd])
    entry,=[e for e in json.loads((TREE/'compile_commands.json').read_text())
            if e['file'].endswith('target/riscv/translate.c') and e['output'] in link]
    src=out/'translate.c'
    original=(TREE/entry['file']).resolve()
    src.write_text(original.read_text())
    edit(src,[('static void riscv_tr_translate_insn(','''/* One vCPU. Counter updates run in the generated code, not while translating.
 * ctx->priv comes from the translation block's architectural privilege flags. */
uint64_t cost_insns[4];
static void riscv_tr_translate_insn('''),
       ('    decode_opc(env, ctx, opcode16);','''    TCGv_ptr base = tcg_constant_ptr(&cost_insns[ctx->priv]);
    TCGv_i64 count = tcg_temp_new_i64();
    tcg_gen_ld_i64(count, base, 0);
    tcg_gen_addi_i64(count, count, 1);
    tcg_gen_st_i64(count, base, 0);
    decode_opc(env, ctx, opcode16);''')])
    obj=entry['output']
    new=str(out/'translate.o')
    link[link.index(obj)]=new
    repl={obj:new,obj+'.d':new+'.d',entry['file']:str(src)}
    cmds.append([repl.get(x,x) for x in shlex.split(entry['command'])]+['-I'+str(original.parent)])
    link[link.index('-o')+1]=str(out/'qemu')
    cmds.append(link)
    put(out/'commands.json',cmds)
    for c in cmds:
        sp.run(c,cwd=TREE,check=True)
    put(out/'hashes.json',{str(p.relative_to(ROOT)):sha(p) for p in
        [src,original,header,out/'qemu',MODEL/'sifive_plic.c',ROOT/'qemu/hw/intc/sifive_plic.c']})


if __name__=='__main__':
    build()
