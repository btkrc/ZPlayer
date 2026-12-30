"""按录像头部选择版本。所有输入均来自本机，播放不请求网络。"""
from pathlib import Path
import argparse,hashlib,os,sys,stat
from scan import base,scan
sys.path.insert(0,str(base/'src'))
from zplayer import casc,playback,client_job
sys.path.insert(0,str(base/'tools/diagnostics'))
import native_increment as native
import native_replay
from contextlib import contextmanager,nullcontext

@contextmanager
def exclusive():
    import msvcrt
    if not native.lab.is_dir():raise ValueError('没有找到原生共享存储')
    with (native.lab/'increment.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        if native.pending.exists():raise ValueError('增量发布未完成，请先回滚')
        yield

def assemble(build,job):
    """锁住原始资源库，先将已提交的登记事务合并到组装器读取的主文件。"""
    import msvcrt,sqlite3
    from contextlib import closing
    library=base/'library'
    with (library/'task.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        wal=library/'objects.sqlite-wal'
        if wal.exists() and wal.stat().st_size:
            uri=(library/'objects.sqlite').as_uri()+'?mode=rw'
            with closing(sqlite3.connect(uri,uri=True,timeout=15)) as db:
                if db.execute('pragma wal_checkpoint(truncate)').fetchone()[0]!=0:
                    raise ValueError('共享库有未合并事务')
        _assemble_locked(build,job)

def _assemble_locked(build,job):
    from zplayer.integrity import stage,status
    playback.ensure_idle()
    job.update('核对共享库与版本计划',2)
    reports,dirty=status()
    v=native.load(native.reports/'verification-plan.json')['versions'][build]
    if stage(reports.get(build),dirty.get(build,[]),v['root'],v['engine'])!='待组装':
        raise ValueError('资源校验状态已变化，请重新复核')
    job.update('计算增量并定位共享对象',5)
    work=native.prepare(build,job.update)
    if work:native.publish(work,job.update)
    from native_manifests import ensure
    ensure(build,job.update)


def replay_info(path,build):
    if not path.is_file() or path.suffix.lower()!='.stormreplay':
        raise ValueError('无法读取录像')
    data=scan(path,True,offline=True)
    if data.get('details_error') or not data.get('handles'):
        raise ValueError('无法解析录像地图依赖')
    if str(data['build'])!=build:raise ValueError('录像版本已改变，请重新扫描')
    expected=casc.load(casc.REPORTS/'scan.json').get('builds',{}).get(build,{})
    roots={v['root'] for v in expected.get('variants',[])}
    if data['version']!=expected.get('version') or data['root'] not in roots:
        raise ValueError('版本或 Root 与本地清单不符')
    data['path']=str(path)
    return data

def play(build,path,job):
    playback.ensure_idle()
    job.update('读取录像和地图清单',1)
    game=replay_info(path,build)
    original=hashlib.sha256(path.read_bytes()).digest()
    if build not in native.state()['versions']:assemble(build,job)
    else:
        from native_manifests import ensure
        ensure(build,job.update)
    job.update('核对客户端并部署地图',99)
    native.validate(native.state())
    if hashlib.sha256(path.read_bytes()).digest()!=original:
        raise ValueError('组装期间录像已发生变化，请重新选择')
    from zplayer.locale_cn import apply_cn
    apply_cn()
    job.update('启动原版离线观战',99)
    native_replay.replay(path,True,job)

def safe_files(folder,build):
    # 仅接受程序生成的独立目录和清单中的文件，不跟随链接或目录联接。
    expected=client_job.CLIENTS/build
    if folder!=expected or folder.resolve()!=expected or not folder.is_dir() or folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('客户端目录无效')
    marker=folder/'.zplayer.json'
    report=casc.load(casc.ROOT/'library'/f'{build}-integrity.json')
    if not marker.is_file() or marker.is_symlink() or marker.stat().st_nlink>1:raise ValueError('缺少本程序的组装清单')
    meta=casc.load(marker)
    if meta.get('build')!=build or not report.get('root') or meta.get('root')!=report['root']:
        raise ValueError('客户端标识与版本不符')
    known=set(meta['files'])
    # 引擎打开本地 CASC 时生成的共享内存文件。
    known.add('HeroesData/data/shmem')
    if not {'.build.info','engine.sha256','storage-check.json',f'Versions/Base{build}/HeroesOfTheStorm_x64.exe'}<=known:
        raise ValueError('组装清单不完整')
    files=[]
    dirs=[]
    def abort(exc):raise exc
    for parent,names,leaves in os.walk(folder,topdown=True,followlinks=False,onerror=abort):
        for name in names+leaves:
            p=Path(parent)/name
            info=p.lstat()
            if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or not p.resolve().is_relative_to(folder):
                raise ValueError('目录存在链接，已取消清理')
            if p.is_dir():
                dirs.append(p)
                continue
            if p==marker:continue
            rel=p.relative_to(folder).as_posix()
            if (rel not in known or p.suffix.lower() in ('.stormreplay','.s2ma') or
                info.st_nlink>1 or not (rel.startswith(('HeroesData/','Support64/','Versions/')) or
                rel in ('.build.info','storage-check.json','engine.sha256'))):
                raise ValueError('发现清单外文件或受保护的内容，已取消清理 '+rel)
            files.append(p)
    return files,dirs,marker

def clean(build,job):
    if build=='77692':raise ValueError('禁止清理基准客户端')
    client_job.validate(build)
    playback.ensure_idle()
    folder=client_job.CLIENTS/build
    files,dirs,marker=safe_files(folder,build)
    job.update('清理独立客户端',5)
    for i,p in enumerate(files):
        if i%50==0:job.update('清理独立客户端',5+int(90*i/len(files)))
        if p.resolve()!=p:raise ValueError('清理时路径发生变化')
        p.unlink()
    for p in reversed(dirs):p.rmdir()
    marker.unlink()
    folder.rmdir()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['play','assemble','clean','estimate','uninstall','register','estimate-resources','purge'])
    parser.add_argument('--folder',type=Path)
    parser.add_argument('--confirmation')
    parser.add_argument('build')
    parser.add_argument('--replay',type=Path)
    parser.add_argument('--confirm-clean',action='store_true')
    args=parser.parse_args()
    if args.action=='estimate-resources':
        from resource_cleanup import cleanup
        with exclusive():
            print(*cleanup(client_job.validate(args.build)))
        return
    if args.action=='estimate':
        from native_uninstall import estimate
        with exclusive():
            token,size,*_=estimate(client_job.validate(args.build))
            print(token,size)
        return
    guard=playback.reservation() if args.action=='play' else nullcontext()
    with client_job.run(args.build,args.action) as job, guard, exclusive():
        if args.action=='register' and args.folder:
            from registry_import import import_local
            playback.ensure_idle()
            import_local(args.build,args.folder.resolve(),job)
        elif args.action=='play' and args.replay:play(args.build,args.replay.resolve(),job)
        elif args.action=='assemble':assemble(args.build,job)
        elif args.action=='uninstall' and args.confirmation:
            from native_uninstall import uninstall
            uninstall(args.build,args.confirmation,job.update)
        elif args.action=='purge' and args.confirmation:
            from resource_cleanup import cleanup
            cleanup(client_job.validate(args.build),args.confirmation,job.update)
        elif args.action=='clean' and args.confirm_clean:clean(args.build,job)
        else:raise ValueError('缺少录像路径或清理确认')

if __name__=='__main__':main()
