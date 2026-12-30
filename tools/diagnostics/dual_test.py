"""双版实验的只读核查、活动配置切换和受控启动。"""
import argparse
import os
from contextlib import nullcontext
import sys
import time
import json
import hashlib
import struct
from dual_casc import home, lab, data, client, sources, reports, check, put, snapshot, save, md

sys.path.insert(0,str(home/'src'))
from zplayer.playback import ensure_idle,reservation,start_switcher
from zplayer.casc import maps
from scan import scan

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def inspect(build):
    src = sources[build]
    info = (lab/(build+'.info')).read_bytes()
    check(info==(src/'.build.info').read_bytes(), '配置模板与基准不符')
    fields = info.decode().splitlines()[1].split('|')
    key = fields[2]
    check(fields[7]=='127.0.0.1' and fields[1]=='1' and fields[11].endswith('.'+build),'活动配置无效')
    config = (client/'HeroesData/config'/key[:2]/key[2:4]/key).read_bytes()
    check(md(config)==key,'配置摘要错误')
    exe = f'Versions/Base{build}/HeroesOfTheStorm_x64.exe'
    expected = {'65006':'90bd3b86b5d4d2b93a22555397a9dceef8938c12ce5381beeb3af7fa50680e15',
                '77692':'e2e2ab4f935ade70961fc32e2424d630c7a9638661827688f80e50ca57390d87'}
    check(digest(client/exe)==expected[build], '实验引擎摘要异常')
    check(digest(client/'Support64/HeroesSwitcher_x64.exe')=='607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673','切换器异常')
    folder = home/'runtime/replay-copies' if build=='65006' else src/'replays'
    for p in folder.glob('*.StormReplay'):
        r = scan(p,True)
        if str(r['build'])==build and r.get('title')=='天空殿':
            check(r['base']==r['data']==int(build) and ('root = '+r['root']) in config.decode().splitlines(),'录像版本不匹配')
            check(not maps(r),'地图依赖不完整')
            check(digest(p)==p.stem,'录像副本发生变化')
            print(build,r['title'],len(r['handles']),r['root'])
            return p
    raise ValueError('缺少天空殿录像副本')

def audit(folder=data, builds=sources, *, reports=reports, shared_host=False):
    meta = json.loads((reports/'verification-plan.json').read_bytes())
    from verification_plan import records
    mask = sum(meta['versions'][b]['bit'] for b in builds)
    expected = {e[:9]:n+30 for c,m,e,n,*_ in records(reports,meta) if m&mask}
    for prefix,length in [('511d2714f652eaa2a8',53886),('7e39145277ae9f3412',91958290),
                          ('3ccfe04945599417f3',23682424),('e91681210224b33990',22851671),('c0506d173d5de838ec',144172838)]:
        if shared_host or '77692' in builds or prefix in ('511d2714f652eaa2a8','7e39145277ae9f3412'):
            expected[bytes.fromhex(prefix)]=length+30
    # 追加版的宿主清单随配置快照一起保留。用对应的官方配置验证键及编码长度。
    if shared_host and meta.get('layers'):
        from verification_plan import config
        from zplayer.launch_profile import build_info
        root = folder.parents[2]
        for layer in meta['layers']:
            segment = reports/layer
            item = json.loads((segment/'meta.json').read_bytes())
            if not (root/(item['build']+'.info')).is_file():
                continue
            _,key = build_info(root,item['build'])
            cfg = config(root/'client/HeroesData/config'/key[:2]/key[2:4]/key,key)
            if cfg['encoding'][1]=='7e39145277ae9f3412e0631de6b7c532':
                continue
            original = config(segment/item['buildConfig'],item['buildConfig'])
            for name in ('encoding','install'):
                check(cfg[name]==original[name],'清单与登记版本不符')
                ek = bytes.fromhex(original[name][1])[:9]
                expected[ek] = int(original[name+'-size'][1])+30
    offsets = {}
    for f in folder.glob('*.idx'):
        buf = f.read_bytes()
        end = 40 + int.from_bytes(buf[32:36],'little')
        check(end<=len(buf)==2097152,'桶长度错误')
        last = b''
        for key,addr,size in struct.iter_unpack('>9s5s4s',buf[40:end]):
            n = int.from_bytes(size,'little')
            a = int.from_bytes(addr,'big')
            bucket = 0
            for x in key:
                bucket ^= x
            check(((bucket^(bucket>>4))&15)==int(f.name[:2],16) and key>last,'索引排序或分桶错误')
            check(expected.pop(key,None)==n and a not in offsets,'索引对象、地址或长度不符')
            offsets[a]=n
            last = key
    check(not expected,'索引缺少对象')
    count = len(offsets)
    for i,f in enumerate(sorted(folder.glob('data.???'))):
        check(f.name==f'data.{i:03}','分卷不连续')
        pos = 0
        limit = f.stat().st_size
        while pos<limit:
            pos += offsets.pop((i<<30)+pos)
        check(pos==limit<=1<<30,'分卷地址越界')
    check(not offsets,'存在悬空对象')
    return count

def compare():
    before = json.loads((lab/'baseline.json').read_bytes())
    after = snapshot()
    changes = sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
    print('相对组装基准变化',changes)
    save(f'check-{time.time_ns()}.json',dict(changes=changes,files=after))
    check(set(changes)<={'shmem'},'归档或索引发生变化，暂停实验')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['preflight','audit','check','launch'])
    parser.add_argument('--active',choices=list(sources))
    parser.add_argument('--replay',choices=list(sources))
    args = parser.parse_args()
    with (reservation() if args.action=='launch' else nullcontext()):
        execute(args)


def execute(args):
    check(lab.resolve()==lab and client.resolve()==client and data.resolve()==data,'实验目录重定向')
    paths = {b:inspect(b) for b in sources}
    if args.action=='preflight':
        return
    ensure_idle()
    check((lab/'assembled.json').is_file(),'组装尚未完成')
    compare()
    if args.action=='audit':
        count = audit()
        save('audit.json',dict(records=count,baseline=digest(lab/'baseline.json')))
        print('索引核对通过',count)
    if args.action=='launch':
        check(args.active and args.replay,'需指定活动版本与录像版本')
        check(json.loads((lab/'audit.json').read_bytes())['baseline']==digest(lab/'baseline.json'),'需先核对索引')
        copy = lab/'replays'/paths[args.replay].name
        put(copy,paths[args.replay].read_bytes())
        active = client/'.build.info'
        check(active.read_bytes() in [(lab/(b+'.info')).read_bytes() for b in sources],'未知活动配置')
        desired = (lab/(args.active+'.info')).read_bytes()
        ensure_idle()
        # 同一活动版本连续切换录像时保留原文件，排除重写配置的影响。
        if active.read_bytes() != desired:
            temp = lab/f'pending-{time.time_ns()}.info'
            put(temp,desired)
            os.replace(temp,active)
        switch = client/'Support64/HeroesSwitcher_x64.exe'
        save(f'launch-{time.time_ns()}.json',dict(active=args.active,replay=args.replay,sha256=copy.stem))
        code=start_switcher(switch,copy)
        check(not code,f'切换器退出码 {code}')

if __name__=='__main__':
    main()

