"""只读核对已索引录像的系统地图缓存，按资源哈希去重。"""
import json
import sqlite3
import sys
from collections import defaultdict,Counter
from contextlib import closing
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from zplayer import casc,database

def collect(games):
    states={}
    builds=defaultdict(list)
    for game in games:
        handles=set(game.get('handles') or [])
        for h in handles:
            if h in states:continue
            try:
                states[h]='缺失' if casc.maps({'handles':[h]},fetch=False) else '通过'
            except (ValueError,OSError):
                states[h]='异常'
        builds[str(game['build'])].append(handles)
    report={}
    for b,items in builds.items():
        keys=sorted(set.union(*items))
        ready=sum(bool(item) and all(states[h]=='通过' for h in item) for item in items)
        report[b]=dict(replays=len(items),ready=ready,objects=len(keys),unknown=items.count(set()),
                       missing=[h[16:] for h in keys if states[h]=='缺失'],
                       invalid=[h for h in keys if states[h]=='异常'])
    return report,Counter(states.values())

if __name__=='__main__':
    with closing(sqlite3.connect(database.DB.as_uri()+'?mode=ro',uri=True)) as db:
        rows=db.execute("SELECT payload,path FROM games WHERE error=''")
        report,counts=collect(json.loads(raw) for raw,path in rows if Path(path).is_file())
    dest=casc.REPORTS/'map-check.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_suffix('.new')
    tmp.write_text(json.dumps(report,indent=2),'utf8')
    tmp.replace(dest)
    print('地图依赖',dict(counts),'齐全录像',sum(r['ready'] for r in report.values()),'总录像',sum(r['replays'] for r in report.values()))
