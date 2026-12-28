"""按本机 Root 查实际已登记内容键。表中计数不等同于复核完成。"""
import json,sqlite3,struct,sys
from pathlib import Path
from recover import home,cache,decode,root_entries
from download import save
reports=home/'runtime/reports'
lib=home/'library'
fmt=struct.Struct('>16sQI16s16s')
def make():
    roots=json.loads((reports/'roots.json').read_text())
    engines=json.loads((reports/'engines.json').read_text())
    keys={c:0 for a,o,n,c,e in fmt.iter_unpack((lib/'union-30.bin').read_bytes())}
    versions=list(roots)
    totals={}
    for i,b in enumerate(versions):
        if b=='77692':continue
        c=next(iter(roots[b]))
        e=roots[b][c][0]
        table=root_entries(decode((cache/e).read_bytes(),e,c))
        table[bytes.fromhex(c)]=0
        table[bytes.fromhex(engines[b]['ckey'])]=0
        totals[b]=len(table)
        for k in keys.keys() & table.keys():keys[k]|=1<<i
        del table
    if not all(keys.values()):raise ValueError('共享对象归属不完整')
    path=reports/'membership.bin'
    with path.with_suffix('.bin.tmp').open('wb') as f:
        for c,mask in keys.items():f.write(struct.pack('>16sI',c,mask))
    save(reports/'membership.json',dict(versions=versions,totals=totals))
    path.with_suffix('.bin.tmp').replace(path)
    print(len(keys))
if __name__=='__main__':make()

