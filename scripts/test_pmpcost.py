import unittest
import numpy as np
from pmpcost.report import pmp_metrics


class PMPIntervals(unittest.TestCase):
    def setUp(self):
        self.rows=[[0]*4]+[[i*100,0,0,i*100+20] for i in range(1,201)]
        self.a=np.array([[t,t+100,t+500,16+n,n,9,1,100] for i in range(0,201)
                         for t,n in [(i*10000+3000,5),(i*10000+6000,4)]])

    def test_window(self):
        r=pmp_metrics(self.a,self.rows,False)
        self.assertEqual(r['nswitch'],398)
        self.assertEqual(r['pmp_us'],1)
        self.assertEqual(r['cfg_flush']+r['addr_flush'],20*199)
        self.assertEqual(r['other_us'],9)

    def test_wrong_group(self):
        with self.assertRaises(ValueError):
            pmp_metrics(self.a,self.rows,True)

    def test_missed_switch(self):
        with self.assertRaises(ValueError):
            pmp_metrics(np.delete(self.a,3,axis=0),self.rows,False)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            pmp_metrics(self.a[:-2],self.rows,False)

    def test_miscount(self):
        self.a[3,5]+=1
        with self.assertRaises(ValueError):
            pmp_metrics(self.a,self.rows,False)
