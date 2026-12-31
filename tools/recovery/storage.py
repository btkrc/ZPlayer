"""生成原生 CASC 分卷及本地索引，供增量组装和离线恢复复用。"""
import shutil
import struct
from recover import check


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
    """按原有物理地址续写索引，在目标目录生成新增分卷。"""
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
