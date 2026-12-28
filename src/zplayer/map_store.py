"""地图原件按 SHA-256 存放。归档过程只读录像和系统缓存。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time

ROOT=Path(__file__).resolve().parents[2]
STORE=ROOT/'library/maps'
CACHE=Path(os.environ.get('PROGRAMDATA','C:/ProgramData'))/'Blizzard Entertainment/Battle.net/Cache'
NODES=('us','eu','kr')

def save(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
    for attempt in range(6):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt==5:raise
            time.sleep(.1)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def object_path(key,base=None):
    if not re.fullmatch('[0-9a-f]{64}',key):raise ValueError('地图哈希格式错误')
    return (base if base is not None else STORE/'objects')/key[:2]/key[2:4]/(key+'.s2ma')

def manifest():
    folder=ROOT/'replay'
    rows=[]
    uri=(ROOT/'runtime/zplayer.sqlite').as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True)) as db:
        for p in sorted(folder.rglob('*')):
            if p.suffix.lower()!='.stormreplay' or not p.is_file():continue
            row=db.execute('select stamp,payload,error from games where path=?',(str(p),)).fetchone()
            st=p.stat()
            if not row or row[2] or not row[0].endswith(f'-{st.st_size}-{st.st_mtime_ns}'):
                raise ValueError('录像索引与文件不一致，请先重新扫描')
            g=json.loads(row[1])
            handles=g['handles']
            if not handles or any(not re.fullmatch('73326d61[0-9a-f]{72}',h) for h in handles):
                raise ValueError('缺少受支持的地图标识')
            rows.append(dict(file=p.relative_to(folder).as_posix(),sha256=digest(p),build=str(g['build']),
                             title=g['title'],handles=handles,keys=[h[16:] for h in handles]))
    keys=sorted({k for r in rows for k in r['keys']})
    if len(rows)!=184 or len(keys)!=191:raise ValueError('本批次应为 184 份录像、191 个地图对象')
    data=dict(replays=rows,keys=keys)
    dest=STORE/'manifest.json'
    if dest.exists():
        if json.loads(dest.read_text('utf8'))!=data:raise ValueError('归档清单与原批次不一致，保留旧清单')
    else:save(dest,data)
    return data

def quarantine(path):
    path.rename(path.with_name(path.name+'.bad-'+str(time.time_ns())))

def local(key):
    dst=object_path(key)
    dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():
        if digest(dst)==key:return '地图库'
        quarantine(dst)
    part=dst.with_suffix('.part')
    if part.exists() and digest(part)==key:
        part.rename(dst)
        return '断点'
    src=object_path(key,CACHE)
    if src.is_file() and digest(src)==key:
        import shutil
        tmp=dst.with_suffix('.copy')
        shutil.copyfile(src,tmp)
        if digest(tmp)!=key:raise ValueError('缓存复制后校验失败')
        tmp.rename(dst)
        return '系统缓存'

def fetch(key):
    dst=object_path(key)
    part=dst.with_suffix('.part')
    errors=[]
    for attempt in range(6):
        node=NODES[(int(key[:2],16)+attempt)%len(NODES)]
        url=f'https://{node}-hero-depot.classic.blizzard.com/{key}.s2ma'
        cmd=['curl.exe','-q','-fsS','--connect-timeout','12','--max-time','120',
             '--speed-limit','512','--speed-time','25','--max-filesize','268435456',
             '-C','-','-o',str(part),'-w','%{response_code}',url]
        r=subprocess.run(cmd,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        code=r.stdout.decode('ascii','replace').strip()
        if part.is_file() and digest(part)==key:
            part.rename(dst)
            return node
        reason=f'{node} HTTP {code} curl {r.returncode}'
        if part.exists() and (not r.returncode or code=='416' or r.returncode==33):
            reason+=' 未通过哈希或断点无效'
            quarantine(part)
        errors.append(reason)
        if attempt<5:time.sleep(min(2**attempt,8))
    raise OSError('，'.join(errors))

def summary(data,valid,errors,phase):
    builds={}
    ready=0
    for row in data['replays']:
        b=builds.setdefault(row['build'],dict(keys=set(),ready=0,count=0))
        b['keys'].update(row['keys'])
        b['count']+=1
        if valid.issuperset(row['keys']):
            b['ready']+=1
            ready+=1
    for b in builds.values():
        keys=b.pop('keys')
        b.update(total=len(keys),verified=len(valid & keys))
    return dict(phase=phase,total=len(data['keys']),verified=len(valid),failed=len(errors),
                ready=ready,replays=len(data['replays']),versions=builds,updated=int(time.time()))

def archive(download=False):
    data=manifest()
    valid=set()
    errors={}
    progress=STORE/'progress.json'
    def publish(phase):
        save(progress,summary(data,valid,errors,phase))
    publish('核对本地')
    for k in data['keys']:
        if local(k):valid.add(k)
    missing=sorted(set(data['keys'])-valid)
    print('应有',len(data['keys']),'本地通过',len(valid),'待下载',len(missing),flush=True)
    if not download:
        publish('待下载' if missing else '本地已核对')
        return 0
    publish('下载中')
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs={pool.submit(fetch,k):k for k in missing}
        for future in as_completed(jobs):
            key=jobs[future]
            try:
                node=future.result()
                valid.add(key)
                print(key,node,'通过',flush=True)
            except Exception as exc:
                errors[key]=str(exc)
                print(key,errors[key],flush=True)
            publish('下载中')
    publish('最终复核')
    objects={}
    valid.clear()
    for k in data['keys']:
        p=object_path(k)
        try:
            sha=digest(p)
            if sha!=k:raise ValueError('最终 SHA-256 不符')
            objects[k]=dict(sha256=sha,bytes=p.stat().st_size,file=p.relative_to(STORE).as_posix())
            valid.add(k)
            errors.pop(k,None)
        except (OSError,ValueError) as exc:
            errors.setdefault(k,str(exc))
    state=summary(data,valid,errors,'有缺失' if errors else '已完成')
    save(STORE/'integrity.json',dict(**state,complete=not errors,objects=objects,failures=errors,
         manifestSHA256=digest(STORE/'manifest.json'),missing=sorted(set(data['keys'])-valid)))
    save(progress,state)
    print('最终校验通过',len(valid),'失败',len(errors),flush=True)
    return int(bool(errors))
