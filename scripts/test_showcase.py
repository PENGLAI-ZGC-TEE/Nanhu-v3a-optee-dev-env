import tempfile
import unittest
from pathlib import Path
from irq_showcase import verify
from irq_sensitivity import selection, change


class ShowcaseTest(unittest.TestCase):
    def test_policy_trace(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            serial=base/'serial.log'
            log=base/'qemu.log'
            serial.write_text('[ree-plic] claim cpu=0 hwirq=44\n[ree-plic] eoi cpu=0 hwirq=44\n')
            text=''
            for irq,ctx,mode,sec in [(44,1,'S',0),(45,0,'M',1)]:
                for op in ['claim','complete']:
                    text+=f'plic-tee {op}: ctx={ctx} hart=0 mode={mode} irq={irq} sec={sec} ws=0\n'
                text+=f'PV2 {irq} {ctx} 0 {sec} 1 2 3 4 5 0 1 1 1 1\n'
            expected=[(44,1,0),(45,0,0)]
            log.write_text(text)
            self.assertEqual(len(verify(base,expected)),2)
            for altered in [text.replace('complete','missing'),text.replace('PV2 45 0','PV2 45 1'),
                            text.replace('5 0 1','5 3 1'),text.replace('3 4 5','3 6 5')]:
                log.write_text(altered)
                with self.assertRaises(ValueError):
                    verify(base,expected)
            log.write_text(text)
            serial.write_text('')
            with self.assertRaises(ValueError):
                verify(base,expected)

    def test_bias(self):
        self.assertAlmostEqual(change(99,100),-1)
        r=selection([-2,-1,1,2])
        self.assertEqual(r['full'],0)
        self.assertEqual(r['nonnegative_only'],1.5)
        self.assertIsNone(selection([-1])['nonnegative_only'])


if __name__=='__main__':
    unittest.main()
