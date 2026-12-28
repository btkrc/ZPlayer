"""只读核对每个版本的 Root、引擎和实际对象登记，不启动客户端。"""
from contextlib import closing
import json
import sqlite3
from download import save,lib
from recover import home,cache,decode,root_entries,check

reports=home/'runtime/reports'

def inspect(db,build,root,engine,stored):
    c,=root
    e=root[c][0]
    alias='rootus' if build=='77692' else e
    entries=root_entries(decode((cache/alias).read_bytes(),e,c))
    key=bytes.fromhex(engine['ckey'])
    entries[key]=engine['size']
    entries[bytes.fromhex(c)]=0
    missing=entries.keys()-stored
    result=dict(root=c,engine=engine['ckey'],planned=len(entries),missing=len(missing),
                examples=sorted(k.hex() for k in missing)[:100],engineVerified=False)
    row=db.execute('select ekey,pack,pos,size from objects where ckey=?',(key,)).fetchone()
    if row:
        ek,pack,pos,n=row
        path=(home/pack).resolve()
        check(path.is_relative_to(home),'引擎路径越界')
        with path.open('rb') as f:
            f.seek(pos)
            raw=decode(f.read(n),ek.hex(),key.hex())
        check(len(raw)==engine['size'] and raw[:2]==b'MZ','引擎内容或长度异常')
        result['engineVerified']=True
    return result

def summary(results):
    scans=json.loads((reports/'scan.json').read_text('utf8'))['builds']
    rows=['# 本机历史版本共享资源核对','',
          '范围包括各版 Root 指向的内容、Root 本身及对应原版引擎。对象按 CKey 计数，各版本有重叠。这里只核对对象登记，并单独校验引擎内容，不代表地图可用、签名已验证或完成观战验收。','',
          '| 游戏版本 | 录像数 | 所需对象 | 未登记 | 引擎哈希 |','| --- | ---: | ---: | ---: | --- |']
    for b in sorted(results,key=int,reverse=True):
        info=scans[b]
        item=results[b]
        check({v['root'] for v in info['variants']}=={item['root']},'扫描与资源版本不一致')
        rows.append(f"| {info['version']} | {info['count']} | {item['planned']:,} | {item['missing']} | {'通过' if item['engineVerified'] else '待核对'} |")
    return '\n'.join(rows)+'\n'

def main():
    roots=json.loads((reports/'roots.json').read_text())
    engines=json.loads((reports/'engines.json').read_text())
    results={}
    with closing(sqlite3.connect((lib/'objects.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('begin')
        stored={r[0] for r in db.execute('select ckey from objects')}
        for b,root in roots.items():
            results[b]=inspect(db,b,root,engines[b],stored)
            print(b,'缺少',results[b]['missing'],'引擎校验',results[b]['engineVerified'],flush=True)
    table=summary(results)
    save(reports/'shared-check.json',results)
    (reports/'shared-check.md').write_text(table,'utf8')
    print('对象登记完整',sum(not r['missing'] for r in results.values()),'版本数',len(results))
    return int(any(r['missing'] or not r['engineVerified'] for r in results.values()))
if __name__=='__main__':raise SystemExit(main())
