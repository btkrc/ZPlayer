"""在现有对象库内维护按 CKey 共享的验证证据和各版快照。"""
import argparse,struct,collections,shutil,hashlib,json,msvcrt,re,sqlite3,sys,time,zlib
from pathlib import Path
from contextlib import closing
from verification_plan import reports,plan,fmt,read,targets,records
from download import lib,home,verify_one,save,check,md
sys.path.insert(0,str(home/'src'))
from zplayer.integrity import signature

def checked_targets(meta):
    """原版本仍按发行清单核对，追加段还须同时匹配账本固定的摘要及父链。"""
    expected=targets()
    inactive=set(meta.get('inactive',[]))
    if meta.get('layers') or inactive:
        with closing(sqlite3.connect((lib/'objects.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
            fixed=dict(db.execute('select build,digest from verification_layers')) if meta.get('layers') else {}
            if inactive:
                archive=dict(db.execute('select build,digest from verification_archive'))
                check(archive.keys()==inactive and not inactive.intersection(fixed),'注销记录与计划不符')
                fixed.update({b:d for b,d in archive.items() if d})
        check(set(fixed.values())==set(meta.get('layers',[])),'追加层与账本不符')
        for b,digest in fixed.items():
            check(b not in expected and len(digest)==64 and all(c in '0123456789abcdef' for c in digest),'追加标识无效')
            segment=read(reports/digest/'meta.json')
            check(segment['build']==b,'登记版本不符')
            expected[b]=segment['spec']
        for _ in records(reports,meta):pass
        check(inactive<=expected.keys(),'注销记录与计划不符')
        for b in inactive:del expected[b]
    return expected

def checked_base():
    """追加计划只能依附于已核对的只读基线，不修改历史账本或补写旧证据。"""
    meta=read(reports/'verification-plan.json')
    check(hashlib.sha256(plan.read_bytes()).hexdigest()==meta['sha256'],'基础计划摘要不符')
    expected=checked_targets(meta)
    check(expected.keys()==meta['versions'].keys() and all(
        all(meta['versions'][b][k]==x for k,x in v.items()) for b,v in expected.items()),'基础版本集合或编号不符')
    with closing(sqlite3.connect((lib/'objects.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('begin')
        check(db.execute('select plan from verification_meta where id=1').fetchone()==(meta['sha256'],),'账本摘要不符')
        check(not db.execute('select 1 from verification_dirty limit 1').fetchone(),'存在变化对象')
        check(not db.execute("select 1 from verification where state!='valid' limit 1").fetchone(),'存在未验证对象')
        for p,stamp in db.execute('select pack,stamp from verification_packages'):
            check(stamp and signature(home/p)==stamp,'基础资源包变化 '+p)
    return meta

def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS verification(
        ckey BLOB PRIMARY KEY, mask INTEGER NOT NULL, ekey BLOB, pack TEXT,
        pos INTEGER, size INTEGER, state TEXT, checked_ns INTEGER, source TEXT
    ) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS verification_packages(
        pack TEXT PRIMARY KEY, stamp TEXT, mask INTEGER NOT NULL
    ) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS verification_meta(
        id INTEGER PRIMARY KEY, plan TEXT, summary TEXT
    );
    CREATE TABLE IF NOT EXISTS verification_dirty(
        ckey BLOB PRIMARY KEY, mask INTEGER
    ) WITHOUT ROWID;
    """)
    for op,row in [('INSERT','NEW'),('DELETE','OLD'),('UPDATE','NEW'),('UPDATE','OLD')]:
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS verification_{op}_{row} AFTER {op} ON objects
            BEGIN
              INSERT OR REPLACE INTO verification_dirty SELECT ckey,mask FROM verification WHERE ckey={row}.ckey;
              UPDATE verification SET state='pending' WHERE ckey={row}.ckey;
            END""")

def history(meta):
    base=lib/'77692-integrity.json'
    union=lib/'union-integrity.json'
    times={}
    for i,path in [(1,base),(2,union)]:
        r=read(path)
        check(r['complete'] and not r['missing'] and r['verified']==r['planned']==meta['counts'][str(i)],'历史复核范围不匹配')
        if i==1:
            b=meta['versions']['77692']
            check(r['root']==b['root'] and r['rootObjects']==b['rootObjects'] and
                  r['encodedBytes']==meta['sizes']['1'] and not r['unknown'],'基础版本计划不符')
        else:
            check(not r['missingKeys'] and (lib/'union-30.bin').stat().st_mtime_ns<=path.stat().st_mtime_ns,'合并计划或时间不符')
        times[i]=path.stat().st_mtime_ns
    return times

def layout(db):
    # 包名是按实际偏移排序的内容键序列摘要，另检查无空洞和实际文件长度。
    packs={}
    for k,p,pos,n in db.execute('select ckey,pack,pos,size from objects order by pack,pos'):
        if p not in packs:
            path=(home/p).resolve()
            check(path.is_relative_to(home),'资源路径越界')
            packs[p]=[signature(path),hashlib.md5(),0,True]
        item=packs[p]
        item[1].update(k)
        item[3]&=pos==item[2]
        item[2]=pos+n
    for p,(stamp,h,length,ok) in packs.items():
        packs[p]=(stamp,ok and stamp and int(stamp.split(':')[-1])==length and p=='library/packs/'+h.hexdigest()+'.pack')
    return packs

def provenance(row,expected,info,times):
    e,p,pos,size=row
    ek,n,a,offset,source=expected
    stamp,ordered=info
    if not stamp:return 'missing',0,''
    if source and e==ek and size==n:
        _,_,born,modified,length=map(int,stamp.split(':'))
        if max(born,modified)<=times[source] and 0<=pos<=length-n:
            single=pos==0 and length==n and p in ('research/'+e.hex(),
                'research/rootus' if e.hex()=='3754b19843ce5a2862f0a8dddfc30e5f' else '',
                'research/038e8000b24b6d773086512cd679031d.range' if e.hex()=='2e4690cce7d35c0ffb6d3f9235d57097' else '')
            bulk=re.fullmatch(r'research/bulk/([a-f0-9]{32})-(\d+)-(\d+)(?:\.part|\.tmp)?',p)
            if ordered or single or (bulk and bulk[1]==a.hex() and int(bulk[2])+pos==offset):
                return 'valid',times[source],('77692' if source==1 else 'union-30')
    return 'pending',0,''

def bootstrap(db,meta):
    times=history(meta)
    packs=layout(db)
    contents=plan.read_bytes()
    check(hashlib.sha256(contents).hexdigest()==meta['sha256'],'版本引用表已变化')
    masks=collections.defaultdict(int)
    def records():
        objects=iter(db.execute('select * from objects order by ckey'))
        item=next(objects,None)
        for key,mask,e,n,a,offset,source in fmt.iter_unpack(contents):
            while item and item[0]<key:item=next(objects,None)
            if not item or item[0]!=key:
                yield key,mask,e,None,None,n,'missing',0,''
                continue
            row=item[1:]
            p=row[1]
            masks[p]|=mask
            yield key,mask,*row,*provenance(row,(e,n,a,offset,source),packs[p],times)
    db.executemany('insert into verification values(?,?,?,?,?,?,?,?,?)',records())
    db.executemany('insert into verification_packages values(?,?,?)',((p,packs[p][0],m) for p,m in masks.items()))
    db.execute('create index if not exists verification_pack on verification(pack)')
    db.execute('create index if not exists verification_pending on verification(state) where state!="valid"')

def invalidate(db):
    for p,stamp in db.execute('select pack,stamp from verification_packages').fetchall():
        now=signature(home/p)
        if now!=stamp:
            db.execute("update verification set state=? where pack=?",('pending' if now else 'missing',p))
            db.execute('update verification_packages set stamp=? where pack=?',(now,p))
    oldpacks=set()
    for k,mask,oldpack in db.execute('select d.ckey,d.mask,v.pack from verification_dirty d join verification v using(ckey)').fetchall():
        row=db.execute('select ekey,pack,pos,size from objects where ckey=?',(k,)).fetchone()
        if oldpack and (not row or row[1]!=oldpack):oldpacks.add(oldpack)
        if row:
            e,p,o,n=row
            path=(home/p).resolve()
            check(path.is_relative_to(home),'资源路径越界')
            stamp=signature(path)
            db.execute("""insert into verification_packages values(?,?,?) on conflict(pack)
                          do update set mask=mask|excluded.mask""",(p,stamp,mask))
            db.execute("update verification set ekey=?,pack=?,pos=?,size=?,state=? where ckey=?",
                       (*row,'pending' if stamp else 'missing',k))
        else:
            db.execute("update verification set state='missing',pack=NULL where ckey=?",(k,))
    for p in oldpacks:
        mask=0
        for m, in db.execute('select distinct mask from verification where pack=?',(p,)):mask|=m
        if mask:db.execute('update verification_packages set mask=? where pack=?',(mask,p))
        else:db.execute('delete from verification_packages where pack=?',(p,))
    db.execute('delete from verification_dirty')

def supplement(db,bits,limit):
    rows=db.execute("""select ckey,ekey,pack,pos,size from verification
      where state!='valid' and state='pending' and mask & ? order by pack,pos""",(bits,)).fetchall()
    check(len(rows)<=limit,'补验对象超出本次上限，请查看报告并按需后台运行')
    print('待补验',len(rows),flush=True)
    import itertools
    for p,group in itertools.groupby(rows,key=lambda r:r[2]):
        path=(home/p).resolve()
        check(path.is_relative_to(home),'资源路径越界')
        stamp=db.execute('select stamp from verification_packages where pack=?',(p,)).fetchone()[0]
        check(stamp and stamp==signature(path),'补验前资源包已变化')
        with path.open('rb') as f:
            for k,e,_,o,n in group:
                state='valid'
                try:
                    check(0<=o and 0<n<=path.stat().st_size-o,'对象越界')
                    f.seek(o)
                    verify_one(f.read(n),('',0,n,k,e),0)
                except (ValueError,zlib.error,IndexError,OverflowError,struct.error):
                    state='corrupt'
                db.execute("update verification set state=?,checked_ns=?,source='local' where ckey=?",
                           (state,time.time_ns(),k))
        check(signature(path)==stamp,'补验时资源包发生变化')
    return len(rows)
def summarize(db,meta):
    groups=db.execute("""select mask,state,source,count(*),sum(size)
                         from verification group by mask,state,source""").fetchall()
    result={}
    for b,v in meta['versions'].items():
        counts=collections.Counter()
        sources=collections.Counter()
        size=0
        for mask,state,source,n,length in groups:
            if mask&v['bit']:
                counts[state]+=n
                size+=length
                if state=='valid':sources[source]+=n
        check(sum(counts.values())==v['planned'],'版本清单不完整 '+b)
        engine=db.execute('select state,pack from verification where ckey=?',(bytes.fromhex(v['engine']),)).fetchone()
        ok=counts['valid']==v['planned']
        result[b]=dict(**v,build=b,verified=counts['valid'],missing=counts['missing'],pending=counts['pending'],
            corrupt=counts['corrupt'],complete=ok,encodedBytes=size,sources=dict(sources),engineState=engine[0],
            enginePack=engine[1],planSHA256=meta['sha256'])
        if b=='77692' and counts['missing'] and cleaned_baseline(db,v['bit']):
            result[b]['cleaned']=True
    return result

def cleaned_baseline(db,bit):
    """基准版只开放由资源清理产生的缺口，其他缺失仍按原保护规则处理。"""
    return not db.execute("""select 1 from verification where state!='valid' and state='missing'
        and mask & ? and (mask!=? or source is not 'cleanup' or pack is not null) limit 1""",(bit,bit)).fetchone()

def missing_jobs(db,bits,expected):
    from download import split
    missing={key for key, in db.execute("select ckey from verification where state!='valid' and state='missing' and mask & ?",(bits,))}
    if not missing:return []
    data=plan.read_bytes()
    check(hashlib.sha256(data).hexdigest()==expected,'本地计划校验失败')
    meta=read(reports/'verification-plan.json')
    rows=sorted((a.hex(),o,n,k,e) for k,mask,e,n,a,o,_ in records(reports,meta) if k in missing)
    check(len(rows)==len(missing),'缺失对象无法完整定位')
    return split(rows,set())

def publish(db,meta,results,checked):
    summary=reports/'verification-summary.json'
    if not checked and summary.exists():
        old=read(summary)
        if old.get('versions')==results:
            counts=old['verifiedBySource']
        else:counts=None
    else:counts=None
    if counts is None:
        counts=dict(db.execute("select source,count(*) from verification where state='valid' group by source"))
    out=dict(verifiedBySource=counts,checkedThisRun=checked,versions=results)
    for b,r in results.items():
        if b=='77692':continue
        path=lib/(b+'-integrity.json')
        if path.exists():
            if read(path)==r:continue
            old=path.read_bytes()
            archive=lib/'report-history'/(b+'-'+hashlib.sha256(old).hexdigest()+'.json')
            archive.parent.mkdir(exist_ok=True)
            if not archive.exists():archive.write_bytes(old)
        save(path,r)
    if summary.exists() and read(summary)==out:return
    if summary.exists():
        previous=summary.read_bytes()
        archive=lib/'report-history'/('summary-'+hashlib.sha256(previous).hexdigest()+'.json')
        archive.parent.mkdir(exist_ok=True)
        if not archive.exists():archive.write_bytes(previous)
    save(summary,out)
    print('有效记录',counts,'本轮补验',checked,'完整版本',sum(r['complete'] for r in results.values()),flush=True)

def read_summary(db):
    return json.loads(db.execute('select summary from verification_meta where id=1').fetchone()[0])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('build',nargs='?')
    parser.add_argument('--approved-bytes',type=int)
    parser.add_argument('--limit',type=int,default=1000)
    args=parser.parse_args()
    meta=read(reports/'verification-plan.json')
    versions=meta['versions']
    current=checked_targets(meta)
    check(current.keys()==versions.keys(),'历史版本集合不符')
    for b,v in current.items():
        check(all(versions[b][k]==val for k,val in v.items()),'本地 Root 或引擎清单改变，需重建引用表')
    bits=versions[args.build]['bit'] if args.build else -1
    with (lib/'task.lock').open('a+b') as lock,closing(sqlite3.connect(lib/'objects.sqlite',timeout=20)) as db:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        schema(db)
        db.execute('begin immediate')
        # 核对期间可能有另一个进程完成注销。取得写锁后再确认所用的计划。
        check(read(reports/'verification-plan.json')==meta,'版本引用计划不一致')
        old=db.execute('select plan from verification_meta where id=1').fetchone()
        if old:
            check(old[0]==meta['sha256'],'版本引用表已改变，不能自动沿用旧记录')
        else:
            check(not meta.get('inactive') and not meta.get('layers'),'账本摘要不符')
            print('正在关联历史复核证据',flush=True)
            bootstrap(db,meta)
        invalidate(db)
        n=db.execute("select count(*) from verification where state!='valid' and state='pending' and mask & ?",(bits,)).fetchone()[0]
        checked=0
        if n<=args.limit:checked=supplement(db,bits,args.limit)
        changed=db.total_changes
        from download import remaining,transfer
        jobs=missing_jobs(db,bits,meta['sha256'])
        cost=sum(remaining(job) for job in jobs)
        if args.approved_bytes is not None and jobs:
            check(args.build and 0<=cost<=args.approved_bytes,'下载范围或流量不符')
            if args.build=='77692':
                from zplayer.casc import native_state
                check(args.build not in native_state().get('versions',[args.build]) and cleaned_baseline(db,bits),
                      '已验收客户端不允许重新组装或下载')
            check(n<=args.limit and shutil.disk_usage(lib).free>cost+2_000_000_000,'待校验过多或空间不足')
            check(not db.execute("select 1 from verification where state!='valid' and state='corrupt' and mask & ? limit 1",(bits,)).fetchone(),'存在损坏对象')
            db.commit()
            transfer(db,jobs,8,args.build)
            db.execute('begin immediate')
            invalidate(db)
            checked+=supplement(db,bits,max(args.limit,sum(len(j[3]) for j in jobs)))
        if old and not changed and not jobs and not n:
            results=read_summary(db)
            if not any(r.get('transferBytes') for r in results.values()):
                db.rollback()
                publish(db,meta,results,0)
                print('无需补验，复用现有记录',flush=True)
                return
        results=summarize(db,meta)
        if args.build and results[args.build]['missing']:results[args.build]['transferBytes']=cost
        db.execute('insert or replace into verification_meta values(1,?,?)',(meta['sha256'],json.dumps(results)))
        db.commit()
        publish(db,meta,results,checked)
        if n>args.limit:raise SystemExit(f'有 {n} 个对象待补验，超过本次上限。已保留待校验状态。')

if __name__=='__main__':main()
