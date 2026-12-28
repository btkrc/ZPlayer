"""仅将三十个版本的增量对象加入共享库，不生成客户端或修改已验收目录。"""
import argparse,msvcrt,shutil,struct,sys
from contextlib import redirect_stdout
import download as dl
import union_plan
from recover import home,cache,check
lib=dl.lib
target=lib/'union-30.bin'
fmt=struct.Struct('>16sQI16s16s')

def plan():
    if not target.exists():
        rows=union_plan.main()
        tmp=target.with_suffix('.new')
        with tmp.open('wb') as f:
            for a,o,n,c,e in rows:f.write(fmt.pack(bytes.fromhex(a),o,n,c,e))
        tmp.replace(target)
    rows=[(a.hex(),o,n,c,e) for a,o,n,c,e in fmt.iter_unpack(target.read_bytes())]
    check(len(rows)==345932 and sum(r[2] for r in rows)==23559973812,'增量计划与批准范围不一致')
    return rows

def run(args):
    print('正在核对三十个历史版本的共享增量计划…',flush=True)
    rows=plan()
    db=dl.connect()
    # 只登记已由索引调查下载的 Root 对象，不重写旧版内容。
    stored={r[0] for r in db.execute('select ckey from objects')}
    existing={p.name for p in cache.iterdir() if len(p.name)==32}
    for a,o,n,c,e in rows:
        if e.hex() not in existing:continue
        p=cache/e.hex()
        if c not in stored and p.is_file() and p.stat().st_size==n:
            dl.verify_one(p.read_bytes(),(a,0,n,c,e),0)
            dl.record(db,p,o,[(a,o,n,c,e)])
    db.commit()
    valid=dl.audit(db,rows)
    jobs=dl.split(rows,valid)
    cost=sum(dl.remaining(j) for j in jobs)
    print('已复核',len(valid),'待传',cost,'字节，区间',len(jobs),flush=True)
    check(cost<=23638727887,'传输计划超出授权')
    check(shutil.disk_usage(lib).free>cost+2_000_000_000,'磁盘空间不足')
    if jobs and not args.download:
        print('仅预检，需要下载时加 --download')
        return
    if jobs:
        dl.transfer(db,jobs,args.workers,'union')
        print('正在复核增量包…',flush=True)
        valid=dl.audit(db,rows)
    missing=[r[3].hex() for r in rows if r[3] not in valid]
    report=dict(planned=len(rows),verified=len(valid),missing=len(missing),missingKeys=missing,complete=not missing,received=dl.received)
    dl.save(lib/'union-integrity.json',report)
    print('增量校验通过',len(valid),'缺失',len(missing),flush=True)
    db.close()
    if missing:raise SystemExit(2)
    from survey import survey
    survey()

class ConsoleLog:
    """手动续传时同步输出到终端和版本页读取的本地日志。"""
    def __init__(self,console,log):
        self.console=console
        self.log=log

    def write(self,value):
        self.log.write(value)
        return self.console.write(value)

    def flush(self):
        self.log.flush()
        self.console.flush()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--download',action='store_true')
    parser.add_argument('--workers',type=int,default=8,choices=range(1,17))
    lib.mkdir(exist_ok=True)
    with (lib/'task.lock').open('a+b') as guard:
        guard.seek(0)
        try:msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SystemExit('已有任务正在使用共享库')
        args=parser.parse_args()
        if args.download and sys.stdout.isatty():
            dest=home/'runtime/union-download.log'
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open('a',encoding='utf8') as log, redirect_stdout(ConsoleLog(sys.stdout,log)):
                print()
                run(args)
        else:
            run(args)
