"""只补历史版本索引。按 CKey 估算复用，不把存在当作校验通过。"""
import sqlite3
import concurrent.futures
from archives import locations
from recover import home,fetch,cache,encoding,root_entries,config,bc,cc,json
from download import save
reports=home/'runtime/reports'

def survey():
    roots=json.loads((reports/'roots.json').read_text())
    engines=json.loads((reports/'engines.json').read_text())
    cfg=config(bc,'bc')
    en=encoding(fetch(cfg['encoding'][1],cfg['encoding'][0]))
    loc=locations(config(cc,'cc'))
    db=sqlite3.connect((home/'library/objects.sqlite').as_uri()+'?mode=ro',uri=True)
    stored={r[0]:r[1] for r in db.execute('select ckey,size from objects')}
    def get(build):
        c=next(iter(roots[build]))
        e=roots[build][c][0]
        alias='rootus' if build=='77692' else e
        entry=loc.get(bytes.fromhex(e))
        try:
            if not (cache/alias).is_file() and (not entry or entry[2]>40000000):
                raise ValueError('索引大小不明或超过预算')
            span=entry if entry and entry[0]!=e else None
            fetch(e,c,alias,span=span,size=entry[2] if entry else None)
            return c,e,alias
        except Exception as exc:
            print(build,str(exc)[:200],flush=True)
    out={}
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        futures={pool.submit(get,b):b for b in roots}
        for future in concurrent.futures.as_completed(futures):
            build=futures[future]
            result=future.result()
            if not result:continue
            c,e,alias=result
            keys=root_entries(fetch(e,c,alias))
            keys[bytes.fromhex(c)]=0
            keys[bytes.fromhex(engines[build]['ckey'])]=0
            reuse=missing=cost=0
            for k in keys:
                if k in stored:
                    reuse+=1
                    continue
                val=en.get(k,b'')
                span=next((loc[val[i:i+16]] for i in range(0,len(val),16) if val[i:i+16] in loc),None)
                if span:cost+=span[2]
                else:missing+=1
            out[build]=dict(total=len(keys),shared=reuse,unknown=missing,increment=cost)
            print(build,out[build],flush=True)
            save(reports/'survey.json',out)
            del keys
if __name__=='__main__':survey()
