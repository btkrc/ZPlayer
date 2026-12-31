"""在大厅共享存储上按需追加原生 CASC 分卷，不改写现有分卷。"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import time
from pathlib import Path
from contextlib import closing

from dual_casc import home, lab, data, client, reports, check, put, snapshot, md, verified, pack
from dual_test import audit, digest
from zplayer.playback import ensure_idle
from recover import decode

history = lab/'increments'
current = lab/'current.json'
pending = lab/'pending.json'
active = client/'.build.info'


def load(path):
    return json.loads(path.read_bytes())


def write(path, value):
    tmp=path.with_name(path.name+'.'+str(time.time_ns())+'.tmp')
    put(tmp, json.dumps(value, ensure_ascii=False, indent=2).encode())
    move(tmp,path)


def state():
    if current.exists():
        return load(current)
    check(load(lab/'audit.json')['baseline']==digest(lab/'baseline.json'),'双版本审计不符')
    return dict(versions=load(lab/'assembled.json')['versions'], files=load(lab/'baseline.json'), generation='base')


def validate(old):
    check(lab.resolve()==lab and client.resolve()==client and data.resolve()==data,'实验目录发生重定向')
    files=snapshot()
    files.pop('shmem',None)
    check(files==old['files'],'索引、分卷或临时锁与基准不一致')
    check({f.name for f in (client/'Versions').glob('Base*')}=={'Base'+b for b in old['versions']},'引擎目录与记录不符')
    check(active.read_bytes()==(lab/(max(old['versions'],key=int,default='77692')+'.info')).read_bytes(),'当前配置与首启版本不符')


def union(builds,old):
    plan=load(reports/'verification-plan.json')
    versions=plan['versions']
    from verification_plan import records
    prior=sum(versions[b]['bit'] for b in old['versions'])
    wanted=sum(versions[b]['bit'] for b in builds)
    additions={}
    counts={}
    for c,m,e,n,*_ in records(reports,plan):
        mask=m & wanted
        if mask:
            counts[mask]=counts.get(mask,0)+1
            if not m & prior:
                additions[c]=(e,n)
    for b in builds:
        v=versions[b]
        needed=sum(n for mask,n in counts.items() if mask & v['bit'])
        check(needed==v['planned'],'计划对象数量不符 '+b)
        report=load(home/f'library/{b}-integrity.json')
        if b=='77692':
            # 初版下载报告没有引擎字段，须另核对当前对象账本中的引擎证据。
            from zplayer.integrity import status
            records,dirty=status()
            check(report['complete'] and report['verified']==needed and report['root']==v['root']
                  and b not in dirty and records[b]['engineState']=='valid','基准版本证据不全')
            report=records[b]
        check(report['complete'] and report['verified']==needed and report['root']==v['root'] and report['engine']==v['engine'],'版本校验报告不完整 '+b)
    return {b:versions[b] for b in builds},additions


def indexes():
    result=[]
    for i in range(16):
        buf=(data/f'{i:02x}00000001.idx').read_bytes()
        size=int.from_bytes(buf[32:36],'little')
        check(size%18==0 and 40+size<=len(buf)==2097152,'索引长度错误')
        result.append([buf[j:j+18] for j in range(40,40+size,18)])
    return result


def signed(exe,version):
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script=r"""
$ErrorActionPreference='Stop'
$env:PSModulePath="$PSHOME\Modules"
Import-Module Microsoft.PowerShell.Security
$f=Get-Item -LiteralPath $env:ZPLAYER_ENGINE
$s=Get-AuthenticodeSignature -LiteralPath $f.FullName
if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Blizzard Entertainment'){exit 2}
if($f.VersionInfo.FileVersion -ne $env:ZPLAYER_VERSION){exit 3}
"""
    subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',script],
                   env=dict(os.environ,ZPLAYER_ENGINE=str(exe),ZPLAYER_VERSION=version),check=True)


def configure(stage,build,v,version):
    # 卸载保留小型配置快照，重装沿用原配置键，避免破坏既有 profile。
    if (lab/(build+'.info')).is_file():
        from zplayer.launch_profile import build_info
        raw,key=build_info(lab,build)
        cfg=Path('client/HeroesData/config')/key[:2]/key[2:4]/key
        put(stage/cfg,(lab/cfg).read_bytes())
        put(stage/(build+'.info'),raw)
        return
    info=(lab/'77692.info').read_bytes()
    key=info.decode().splitlines()[1].split('|')[2]
    cfg=(client/'HeroesData/config'/key[:2]/key[2:4]/key).read_bytes()
    check(md(cfg)==key,'配置模板损坏')
    cfg=cfg.replace(b'B77692',b'B'+build.encode()).replace(b'894aadafa4b36e176cd13fe490eb5b1e',v['root'].encode())
    cfg=cfg.replace(b'Heroes.49',('Heroes.'+version.split('.')[1]).encode())
    new=md(cfg)
    put(stage/'client/HeroesData/config'/new[:2]/new[2:4]/new,cfg)
    put(stage/(build+'.info'),info.replace(key.encode(),new.encode()).replace(b'2.49.1.77692',version.encode()))


def prepare(build,progress=None,*,batch=None):
    old=state()
    validate(old)
    if build in old['versions']:
        print('该版本已组装，无新增对象',build)
        return
    builds=batch or [build]
    check(build==builds[-1] and len(set(builds))==len(builds) and not set(builds).intersection(old['versions']),'增量版本重复')
    specs,missing=union(builds,old)
    v=specs[build]
    total=sum(n for _,n in missing.values())
    print('准备增量',build,'新增',len(missing),'复用引用次数',sum(x['planned'] for x in specs.values())-len(missing),'字节',total,flush=True)
    check(shutil.disk_usage(home).free>total+2**30,'增量空间不足')
    path=home/'library/objects.sqlite'
    wal=path.with_name(path.name+'-wal')
    check(not wal.exists() or not wal.stat().st_size,'共享库有未合并事务')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('pragma mmap_size=536870912')
        rows=[r for r in db.execute('select ckey,ekey,pack,pos,size from objects') if r[0] in missing]
    check(len(rows)==len(missing) and all(missing.pop(c)==(e,n) for c,e,_,_,n in rows),'共享库定位失败')
    rows.sort(key=lambda r:(r[2],r[3]))
    if progress:progress('合并本地索引',10)
    buckets=indexes()
    seen={r[:9] for bucket in buckets for r in bucket}
    count=sum(map(len,buckets))
    seen.update(e[:9] for _,e,*_ in rows)
    check(len(seen)==count+len(rows),'新增对象短键冲突')
    del seen
    job=history/f'{build}-{time.time_ns()}'
    print('工作目录',job,flush=True)
    stage=job/'new'
    dest=stage/'client/HeroesData/data'
    scan=load(reports/'scan.json')['builds']
    engines={}
    for b in builds:
        configure(stage,b,specs[b],scan[b]['version'])
        engines[specs[b]['engine']]=stage/f'client/Versions/Base{b}/HeroesOfTheStorm_x64.exe'
    version=scan[build]['version']
    exe=engines[v['engine']]
    first=len(list(data.glob('data.???')))
    def objects():
        for i,(c,e,buf) in enumerate(verified(rows),1):
            if c.hex() in engines:
                put(engines[c.hex()],decode(buf,e.hex(),c.hex()))
            if progress and (i==1 or i%500==0):
                progress(f'校验并写入 {i:,} / {len(rows):,}',round(12+68*i/len(rows),1))
            if i%4000==0:
                print('已校验',i,'/',len(rows),flush=True)
            yield e.hex(),buf
        if progress:progress('生成共享索引',82)
        print('生成合并索引',flush=True)
    pack(dest,{},objects(),first_volume=first,existing=buckets)
    for f in dest.glob('*.idx'):
        with f.open('ab') as h:
            h.write(bytes(2097152-h.tell()))
    del buckets
    from assemble import read_group
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for key,target in engines.items():
            if not target.exists():
                row=db.execute('select ckey,ekey,pack,pos,size from objects where ckey=?',(bytes.fromhex(key),)).fetchone()
                c,e,buf=read_group([row])[0]
                put(target,decode(buf,e.hex(),c.hex()))
            check(md(target.read_bytes())==key,'引擎校验失败 '+key)
    versions=old['versions']+builds
    leader=max(versions,key=int)
    put(stage/'client/.build.info',((stage if leader in builds else lab)/(leader+'.info')).read_bytes())
    check(sum(f.stat().st_size for f in dest.glob('data.???'))==total+30*len(rows),'增量长度不符')
    result=dict(build=build,version=version,versions=versions,parent=old['generation'],leader=leader,
                added=len(rows),reused=sum(x['planned'] for x in specs.values())-len(rows),encodedBytes=total,first=first,
                records=count+len(rows),engine=digest(exe),volumes=len(list(dest.glob('data.???'))))
    result['builds']=builds
    result['stamps']={f.name:[f.stat().st_size,f.stat().st_mtime_ns] for f in dest.iterdir()}
    write(job/'prepared.json',result)
    print('暂存完成',job.name,'新增分卷',result['volumes'],flush=True)
    return job


def job_path(name):
    import re
    check(re.fullmatch(r'[0-9]+-[0-9]+',name) is not None,'无效任务编号')
    job=history/name
    check(job.resolve()==job and job.is_dir(),'无效任务路径')
    return job


def move(src,dst):
    check(src.resolve()==src and dst.resolve()==dst and not dst.exists(),'路径异常或目标已存在 '+str(dst))
    dst.parent.mkdir(exist_ok=True,parents=True)
    src.rename(dst)


def restore(job):
    # 按清单逆序撤回，已移动的文件保留在事务目录中，可重复执行。
    ensure_idle()
    if (job/'uninstall.json').exists():
        from native_uninstall import rollback
        rollback(job)
        return
    stage=job/'new'
    for rel in reversed(load(job/'moves.json')):
        check(not Path(rel).is_absolute() and '..' not in Path(rel).parts,'事务相对路径无效')
        dst=lab/rel
        check(dst.resolve()==dst and dst.is_relative_to(lab),'事务路径越界')
        backup=job/'old'/rel
        if not (stage/rel).exists() and dst.exists():
            move(dst,stage/rel)
        if backup.exists():
            move(backup,dst)
    shmem=data/'shmem'
    if (job/'old/shmem').exists():
        if shmem.exists():
            move(shmem,job/f'shmem-{time.time_ns()}')
        move(job/'old/shmem',shmem)
    validate(state())
    move(pending,job/'rolled-back.json')
    print('已回滚，保留增量分卷',job)


def publish(job,progress=None):
    old=state()
    validate(old)
    stage=job/'new'
    r=load(job/'prepared.json')
    b=r['build']
    check(b.isdigit() and old['generation']==r['parent'] and b not in old['versions'],'暂存基准不符')
    check(not (job/'moves.json').exists(),'请勿重复发布已执行的事务')
    builds=r.get('builds',[b])
    plan=load(reports/'verification-plan.json')['versions']
    scan=load(reports/'scan.json')['builds']
    check(builds[-1]==b and len(set(builds))==len(builds) and not set(builds).intersection(old['versions']),'批次版本冲突')
    if progress:progress('核对引擎版本与暴雪签名',90)
    for item in builds:
        spec=plan[item]
        exe=stage/f'client/Versions/Base{item}/HeroesOfTheStorm_x64.exe'
        check(md(exe.read_bytes())==spec['engine'],'引擎摘要不符 '+item)
        if item==b:
            check(digest(exe)==r['engine'],'暂存引擎摘要不符')
        signed(exe,scan[item]['version'])
        print('签名及版本通过',item,flush=True)
    folder=stage/'client/HeroesData/data'
    versions=old['versions']+builds
    check(versions==r['versions'] and r['leader']==max(versions,key=int),'版本集合错误')
    check(len(list(folder.glob('*.idx')))==16,'索引不全')
    if 'stamps' in r:
        check(r['stamps']=={f.name:[f.stat().st_size,f.stat().st_mtime_ns] for f in folder.iterdir()},'暂存归档发生变化')
    files=dict(old['files'])
    for f in folder.iterdir():
        files[f.name]=[f.stat().st_size,f.stat().st_mtime_ns,digest(f) if f.suffix=='.idx' else None]
    write(stage/'current.json',dict(versions=versions,generation=job.name,files=files))
    moves=[p.relative_to(stage).as_posix() for p in sorted(folder.glob('data.???'))]
    for item in builds:
        key=(stage/(item+'.info')).read_text().splitlines()[1].split('|')[2]
        check(len(key)==32 and key.isalnum(),'配置键非法')
        config=Path('client/HeroesData/config')/key[:2]/key[2:4]/key
        raw=(stage/config).read_bytes()
        check(md(raw)==key and ('root = '+plan[item]['root']) in raw.decode().splitlines(),'配置校验错误')
        for rel in (config.as_posix(),item+'.info'):
            if (lab/rel).exists():
                check((lab/rel).read_bytes()==(stage/rel).read_bytes(),'保留配置与暂存不一致')
            else:
                moves.append(rel)
        moves.append(f'client/Versions/Base{item}')
    for rel in moves:
        check(not (lab/rel).exists(),'禁止覆盖已有资源 '+rel)
    moves.extend([p.relative_to(stage).as_posix() for p in sorted(folder.glob('*.idx'))])
    moves.extend(['client/.build.info','current.json'])
    for rel in moves:
        check((stage/rel).exists(),'暂存内容不完整')
    write(job/'moves.json',moves)
    ensure_idle()
    validate(old)
    if progress:progress('发布分卷并核对联合索引',95)
    write(pending,job.name)
    try:
        if (data/'shmem').exists():
            move(data/'shmem',job/'old/shmem')
        for rel in moves:
            dest=lab/rel
            if dest.exists():
                move(dest,job/'old'/rel)
            move(stage/rel,dest)
        validate(state())
        check(audit(data,versions,reports=reports,shared_host=True)==r['records'],'联合索引核对失败')
        write(job/'published.json',r)
    except BaseException:
        restore(job)
        raise
    move(pending,job/'committed.json')
    print('已完成增量发布及核查',b,'联合索引条数',r['records'])


def run(args):
    if args.action=='rollback':
        if pending.exists():
            job=job_path(load(pending))
        else:
            validate(state())
            job=job_path(state()['generation'])
            check(not (job/'uninstall.json').exists(),'卸载已提交，请通过重新组装恢复')
            write(pending,job.name)
        restore(job)
        return
    check(not pending.exists(),'上次发布未完成，请先执行 rollback')
    if args.action=='publish':
        publish(job_path(args.target))
        return
    validate(state())
    if args.action=='check':
        print('存储基准检查通过',state()['versions'])
        return
    if args.action=='add-remaining':
        import sys
        sys.path.insert(0,str(home/'src'))
        from zplayer.integrity import status
        records,dirty=status()
        plan=load(reports/'verification-plan.json')['versions']
        check(set(plan)==set(records) and not dirty and all(r['complete'] for r in records.values()),'共享库存在未通过复核的版本')
        remaining=sorted(set(plan)-set(state()['versions']),key=int)
        if not remaining:
            print('所有版本已组装')
            return
        ensure_idle()
        job=prepare(remaining[-1],batch=remaining)
        publish(job)
        return
    check(args.target in load(reports/'verification-plan.json')['versions'],'未知版本')
    job=prepare(args.target)
    if job and args.action=='add':
        publish(job)


if __name__=='__main__':
    import msvcrt
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['add','add-remaining','prepare','publish','check','rollback'])
    parser.add_argument('target',nargs='?')
    args=parser.parse_args()
    check(lab.resolve()==lab and history.resolve()==history,'实验路径异常')
    with (lab/'increment.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        run(args)
