"""离线重建历史校验范围与版本引用表，只读清单，不读取资源包正文。"""
import hashlib,json,struct,sqlite3,collections
from contextlib import closing
from archives import locations
from recover import home,cache,decode,root_entries,check,encoding,bc,cc,md,u
from download import lib,save

reports=home/'runtime/reports'
plan=reports/'verification.bin'
fmt=struct.Struct('>16sQ16sI16sQB')
def read(path):
    return json.loads(path.read_text('utf-8-sig'))

def config(name,key):
    raw=(cache/name).read_bytes()
    check(md(raw)==key,'配置校验失败')
    return dict((a,b.split()) for a,b in (s.split(' = ',1) for s in raw.decode().splitlines() if ' = ' in s))

def targets():
    roots=read(reports/'roots.json')
    engines=read(reports/'engines.json')
    result={}
    for i,b in enumerate(sorted(roots,key=int)):
        c,=roots[b]
        result[b]=dict(bit=1<<i,root=c,encoding=roots[b][c][0],engine=engines[b]['ckey'])
    check(len(result)<=63,'版本位图超出范围')
    return result

def startup_keys(data):
    # 按早期 89566 宿主试验的下载标签判定来源。
    check(data[:5]==b'DL\x01\x10\0','下载清单格式不符')
    n=u(data[5:9])
    pos=11+22*n
    tags={}
    for _ in range(u(data[9:11])):
        j=data.index(0,pos)
        tags[data[pos:j].decode()]=data[j+3:j+3+(n+7)//8]
        pos=j+3+(n+7)//8
    for i in range(n):
        j=11+22*i
        mask=128>>(i%8)
        if data[j+21]==0 and not tags['code'][i//8]&mask and all(tags[t][i//8]&mask for t in ('Windows','CN','zhCN')):
            yield data[j:j+16]

def build():
    versions=targets()
    masks={}
    for b,v in versions.items():
        c,e=v['root'],v['encoding']
        path=cache/('rootus' if b=='77692' else e)
        keys=set(root_entries(decode(path.read_bytes(),e,c)))
        v['rootObjects']=len(keys)
        keys.update((bytes.fromhex(c),bytes.fromhex(v['engine'])))
        if b=='77692':
            keys.update(bytes.fromhex(k) for name,k in read(reports/'install-B89566.json').items()
                        if name.startswith('Support64/') and (home/'client'/name).is_file())
        bit=v['bit']
        v['planned']=len(keys)
        for k in keys:masks[k]=masks.get(k,0)|bit
        del keys
        print(b,v['planned'],flush=True)
    cfg=config('bc',bc)
    def blob(name):
        c,e=cfg[name]
        return decode((cache/e).read_bytes(),e,c)
    en=encoding(blob('encoding'))
    loc=locations(config('cc',cc))
    union=lib/'union-30.bin'
    batch={c:(e,n,a,o) for a,o,n,c,e in struct.iter_unpack('>16sQI16s16s',union.read_bytes())}
    check(batch.keys()<=masks.keys(),'合并清单含未知引用')
    base=versions['77692']['bit']
    counts=collections.Counter()
    sizes=collections.Counter()
    temp=plan.with_suffix('.tmp')
    with temp.open('wb') as out:
        for k,mask in sorted(masks.items()):
            source=1 if mask&base else 2 if k in batch else 0
            values=en.get(k,b'')
            e=next((values[i:i+16] for i in range(0,len(values),16) if values[i:i+16] in loc),None)
            check(e is not None,'本地索引无法定位 '+k.hex())
            a,o,n=loc[e]
            if k in batch:check(source==2 and batch[k]==(e,n,bytes.fromhex(a),o),'批次映射不符')
            out.write(fmt.pack(k,mask,e,n,bytes.fromhex(a),o,source))
            counts[source]+=1
            sizes[source]+=n
    del en,loc
    selected=set(startup_keys(blob('download')))
    known=set(read(lib/'77692-minimal-integrity.json')['observedKeys'])
    extras=[]
    with closing(sqlite3.connect((lib/'objects.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        for k,e,p in db.execute('select ckey,ekey,pack from objects'):
            mask=masks.get(k,0)
            if mask&base or k in batch:continue
            extras.append(dict(ckey=k.hex(),ekey=e.hex(),pack=p,startup89566=e in selected,observed=e.hex() in known,
                hostRoot=e.hex()=='3ccfe04945599417f3de95cb0750c8fb',versions=[b for b,v in versions.items() if v['bit']&mask]))
    save(reports/'extra-objects.json',extras)
    temp.replace(plan)
    meta=dict(versions=versions,counts=dict(counts),sizes=dict(sizes),sha256=hashlib.sha256(plan.read_bytes()).hexdigest())
    save(reports/'verification-plan.json',meta)
    print(counts,sizes,'额外',len(extras),'引用',sum(bool(x['versions']) for x in extras))

if __name__=='__main__':build()
