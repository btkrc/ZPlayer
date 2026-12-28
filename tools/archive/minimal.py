import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
"""针对本机 77692 引擎与 89566 宿主的最小启动和按需补包。"""
import argparse
import bisect
import collections
import json
import re
import shutil
import sys
from pathlib import Path

import download as dl
from recover import home, cache, check, u, bc, cc, md, decode, encoding, install
from archives import locations

label = '77692-minimal'
log = dl.lib / (label + '-requests.log')
engine = 'bbed81d17d8844cc954ef19fd58b20a3'
target = '3754b19843ce5a2862f0a8dddfc30e5f'
hostroot = '3ccfe04945599417f3de95cb0750c8fb'


def local_config(name, key):
    b = (cache/name).read_bytes()
    check(md(b) == key, '本地配置校验失败 '+name)
    return {k:v.split() for line in b.decode().splitlines() if ' = ' in line
            for k,v in [line.split(' = ',1)]}


def startup_keys(data):
    check(data[:5] == b'DL\x01\x10\0', '需要无校验字段的 DL v1 清单')
    n = u(data[5:9])
    pos = 11+22*n
    tags = {}
    for _ in range(u(data[9:11])):
        j = data.index(0,pos)
        tags[data[pos:j].decode()] = data[j+3:j+3+(n+7)//8]
        pos = j+3+(n+7)//8
    check(pos == len(data), '下载清单长度不符')
    for i in range(n):
        j = 11+22*i
        mask = 128 >> (i%8)
        if data[j+21] != 0 or tags['code'][i//8] & mask:
            continue
        if all(tags[t][i//8] & mask for t in ('Windows','zhCN','CN')):
            yield data[j:j+16],u(data[j+16:j+21])


def observations():
    # 只接受本机采集的结构化区间及明确标记为缺失的 NGDP 键。
    spans = set()
    keys = set()
    for path in [home/'runtime/reports/requests.log',log]:
        if not path.exists():
            continue
        for line in path.read_text(encoding='utf8',errors='replace').splitlines():
            m = re.fullmatch(r'data ([0-9a-f]{32}) bytes=(\d+)-(\d+)',line)
            if m:
                spans.add((m[1],int(m[2]),int(m[3])+1))
            else:
                m = re.fullmatch(r'data ([0-9a-f]{32}) *',line)
                if m:
                    keys.add(bytes.fromhex(m[1]))
    logs = Path.home()/'Documents/Heroes of the Storm/GameLogs'
    for p in logs.rglob('*B77692*NGDP*.txt'):
        for line in p.read_text(encoding='utf8',errors='ignore').splitlines():
            m = re.search(r'download failed .*?for e-key ([a-f0-9]{32})\b',line,re.I)
            if m:
                keys.add(bytes.fromhex(m[1]))
    return spans,keys


def catalog():
    cfg = local_config('bc',bc)
    def manifest(key):
        c,e = cfg[key]
        return decode((cache/e).read_bytes(),e,c)
    selected = dict(startup_keys(manifest('download')))
    en = encoding(manifest('encoding'))
    inv = {v[i:i+16]:c for c,v in en.items() for i in range(0,len(v),16)}
    check(inv[bytes.fromhex(target)].hex()=='894aadafa4b36e176cd13fe490eb5b1e','目标 Root 不匹配')
    check(inv[bytes.fromhex(hostroot)].hex()==cfg['root'][0],'宿主 Root 不匹配')
    check(inv[bytes.fromhex(engine)].hex()=='a7cf0ca8acae4514665adaf86fd0667f','引擎内容键不匹配')
    del en
    loc = locations(local_config('cc',cc))
    check(all(loc[e][2]==size for e,size in selected.items()),'清单与 CDN 索引不一致')
    return selected,inv,loc


def resolve(spans,keys,loc):
    wanted = {k for k,a,b in spans}
    blocks = collections.defaultdict(list)
    for e,(k,o,l) in loc.items():
        if k in wanted:
            blocks[k].append((o,o+l,e))
    for rows in blocks.values():
        rows.sort()
    found = keys.copy()
    unresolved = []
    for k,a,b in sorted(spans):
        block = blocks[k]
        i = max(0,bisect.bisect_right(block,(a,1<<63))-1)
        if not block or a>=b or a>=block[-1][1]:
            unresolved.append([k,a,b])
            continue
        end = min(b,block[-1][1])
        cursor = a
        while i<len(block) and block[i][0]<end:
            start,stop,e = block[i]
            if start>cursor:
                break
            if stop>cursor:
                found.add(e)
                cursor = stop
            i+=1
        if cursor<end:
            unresolved.append([k,a,b])
    return found,unresolved


def rows_for(selected,inv,loc,keys):
    out = []
    unknown = []
    for e in keys:
        if e not in inv or e not in loc:
            unknown.append(e.hex())
            continue
        k,o,l = loc[e]
        out.append((k,o,l,inv[e],e))
    return sorted(out),sorted(unknown)


def prepare(db,rows):
    valid = dl.audit(db,rows)
    absent = [r for r in rows if r[3] not in valid]
    # 旧缓存导入时已逐对象核验，另将已验证的宿主根与捕获区间纳入共享库。
    dl.import_cache(db,absent)
    lookup = {(k,o,l):r for r in absent for k,o,l,c,e in [r]}
    for p in (cache/'ranges').glob('*'):
        m = re.fullmatch(r'([a-f0-9]{32})-(\d+)-(\d+)',p.name)
        if not m:
            continue
        row = lookup.get((m[1],int(m[2]),int(m[3])-int(m[2])+1))
        if row:
            try:
                dl.verify_one(p.read_bytes(),row,row[1]-8)
                dl.record(db,p,row[1]-8,[row])
            except Exception:
                continue
    for r in absent:
        if r[4].hex()==hostroot:
            p=cache/(hostroot+'.probe')
            dl.verify_one(p.read_bytes(),r,r[1])
            dl.record(db,p,r[1],[r])
    db.commit()
    matches={(c,e) for c,e in db.execute('SELECT ckey,ekey FROM objects')}
    return {r[3] for r in rows if (r[3],r[4]) in matches}


def run(args):
    print('正在核对宿主清单、启动标签和原生数据请求……')
    selected,inv,loc = catalog()
    spans,keys=observations()
    observed,unresolved=resolve(spans,keys,loc)
    extra=observed-selected.keys()
    wanted=set(observed)
    if not args.repair:
        wanted.update(selected)
        wanted.update(bytes.fromhex(k) for k in (engine,target,hostroot))
    rows,unknown=rows_for(selected,inv,loc,wanted)
    name=label+('-repair' if args.repair else '')
    print(f'启动候选 {len(selected):,} 项，日志命中 {len(observed):,} 项，清单外 {len(extra)} 项。正在复核共享库……')
    db=dl.connect()
    valid=prepare(db,rows)
    jobs=dl.split(rows,valid)
    jobs.sort(key=lambda g:not any(r[4] in observed for r in g[3]))
    cost=sum(dl.remaining(j) for j in jobs)
    summary=dict(mode=name,sourceBuild=89566,engineBuild=77692,priority=0,
                 tags=['Windows','CN','zhCN'],excludedTag='code',
                 startupObjects=len(selected),startupBytes=sum(selected.values()),
                 observedKeys=sorted(k.hex() for k in observed),
                 observedOutsideStartup=sorted(k.hex() for k in extra),
                 unresolvedRanges=unresolved,unknownKeys=unknown,
                 planned=len(rows),verified=len(valid),ranges=len(jobs),transferBytes=cost)
    dl.save(dl.lib/(name+'-plan.json'),summary)
    print(f'校验通过 {len(valid):,}/{len(rows):,}，预计还需传输 {cost:,} 字节，含合并间隙，不含重试。')
    if args.download and jobs:
        check(cost<=7_000_000_000,'本次计划超出最小模式范围，已停止')
        check(shutil.disk_usage(dl.lib).free>cost+2*dl.GB,'磁盘空间不足')
        if input('仅下载以上资源请输入 START，直接回车取消：').strip()!='START':
            return
        dl.transfer(db,jobs,args.workers,name)
        valid=dl.audit(db,rows)
    with (dl.lib/(name+'-missing.tsv')).open('w',encoding='utf8') as f:
        f.write('CKey\tEKey\tArchive\tOffset\tSize\n')
        for k,o,l,c,e in rows:
            if c not in valid:
                f.write(f'{c.hex()}\t{e.hex()}\t{k}\t{o}\t{l}\n')
    db.close()
    summary.update(verified=len(valid),missing=len(rows)-len(valid),
                   complete=len(valid)==len(rows) and not unknown and not unresolved)
    dl.save(dl.lib/(name+'-integrity.json'),summary)
    print('本次计划校验完成。' if summary['complete'] else '仍有缺失项，详见 library 目录中的报告。')
    if args.download and not summary['complete']:
        sys.exit(2)


if __name__=='__main__':
    import msvcrt
    parser=argparse.ArgumentParser()
    parser.add_argument('--repair',action='store_true',help='只处理原版引擎已请求的对象')
    parser.add_argument('--download',action='store_true',help='确认后下载')
    parser.add_argument('--workers',type=int,choices=range(1,17),default=8)
    args=parser.parse_args()
    with (dl.lib/'task.lock').open('a+b') as guard:
        guard.seek(0)
        try:
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            sys.exit('已有下载或核验任务运行。')
        try:
            run(args)
        except KeyboardInterrupt:
            sys.exit('已暂停，可重新运行续传。')
