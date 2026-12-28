from pathlib import Path
from paper_v2.collect import ROOT,put,sha,profile
R=Path(__file__).resolve().parent
P=ROOT/'build/e7pmp'
fw=R/'fw/platform/generic/firmware/fw_jump.bin'
for model,base in [('main',P/'main'),('sizes',P/'sizes'),('load',ROOT/'build/pmprun/model'),('route',ROOT/'build/pmprun/full01/model')]:
 for g in (['B','S'] if model in ['main','sizes'] else ['hardened']):
  x=profile(base,g)
  if g=='B':
   assert x['images']['firmware']['sha256']=='076940c74a99ea8255fc8eb04e77a5237482feebc64a4165cad4e96d6f2c65ce'
   assert x['images']['qemu']['sha256']=='2e5bd49e6b29ae5baae320473e5abb650956752ff64f79ca9e73f2d65306719c'
  else:
   assert (ROOT/x['images']['dtb']['path']).read_bytes() in fw.read_bytes()
   x['images']['firmware']=dict(path=str(fw.relative_to(ROOT)),sha256=sha(fw))
  d=R/model/g;d.mkdir(parents=True)
  put(d/'manifest.json',x)
for name in ['main','sizes']:
 b,s=[profile(R/name,g)['images'] for g in 'BS']
 assert {k for k in b if b[k]['sha256']!=s[k]['sha256']}=={'firmware','dtb','qemu'}
print(sha(fw))
