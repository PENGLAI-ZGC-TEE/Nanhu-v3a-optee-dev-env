import unittest
from irq_e95 import parse, reference, SRC
from e95.regress import classify


class BenchmarkTests(unittest.TestCase):
    def test_reference(self):
        c = reference(SRC.read_text())
        self.assertIn('ref_claimed(plic, addrid)', c)
        self.assertIn('sifive_plic_set_claimed(plic, value, false)', c)
        self.assertNotIn('irq_track', c)

    def test_sequence(self):
        data = ''.join(f'E95 {i} {j} 200000 1200 1400\n'
                       for i in (2,0,1) for j in (1,0))
        self.assertEqual(list(parse(data,0,1,2))[0][:2], ('transaction',1))
        for bad in ('',data+data,data.replace('200000','20000')):
            with self.assertRaises(ValueError):
                list(parse(bad,0,1,2))
        with self.assertRaises(ValueError):
            list(parse(data,1,1,2))

    def test_xtest(self):
        log = ('regression_1025 OK\n5 subtests of which 0 failed\n'
               '1 test case of which 0 failed\n106 test cases were skipped\n'
               'TEE test application done!\n')
        self.assertEqual(classify(1025,log,0),'PASS')
        self.assertEqual(classify(1025,log,1),'FAIL')
        self.assertEqual(classify(1025,log+'skip test, pseudo TA not found',0),'PARTIAL')
        self.assertEqual(classify(1025,log.replace('5 sub','0 sub'),0),'SKIP')
        self.assertEqual(classify(1026,log,0),'UNVERIFIED')
