"""用离线集合差统计分版本入库进度。仅按只读模式访问共享库。"""
from collections import Counter
from functools import lru_cache
from contextlib import closing
import sqlite3,struct
from .casc import ROOT,REPORTS,load

@lru_cache(maxsize=1)
def membership(stamp):
    return dict(struct.iter_unpack('>16sI',(REPORTS/'membership.bin').read_bytes()))

def percent(done,total):
    if total<=0:return '未知'
    if done==total:return '100.00%'
    return f'{min(9999,done*10000//total)/100:.2f}%'

def snapshot():
    info=load(REPORTS/'membership.json')
    path=REPORTS/'membership.bin'
    if not info or not path.exists():return {}
    masks=membership(path.stat().st_mtime_ns)
    with closing(sqlite3.connect((ROOT/'library/objects.sqlite').as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        pending=masks.copy()
        for k, in db.execute('select ckey from objects'):
            pending.pop(k,None)
    counts=Counter(pending.values())
    out={}
    for i,b in enumerate(info['versions']):
        if b not in info['totals']:continue
        total=info['totals'][b]
        left=sum(n for mask,n in counts.items() if mask & (1<<i))
        out[b]=dict(missing=left,percent=percent(total-left,total),progress=f'{total-left:,} / {total:,}')
    return out
