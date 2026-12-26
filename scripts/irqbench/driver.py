import os
import time
import traceback
from e9.collect import Trace as Base, COMMANDS, profile, put
from .load import DOSES, NAMES, SLOTS, plan

class Trace(Base):
    def trial(self,algorithm,n,dose):
        cmd = f'xtest {COMMANDS[algorithm]} -s 1024 -w 0 -l 1 -v -n {n}'
        row = dict(algorithm=algorithm,n=n,dose=dose,cmd=cmd,slots=[],before=self.status())
        first=self.counter()
        self.child.sendline(cmd+'; echo __SEC_RC__$?')
        self.child.expect(r'Starting test:[^\r\n]+\r',timeout=20)
        row['banner']=self.child.match[0].strip()
        # Gate by committed guest commands, not by a delay after the banner.
        # Each arm uses the same polling loop and one MMIO transaction per slot.
        if n==200:
            deadline=time.monotonic()+5
            for i,target in enumerate(SLOTS):
                while (done:=self.counter()-first)<target:
                    if time.monotonic()>deadline:
                        raise TimeoutError((algorithm,dose,target,done))
                    time.sleep(.0004)
                if i in DOSES[dose]:
                    self.seq+=1
                    self.inject(45,self.seq)
                    seq=self.seq
                else:
                    self.readl(0x30003004)  # non-destructive IRQGEN counter read
                    seq=0
                row['slots'].append([target,done,seq])
        self.child.expect(r'__SEC_RC__(\d+)',timeout=15)
        row['output']=self.child.before
        row['rc']=int(self.child.match[1])
        self.child.expect('# ')
        last=self.counter()
        row.update(first=first,last=last,rows=self.rows(first,last),after=self.status())
        return row


def run(model,path,group,index,cpus):
    path.mkdir(parents=True)
    m=profile(model,group)
    raw=dict(model=m,index=index,group=group,trials=[],started=time.time(),load=os.getloadavg())
    g=Trace(m,path)
    try:
        g.boot()
        raw['affinity']=g.pins(*cpus[:2])
        for alg,arms in plan(index,group):
            for arm in ('warmup',*arms):
                row=g.trial(alg,20 if arm=='warmup' else 200,NAMES.get(arm,0))
                row['arm']=arm
                raw['trials'].append(row)
                put(path/'checkpoint.json',raw)
                if row['rc'] or row['after']['events']!=g.seq:
                    raise RuntimeError((row['rc'],row['after'],g.seq))
        raw['affinity_end']=g.pins(*cpus[:2],apply=False)
    except Exception:
        raw['error']=traceback.format_exc()
        raise
    finally:
        g.close()
        raw['ended']=time.time()
        put(path/'raw.json',raw)
    print(path.name,'collected',round(raw['ended']-raw['started'],1),flush=True)
