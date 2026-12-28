"""估算全版本 CKey 并集。只读本地索引，不联网。"""
from survey import *
from download import split
import gc
def main():
    roots=json.loads((reports/'roots.json').read_text())
    exe=json.loads((reports/'engines.json').read_text())
    db=sqlite3.connect((home/'library/objects.sqlite').as_uri()+'?mode=ro',uri=True)
    stored={c[0] for c in db.execute('select ckey from objects')}
    wanted=set()
    for b,row in roots.items():
        c=next(iter(row))
        e=row[c][0]
        if b=='77692':continue
        d=decode_local(cache/e,e,c)
        keys=root_entries(d)
        wanted.update(k for k in keys if k not in stored)
        wanted.add(bytes.fromhex(c))
        wanted.add(bytes.fromhex(exe[b]['ckey']))
        del d,keys
    wanted.difference_update(stored)
    del stored
    gc.collect()
    cfg=config(bc,'bc')
    en=encoding(fetch(cfg['encoding'][1],cfg['encoding'][0]))
    loc=locations(config(cc,'cc'))
    jobs=[]
    for c in wanted:
        keys=en.get(c,b'')
        for i in range(0,len(keys),16):
            e=keys[i:i+16]
            if e in loc:
                jobs.append((*loc[e],c,e))
                break
    jobs.sort()
    plan=dict(objects=len(wanted),unmapped=len(wanted)-len(jobs),encoded=sum(r[2] for r in jobs),merged=sum(j[2]-j[1] for j in split(jobs,set())))
    save(reports/'union.json',plan)
    print(plan,flush=True)
    return jobs
def decode_local(p,e,c):
    from recover import decode
    return decode(p.read_bytes(),e,c)
if __name__=='__main__':main()

