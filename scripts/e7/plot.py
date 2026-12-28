import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt,font_manager as fm
import numpy as np,csv
from pathlib import Path
R=Path(__file__).resolve().parent
D=R/'results'
font=R.parent/'thesis_ch5/Regular.otf'
fm.fontManager.addfont(str(font))
mpl.rcParams.update({'font.family':fm.FontProperties(fname=str(font)).get_name(),'axes.unicode_minus':False,'svg.fonttype':'path','axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#91a2b2','font.size':10,'text.color':'#1a3448','axes.labelcolor':'#1a3448','xtick.color':'#344b63','ytick.color':'#344b63'})
def data(n):return list(csv.DictReader(open(D/(n+'.csv'))))
blue='#175e8e';red='#b45520'
fig,axes=plt.subplots(2,2,figsize=(10.5,7.8))
fig.subplots_adjust(left=.1,right=.97,top=.89,bottom=.14,hspace=.62,wspace=.32)
for ax in axes.flat:
 ax.set_axisbelow(True)
 ax.grid(axis='y',color='#d8e3e9',lw=.6)
def title(ax,t):
 ax.set_title(t,loc='left',fontsize=12,pad=13)
ax=axes[0,0]
title(ax,'(a)  安全 IRQ45　触发至返回（S）')
for w,c,s in [('0',red,'REE 跨域'),('1',blue,'TEE 直达')]:
 v=np.sort([float(r['total']) for r in data('samples') if r['world']==w])
 ax.step(v,np.arange(1,len(v)+1)/len(v),color=c,label=s,where='post',lw=1.8)
ax.set(xlabel='虚拟时钟耗时（μs，对数刻度）',ylabel='累计比例',xscale='log',ylim=(0,1.04))
ax.legend(frameon=False,loc='lower right')
ax=axes[0,1]
title(ax,'(b)  1 KiB 零注入　每对启动的 S/B 变化')
ax.axhline(0,color='#627785',lw=.8)
ax.axhline(5,color='#858585',lw=.8,ls='--')
ax.axvline(12.5,color='#c4cdd8',lw=1)
for alg,c,off,marker in [('SHA256',blue,-.1,'o'),('AES-CBC',red,.1,'s')]:
 v=[float(t['pct']) for t in data('pairs') if t['algorithm']==alg]
 ax.scatter(np.arange(1,25)+off,v,c=c,s=14,marker=marker)
ax.set(xticks=[1,6,12,13,18,24],xlabel='配对编号（每轮 12 对）',ylabel='耗时变化（%）')
for ax,n,t in [(axes[1,0],'pooled_summary','(c)  1 KiB 整体开销　S 相对 B'),(axes[1,1],'mix_summary','(d)  1 KiB 安全中断负载　相对 S 零注入')]:
 title(ax,t)
 ax.axhline(0,color='#627785',lw=.8)
 ax.axhline(5,color='#858585',lw=.8,ls='--')
 for alg,c,offset,label in [('SHA256',blue,-.1,'SHA-256'),('AES-CBC',red,.1,'AES-128-CBC')]:
  if n=='pooled_summary':
   keys=['第一轮','第二轮','合并']
   rows=[next(r for r in data(k+'_summary') if r['case']==alg) for k in ['quiet1','quiet2','pooled']]
  else:
   keys=['3','6','12','24','48']
   rows=[r for r in data(n) if r['algorithm']==alg and r['dose']!='0']
  y,lo,hi=[np.array([float(r[k]) for r in rows]) for k in ('pct','low','high')]
  ax.errorbar(np.arange(len(keys))+offset,y,yerr=[y-lo,hi-y],fmt='o' if offset<0 else 's',color=c,label=label,capsize=4,ms=5)
 ax.set(xticks=range(len(keys)),xticklabels=keys,ylabel='耗时变化（%）',xlim=(-.48,len(keys)-.52))
 ax.set_xlabel('合并结果包含 24 对启动' if n=='pooled_summary' else '每 200 次调用的 IRQ45 注入次数')
fig.legend(*axes[1,0].get_legend_handles_labels(),frameon=False,ncol=2,loc='upper right',bbox_to_anchor=(.97,1))
fig.text(.06,.96,'南湖 E7   /   跨域中断与可信业务开销',fontsize=15)
fig.text(.06,.043,'B 为原始 PLIC 与批量 PMP，S 为完整增强系统。下排点为配对变化中位数，误差线为 95% 自举区间，虚线为 5%。',fontsize=9)
for ext in ('png','svg'):fig.savefig(D/('E7.'+ext),dpi=280)
