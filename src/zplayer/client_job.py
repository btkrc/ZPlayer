"""共享客户端任务的进度快照及跨进程互斥。"""
from pathlib import Path
from contextlib import contextmanager
import json,msvcrt,os,re,time

ROOT=Path(__file__).resolve().parents[2]
JOBS=ROOT/'runtime/jobs'
CLIENTS=ROOT/'runtime/clients'

def validate(build):
    if not re.fullmatch('[1-9][0-9]{3,7}',str(build)):
        raise ValueError('非法版本号')
    if CLIENTS.resolve()!=CLIENTS or getattr(CLIENTS,'is_junction',lambda:False)():raise ValueError('客户端根目录指向外部路径')
    return str(build)

class Job:
    def __init__(self,build,action):
        self.build=validate(build)
        self.action=action
        self.start=time.monotonic()
        self.file=JOBS/(self.build+'.json')
        self.percent=0

    def update(self,phase,percent=None,error='',running=True):
        if percent is not None:self.percent=percent
        data=dict(build=self.build,action=self.action,phase=phase,percent=self.percent,
                  elapsed=int(time.monotonic()-self.start),error=error,running=running,pid=os.getpid())
        tmp=self.file.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False),'utf8')
        for i in range(6):
            try:tmp.replace(self.file);break
            except PermissionError:
                if i==5:raise
                time.sleep(.1)
        print(phase,self.percent,error,flush=True)

@contextmanager
def run(build,action):
    job=Job(build,action)
    JOBS.mkdir(parents=True,exist_ok=True)
    with (JOBS/'active.lock').open('a+b') as guard:
        guard.seek(0)
        try:msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('另一个客户端任务尚未结束')
        job.update('准备中')
        try:yield job
        except BaseException as exc:
            job.update('任务失败',error=str(exc) or type(exc).__name__,running=False)
            raise
        else:job.update('播放任务已结束' if action=='play' else '已完成',100,running=False)

def snapshots():
    result={}
    if not JOBS.exists():return result
    for p in JOBS.glob('*.json'):
        try:
            r=json.loads(p.read_text('utf8'))
            if r.get('running'):
                try:
                    with (JOBS/'active.lock').open('r+b') as f:
                        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                    r.update(phase='任务中断',running=False,error='后台进程已退出，请检查日志')
                except OSError:pass
            result[p.stem]=r
        except (OSError,ValueError):continue
    return result
