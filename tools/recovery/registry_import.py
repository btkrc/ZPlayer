"""正式大厅在客户端互斥锁内导入已复核的本地增量。只为缺少的地图访问 Depot。"""
import json
import msvcrt
import shutil
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from registry import lab, chain, reports, native, read, check, download, fmt, home, ledger, config
from verification_plan import records
from recover import decode, root_entries, install
from scan import scan
from assemble import verified
from zplayer import map_store as maps
from zplayer.integrity import signature

lib = home/'library'
runtime = home/'runtime'
plan_file = reports/'verification-plan.json'


def _maps(folder, b, info):
    """仅取所选目录中版本和 Root 一致的录像，保留原有地图报告。"""
    rows = []
    variants = []
    for path in folder.rglob('*.StormReplay'):
        try:
            game = scan(path, False)
        except Exception:
            continue
        if str(game['build']) != b:
            continue
        check(game['version'] == info['version'] and game['root'] == info['spec']['root']
              and game['base'] == game['data'] == int(b), '录像版本或 Root 不符')
        variant = {k:game[k] for k in ('base','data','root','compatibility')}
        if variant not in variants:
            variants.append(variant)
        game = scan(path, True, offline=True)
        check(game.get('handles'), '无法解析录像地图依赖')
        keys = [h[16:] for h in game['handles'] if h.startswith('73326d61')]
        check(len(keys) == len(game['handles']), '地图依赖格式无效')
        rows.append(dict(sha256=maps.digest(path), build=b, keys=keys, handles=game['handles']))
    check(rows, '没有匹配的录像')
    keys = sorted({k for row in rows for k in row['keys']})

    def ensure(key):
        dst = maps.object_path(key, runtime/'maps/objects')
        if dst.exists():
            check(maps.digest(dst) == key, '运行地图校验失败 '+key)
            return
        source = maps.object_path(key)
        if not source.exists() and not maps.local(key):
            maps.fetch(key)
        check(maps.digest(source) == key, '地图原件校验失败 '+key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix('.importing')
        shutil.copyfile(source,tmp)
        check(maps.digest(tmp) == key, '地图复制校验失败 '+key)
        tmp.rename(dst)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(ensure,keys))
    manifest = dict(replays=rows,keys=keys)
    summary = maps.summary(manifest,set(keys),{},'已完成')
    report = read(runtime/'maps/integrity.json')
    check(b not in report['versions'], '地图版本已登记')
    report['versions'].update(summary['versions'])
    # 按物理对象去重，不能直接把各版本的地图数相加。
    report['verified'] = report['total'] = len(set(read(maps.STORE/'manifest.json')['keys']) |
        set(keys) | {k for file in (runtime/'maps').glob('added-*.json') for k in read(file)['keys']})
    for name in ('ready','replays'):
        report[name] += len(rows)
    report['updated'] = int(time.time())
    return manifest,report,dict(version=info['version'],count=len(rows),variants=variants)


def _sources(b, info, digest, evidence):
    """从官方配置重建引用集合，确认导入层没有多报、漏报或替换引擎。"""
    bc = info['buildConfig']
    check(any(line.split('|')[1:6] == [bc,info['cdnConfig'],'',b,info['version']]
              for line in (reports/'versions.txt').read_text().splitlines()), '发行清单不匹配')
    cfg = config(lab/bc,bc)
    spec = info['spec']
    check(cfg['root']==[spec['root']] and cfg['build-name']==['B'+b], '发行配置与版本不符')
    c,e = cfg['install']
    names = install(decode((lab/e).read_bytes(),e,c))
    check(names[f'Versions/Base{b}/HeroesOfTheStorm_x64.exe']==spec['engine'], '安装清单引擎不符')
    root = decode((lab/spec['encoding']).read_bytes(),spec['encoding'],spec['root'])
    refs = set(root_entries(root))
    refs.update((bytes.fromhex(spec['root']),bytes.fromhex(spec['engine'])))
    check(b''.join(sorted(refs))==(lab/digest/'refs.bin').read_bytes(), 'Root 引用不匹配')
    need = {k:(ek,n) for k,m,ek,n,*_ in fmt.iter_unpack((lab/digest/'added.bin').read_bytes())}
    source = lab/'library/objects.sqlite'
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as db:
        check(db.execute('pragma quick_check').fetchone()==('ok',), '增量数据库异常')
        rows = [row for row in db.execute('select ckey,ekey,pack,pos,size from objects order by pack,pos')
                if row[0] in need]
    check(len(rows)==len(need)==info['newObjects']==evidence['verifiedNew'] and
          all(need[k]==(e,n) for k,e,p,o,n in rows), '新增对象定位异常')
    # 原始库使用独立的稳定路径。复制后仍按 BLTE、EKey、CKey 验证实际读取的字节。
    locations = {}
    dest = lib/'packs'/digest
    check(dest.resolve()==dest,'资源目录被重定向')
    dest.mkdir(exist_ok=True)
    for _,_,p,_,_ in rows:
        if p in locations:
            continue
        src = home/p
        check(src.resolve()==src and src.is_relative_to(lab) and signature(src)==evidence['packages'][p],
              '增量文件发生变化')
        dst = dest/src.name
        check(dst.resolve()==dst,'资源包路径异常')
        if not dst.exists():
            tmp = dst.with_suffix('.part')
            shutil.copyfile(src,tmp)
            tmp.rename(dst)
        locations[p] = dst.relative_to(home).as_posix()
    check(len(set(locations.values()))==len(locations),'增量文件名冲突')
    rows = [(k,e,locations[p],o,n) for k,e,p,o,n in rows]
    stamps = {p:signature(home/p) for p in locations.values()}
    check(sum(1 for _ in verified(rows))==len(rows),'增量校验未完成')
    return rows,stamps

def _extend(db, meta, b, rows, stamps):
    """事务内只追加新对象和引用位，旧证据的时间、来源及校验状态必须保持。"""
    before = ledger.read_summary(db)
    bit = meta['versions'][b]['bit']
    now = time.time_ns()
    db.executemany('insert into objects values(?,?,?,?,?)',rows)
    db.executemany('insert into verification values(?,?,?,?,?,?,?,?,?)',
        ((c,bit,e,p,o,n,'valid',now,'import-'+b) for c,e,p,o,n in rows))
    db.executemany('insert into verification_packages values(?,?,?)',
                   ((p,s,bit) for p,s in stamps.items()))
    db.execute('create temp table required(ckey blob primary key, ekey blob, size integer) without rowid')
    db.executemany('insert into required values(?,?,?)',
                   ((k,e,n) for k,m,e,n,*_ in records(reports,meta) if m & bit))
    # 只有精确对应的历史校验结果才能继承，不能仅凭对象数或已登记就赋予引用位。
    updated = db.execute("""update verification as v set mask=mask|? where state='valid'
        and exists(select 1 from required r where r.ckey=v.ckey and r.ekey=v.ekey and r.size=v.size)""",(bit,))
    check(updated.rowcount==meta['versions'][b]['planned'],'引用与校验账本不一致')
    db.execute('update verification_packages set mask=mask|? where pack in (select distinct pack from verification where mask & ?)',(bit,bit))
    result = ledger.summarize(db,meta)
    check(result[b]['complete'] and all(result[k]==v for k,v in before.items()), '历史校验记录发生变化')
    db.execute('update verification_meta set summary=? where id=1',(json.dumps(result),))
    db.execute('create table if not exists verification_layers(build text primary key, digest text unique)')
    db.execute('insert into verification_layers values(?,?)',(b,meta['layers'][-1]))
    check(db.execute('pragma integrity_check').fetchall()==[('ok',)],'账本完整性检查失败')
    check(all(signature(home/p)==stamp for p,stamp in db.execute('select pack,stamp from verification_packages')),
          '登记期间资源包发生变化')
    return result


def _publish(db, files, backup):
    """文件逐个原子替换，计划最后发布。数据库提交失败则从快照恢复文件。"""
    changed = []
    for path in files:
        if path.exists():
            shutil.copyfile(path,backup/path.name)
    download.save(backup/'changes.json',[str(p.relative_to(home)) for p in files])
    try:
        for path,value in files.items():
            if value is None:
                # 已有文件已复制到本次历史快照，失败时与其他报告一起恢复。
                if not path.exists():continue
                path.unlink()
            elif isinstance(value,bytes):
                tmp=path.with_suffix('.new')
                with tmp.open('xb') as out:out.write(value)
                tmp.replace(path)
            else:download.save(path,value)
            changed.append(path)
        db.commit()
    except BaseException:
        db.rollback()
        for path in reversed(changed):
            old = backup/path.name
            if old.exists():
                tmp = path.with_suffix('.revert')
                shutil.copyfile(old,tmp)
                tmp.replace(path)
            else:
                path.rename(backup/('unused-'+path.name))
        raise


def import_local(b, folder, job):
    """从大厅导入链上的下一版，在 SQLite 和清单上保留可回滚的基线。"""
    with (lib/'task.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        job.update('核对共享库与版本计划',2)
        base = read(plan_file)
        state = native.state()
        native.validate(state)
        evidence = read(lab/f'{b}-download-integrity.json')
        check(evidence['build']==b and evidence['baseSHA256']==base['sha256'] and
              evidence['generation']==state['generation'] and not evidence['missing'] and not evidence['failed']
              and set(state['versions'])==set(base['versions']), '增量基线或下载报告不符')
        versions,layers,digest = chain()
        info = layers[-1][1]
        check(digest==evidence['head'] and info['build']==b and set(versions)==set(base['versions'])|{b}
              and info['spec']['root']==evidence['root'] and info['spec']['engine']==evidence['engine']
              and info['generation']==state['generation'],'登记链或增量标识不符')
        check(shutil.disk_usage(home).free>2*evidence['encodedBytes']+4*2**30,'增量空间不足')
        job.update('核对地图依赖',10)
        manifest,report,variant = _maps(folder,b,info)
        job.update('校验本地增量',22)
        rows,stamps = _sources(b,info,digest,evidence)
        job.update('核对联合索引',50)
        native.audit(native.data,state['versions'],reports=reports,shared_host=True)
        meta = dict(base,versions=versions,layers=[d for d,_ in layers])
        if not base.get('layers') and not base.get('inactive'):
            baseline = reports/'base.json'
            if not baseline.exists():
                shutil.copyfile(plan_file,baseline)
            check(baseline.read_bytes()==plan_file.read_bytes(),'原计划备份不符')
        segment = reports/digest
        check(segment.resolve()==segment,'增量目录被重定向')
        segment.mkdir(exist_ok=True)
        for name in ('meta.json','refs.bin','added.bin'):
            src = lab/digest/name
            if not (segment/name).exists():
                shutil.copyfile(src,segment/name)
            check(maps.digest(src)==maps.digest(segment/name),'引用层复制不符')
        from native_manifests import cache_manifests
        cache_manifests(lab,segment,info)
        backup = reports/'registry-history'/f'{b}-{time.time_ns()}'
        backup.mkdir(parents=True)
        print('登记快照',backup,flush=True)
        job.update('备份并登记引用',64)
        with closing(sqlite3.connect(lib/'objects.sqlite',timeout=20)) as db:
            db.execute('pragma cache_size=-650000')
            db.execute('pragma temp_store=memory')
            db.execute('pragma mmap_size=536870912')
            with closing(sqlite3.connect(backup/'objects.sqlite')) as copy:
                db.backup(copy)
            db.execute('begin immediate')
            check(not db.execute('select 1 from verification_dirty limit 1').fetchone(),'账本发生变化')
            result = _extend(db,meta,b,rows,stamps)
            scan_index = read(reports/'scan.json')
            scan_index['builds'][b] = variant
            summary = read(reports/'verification-summary.json')
            summary.update(versions=result,checkedThisRun=len(rows),
                           verifiedBySource=dict(db.execute("select source,count(*) from verification where state='valid' group by source")))
            job.update('发布版本清单',96)
            native.validate(state)
            check(read(plan_file)==base and native.state()==state,'登记期间共享基线已变化')
            _publish(db,{lib/f'{b}-integrity.json':result[b],reports/'verification-summary.json':summary,
                         reports/'scan.json':scan_index,runtime/f'maps/added-{b}.json':manifest,
                         runtime/'maps/integrity.json':report,plan_file:meta},backup)
            # 大厅的并行只读连接可能阻止 WAL 自动清空。忙时由组装入口再次核查。
            db.execute('pragma wal_checkpoint(truncate)')
        print('已登记',b,'复用',result[b]['planned']-len(rows),'新增',len(rows),flush=True)
