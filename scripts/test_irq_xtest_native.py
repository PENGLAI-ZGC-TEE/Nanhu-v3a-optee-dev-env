from unittest import TestCase
from irqbench import xtest_native as n
from irqbench.xtest_native_report import summarize, OUTPUT
from irqbench import standard as s


class WholeRun(TestCase):
    def test_sequence(self):
        for k in s.CASES:
            positions=[]
            for i in range(n.BOOTS):
                v=[d for case,d in n.schedule(i) if case==k]
                self.assertEqual(v[0],0)
                self.assertEqual(v[-1],0)
                self.assertEqual(sorted(v[1:-1]),list(s.DOSES))
                positions.append(v[1:-1])
            for p in zip(*positions):
                self.assertEqual(sorted(p),list(s.DOSES))
        self.assertEqual(sum(d for _,d in n.schedule(0)),9300)

    def test_noise_and_signed(self):
        rows=[]
        for i in range(n.BOOTS):
            for j,(k,d) in enumerate(n.schedule(i)):
                us=(1000,800,1200)[0 if j%8==0 else 2 if j%8==7 else 1] if not d else 950
                rows.append(dict(case=k,dose=d,boot=i,us=us))
        pairs,stats=summarize(rows)
        self.assertEqual(len(pairs),216)
        self.assertEqual(len(stats),36)
        for r in stats:
            self.assertEqual(r['negative'],6)
            self.assertAlmostEqual(r['pct'],-5 if r['dose'] else -300/11)
        with self.assertRaises(ValueError):
            summarize(rows[:-1])

    def test_serial(self):
        line='min=660.1us max=6342.7us mean=825.907us stddev=212.926us (cv 25.7809%) (1.18241MiB/s)'
        self.assertEqual(OUTPUT.findall(line)[0][2],'825.907')
