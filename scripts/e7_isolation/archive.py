"""Archive measurement evidence and prior comparison tables without guest images."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import sys
base=Path(__file__).resolve().parents[2]
run=Path(sys.argv[1]).resolve()
out=base/f'E7-{run.name}.zip'
assert (run/'report.md').exists() and (run/'ordinary.csv').exists()
hashes=[]
with ZipFile(out,'x',compression=ZIP_DEFLATED,compresslevel=3) as z:
    def include(p):
        if p.is_file() and p.suffix in ('.sh','.py','.md','.csv','.json','.jsonl','.log'):
            name=p.relative_to(base).as_posix()
            z.write(p,name)
            hashes.append(sha256(p.read_bytes()).hexdigest()+'  '+name)
    for folder in [run,base/'scripts/e7_isolation']:
        for p in sorted(folder.rglob('*')):
            include(p)
    for dirname in ['build/e7color/newbench','build/retest1231/e73','build/retest1231/e72/results']:
        for p in sorted((base/dirname).iterdir()):
            include(p)
    z.writestr('SHA256SUMS','\n'.join(hashes)+'\n')
    z.writestr('README.txt',f"报告位于 {run.relative_to(base)}/report.md。脚本及复核说明见 scripts/e7_isolation。归档包括本轮日志和上轮对照表。完整重跑需要本机原有构建产物、镜像与脚本依赖。\n")
with ZipFile(out) as z:
    assert z.testzip() is None
    print(out,len(z.namelist()),out.stat().st_size)
