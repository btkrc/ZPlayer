import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
import sqlite3
from pathlib import Path
from contextlib import closing
from .replays import parse,ROOT

DATA=ROOT/'runtime'
DB=DATA/'zplayer.sqlite'
SCHEMA=3

def connect():
    DATA.mkdir(exist_ok=True)
    db=sqlite3.connect(DB,timeout=20)
    db.row_factory=sqlite3.Row
    db.execute('pragma journal_mode=WAL')
    db.executescript("""
    create table if not exists games(path text primary key, stamp text, payload text, error text, star integer default 0, note text default '');
    create table if not exists versions(build integer primary key, state text, report text);
    create table if not exists verified_clients(build integer primary key, instance text not null);
    create table if not exists settings(key text primary key,value text);
    """)
    return db

def verified_clients():
    with closing(connect()) as db:
        return {str(b):token for b,token in db.execute('select build,instance from verified_clients')}

def set_verified(build,instance,enabled):
    if not instance:raise ValueError('缺少客户端实例标识')
    with closing(connect()) as db,db:
        if enabled:
            db.execute('insert or replace into verified_clients values(?,?)',(int(build),instance))
        else:
            db.execute('delete from verified_clients where build=? and instance=?',(int(build),instance))

def save(path,field,value):
    if field not in ('star','note'):raise ValueError(field)
    with closing(connect()) as db,db:
        db.execute('update games set '+field+'=? where path=?',(value,path))

def _parse_file(path):
    try:
        return json.dumps(parse(path),ensure_ascii=False),''
    except Exception as exc:
        return '{}',f'{type(exc).__name__} {str(exc)[:180]}'


def _parse_batch(paths):
    # 小批量避免 Windows 创建解释器的开销。工作进程只读录像，SQLite 由扫描线程写入。
    remaining=dict.fromkeys(paths)
    workers=min(6,max(1,(os.cpu_count() or 1)-1),len(paths))
    if workers>1 and len(paths)>=6:
        try:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                jobs={pool.submit(_parse_file,p):p for p in paths}
                for future in as_completed(jobs):
                    p=jobs[future]
                    result=future.result()
                    del remaining[p]
                    yield p,result
        except (OSError,RuntimeError):
            # 受限环境无法创建进程池时，只处理尚未返回的文件。
            pass
    for p in remaining:
        yield p,_parse_file(p)


def index(folder,progress=lambda *_:None):
    folder=Path(folder).resolve()
    if not folder.is_dir():raise ValueError('找不到录像目录')
    paths=sorted(p for p in folder.rglob('*') if p.suffix.lower()=='.stormreplay' and p.is_file())
    with closing(connect()) as db:
        db.execute("insert or replace into settings values('folder',?)",(str(folder),))
        db.commit()
        stamps=dict(db.execute('select path,stamp from games'))
        pending={}
        available=[]
        for p in paths:
            try:
                st=p.stat()
            except OSError:continue
            stamp=f'{SCHEMA}-{st.st_size}-{st.st_mtime_ns}'
            available.append(str(p))
            if stamps.get(str(p))!=stamp:
                pending[p]=stamp
        total=len(pending)
        if total:progress(0,total)
        for num,(p,(payload,error)) in enumerate(_parse_batch(pending),1):
            with db:
                db.execute('insert into games(path,stamp,payload,error) values(?,?,?,?) on conflict(path) do update set stamp=excluded.stamp,payload=excluded.payload,error=excluded.error',(str(p),pending[p],payload,error))
            progress(num,total)
        out=[]
        for path in available:
            row=db.execute('select * from games where path=?',(path,)).fetchone()
            out.append(dict(json.loads(row['payload']),path=path,file=Path(path).name,star=bool(row['star']),note=row['note'],error=row['error']))
    return out,total

if __name__=='__main__':
    from collections import Counter
    rows,n=index(ROOT/'replay',lambda i,t:print(i,t,flush=True) if i%10==0 else None)
    print(len(rows),n,Counter(r['error'] for r in rows).most_common(3),len(set(r.get('build') for r in rows)))

