"""共享 CASC 索引审计，供组装、卸载及离线恢复复用。"""
import hashlib
import json
import struct
import sys
from dual_casc import home, reports, check

sys.path.insert(0,str(home/'src'))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def audit(folder, builds, *, reports=reports, shared_host=False):
    """按调用方指定的版本集合检查索引、分卷边界及引导对象。"""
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
