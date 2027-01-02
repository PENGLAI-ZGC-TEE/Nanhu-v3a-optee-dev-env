import unittest
from collections import Counter
from irqbench import standard as s
from irqbench.standard_report import check_event, summarize


class Standard(unittest.TestCase):
    def test_design(self):
        for dose in s.DOSES:
            self.assertEqual(len(s.active(dose)),dose)
            self.assertTrue(s.active(dose) <= set(range(800)))
        self.assertEqual(len(s.TARGETS),800)
        self.assertTrue(0<min(s.TARGETS)<max(s.TARGETS)<s.N)
        for case in s.CASES:
            counts=Counter()
            for i in range(12):
                row=[d for c,d in s.schedule(i) if c==case]
                self.assertEqual(sorted(row), sorted(2*s.DOSES))
                self.assertEqual(row,row[::-1])
                counts.update(enumerate(row))
            self.assertEqual(set(counts.values()),{2})

    def test_window(self):
        e=dict(irq=45,sec=1,ctx=0,ws=0,gpr=0,pc=1,privilege=1,satp=1,sie=1,
               t0=12,t1=15,t2=16,t5=19,t6=20)
        t=dict(begin=10,finish=21)
        check_event(e,t,0)
        for field,v in [('irq',44),('sec',0),('t0',9),('t6',22),('gpr',1),('t1',17),('ctx',1)]:
            with self.assertRaises(ValueError):
                check_event({**e,field:v},t,0)
        with self.assertRaises(ValueError):
            check_event(e,t,13)

    def test_boot_is_unit(self):
        data=[dict(boot=i,case=c,dose=d,us=(i+1)*(1000+d))
              for i in range(12) for c,d in s.schedule(i)]
        stats,blocks=summarize(data)
        self.assertEqual(len(blocks),432)
        for r in stats:
            self.assertEqual(r['n'],12)
            self.assertAlmostEqual(r['pct'],r['dose']/10)
        with self.assertRaises(ValueError):
            summarize(data[:-1])


if __name__=='__main__':
    unittest.main()
