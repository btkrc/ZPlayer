"""暴雪历史资源库。仅用 Python 标准库及 Windows 自带的 curl.exe。"""
import argparse
import hashlib
import zlib
import collections
import concurrent.futures as futures
import shutil
import sqlite3
import sys
import threading
import time
from archives import locations
from recover import home,cache,config,bc,cc,encoding,fetch,root_entries,decode,check,md,json,re,subprocess,hosts,struct,u

lib=home/'library'
packs=lib/'packs'
stop=threading.Event()
mutex=threading.Lock()
received=0
running={}
GB=10**9


def save(path,data):
    tmp=path.with_suffix('.new')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(path)


def manifest(build):
    print('正在核对配置、Encoding、Root 和 188 份归档索引……',flush=True)
    roots=json.loads((home/'runtime/reports/roots.json').read_text(encoding='utf8'))
    c,=roots[build]
    e=roots[build][c][0]
    r=root_entries(fetch(e,c,'rootus' if build=='77692' else None))
    cfg=config(bc,'bc')
    en=encoding(fetch(cfg['encoding'][1],cfg['encoding'][0]))
    loc=locations(config(cc,'cc'))
    # 根表之外另收录可验证的引擎、切换器及辅助库。不同来源单独标记。
    extras={c:e}
    if build=='77692':
        extras['a7cf0ca8acae4514665adaf86fd0667f']='bbed81d17d8844cc954ef19fd58b20a3'
        for name,key in json.loads((home/'runtime/reports/install-B89566.json').read_text(encoding='utf8')).items():
            if name.startswith('Support64/') and (home/'client'/name).is_file():
                extras[key]=en[bytes.fromhex(key)][:16].hex()
    else:
        # 共享库使用真实的历史引擎 CKey，不能以相邻版本替代。
        engine=json.loads((home/'runtime/reports/engines.json').read_text('utf8'))[build]
        extras[engine['ckey']]=None
    count=len(r)
    for key in extras:
        r.setdefault(bytes.fromhex(key),0)
    missing=[]
    rows=[]
    for key,size in r.items():
        values=en.get(key,b'')
        e=next((values[i:i+16] for i in range(0,len(values),16) if values[i:i+16] in loc),None)
        if e is None:
            missing.append(key.hex())
            continue
        archive,off,length=loc[e]
        rows.append((archive,off,length,key,e))
    rows.sort()
    return rows,missing,count,c


def connect():
    packs.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(lib/'objects.sqlite')
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS objects(ckey BLOB PRIMARY KEY,ekey BLOB,pack TEXT,pos INTEGER,size INTEGER) WITHOUT ROWID")
    return db


def verify_one(buf,row,base):
    archive,o,l,c,e=row
    data=buf[o-base:o-base+l]
    check(len(data)==l,'对象截断')
    n=u(data[4:8])
    if not n or l<4*1024**2:
        decode(data,e.hex(),c.hex())
        return
    check(data[:4]==b'BLTE' and n==12+24*u(data[9:12]) and md(data[:n])==e.hex(),'BLTE 头部校验失败')
    digest=hashlib.md5()
    pos=n
    for i in range(12,n,24):
        size,length,expected=struct.unpack_from('>II16s',data,i)
        chunk=data[pos:pos+size]
        check(hashlib.md5(chunk).digest()==expected,'分块错误')
        check(chunk[:1] in (b'N',b'Z'),'不支持的分块类型')
        raw=zlib.decompress(chunk[1:]) if chunk[0]==90 else chunk[1:]
        check(len(raw)==length,'分块长度错误')
        digest.update(raw)
        pos+=size
    check(pos==l and digest.digest()==c,'内容哈希错误')


def record(db,path,base,rows):
    name=path.relative_to(home).as_posix()
    db.executemany('INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)',
                   ((c,e,name,o-base,l) for _,o,l,c,e in rows))


def import_cache(db,rows):
    # 旧分段只有通过 BLTE 和解码内容双重校验后才可计入。部分下载仅接收完整对象。
    old=collections.defaultdict(list)
    for p in (cache/'bulk').glob('*'):
        m=re.fullmatch(r'([0-9a-f]{32})-(\d+)-(\d+)(?:\.tmp|\.part)?',p.name)
        if m and p.stat().st_size:
            start=int(m[2])
            old[m[1]].append((start,start+p.stat().st_size,p))
    byfile=collections.defaultdict(list)
    single={p.name:p for p in cache.iterdir() if re.fullmatch('[a-f0-9]{32}',p.name)}
    single['3754b19843ce5a2862f0a8dddfc30e5f']=cache/'rootus'
    single['2e4690cce7d35c0ffb6d3f9235d57097']=cache/'038e8000b24b6d773086512cd679031d.range'
    for row in rows:
        k,o,l,c,e=row
        path=single.get(e.hex())
        if path and path.exists():
            byfile[path,o].append(row)
            continue
        for a,b,p in old.get(k,()):
            if a<=o and o+l<=b:
                byfile[p,a].append(row)
                break
    for (p,a),group in byfile.items():
        buf=p.read_bytes()
        good=[]
        for row in group:
            try:
                verify_one(buf,row,a)
                good.append(row)
            except Exception:
                continue
        record(db,p,a,good)
    db.commit()


def audit(db,rows):
    found={row[3] for row in rows}
    index=collections.defaultdict(list)
    for c,e,name,pos,size in db.execute('SELECT * FROM objects'):
        if c in found:
            index[name].append(('',pos,size,c,e))
    valid=set()
    for name,group in index.items():
        path=(home/name).resolve()
        if not path.is_relative_to(home) or not path.is_file():
            continue
        data=path.read_bytes()
        for row in group:
            try:
                verify_one(data,row,0)
                valid.add(row[3])
            except Exception:
                pass
    bad=[(r[3],) for g in index.values() for r in g if r[3] not in valid]
    db.executemany('DELETE FROM objects WHERE ckey=?',bad)
    db.commit()
    return valid


def split(rows,valid):
    jobs=[]
    # 跨版本仅下载尚未入库的 CKey。允许合并短间隙，最终包只保留需要的对象。
    for row in rows:
        k,o,l,c,e=row
        if c in valid:
            continue
        if not jobs or jobs[-1][0]!=k or o-jobs[-1][2]>131072 or o+l-jobs[-1][1]>32*1024**2:
            jobs.append([k,o,o+l,[]])
        jobs[-1][2]=o+l
        jobs[-1][3].append(row)
    return jobs


def partial(job):
    k,a,b,_=job
    return packs/f'{k}-{a}-{b}.part'


def remaining(job):
    p=partial(job)
    n=p.stat().st_size if p.exists() else 0
    return max(0,job[2]-job[1]-n)


def download(job):
    packs.mkdir(parents=True,exist_ok=True)
    global received
    k,a,b,rows=job
    path=partial(job)
    err=[]
    for attempt in range(6):
        if stop.is_set():
            break
        h=hosts[attempt%3]
        start=a+(path.stat().st_size if path.exists() else 0)
        if start>b:
            path.unlink()
            start=a
        if start<b:
            url=f'https://{h}.cdn.blizzard.com/tpr/Hero-Live-a/data/{k[:2]}/{k[2:4]}/{k}'
            cmd=['curl.exe','-fsS','--connect-timeout','15','--max-time','300','--range',f'{start}-{b-1}',
                 '--max-filesize',str(b-start),'-D','-',url]
            with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
                try:
                    header=b''
                    while True:
                        line=proc.stdout.readline(8192)
                        if not line:
                            break
                        header+=line
                        if line in (b'\r\n',b'\n'):
                            if b'connection established' in header.lower():
                                header=b''
                                continue
                            break
                    if not (re.search(fr'(?i)content-range: bytes {start}-{b-1}/'.encode(),header) or
                            (start==0 and re.match(rb'HTTP/\S+ 200',header))):
                        err.append(h+' '+header[:60].decode('ascii','replace').strip())
                        proc.kill()
                    else:
                        with path.open('ab') as out:
                            while not stop.is_set():
                                buf=proc.stdout.read(65536)
                                if not buf:
                                    break
                                out.write(buf)
                                with mutex:
                                    received+=len(buf)
                        if stop.is_set():
                            proc.kill()
                    rc=proc.wait()
                    if rc:
                        err.append(f'{h} curl {rc}')
                finally:
                    if proc.poll() is None:
                        proc.kill()
        if path.exists() and path.stat().st_size==b-a:
            try:
                buf=path.read_bytes()
                for row in rows:
                    verify_one(buf,row,a)
                return path
            except Exception as ex:
                err.append(str(ex))
                path.unlink()
        if stop.wait(min(8,attempt+1)):
            break
    raise IOError(str(err))


def commit(db,path,job):
    k,a,b,rows=job
    buf=path.read_bytes()
    # 包名由有序内容键确定，索引以完整 CKey 为主键。
    dest=packs/(md(b''.join(r[3] for r in rows))+'.pack')
    offsets=[]
    tmp=dest.with_suffix('.new')
    with tmp.open('wb') as f:
        for _,o,l,c,e in rows:
            offsets.append((k,f.tell(),l,c,e))
            f.write(buf[o-a:o-a+l])
    tmp.replace(dest)
    record(db,dest,0,offsets)
    db.commit()
    path.unlink(missing_ok=True)


def transfer(db,jobs,workers,build):
    total=sum(g[2]-g[1] for g in jobs)
    pending=total
    failed_bytes=0
    errors=[]
    last=time.monotonic()
    previous=0
    iterator=iter(jobs)
    done=0
    pool=futures.ThreadPoolExecutor(workers)
    try:
        while True:
            while len(running)<workers:
                job=next(iterator,None)
                if job is None:
                    break
                pending-=job[2]-job[1]
                running[pool.submit(download,job)]=job
            if not running:
                break
            ready,_=futures.wait(running,timeout=1,return_when=futures.FIRST_COMPLETED)
            for task in ready:
                job=running.pop(task)
                try:
                    commit(db,task.result(),job)
                    done+=1
                except Exception as exc:
                    failed_bytes+=remaining(job)
                    errors.append(dict(archive=job[0],start=job[1],end=job[2],error=str(exc)))
                    save(lib/f'{build}-failures.json',errors)
            now=time.monotonic()
            if now-last>=1 or not running:
                speed=(received-previous)/(now-last)
                left=pending+failed_bytes+sum(remaining(g) for g in running.values())
                print(f'\r{100*(total-left)/max(1,total):6.2f}% 区间 {done}/{len(jobs)}  {speed/1e6:6.2f} MB/s  待传 {left/1e6:,.2f} MB  失败 {len(errors)}    ',end='',flush=True)
                last,previous=now,received
    finally:
        stop.set()
        pool.shutdown(wait=True,cancel_futures=True)
        print()
        save(lib/f'{build}-failures.json',errors)
    return errors


def main():
    packs.mkdir(parents=True,exist_ok=True)
    p=argparse.ArgumentParser()
    p.add_argument('build',nargs='?',default='77692')
    p.add_argument('--workers',type=int,default=8,choices=range(1,17))
    p.add_argument('--download',action='store_true')
    p.add_argument('--sample',action='store_true')
    p.add_argument('--approved-bytes',type=int)
    args=p.parse_args()
    check(args.build.isdigit(),'版本必须为数字')
    build=args.build
    rows,unknown,n,root=manifest(build)
    if args.sample:
        build+='-sample'
        rows=[r for r in rows if 20000<r[2]<60000 and r[0]!=r[4].hex()][::500][:3]
        check(len(rows)==3,'样本不足')
        unknown=[]
    db=connect()
    print('正在复核共享对象库和本地旧分段……',flush=True)
    import_cache(db,rows)
    valid=audit(db,rows)
    jobs=split(rows,valid)
    cost=sum(remaining(g) for g in jobs)
    report=dict(build=build,root=root,rootObjects=n,planned=len(rows),verified=len(valid),
                encodedBytes=sum(r[2] for r in rows),transferBytes=cost,ranges=len(jobs),unknown=unknown)
    print(f'目标 {build}，已校验 {len(valid):,}/{len(rows):,}，待传 {cost:,} 字节，含合并间隙，不含失败重试。')
    save(lib/f'{build}-plan.json',report)
    if args.download and jobs and not args.sample:
        if shutil.disk_usage(lib).free<cost+2*GB:
            raise OSError('可用空间不足')
        if args.approved_bytes is not None:
            check(0<=cost<=args.approved_bytes,'流量计划已变化，请重新核算')
        elif input('完整下载超出初始额度，确认承担上述流量及重试请输入 DOWNLOAD，其他输入退出：').strip()!='DOWNLOAD':
            return
    if (args.download or args.sample) and jobs:
        transfer(db,jobs,args.workers,build)
        print('正在逐对象复核完整性……')
        valid=audit(db,rows)
    missing=lib/f'{build}-missing.tsv'
    with missing.open('w',encoding='utf8') as f:
        f.write('CKey\tEKey\tArchive\tOffset\tSize\n')
        for k,o,l,c,e in rows:
            if c not in valid:
                f.write(f'{c.hex()}\t{e.hex()}\t{k}\t{o}\t{l}\n')
        for c in unknown:
            f.write(c+'\t未知\n')
    report.update(verified=len(valid),missing=len(rows)-len(valid)+len(unknown),
                  received=received,complete=len(valid)==len(rows) and not unknown)
    save(lib/f'{build}-integrity.json',report)
    print('校验通过',len(valid),'缺少',report['missing'],'报告目录',lib)
    db.close()
    if not report['complete'] and (args.download or args.sample):
        sys.exit(2)


if __name__=='__main__':
    import msvcrt
    lib.mkdir(exist_ok=True)
    with (lib/'task.lock').open('a+b') as guard:
        guard.seek(0)
        try:
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            sys.exit('已有任务运行，请勿重复启动。')
        try:
            main()
        except KeyboardInterrupt:
            sys.exit('已暂停，重新运行可续传。')
