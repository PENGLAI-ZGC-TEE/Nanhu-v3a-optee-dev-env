"""Human-readable and machine-readable stability reports from verified E7.3 data."""
from base64 import b64encode
import csv
from html import escape
from statistics import median

CASES = {'2001':'2001 SHA-1','2002':'2002 SHA-256','2011':'2011 AES-128-ECB',
         '2012':'2012 AES-256-CBC','AES-GCM':'AES-128-GCM','HMAC-SHA256':'HMAC-SHA256'}
DOSES = (0,50,100,200,400,800)


def rows(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(path):
    pairs = rows(path/'pairs.csv')
    audit = rows(path/'audit.csv')
    check(len(audit)==24 and sum(int(r['batches']) for r in audit)==792,'启动或批次数不完整')
    tee = sum(int(r['tee']) for r in audit)
    ree = sum(int(r['ree']) for r in audit)
    check(tee+ree==111600,'事件数不符')
    check(len(pairs)==72 and len({(r['case'],r['boot']) for r in pairs})==72,'配对记录不完整')
    cells = {}
    for file in ['B2.csv','D.csv']:
        for row in rows(path/file):
            key = row['case'],int(row.get('dose',0))
            case,d = key
            check(key not in cells and case in CASES and d in DOSES,'用例重复或档位不正确')
            check((file=='B2.csv')==(d==0),'文件和负载不匹配')
            group = [r for r in pairs if r['case']==case]
            check(len(group)==int(row['n'])==12,'配对数不符')
            x,y = ('S',f'IRQ{d}') if d else ('B','S')
            base,test = ([float(r[k]) for r in group] for k in (x,y))
            signed = [(b/a-1)*100 for a,b in zip(base,test)]
            calc = dict(base=median(base),test=median(test),pct=median(signed),
                        negative=sum(v<0 for v in signed))
            check(all(abs(float(row[k])-v)<1e-7 for k,v in calc.items()),f'{path.name} {key} 汇总与逐对记录不一致')
            cells[key] = dict(**calc,low=float(row['low']),high=float(row['high']))
    check(len(cells)==36,'缺少用例')
    info = dict(B_noise=median(abs(float(r['B_noise'])) for r in pairs),
                S_noise=median(abs(float(r['S_noise'])) for r in pairs),tee=tee,ree=ree)
    return cells,info


def comparisons(current, previous):
    data,info = load(current)
    old,oldinfo = load(previous) if previous else ({},None)
    output=[]
    for dose in DOSES:
        for case,label in CASES.items():
            now = data[case,dose]
            before = old.get((case,dose))
            output.append(dict(run=current.name,reference=previous.name if previous else '',
                               experiment='D' if dose else 'B2',case=case,name=label,irq=dose,
                               base_us=now['base'],test_us=now['test'],overhead_pct=now['pct'],
                               ci_low_pct=now['low'],ci_high_pct=now['high'],negative=now['negative'],n=12,
                               prior_base_us=before['base'] if before else '',
                               prior_test_us=before['test'] if before else '',
                               prior_pct=before['pct'] if before else '',
                               change_pp=now['pct']-before['pct'] if before else '',
                               base_drift_pct=100*(now['base']/before['base']-1) if before else '',
                               test_drift_pct=100*(now['test']/before['test']-1) if before else ''))
    return output,info,oldinfo


def summary(records, info, oldinfo):
    lines=['12 对启动 · 792 批 · 每批 5000 次正式调用 · 置信水平 95%',
           f"触发时位于 REE {info['ree']:,} 次，TEE {info['tee']:,} 次。"]
    for g in ('B','S'):
        old=f"{oldinfo[g+'_noise']:.3f}% → " if oldinfo else ''
        lines.append(f"{g} 零注入重复波动  {old}{info[g+'_noise']:.3f}%")
    for part in ['B2','D']:
        group=[r for r in records if r['experiment']==part]
        n=len(group)
        negative=sum(r['negative'] for r in group)
        cnt=sum(r['ci_high_pct']<5 for r in group)
        lines.append(f"{part}  负差 {negative}/{12*n}（{negative*100/(12*n):.2f}%），"
                     f"点估计为负 {sum(r['overhead_pct']<0 for r in group)}/{n}，"
                     f"区间全正 {sum(r['ci_low_pct']>0 for r in group)}/{n}，区间上限低于 5% {cnt}/{n}。")
        if oldinfo:
            extreme=max(group,key=lambda r:abs(r['change_pp']))
            label=extreme['name']+(f" {extreme['irq']} 次" if part=='D' else '')
            m=median(abs(r['change_pp']) for r in group)
            lines.append(f"{part}  开销变化绝对值中位数 {m:.3f} 个百分点，最大变化来自 {label}（{extreme['change_pp']:+.3f} 个百分点）。")
        if oldinfo:
            for k,arm in (('base_drift_pct','B' if part=='B2' else 'S'),
                          ('test_drift_pct','S' if part=='B2' else 'S-IRQ')):
                if arm=='S' and part=='D':
                    continue
                diffs=[r[k] for r in group]
                lines.append(f"{arm}  各项耗时跨轮相对变化范围 {min(diffs):+.3f}% 至 {max(diffs):+.3f}%。")
    return lines


def fields(r):
    return [r['name'],str(r['irq']),f"{r['base_us']:.2f}",f"{r['test_us']:.2f}",
            f"{r['overhead_pct']:+.3f}%",f"[{r['ci_low_pct']:+.3f}, {r['ci_high_pct']:+.3f}]",
            f"{r['negative']}/12",f"{r['prior_pct']:+.3f}%" if r['reference'] else '—',
            f"{r['change_pp']:+.3f}" if r['reference'] else '—']


def render(current, previous=None, save=False):
    records,info,oldinfo=comparisons(current,previous)
    lines=summary(records,info,oldinfo)
    title=f'E7.3  {current.name}'+(f'  对比  {previous.name}' if previous else '  单轮结果')
    print(title,*lines,sep='\n')
    html=['<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">',
          '<meta name="viewport" content="width=device-width,initial-scale=1">',
          '<title>'+escape(title)+'</title>',
          '''<style>body{font:16px/1.55 system-ui;color:#173653;background:#f4f7fa;margin:auto;max-width:1180px;padding:24px}
          h1,h2{line-height:1.24}article{background:white;padding:20px;margin:18px 0;border-radius:12px;overflow:auto}
          p{margin:6px 0}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}
          td,th{text-align:right;padding:7px;border-bottom:1px solid #dce6ec}th{background:#123f59;color:white}
          td:first-child,th:first-child{text-align:left}td:nth-child(5){font-weight:bold;color:#07625a}
          tr:nth-child(even){background:#f2f8f8}tr.warn td:nth-child(5){color:#9c4500}
          img{display:block;width:100%;margin:16px auto}small{color:#52677c}
          @media print{body{padding:0;font-size:10px}article{padding:0;overflow:visible}img{break-inside:avoid}}
          </style>''','<h1>'+escape(title)+'</h1><article>']
    html.extend('<p>'+escape(line)+'</p>' for line in lines)
    note=('耗时为各组跨启动中位数，开销先逐对计算再取中位数。变化为本轮减对照轮，单位为百分点。'
          '区间为逐项自举区间，未校正多重比较。B2 与 D 分母不同，不直接相加。')
    print(note)
    html.append('<small>'+note+'</small></article>')
    for part,caption,base,test in [('B2','整体加固开销','B','S'),('D','中断额外开销','S','S-IRQ')]:
        heading=f'{part}  {caption}  ·  {test} 相对 {base}'
        header=['业务','IRQ 次数',base+' μs',test+' μs','开销','95% 区间 (%)','负差','对照轮开销','变化 (百分点)']
        print('\n'+heading)
        print(' | '.join(header))
        html.append('<article><h2>'+heading+'</h2><table><thead><tr>'+''.join('<th>'+v+'</th>' for v in header)+'</tr></thead><tbody>')
        for r in records:
            if r['experiment']!=part:
                continue
            items=fields(r)
            print('{:17} {:>4} {:>9} {:>9} {:>9} {:>19} {:>6} {:>9} {:>8}'.format(*items))
            style=' class="warn"' if r['ci_high_pct']>=5 or r['overhead_pct']<0 else ''
            html.append('<tr'+style+'>'+''.join('<td>'+escape(x)+'</td>' for x in items)+'</tr>')
        html.append('</tbody></table>')
        if previous:
            html.append(f'<details><summary>展开两轮 {base} 与 {test} 的实际耗时（μs）</summary>'
                        f'<table><thead><tr><th>业务</th><th>IRQ 次数</th><th>对照轮 {base}</th>'
                        f'<th>本轮 {base}</th><th>变化</th><th>对照轮 {test}</th>'
                        f'<th>本轮 {test}</th><th>变化</th></tr></thead><tbody>')
            for r in records:
                if r['experiment']==part:
                    html.append(('<tr><td>{name}</td><td>{irq}</td><td>{prior_base_us:.2f}</td>'
                                 '<td>{base_us:.2f}</td><td>{base_drift_pct:+.3f}%</td>'
                                 '<td>{prior_test_us:.2f}</td><td>{test_us:.2f}</td>'
                                 '<td>{test_drift_pct:+.3f}%</td></tr>').format(**r))
            html.append('</tbody></table></details>')
        if save:
            png=b64encode((current/(part+'.png')).read_bytes()).decode()
            html.append(f'<img alt="{caption}" src="data:image/png;base64,{png}">')
        html.append('</article>')
    if save:
        stem='performance'+('-vs-'+previous.name if previous else '')
        dest=current/(stem+'.csv')
        with dest.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]))
            w.writeheader()
            w.writerows(records)
        page=current/(stem+'.html')
        page.write_text('\n'.join(html+['</html>']),encoding='utf-8')
        print(f'\n完整报告  {page}\n逐项数据  {dest}')
