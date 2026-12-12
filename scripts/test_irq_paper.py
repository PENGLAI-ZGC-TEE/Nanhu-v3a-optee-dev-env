import json
from pathlib import Path
import tempfile
import unittest
from irq_paper import allowed_command, validate_business
from irq_paper_report import report
from irq_provenance import fresh_directory
from secure_irq_log import quantile


class PaperTests(unittest.TestCase):
    def test_no_probe_or_guest_secure_mmio_command(self):
        for cmd in ('nanhu_irq_attack 1', 'nanhu_irq_isolation 4',
                    'nanhu_irq_demo ree 1 64', 'nanhu_irq_test ree-trigger-sec45',
                    'nanhu_irq_demo tee 256 64', 'nanhu_irq_test trigger-sec; reboot'):
            self.assertFalse(allowed_command(cmd), cmd)
        for cmd in ('nanhu_irq_demo ree-fixture 128 1024', 'nanhu_irq_demo tee 128 0',
                    'nanhu_irq_demo ree-fixture 129 64', 'nanhu_irq_test trigger-ns'):
            self.assertTrue(allowed_command(cmd), cmd)

    def test_missing_records_cannot_pass(self):
        for text in ('', 'result=OK', 'DEMO_RESULT result=OK mode=ree errors=1 secure_errors=0'):
            with self.assertRaises(ValueError): validate_business(text, 'ree', 1, 64)

    def test_independent_business_checks(self):
        sample = ('SAMPLE,ree,0,0,10,11,12,13,14,1,0,1\n'
                  'PROTECTED_USE before=allowed after=denied status=0xffff0001\n'
                  'DEMO_RESULT mode=ree events=1 expected=1 bytes=0 errors=0 secure_errors=0 '
                  'credential_before=1 credential_after=0 erased_bytes=32 result=OK\n')
        validate_business(sample, 'ree', 1, 0)
        for bad in (sample.replace(',1,0,1\n', ',1,123,1\n'),
                    sample.replace('12,13,14', '12,13,9'),
                    sample.replace('erased_bytes=32', 'erased_bytes=31'),
                    sample.replace('events=1', 'events=2')):
            with self.assertRaises(ValueError): validate_business(bad, 'ree', 1, 0)

    def test_incomplete_report_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(report(root, root/'report'))
            data = json.loads((root/'report/report.json').read_text())
            self.assertEqual(data['result'], 'INCOMPLETE')
            self.assertTrue(all(x['result'] == 'NOT_RUN' for x in data['evidence'].values()))
            with self.assertRaises(ValueError): fresh_directory(root/'report')

    def test_quantile_boundaries_and_outlier(self):
        self.assertEqual(quantile([1], .99), 1)
        self.assertEqual(quantile([0, 10], .95), 9.5)
        self.assertEqual(quantile([0, 1, 2, 1000], 1), 1000)
        for xs, q in (([], .5), ([1], -1), ([1], 2)):
            with self.assertRaises(ValueError): quantile(xs, q)


if __name__ == '__main__': unittest.main()
