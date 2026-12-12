#!/usr/bin/env python3
"""Validate raw guest evidence and produce reproducible latency tables/figures.

Only plotting needs matplotlib; validation/statistics use the Python stdlib.
Quantiles use linear interpolation (equivalent to NumPy's default method).
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import statistics as st
import zlib
from secure_irq_log import parse_sample, quantile

p = argparse.ArgumentParser()
p.add_argument('input', type=Path)
p.add_argument('--out', type=Path, required=True)
p.add_argument('--warmup', type=int, default=8)
p.add_argument('--no-plots', action='store_true')
a = p.parse_args()
if a.out.exists() and any(a.out.iterdir()):
    p.error('output directory must be empty to preserve previous evidence')
meta = json.loads((a.input/'manifest.json').read_text())
assert meta['result'] == 'PASS' and not meta['smoke'] and not meta.get('boundary')
assert not meta['icount'], 'Instruction-count clock must be analyzed separately'
assert 0 <= a.warmup < meta['samples']
a.out.mkdir(parents=True, exist_ok=True)
rows, runs, calibrations, pairs, results = [], [], [], [], []
console_interleaving = []
metrics = ['response_us','work_us','return_us','total_us','monitor_entry_us','relay_us']

def dump(name, data):
    with (a.out/name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)

for i,run in enumerate(meta['runs'], 1):
    assert run['exit_code'] == 0
    path = a.input/f'{i:02}_{run["id"]}.log'
    log = path.read_text()
    match = re.search(r'CALIBRATION tick_delta=(\d+) monotonic_ns=(\d+) timebase_hz=(\d+)',log)
    assert match
    ticks,ns,hz = map(int,match.groups())
    assert hz == meta['timebase_hz'] == 10000000
    ratio = ticks*100/ns
    assert 0.98 < ratio < 1.02, (run['id'],ratio)
    calibrations.append({'run':run['id'],'tick_delta':ticks,'monotonic_ns':ns,'ratio':ratio})
    for index,tick in re.findall(r'CLOCK_PAIR,(\d+),(\d+)',log):
        pairs.append({'run':run['id'],'index':int(index),'ticks':int(tick),'us':int(tick)/10})
    result = dict(re.findall(r'(\w+)=(\S+)',re.search(r'DEMO_RESULT[^\n]*',log).group()))
    assert result['result']=='OK' and result['errors']==result['secure_errors']=='0'
    assert int(result['events']) == int(result['expected']) == meta['samples']
    mode = result['mode']; size = int(result['bytes'])
    assert result['credential_before']=='1'
    if mode == 'ree':
        assert result['credential_after']=='0' and result['erased_bytes']=='32'
        assert 'PROTECTED_USE before=allowed after=denied status=0xffff0001' in log
    else:
        assert mode=='tee' and result['credential_after']=='1' and result['erased_bytes']=='0'
        assert result['background_ok']=='1'
        bg = 7
        for k in range(meta['samples']):
            for j in range(128):
                bg = (bg*6364136223846793005+k+j+1)&((1<<64)-1)
        assert int(result['background'])==int(result['reference'])==bg
        assert 'PROTECTED_USE before=allowed after=allowed status=0' in log
    results.append({'run':run['id'], **result})
    batch = []
    for line_number,line in enumerate(log.splitlines(), 1):
        if not re.match(r'SAMPLE,(ree|tee),',line): continue
        m,values,suffix = parse_sample(line, f'{path}:{line_number}')
        b,index,t,monitor,h,w,resume,seq,crc,origin = values
        if suffix:
            console_interleaving.append({'run':run['id'], 'line':line_number,
                                         'index':index, 'console_message':suffix})
        assert m==mode and b==size and index==len(batch) and seq==index+1
        assert crc==zlib.crc32(bytes((seq*131+j*17+0x5a)&255 for j in range(b)))
        assert origin==(1 if mode=='ree' else 2) and t<=h<=w<=resume
        assert (t<=monitor<=h) if mode=='ree' else (monitor==0)
        d={'run':run['id'],'mode':mode,'bytes':size,'index':index,'warmup':int(index<a.warmup),
           'trigger_tick':t,'monitor_tick':monitor,'handler_tick':h,'work_done_tick':w,'resume_tick':resume,
           'sequence':seq,'checksum':crc,'origin':origin,
           'response_us':(h-t)/10,'work_us':(w-h)/10,'return_us':(resume-w)/10,'total_us':(resume-t)/10,
           'monitor_entry_us':(monitor-t)/10 if monitor else '', 'relay_us':(h-monitor)/10 if monitor else ''}
        assert math.isclose(d['total_us'],sum(d[k] for k in metrics[:3]))
        rows.append(d); batch.append(d)
    assert len(batch)==meta['samples']
    assert not any(x in log for x in ['[SBI-PLIC]','[TEE-PLIC]','[TEE-IRQ]']), 'Trace output contaminated run'
    for key in metrics:
        xs=[d[key] for d in batch if not d['warmup'] and d[key]!='']
        if xs:
            runs.append({'run':run['id'],'mode':mode,'bytes':size,'metric':key,'n':len(xs),
                         'mean':st.mean(xs),'median':st.median(xs),'p95':quantile(xs,.95),'max':max(xs)})
summary=[]
for size in sorted({r['bytes'] for r in rows}):
    for mode in ['ree','tee']:
        for key in metrics:
            xs=[r[key] for r in rows if r['bytes']==size and r['mode']==mode and not r['warmup'] and r[key]!='']
            if not xs: continue
            medians=[r['median'] for r in runs if (r['mode'],r['bytes'],r['metric'])==(mode,size,key)]
            assert len(medians)==meta['repeats']
            summary.append({'mode':mode,'bytes':size,'metric':key,'n':len(xs),'batches':len(medians),
                            'mean':st.mean(xs),'median':st.median(xs),'p95':quantile(xs,.95),
                            'p99':quantile(xs,.99),'min':min(xs),'max':max(xs),
                            'batch_median_min':min(medians),'batch_median_max':max(medians)})
assert len(meta['runs'])==meta['repeats']*len(set(r['bytes'] for r in rows))*2
for name,data in [('samples.csv',rows),('run_summaries.csv',runs),('summary.csv',summary),
                  ('calibration.csv',calibrations),('clock_pairs.csv',pairs),('correctness.csv',results)]:dump(name,data)
validation={'status':'PASS','raw_samples':len(rows),'warmup_discarded':sum(r['warmup'] for r in rows),
            'recovered_console_suffixes':console_interleaving,
            'analyzed_samples':sum(not r['warmup'] for r in rows),'warmup_per_run':a.warmup,
            'batches':len(meta['runs']),'timebase_hz':meta['timebase_hz'],
            'clock_calibration_ratio_min':min(x['ratio'] for x in calibrations),
            'clock_calibration_ratio_max':max(x['ratio'] for x in calibrations),
            'clock_pair_median_us':st.median(x['us'] for x in pairs),
            'clock_pair_p95_us':quantile([x['us'] for x in pairs],.95),
            'input_manifest_sha256':hashlib.sha256((a.input/'manifest.json').read_bytes()).hexdigest(),
            'quantile_method':'linear interpolation at (n-1)*q',
            'checks':['sequence and count','CRC32 independently via zlib','path origin','timestamp ordering',
                      'credential erasure and protected-operation refusal','TEE computation independently via Python',
                      'clock calibration','no IRQ trace output in benchmark runs']}
(a.out/'validation.json').write_text(json.dumps(validation,indent=2)+'\n')
print(json.dumps(validation,indent=2))
lookup={(r['mode'],r['bytes'],r['metric']):r for r in summary}
table=['| 数据量 / B | 路径 | 有效样本 | 响应中位数 / μs | 总时间中位数 / μs | 总时间 P95 / μs | 五批总时间中位数范围 / μs |',
       '|---:|:---|---:|---:|---:|---:|:---|']
for size in sorted({r['bytes'] for r in rows}):
    for mode in ['ree','tee']:
        r=lookup[mode,size,'total_us']; h=lookup[mode,size,'response_us']
        table.append(f"| {size} | {mode.upper()} | {r['n']} | {h['median']:.2f} | {r['median']:.2f} | {r['p95']:.2f} | {r['batch_median_min']:.2f}–{r['batch_median_max']:.2f} |")
(a.out/'table.md').write_text('\n'.join(table)+'\n')
if a.no_plots:raise SystemExit(0)
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none'})
colors={'ree':'#1769aa','tee':'#16836b'}
sizes=sorted({r['bytes'] for r in rows})
fig,axes=plt.subplots(1,2,figsize=(11,4.2),layout='constrained')
for ax,key,title in zip(axes,['response_us','total_us'],['Trigger to secure handler','Trigger to interrupted-task resume']):
    for mode in ['ree','tee']:
        ax.plot(sizes,[lookup[mode,b,key]['median'] for b in sizes],'-o',color=colors[mode],label=mode.upper()+' median')
        ax.plot(sizes,[lookup[mode,b,key]['p95'] for b in sizes],'--x',color=colors[mode],label=mode.upper()+' P95')
    ax.set(title=title,xlabel='Simulated payload (bytes)',ylabel='QEMU guest time (µs)',ylim=(0,None))
    ax.grid(alpha=.2);ax.legend(fontsize=8)
fig.suptitle('5 batches × 128 events per configuration; discard first 8 per batch',fontsize=11)
for ext in ['svg','png']:fig.savefig(a.out/f'latency_vs_payload.{ext}',dpi=180)
plt.close(fig)
fig,axes=plt.subplots(1,2,figsize=(11,4.2),layout='constrained')
keys=['response_us','work_us','return_us']; labels=['Response','Handler work','Return / completion']
bottom=[0.,0.]
for key,label,color in zip(keys,labels,['#4b83c3','#44ae92','#e4aa45']):
    values=[lookup[m,64,key]['mean'] for m in ['ree','tee']]
    axes[0].bar(['REE','TEE'],values,bottom=bottom,label=label,color=color)
    bottom=[b+v for b,v in zip(bottom,values)]
axes[0].set(title='64-byte event: additive mean breakdown',ylabel='QEMU guest time (µs)')
axes[0].legend(fontsize=8)
for mode in ['ree','tee']:
    xs=sorted(r['total_us'] for r in rows if r['mode']==mode and r['bytes']==64 and not r['warmup'])
    axes[1].step(xs,[(i+1)/len(xs) for i in range(len(xs))],where='post',label=mode.upper(),color=colors[mode])
axes[1].set(title='64-byte event: all retained total times',xlabel='QEMU guest time (µs, log scale)',ylabel='Cumulative fraction',xscale='log',ylim=(0,1.02))
axes[1].grid(alpha=.2);axes[1].legend()
for ext in ['svg','png']:fig.savefig(a.out/f'latency_breakdown_cdf.{ext}',dpi=180)
plt.close(fig)
