import copy
import unittest

from irq_security_examples import IN_SERVICE_REQUIRED_CHECKS, evaluate


def row(case, **values):
    return {'case': case, **values}


class ExampleVerdictTests(unittest.TestCase):
    def evidence(self):
        baseline = {n: row(n) for n in range(1, 11)}
        hardened = {n: row(n) for n in range(1, 11)}
        for n in (3, 4, 5, 6):
            baseline[n].update(actual='succeed')
            hardened[n].update(actual='blocked', state_unchanged=1)
        hardened[8].update(result='PASS', sequence_trace=[
            {'actual_action': x} for x in
            ('accept', 'reject', 'reject', 'reject', 'reject', 'accept')])
        hardened[9].update(result='PASS', trials=[
            {'injected': n, 'tee_handled': n, 'memory_errors': 0,
             'workload_errors': 0, 'exit_code': 0} for n in (10, 50, 100)])
        hardened[10].update(result='PASS', injected=16, linux_claim=0,
                            counts={'m_claim': 16, 'tee_handle': 16,
                                    'm_complete': 16})
        hardened[11] = row(11, result='PASS',
                           checks={name: True for name in IN_SERVICE_REQUIRED_CHECKS},
                           in_service_trace=[{'step': 'claim', 'track': 0xb7}])
        return baseline, hardened

    def test_complete_evidence_passes(self):
        self.assertTrue(all(x['result'] == 'PASS'
                            for x in evaluate(*self.evidence())))

    def test_missing_or_mismatched_evidence_never_passes(self):
        for mutation in ('linux_claim', 'state_changed', 'trace', 'lost_irq',
                         'in_service', 'missing_in_service_check'):
            baseline, hardened = copy.deepcopy(self.evidence())
            if mutation == 'linux_claim':
                hardened[10]['linux_claim'] = 1
            elif mutation == 'state_changed':
                hardened[5]['state_unchanged'] = 0
            elif mutation == 'trace':
                hardened[8].pop('sequence_trace')
            elif mutation == 'lost_irq':
                hardened[9]['trials'][1]['tee_handled'] -= 1
            elif mutation == 'in_service':
                hardened[11]['checks']['claim_sets_in_service'] = False
            else:
                hardened[11]['checks'].pop('wrong_irq_preserves_state')
            self.assertIn('INCOMPLETE', [x['result'] for x in evaluate(baseline, hardened)])


if __name__ == '__main__':
    unittest.main()
