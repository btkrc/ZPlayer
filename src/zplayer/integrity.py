"""共享库校验证据。界面只读包元数据，不在刷新时解码对象。"""
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import json,re,sqlite3

ROOT=Path(__file__).resolve().parents[2]

def managed_pack(name):
    """只允许清理下载器及本地登记工具创建的包，排除历史研究缓存和地图。"""
    return bool(re.fullmatch(r'library/packs/(?:[0-9a-f]{64}/)?[0-9a-f]{32}(?:\.pack)?',name or ''))

@lru_cache(maxsize=2)
def _exclusive_masks(path,stamp,wal):
    # 列表刷新复用同一代账本的候选位图。确认时在独占锁内重新核对实际引用层。
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
        exclusive=frozenset(mask for mask,p in db.execute("""select distinct mask,pack from verification
            where state='valid' and mask>0 and (mask & (mask-1))=0 and pack like 'library/packs/%'""")
            if managed_pack(p))
        cleaned=dict(db.execute("""select mask,count(*) from verification where state!='valid'
            and state='missing' and pack is null and source='cleanup' and (mask & (mask-1))=0
            group by mask"""))
        return exclusive,cleaned

def resource_masks(home):
    """同时返回独占下载对象的版本位与已清理的缺口数量，读取失败时不放行。"""
    path=home/'library/objects.sqlite'
    try:
        stamp=signature(path)
        return _exclusive_masks(path,stamp,signature(path.with_name('objects.sqlite-wal'))) if stamp else ((),{})
    except (sqlite3.Error,OSError):
        return (),{}

def signature(path):
    try:
        s=path.stat()
    except FileNotFoundError:
        return None
    return f'{s.st_dev}:{s.st_ino}:{s.st_ctime_ns}:{s.st_mtime_ns}:{s.st_size}'

def status(home=ROOT):
    path=home/'library/objects.sqlite'
    if not path.exists():return {},{}
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
            db.execute('begin')
            meta=db.execute('select summary from verification_meta where id=1').fetchone()
            if not meta:return {},{}
            reports=json.loads(meta[0])
            changes={}
            for name,stamp,mask in db.execute('select pack,stamp,mask from verification_packages'):
                try:now=signature(home/name)
                except OSError:now='无法访问'
                if now!=stamp:changes[name]=now
            dirty={b:set() for b in reports}
            def mark(mask,key,reason):
                for b,r in reports.items():
                    if mask&r['bit']:
                        dirty[b].add(reason)
                        if key==r['engine']:dirty[b].add('engine')
            for key,mask in db.execute('select ckey,mask from verification_dirty'):
                found=db.execute('select 1 from objects where ckey=?',(key,)).fetchone()
                mark(mask,key.hex(),'pending' if found else 'missing')
            if changes:
                for name,mask in db.execute('select pack,mask from verification_packages'):
                    if name in changes:
                        mark(mask,'','missing' if changes[name] is None else 'pending')
                for b,r in reports.items():
                    if r.get('enginePack') in changes:dirty[b].add('engine')
            return reports,{b:sorted(v) for b,v in dirty.items() if v}
    except (sqlite3.Error,ValueError,OSError):
        return {},{}

def stage(record,flags,root,engine):
    if not record or record.get('root')!=root or record.get('engine')!=engine:return '待校验'
    if 'missing' in flags:return '缺少资源'
    if flags:return '待校验'
    if record.get('corrupt'):return '异常'
    if record.get('missing'):return '缺少资源'
    if record.get('complete') and record.get('planned') and record['planned']==record.get('verified'):
        return '待组装'
    return '待校验'
