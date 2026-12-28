"""独立地图归档入口，默认只导入本地缓存。"""
import argparse
import msvcrt
from pathlib import Path
import os
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from zplayer.map_store import STORE,archive,save

def main():
    parser=argparse.ArgumentParser(description='归档历史录像的原始地图依赖')
    parser.add_argument('--download',action='store_true',help='续传缺少的原件')
    args=parser.parse_args()
    STORE.mkdir(exist_ok=True,parents=True)
    with (STORE/'task.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SystemExit('已有地图归档任务运行中')
        save(STORE/'run.json',dict(pid=os.getpid(),started=int(time.time()),download=args.download))
        try:return archive(args.download)
        except (Exception,KeyboardInterrupt) as exc:
            import json
            p=STORE/'progress.json'
            state=json.loads(p.read_text('utf8')) if p.exists() else {}
            state.update(phase='已中断',error=str(exc),updated=int(time.time()))
            save(p,state)
            raise

if __name__=='__main__':sys.exit(main())
