import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
from recover import *
from archives import locations
from collections import Counter,defaultdict
cfg=config(bc,'bc')
d=fetch(cfg['download'][1],cfg['download'][0])
n=u(d[5:9])
i=11+22*n
tags={}
for _ in range(u(d[9:11])):
    j=d.index(0,i)
    tags[d[i:j].decode()]=d[j+3:j+3+(n+7)//8]
    i=j+3+(n+7)//8
loc=locations(config(cc,'cc'))
def selected(i):
    return all(tags[t][i//8] & (128>>(i%8)) for t in ('Windows','zhCN','CN'))
stats=Counter()
counts=Counter()
ar=defaultdict(list)
for i in range(n):
    j=11+22*i
    e=d[j:j+16]
    if e not in loc:
        continue
    k,o,l=loc[e]
    if k.startswith('99c1f') and o in [46190594,46194389,45620670]:
        print(i,d[j+21],o,l,[t for t,b in tags.items() if b[i//8] & (128>>(i%8))])
    if selected(i):
        pr=d[j+21]
        stats[pr]+=l
        counts[pr]+=1
        if pr==0:
            ar[k].append((o,l))
print(stats,counts,len(ar))
print(sorted([(sum(s for o,s in a),k,len(a)) for k,a in ar.items()],reverse=True)[:6])
