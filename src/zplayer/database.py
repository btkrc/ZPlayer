import json
import sqlite3
from pathlib import Path
from contextlib import closing
from .replays import parse,ROOT

DATA=ROOT/'runtime'
DB=DATA/'zplayer.sqlite'
SCHEMA=2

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

def index(folder,progress=lambda *_:None):
    folder=Path(folder).resolve()
    if not folder.is_dir():raise ValueError('找不到录像目录')
    paths=sorted(p for p in folder.rglob('*') if p.suffix.lower()=='.stormreplay' and p.is_file())
    with closing(connect()) as db:
        db.execute("insert or replace into settings values('folder',?)",(str(folder),))
        db.commit()
        out=[]
        changed=0
        for num,p in enumerate(paths,1):
            path=str(p)
            row=db.execute('select * from games where path=?',(path,)).fetchone()
            try:
                st=p.stat()
                stamp=f'{SCHEMA}-{st.st_size}-{st.st_mtime_ns}'
            except OSError:continue
            if not row or row['stamp']!=stamp:
                progress(num,len(paths))
                changed+=1
                try:
                    payload=json.dumps(parse(p),ensure_ascii=False)
                    error=''
                except Exception as e:
                    error=f'{type(e).__name__} {str(e)[:180]}'
                    payload='{}'
                with db:
                    db.execute('insert into games(path,stamp,payload,error) values(?,?,?,?) on conflict(path) do update set stamp=excluded.stamp,payload=excluded.payload,error=excluded.error',(path,stamp,payload,error))
                row=db.execute('select * from games where path=?',(path,)).fetchone()
            out.append(dict(json.loads(row['payload']),path=path,file=p.name,star=bool(row['star']),note=row['note'],error=row['error']))
    return out,changed

if __name__=='__main__':
    from collections import Counter
    rows,n=index(ROOT/'replay',lambda i,t:print(i,t,flush=True) if i%10==0 else None)
    print(len(rows),n,Counter(r['error'] for r in rows).most_common(3),len(set(r.get('build') for r in rows)))

