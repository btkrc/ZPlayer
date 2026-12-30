"""在独立进程中校验追加层并组装运行副本，禁止发布到正式目录。"""
import argparse
import json
import msvcrt
import sqlite3
import time
from contextlib import closing

from registry import lab, chain, reports, plan, native, read, check, download, fmt, home
import dual_casc
from assemble import verified
from verification_plan import records
from zplayer.integrity import signature


def isolate():
    """只对本进程使用隔离路径，复制的归档必须与正式基线一致。"""
    root=lab/'runtime/dual-casc'
    check(root.resolve()==root and root.is_dir() and root!=home/'runtime/dual-casc','隔离目录无效')
    native.home=lab
    native.lab=root
    native.client=root/'client'
    native.active=native.client/'.build.info'
    native.data=dual_casc.data=native.client/'HeroesData/data'
    native.current=root/'current.json'
    native.pending=root/'pending.json'
    native.history=root/'increments'
    native.reports=lab
    check(native.history.resolve()==native.history and not native.pending.exists(),'隔离事务未完成')


def project():
    """发布基线的只读副本和增量引用目录，不更改历史清单和位图。"""
    versions,layers,parent=chain()
    base=read(reports/'verification-plan.json')
    scan=read(reports/'scan.json')
    native.put(lab/'base.json',(reports/'verification-plan.json').read_bytes())
    native.put(lab/'verification.bin',plan.read_bytes())
    for _,info in layers:
        scan['builds'][info['build']]=dict(version=info['version'],variants=[dict(root=info['spec']['root'])])
    meta=dict(base,versions=versions,layers=[d for d,_ in layers])
    download.save(lab/'verification-plan.json',meta)
    download.save(lab/'scan.json',scan)
    return meta,parent


def assemble(b):
    """复核已安装引用与新增资源，随后复用生产组装器的签名、发布与失败回滚。"""
    old=native.state()
    native.validate(old)
    check(b not in old['versions'],'已安装该版本')
    meta,parent=project()
    spec=meta['versions'][b]
    prior=sum(meta['versions'][k]['bit'] for k in old['versions'])
    need={}
    total=0
    for c,m,e,n,*_ in records(lab,meta):
        if m&spec['bit']:
            total+=1
            if not m&prior:need[c]=(e,n)
    check(total==spec['planned'],'版本对象数不符')
    native.audit(native.data,old['versions'],reports=lab,shared_host=True)
    path=lab/'library/objects.sqlite'
    check(path.resolve()==path and path.is_file(),'隔离资源库缺失')
    with closing(sqlite3.connect(path)) as db:
        check(db.execute('pragma wal_checkpoint(truncate)').fetchone()[0]==0,'下载尚未结束')
        check(db.execute('pragma quick_check').fetchone()==('ok',),'隔离数据库异常')
        rows=[r for r in db.execute('select * from objects order by pack,pos') if r[0] in need]
    check(len(rows)==len(need) and all(need[c]==(e,n) and (home/p).resolve().is_relative_to(lab)
          for c,e,p,_,n in rows),'增量包缺失或定位异常')
    stamps={p:signature(home/p) for _,_,p,_,_ in rows}
    count=sum(1 for _ in verified(rows))
    check(count==len(need) and all(signature(home/p)==s for p,s in stamps.items()),'本次增量复核失败')
    check(chain()[2]==parent,'登记链已变化')
    report=dict(spec,complete=True,verified=total,reused=total-count,checked=count,
                planSHA256=meta['sha256'],head=parent,packages=stamps)
    download.save(lab/f'library/{b}-integrity.json',report)
    job=native.prepare(b)
    check(chain()[2]==parent,'暂存期间登记链变化')
    native.publish(job)
    return dict(generation=native.state()['generation'],added=count,reused=total-count)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('build')
    parser.add_argument('--cycle',action='store_true',help='仅在实验副本卸载并重新组装追加版本')
    args=parser.parse_args()
    b=args.build
    check(b.isdigit() and b not in read(reports/'verification-plan.json')['versions'],'只允许实验新增版本')
    original=native.state()
    native.validate(original)
    isolate()
    with (native.lab/'increment.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        check(native.state()==original,'隔离副本与正式基线不符')
        result=dict(first=assemble(b))
        download.save(lab/'assembly.json',result)
        if args.cycle:
            import native_uninstall
            token,size,*_=native_uninstall.estimate(b)
            native_uninstall.uninstall(b,token,lambda *msg:print(*msg,flush=True))
            check(native.state()['versions']==original['versions'],'卸载后历史版本改变')
            result.update(released=size,remaining=len(original['versions']))
            download.save(lab/'assembly.json',result)
            result['reassembled']=assemble(b)
        check(read(home/'runtime/dual-casc/current.json')==original,'正式基线已变化')
        download.save(lab/'assembly.json',result)
        print(result)
