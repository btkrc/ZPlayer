"""只读核对客户端与地图。地图补齐仅在显式请求时执行。"""
import os,hashlib,json,re
from functools import lru_cache
from pathlib import Path
from .replays import ROOT
from .database import DATA
from . import locale_cn
REPORTS=DATA/'reports'
SHARED=Path(os.environ.get('PROGRAMDATA','C:/ProgramData'))/'Blizzard Entertainment/Battle.net/Cache'

def load(file):
    try:return json.loads(file.read_text('utf8'))
    except (OSError,ValueError):return {}

def folder(build):
    return ROOT/'offline77692' if int(build)==77692 else DATA/'clients'/str(int(build))

def maps(game,fetch=False):
    handles=game.get('handles')
    if not handles:raise ValueError('缺少地图依赖表')
    missing=[]
    for h in set(handles):
        if not re.fullmatch('73326d61[0-9a-f]{72}',h):raise ValueError('不支持的地图依赖')
        key=h[16:]
        path=SHARED/key[:2]/key[2:4]/(key+'.s2ma')
        if not path.is_file() and fetch:
            from .map_store import object_path,digest
            from tempfile import NamedTemporaryFile
            import shutil
            src=object_path(key,DATA/"maps/objects")
            if not (DATA/"maps/integrity.json").exists():src=object_path(key)
            if not src.is_file():raise FileNotFoundError('本地地图库缺少 '+key)
            if digest(src)!=key:raise ValueError('地图原件校验失败 '+key)
            path.parent.mkdir(parents=True,exist_ok=True)
            with NamedTemporaryFile(dir=path.parent,delete=False) as temp:
                temp_path=Path(temp.name)
                with src.open('rb') as f:shutil.copyfileobj(f,temp)
            try:
                if digest(temp_path)!=key:raise ValueError('地图复制校验失败 '+key)
                try:temp_path.rename(path)
                except FileExistsError:pass
            finally:temp_path.unlink(missing_ok=True)
        if not path.is_file():missing.append(key)
        elif hashlib.sha256(path.read_bytes()).hexdigest()!=key:raise ValueError('已有地图校验失败，未覆盖 '+key)
    return missing

NATIVE=DATA/'dual-casc'
CLIENT=NATIVE/'client'

def native_state():
    return load(NATIVE/'current.json') or load(NATIVE/'assembled.json')

@lru_cache(maxsize=128)
def file_hash(path,stamp,algorithm):
    with path.open('rb') as f:
        return hashlib.file_digest(f,algorithm).hexdigest()

def native_size(index):
    from .integrity import signature
    files=index.get('files') or load(NATIVE/'baseline.json')
    if 'versions' not in index or not files or (NATIVE/'pending.json').exists():
        raise ValueError('共享客户端未就绪')
    directory=CLIENT/'HeroesData/data'
    if set(files)!={p.name for p in directory.iterdir() if p.is_file() and p.name!='shmem'}:
        raise ValueError('分卷或索引集合不符')
    leader=max(index['versions'],key=int,default='77692')
    if (CLIENT/'.build.info').read_bytes()!=(NATIVE/(leader+'.info')).read_bytes():
        raise ValueError('首启配置异常')
    switch=CLIENT/'Support64/HeroesSwitcher_x64.exe'
    if file_hash(switch,signature(switch),'sha256')!='607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673':
        raise ValueError('切换器异常')
    total=0
    for name,stamp in files.items():
        p=CLIENT/'HeroesData/data'/name
        st=p.stat()
        if st.st_size!=stamp[0] or st.st_mtime_ns!=stamp[1]:
            raise ValueError('共享归档或索引已变化')
        if name.endswith('.idx') and file_hash(p,signature(p),'sha256')!=stamp[2]:
            raise ValueError('共享索引摘要不符')
        if name.startswith('data.'):total+=st.st_size
    return total

def client_instance(build,root):
    from .integrity import signature
    b=str(build)
    fields=(NATIVE/(b+'.info')).read_text().splitlines()[1].split('|')
    key=fields[2]
    if not re.fullmatch('[a-f0-9]{32}',key) or fields[7]!='127.0.0.1':
        raise ValueError('配置异常')
    raw=(CLIENT/'HeroesData/config'/key[:2]/key[2:4]/key).read_bytes()
    if hashlib.md5(raw).hexdigest()!=key or ('root = '+root) not in raw.decode().splitlines():
        raise ValueError('版本配置不匹配')
    token=signature(CLIENT/f'Versions/Base{b}/HeroesOfTheStorm_x64.exe')
    if not token:raise ValueError('缺少引擎')
    return f'{root}/native/{key}/{token}'

def migrate_marks(marks):
    # 只接续与原独立实例及共享引擎一致的历史人工标记，之后按共享实例判定。
    from .integrity import signature
    from .database import connect
    from contextlib import closing
    versions=native_state().get('versions',[])
    if (NATIVE/'pending.json').exists():return marks
    for b,mark in list(marks.items()):
        if b not in versions or '/native/' in mark:continue
        legacy=folder(b)
        token=load(legacy/'.zplayer.json').get('instance') or signature(legacy/'storage-check.json')
        root=mark.split('/')[0]
        if not token or mark!=f'{root}/{token}':continue
        try:
            instance=client_instance(b,root)
            rel=f'Versions/Base{b}/HeroesOfTheStorm_x64.exe'
            if hashlib.sha256((legacy/rel).read_bytes()).digest()!=hashlib.sha256((CLIENT/rel).read_bytes()).digest():continue
        except (OSError,IndexError,ValueError):continue
        with closing(connect()) as con,con:
            if con.execute('update verified_clients set instance=? where build=? and instance=?',(instance,int(b),mark)).rowcount:
                marks[b]=instance
    return marks

def assembled_only(index):
    planned=load(REPORTS/'verification-plan.json').get('versions',{})
    return bool(planned) and set(planned)==set(index.get('versions',[]))

def snapshot():
    from .integrity import status,signature
    index=native_state()
    reports,dirty={},{}
    paths=[REPORTS/'verification-plan.json',REPORTS/'scan.json',CLIENT/'Support64/HeroesSwitcher_x64.exe']
    if not assembled_only(index) and (ROOT/'library/objects.sqlite').is_file():
        reports,dirty=status(ROOT)
        paths.extend(REPORTS/name for name in ('shared-check.json','survey.json','engines.json','zhcn-audit.json','verification-summary.json'))
        paths.extend(sorted((ROOT/'library').glob('*-integrity.json')))
    paths.extend([NATIVE/'current.json',NATIVE/'pending.json',CLIENT/'.build.info'])
    paths.extend(CLIENT/'HeroesData/data'/name for name in index.get('files',{}))
    paths.extend(sorted((CLIENT/'HeroesData/config').glob('*/*/*')))
    for build in index.get('versions',[]):
        paths.extend([NATIVE/(build+'.info'),CLIENT/f'Versions/Base{build}/HeroesOfTheStorm_x64.exe'])
    return reports,dirty,tuple((str(p),signature(p)) for p in paths)+(('zhCN',locale_cn.configured()),)

def version_rows(games):
    """版本管理还需列出当前目录没有录像的已登记版本，以便卸载、清理和注销。"""
    rows=list(games)
    seen={str(g.get('build')) for g in rows}
    scans=load(REPORTS/'scan.json').get('builds',{})
    for b,spec in load(REPORTS/'verification-plan.json').get('versions',{}).items():
        if b not in seen:
            rows.append(dict(build=b,version=scans.get(b,{}).get('version',b),root=spec['root'],empty=True))
    return rows


def inventory(games,current=None,marks=None,*,parallel=False):
    """按版本核对资源和原版引擎。冷启动允许并行，校验依据和缓存键保持一致。"""
    if marks is None:
        from .database import verified_clients
        marks=verified_clients()
    from .progress import percent
    from .integrity import stage,resource_masks
    records,dirty,_=current or snapshot()
    from .integrity import signature
    meta=load(REPORTS/'verification-plan.json')
    plan=meta.get('versions',{})
    scans=load(REPORTS/'scan.json').get('builds',{})
    engines=load(REPORTS/'engines.json')
    survey=load(REPORTS/'survey.json')
    index=native_state()
    try:shared_size=native_size(index)
    except (OSError,ValueError,IndexError):shared_size=0
    chinese=locale_cn.configured()

    def native_report(g):
        b=str(g['build'])
        spec=plan.get(b,{})
        instance=''
        try:
            scan=scans[b]
            root=spec['root']
            info=(NATIVE/(b+'.info')).read_bytes()
            if not shared_size or g.get('root')!=root or scan['version']!=info.decode().splitlines()[1].split('|')[11] or not any(
                    v['root']==root for v in scan['variants']):
                raise ValueError('版本不一致')
            exe=CLIENT/f'Versions/Base{b}/HeroesOfTheStorm_x64.exe'
            if file_hash(exe,signature(exe),'md5')!=spec['engine']:
                raise ValueError('引擎摘要异常')
            tagged=locale_cn.chinese_tags(info)
            instance=client_instance(b,root)
        except (OSError,ValueError,IndexError,KeyError,TypeError):
            pass
        installed=bool(instance)
        ready=installed and marks.get(b)==instance
        return dict(build=b,version=g['version'],ready=ready,instance=instance,
            installed=installed,canLaunch=installed,managed=False,native=True,
            state=('可播放' if ready else '待播放验证') if installed else '异常',
            locale=('待核对' if not installed else '中文标签异常' if not tagged else
                    '文本及语音设为简中' if chinese else '播放时配置中文'),
            disk=f'{shared_size/2**30:.2f} GiB',shared='100.00%' if installed else '异常',
            integrity='归档基准及索引通过' if installed else '检查失败',
            engine='引擎哈希通过' if installed else '客户端检查失败')

    # 独占资源仅影响未组装版本的清理入口，全部已组装时不必扫描共享库引用表。
    candidates=None
    result={}
    native=[]
    for g in games:
        if not g.get('build'):continue
        b=str(g['build'])
        if b in result:
            result[b]['count']+=1
            continue
        count=0 if g.get('empty') else 1
        if b in meta.get('inactive',[]):
            result[b]=dict(build=b,version=g['version'],count=count,state='未登记',ready=False,
                canReactivate=bool(shared_size and (ROOT/'library/objects.sqlite').is_file()),
                canLaunch=False,installed=False,native=False,managed=False,instance='',
                shared='未登记',integrity='未登记',engine='未登记',locale='组装时配置中文',disk='未组装')
            continue
        if b in index.get('versions',[]):
            result[b]=dict(count=count)
            native.append(g)
            continue
        engine=plan.get(b,{}).get('engine') or engines.get(b,{}).get('ckey')
        record=records.get(b,{})
        flags=dirty.get(b,[])
        root=g.get('root')
        state=stage(record,flags,root,engine)
        report=load(ROOT/'library'/f'{b}-integrity.json')
        if b!='77692' and state=='待组装' and report!=record:
            state='待校验'
        if not shared_size:state="异常"
        total=record.get('planned',0)
        shared=percent(total-record.get('missing',0),total)
        if not record and b in survey:
            shared=percent(survey[b]['shared'],survey[b]['total'])
        if flags:shared='有缺失' if 'missing' in flags else '待核对'
        integrity='待校验' if flags or not total else f"{record['verified']:,} / {total:,}"
        engineState=record.get('engineState') if record.get('engine')==engine and 'engine' not in flags else None
        engineText={'valid':'引擎哈希通过','corrupt':'引擎损坏','missing':'缺少引擎'}.get(engineState,'引擎待校验')
        candidate=load(DATA/'registry-lab'/f'{b}-download-integrity.json') if b not in plan and b.isdigit() else {}
        if candidates is None:
            candidates,cleaned=resource_masks(ROOT) if records else ((),{})
        bit=record.get('bit')
        eligible=bool(shared_size and not flags and b in plan and bit==plan[b]['bit']
                      and record.get('root')==root)
        result[b]=dict(build=b,version=g['version'],count=count,state=state,ready=state=='可播放',
            canRegister=bool(root and candidate.get('root')==root and candidate.get('version')==g['version']),
            canLaunch=state in ('可播放','待播放验证','待组装'),managed=False,
            instance='',installed=False,native=False,
            canClean=eligible and bit in candidates,
            canUnregister=bool(eligible and bit not in candidates and record.get('missing')
                and not record.get('pending') and not record.get('corrupt')
                and cleaned.get(bit)==record['missing']),
            locale='组装时配置中文',disk='未组装',
            integrity=integrity,shared=shared,engine=engineText)
    # 每个版本仅排队一次。限制并发，避免大量引擎文件同时争用磁盘。
    if parallel and len(native)>1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            reports=list(pool.map(native_report,native))
    else:
        reports=map(native_report,native)
    for report in reports:
        result[report['build']].update(report)
    return result
