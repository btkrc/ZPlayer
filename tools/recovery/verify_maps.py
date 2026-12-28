"""离线只读复核归档，直接从原录像重读地图依赖，不使用索引或系统地图缓存。"""
import hashlib
import json
from collections import defaultdict
from scan import base,scan

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def require(condition,message):
    if not condition:
        raise ValueError(message)

def main():
    folder=base/'library/maps'
    manifest=folder/'manifest.json'
    plan=json.loads(manifest.read_text('utf8'))
    report=json.loads((folder/'integrity.json').read_text('utf8'))
    require(report['complete'] and not report['missing'] and not report['failures'],'下载任务未完整结束')
    require(sha(manifest)==report['manifestSHA256'],'依赖清单校验失败')
    objects=report['objects']
    keys=set(plan['keys'])
    require(keys==set(objects) and len(keys)==len(plan['keys']),'对象清单不一致')
    total=0
    for key,obj in objects.items():
        path=folder/'objects'/key[:2]/key[2:4]/(key+'.s2ma')
        require(path.relative_to(folder).as_posix()==obj['file'] and path.stat().st_size==obj['bytes']
                and sha(path)==key==obj['sha256'],'地图原件校验失败 '+key)
        total+=obj['bytes']
    print('地图原件通过',len(keys),'字节',total)
    root=base/'replay'
    files={p.relative_to(root).as_posix():p for p in root.rglob('*.StormReplay') if p.is_file()}
    require(set(files)=={r['file'] for r in plan['replays']} and len(files)==len(plan['replays']),'录像清单不一致')
    builds=defaultdict(list)
    for r in plan['replays']:
        path=files[r['file']]
        require(sha(path)==r['sha256'],'原录像哈希不符 '+r['file'])
        meta=scan(path,True)
        handles=meta.get('handles')
        require(handles and handles==r['handles'] and str(meta['build'])==r['build']
                and [h[16:] for h in handles]==r['keys'],'录像依赖不符 '+r['file'])
        builds[r['build']].append(set(r['keys']))
    require(set.union(*(x for group in builds.values() for x in group))==keys,'依赖合集不符')
    versions={}
    for b,group in builds.items():
        count=len(set.union(*group))
        versions[b]=dict(total=count,verified=count,count=len(group),ready=len(group))
    for data in (report,json.loads((folder/'progress.json').read_text('utf8'))):
        require(data['versions']==versions and data['verified']==data['total']==len(keys)
                and data['ready']==data['replays']==len(files) and data['failed']==0,'版本统计不符')
    print('原录像及地图依赖通过',len(files),'版本',len(builds))

if __name__=='__main__':main()
