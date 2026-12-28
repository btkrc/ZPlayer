"""仅用已校验的本机对象库重建独立 CASC，禁止自动补取。"""
from storage import home,cache,pack,put,md,check,bc,cc,u
import json,sqlite3,shutil,itertools,time
from pathlib import Path

dest=home/'offline77692'
lib=home/'library'
data=dest/'HeroesData'
src=home/'client'

def build():
    report=json.loads((lib/'77692-integrity.json').read_text('utf8'))
    check(report['complete'] and report['verified']==report['planned']==974820 and not report['missing'],'完整性报告未通过')
    check(not dest.exists(),'目标目录已存在，请保留原目录')
    check(shutil.disk_usage(home).free>report['encodedBytes']+3_000_000_000,'可用空间不足')
    db=sqlite3.connect((lib/'objects.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
    check(not (lib/'objects.sqlite-wal').exists() or not (lib/'objects.sqlite-wal').stat().st_size,'请先关闭下载程序并完成数据库写入')
    db.execute('pragma temp_store=MEMORY')
    db.execute('pragma mmap_size=268435456')
    print('正在按本地资源包排序')
    rows=db.execute('select pack,pos,size,ekey from objects order by pack,pos')
    seed={}
    for line in (cache/'bc').read_text().splitlines():
        if line.split(' = ')[0] in ('encoding','install','download'):
            e=line.split()[-1]
            seed[e]=cache/e
    seed['3ccfe04945599417f3de95cb0750c8fb']=cache/'3ccfe04945599417f3de95cb0750c8fb.probe'
    def extra():
        count=total=0
        last=time.monotonic()
        for name,group in itertools.groupby(rows,lambda r:r[0]):
            p=(home/name).resolve()
            check(p.is_relative_to(home),'对象路径越界')
            with p.open('rb',buffering=1024*1024) as f:
                for _,pos,size,e in group:
                    if pos!=f.tell():
                        f.seek(pos)
                    buf=f.read(size)
                    check(len(buf)==size and buf[:4]==b'BLTE' and md(buf[:u(buf[4:8])] if u(buf[4:8]) else buf)==e.hex(),'对象错误 '+e.hex())
                    count+=1
                    total+=size
                    if e.hex() not in seed:
                        yield e.hex(),buf
            if time.monotonic()-last>30:
                print(count,total,flush=True)
                last=time.monotonic()
        print('已写入',count,total,flush=True)
        check(count>=report['verified'] and total>=report['encodedBytes'],'对象数量不足')
    for name in ['Support64','Versions','HeroesData/config','HeroesData/indices']:
        shutil.copytree(src/name,dest/name)
    for k in (bc,cc):
        check(md((data/'config'/k[:2]/k[2:4]/k).read_bytes())==k,'配置不符')
    pack(data/'data',seed,extra())
    db.close()
    # 77692 会丢弃尾部预留空间不足的索引桶。
    for index in (data/'data').glob('*.idx'):
        with index.open('ab') as f:
            f.write(bytes(max(0,2097152-index.stat().st_size)))
    put(dest/'.build.info',(src/'.build.info').read_bytes())
    print('独立目录已生成',dest)

if __name__=='__main__':
    build()
