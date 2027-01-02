from unittest import TestCase
from irqbench import elapsed as e
from irqbench.elapsed_report import effect, summarize


class Elapsed(TestCase):
    def test_balance(self):
        for i in range(e.BOOTS):
            for case in e.CASES:
                s=list(e.sequence(i,case))
                self.assertEqual(len(s),49)
                for j in range(7):
                    self.assertEqual(set(s[j::7]),set(e.LABELS))
                    self.assertEqual(set(s[j*7:j*7+7]),set(e.LABELS))
                self.assertEqual(sum(len(e.pulses(x)) for x in s),217)
        self.assertLess(e.FIRST+49*e.LENGTH,e.N)
        self.assertTrue(0<min(e.TARGETS)<max(e.TARGETS)<100)

    def test_signed(self):
        rows=[dict(case=k,boot=i,label=x,cycle=j//7,position=j%7,ticks=1000-len(e.pulses(x)))
              for i in range(e.BOOTS) for k in e.CASES for j,x in enumerate(e.sequence(i,k))]
        cycles,boots,stats=summarize(rows)
        self.assertEqual(len(cycles),504)
        self.assertEqual(len(boots),72)
        for b in boots:
            self.assertAlmostEqual(b['slope'],-.1)
            self.assertEqual(b['noise'],0)
            self.assertAlmostEqual(b['16'],-1.6)
        with self.assertRaises(ValueError):
            summarize(rows[:-1])

    def test_null(self):
        v=effect([dict(label=l,ticks=50) for l in e.LABELS])
        self.assertTrue(all(x==0 for x in v.values()))
