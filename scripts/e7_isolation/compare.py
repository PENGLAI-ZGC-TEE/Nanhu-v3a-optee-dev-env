"""Recompute signed observations, including zero-dose variation and scheduler data."""
import csv,json,sys
from pathlib import Path
from statistics import median
from math import isclose
import numpy as np

d=Path(sys.argv[1]).resolve()
prev=Path(__file__).resolve().parents[2]/'build/retest1231'
runs=[prev,d]
cases={'2001':'SHA-1','2002':'SHA-256','2011':'AES-128-ECB','2012':'AES-256-CBC','AES-GCM':'AES-128-GCM','HMAC-SHA256':'HMAC-SHA256'}
doses=[200,400,800,1000]
doc=['# 南湖 E7 主机选核复测','']
def js(p):
    return json.loads(p.read_text())
def rows(p):
    with p.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def save(name,data):
    with (d/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)
def table(header,items):
    doc.extend(['','|'+header+'|','|'+'---|'*(header.count('|')+1)])
    doc.extend('|'+'|'.join(map(str,x))+'|' for x in items)
    doc.append('')
def pct(a,b):
    return (float(b)/float(a)-1)*100
def extract(root):
    p=root/'e73'
    pairs=rows(p/'pairs.csv')
    audit=rows(p/'audit.csv')
    assert len(pairs)==72 and len(audit)==24
    assert sum(int(v['ree']) for v in audit)==172800 and not sum(int(v['tee']) for v in audit)
    aligned=rows(p/'host_alignment.csv')
    assert len(aligned)==720
    lookup={(r['boot'],r['arm'],r['case'],r['dose'],r['us']):r for r in aligned}
    def field(x,k):
        return lookup[x['boot'],k if k in ('B','S') else 'S',x['case'],'0' if k in ('B','S') else k[3:],x[k]]
    result=[]
    for x in pairs:
        for k in 'BS':
            assert median(float(x[f'{k}_zero{i}_us']) for i in range(1,4))==float(x[k])
        metrics=[('加固',0,'B','S')]+[(lab,n,k,'IRQ'+str(n)) for lab,k in [('混入','S'),('总计','B')] for n in doses]
        for lab,n,k,t in metrics:
            v=pct(x[k],x[t])
            if lab!='总计':
                assert isclose(v,float(x['D'+str(n) if n else 'B2']),abs_tol=1e-9)
            a,b=field(x,k),field(x,t)
            result.append(dict(run=root.name,boot=x['boot'],case=x['case'],metric=lab,dose=n,vcpu=a['vcpu'],ref_us=x[k],test_us=x[t],pct=v,ref_busy=a['sibling_busy_pct'],test_busy=b['sibling_busy_pct']))
    z=[float(t['sibling_busy_pct']) for t in aligned if t['dose']=='0' and t['samples']!='0']
    h=[float(t['sibling_busy_pct']) for t in aligned if t['samples']!='0']
    m=[r['pct'] for r in result if r['metric']=='混入']
    def spread(k):
        vals=[[float(t[f'{k}_zero{i}_us']) for i in range(1,4)] for t in pairs]
        return median((max(v)-min(v))*100/median(v) for v in vals)
    return result,[len(h),f'{median(h):.2f}%',f'{np.percentile(h,95):.2f}%',f'{sum(x>=20 for x in z)}/{len(z)}',f'{spread("B"):.3f}%',f'{spread("S"):.3f}%',f'{sum(x>5 for x in m)}/288',f'{min(m):+.2f}% ～ {max(m):+.2f}%']
def business():
    plan=js(d/'cores.json')
    old,new=[js(p/'e73/plan.json') for p in runs]
    assert new['pins']==plan['pins']*2
    assert {k for k in old if old[k]!=new[k]}=={'pins'}
    w1,w2=[js(p/'e73/waves.json') for p in runs]
    assert {k for k in w1 if w1[k]!=w2[k]}=={'pins'}
    doc.append('## 资源安排与口径\n')
    doc.append(f"比较 build/retest1231 和本次独立运行。原方案已将各线程绑在不同物理核。本次新增 30 秒双线程负载预采样，按两线程合计占用的均值、第 3 高值与 0.2 倍峰值之和排序。选取同一 NUMA 节点中得分最低的 18 个物理核，优先把前六个分配给 vCPU。只使用每核一个逻辑 CPU。节点为 {plan['node']}，监测程序在 CPU {plan['monitor']}。无全机独占权限，其他用户和内核活动仍可占用同核线程。")
    table('组|I/O|vCPU|驱动|vCPU 的同核线程',[[i,*row,plan['sibling'][str(row[1])]] for i,row in enumerate(plan['pins'])])
    doc.append('两轮计划仅绑定编号不同。QEMU 默认时钟、镜像哈希、六组并发、两轮顺序及原生 xtest 统计一致。每次实验 24 次启动，720 批，每批 5000 次正式调用，172800 次 IRQ45 均在普通域。SHA-256 为 4 KiB，其他业务为 1 KiB。各系统每项业务三批零注入均值取中位数，再按启动配对计算百分比，最后取 12 对的中位数。加固和总计以原始系统为分母，混入以本次增强零注入为分母。四档共享参照，288 个配对点不等于 288 次独立启动。全量保留正负差。')
    a,b=map(extract,runs)
    data=a[0]+b[0]
    save('signed.csv',data)
    save('negative.csv',[t for t in data if t['pct']<0])
    table('指标|上轮|本轮',zip(['宿主采样对齐批数','同核忙碌率中位数','同核忙碌率 P95','零注入时同核忙碌率 ≥20%','原始零注入相对极差中位数','增强零注入相对极差中位数','混入超过 +5%','混入范围'],a[1],b[1]))
    doc.append('相对极差为三批零注入的最大值减最小值后除以中位数。同核负载按与每批业务窗口对齐的 1 秒采样估计。前后两轮发生在不同时间，不能把变化全部归因于选核。')
    metrics=[('加固',0)]+[('混入',n) for n in doses]+[('总计',n) for n in doses]
    def values(r,l,n,c=None):
        return [t['pct'] for t in r[0] if t['metric']==l and t['dose']==n and (c is None or t['case']==c)]
    counts=[]
    for l,n in metrics:
        x,y=[values(v,l,n) for v in (a,b)]
        assert len(x)==len(y)==72
        counts.append([l+str(n or ''),sum(v<0 for v in x),sum(v<0 for v in y),f'{min(y):+.2f}%',f'{max(y):+.2f}%'])
    table('每行 72 个配对点|上轮负差|本轮负差|本轮最小|本轮最大',counts)
    for lab,r in [('上轮',a),('本轮',b)]:
        bad=[t for t in r[0] if t['metric']=='混入' and t['pct']<0]
        doc.append(f"{lab}混入负差 {len(bad)}/288（{len(bad)/2.88:.2f}%），涉及 {len(set(t['boot'] for t in bad))}/12 次增强启动，{len(set((t['boot'],t['case']) for t in bad))}/72 个业务参照。\n")
    detail=[]
    display=[]
    for case,name in cases.items():
        line=[name]
        for l,n in metrics:
            x,y=[values(v,l,n,case) for v in (a,b)]
            assert len(x)==len(y)==12
            detail.append(dict(case=case,name=name,metric=l,dose=n,previous=median(x),current=median(y),delta_pp=median(y)-median(x),old_negative=sum(t<0 for t in x),new_negative=sum(t<0 for t in y)))
            if l!='总计' or n==1000:
                line.append(f'{median(x):.2f} → {median(y):.2f}')
        display.append(line)
    save('comparison.csv',detail)
    table('开销 % 上轮 → 本轮|加固|混入 200|混入 400|混入 800|混入 1000|总计 1000',display)

def paths():
    doc.append('## E7.2 中断路径\n')
    p=d/'e72'
    pin=js(p/'pins.json')
    old,new=[js(r/'e72/count01/plan.json') for r in runs]
    assert new['pins']==[pin[k] for k in ('io','vcpu','driver')]
    assert {k for k in old if old[k]!=new[k]}=={'pins'}
    for group in ['B','S']:
        assert js(p/'ordinary'/group/'manifest.json')==js(prev/'e72/ordinary'/group/'manifest.json')
    for folder,expected in [('ordinary',16),('E8-latency',10),('count01',8)]:
        files=list((p/folder).glob('*/raw.json'))
        assert len(files)==expected
        for f in files:
            r=js(f)
            assert r.get('pins',r.get('affinity'))==r['last']=={k:[pin[k]] for k in ('io','vcpu','driver')}
            if folder=='E8-latency':
                assert js(prev/'e72'/folder/f.parent.name/'raw.json')['model']==r['model']
    doc.append(f"业务实验结束后重新预采样，固定使用 I/O {pin['io']}、vCPU {pin['vcpu']}、驱动 {pin['driver']}，对应同核线程 {pin['siblings']}。34 次启动均核对测量前后的绑定。上轮安全中断时延实验允许在两个逻辑 CPU 间调度，本轮将三类线程分别绑定，时延边界和预热数量不变。")
    items=[]
    for world in ('0','1'):
        for key in ('median','p95','p99'):
            x,y=[float(next(t for t in rows(r/'e72/results/latency.csv') if t['stage']=='total' and t['world']==world)[key]) for r in runs]
            items.append([('普通域' if world=='0' else '可信域')+' IRQ45 '+key+' μs',f'{x:.3f}',f'{y:.3f}',f'{pct(x,y):+.2f}%'])
    for path in ['h-REE45','h-TEE45','h-REE44','h-TEE44']:
        x,y=[float(next(t for t in rows(r/'e72/results/count_summary.csv') if t['path']==path)['p50']) for r in runs]
        items.append([path+' 指令 P50',x,y,f'{pct(x,y):+.2f}%'])
    table('指标|上轮|本轮|相对变化',items)
    ordinary=[]
    for r in runs:
        a=rows(r/'e72/results/ordinary.csv')
        for j in range(8):
            x,y=[median(float(t['total']) for t in a if t['block']==str(j) and t['group']==k) for k in 'BS']
            ordinary.append(dict(run=r.name,boot=j,base_us=x,test_us=y,pct=pct(x,y)))
        z=[t['pct'] for t in ordinary[-8:]]
        assert isclose(median(z),float(rows(r/'e72/results/ordinary_summary.csv')[0]['pct']),abs_tol=1e-9)
        doc.append(('上轮' if r==prev else '本轮')+f'普通 IRQ44 配对变化中位数 {median(z):+.3f}%，负差 {sum(v<0 for v in z)}/8，范围 {min(z):+.2f}% 至 {max(z):+.2f}%。\n')
    save('ordinary.csv',ordinary)
    table('本轮编号|原始 μs|增强 μs|变化',[[v['boot'],f"{v['base_us']:.2f}",f"{v['test_us']:.2f}",f"{v['pct']:+.2f}%"] for v in ordinary[-8:]])

def sensitivity():
    doc.append('## IRQ45 对线程调度的敏感性')
    doc.append('主实验结束后另跑 10 次启动，各域去掉预热后分别保留 2000 次。补测保留本轮选出的 vCPU 与 I/O 两个物理核，让 QEMU、驱动线程共同在这两颗逻辑 CPU 间调度，恢复上轮共享双核的安排。补测与主实验分开统计。分段中位数按各自样本计算，不直接相加。')
    items=[]
    for name,folder in [('上轮共享双核',prev/'e72/results'),('本轮分核',d/'e72/results'),('本轮共享双核',d/'mask_check')]:
        data=rows(folder/'samples.csv')
        for world in ('0','1'):
            a=[t for t in data if t['warmup']=='0' and t['world']==world]
            assert len(a)==2000
            total=[float(t['total']) for t in a]
            resp=[float(t['response']) for t in a]
            service=[x-y for x,y in zip(total,resp)]
            items.append([name,('普通域' if world=='0' else '可信域'),*[f'{n:.2f}' for n in [median(resp),median(service),median(total),np.percentile(total,95),np.percentile(total,99)]]])
    table('方案|发生位置|触发至陷入 P50|陷入至返回 P50|总体 P50|总体 P95|总体 P99',items)
    doc.append('单位为 μs。补测仍在共享主机上按时间先后执行，反映不同线程布局下的结果差异，不能分离唤醒、调度、核心选择与主机背景活动各自的贡献。')

if __name__=='__main__':
    business()
    if '--business-only' not in sys.argv:
        paths()
        if (d/'mask_check/latency.csv').exists():
            sensitivity()
    if (d/'notes.md').exists():
        doc.append((d/'notes.md').read_text())
    (d/'report.md').write_text('\n'.join(doc))
