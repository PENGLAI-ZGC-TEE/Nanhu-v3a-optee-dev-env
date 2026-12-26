"""Paper figures; both vector and raster outputs use replayed records."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from .checks import STAGES

NAVY='#183654'
BLUE='#176DA1'
TEAL='#088775'
AMBER='#C76526'


def draw(dest,data,t):
    plt.rcParams.update({'font.size':10,'text.color':NAVY,'axes.labelcolor':NAVY,
        'axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#9FACB6',
        'axes.titleweight':'bold','axes.titlepad':17,'svg.fonttype':'none',
        'xtick.color':NAVY,'ytick.color':NAVY,'pdf.fonttype':42})
    pdf=PdfPages(dest/'figures.pdf')
    def panel(title):
        fig,ax=plt.subplots(figsize=(8.2,4.6),layout='constrained')
        ax.set_title(title,loc='left',fontsize=14)
        ax.set_axisbelow(True)
        ax.grid(axis='y',color='#DFE9EE',linewidth=.7)
        return fig,ax
    def save(num):
        for ext in ['svg','png']:
            fig.savefig(dest/f'fig{num}.{ext}',dpi=190)
        pdf.savefig(fig)
        plt.close(fig)
    fig,ax=panel('IRQ45   /   One observed REE-to-TEE transaction')
    x=data['E8-latency']['00']['raw'][20]
    names=['IRQGEN','M trap','M claim','TEE entry','TEE exit','M complete','M return']
    y=[0,1,1,2,2,1,1]
    ax.set_yticks([0,1,2],['Device','Machine','OP-TEE'])
    for i in range(7):
        if i:
            ax.annotate('',(i,y[i]),(i-1,y[i-1]),arrowprops=dict(arrowstyle='->',color=BLUE,lw=2))
        ax.scatter(i,y[i],s=70,color=TEAL)
        ax.text(i,y[i]+.16,names[i],ha='center',fontsize=9)
    ax.set_xticks(range(7),[f"T{i}\n{(x['t'+str(i)]-x['t0'])/10:.1f}" for i in range(7)])
    ax.set(xlim=(-.55,6.55),ylim=(-.28,2.48),xlabel='Event order   /   elapsed virtual time (µs), boot 00, index 20')
    save(1)
    fig,ax=panel('Interrupt ownership   /   10 independent boots')
    a=np.zeros((4,3),int)
    for r in data['E1-routing'].values():
        for x in r['raw']:
            a[2*x['world']+(x['irq']==44),0 if x['ctx']==0 else 1+x['ws']]+=1
    ax.imshow(a,cmap='Blues',vmin=0,vmax=1200,aspect='auto')
    ax.set_xticks(range(3),['M context','S context · REE','S context · TEE'])
    ax.set_yticks(range(4),['REE / IRQ45','REE / IRQ44','TEE / IRQ45','TEE / IRQ44'])
    ax.grid(False)
    for i,j in np.ndindex(a.shape):
        ax.text(j,i,str(a[i,j]),ha='center',va='center',color='white' if a[i,j] else NAVY,fontsize=15)
    ax.set_xlabel('Claims by active domain. OP-TEE drops IRQ44 after claim.')
    save(2)
    fig,ax=panel('Two pending sources   /   PLIC service ownership')
    rr=data['E5-state-machine']['00']['raw']
    for idx,(label,vals) in enumerate([('IRQ45 busy',[v['track']==183 for v in rr]),
            ('IRQ43 pending',[bool(v['pending']&2048) for v in rr]),
            ('IRQ43 busy',[v['track']==175 for v in rr])]):
        y=np.array(vals)*.6+2-idx
        ax.step(range(7),y,where='post',lw=2,color=[BLUE,TEAL,AMBER][idx])
        ax.scatter(range(7),y,color=[BLUE,TEAL,AMBER][idx])
    ax.set_yticks([2.3,1.3,.3],['IRQ45 busy','IRQ43 pending','IRQ43 busy'])
    ax.set_xticks(range(7),['Idle','Claim 45','Inject 43','Claim = 0','End 45','Claim 43','End 43'])
    ax.set_xlabel('Normal model, hart stopped   /   high = asserted')
    save(3)
    fig,ax=panel('Trusted workload   /   observed IRQ44 overlap')
    for i,hz in enumerate([0,10,50,100]):
        group=[x for x in t['workload'] if x['hz']==hz]
        values=[x['loops']/1000 for x in group]
        ax.scatter(i+np.linspace(-.12,.12,10),values,color=BLUE)
        ax.hlines(np.median(values),i-.18,i+.18,color=TEAL,lw=3)
    ax.set_xticks(range(4),['0','10','50','100'])
    ax.set(xlabel='Requested IRQ44 rate (Hz)   /   0 computation or memory errors',
           ylabel='Combined workload iterations (thousands per 2 s)')
    save(4)
    fig,ax=panel('IRQ45 latency   /   additive mean stage times')
    left=np.zeros(2)
    for stage,c in zip(STAGES,[NAVY,BLUE,'#4E9ECE',TEAL,'#72BDA6',AMBER]):
        v=np.array([x['mean'] for x in t['latency'] if x['stage']==stage])
        ax.barh([1,0],v,left=left,label=stage.replace('_',' '),color=c,height=.4)
        left+=v
    ax.set_yticks([1,0],['REE','TEE'])
    ax.set_xlabel('Virtual time (µs)')
    ax.legend(ncol=3,loc='upper center',bbox_to_anchor=(.5,-.15),frameon=False)
    save(5)
    fig,ax=panel('IRQ45 total latency   /   empirical CDF')
    for w,c in enumerate([BLUE,TEAL]):
        v=sorted(x['total'] for x in t['samples'] if x['world']==w and not x['warmup'])
        ax.step(v,np.arange(1,len(v)+1)/len(v),where='post',label=['REE','TEE'][w],color=c,lw=2)
    ax.set(xlabel='Virtual time (µs)',ylabel='Cumulative fraction',ylim=(0,1.03))
    ax.legend(frameon=False)
    save(6)
    fig,ax=panel('Business latency   /   paired median change and 95% CI')
    tests=['AES-CBC-'+str(v) for v in (64,256,1024,4096)]+['SHA256-'+str(v) for v in (64,256,1024,4096)]
    tests+=['benchmark_'+str(v)+'-1048576' for v in (1001,1002,1003)]
    for i,(k,c) in enumerate([('B1/B0',BLUE),('B2/B1',AMBER)]):
        v={x['test']:x for x in t['paired'] if x['metric']=='us' and x['contrast']==k}
        m,lo,hi=[np.array([v[test][key] for test in tests]) for key in ['estimate','low','high']]
        ax.errorbar(m,np.arange(len(m))+.22*i,xerr=[m-lo,hi-m],fmt='o',ms=4,color=c,label=k,capsize=2)
    ax.axvline(0,color=NAVY,lw=.75)
    ax.set_yticks(range(len(tests)),tests[:8]+['Write 1 MiB','Read 1 MiB','Rewrite 1 MiB'])
    ax.invert_yaxis()
    ax.set_xlabel('Latency change (%)   /   positive = slower')
    ax.legend(loc='upper center',bbox_to_anchor=(.5,-.15),ncol=2,frameon=False)
    save(7)
    fig,ax=panel('Sustained IRQ45 delivery   /   100 events per window')
    for (k,r),color in zip(data['E10-stability'].items(),[TEAL,BLUE,AMBER]):
        v=np.array([(x['t6']-x['t0'])/10 for x in r['raw']]).reshape(-1,100)
        ax.plot(np.arange(100,10001,100),np.median(v,axis=1),label='Boot '+k,color=color,lw=1.4)
    ax.set(xlabel='Acknowledged IRQ45 count',ylabel='Window median (µs)')
    ax.legend(frameon=False,ncol=3)
    save(8)
    pdf.close()
