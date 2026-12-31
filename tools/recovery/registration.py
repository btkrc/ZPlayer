"""在共享客户端与资源库互斥锁内注销或重新登记历史版本。"""
from contextlib import closing
import json
import msvcrt
import sqlite3
import time

from assemble import verified
from registry_import import _publish, check, home, ledger, lib, native, read, reports, scan, signature
from native_uninstall import confirmation
from verification_plan import records
from zplayer.integrity import managed_pack


def _eligible(db, b, meta, old, summary):
    check(b in meta['versions'] and b not in old['versions'], '客户端状态已改变')
    spec = meta['versions'][b]
    report = summary[b]
    bit = spec['bit']
    reason = '请先卸载客户端并清理全部可回收资源'
    check(report['bit']==bit and report['root']==spec['root'] and report['missing']
          and not report['corrupt'] and not report['pending'], reason)
    # 单纯缺包不能证明用户执行过清理。研究缓存不是下载器管理的包，始终留在原位。
    missing = db.execute("""select count(*) from verification v where mask=? and state='missing'
        and source='cleanup' and pack is null and not exists
        (select 1 from objects o where o.ckey=v.ckey)""",(bit,)).fetchone()[0]
    check(missing==report['missing'] and not any(managed_pack(p) for p, in db.execute(
        "select distinct pack from verification where mask=? and state='valid'",(bit,))), reason)
    check(not db.execute("""select 1 from verification v left join objects o using(ckey)
        where v.mask & ? and (v.state not in ('missing','valid') or (v.state='missing' and
        (v.mask!=? or v.source is not 'cleanup' or v.pack is not null or o.ckey is not null)) or
        (v.state='valid' and (o.ckey is null or o.ekey is not v.ekey or o.pack is not v.pack
        or o.pos is not v.pos or o.size is not v.size))) limit 1""",(bit,bit)).fetchone(),reason)
    return confirmation(b,old,meta,['unregister',report,signature(reports/'verification-plan.json')])


def _required(db, meta, bit, restoring):
    # 从经过摘要验证的完整计划生成本次差集。不能只按账本计数清位，否则可能丢失别的版本的引用。
    db.execute('create temp table required(ckey blob primary key, mask integer, ekey blob, size integer) without rowid')
    db.executemany('insert into required values(?,?,?,?)',
        ((c,m & ~bit if restoring else m,e,n) for c,m,e,n,*_ in records(reports,meta) if m & bit))
    check(not db.execute("""select 1 from required r left join verification v using(ckey)
        where (r.mask=0 and v.ckey is not null) or (r.mask!=0 and
        (v.mask is not r.mask or v.ekey is not r.ekey or v.size is not r.size)) limit 1""").fetchone(),
        '版本引用计划不一致')


def _detach(db, b, meta, scan_index, files):
    spec = meta['versions'][b]
    bit = spec['bit']
    _required(db,meta,bit,False)
    count = db.execute('delete from verification where mask=?',(bit,)).rowcount
    count += db.execute('update verification set mask=mask & ? where mask & ?',(~bit,bit)).rowcount
    check(count==spec['planned']==db.execute('select count(*) from required').fetchone()[0],
          '版本引用计划不一致')
    db.execute('update verification_packages set mask=mask & ? where mask & ?',(~bit,bit))
    db.execute('delete from verification_packages where mask=0')
    # 基础目录与追加层是不可改写的恢复凭据，不能改写摘要或重排后续版本的编号。
    if not meta.get('layers') and not meta.get('inactive'):
        original=reports/'base.json'
        raw=(reports/'verification-plan.json').read_bytes()
        if original.exists():check(original.read_bytes()==raw,'原计划备份不符')
        else:files[original]=raw
    layer=None
    if meta.get('layers'):
        row=db.execute('select digest from verification_layers where build=?',(b,)).fetchone()
        if row:
            layer=row[0]
            db.execute('delete from verification_layers where build=?',(b,))
    db.execute('create table if not exists verification_archive(build text primary key,digest text,scan text)')
    entry=scan_index['builds'].pop(b)
    db.execute('insert into verification_archive values(?,?,?)',(b,layer,json.dumps(entry)))
    del meta['versions'][b]
    meta['inactive']=sorted([*meta.get('inactive',[]),b],key=int)
    if b!='77692':files[lib/f'{b}-integrity.json']=None


def _attach(db, b, meta, scan_index, replay):
    check(b in meta.get('inactive',[]) and b not in meta['versions'],'客户端状态已改变')
    layer,raw=db.execute('select digest,scan from verification_archive where build=?',(b,)).fetchone()
    entry=json.loads(raw)
    if layer:
        spec=read(reports/layer/'meta.json')['spec']
        db.execute('insert into verification_layers values(?,?)',(b,layer))
    else:
        spec=read(reports/'base.json')['versions'][b]
        original=ledger.targets()[b]
        check(all(spec[k]==v for k,v in original.items()),'版本引用计划不一致')
    header=scan(replay,False,offline=True)
    check(str(header['build'])==b and header['version']==entry['version'] and header['root']==spec['root']
          and any(v['root']==spec['root'] for v in entry['variants']),'录像版本或 Root 不符')
    scan_index['builds'][b]=entry
    db.execute('delete from verification_archive where build=?',(b,))
    meta['inactive'].remove(b)
    if not meta['inactive']:del meta['inactive']
    meta['versions'][b]=spec
    bit=spec['bit']
    _required(db,meta,bit,True)
    check(db.execute('select count(*) from required').fetchone()[0]==spec['planned'],'版本引用计划不一致')
    db.execute('update verification set mask=mask|? where ckey in (select ckey from required where mask!=0)',(bit,))
    db.execute("""update verification_packages set mask=mask|? where pack in
        (select distinct pack from verification where mask & ? and pack is not null)""",(bit,bit))
    # 刚恢复的独占引用从缺失状态开始。仅对仍在本地的受保护原件重新验证，绝不继承已注销的证据。
    db.execute("""insert into verification select ckey,?,ekey,NULL,NULL,size,'missing',0,'cleanup'
        from required where mask=0""",(bit,))
    rows=list(db.execute("""select o.ckey,o.ekey,o.pack,o.pos,o.size,r.ekey,r.size
        from required r join objects o using(ckey) where r.mask=0 order by o.pack,o.pos"""))
    if rows:
        check(all((e,n)==(ek,size) for _,e,_,_,n,ek,size in rows),'资源包索引不一致')
        stamps={p:signature(home/p) for _,_,p,*_ in rows}
        check(sum(1 for _ in verified([r[:5] for r in rows],base=home))==len(rows),'剩余资源校验失败')
        db.executemany("""update verification set pack=?,pos=?,state='valid',checked_ns=?,source='local'
            where ckey=?""",((p,pos,time.time_ns(),c) for c,_,p,pos,*_ in rows))
        db.executemany("""insert into verification_packages values(?,?,?) on conflict(pack)
            do update set mask=mask|excluded.mask""",((p,s,bit) for p,s in stamps.items()))


def change(build, confirmed=None, progress=None, *, replay=None):
    """注销预览返回与资源状态绑定的令牌。重新登记要求本地录像头与原登记一致。"""
    native.ensure_idle()
    old=native.state()
    check(build.isdigit() and build not in old['versions'] and not native.pending.exists(),'客户端状态已改变')
    native.validate(old)
    path=lib/'objects.sqlite'
    plan=reports/'verification-plan.json'
    check(path.resolve()==path and path.is_file() and reports.resolve()==reports,'请先复核共享资源库')
    with (lib/'task.lock').open('a+b') as lock, closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        db.execute('pragma mmap_size=536870912')
        db.execute('pragma cache_size=-131072')
        db.execute('pragma temp_store=memory')
        db.execute('begin immediate')
        original=plan.read_bytes()
        meta=json.loads(original)
        before=ledger.read_summary(db)
        check(before.keys()==meta['versions'].keys() and set(old['versions'])<=before.keys()
              and db.execute('select plan from verification_meta where id=1').fetchone()==(meta['sha256'],)
              and not db.execute('select 1 from verification_dirty limit 1').fetchone(),'请先复核共享资源库')
        if replay is None:
            token=_eligible(db,build,meta,old,before)
            if confirmed is None:return token
            check(token==confirmed,'客户端状态已改变')
        progress('核对版本引用',8)
        expected=ledger.checked_targets(meta)
        check(expected.keys()==before.keys() and all(all(meta['versions'][b][k]==x for k,x in v.items())
              for b,v in expected.items()),'版本引用计划不一致')
        stamps=dict(db.execute('select pack,stamp from verification_packages'))
        check(all(s and signature(home/p)==s for p,s in stamps.items()),'资源包路径或校验记录已改变')
        index=read(reports/'scan.json')
        files={}
        progress('更新版本引用',35)
        if replay is None:_detach(db,build,meta,index,files)
        else:_attach(db,build,meta,index,replay)
        progress('核对剩余版本',80)
        result=ledger.summarize(db,meta)
        for b,r in result.items():
            if b==build:continue
            check(r=={k:v for k,v in before[b].items() if k!='transferBytes'},'剩余资源校验失败')
            result[b]=before[b]
        db.execute('update verification_meta set summary=? where id=1',(json.dumps(result),))
        check(db.execute('pragma quick_check').fetchall()==[('ok',)],'账本完整性检查失败')
        if replay is not None and build!='77692':files[lib/f'{build}-integrity.json']=result[build]
        counts=dict(db.execute("select source,count(*) from verification where state='valid' group by source"))
        files[reports/'verification-summary.json']=dict(versions=result,checkedThisRun=0,verifiedBySource=counts)
        files[reports/'scan.json']=index
        if not meta.get('layers') and not meta.get('inactive'):
            # 恢复最后一项后也须保持基础计划的字节序，后续增量的父摘要以原文计算。
            raw=(reports/'base.json').read_bytes()
            check(json.loads(raw)==meta,'原计划备份不符')
            files[plan]=raw
        else:files[plan]=meta
        backup=reports/'registry-history'/f'{build}-{time.time_ns()}'
        check(backup.resolve()==backup and all(p.resolve()==p for p in files),'事务目录异常')
        backup.mkdir(parents=True)
        progress('发布版本清单',96)
        native.ensure_idle()
        native.validate(old)
        check(native.state()==old and plan.read_bytes()==original,'客户端状态已改变')
        stamps.update(db.execute('select pack,stamp from verification_packages'))
        check(all(s and signature(home/p)==s for p,s in stamps.items()),'资源包路径或校验记录已改变')
        _publish(db,files,backup)
        progress('注销完成' if replay is None else '重新登记完成',100)
