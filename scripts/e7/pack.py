from pathlib import Path
import hashlib,zipfile
R=Path(__file__).resolve().parent
files={}
for p in R.rglob('*'):
 rel=p.relative_to(R)
 if rel.parts[0] in ['sbi','fw','__pycache__'] or not p.is_file() or p.name in ['SHA256SUMS','qemu','checkpoint.json','extra.py'] or p.suffix in ['.o','.zip','.pyc','.ro']:continue
 files[str(rel)]=p
for p in (R.parents[1]/'scripts').rglob('*'):
 if p.suffix in ['.py','.h','.inc'] and p.is_file() and (p.name in ['run_irq_security.py','irq_paper_v2.py'] or p.parent.name in ['irqcost','paper_v2','irqbench','e9']):files['reference_scripts/'+str(p.relative_to(R.parents[1]/'scripts'))]=p
with zipfile.ZipFile(R/'E7-records.zip','w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
 sums=''
 for n,f in sorted(files.items()):
  data=f.read_bytes()
  sums+=hashlib.sha256(data).hexdigest()+'  '+n+'\n'
  z.writestr(n,data)
 z.writestr('SHA256SUMS',sums)
with zipfile.ZipFile(R/'E7-records.zip') as z:
 assert z.testzip() is None
 print(len(z.namelist()),(R/'E7-records.zip').stat().st_size)
