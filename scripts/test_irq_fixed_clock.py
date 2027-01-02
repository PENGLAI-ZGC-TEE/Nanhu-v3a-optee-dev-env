import unittest
from irqbench import fixed_clock as c
from irqbench.fixed_report import measure, summarize, check_slots


class FixedClock(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(2*c.STRIDE,c.N)
        self.assertTrue(c.OFFSET<min(c.TARGETS)<max(c.TARGETS)<c.OFFSET+c.LENGTH<c.STRIDE)
        self.assertEqual(c.LENGTH,2000)
        for i in range(12):
            self.assertEqual(len(list(c.schedule(i))),36)
            self.assertEqual(set(c.schedule(i)),{(k,d) for k in c.CASES for d in c.DOSES})
        for case in c.CASES:
            for d in c.DOSES:
                self.assertEqual(len(c.active(d)),d)
                self.assertTrue(c.active(d)<=set(range(len(c.TARGETS))))
                self.assertEqual(sum(c.arms(i,case,d)[0] for i in range(12)),6)
                for i in range(6):
                    self.assertEqual(c.arms(i,case,d),c.arms(i+6,case,d)[::-1])

    def test_signed_and_direct(self):
        rows=[]
        for i in range(12):
            for case,d in c.schedule(i):
                windows=[dict(arm=a,begin=100,finish=10100-d*a,
                            slots=[[v+j*c.STRIDE,0] for v in c.TARGETS])
                         for j,a in enumerate(c.arms(i,case,d))]
                events=[dict(t0=1,t1=3,t6=6,ws=0)]*d
                row=measure(i,dict(case=case,dose=d,windows=windows,us=1),events)
                self.assertEqual(row['handler_ticks'],d*3)
                self.assertEqual(row['wait_ticks'],d*2)
                self.assertEqual(row['pct'],-d/100)
                rows.append(row)
        for r in summarize(rows):
            self.assertEqual(r['negative'],12 if r['dose'] else 0)
            self.assertEqual(r['zero'],0 if r['dose'] else 12)
        with self.assertRaises(ValueError):
            summarize(rows[1:])

    def test_ring_wrap(self):
        t=dict(first=0,case='2001',dose=20,windows=[dict(arm=c.arms(0,'2001',20)[0],start_at=800)])
        tx=iter([(['readq','0x1000'],[hex(x)]) for x in (0,801)])
        with self.assertRaisesRegex(ValueError,'ring start'):
            check_slots(tx,4096,t,0,0)


if __name__=='__main__':
    unittest.main()
