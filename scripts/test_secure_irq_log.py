import unittest
from secure_irq_log import parse_sample


class SampleParsingTests(unittest.TestCase):
    sample = 'SAMPLE,ree,0,14,204010962,204010992,204011444,204011480,204011970,15,0,1'

    def test_clean_sample(self):
        mode, values, suffix = parse_sample(self.sample, 'test:1')
        self.assertEqual((mode, len(values), values[-1], suffix), ('ree', 10, 1, ''))

    def test_reported_console_suffix(self):
        suffix = '[   20.076993] random: crng init done'
        mode, values, recovered = parse_sample(self.sample + suffix, 'test:1')
        self.assertEqual((mode, values, recovered),
                         (*parse_sample(self.sample, 'test:1')[:2], suffix))

    def test_corruption_is_not_silently_accepted(self):
        for line in [self.sample + 'garbage', self.sample + ',2',
                     self.sample.rsplit(',', 1)[0],
                     self.sample.replace('204011444', '204[ 20.0] random: message')]:
            with self.subTest(line=line), self.assertRaises(ValueError):
                parse_sample(line, 'test:1')


if __name__ == '__main__':
    unittest.main()
