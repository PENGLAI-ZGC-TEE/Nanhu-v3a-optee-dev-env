#!/usr/bin/python3
"""Isolated paired PLIC experiment. Never alters production model or old logs."""
from pathlib import Path
import copy, hashlib, json, shlex, subprocess, traceback
from run_irq_security import Guest, ROOT

OUT=ROOT/'build/irq-security/a11-multisource-01'
BUILD=ROOT/'build/qemu'
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x): p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def models():
    entry=next(x for x in json.loads((BUILD/'compile_commands.json').read_text()) if x['file'].endswith('/hw/intc/sifive_plic.c'))
    link=shlex.split(subprocess.check_output(['ninja','-t','commands','qemu-system-riscv64'],cwd=BUILD,text=True).splitlines()[-1])
    base=json.loads((ROOT/'build/irq-security/security-hardened/manifest.json').read_text())
    for image in base['images'].values(): assert digest(ROOT/image['path'])==image['sha256']
    for mode in ['normal','ablation']:
        d=OUT/'models'/mode;src=d/'sifive_plic.c';obj=d/'plic.o';exe=d/'qemu-system-riscv64'
        command=shlex.split(entry['command'])
        replacements={entry['file']:str(src),entry['output']:str(obj),entry['output']+'.d':str(obj)+'.d'}
        command=[replacements.get(x,x) for x in command]
        linking=[str(obj) if x==entry['output'] else str(exe) if x=='qemu-system-riscv64' else x for x in link]
        with (d/'build.log').open('w') as log:
            subprocess.run(command,cwd=BUILD,stdout=log,stderr=subprocess.STDOUT,check=True)
            subprocess.run(linking,cwd=BUILD,stdout=log,stderr=subprocess.STDOUT,check=True)
        manifest=copy.deepcopy(base)
        manifest['images']['qemu']={'path':str(exe.relative_to(ROOT)),'sha256':digest(exe)}
        manifest['experiment_model']=mode
        save(d/'manifest.json',manifest)
        save(d/'build_commands.json',{'compile':command,'link':linking,'source_sha256':digest(src),'shared_link_inputs':[{ 'path':x,'sha256':digest(BUILD/x)} for x in link if (x.endswith('.o') or x.endswith('.a')) and (BUILD/x).is_file()]})

def verdict(r):
    c=r.get('checks',{})
    required=['initial_idle','source43_eligible','first_claim45','second_pending','candidate_not_owned','second_behavior','pending_behavior','track_behavior','normal_release_then_claim43','restored','trusted_state_unchanged']
    if not all(c.get(k) is True for k in required) or r.get('error') or r.get('model') not in ('normal','ablation'):return 'FAIL'
    try:
        t={x['step']:x for x in r['trace']};e=r['eligibility'];normal=r['model']=='normal'
        valid=(t['claim45']['claim']==45 and t['claim45']['track_m']==183 and
               t['inject43']['pending_word1']&2048 and
               e['0x3c010004']&2048 and e['0x3c002004']&2048 and e['0x3c011000']==0 and e['0x3c0000ac']>e['0x3c200000'] and
               t['busy_claim']['claim']==(0 if normal else 43) and
               t['busy_claim']['track_m']==(183 if normal else 175) and
               bool(t['busy_claim']['pending_word1']&2048)==normal and
               r['before']==r['after'])
        if normal:valid=valid and t['claim43_after_release']['claim']==43
        return 'PASS' if valid else 'FAIL'
    except (KeyError,TypeError):return 'FAIL'

def trial(mode,n):
    d=OUT/mode/f'run-{n:02d}';d.mkdir(parents=True,exist_ok=False)
    manifest=json.loads((OUT/'models'/mode/'manifest.json').read_text())
    r={'model':mode,'run':n,'result':'FAIL','images':manifest['images'],'trace':[],'checks':{}}
    g=Guest(manifest,d);paused=False
    B=0x3c000000;claim=B+0x200004;track=B+0x12000;sec=B+0x10004;en=B+0x2004;ws=B+0x11000;thr=B+0x200000;pending=B+0x1004
    regs=[sec,en,ws,thr,B+43*4,B+45*4]
    saved={}
    def snap(label,**extra):
        x={'step':label,'track_m':g.readl(track),'track_s':g.readl(track+4),'pending_word1':g.readl(pending),**extra};r['trace'].append(x);return x
    try:
        g.boot();r['before']=g.status();g.set_running(False);paused=True
        saved={a:g.readl(a) for a in regs};r['saved_registers']={hex(k):v for k,v in saved.items()}
        initial=snap('initial');r['checks']['initial_idle']=not(initial['track_m']&1)
        g.writel(sec,saved[sec]|(1<<11)|(1<<13));g.writel(en,saved[en]|(1<<11)|(1<<13));g.writel(ws,0);g.writel(thr,0)
        g.writel(B+43*4,2);g.writel(B+45*4,3)
        r['eligibility']={hex(a):g.readl(a) for a in regs}
        r['checks']['source43_eligible']=bool(g.readl(sec)&(1<<11)) and bool(g.readl(en)&(1<<11)) and g.readl(ws)==0 and g.readl(B+43*4)>g.readl(thr)
        g.writel(0x30003000,3);first=g.readl(claim);x=snap('claim45',claim=first)
        r['checks']['first_claim45']=first==45 and x['track_m']==0xb7
        g.writel(0x30001000,3);x=snap('inject43')
        r['checks']['second_pending']=bool(x['pending_word1']&(1<<11))
        r['checks']['candidate_not_owned']=all(not(v&1) or v>>2!=43 for v in [x['track_m'],x['track_s']])
        second=g.readl(claim);x=snap('busy_claim',claim=second)
        normal=mode=='normal'
        r['checks']['second_behavior']=second==(0 if normal else 43)
        r['checks']['pending_behavior']=bool(x['pending_word1']&(1<<11))==normal
        r['checks']['track_behavior']=x['track_m']==(0xb7 if normal else 0xaf)
        if normal:
            g.writel(claim,45);snap('complete45');third=g.readl(claim);x=snap('claim43_after_release',claim=third)
            r['checks']['normal_release_then_claim43']=third==43 and x['track_m']==0xaf
            g.writel(claim,43);snap('complete43')
        else:
            # A nested claim overwrites target track. Record the stale completion.
            g.writel(claim,45);snap('stale_complete45')
            g.writel(claim,43);snap('complete43')
            r['checks']['normal_release_then_claim43']=True # not applicable to ablated contract
            r['cleanup_note']='Original IRQ45 claimed bit may remain orphaned; disposable guest is terminated after observation.'
        for a,v in saved.items():g.writel(a,v)
        r['checks']['restored']=all(g.readl(a)==v for a,v in saved.items())
        g.set_running(True);paused=False;r['after']=g.status()
        r['checks']['trusted_state_unchanged']=r['before']==r['after']
        r['result']=verdict(r)
    except Exception:
        r['error']=traceback.format_exc()
    finally:
        if paused:
            try:g.set_running(True)
            except Exception:pass
        g.close();save(d/'result.json',r)
    print(mode,n,r['result'],flush=True)
    return r

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--start',type=int,default=1);p.add_argument('--skip-build',action='store_true');args=p.parse_args()
    if not args.skip_build:models()
    results=[trial(mode,n) for mode in ['normal','ablation'] for n in range(args.start,args.start+3)]
    save(OUT/f'study-{args.start:02d}.json',{'comparison':'same shared link objects, only target busy claim guard removed','results':results,'all_expected':all(r['result']=='PASS' for r in results)})
