"""按 blizzget 的本地 CASC 记录格式构建独立测试目录。"""
from recover import *
import shutil


def lookup(data,seed=0,low=0):
    # Jenkins lookup3，索引头及每条索引记录均为 13 至 24 字节。
    mask=0xffffffff
    def rot(x,n):
        return ((x<<n)|(x>>(32-n)))&mask
    a=b=c=(0xdeadbeef+len(data)+seed)&mask
    c=(c+low)&mask
    x,y,z=struct.unpack_from("<III",data)
    a,b,c=(a+x)&mask,(b+y)&mask,(c+z)&mask
    for shift in (4,6,8,16,19,4):
        a=((a-c)&mask)^rot(c,shift)
        c=(c+b)&mask
        a,b,c=b,c,a
    x,y,z=struct.unpack("<III",data[12:].ljust(12,b"\0"))
    a,b,c=(a+x)&mask,(b+y)&mask,(c+z)&mask
    for shift in (14,11,25,16,4,14,24):
        c=((c^b)-rot(b,shift))&mask
        a,b,c=b,c,a
    return b,a


def put(path,b):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        check(path.read_bytes()==b,"拒绝覆盖 "+str(path))
    else:
        with path.open('xb') as f:
            f.write(b)


def pack(folder,objects,extra=(),*,first_volume=0,existing=None):
    from itertools import chain
    folder.mkdir(parents=True,exist_ok=True)
    # 增量组装在新目录生成完整索引，既有记录的物理位置保持不变。
    buckets=[[] for _ in range(16)] if existing is None else existing
    serial=first_volume-1
    file=None
    try:
        for key,path in chain(objects.items(),extra):
            e=bytes.fromhex(key)
            bucket=0
            for byte in e[:9]:
                bucket^=byte
            bucket=(bucket^(bucket>>4))&15
            size=(len(path) if isinstance(path,bytes) else path.stat().st_size)+30
            if not file or file.tell()+size>0x40000000:
                if file:
                    file.close()
                serial+=1
                file=(folder/f'data.{serial:03}').open('xb')
            addr=(serial<<30)+file.tell()
            buckets[bucket].append(e[:9]+addr.to_bytes(5,'big')+struct.pack('<I',size))
            file.write(e[::-1]+struct.pack('<I10x',size))
            if isinstance(path,bytes):
                file.write(path)
            else:
                with path.open('rb') as src:
                    shutil.copyfileobj(src,file)
    finally:
        if file:
            file.close()
    for i,bucket in enumerate(buckets):
        header=struct.pack('<H6B',7,i,0,4,5,9,30)+(0x40000000).to_bytes(8,'big')
        chunk=struct.pack('<II',16,lookup(header)[0])+header+bytes(8)
        h=low=0
        bucket.sort()
        for row in bucket:
            h,low=lookup(row,h,low)
        chunk+=struct.pack('<II',18*len(bucket),h)+b''.join(bucket)
        put(folder/f'{i:02x}00000001.idx',chunk.ljust(0xa0000,b'\0'))


def assemble(client,bulk=False,partial=False):
    data=client/'HeroesData'
    cfg=config(bc,'bc')
    cdn=config(cc,'cc')
    for k,name in [(bc,'bc'),(cc,'cc'),(cfg['patch-config'][0],'pc')]:
        put(data/'config'/k[:2]/k[2:4]/k,fetch(k,alias=name))
    for k in cdn['archives']+cdn['file-index']:
        b=(cache/'fileindex' if k in cdn['file-index'] else cache/'indices'/(k+'.index')).read_bytes()
        check(md(b[-28:])==k,'索引键错误')
        put(data/'indices'/(k+'.index'),b)
    for k in cdn['patch-archives']+cdn['patch-file-index']:
        b=(cache/(k+'.index')).read_bytes()
        check(md(b[-28:])==k,'补丁索引键错误')
        put(data/'indices'/(k+'.index'),b)
    objects={}
    for key in ('encoding','install','download'):
        c,e=cfg[key]
        fetch(e,c)
        objects[e]=cache/e
    for e,c,name in [('3754b19843ce5a2862f0a8dddfc30e5f','894aadafa4b36e176cd13fe490eb5b1e','rootus'),
                     ('3ccfe04945599417f3de95cb0750c8fb',cfg['root'][0],'3ccfe04945599417f3de95cb0750c8fb.probe'),
                     ('bbed81d17d8844cc954ef19fd58b20a3','a7cf0ca8acae4514665adaf86fd0667f',None)]:
        fetch(e,c,name)
        objects[e]=cache/(name or e)
    def more():
        from bulk import folder,plan,verify
        seen=set(objects)
        for k,a,b,rows in plan():
            path=folder/f'{k}-{a}-{b}'
            if not path.exists() and partial:
                continue
            buf=path.read_bytes()
            verify(buf,rows,a)
            for off,size,e in rows:
                if e not in seen:
                    yield e,buf[off-a:off-a+size]
                    seen.add(e)
        print("已写入对象",len(seen))
    if client!=home/'client':
        for name in ['Versions','Support64']:
            for src in (home/'client'/name).rglob('*'):
                if src.is_file():
                    put(client/src.relative_to(home/'client'),src.read_bytes())
    pack(data/'data',objects,more() if bulk else ())
    info='Branch!STRING:0|Active!DEC:1|Build Key!HEX:16|CDN Key!HEX:16|Install Key!HEX:16|IM Size!DEC:4|CDN Path!STRING:0|CDN Hosts!STRING:0|Tags!STRING:0|Armadillo!STRING:0|Last Activated!STRING:0|Version!STRING:0|Keyring!HEX:16|KeyService!STRING:0|Product!STRING:0\n'
    info+=f"cn|1|{bc}|{cc}|{cfg['install'][1]}|55581|tpr/Hero-Live-a|127.0.0.1|Windows x86_64 zhCN text?zhCN speech?|||2.55.3.89566|||hero\n"
    put(client/'.build.info',info.encode())


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--name',default='offline')
    p.add_argument('--partial',action='store_true')
    p.add_argument('--seed',action='store_true')
    args=p.parse_args()
    check(re.fullmatch('[a-zA-Z0-9_-]+',args.name) and args.name not in ('replay','research','samples'),'请使用新目录名')
    dest=home/args.name
    check(not dest.exists(),'拒绝覆盖现有目录')
    assemble(dest,not args.seed,args.partial)
