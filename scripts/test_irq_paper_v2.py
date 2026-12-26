import unittest
from paper_v2.checks import route, sequence, SEQS, integrity, state_machine
from paper_v2.report import paired


def event():
    return dict(irq=45,ctx=0,ws=0,sec=1,t0=1,t1=2,t2=3,t3=4,t4=5,t5=6,t6=7,
                gpr=0,pc=1,satp=1,sie=1,privilege=1,sequence=1,last=1)


class PaperTests(unittest.TestCase):
    def test_world_matters(self):
        x=event()
        route(x,0,45)
        x.update(ctx=1,ws=1)
        route(x,1,45)
        with self.assertRaises(ValueError):
            route(x,0,45)

    def test_failure_modes(self):
        for k,v in [('pc',0),('gpr',4),('t1',0),('satp',0),('last',2),('sec',0)]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                route(dict(event(),**{k:v}),0,45)

    def test_sequence_ack(self):
        rows=[]
        for i,(n,accepted) in enumerate(zip(SEQS,[1,1,1,1,1,2,3,4,4,5,6,7,8])):
            rows.append(dict(event(),sequence=n,last=n,last_word=2*n+1,handled=i+1,
                             state=dict(events=accepted,last_sequence=accepted,
                                        unexpected_events=i+1-accepted)))
        sequence(rows)
        rows[2]['handled']=2
        with self.assertRaises(ValueError):
            sequence(rows)

    def test_busy_needs_pending(self):
        raw=[dict(track=0,pending=0,step='idle',claim=None,other=0),
             dict(track=183,pending=0,step='claim45',claim=45,other=0),
             dict(track=183,pending=0,step='pending43',claim=None,other=0)]
        with self.assertRaisesRegex(ValueError,'pending43'):
            state_machine(dict(raw=raw,eligible=[0x2800,0x2800,0,0,2,3],
                               saved=[],restored=[],initial={},final={}),'')

    def test_no_overlap(self):
        trials=[]
        for rate in [0,10,50,100]:
            trials.append(dict(rate=rate,before=[0]*11,after=[0]*5+[rate,1,0,0,0,0],
                          status=dict(workload_errors=0,memory_errors=0,
                                      workload_start_tick=10,workload_end_tick=20),
                          events=[dict(event(),irq=44,ctx=1,ws=1,sec=0)]*rate))
        with self.assertRaisesRegex(ValueError,'outside workload'):
            integrity(trials)

    def test_boot_pairs(self):
        p=[dict(test='x',boot=i,arm='B'+str(j),us=(i+1)*(j+1),mib_s=None)
           for i in range(10) for j in range(3)]
        self.assertEqual([r['estimate'] for r in paired(p)],[100,50])
        with self.assertRaises(ValueError):
            paired(p[:-1])
        with self.assertRaises(ValueError):
            paired(p+[p[-1]])
