"""Build local thesis tables from verified CSV files."""
from pathlib import Path
import csv, argparse

def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))
def pct(t):
    return f"{float(t['pct']):+.2f}% [{float(t['low']):+.2f}, {float(t['high']):+.2f}]"


def generate(R):
    p=R/'run01'
    data=rows(p/'summary.csv')
    control=rows(R/'control01/summary.csv')
    trials=rows(p/'trials.csv')
    timing=rows(p/'timing.csv')
    names={'2001':'2001 SHA-1 · 1 KiB','2002':'2002 SHA-256 · 4 KiB','2011':'2011 AES-128-ECB · 1 KiB','2012':'2012 AES-256-CBC · 1 KiB','AES-GCM':'AES-128-GCM · 1 KiB','HMAC-SHA256':'HMAC-SHA256 · 1 KiB'}
    lines=['# E7.3-D 安全中断混合负载复测','',
    '## 方法与统计单元','',
    '单 hart 南湖 QEMU，安全优先仲裁 cb7919a，OpenSBI a5a2c70。使用 xtest 自带的 2001、2002、2011、2012 编号用例。另用参数化接口测量 AES-128-GCM 加密和 HMAC-SHA256。每批正式调用 5,000 次，沿用编号用例的默认设置。扩展用例设置 2 秒预热和单次内循环。计时指标取 xtest 输出的正式调用平均耗时。','',
    '每个增强系统启动内完成六个用例。每个用例运行 0、50、100、200、400、800 次注入六档，档位次序在启动之间平衡，再镜像重复。每个用例的每个档位在每个测试位置各出现两次。12 个单 hart 客体并行运行，分别绑定不同的 vCPU、I/O 和测试驱动核心。共享宿主机资源可能造成相关波动。','',
    '每批在第 100 至 4894 次正式命令完成之间安排 800 个观测位置，间隔 6 次调用。按目标剂量均匀选择位置触发 IRQ45，其他位置只读设备计数器。每次注入均等待返回。通过 OP-TEE 环形记录的第一条正式命令起点和最后一条终点界定整批测量区间，排除初始化、预热与收尾。验证事件起止、Claim/Complete、返回上下文、序列计数和业务错误状态。','',
    '每次启动内同一档位的两次批均值取平均，以同次启动同一用例两次零注入均值为分母，计算相对变化。跨启动报告 12 个配对百分比的中位数及 10,000 次配对自举的 95% 分位数区间。区间为逐项区间，未做多重比较校正。负差及高开销样本保留。时间区间覆盖整批调用，不能证明单个密码运算被中断抢占。','',
    '## 混合负载相对 S 零注入的额外耗时','',
    '![混合负载变化](run01/load.png)','',
    '|用例|零注入 μs|50 次|100 次|200 次|400 次|800 次|','|---|---:|---:|---:|---:|---:|---:|']
    for k,label in names.items():
        a=[x for x in data if x['case']==k and int(x['dose'])]
        lines.append(f"|{label}|{float(a[0]['base']):.2f}|"+'|'.join(f"{float(x['pct']):+.2f}%" for x in a)+'|')
    high=[x for x in data if int(x['dose'])==800]
    neg=[x for x in data if int(x['dose']) and float(x['pct'])<0]
    blocks=rows(p/'blocks.csv')
    zero=[float(x['pct']) for x in blocks if int(x['dose'])==0]
    lines+=['','## 结果解读','',
        f"每批注入 800 次时，六项中有 {sum(float(x['low'])>0 for x in high)} 项的逐项区间完全高于零。区间上限低于 5% 的用例为 {'、'.join(x['case'] for x in high if float(x['high'])<5) or '无'}。是否能观察到耗时增加与是否满足开销目标需分别判断。",'',
        f"30 个非零档位组合中，有 {len(neg)} 个点估计为负，其中 {sum(float(x['high'])>=0 for x in neg)} 个区间包含零。72 对零注入重复测量中，单次配对差异在 {min(zero):+.2f}% 至 {max(zero):+.2f}% 之间。各档共用同一启动内的零注入参照，参照偏高会同时拉低多个档位的估计。应结合零重复和置信区间解释局部回落。",'']
    lines+=['','## 逐项区间与重复性','',
    '零重复比较同次启动内两次零注入，反映重复测量波动。表中各耗时列分别取中位数，变化百分比先配对再取中位数。','',
    '|用例|注入次数|参照 μs|测量 μs|变化及 95% 区间（%）|正差启动数|','|---|---:|---:|---:|---:|---:|']
    for x in data:
        lines.append(f"|{x['case']}|{x['dose'] if int(x['dose']) else '零重复'}|{float(x['base']):.2f}|{float(x['test']):.2f}|{pct(x)}|{x['positive']}/12|")
    lines+=['','## 单独的 B/S 零注入对照','',
    'B 使用原始 PLIC 8a3d5f8b 和优化 PMP。S 使用安全优先仲裁及完整安全配置。另行运行 12 对启动，六对先 B 后 S，六对先 S 后 B，每套系统各运行六个用例一次。双方使用相同 OP-TEE，关闭 QEMU 事件日志，批次内没有注入或只读占位。此处估计整体加固代价。混合负载的 S 在观测版上单独测量，两表不能相加。','',
    '|用例|B μs|S μs|变化及 95% 区间（%）|正差启动数|','|---|---:|---:|---:|---:|']
    for x in control:
        lines.append(f"|{names[x['case']]}|{float(x['base']):.2f}|{float(x['test']):.2f}|{pct(x)}|{x['positive']}/12|")
    ree,tee=[sum(int(x[a]) for x in trials) for a in ['ree','tee']]
    assert ree+tee==223200 and len(trials)==864
    if tee==0:
        lines+=['','所有中断触发时 CPU 均在 REE。此次观测覆盖密码业务运行期间从 REE 进入安全处理路径再返回的过程，无法据此推断正在执行的 TA 被直接抢占时的代价。']
    lines+=['','## 覆盖与局限' ,'',
    f'混合负载共 864 批、4,320,000 次调用。IRQ45 共 {ree+tee:,} 次，REE 路径 {ree:,} 次，TEE 路径 {tee:,} 次。独立 B/S 对照 144 批、720,000 次调用。', '',
    f"触发前最后一次轮询观测到的业务进度为 {min(int(x['first_done']) for x in timing if x['first_done'])} 至 {max(int(x['last_done']) for x in timing if x['last_done'])} 次。轮询观测进度最大超过预定位置 {max(int(x['max_lag']) for x in timing if x['max_lag'])} 次。相邻注入读到相同进度的情况共 {sum(int(x['same_progress']) for x in timing)} 次。按完成次数调度不能保证等时间间隔，测得开销包含注入与观测影响。",'',
    '## 重现','', '已验证的镜像依赖位于 build/e7priority/load 和 build/e7priority/main。原始日志留在 run01 和 control01，重新采集应使用新的目录名。','',
    '```bash','source ../nanhu/env.sh','export PYTHONPATH=scripts PYTHONDONTWRITEBYTECODE=1','bash scripts/run_e73d.sh build/e73d --replay','bash scripts/run_e73d.sh build/e73d_repeat','```']
    (R/'report.md').write_text('\n'.join(lines)+'\n')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    generate(parser.parse_args().root)
