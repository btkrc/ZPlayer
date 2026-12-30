"""在客户端互斥锁内按完整登记计划清理下载包，不改动运行时 CASC。"""
from contextlib import closing, ExitStack
import _winapi
import hashlib
import json
import msvcrt
import os
import shutil
import sqlite3
import stat
import time

from registry_import import _publish, native, ledger, home, reports, lib, check, signature
from native_uninstall import confirmation, verify_compacted
from zplayer.integrity import managed_pack


def _source(name, stamp):
    path = home/name
    check(managed_pack(name) and path.resolve()==path and path.is_file()
          and path.stat().st_nlink==1 and stamp and signature(path)==stamp, '资源包路径或校验记录已改变')
    return path


def _reserve_removal(handles, stamps):
    # 在提交索引前检查 Windows 删除权限及共享冲突。只申请权限，不设置关闭时删除，
    # 因而回滚或进程退出时原包仍在。提交后仍持有句柄，防止其他程序抢先写入。
    delete_access = 0x10000
    share_read_delete = 0x1 | 0x4
    for name,stamp in stamps.items():
        path = _source(name,stamp)
        check(not path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY, '资源包只读或正在使用')
        try:
            handle = _winapi.CreateFile(str(path),delete_access,share_read_delete,0,_winapi.OPEN_EXISTING,0,0)
        except OSError as exc:
            raise ValueError('资源包只读或正在使用') from exc
        handles.callback(_winapi.CloseHandle,handle)


def _estimate(db, build, old, meta):
    # 卸载按已安装集合算差集，原始库则必须保护所有登记版本，包括没有录像的版本。
    versions = meta['versions']
    expected = ledger.checked_targets(meta)
    check(build in versions and versions.keys()==expected.keys()
          and all(all(versions[b][k]==x for k,x in v.items()) for b,v in expected.items())
          and set(old['versions'])<=versions.keys(), '版本引用计划不一致')
    check(db.execute('select plan from verification_meta where id=1').fetchone()==(meta['sha256'],)
          and not db.execute('select 1 from verification_dirty limit 1').fetchone(), '请先复核共享资源库')
    bit = versions[build]['bit']
    exclusive = {k:(e,n) for k,m,e,n,*_ in ledger.records(reports,meta) if m==bit}
    drops = set()
    packs = {}
    size = 0
    for k,e,p,n in db.execute("select ckey,ekey,pack,size from verification where mask=? and state='valid'",(bit,)):
        if not managed_pack(p):
            continue
        check(exclusive.get(k)==(e,n), '版本引用计划不一致')
        drops.add(k)
        packs.setdefault(p,[])
        size += n
    check(drops, '没有可安全清理的独占资源')

    # 包名是有序 CKey 的摘要。必须核对整个物理包，包括未被任何版本引用的旧对象，
    # 不可只看 verification 中的行，否则压实时可能丢失未登记的内容。
    for k,e,p,o,n in db.execute('select ckey,ekey,pack,pos,size from objects'):
        if p in packs:
            packs[p].append((o,n,k,e))
    stamps = {}
    found = set()
    digest = hashlib.sha256()
    for p,rows in sorted(packs.items()):
        stamp = db.execute('select stamp from verification_packages where pack=?',(p,)).fetchone()
        path = _source(p, stamp and stamp[0])
        stamps[p] = stamp[0]
        verified = {k:(o,n,e,state,mask) for k,o,n,e,state,mask in db.execute(
            'select ckey,pos,size,ekey,state,mask from verification where pack=?',(p,))}
        pos = 0
        keys = hashlib.md5()
        rows.sort()
        for o,n,k,e in rows:
            check(o==pos and n>0, '资源包索引不一致')
            pos += n
            keys.update(k)
            proof = verified.pop(k,None)
            if proof:
                check(proof[:4]==(o,n,e,'valid') and (proof[4]==bit)==(k in drops), '资源包索引不一致')
            if k in drops:
                check(proof and exclusive[k]==(e,n), '资源包索引不一致')
                found.add(k)
            digest.update(k+e+n.to_bytes(8,'big')+bytes([k in drops]))
        check(not verified and pos==path.stat().st_size and rows and
              (path.name==keys.hexdigest()+'.pack' or (len(rows)==1 and path.name==rows[0][3].hex())),
              '资源包索引不一致')
    check(found==drops, '资源包索引不一致')
    token = confirmation(build,old,meta,['purge',size,stamps,digest.hexdigest()])
    return (token,size,len(drops)),drops,packs,stamps


def _compact(db, drops, packs, stamps, created, progress):
    # 写时复制，提交之前原包始终可读。仅对保留内容逐字节核对后才继承原校验证据。
    needed = sum(n for rows in packs.values() for _,n,k,_ in rows if k not in drops)
    check(shutil.disk_usage(lib).free>needed+256*2**20, '临时磁盘空间不足')
    for i,(name,rows) in enumerate(packs.items()):
        if i%10==0:
            progress('保留共享资源',10+int(60*i/len(packs)))
        src = _source(name,stamps[name])
        keep = [row for row in rows if row[2] not in drops]
        if not keep:
            continue
        dest = lib/'packs'/(hashlib.md5(b''.join(row[2] for row in keep)).hexdigest()+'.pack')
        rel = dest.relative_to(home).as_posix()
        check(dest.resolve()==dest and not dest.exists(), '资源包目标路径冲突')
        offsets = []
        digest = hashlib.sha256()
        with src.open('rb') as inp, dest.open('xb') as out:
            created.append(dest)
            for o,n,k,e in keep:
                inp.seek(o)
                data = inp.read(n)
                check(len(data)==n, '资源包索引不一致')
                ledger.verify_one(data,('',0,n,k,e),0)
                offsets.append((rel,out.tell(),k))
                digest.update(data)
                out.write(data)
            out.flush()
            os.fsync(out.fileno())
        verify_compacted(dest,digest)
        db.executemany('update objects set pack=?,pos=? where ckey=?',offsets)
    db.executemany('delete from objects where ckey=?',((k,) for k in drops))
    # 复用常规的索引触发器和失效逻辑。只恢复本事务逐字节核对过的包，保留原来源和时间。
    ledger.invalidate(db)
    for dest in created:
        db.execute("update verification set state='valid' where pack=? and state='pending'",
                   (dest.relative_to(home).as_posix(),))
    updated = db.executemany("""update verification set pos=NULL,checked_ns=0,source='cleanup'
        where ckey=? and state='missing' and pack is null""",((k,) for k in drops))
    check(updated.rowcount==len(drops) and all(not db.execute(
        'select 1 from verification_packages where pack=?',(p,)).fetchone() for p in packs), '资源包索引不一致')


def _reports(db, meta, build, count):
    before = ledger.read_summary(db)
    result = ledger.summarize(db,meta)
    for b,r in result.items():
        lost = count if b==build else 0
        check(r['verified']==before[b]['verified']-lost and r['missing']==before[b]['missing']+lost
              and r['corrupt']==before[b]['corrupt'] and r['pending']==before[b]['pending'], '剩余资源校验失败')
    db.execute('update verification_meta set summary=? where id=1',(json.dumps(result),))
    check(db.execute('pragma quick_check').fetchall()==[('ok',)], '账本完整性检查失败')
    counts = dict(db.execute("select source,count(*) from verification where state='valid' group by source"))
    # 77692 的原始报告是历史验收证据。其当前状态始终从账本和总报告读取。
    files = {lib/f'{b}-integrity.json':r for b,r in result.items() if b!='77692' and r!=before[b]}
    files[reports/'verification-summary.json'] = dict(versions=result,checkedThisRun=0,verifiedBySource=counts)
    return files


def cleanup(build, confirmed=None, progress=None):
    """预览返回确认令牌、回收字节数和对象数。执行时重新计算并在提交后释放旧包。"""
    native.ensure_idle()
    old = native.state()
    check(build.isdigit() and build not in old['versions'] and not native.pending.exists(), '客户端状态已改变')
    native.validate(old)
    path = lib/'objects.sqlite'
    check(path.resolve()==path and path.is_file() and reports.resolve()==reports, '请先复核共享资源库')
    with (lib/'task.lock').open('a+b') as lock, closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db, ExitStack() as handles:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        db.execute('pragma mmap_size=536870912')
        db.execute('pragma cache_size=-131072')
        db.execute('begin immediate')
        meta = ledger.read(reports/'verification-plan.json')
        estimate,drops,packs,stamps = _estimate(db,build,old,meta)
        if confirmed is None:
            return estimate
        check(confirmed==estimate[0], '客户端状态已改变')
        backup = reports/'cleanup-history'/f'{build}-{time.time_ns()}'
        check(backup.resolve()==backup, '事务目录异常')
        backup.mkdir(parents=True)
        created = []
        try:
            _compact(db,drops,packs,stamps,created,progress)
            progress('核对剩余版本',80)
            files = _reports(db,meta,build,len(drops))
            native.ensure_idle()
            native.validate(old)
            check(native.state()==old and ledger.read(reports/'verification-plan.json')==meta, '客户端状态已改变')
            _reserve_removal(handles,stamps)
            check(all(signature(home/p)==stamp for p,stamp in db.execute(
                'select pack,stamp from verification_packages')), '资源包路径或校验记录已改变')
            native.write(backup/'packages.json',dict(originals=stamps,estimate=estimate))
            _publish(db,files,backup)
        except BaseException:
            db.rollback()
            for dest in created:
                if dest.resolve()==dest:
                    dest.unlink(missing_ok=True)
            raise
        for name,stamp in stamps.items():
            _source(name,stamp).unlink()
        progress('清理完成',100)
