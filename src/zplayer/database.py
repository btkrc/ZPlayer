import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
import sqlite3
from pathlib import Path
from contextlib import closing
from .replays import parse,ROOT,read_header,protocols

DATA=ROOT/'runtime'
DB=DATA/'zplayer.sqlite'
SCHEMA=5

def connect():
    DATA.mkdir(exist_ok=True)
    db=sqlite3.connect(DB,timeout=20)
    db.row_factory=sqlite3.Row
    db.execute('pragma journal_mode=WAL')
    db.execute('pragma foreign_keys=on')
    db.executescript("""
    create table if not exists games(path text primary key, stamp text, payload text, error text, star integer default 0, note text default '');
    create table if not exists versions(build integer primary key, state text, report text);
    create table if not exists verified_clients(build integer primary key, instance text not null);
    create table if not exists settings(key text primary key,value text);
    create table if not exists collections(id integer primary key autoincrement,name text not null unique collate nocase);
    create table if not exists collection_order(
        folder integer primary key references collections(id) on delete cascade,
        position integer not null);
    create table if not exists favorites(
        path text references games(path) on delete cascade,
        folder integer references collections(id) on delete cascade,
        primary key(path,folder));
    create trigger if not exists favorite_added after insert on favorites begin
        update games set star=1 where path=new.path;
    end;
    create trigger if not exists favorite_removed after delete on favorites begin
        update games set star=exists(select 1 from favorites where path=old.path) where path=old.path;
    end;
    """)
    # AUTOINCREMENT 的序列在删除最后一个收藏夹后仍保留，兼容已迁移的旧库。
    initialized="select 1 from sqlite_sequence where name='collections'"
    if not db.execute(initialized).fetchone():
        with db:
            db.execute('begin immediate')
            if not db.execute(initialized).fetchone():
                db.execute("insert into collections(id,name) values(1,'默认收藏')")
                db.execute('insert into favorites select path,1 from games where star=1')
    return db

def _folders(db):
    # 没有排序记录的旧收藏夹和新建收藏夹按创建顺序排在末尾。
    return [dict(r) for r in db.execute("""
        select id,name from collections left join collection_order on id=folder
        order by position is null,position,id
    """)]

def move_collection(folder,before):
    """按稳定的收藏夹编号移动，before 为 0 表示放到末尾。"""
    with closing(connect()) as db,db:
        db.execute('begin immediate')
        ids=[f['id'] for f in _folders(db)]
        if folder not in ids or (before!=0 and before not in ids):
            raise ValueError('收藏夹不存在')
        if folder==before:return
        ids.remove(folder)
        ids.insert(ids.index(before) if before else len(ids),folder)
        db.executemany('insert or replace into collection_order(position,folder) values(?,?)',enumerate(ids))

def collections():
    with closing(connect()) as db:
        db.execute('begin')
        folders=_folders(db)
        links={}
        for path,folder in db.execute('select path,folder from favorites'):
            links.setdefault(path,[]).append(folder)
        return folders,links

def edit_collection(action,folder=0,name='',path=''):
    name=name.strip()
    with closing(connect()) as db,db:
        db.execute('begin immediate')
        if action!='create' and not db.execute('select 1 from collections where id=?',(folder,)).fetchone():
            raise ValueError('收藏夹不存在')
        if action in ('create','rename'):
            if not name or len(name)>40:
                raise ValueError('请输入 1 至 40 个字符的收藏夹名称')
            if db.execute('select 1 from collections where name=? and id<>?',(name,folder if action=='rename' else 0)).fetchone():
                raise ValueError('收藏夹名称已存在')
            if action=='rename':
                db.execute('update collections set name=? where id=?',(name,folder))
                return
            folder=db.execute('insert into collections(name) values(?)',(name,)).lastrowid
            if not path:return
            action='add'
        if action=='delete':
            db.execute('delete from collections where id=?',(folder,))
        elif action=='add':
            db.execute('insert or ignore into favorites(path,folder) values(?,?)',(path,folder))
        elif action=='remove':
            db.execute('delete from favorites where path=? and folder=?',(path,folder))
        else:raise ValueError(action)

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
    if field=='star':return edit_collection('add' if value else 'remove',1,path=path)
    if field!='note':raise ValueError(field)
    with closing(connect()) as db,db:
        db.execute('update games set '+field+'=? where path=?',(value,path))

def _parse_file(path):
    try:
        return json.dumps(parse(path,prepared=True),ensure_ascii=False),''
    except Exception as exc:
        return '{}',f'{type(exc).__name__} {str(exc)[:180]}'


def _parse_batch(paths):
    # 在线请求集中在扫描线程，每个缺失的基础版本每轮只尝试一次。
    # 先读短头，不向外发送路径、录像或账号信息。
    checked={}
    ready=[]
    for path in paths:
        try:
            with path.open('rb') as stream:
                build=read_header(stream)['base']
            if build not in checked:
                try:
                    protocols.resolve(build)
                    checked[build]=''
                except protocols.ProtocolError as exc:
                    checked[build]=str(exc)
            if checked[build]:
                yield path,('{}','ProtocolError '+checked[build])
                continue
        except Exception as exc:
            yield path,('{}',f'{type(exc).__name__} {str(exc)[:180]}')
            continue
        ready.append(path)
    paths=ready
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


def index(folder,progress=lambda *_:None,retry_protocols=True):
    folder=Path(folder).resolve()
    if not folder.is_dir():raise ValueError('找不到录像目录')
    paths=sorted(p for p in folder.rglob('*') if p.suffix.lower()=='.stormreplay' and p.is_file())
    with closing(connect()) as db:
        db.execute("insert or replace into settings values('folder',?)",(str(folder),))
        db.commit()
        stamps=dict(db.execute('select path,stamp from games'))
        if retry_protocols:
            # 旧缓存也可能保存着缺协议的异常，不能靠文件时间戳永久跳过。
            for (path,) in db.execute("""select path from games where error like 'ProtocolError %'
                    or error like 'ModuleNotFoundError %protocol%'"""):
                stamps.pop(path,None)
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

