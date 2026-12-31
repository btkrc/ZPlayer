"""按录像头部选择版本。所有输入均来自本机，播放不请求网络。"""
from pathlib import Path
import argparse,hashlib,sys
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

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['play','assemble','estimate','uninstall','register','estimate-resources','purge','estimate-unregister','unregister','reactivate'])
    parser.add_argument('--folder',type=Path)
    parser.add_argument('--confirmation')
    parser.add_argument('build')
    parser.add_argument('--replay',type=Path)
    args=parser.parse_args()
    if args.action=='estimate-unregister':
        from registration import change
        with exclusive():print(change(client_job.validate(args.build)))
        return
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
        elif args.action=='unregister' and args.confirmation:
            from registration import change
            change(args.build,args.confirmation,job.update)
        elif args.action=='reactivate' and args.replay:
            from registration import change
            change(args.build,progress=job.update,replay=args.replay.resolve())
        elif args.action=='purge' and args.confirmation:
            from resource_cleanup import cleanup
            cleanup(client_job.validate(args.build),args.confirmation,job.update)
        else:raise ValueError('缺少录像路径或清理确认')

if __name__=='__main__':main()
