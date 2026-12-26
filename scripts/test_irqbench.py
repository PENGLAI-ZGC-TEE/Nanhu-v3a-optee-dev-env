import unittest
from collections import Counter
from irqbench import audit, load, integrity, report
import numpy as np


class BenchTests(unittest.TestCase):
    def test_balance(self):
        for alg in report.ALGS:
            orders=[[arm for name,arm in boot if name==alg] for boot in integrity.design()]
            for col in zip(*orders):
                self.assertEqual(Counter(col),dict.fromkeys(integrity.ARMS,3))
            doses=[dict(load.plan(i,'hardened'))[alg] for i in range(12)]
            for col in zip(*doses):
                self.assertEqual(Counter(col),dict.fromkeys(load.NAMES,2))
        for dose,slots in load.DOSES.items():
            self.assertEqual(len(set(slots)),dose)
            self.assertTrue(all(0<=i<48 for i in slots))

    def test_window(self):
        w=[[1,10],[12,15]]
        for start,end,expected in [(0,2,0),(1,9,1),(8,10,0),(10,11,0),(12,14,1),(9,13,0)]:
            self.assertEqual(audit.same_call(w,[1,12],dict(t1=start,t6=end)),expected)

    def test_context(self):
        e=dict(irq=45,sec=1,ctx=1,ws=1,gpr=0,pc=1,satp=1,privilege=1,sie=1,
               t0=1,t1=2,t2=3,t5=4,t6=5)
        audit.check_event(e,45)
        for k,v in [('ctx',0),('ws',0),('gpr',1),('t6',1),('sec',0)]:
            with self.assertRaises(ValueError):
                audit.check_event(dict(e,**{k:v}),45)

    def test_outliers(self):
        self.assertEqual(report.flags(np.array([-30,0,0,0,1,1,1,40])).tolist(),
                         [True,False,False,False,False,False,False,True])


if __name__=='__main__':
    unittest.main()
