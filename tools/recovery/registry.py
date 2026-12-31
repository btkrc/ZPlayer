"""隔离登记。每个子计划只存新增引用和新增对象，不替换原始计划。"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from contextlib import closing
import sqlite3

import archives
import download
import ledger
from verification_plan import reports, plan, fmt, append_bit, read, config
from recover import home, check, md, decode, root_entries, encoding, install

sys.path.insert(0,str(home/'tools/diagnostics'))
import native_increment as native

lab=home/'runtime/registry-lab'
head=lab/'head.json'
sha=lambda data:hashlib.sha256(data).hexdigest()


def targets_for_bits(meta):
    """追加位按完整历史分配，注销最高位后也不能复用旧编号。"""
    if not meta.get('inactive'):return meta['versions'].copy()
    versions=read(reports/'base.json')['versions']
    for d in meta.get('layers',[]):
        info=read(reports/d/'meta.json')
        versions[info['build']]=info['spec']
    return versions


def chain():
    """从账本固定的基础哈希逐代验证，返回版本表和增量引用段。"""
    base=ledger.checked_base()
    versions=base['versions'].copy()
    reserved=targets_for_bits(base)
    installed=base.get('layers',[])
    original='base.json' if base.get('inactive') else 'verification-plan.json'
    parent=installed[-1] if installed else sha((reports/original).read_bytes())
    layers=[(d,read(reports/d/'meta.json')) for d in installed]
    pending=read(head) if head.exists() else []
    check(pending[:len(installed)]==installed,'实验登记链与正式版本不一致')
    for digest in pending[len(installed):]:
        check(len(digest)==64 and all(c in '0123456789abcdef' for c in digest),'登记索引错误')
        folder=lab/digest
        raw=(folder/'meta.json').read_bytes()
        meta=json.loads(raw)
        b=meta['build']
        check(sha(raw)==digest and meta['parent']==parent and b not in reserved,'追加链损坏')
        check(meta['spec']['bit']==append_bit(reserved),'版本编号冲突')
        reserved[b]=meta['spec']
        for name in ('refs.bin','added.bin'):
            check(sha((folder/name).read_bytes())==meta[name],'追加文件损坏')
        versions[b]=meta['spec']
        layers.append((digest,meta))
        parent=digest
    return versions,layers,parent


def register(b):
    """只读解析已通过哈希约束的发行清单，原子发布一个追加段。"""
    versions,layers,parent=chain()
    reserved=targets_for_bits(read(reports/'verification-plan.json'))
    reserved.update(versions)
    check(b not in reserved and b.isdigit(),'版本已存在或无效')
    line=next(x.split('|') for x in (reports/'versions.txt').read_text().splitlines() if x.startswith('us|') and x.split('|')[4]==b)
    bc,cc=line[1:3]
    cfg=config(lab/bc,bc)
    check(cfg['build-name']==['B'+b],'客户端版本不符')
    def manifest(name):
        c,e=cfg[name]
        return decode((lab/e).read_bytes(),e,c)
    engine=install(manifest('install'))[f'Versions/Base{b}/HeroesOfTheStorm_x64.exe']
    root,=cfg['root']
    en=encoding(manifest('encoding'))
    loc=archives.locations(config('cc',cc))
    def locate(k):
        values=en[k]
        e=next(values[i:i+16] for i in range(0,len(values),16) if values[i:i+16] in loc)
        a,o,n=loc[e]
        return e,n,bytes.fromhex(a),o
    c=bytes.fromhex(root)
    e=locate(c)[0].hex()
    keys=set(root_entries(decode((lab/e).read_bytes(),e,root)))
    spec=dict(root=root,encoding=e,engine=engine,bit=append_bit(reserved),rootObjects=len(keys))
    keys.update((c,bytes.fromhex(engine)))
    spec['planned']=len(keys)
    stage=lab/str(time.time_ns())
    stage.mkdir()
    with (stage/'refs.bin').open('xb') as out:
        for key in sorted(keys):out.write(key)
    old=native.state()
    native.validate(old)
    native.audit(native.data,old['versions'],reports=reports,shared_host=True)
    mask=sum(versions[v]['bit'] for v in old['versions'])
    delta=keys.copy()
    for k,m,*_ in fmt.iter_unpack(plan.read_bytes()):
        if m&mask:delta.discard(k)
        keys.discard(k)
    for digest,_ in layers:
        for k,*_ in fmt.iter_unpack((lab/digest/'added.bin').read_bytes()):keys.discard(k)
    rows=[]
    with (stage/'added.bin').open('xb') as out:
        for key in sorted(keys):
            ek,n,a,o=locate(key)
            out.write(fmt.pack(key,spec['bit'],ek,n,a,o,0))
            rows.append((a.hex(),o,n,key,ek))
    jobs=download.split(sorted(rows),set())
    info=dict(build=b,version=line[5],parent=parent,spec=spec,buildConfig=bc,cdnConfig=cc,
              generation=old['generation'],cascAdded=len(delta),newObjects=len(keys),
              transfer=sum(y-x for _,x,y,_ in jobs),ranges=len(jobs))
    for name in ('refs.bin','added.bin'):info[name]=sha((stage/name).read_bytes())
    download.save(stage/'meta.json',info)
    digest=sha((stage/'meta.json').read_bytes())
    check(chain()[2]==parent and native.state()==old,'登记期间基线改变')
    if not (lab/digest).exists():stage.rename(lab/digest)
    before=[d for d,_ in layers]
    backup=lab/f'backup-{time.time_ns()}.json'
    download.save(backup,before)
    try:
        download.save(head,before+[digest])
        check(chain()[2]==digest,'追加验证失败')
    except BaseException:
        download.save(head,before)
        raise
    print(info,flush=True)


def fetch_delta(b):
    """隔离对象库仅接收追加段。复用下载器的分块验证、断点续传及失败记录。"""
    versions,layers,_=chain()
    digest,meta=next(pair for pair in layers if pair[1]['build']==b)
    check(native.state()['generation']==meta['generation'],'共享存储基线已变化')
    native.validate(native.state())
    rows=sorted((a.hex(),o,n,c,e) for c,_,e,n,a,o,_ in fmt.iter_unpack((lab/digest/'added.bin').read_bytes()))
    download.lib=lab/'library'
    download.packs=download.lib/'packs'
    check(download.packs.resolve()==download.packs,'隔离资源路径异常')
    with closing(download.connect()) as db:
        valid={c for c, in db.execute('select ckey from objects')}
        for a,o,n,c,e in rows:
            file=lab/e.hex()
            if c not in valid and file.is_file():
                download.verify_one(file.read_bytes(),(a,o,n,c,e),o)
                download.record(db,file,o,[(a,o,n,c,e)])
                valid.add(c)
        db.commit()
        jobs=download.split(rows,valid)
        print('追加区间',len(jobs),'传输字节',sum(y-x for _,x,y,_ in jobs),flush=True)
        errors=download.transfer(db,jobs,10,b)
        check(not errors,'存在未完成下载，重新执行以续传')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('build')
    parser.add_argument('--download',action='store_true')
    args=parser.parse_args()
    (fetch_delta if args.download else register)(args.build)
