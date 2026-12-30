"""按实际已组装的版本位图回收独占对象。所有改写先在同盘事务目录完成。"""
import hashlib
import json
import shutil
import struct
import time
from pathlib import Path

import native_increment as n
from recover import check, md
from verification_plan import records

DATA = Path('client/HeroesData/data')


def confirmation(build, old, plan, scope):
    """确认只对当前客户端代、引用计划和本次回收范围有效。"""
    return hashlib.sha256(json.dumps([build, old, plan, scope], sort_keys=True).encode()).hexdigest()


def verify_compacted(output, digest):
    """压实后从磁盘回读，核对所有保留内容的顺序及字节。"""
    with output.open('rb') as verify:
        check(hashlib.file_digest(verify,'sha256').digest()==digest.digest(),'压实后内容不一致')


def estimate(build):
    """绑定当前代和计划，确认后若任一发生变化，必须重新估算。"""
    old = n.state()
    check(build.isdigit() and build in old['versions'] and not n.pending.exists(), '客户端状态已改变')
    n.validate(old)
    plan = n.load(n.reports/'verification-plan.json')
    specs = plan['versions']
    keep = [b for b in old['versions'] if b != build]
    mask = sum(specs[b]['bit'] for b in keep)
    bit = specs[build]['bit']
    # 五个独立引导对象不在版本位图中，保留给原生存储宿主。
    drops = {e[:9]:(e, size+30) for _,m,e,size,*_ in records(n.reports,plan) if m & bit and not m & mask}
    folder = n.client/'Versions'/('Base'+build)
    exe = folder/'HeroesOfTheStorm_x64.exe'
    check(folder.resolve()==folder and exe.resolve()==exe and list(folder.iterdir())==[exe]
          and exe.stat().st_nlink==1 and md(exe.read_bytes())==specs[build]['engine'], '引擎目录与清单不符')
    size = exe.stat().st_size + sum(entry[1] for entry in drops.values())
    token = confirmation(build, old, plan, size)
    return token, size, drops, keep, old


def _layout(drops):
    # 分卷内对象紧密排列，局部压实时要更新同卷后续所有偏移。
    by_volume = {}
    buckets = n.indexes()
    for i, bucket in enumerate(buckets):
        for row in bucket:
            addr = int.from_bytes(row[9:14],'big')
            by_volume.setdefault(addr>>30,[]).append((addr % (1<<30),i,row))
    changed = set()
    empty = set()
    found = set()
    for vol, rows in by_volume.items():
        rows.sort()
        for _,_,row in rows:
            if row[:9] in drops:
                changed.add(vol)
                found.add(row[:9])
        if all(row[:9] in drops for _,_,row in rows):
            empty.add(vol)
    check(found==drops.keys(),'索引缺少待卸载对象')
    # 用尾部非空卷补上空洞，保证下一次按卷数追加时不发生冲突。
    limit = len(by_volume)-len(empty)
    moves = dict(zip(sorted(v for v in by_volume if v>=limit and v not in empty),
                     sorted(v for v in empty if v<limit),strict=True))
    changed.update(moves)
    return by_volume, changed, moves


def _stage(job, drops, old, progress):
    dest = job/'new'/DATA
    dest.mkdir(parents=True)
    layout, changed, moves = _layout(drops)
    files = old['files'].copy()
    def name(i):
        return f'data.{i:03}'
    required = sum(files[name(v)][0] for v in changed)-sum(x[1] for x in drops.values())
    check(shutil.disk_usage(job).free > required+128*1024**2,'临时磁盘空间不足')
    buckets = [[] for _ in range(16)]
    for v in changed:
        files.pop(name(v))
    for index,(v,rows) in enumerate(sorted(layout.items())):
        if v not in changed:
            for _,i,row in rows:
                buckets[i].append(row)
            continue
        progress('压实共享分卷',10+int(64*index/len(layout)))
        target = moves.get(v,v)
        src = n.data/name(v)
        check(src.resolve()==src and src.stat().st_nlink==1,'分卷路径异常')
        output = dest/name(target)
        digest = hashlib.sha256()
        with src.open('rb') as stream, output.open('xb') as out:
            for off,i,row in rows:
                length = int.from_bytes(row[14:],'little')
                check(stream.tell()==off and length>30,'分卷地址错误')
                header = stream.read(30)
                e = header[:16][::-1]
                check(e[:9]==row[:9] and int.from_bytes(header[16:20],'little')==length,'对象头不符')
                if row[:9] in drops:
                    check(drops[row[:9]]==(e,length),'独占对象完整键不符')
                    stream.seek(length-30,1)
                    continue
                addr = (target<<30)+out.tell()
                buckets[i].append(row[:9]+addr.to_bytes(5,'big')+row[14:])
                digest.update(header)
                out.write(header)
                left = length-30
                while left:
                    buf = stream.read(min(left,1024**2))
                    check(buf,'分卷截断')
                    digest.update(buf)
                    out.write(buf)
                    left -= len(buf)
            check(not stream.read(1),'卷尾多余数据')
        if not output.stat().st_size:
            output.unlink()
        else:
            verify_compacted(output,digest)
    n.pack(dest,{},existing=buckets)
    for f in dest.glob('*.idx'):
        with f.open('ab') as stream:
            check(stream.tell()<=2097152,'索引容量不足')
            stream.truncate(2097152)
    for f in dest.iterdir():
        files[f.name]=[f.stat().st_size,f.stat().st_mtime_ns,n.digest(f) if f.suffix=='.idx' else None]
    paths=[DATA/name(v) for v in sorted(changed)]
    paths.extend(DATA/f.name for f in dest.glob('*.idx'))
    return files,paths


def rollback(job):
    """只还原已成功备份的路径。恢复中断后可重复调用。"""
    check(n.pending.exists() and n.load(n.pending)==job.name and not (job/'committed.json').exists(),
          '卸载事务已结束')
    for rel in reversed(n.load(job/'uninstall.json')):
        backup=job/'old'/rel
        dst=n.lab/rel
        check(dst.resolve()==dst and dst.is_relative_to(n.lab) and backup.resolve()==backup
              and backup.is_relative_to(job/'old'),'卸载回滚路径错误')
        if backup.exists():
            if dst.exists():
                n.move(dst,job/'new'/rel)
            n.move(backup,dst)
    n.validate(n.state())
    n.move(n.pending,job/'rolled-back.json')


def uninstall(build, confirmed, progress):
    """在客户端互斥锁内执行。提交前保留每个原始分卷，提交后仅释放本次备份。"""
    n.ensure_idle()
    token,size,drops,keep,old=estimate(build)
    check(token==confirmed,'客户端状态已改变')
    progress('核对共享索引',5)
    n.audit(n.data,old['versions'],reports=n.reports,shared_host=True)
    job=n.history/f'{build}-{time.time_ns()}'
    check(job.resolve()==job and not job.exists(),'事务目录异常')
    files,paths=_stage(job,drops,old,progress)
    n.put(job/'new/client/.build.info',(n.lab/(max(keep,key=int,default='77692')+'.info')).read_bytes())
    n.write(job/'new/current.json',dict(versions=keep,generation=job.name,files=files))
    if (n.data/'shmem').exists():
        paths.append(DATA/'shmem')
    paths.extend([Path('client/Versions')/('Base'+build),Path('client/.build.info'),Path('current.json')])
    n.write(job/'uninstall.json',[p.as_posix() for p in paths])
    n.ensure_idle()
    check(estimate(build)[0]==token,'客户端状态已改变')
    n.write(n.pending,job.name)
    try:
        for rel in paths:
            n.move(n.lab/rel,job/'old'/rel)
            if (job/'new'/rel).exists():
                n.move(job/'new'/rel,n.lab/rel)
        progress('核对剩余版本',90)
        n.validate(n.state())
        n.audit(n.data,keep,reports=n.reports,shared_host=True)
        n.move(n.pending,job/'committed.json')
    except BaseException:
        rollback(job)
        raise
    for rel in paths:
        f=job/'old'/rel
        check(f.resolve()==f and f.is_relative_to(job/'old'),'事务备份路径错误')
        if f.is_dir():
            (f/'HeroesOfTheStorm_x64.exe').unlink()
            f.rmdir()
        else:
            f.unlink()
    progress('卸载完成',100)
