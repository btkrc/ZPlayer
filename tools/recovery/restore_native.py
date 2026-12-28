"""从 31 版资源备份离线构建新的 runtime。源目录及已有运行环境只读。"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import struct
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'diagnostics'))
from native_increment import signed, load, check, pack, put, decode, md
from assemble import verified, read_group
from dual_test import audit
from zplayer import map_store
from zplayer.integrity import signature

# 固定本批次的计划和原版文件集合，不能由备份内的未校验字段指定写入位置。
PLAN='87b1a00ad3e2c187c1787a7a50f83290e749d2746711bb3b2764aa2e1e7b65fc'
MAPS='5fb59785f3e3cea08b49bd5e2e8c2c99fced519d9400cd8f07a2be18b1bf5c78'
SUPPORT='623b77ff5a43b462b44a586aee7833606573316af6e84d8f1e08d9024537f7ad'
SEEDS={
    '511d2714f652eaa2a82f660550a78030':'257546cea932f2e9b244dca2f0f0cf99',
    '7e39145277ae9f3412e0631de6b7c532':'e9a142803838d6ec1719553cf34b229f',
    'e91681210224b3399078d9b10ae0294d':'1d795b83a025142e1074c4e1e90787ea',
}
EXTRA={'3ccfe04945599417f3de95cb0750c8fb':'6991cecf95c1917af07b52c9a063d64c',
       'c0506d173d5de838ecdfd92021d800e5':'132161a5d7d67f7c1b2bc6b026ef0041'}
RECORD=struct.Struct('>16sQ16sI16sQB')


def checksum(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def save(path,value):
    put(path,json.dumps(value,ensure_ascii=False,indent=2).encode())


def bundle(files):
    return hashlib.sha256(b''.join(p.name.encode()+hashlib.sha256(p.read_bytes()).digest()
                                  for p in sorted(files))).hexdigest()


def maps(source,target=None):
    store=source/'library/maps'
    manifest=load(store/'manifest.json')
    keys=sorted(manifest['keys'])
    check(checksum(keys)==MAPS and len(manifest['replays'])==184 and
          {k for r in manifest['replays'] for k in r['keys']}==set(keys),'地图清单与本批录像不符')
    for key in keys:
        blob=map_store.object_path(key,store/'objects').read_bytes()
        check(hashlib.sha256(blob).hexdigest()==key,'地图校验失败 '+key)
        if target:
            dst=map_store.object_path(key,target/'maps/objects')
            put(dst,blob)
            check(map_store.digest(dst)==key,'运行地图写入异常')
    if target and not (target/'maps/integrity.json').exists():
        save(target/'maps/integrity.json',map_store.summary(manifest,set(keys),{},'已完成'))
    print('地图校验通过',len(keys),flush=True)


def bootstrap(source,versions,builds,config,indices,target=None):
    # 只接受完整、与本批基准相同的原始配置和归档目录表。
    infos=[builds/(b+'.info') for b in versions]
    configs=list(config.glob('*/*/*'))
    indexes=list(indices.glob('*.index'))
    check(bundle(infos)=='067b34d70244fe19f23ea78d9860ec9dca80eecadf24a17b131010dd825dd8f0','版本启动配置不匹配')
    check(bundle(configs)=='4288dabd14a41c538111621e626c4d91155345c1195a73188760b09b24b9c06a','版本配置不匹配')
    check(bundle(indexes)=='f78afd1d9fa3178dbe9cc77e8ba4d1177d70719dc2c62c6676e15024a1fa8c8c','归档索引不匹配')
    scan=load(source/'runtime/reports/scan.json')['builds']
    for b,v in versions.items():
        info=(builds/(b+'.info')).read_text().splitlines()[1].split('|')
        key=info[2]
        raw=(config/key[:2]/key[2:4]/key).read_bytes()
        check(md(raw)==key and 'root = '+v['root'] in raw.decode().splitlines() and
              info[11]==scan[b]['version'] and any(row['root']==v['root'] for row in scan[b]['variants']),
              '版本清单不匹配 '+b)
    if target:
        lab=target/'dual-casc'
        for p in infos:put(lab/p.name,p.read_bytes())
        for p in configs:put(lab/'client/HeroesData/config'/p.name[:2]/p.name[2:4]/p.name,p.read_bytes())
        for p in indexes:put(lab/'client/HeroesData/indices'/p.name,p.read_bytes())
        put(lab/'client/.build.info',(builds/(max(versions,key=int)+'.info')).read_bytes())
        save(target/'reports/scan.json',dict(builds=scan))
    return scan


def locate(source,name):
    rel=Path(name)
    check(not rel.anchor and '..' not in rel.parts and ':' not in name and
          (rel.parts[:2]==('library','packs') or rel.parts[:1]==('research',)),'资源路径非法 '+name)
    path=source/rel
    check(path.resolve()==path and path.is_file(),'缺失或重定向的资源 '+name)
    return path


def records(source,meta):
    raw=(source/'runtime/reports/verification.bin').read_bytes()
    check(hashlib.sha256(raw).hexdigest()==meta['sha256'],'资源引用表摘要不匹配')
    required={c:(e,n) for c,m,e,n,*_ in RECORD.iter_unpack(raw) if m}
    del raw
    path=source/'library/objects.sqlite'
    wal=path.with_name(path.name+'-wal')
    check(not wal.exists() or wal.stat().st_size==0,'备份数据库存在未合并的事务')
    files={}
    rows=[]
    extra=[]
    prefixes={bytes.fromhex(e)[:9] for e in SEEDS}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('pragma mmap_size=536870912')
        for row in db.execute('select ckey,ekey,pack,pos,size from objects'):
            c,e,name,pos,n=row
            if name not in files:
                p=locate(source,name)
                files[name]=(p.stat().st_size,signature(p))
            check(pos>=0 and n>0 and pos+n<=files[name][0],'对象越界 '+name)
            if c in required:
                check(required.pop(c)==(e,n),'对象位置表与资源计划不一致 '+c.hex())
                rows.append(row)
            elif EXTRA.get(e.hex())==c.hex():
                extra.append(row)
            else:
                raise ValueError('未知资源 '+c.hex())
            check(e[:9] not in prefixes,'索引短键冲突')
            prefixes.add(e[:9])
    check(not required and len(extra)==2,'缺少计划对象或引导对象')
    rows.sort(key=lambda r:(r[2],r[3]))
    print('核对通过',len(files),'个资源文件，计划对象',len(rows),flush=True)
    return rows,extra,files


def programs(source,versions):
    install=load(source/'runtime/reports/install-B89566.json')
    targets={}
    for name in ('concrt140 d3dcompiler_47 d3dcsx_47 d3dx11_42 d3dx9_42 fmodex64_4_44_23 '
                 'icudt52 icuin52 icuuc52 msvcp100 msvcp140 msvcp140_1 msvcp140_2 msvcr100 '
                 'ortp_x64 ucrtbase vccorlib140 vcruntime140 vivoxsdk vivoxsdk_x64 HeroesSwitcher_x64').split():
        file='Support64/'+name+('.exe' if name=='HeroesSwitcher_x64' else '.dll')
        key=install[file.replace('vivoxsdk_x64.dll','vivoxsdk.dll')]
        targets.setdefault(bytes.fromhex(key),[]).append(file)
    for b,v in versions.items():
        targets[bytes.fromhex(v['engine'])]=[f'Versions/Base{b}/HeroesOfTheStorm_x64.exe']
    return targets


def seeds(source,extra):
    for e,c in SEEDS.items():
        buf=(source/'research'/e).read_bytes()
        decode(buf,e,c)
        yield e,buf
    for row in extra:
        c,e,buf=read_group([row],source)[0]
        yield e.hex(),buf


def contents(source,rows,extra,targets,client):
    yield from seeds(source,extra)
    for i,(c,e,buf) in enumerate(verified(rows,base=source),1):
        if c in targets:
            raw=decode(buf,e.hex(),c.hex())
            for path in targets.pop(c):put(client/path,raw)
        if i%25000==0:print('已校验并写入',i,'/',len(rows),flush=True)
        yield e.hex(),buf
    check(not targets,'缺少执行文件')


def assemble(source,target,meta,scan,rows,extra,files,targets):
    lab=target/'dual-casc'
    client=lab/'client'
    folder=client/'HeroesData/data'
    versions=sorted(meta['versions'],key=int)
    pack(folder,{},contents(source,rows,extra,targets,client))
    for p in folder.glob('*.idx'):
        check(p.stat().st_size<=2097152,'索引桶过大')
        with p.open('ab') as f:f.write(bytes(2097152-f.tell()))
    check(bundle((client/'Support64').iterdir())==SUPPORT,'原版支持文件不符')
    for b in versions:
        exe=client/f'Versions/Base{b}/HeroesOfTheStorm_x64.exe'
        check(md(exe.read_bytes())==meta['versions'][b]['engine'],'引擎摘要错误 '+b)
        signed(exe,scan[b]['version'])
    count=audit(folder,versions,reports=source/'runtime/reports')
    check(count==len(rows)+5,'联合索引条数不符')
    check(all(signature(source/name)==stamp for name,(_,stamp) in files.items()),'恢复时资源发生变化')
    stamps={p.name:[p.stat().st_size,p.stat().st_mtime_ns,
                    map_store.digest(p) if p.suffix=='.idx' else None] for p in folder.iterdir()}
    # 旧数据库内的磁盘签名和 valid 标志均不沿用。校验过的字节直接入卷，最后发布新基准。
    plan=(source/'runtime/reports/verification.bin').read_bytes()
    check(hashlib.sha256(plan).hexdigest()==meta['sha256'],'恢复期间引用表被修改')
    put(target/'reports/verification.bin',plan)
    save(target/'reports/verification-plan.json',meta)
    now=time.time_ns()
    state=dict(versions=versions,generation='restore-'+str(now),files=stamps)
    # 全表逐行验证通过后，以引用表摘要和新存储基准绑定这批对象的共同校验结果。
    save(target/'reports/native-verification.json',dict(plan=meta['sha256'],verified=len(rows),
         bootstrap=5,records=count,verified_ns=now,baseline=checksum(state),
         versions={b:meta['versions'][b]['planned'] for b in versions}))
    save(lab/'current.json',state)
    print('离线组装完成',len(versions),'版，联合索引',count)


def restore(source,target=None,*,layout=None):
    source=source.resolve(strict=True)
    if target:
        check(not target.is_symlink() and (not target.exists() or target.is_dir() and not any(target.iterdir())),
              '运行目录必须为空，禁止覆盖现有环境')
        check(not target.resolve().is_relative_to(source),'输出目录不能位于备份内')
    meta=load(source/'runtime/reports/verification-plan.json')
    check(checksum(meta)==PLAN,'非本批次 31 版资源计划')
    boot=source/'bootstrap'
    layout=layout or (boot/'builds',boot/'config',boot/'indices')
    versions=meta['versions']
    rows,extra,files=records(source,meta)
    targets=programs(source,versions)
    if target:
        parent=next(p for p in (target,*target.parents) if p.exists())
        check(shutil.disk_usage(parent).free>sum(r[4] for r in rows)+4*2**30,'剩余空间不足')
    scan=bootstrap(source,versions,*layout,target)
    maps(source,target)
    if target:
        assemble(source,target,meta,scan,rows,extra,files,targets)
    else:
        for _ in seeds(source,extra):pass
        hashes={}
        for row in rows:
            if row[0] in targets:
                c,e,buf=read_group([row],source)[0]
                for name in targets.pop(c):
                    if name.startswith('Support64/'):
                        hashes[Path(name)]=hashlib.sha256(decode(buf,e.hex(),c.hex())).digest()
        check(not targets,'缺少引擎或支持文件')
        check(hashlib.sha256(b''.join(p.name.encode()+hashes[p] for p in sorted(hashes))).hexdigest()==SUPPORT,
              '支持文件清单异常')
        print('预检通过，未组装分卷。全对象内容校验在正式恢复时执行。')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True,type=Path,help='解压后的资源备份根目录')
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--target',type=Path,help='新项目中尚不存在或为空的 runtime 目录')
    group.add_argument('--check',action='store_true',help='仅预检备份，不写分卷')
    args=parser.parse_args()
    restore(args.source,args.target)


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError,sqlite3.Error,subprocess.CalledProcessError) as exc:raise SystemExit('恢复失败：'+str(exc))
