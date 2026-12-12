import copy
import unittest
from run_irq_multisource_study import OUT, verdict
import json

class MultiSourceEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads((OUT/'study-04.json').read_text())['results']
    def test_all_six_runs_have_raw_correspondence(self):
        self.assertEqual(len(self.rows),6)
        for r in self.rows:
            self.assertEqual(verdict(r),'PASS')
            t={x['step']:x for x in r['trace']}
            self.assertEqual(t['claim45']['claim'],45)
            self.assertEqual(t['inject43']['pending_word1'] & 2048,2048)
            expected=0 if r['model']=='normal' else 43
            self.assertEqual(t['busy_claim']['claim'],expected)
            self.assertEqual(t['busy_claim']['track_m'],183 if expected==0 else 175)
            if expected==0:self.assertEqual(t['claim43_after_release']['claim'],43)
            self.assertEqual(r['before'],r['after'])
    def test_missing_or_false_assertion_fails(self):
        for r in self.rows:
            for key in r['checks']:
                x=copy.deepcopy(r);x['checks'].pop(key)
                self.assertEqual(verdict(x),'FAIL')
                x=copy.deepcopy(r);x['checks'][key]=False
                self.assertEqual(verdict(x),'FAIL')
    def test_pair_diff_is_only_guard(self):
        a=(OUT/'models/normal/sifive_plic.c').read_text()
        b=(OUT/'models/ablation/sifive_plic.c').read_text()
        self.assertEqual(a.replace('    if (plic->irq_track[addrid].in_service) {\n        return 0;\n    }','    /* EXPERIMENT ONLY: target-level busy claim guard removed. */'),b)
    def test_raw_mutations_and_timeout_never_pass(self):
        for r in self.rows:
            for mutation in ['model','pending','claim','eligibility','timeout','missing']:
                x=copy.deepcopy(r)
                if mutation=='model':x['model']='unknown'
                elif mutation=='timeout':x['error']='timeout'
                elif mutation=='missing':x.pop('trace')
                elif mutation=='eligibility':x['eligibility']['0x3c002004']=0
                elif mutation=='pending':next(t for t in x['trace'] if t['step']=='inject43')['pending_word1']=0
                else:next(t for t in x['trace'] if t['step']=='busy_claim')['claim']=99
                self.assertEqual(verdict(x),'FAIL')

if __name__=='__main__':unittest.main()
