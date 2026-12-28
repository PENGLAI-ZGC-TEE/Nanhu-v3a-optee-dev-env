"""Use actual boot chronology when replaying non-overlap after a full-block retry."""
from irqbench import balanced as b
import inspect
src=inspect.getsource(b.analyze)
assert src.count('    for i in range(12):')==1
src=src.replace('    for i in range(12):',"""    for i in sorted(range(12),key=lambda j:json.loads((out/f'{j:02}-hardened'/'raw.json').read_text())['started']):""")
exec(compile(src,__file__,'exec'),b.__dict__)
if __name__=='__main__':
 from pathlib import Path
 b.PINS=[50,51,52]
 b.configure()
 b.analyze(Path(__file__).resolve().parent/'mix2')
