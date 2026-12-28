"""按写包顺序重算本次构建的索引，无需重新下载或复制归档。"""
from offline import folder,data,home,check,lookup,struct
from storage import cache,put
import sqlite3,shutil
from pathlib import Path

backup=folder/'saved-index'
def recreate():
    seed={}
    for line in (cache/'bc').read_text().splitlines():
        if line.split(' = ')[0] in ('encoding','install','download'):
            e=line.split()[-1]
            seed[bytes.fromhex(e)]=(cache/e).stat().st_size
    seed[bytes.fromhex('3ccfe04945599417f3de95cb0750c8fb')]=(cache/'3ccfe04945599417f3de95cb0750c8fb.probe').stat().st_size
    db=sqlite3.connect((home/'library/objects.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
    db.execute('pragma temp_store=MEMORY')
    db.execute('pragma mmap_size=268435456')
    buckets=[[] for _ in range(16)]
    def records():
        yield from seed.items()
        for e,l in db.execute('select ekey,size from objects order by pack,pos'):
            if e not in seed:
                yield e,l
    serial=addr=0
    def check_size():
        check((data/f'data.{serial:03}').stat().st_size==addr,'库排列已变化')
    for e,l in records():
        l+=30
        if addr+l>1<<30:
            check_size()
            serial+=1
            addr=0
        i=0
        for x in e[:9]:
            i^=x
        i=(i^(i>>4))&15
        buckets[i].append(e[:9]+((serial<<30)+addr).to_bytes(5,'big')+struct.pack('<I',l))
        addr+=l
    check_size()
    backup.mkdir(exist_ok=True)
    for i,rows in enumerate(buckets):
        header=struct.pack('<H6B',7,i,0,4,5,9,30)+(1<<30).to_bytes(8,'big')
        b=struct.pack('<II',16,lookup(header)[0])+header+bytes(8)
        hi=lo=0
        rows.sort()
        for row in rows:
            hi,lo=lookup(row,hi,lo)
        b+=struct.pack('<II',len(rows)*18,hi)+b''.join(rows)
        (backup/f'{i:02x}00000001.idx').write_bytes(b.ljust(2097152,b'\0'))

def reset():
    import time
    files=list(backup.glob('*.idx'))
    check(len(files)==16,'缺少备份')
    old=folder/'history'/str(time.time_ns())
    old.mkdir(parents=True)
    for p in [data/'shmem',*data.glob('*.idx')]:
        if p.exists():
            p.rename(old/p.name)
    for p in files:
        put(data/p.name,p.read_bytes().ljust(2097152,b'\0'))

if __name__=='__main__':
    if not backup.exists():
        recreate()
    reset()
