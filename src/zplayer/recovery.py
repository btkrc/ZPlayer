"""下载任务在独立进程中运行，按计划确认和复核。"""
import sys,subprocess,os
from .casc import ROOT,load,DATA
from .playback import TOOLS

def execute(build,operation,limit,notify):
    b=str(int(build))
    if b=='77692' and operation=='download':
        from .casc import native_state
        state=native_state()
        if b in state.get('versions',[b]):raise ValueError('已验收客户端不允许重新组装或下载')
    if operation not in ('check','download'):raise ValueError('不支持的校验操作')
    args=[TOOLS/'ledger.py',b]
    if operation=='download':
        args+=['--approved-bytes',str(int(limit))]
    log=DATA/f'restore-{b}.log'
    with log.open('a',encoding='utf8') as out, subprocess.Popen([sys.executable,'-B','-u','-X','utf8',*args],
        cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
        text=True,encoding='utf8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        for line in proc.stdout:
            out.write(line)
            out.flush()
            if line.strip():notify(b+'  '+line.strip()[:120])
        if proc.wait():raise RuntimeError('任务未完成，已保留进度。详情见 '+str(log))
    report=load(DATA/'reports/verification-summary.json').get('versions',{}).get(b)
    if not report:raise RuntimeError('缺少本版校验结果')
    return report
