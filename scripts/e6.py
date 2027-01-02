"""Replayable E6 using the priority01 system and isolated QEMU observation."""
from pathlib import Path
import argparse, csv, json, subprocess, shutil
from concurrent.futures import ThreadPoolExecutor
from paper_v2 import build as b, collect as c, checks
from irq_paper_v2 import jobs
from paper_v2.build import ROOT,put,sha
SRC=ROOT/'scripts/paper_v2'
BASE=ROOT/'build/priority01/model'
def build(out):
    m=c.profile(BASE,'hardened')
    # Offsets in the measurement-only reader are for this specific RV64 image.
    fw=ROOT/m['images']['firmware']['path']
    if sha(fw)!='750a0b001e163d519ef451e03fc985fabc8ce248ab6375acdf3fd5f55148bfca':
        raise ValueError('unverified firmware layout')
    elf=fw.with_suffix('.elf')
    binfile=out/'compare.bin'
    subprocess.run(['riscv64-linux-gnu-objcopy','-O','binary',elf,binfile],check=True)
    if sha(binfile)!=sha(fw):raise ValueError('ELF mismatch')
    binfile.unlink()
    model=out/'model'
    (model/'hardened').mkdir(parents=True)
    syms={v[-1]:v[0] for l in subprocess.check_output(['nm',elf],text=True).splitlines() if len(v:=l.split())==3}
    keys='udomain tdomain domain_hart_ptr_offset hartindex_to_scratch_table sec_irq_records dmspriv'.split()
    (model/'e6_symbols.h').write_text(''.join(f'#define E6_{k} 0x{syms[k]}ULL\n' for k in keys))
    obs=(SRC/'observer.h').read_text()
    obs=(SRC/'e6_observer.h').read_text()+obs.replace('    p->phase = 1;', '    if (cause == 11) { e6_relay_seen = false; }\n    e6_read(env, &e6_start[cause == 9], cause == 9);\n    p->phase = 1;').replace('    if (p->phase != 3)', '    e6_return(env, ctx, p->phase);\n    if (p->phase != 3)')
    (model/'observer.h').write_text('#include "target/riscv/cpu.h"\n'+obs)
    # Recompile only the same four measured units, using the frozen link plan.
    cmds=json.loads((BASE/'commands.json').read_text())['commands']
    units=['bosc_nanhu.c','cpu_helper.c','sifive_plic.c','op_helper.c']
    for name in units:
        shutil.copy(BASE/name,model/name)
    with (model/'bosc_nanhu.c').open('a') as f:
        f.write('\nSiFivePLICState *e6_device;\nE6State e6_start[2];bool e6_relay_seen;\n')
    b.edit(model/'sifive_plic.c',[('    parse_hart_config(s);','    parse_hart_config(s);\n    e6_device = s;')])
    compiled=[]
    for cmd in cmds:
        cmd=[x.replace(str(BASE),str(model)).replace(str(SRC/'observer.h'),str(model/'observer.h')) for x in cmd]
        if cmd[cmd.index('-o')+1] not in [str(model/x)+'.o' for x in units]+[str(model/'qemu')]:raise ValueError('unexpected output')
        subprocess.run(cmd,cwd=ROOT/'build/qemu',check=True)
        compiled.append(cmd)
    put(model/'commands.json',dict(commands=compiled))
    m['images']['qemu']=dict(path=str((model/'qemu').relative_to(ROOT)),sha256=sha(model/'qemu'))
    put(model/'hardened/manifest.json',m)
def job(out,case,i):
    for tag,g,args in jobs(case,i):
        path=out/case/tag
        c.capture(out/'model',path,g,*args)
        checks.boot(path,json.loads((path/'raw.json').read_text()))
        print(case,i,'PV2 PASS',flush=True)

cases=('E1-routing','E4-integrity')
def run(out):
    out.mkdir(parents=True)
    build(out)
    with ThreadPoolExecutor(4) as pool:
        tasks=[pool.submit(job,out,name,i) for i in range(10) for name in cases]
        for t in tasks:t.result()

CSR='sstatus sie stvec sscratch sepc scause stval satp scounteren senvcfg'.split()
# Expected priority01 domain ranges, in hardware first-match order.
def layout(world):
    ranges=[(0x3c002000,128),(0x30003000,4096),(0x3c200000,4096),
            (0x3c010000,16384),(0x38000000,65536),(0x80040000,131072),
            (0x80000000,262144)]
    if not world:
        ranges.append((0x81000000,0x1000000))
    vals=[(31 if world and i<4 else 24,(base>>2)|(size//8-1),base,base+size-1)
          for i,(base,size) in enumerate(ranges)]
    vals.append((31,2**64-1,0,2**64-1))
    return vals

def validate(state,world,mid=False):
    errors=[]
    if len(state)!=86:raise ValueError('E6 snapshot length')
    bad,ws,owner,ree,tee,busy,claimed,pending,source,count,size,msg=state[:12]
    if bad:errors.append('read')
    if not (ws==world and ree and tee and ree!=tee and owner==(tee if world else ree)):
        errors.append('domain')
    if (busy,claimed,pending)!=((1,2,1) if mid else (0,0,0)):
        errors.append('ownership')
    if mid and source!=45:errors.append('irq')
    wanted=layout(world)
    for j in range(16):
        slot=state[22+4*j:26+4*j]
        if (j<len(wanted) and tuple(slot)!=wanted[j]) or (j>=len(wanted) and slot[0]):
            errors.append('pmp'+str(j))
    return errors

def verify_event(ev,snap):
    irq=ev['irq'];world=ev['ws']
    relay=(irq==45 and world==0)
    expected=(['E6MID','E6ARGS'] if relay else [])+['E6IN','E6OUT','E6PAGE']
    if list(snap)!=expected:raise ValueError(f'observation sequence {list(snap)}')
    a,b=snap['E6IN'],snap['E6OUT']
    errors=validate(a,world)+validate(b,world)
    if a[2:5]!=b[2:5]:errors.append('owner')
    if a[22:]!=b[22:]:errors.append('PMP_restore')
    if ev['gpr'] or not all(ev[k] for k in ('pc','privilege','satp','sie')):
        errors.append('cpu')
    changed=[]
    for j,key in enumerate(CSR,12):
        diff=a[j]^b[j]
        if diff:changed.append(key)
        if not relay:
            # Direct S traps update the cause and return state on entry.
            if key in ('sepc','scause','stval'):continue
            if key=='sstatus':
                if b[j]&0x120!=0x20:errors.append('sret')
                diff &= ~0x120
        if diff:errors.append(key)
    if relay:
        m=snap['E6MID']
        errors+=validate(m,1,True)
        if m[3:5]!=a[3:5] or m[19]==a[19]:errors.append('target')
        if snap['E6ARGS']!=[45,0x4e495251]:errors.append('args')
        if not (b[8]==45 and m[9]==b[9]==a[9]+1):errors.append('transaction')
        if not (a[10]==4096 and a[11] and a[10:12]==b[10:12]==m[10:12] and snap['E6PAGE']==[1]):
            errors.append('message_page')
    elif a[8:10]!=b[8:10] or snap['E6PAGE']!=[-1]:
        errors.append('unexpected_relay')
    return dict(irq=irq,world=world,ctx=ev['ctx'],relay=int(relay),
                gpr_mask=ev['gpr'],pc=ev['pc'],privilege=ev['privilege'],
                page=snap['E6PAGE'][0],changed=','.join(changed),errors=','.join(errors))

def replay(out):
    manifest=c.profile(out/'model','hardened')
    summary=[]
    for name in cases:
        for i in range(10):
            p=out/name/f'{i:02}'
            r=json.loads((p/'raw.json').read_text())
            if r['model']!=manifest:raise ValueError('model changed')
            checks.boot(p,r)
            events=r['raw'] if name==cases[0] else [x for row in r['raw'] for x in row['events']]
            obs=[];snap={}
            for line in (p/'qemu.log').read_text().splitlines():
                if line.startswith('E6'):
                    tag,*v=line.split()
                    if tag in snap:raise ValueError(f'duplicate {tag}')
                    snap[tag]=[int(x,10 if tag in ('E6ARGS','E6PAGE') else 16) for x in v]
                if line.startswith('PV2 '):
                    obs.append(snap);snap={}
            if snap:raise ValueError('unfinished measurement')
            for j,(ev,info) in enumerate(zip(events,obs,strict=True)):
                summary.append(dict(suite=name,boot=i,event=j,**verify_event(ev,info)))
    with (out/'E6.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=list(summary[0]))
        writer.writeheader();writer.writerows(summary)
    from collections import Counter
    counts=Counter((x['suite'],x['world'],x['irq']) for x in summary)
    expected={(cases[0],w,q):1000 for w in [0,1] for q in [44,45]}
    expected[cases[1],1,44]=1600
    errors=Counter(k for x in summary for k in x['errors'].split(',') if k)
    changes=Counter(k for x in summary if not x['relay'] for k in x['changed'].split(',') if k)
    ok=counts==expected and not errors
    result=dict(passed=ok,total=len(summary),relay=sum(x['relay'] for x in summary),
                errors=errors,direct_csr_changes=changes)
    put(out/'E6.json',result)
    report=['# E6 中断返回与跨域上下文完整性','',
            '判定结果为'+('通过。' if ok else '未通过。详见 E6.csv 的 errors 列。'),'',
            '|采集场景|到达域|中断源|返回记录|不符合判据|','|---|---|---|---:|---:|']
    for key,n in sorted(counts.items()):
        suite,w,irq=key
        failed=sum(bool(x['errors']) for x in summary if (x['suite'],x['world'],x['irq'])==key)
        report.append(f'|{suite}|{["REE","TEE"][w]}|IRQ{irq}|{n}|{failed}|')
    report+=['','数据来自同一套单 hart 安全优先模型下重新采集的 E1、E4 场景，各启动 10 次。跨域样本包含在总数内。','',
             '所有返回均核对整数寄存器、PC、特权级、监督态全局使能位、域归属、世界状态、16 个 PMP 槽及中断服务状态。PMP 检查启用项地址编码、范围和配置，并比较前后全部槽位。','',
             '普通域 IRQ45 对 sstatus、sie、stvec、sscratch、sepc、scause、stval、satp、scounteren、senvcfg 逐项比较。首次进入可信域时检查目标域、PMP、转发参数和未完成事务。恢复时核对原地址的 4 KiB MPXY 消息页逐字节一致及事务结束。','',
             'S 态直接处理的路径中，sepc、scause、stval 作为陷入输出记录，sstatus.SPP、SPIE 按 SRET 后的值判断，其余位和其余 CSR 比较。直接路径中观察到前后值不同的次数为 '+str(dict(changes))+'。','',
             '限定为本次镜像、顺序注入和观测边界。未检查浮点、向量、SIP、任意嵌套或切换中的瞬态写入。']
    (out/'E6.md').write_text('\n'.join(report)+'\n')
    print(result)
    if not ok:raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--replay',action='store_true')
    args=parser.parse_args()
    out=args.out.resolve()
    if not args.replay:run(out)
    replay(out)
