"""Two live, single-hart demonstrations, with assertions from guest and PLIC traces."""
import argparse
import hashlib
import json
import re
import struct
import time
from datetime import datetime
from pathlib import Path

import demo_build as policy
from e9.collect import Trace
from irqbench import pta
from irqbench.audit import same_call
from paper_v2.build import ROOT, put, sha
from paper_v2.collect import FIELDS, profile
from run_irq_security import Guest


def check(ok, error):
    if not ok:
        raise ValueError(error)


def log_events(path):
    log = (path/'qemu.log').read_text()
    return [dict(zip(FIELDS, map(int, s.split()), strict=True))
            for s in re.findall('^PV2 (.+)$', log, re.M)]


def verify(path, expected):
    events = log_events(path)
    calls = re.findall(r'plic-tee (claim|complete): ctx=(\d) hart=0 mode=(.) irq=(4[45]) sec=(\d) ws=(\d)',
                       (path/'qemu.log').read_text())
    ops = []
    for e,(irq,ctx,ws) in zip(events,expected,strict=True):
        sec = int(irq==45)
        check([e[k] for k in ('irq','ctx','ws','sec')]==[irq,ctx,ws,sec], '领取路径错误')
        check([e[k] for k in ('gpr','pc','privilege','satp','sie')]==[0,1,1,1,1], '返回上下文异常')
        ts = [e[k] for k in ('t0','t1','t2','t5','t6')]
        check(ts==sorted(ts), '事件时间顺序异常')
        ops.extend((action,str(ctx),'S' if ctx else 'M',str(irq),str(sec),str(ws))
                   for action in ('claim','complete'))
    check(calls==ops,'Claim / Complete 未配对')
    serial = (path/'serial.log').read_text()
    check('Kernel panic' not in serial and 'hwirq=45' not in serial,'Linux 日志异常')
    if any(e['irq']==44 for e in events):
        check(re.findall(r'\[ree-plic\] (claim|eoi) cpu=0 hwirq=44\b',serial)==['claim','eoi'],
              'Linux IRQ44 领取或结束记录异常')
    put(path/'events.json',events)
    return events


def credential(path, say, pause):
    path.mkdir()
    m=profile(policy.OUT,'hardened')
    check(m['client']==sha(policy.CLIENT),'客户端已变更，请重建演示镜像')
    put(path/'model.json',m)
    g=Guest(m,path)
    try:
        g.boot()
        c=g.child
        c.sendline('credential_show; echo __DEMO_RC__$?')
        for step in range(4):
            if step:
                c.expect(fr'OBSERVE_READY {step}\r')
                pause(['', '观察无额外中断', '发送普通 IRQ44', '发送安全 IRQ45'][step])
                if step==1:
                    time.sleep(.1)
                else:
                    g.inject(42+step,1)
                    if step==2:
                        c.expect(r'\[ree-plic\] eoi cpu=0 hwirq=44',timeout=5)
                    deadline=time.monotonic()+5
                    while len(log_events(path))<step-1:
                        check(time.monotonic()<deadline,'等待中断返回超时')
                        time.sleep(.005)
                c.sendline('')
            c.expect(fr'POLICY step={step} events=(\d+) revoked=(\d+) nonzero=(\d+) access=(0x[0-9a-f]+) errors=(\d+)')
            values=[int(v,0) for v in c.match.groups()]
            alarm=step==3
            check(values==([1,1,0,0xffff0001,0] if alarm else [0,0,32,0,0]),'受保护操作结果异常')
            check(len(log_events(path))==max(0,step-1),'额外中断或遗漏')
            label=['初始状态','无额外中断','普通 IRQ44','安全 IRQ45'][step]
            say(f"  {label}   {'拒绝 0xffff0001' if alarm else '允许'}   凭据非零字节 {values[2]}/32")
        c.expect(r'__DEMO_RC__(\d+)')
        check(int(c.match[1])==0,'客户端自检失败')
    finally:
        g.close()
    events=verify(path,[(44,1,0),(45,0,0)])
    say('  IRQ44  S 上下文  WS=0  → Linux 领取并完成')
    say('  IRQ45  M 上下文  WS=0  → OpenSBI → OP-TEE 撤销 → REE 恢复')
    say('  PASS   同一会话中仅安全告警撤销测试凭据')
    return events


def compute(path, say):
    path.mkdir()
    model=pta.MODEL
    m=profile(model,'hardened')
    put(path/'model.json',m)
    ref=hashlib.sha256(bytes(1024)).hexdigest()
    info=json.loads((model/'compile.json').read_text())
    check(info['reference']==ref and info['source']==sha(model/'optee/core/pta/nanhu_irq_security.c'),
          '可信计算参考或源文件不一致')
    g=Trace(m,path)
    progress=[]
    try:
        g.boot()
        before=g.status()
        check(before['workloads']==before['events']==0,'需要全新启动')
        say('  任务   SHA-256 · 1 KiB 全零输入 × 2048 次，逐次校验')
        g.begin()
        deadline=time.monotonic()+5
        for seq in range(1,9):
            target=seq*224
            while (done:=g.counter())<target:
                check(time.monotonic()<deadline,'计算进度超时')
                time.sleep(.0004)
            check(done<2048,'进度点已过')
            g.inject(45,seq)
            progress.append(done)
            say(f'  进度   {done:4d}/2048   触发安全 IRQ45  #{seq}')
        end=g.end()
        check(g.counter()==2048 and end['events']==end['last_sequence']==8 and
              end['workloads']==1 and before['digest']==end['digest'] and
              not any(end[k] for k in ('workload_errors','memory_errors','unexpected_events','ns_interrupts')),
              '可信侧验证失败')
        windows=[]
        for j in range(0,2048,128):
            data=g.qtest(f'read {g.trace+16*(1+j):#x} 2048').split()[1]
            windows.extend(struct.iter_unpack('<QQ',bytes.fromhex(data[2:])))
        put(path/'trace.json',dict(progress=progress,windows=windows,before=before,after=end,reference=ref))
    finally:
        g.close()
    events=verify(path,[(45,1,1)]*8)
    prev=end['workload_start_tick']
    check(len(windows)==2048,'计算窗口数错误')
    for start,finish in windows:
        check(prev<=start<finish<=end['workload_end_tick'],'计算窗口时间异常')
        prev=finish
    starts=[s for s,_ in windows]
    check(all(starts[0]<=p['t0']<=p['t6']<=windows[-1][1] for p in events),'超出任务窗口')
    same=sum(same_call(windows,starts,p) for p in events)
    check(same>0,'未覆盖同一次密码调用内的陷入与返回')
    say(f'  IRQ45  S 上下文  WS=1  → OP-TEE 直接领取并完成 8/8')
    say(f'  恢复   {same}/8 次在同一次密码调用内陷入并返回，8/8 次上下文检查通过')
    example=next(p for p in events if same_call(windows,starts,p))
    index=next(i for i,(start,end_tick) in enumerate(windows) if start<=example['t1']<end_tick)
    start,finish=windows[index]
    say(f"  实例   第 {index+1} 次调用  开始 {start} ≤ 陷入 {example['t1']} ≤ 返回 {example['t6']} < 结束 {finish}  (tick)")
    say(f'  参考   {ref}')
    say('  PASS   2048/2048 次摘要一致，计算错误 0')
    return same


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,default=ROOT/'build/showcase'/datetime.now().strftime('run-%Y%m%d-%H%M%S'))
    parser.add_argument('--step',action='store_true',help='在每个演示场景前等待回车')
    args=parser.parse_args()
    def pause(label):
        if args.step:
            input(f'  按回车继续  ·  {label} ')
    out=args.out.resolve()
    out.mkdir(parents=True)
    with (out/'show.txt').open('w') as stream:
        def say(line):
            print(line,flush=True)
            print(line,file=stream,flush=True)
        try:
            if not policy.OUT.exists():
                policy.build()
            if not pta.MODEL.exists():
                pta.build_secure(pta.MODEL)
            say('演示一   告警前后，同一测试凭据还能使用吗？')
            credential(out/'credential',say,pause)
            pause('进入可信计算演示')
            say('\n演示二   可信计算被中断后，结果仍然正确吗？')
            same=compute(out/'sha256',say)
            put(out/'result.json',dict(status='PASS',same_call=same,checked=2048))
            say(f'\n记录   {out}')
        except Exception as exc:
            put(out/'result.json',dict(status='FAIL',reason=str(exc)))
            say('FAIL   '+str(exc))
            raise


if __name__=='__main__':
    main()
