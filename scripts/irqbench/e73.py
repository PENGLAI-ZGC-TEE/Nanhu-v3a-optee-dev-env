"""Local one-command launcher and comparison for the six-worker E7.3 runs."""
import argparse
import csv
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from .e73_summary import render

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT/'build/e73unified'
REQUIRED = ('plan.json','waves.json','B2.csv','D.csv','pairs.csv','audit.csv','report.md',
            'sensitivity.md','vcpu_wait.md','B2.png','D.png')


def complete(path):
    return all((path/k).is_file() for k in REQUIRED)


def earlier(base, current=None):
    """Sort by collection time, never the timestamp of a re-rendered report."""
    limit = (current/'waves.json').stat().st_mtime_ns if current else float('inf')
    paths = (p.parent for p in base.glob('*/waves.json') if p.stat().st_mtime_ns < limit)
    return sorted((p for p in paths if complete(p)),key=lambda p:(p/'waves.json').stat().st_mtime_ns,
                  reverse=True)


def choose(base, name):
    if name == 'latest':
        runs = earlier(base)
        if not runs:
            raise ValueError('没有完整的分轮记录')
        return runs[0]
    path = (base/name).resolve()
    if path.parent != base.resolve() or not (path/'waves.json').is_file():
        raise ValueError(f'请使用 {base} 下的分轮目录名，例如 run03')
    return path


def reference(base, current, name):
    if name == 'none':
        return None
    if name == 'previous':
        choices = earlier(base,current)
    else:
        choices = [choose(base,name)]
    for path in choices:
        if path != current and complete(path) and all(
                json.loads((path/k).read_text()) == json.loads((current/k).read_text())
                for k in ('plan.json','waves.json')):
            return path
    if name != 'previous':
        raise ValueError('对照记录不完整、配置不一致或与当前轮次相同')
    return None


def preflight():
    required = {55, *(i+j for i in range(2,24,4) for j in (-1,0,1))}
    if not required <= os.sched_getaffinity(0):
        raise ValueError('当前进程不能绑定实验所需的 CPU')
    for i in range(2,24,4):
        cpu = Path(f'/sys/devices/system/cpu/cpu{i}')
        if (cpu/'topology/thread_siblings_list').read_text().strip() != f'{i},{i+56}':
            raise ValueError('本机超线程拓扑与采样脚本不符')
        int((cpu/'cpufreq/scaling_cur_freq').read_text())
    if not (ROOT/'build/thesis_ch5/Regular.otf').is_file():
        raise ValueError('绘图字体不存在，请检查 build/thesis_ch5/Regular.otf')
    if not (BASE/'model/link.json').is_file():
        raise ValueError('缺少 build/e73unified/model 中的实验镜像')
    for p, needed in [(BASE,650), (Path('/dev/shm'),300)]:
        if shutil.disk_usage(p).free < needed*1024**2:
            raise ValueError(f'{p} 可用空间不足，建议预留 {needed} MiB')


def stop(proc):
    if proc and proc.poll() is None:
        os.killpg(proc.pid,signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid,signal.SIGKILL)
            proc.wait()


def execute(path, replay=False):
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    logfile = BASE/(f'{path.name}-replay-{stamp}.log' if replay else path.name+'.log')
    command = ['bash','scripts/run_e73_waves.sh',str(path)]
    if replay:
        command.append('--replay')
    elif path.exists():
        raise ValueError(f'保留原目录 {path}，请使用新名称')
    print(f'实验目录  {path}\n过程日志  {logfile}')
    started = time.monotonic()
    proc = monitor = None
    with logfile.open('x') as log:
        try:
            proc = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, start_new_session=True)
            if not replay:
                while not (path/'waves.json').is_file() and proc.poll() is None:
                    time.sleep(.2)
                if proc.poll() is None:
                    monitor = subprocess.Popen(['taskset','-c','55',sys.executable,'-m',
                                                'irqbench.wave_host',str(path)],cwd=ROOT,
                                               start_new_session=True)
            n = 0
            for line in proc.stdout:
                log.write(line)
                log.flush()
                if re.match(r'^\d+ [BS] \S+ \d+ [\d.]+$',line.strip()):
                    n += 1
                    if n == 1 or n % 12 == 0:
                        elapsed = time.monotonic()-started
                        print(f'[{n:3d}/792] {elapsed/60:.1f} 分钟  最近一批  {line.strip()} μs')
                else:
                    print(line.rstrip())
            if proc.wait():
                raise RuntimeError(f'采集或复核未通过，请查看 {logfile}')
            if monitor and monitor.wait(timeout=5):
                raise RuntimeError('宿主负载监测异常，保留原始测量记录')
        finally:
            stop(monitor)
            stop(proc)
            if proc is not None:
                proc.stdout.close()


def main():
    ap = argparse.ArgumentParser(prog='./e73.sh',description='南湖 E7.3-B2 和 D。默认新跑 12 对启动，保留全部数据。')
    ap.add_argument('action',choices=['run','show','report','replay'],nargs='?',default='run',
                    help='run 采集，show 只读查看，report 导出，replay 核验原始日志并导出')
    ap.add_argument('name',nargs='?',help='分轮目录名，查看时默认最新完成轮次，采集时自动命名')
    ap.add_argument('--compare',default='previous',metavar='RUN',
                    help='默认上一次相同配置的完整记录，也可指定 run03 或 none')
    args = ap.parse_args()
    BASE.mkdir(parents=True,exist_ok=True)
    if args.action=='show':
        current=choose(BASE,args.name or 'latest')
        render(current,reference(BASE,current,args.compare),save=False)
        return
    with (BASE/'.e73.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('已有任务在运行，请稍后再试')
        if args.action=='run':
            name=args.name or datetime.now().strftime('run-%Y%m%d-%H%M%S')
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*',name) or name=='latest':
                raise ValueError('目录名仅限字母、数字、下划线和短横线')
            current=BASE/name
            if args.compare not in ('none','previous'):
                choose(BASE,args.compare)
            preflight()
            execute(current)
        else:
            current=choose(BASE,args.name or 'latest')
            if args.action=='replay':
                execute(current,replay=True)
        render(current,reference(BASE,current,args.compare),save=True)


if __name__=='__main__':
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)
    except (ValueError,RuntimeError,OSError,KeyError,csv.Error) as exc:
        sys.exit(f'未完成  {exc}')
