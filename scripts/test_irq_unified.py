from unittest import TestCase
from irqbench import unified as u
from irqbench import standard as s
from irqbench.unified_report import summarize


class Unified(TestCase):
    def test_schedule(self):
        self.assertEqual([u.order(i) for i in range(12)].count('BS'),6)
        for i in range(12):
            b=list(u.schedule(i,'B'))
            h=list(u.schedule(i,'S'))
            self.assertEqual(b,[x for x in h if not x[1]])
            self.assertEqual((len(b),len(h),sum(d for _,d in h)),(18,48,9300))
        for k in s.CASES:
            v=[[d for case,d in u.schedule(i,'S') if case==k][1:-1] for i in range(12)]
            for column in zip(*v):
                self.assertEqual(sorted(column),sorted(s.DOSES*2))

    def test_shared_zero(self):
        rows=[]
        for i in range(12):
            for arm in u.order(i):
                for j,(case,dose) in enumerate(u.schedule(i,arm)):
                    t=1000 if arm=='B' else 1020-dose/10
                    if arm=='S' and j%8==0:
                        t=4000
                    rows.append(dict(boot=i,arm=arm,case=case,dose=dose,us=t))
        pairs,b,d=summarize(rows)
        self.assertEqual((len(rows),len(pairs),len(b),len(d)),(792,72,6,30))
        for x in pairs:
            self.assertEqual(x['B_zero2_us'],1000)
            self.assertEqual(x['S_zero1_us'],4000)
            self.assertAlmostEqual(x['B2'],2)
        for x in b:
            self.assertAlmostEqual(x['pct'],2)
            self.assertEqual(x['test'],1020)
        for x in d:
            self.assertEqual(x['base'],1020)
            self.assertEqual(x['negative'],12)
        with self.assertRaises(ValueError):
            summarize(rows[:-1])

    def test_reference_replay(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from irqbench.standard_report import table
        from irqbench.unified_sensitivity import evaluate
        from irqbench.unified_wait import analyze
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows=[]
            for i in range(12):
                for arm in u.order(i):
                    p=root/f'{i:02}-{arm}'
                    p.mkdir()
                    raw=[]
                    for j,(k,dose) in enumerate(u.schedule(i,arm)):
                        us=1000 if arm=='B' else 990-dose/10
                        raw.append(dict(case=k,dose=dose,us=us,sched_delta=[5000000000,5000000,90]))
                        rows.append(dict(boot=i,arm=arm,position=j,case=k,dose=dose,us=us))
                    s.put(p/'raw.json',dict(trials=raw))
            pairs,b,d=summarize(rows)
            for file,data in [('trials',rows),('pairs',pairs),('B2',b),('D',d)]:
                table(root/(file+'.csv'),data)
            evaluate(root)
            analyze(root)
            self.assertIn('|B2|72|72|',(root/'vcpu_wait.md').read_text())
            pairs[0]['D800']=0
            table(root/'pairs.csv',pairs)
            with self.assertRaisesRegex(ValueError,'wrong denominator'):
                evaluate(root)

    def test_wave_balance(self):
        from irqbench.unified_waves import WAVES
        self.assertEqual(sorted(sum(WAVES,())),list(range(12)))
        for wave in WAVES:
            self.assertEqual([u.order(i) for i in wave].count('BS'),3)
            self.assertEqual([i%6 for i in wave],list(range(6)))
        for i,j in zip(*WAVES):
            self.assertNotEqual(u.order(i),u.order(j))
            self.assertEqual(list(u.schedule(i,'B')),list(u.schedule(j,'B')))
            for case in s.CASES:
                doses=lambda z:[d for k,d in u.schedule(z,'S') if k==case]
                self.assertEqual(doses(i),doses(j)[::-1])

    def test_host_alignment(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from irqbench.wave_analysis import aligned, ranks
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/'00-S'
            p.mkdir()
            s.put(p/'raw.json',dict(started=100,ended=109,block=0,arm='S',pins={'vcpu':[2]},
                                    trials=[dict(case='2001',dose=0,us=720)]))
            (p/'qtest.log').write_text('[R +1.100] read 0x100 56\n[R +5.100] read 0x138 56\n[I +8.000] CLOSED\n')
            (root/'host.csv').write_text('time,vcpu,sibling_busy_pct,cpu_busy_pct,mhz_snapshot,io_busy_pct,driver_busy_pct\n'+
                                       ''.join(f'{i},2,{i-100},99,3400,1,2\n' for i in range(101,109)))
            r,=aligned(root)
            self.assertEqual((r['samples'],r['sibling_busy_pct']),(3,5))
            self.assertEqual(ranks([3,1,3]),[2,.5,2])
