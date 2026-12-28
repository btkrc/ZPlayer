"""双版本原生 CASC 隔离实验。仅在新实验目录中写入。"""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import struct
import sys
import time

home = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(home/'tools/recovery'))
from assemble import verified
from storage import put, pack, check, md
from download import verify_one

lab = home/'runtime/dual-casc'
client = lab/'client'
data = client/'HeroesData/data'
sources = {'65006': home/'runtime/clients/65006', '77692': home/'offline77692'}
reports = home/'runtime/reports'


def save(name, obj):
    put(lab/name, json.dumps(obj, ensure_ascii=False, indent=2).encode())


def snapshot():
    return {p.name: [p.stat().st_size, p.stat().st_mtime_ns,
                     hashlib.sha256(p.read_bytes()).hexdigest() if p.suffix == '.idx' or p.name == 'shmem' else None]
            for p in data.iterdir() if p.is_file()}


def build():
    start = time.monotonic()
    check(lab.resolve() == lab and not lab.exists(), '拒绝覆盖实验目录')
    check(shutil.disk_usage(home).free > 65_000_000_000, '空间不足')
    lab.mkdir()
    meta = json.loads((reports/'verification-plan.json').read_bytes())
    raw = (reports/'verification.bin').read_bytes()
    check(hashlib.sha256(raw).hexdigest() == meta['sha256'], '计划摘要不符')
    mask = sum(meta['versions'][b]['bit'] for b in sources)
    required = {c: (e,n) for c,m,e,n,*_ in struct.iter_unpack('>16sQ16sI16sQB', raw) if m & mask}
    check(len(required) == 1148494, '双版对象数不符')
    del raw
    seeds = {}
    for b, src in sources.items():
        info = (src/'.build.info').read_bytes()
        key = info.decode().splitlines()[1].split('|')[2]
        rel = Path('HeroesData/config')/key[:2]/key[2:4]/key
        cfg = (src/rel).read_bytes()
        version = meta['versions'][b]
        check(md(cfg) == key and ('root = '+version['root']) in cfg.decode().splitlines(), '配置错误')
        put(lab/(b+'.info'), info)
        put(client/rel, cfg)
        engine = Path(f'Versions/Base{b}/HeroesOfTheStorm_x64.exe')
        exe = (src/engine).read_bytes()
        expected = ('e2e2ab4f935ade70961fc32e2424d630c7a9638661827688f80e50ca57390d87'
                    if b=='77692' else (src/'engine.sha256').read_text().strip())
        check(md(exe) == version['engine'] and hashlib.sha256(exe).hexdigest() == expected, '引擎不符')
        put(client/engine, exe)
        for line in cfg.decode().splitlines():
            if line.startswith(('encoding =','install =')):
                c,e = line.split()[-2:]
                seeds[e] = c
    check(len(seeds) == 2, '引导配置不一致')
    seeds.update({'3ccfe04945599417f3de95cb0750c8fb':'6991cecf95c1917af07b52c9a063d64c',
                  'e91681210224b3399078d9b10ae0294d':'1d795b83a025142e1074c4e1e90787ea',
                  'c0506d173d5de838ecdfd92021d800e5':'132161a5d7d67f7c1b2bc6b026ef0041'})
    src = sources['77692']
    for name in ['Support64','HeroesData/config','HeroesData/indices']:
        for f in (src/name).rglob('*'):
            if f.is_file():
                put(client/f.relative_to(src), f.read_bytes())
    check(hashlib.sha256((client/'Support64/HeroesSwitcher_x64.exe').read_bytes()).hexdigest() ==
          '607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673', '切换器错误')
    put(client/'.build.info', (lab/'77692.info').read_bytes())
    # 从基准索引定位五个引导及兼容对象，不沿用原归档的偏移。
    bootstrap = {}
    keys = {bytes.fromhex(e)[:9]:e for e in seeds}
    for f in (src/'HeroesData/data').glob('*.idx'):
        buf = f.read_bytes()
        for prefix,addr,size in struct.iter_unpack('>9s5s4s',buf[40:40+int.from_bytes(buf[32:36],'little')]):
            if prefix not in keys:
                continue
            e = keys[prefix]
            off = int.from_bytes(addr,'big')
            with (f.parent/f'data.{off>>30:03}').open('rb') as h:
                h.seek((off % (1<<30))+30)
                blob = h.read(int.from_bytes(size,'little')-30)
            verify_one(blob,('',0,len(blob),bytes.fromhex(seeds[e]),bytes.fromhex(e)),0)
            bootstrap[e] = blob
    check(len(bootstrap) == 5, '缺少引导对象')
    check(len(set(keys) | {e[:9] for e,n in required.values()}) == len(required)+5,'索引前缀冲突')
    wal = home/'library/objects.sqlite-wal'
    check(not wal.exists() or not wal.stat().st_size, '共享库有未合并事务')
    db = sqlite3.connect((home/'library/objects.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
    rows = [r for r in db.execute('select ckey,ekey,pack,pos,size from objects') if r[0] in required]
    db.close()
    check(len(rows)==len(required) and all(required.pop(c)==(e,n) for c,e,_,_,n in rows),'共享库与计划不符')
    rows.sort(key=lambda r:(r[2],r[3]))
    total = sum(row[-1] for row in rows)
    print('开始并集组装',len(rows),total,flush=True)
    def objects():
        last = done = 0
        for i,(_,e,buf) in enumerate(verified(rows),1):
            yield e.hex(),buf
            done += len(buf)
            if time.monotonic()-last >= 15:
                last = time.monotonic()
                print(i,done,round(100*done/total,2),round(last-start),flush=True)
        check(done==total,'写入总量不符')
    pack(data, {e:bootstrap[e] for e in seeds}, objects())
    count = 0
    for f in data.glob('*.idx'):
        with f.open('ab') as h:
            h.write(bytes(2097152-h.tell()))
        count += int.from_bytes(f.read_bytes()[32:36],'little')//18
    files = list(data.glob('data.???'))
    size = sum(f.stat().st_size for f in files)
    check(len(list(data.glob('*.idx')))==16 and count==len(rows)+5 and
          size==total+sum(map(len,bootstrap.values()))+30*count,'归档统计错误')
    save('baseline.json',snapshot())
    result = dict(versions=list(sources),records=count,archives=len(files),bytes=size,seconds=round(time.monotonic()-start))
    save('assembled.json',result)
    print(result,flush=True)


if __name__ == '__main__' and sys.argv[1:] == ['build']:
    build()
