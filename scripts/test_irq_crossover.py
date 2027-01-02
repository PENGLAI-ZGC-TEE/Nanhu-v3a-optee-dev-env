import unittest
from irqbench import crossover as c
from irqbench.crossover_report import pair_rows, summarize, checks, resamples, check_slots


class Crossover(unittest.TestCase):
    def test_plan(self):
        for i in range(c.BOOTS):
            plan=list(c.schedule(i))
            self.assertEqual(len(plan),36)
            self.assertEqual(set(plan),{(k,d) for k in c.CASES for d in c.DOSES})
            for case,dose in plan:
                arms=c.arms(i,case,dose)
                self.assertEqual(sum(arms[::2]),5)
                self.assertEqual(sum(arms[1::2]),5)
                self.assertTrue(all(x!=y for x,y in zip(arms[::2],arms[1::2])))
                self.assertEqual(len(c.active(dose)),dose)
                self.assertTrue(c.active(dose)<=set(range(len(c.TARGETS))))
        self.assertEqual(c.STRIDE*20,c.N)
        self.assertTrue(c.OFFSET<min(c.TARGETS)<max(c.TARGETS)<c.OFFSET+c.LENGTH<c.STRIDE)

    def test_signed(self):
        pairs=[]
        trials=[]
        for i in range(c.BOOTS):
            for case,dose in c.schedule(i):
                windows=[dict(arm=a,begin=40,finish=1040-a*dose) for a in c.arms(i,case,dose)]
                pairs.extend(pair_rows(i,dict(case=case,dose=dose,windows=windows)))
                trials.append(dict(case=case,dose=dose,path_pct=dose))
        blocks,rows=summarize(pairs)
        trends=checks(blocks,trials,rows)
        for x in rows:
            self.assertEqual(x['pct'],-x['dose']/10)
            self.assertEqual(x['path_pct'],x['dose'])
        self.assertAlmostEqual(trends[0]['rate'],-.2)
        with self.assertRaises(ValueError):
            summarize(pairs[:-1])

    def test_stratified(self):
        idx=resamples(2)
        self.assertEqual(idx.shape,(10000,24))
        self.assertTrue((idx[:,:12]<12).all())
        self.assertTrue((idx[:,12:]>=12).all())
        self.assertTrue((idx[:,12:]<24).all())

    def test_late_slot(self):
        trace=4096
        w=dict(arm=c.arms(0,'2001',8)[0],slots=[[225,0]]*32)
        t=dict(first=0,case='2001',dose=8,windows=[w])
        tx=iter([(['readq',hex(trace)],[hex(x)]) for x in (0,226)])
        with self.assertRaisesRegex(ValueError,'late slot'):
            check_slots(tx,trace,t,0,0)

    def test_invalid_control(self):
        with self.assertRaises(ValueError):
            list(pair_rows(0,dict(windows=[dict(arm=1)]*20)))


if __name__=='__main__':
    unittest.main()
