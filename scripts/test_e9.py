import unittest
from collections import Counter

from e9.check import check_rows, event_rows, window
from e9.collect import plan, COMMANDS, SLOTS, DOSES
from e9.report import contrasts


class E9Tests(unittest.TestCase):
    def test_balance(self):
        for alg in COMMANDS:
            rows=[dict(plan(i,'hardened'))[alg] for i in range(24)]
            self.assertEqual(len(set(rows)),24)
            for j in range(4):
                self.assertEqual(set(Counter(r[j] for r in rows).values()),{6})
        self.assertEqual(len(SLOTS),12)
        self.assertTrue(set(DOSES[3])<set(DOSES[12]))

    def test_setup_excluded(self):
        rows=[[1,0,0,4,0,0,0],[5,6,7,8,1,1024,1]]
        check_rows(rows,'SHA256',1)
        for altered in [rows[1:],rows+rows,[rows[0],[5,6,7,8,1,1024,2]],
                        [rows[0],[5,7,6,8,1,1024,1]]]:
            with self.assertRaises(ValueError):
                check_rows(altered,'SHA256',1)

    def test_no_false_overlap(self):
        rows=[[5,6,10,12],[15,17,22,24]]
        event=dict(irq=45,sec=1,ctx=0,ws=0,gpr=0,pc=1,satp=1,sie=1,privilege=1,
                   t0=7,t1=10,t2=11,t5=12,t6=13)
        self.assertEqual(window(rows,10),(0,'command'))
        self.assertEqual(event_rows([event],rows,1)[0]['same_syscall'],0)
        for a,b,v in [(8,9,1),(8,19,0),(12,13,0)]:
            sample=dict(event,t1=a,t2=a,t5=b,t6=b)
            self.assertEqual(event_rows([sample],rows,1)[0]['same_syscall'],v)
        with self.assertRaises(ValueError):
            event_rows([dict(event,t0=4)],rows,1)

    def test_missing_context(self):
        event=dict(irq=45,sec=1,ctx=0,ws=0,gpr=2,pc=1,satp=1,sie=1,privilege=1)
        with self.assertRaisesRegex(ValueError,'context mismatch'):
            event_rows([event],[],1)

    def test_paired_unit(self):
        data=[dict(block=i,arm=k,value=(i+1)*m) for i in range(24) for k,m in [('a',2),('b',1)]]
        def compare(rows):
            return contrasts(rows,['value'],[('a','b')],24)[0]
        for key in ['estimate','lo','hi']:
            self.assertEqual(compare(data)[key],100)
        with self.assertRaises(ValueError):
            compare(data+[data[0]])
        with self.assertRaises(KeyError):
            compare(data[:-1])


if __name__=='__main__':
    unittest.main()
