import unittest
from collections import Counter
from irqcost.analysis import cost_fields
from irqcost.report import paired
from irqcost.routes import schedule
from irqcost.zero import design


class CostChecks(unittest.TestCase):
    def test_balance(self):
        self.assertEqual(sorted(Counter(schedule(8)).values()),[2]*4)
        self.assertEqual(sorted(Counter(design()).values()),[3]*4)

    def test_pair_before_median(self):
        s=paired([2,20,200],[4,19,200])
        self.assertEqual(s['pct'],0)
        self.assertEqual(s['positive'],1)
        self.assertLess(s['low'],0)
        self.assertGreater(s['high'],0)

    def test_counter(self):
        e=dict(irq=45,t1=10,t6=99,ctx=0)
        self.assertEqual(cost_fields([45,10,99,0,6,0,12],e)['total'],18)
        for v in [[44,10,99,0,6,0,12],[45,11,99,0,6,0,12],[45,10,99,0,6,1,12],
                  [45,10,99,0,6,0,0],[45,10,99,0,-1,0,12]]:
            with self.assertRaises(ValueError):
                cost_fields(v,e)

    def test_no_zero_denominator(self):
        with self.assertRaises(ValueError):
            paired([0,1],[2,3])
