import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
"""按 Windows、国服、简体中文和优先级筛选，构建可校验的 CDN 区间。"""
from recover import *
from archives import locations
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import threading
import time

folder=cache/'bulk'
folder.mkdir(exist_ok=True)
lock=threading.Lock()
limit=10_000_000_000
ledger=folder/'traffic.txt'


def plan():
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
    ar=defaultdict(list)
    for i in range(n):
        j=11+22*i
        if d[j+21]!=0 or not all(tags[t][i//8] & (128>>(i%8)) for t in ('Windows','zhCN','CN')):
            continue
        e=d[j:j+16]
        k,o,l=loc[e]
        ar[k].append((o,l,e.hex()))
    groups=[]
    for k,rows in ar.items():
        begin=end=-1
        for o,l,e in sorted(rows):
            if begin<0 or o-end>262144 or o+l-begin>32*1024**2:
                begin=o
                groups.append([k,o,o+l,[]])
            end=o+l
            groups[-1][2]=end
            groups[-1][3].append((o,l,e))
    groups.sort(key=lambda g:g[1]-g[2])
    print(len(groups),sum(g[2]-g[1] for g in groups),sum(len(g[3]) for g in groups),flush=True)
    return groups


def verify(data,rows,begin):
    for o,l,e in rows:
        b=data[o-begin:o-begin+l]
        check(b[:4]==b'BLTE' and len(b)==l,'对象截断 '+e)
        n=u(b[4:8])
        check(md(b[:n] if n else b)==e,'编码键错误 '+e)
        if n:
            pos=n
            for i in range(12,n,24):
                size=u(b[i:i+4])
                check(hashlib.md5(b[pos:pos+size]).digest()==b[i+8:i+24],'分块错误 '+e)
                pos+=size
            check(pos==l,'长度错误 '+e)


def get(group):
    k,a,b,rows=group
    path=folder/f'{k}-{a}-{b}'
    if path.exists():
        verify(path.read_bytes(),rows,a)
        return
    part=path.with_suffix('.part')
    errors=[]
    for h in hosts:
        start=a+(part.stat().st_size if part.exists() else 0)
        if start<b:
            need=b-start
            with lock:
                used=int(ledger.read_text()) if ledger.exists() else 0
                if used+need>limit:
                    return [path.name,'流量上限']
                ledger.write_text(str(used+need))
            url=f'https://{h}.cdn.blizzard.com/tpr/Hero-Live-a/data/{k[:2]}/{k[2:4]}/{k}'
            tmp=path.with_suffix('.tmp')
            result=subprocess.run(['curl.exe','-fsS','--connect-timeout','12','--max-time','180','--range',f'{start}-{b-1}','--max-filesize',str(need),'-D','-',url,'-o',str(tmp)],capture_output=True)
            if tmp.exists():
                received=tmp.stat().st_size
                if re.search(fr'(?i)content-range: bytes {start}-{b-1}/'.encode(),result.stdout) or (start==0 and received==need and result.returncode==0):
                    with part.open('ab') as f:
                        f.write(tmp.read_bytes())
                tmp.unlink()
                with lock:
                    ledger.write_text(str(int(ledger.read_text())-max(0,need-received)))
            elif result.returncode in (6,7,22,28,35):
                with lock:
                    ledger.write_text(str(int(ledger.read_text())-need))
            if not part.exists() or part.stat().st_size!=b-a:
                errors.append([h,result.returncode])
                continue
        try:
            verify(part.read_bytes(),rows,a)
            part.replace(path)
            return
        except ValueError as ex:
            errors.append(str(ex))
            part.unlink()
    return [path.name,errors]


if __name__=='__main__':
    import sys
    groups=plan()
    if '--download' in sys.argv:
        check(sum(g[2]-g[1] for g in groups)<=limit,'超出首批额度')
        with ThreadPoolExecutor(10) as pool:
            failed=[]
            for i,r in enumerate(pool.map(get,groups)):
                if r:
                    failed.append(r)
                if i%20==0:
                    print(i,len(failed),time.strftime('%H:%M:%S'),flush=True)
                    write('missing-ranges.json',failed)
            write('missing-ranges.json',failed)
            print('失败',len(failed))
