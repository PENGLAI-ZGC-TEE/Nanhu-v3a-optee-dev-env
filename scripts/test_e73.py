from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from irqbench import e73
from irqbench.e73_summary import render,comparisons,CASES
from irqbench.standard_report import table
from irqbench.unified_report import summarize
from irqbench.unified import schedule,order


class TestLauncher(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def make(self,name,stamp,extra=0):
        p=self.root/name
        p.mkdir()
        for f in e73.REQUIRED:
            (p/f).write_text('{}')
        os.utime(p/'waves.json',(stamp,stamp))
        trials=[]
        audit=[]
        for i in range(12):
            for arm in order(i):
                items=list(schedule(i,arm))
                audit.append(dict(boot=i,arm=arm,batches=len(items),ree=sum(d for k,d in items),tee=0))
                for k,d in items:
                    us=1000 if arm=='B' else 1020+extra+(d/10-8 if d else 0)
                    trials.append(dict(boot=i,case=k,dose=d,arm=arm,us=us))
        pairs,b,d=summarize(trials)
        for file,data in [('B2',b),('D',d),('pairs',pairs),('audit',audit)]:
            table(p/(file+'.csv'),data)
        return p

    def test_compare(self):
        old=self.make('original',1)
        current=self.make('rerun',2,10)
        self.assertEqual(e73.choose(self.root,'latest'),current)
        self.assertEqual(e73.reference(self.root,current,'previous'),old)
        records,info,_=comparisons(current,old)
        self.assertEqual(len(records),36)
        self.assertAlmostEqual(records[0]['change_pp'],1.0)
        self.assertAlmostEqual(records[6]['overhead_pct'],-300/1030)
        self.assertEqual(records[6]['negative'],12)
        self.assertEqual(records[6]['base_us'],records[0]['test_us'])
        with redirect_stdout(StringIO()):
            render(current,old,save=True)
        html=(current/'performance-vs-original.html').read_text()
        self.assertEqual(html.count('<table>'),4)
        self.assertIn('data:image/png;base64,',html)
        self.assertEqual(len((current/'performance-vs-original.csv').read_text().splitlines()),37)
        (old/'plan.json').write_text(json.dumps({'metric':'other'}))
        self.assertIsNone(e73.reference(self.root,current,'previous'))
        with self.assertRaises(ValueError):
            e73.reference(self.root,current,'original')
        (current/'D.csv').write_text('case,dose\n')
        with self.assertRaises(ValueError):
            comparisons(current,None)

    def test_launch(self):
        # Simulate only the outer collection process to check monitor and log lifetimes.
        scripts=self.root/'scripts'
        scripts.mkdir()
        (scripts/'run_e73_waves.sh').write_text(
            'mkdir "$1"; touch "$1/waves.json"; echo "0 B 2001 0 720.123"; sleep 1\n')
        out=self.root/'new'
        with patch.object(e73,'BASE',self.root),patch.object(e73,'ROOT',self.root), \
             patch.object(e73,'sys',executable='/bin/true'),redirect_stdout(StringIO()):
            e73.execute(out)
            self.assertIn('720.123',(self.root/'new.log').read_text())
            with self.assertRaises(ValueError):
                e73.execute(out)
