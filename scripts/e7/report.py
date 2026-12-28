from pathlib import Path
import json,csv
from statistics import mean,median
from irqcost.report import paired
R=Path(__file__).resolve().parent
D=R/'results'
def rows(n):return list(csv.DictReader(open(D/(n+'.csv'))))
def table(head,body):
 return '|'+ '|'.join(head)+'|\n|'+'|'.join(['---']*len(head))+'|\n'+''.join('|'+'|'.join(map(str,b))+'|\n' for b in body)
def save(n,v):
 with (D/(n+'.csv')).open('w') as f:
  w=csv.DictWriter(f,fieldnames=list(v[0]));w.writeheader();w.writerows(v)
def pct(t):return f"{float(t['pct']):+.2f}% [{float(t['low']):.2f}, {float(t['high']):.2f}]"
def direction(t):
 lo,hi=float(t['low']),float(t['high'])
 if lo<=0<=hi:return '方向未确定'
 return '增加' if lo>0 else '减少'
def tab(n):
 body=[]
 for r in rows(n+'_summary'):
  name=r.get('case',r.get('algorithm'))
  if 'dose' in r:name+=' '+(r['dose']+' 次' if r['dose']!='0' else '零重复')
  body.append([name,r['n'],*[f"{float(r[k]):.2f}" for k in ['base','test','delta']],pct(r),r['positive'],direction(r)])
 return table(['项目','组数','参照 μs','测量 μs','配对差 μs','变化及 95% 区间','正差组数','区间判读'],body)
algorithms=['SHA256','AES-CBC']
pairs=[];noise=[];sens=[]
for alg in algorithms:
 for n in ['quiet1','quiet2']:
  v=rows(n+'_trials')
  for i in range(12):
   t=dict(algorithm=alg,run=n,block=i)
   for g in 'BS':
    x=[float(s['us']) for s in v if s['test']==alg and int(s['block'])==i and s['arm']==g]
    assert len(x)==4
    t[g]=mean(x)
    t[g+'early']=mean(x[:2])
    t[g+'late']=mean(x[2:])
   t['pct']=100*(t['S']/t['B']-1)
   pairs.append(t)
 sub=[t for t in pairs if t['algorithm']==alg]
 for g in 'BS':
  noise.append(dict(case=alg+' '+g,**paired([t[g+'early'] for t in sub],[t[g+'late'] for t in sub])))
 est=next(v for v in rows('pooled_summary') if v['case']==alg)
 assert abs(float(est['pct'])-median(t['pct'] for t in sub))<1e-8
 sens.append([alg,sum(t['pct']<0 for t in sub),*[f"{f(t['pct'] for t in sub):+.2f}%" for f in (min,max)],f"{float(est['loo_min']):+.2f}% 至 {float(est['loo_max']):+.2f}%"])
save('pairs',pairs);save('noise_summary',noise)
def lat(w):return next(t for t in rows('latency') if t['stage']=='total' and int(t['world'])==w)
def cnt(k):return next(t for t in rows('count_summary') if t['path']=='h-'+k+'45')
latency=table(['IRQ45 触发时所在域','有效次数','P50 μs','P95 μs','P99 μs','陷入至返回指令数中位数'],[[k,lat(w)['n'],*[f"{float(lat(w)[q]):.2f}" for q in ['median','p95','p99']],int(float(cnt(k)['p50']))] for w,k in enumerate(['REE','TEE'])])
o=rows('ordinary_summary')[0]
def trips(g):return len(json.loads((R/'probe'/g/'sample.json').read_text())['rows'])//2
def hist(k):return next(r for r in csv.DictReader(open(R.parent/'e7pmp/results/count_summary.csv')) if r['path']=='h-'+k+'45')
diff=int(float(hist('REE')['p50'])-float(cnt('REE')['p50']))
over=[r['case'] for n in ['sizes','xtest'] for r in rows(n+'_summary') if float(r['pct'])>5]
archived=list(R.glob('mix*invalid*/**/raw.json'))
retries=[x.parent.name for x in R.glob('quiet*invalid*/reason.json')]
isolated=''
if (D/'isolated_summary.csv').exists():
 isolated='''### 独立负载复核

主测完成后追加 12 对，沿用第一轮配对顺序、CPU、四批协议与固件，等待本次其他 E7 任务退出后才启动。该轮共 38,400 次正式调用，与 24 对主实验分开统计。仍可能受到其他宿主活动和时间段变化影响，不能将轮间差异唯一归因于并行负载。

'''+tab('isolated')
tails=table(['算法','TA 命令指标','B μs','S μs','配对变化及区间'],[[t['case'],t['metric'],f"{float(t['base']):.2f}",f"{float(t['test']):.2f}",pct(t)] for t in rows('command_summary')])
text=f"""# E7　南湖安全中断性能评价

本轮只比较原始系统 B 和完整增强系统 S。S-IRQ 是运行 S 时加入 IRQ45 的负载条件。平台为单 hart 南湖 QEMU，8 GiB，Linux 6.12.0-rc2，OpenSBI v1.5，OP-TEE。单次操作取客体时间，结果限于当前仿真平台。

|配置|B|S|
|---|---|---|
|PLIC|历史原始实现 8a3d5f8b|当前增强实现 b5625b5|
|固件|冻结上轮原始 PLIC 基线固件|完整安全固件，保留方向、返回与访问检查|
|PMP|批量配置，4、5 项|批量配置，8、9 项|
|世界状态与安全中断|无新增寄存器写入，无安全 IRQ 表|世界状态更新、安全路由、四个新增保护区域均启用|
|零注入业务|不触发额外 IRQ45|不触发额外 IRQ45|

复用相同的南湖 CPU 和平台设备，每个对照内 Linux、OP-TEE 与 overlay 镜像一致。B 沿用 build/e7pmp/main/B 的全部镜像，S 仅重新构建 OpenSBI。性能版与事件跟踪版分别记录镜像哈希。原始系统没有安全路由能力，IRQ45 路径仅在 S 上评估。

## 优化与正确性

OpenSBI 在目标域至少有 8 个表项时，直接向固定编号的前 8 个 PMPADDR 写入，余项仍走通用函数。仍逐项计算和验证地址，保持原先的关闭顺序、权限恢复、sfence.vma 及回退逻辑。未更改 PLIC 检查。单独的观测镜像在 B 记录 {trips('B')} 次域往返，S 记录 {trips('S')} 次。B 每次往返写 6 次 PMPCFG 和 9 次 PMPADDR，S 分别为 7 和 17 次。观测窗口含会话和查询，次数不等于加密循环数。

主机端 PMP 等价测试覆盖 16,000 组编码和 13 个回退用例。另各跑一组 E1、E3、E4、E5，复核中断归属、序列、计算完整性和状态机。结论限于这些回归用例。

![E7 复测](results/E7.png)

## E7.2　响应时延与指令计数

增强系统每个世界测 10 次启动，每次 220 次 IRQ45，前 20 次预热。指令计数单独运行，每个路径 8 次启动，每次预热 10 次后记录 100 次。时延从触发计到返回，指令数从陷入计到返回。跨零的变化统一列为方向未确定，包括负差，不能直接解释为系统加速。

{latency}
上轮 S 的跨域 P50 为 172.15 μs。计时受运行时调度和陷入前等待影响，不能从单次复测确认时延收益。在相同计数协议下，上轮 S 的 REE 跨域中断中位数为 {int(float(hist('REE')['p50'])):,} 条，本轮减少 {diff:,} 条。该差值衡量客体执行工作量，不保证每次墙钟耗时按此比例下降。

另以 IRQ44 交给 Linux，使用双方对称的时间戳，8 对启动。各启动 P50 中位数为 B {float(o['base']):.2f} μs、S {float(o['test']):.2f} μs，配对变化 {pct(o)}。此普通处理路径与可信处理任务不同。

## E7.3　业务开销

### A　1 KiB 零注入

两轮各 12 对，启动顺序各半，固定 vCPU、I/O 和驱动亲和性。每种算法预热 20 次，正式由两批增加为四批，各 200 次，每次内循环 1，共 48 次启动、76,800 次正式调用。每批保留 12 个只读观测点。关掉双方 guest_errors 设备诊断日志，保持串口和 qtest 审计。组内串行，其他测试可在不同核心并行，仍存在宿主调度波动。

先对同一次启动的四批均值取平均，再按对计算 100 × (S − B) / B。表中各列分别取中位数，区间以配对区组为单位自举 10,000 次取 2.5% 和 97.5% 分位数。5% 是开销目标。点估计低于 5% 和区间上界低于 5% 分别判断。区间跨零时无充分证据判定耗时增减。

{tab('pooled')}
### 重复性与负差

{table(['算法','负差组数','最小变化','最大变化','每次留出一组后的估计范围'],sens)}
零注入观测窗口越界的启动对共 {len(retries)} 对，原始数据与越界位置见 {retries}。每对均按原顺序和原核绑定重测，未按结果大小选择重测。

下表比较同一次启动的后两批与前两批，两边都不注入额外中断。用它估计重复测量波动，未将该数值从正式结果扣除。未删除负样本或截零。所有 24 对的原始变化在 results/pairs.csv。

{tab('noise')}
{isolated}
### 命令耗时分布

使用每次启动中各算法 800 次命令的起止时间，分别计算均值与分位数，再做 B/S 配对。此处只覆盖命令内部，不能替代 xtest 的端到端结果。分位数用于检查尾部是否比典型调用更敏感。

{tails}
### B　规模与默认用例

各 10 对启动，组内业务顺序相同。规模实验每项先预热 20 次、后测 200 次，只有一批。默认 benchmark 使用原有设置。各子实验分别统计。超过 5% 的规模或默认密码项目为 {', '.join(over) or '无'}。

{tab('sizes')}
{tab('xtest')}
存储 1001、1002、1003 分别为写、读、重写。后缀为字节。计时粒度为整数毫秒，表内换算为微秒。短操作受量化影响，不用来证明普遍低开销或安全存储防回滚。

{tab('storage')}
### D　业务中注入安全中断

两轮均固定同一组 CPU。每个算法每档 2 批，各 200 次，采用镜像顺序。48 个观测位置按已完成的命令进度安排，分别注入 IRQ45 或读取计数器，每次注入后确认中断返回。注入发生在业务批次内，不要求全落在单次算法内部。有效 24 次启动、576 批、115,200 次业务调用、8,928 个事件。时序无效且单独归档的尝试共 {len(archived)} 次。

{tab('mix')}
零重复行比较同一启动的两次零注入。其他行使用本次启动两个零注入批次的均值作为分母。低剂量负差如果区间跨零，视为方向不确定。该表采用增强系统带观测点的版本，不能和 S/B 相加。

## 可复核性

原始记录见 quiet1、quiet2、mix、mix2、ordinary、count01、E8-latency 和 E9-*，后两项沿用原采集器目录名。基线哈希、启动命令、时序和事件验证见 verify.log。带日志的 PMP 核验仍须注意旧平台保留源 0 及源 64 边界访问提示。性能波动不能全部归因于中断或某一硬件寄存器。
"""
(R/'E7.md').write_text(text)
