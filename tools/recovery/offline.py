"""验证独立 77692 存储与可执行文件，使用录像副本启动暴雪切换器。"""
import argparse
import os
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from storage import home,check,md,lookup
from profile77692 import configure
sys.path.insert(0,str(home/"src"))
from zplayer import playback

# 默认使用恢复目录。独立实验只允许切换到固定的验证副本。
folder=home/('lab77692' if os.environ.get('ZPLAYER_LAB')=='1' else 'offline77692')
data=folder/'HeroesData/data'
switch=folder/'Support64/HeroesSwitcher_x64.exe'
engine=folder/'Versions/Base77692/HeroesOfTheStorm_x64.exe'


def validate():
    report=json.loads((home/'library/77692-integrity.json').read_text('utf8'))
    check(report['complete'] and report['missing']==0,'完整性报告未通过')
    sizes={int(p.suffix[1:]):p.stat().st_size for p in data.glob('data.[0-9][0-9][0-9]')}
    check(len(sizes)>0,'没有本地 CASC 数据文件')
    spans=[]
    unique=set()
    for i in range(16):
        p=data/f'{i:02x}00000001.idx'
        b=p.read_bytes()
        check(lookup(b[8:24])[0]==int.from_bytes(b[4:8],'little'),'索引头错误')
        n,h=struct.unpack_from('<II',b,32)
        check(n%18==0 and 40+n<=len(b),'索引长度错误')
        hi=lo=0
        prev=b''
        for offset in range(40,40+n,18):
            row=b[offset:offset+18]
            hi,lo=lookup(row,hi,lo)
            prefix=row[:9]
            check(prefix>prev and prefix not in unique,'编码键前缀冲突')
            unique.add(prefix)
            prev=prefix
            pos=int.from_bytes(row[9:14],'big')
            length=int.from_bytes(row[14:],'little')
            serial,addr=divmod(pos,1<<30)
            check(addr+length<=sizes[serial] and length>30,'索引越界')
            spans.append((serial,addr,length))
        check(h==hi,'索引内容校验失败')
    last={}
    for serial,addr,length in sorted(spans):
        check(last.get(serial,0)==addr,'归档范围不连续')
        last[serial]=addr+length
    check(last==sizes and len(unique)>=report['verified'],'索引覆盖不完整')
    print('存储检查通过，归档数',len(sizes),'索引记录数',len(unique),'总字节',sum(sizes.values()))
    return dict(archives=len(sizes),records=len(unique),size=sum(sizes.values()))


def setup():
    status=validate()
    path=folder/'.build.info'
    old=path.read_bytes()
    check(old==(home/'client/.build.info').read_bytes(),'初始配置已变更，请检查')
    backup=folder/'host-build.info'
    check(not backup.exists(),'已保存宿主配置')
    path.rename(backup)
    try:
        configure(folder)
    except Exception:
        if not path.exists():
            backup.rename(path)
        raise
    (folder/'storage-check.json').write_text(json.dumps(status,indent=2),encoding='ascii')


def run(path,serve=False):
    with playback.reservation():
        return _run(path,serve)

def _run(path,serve):
    check(not serve,"实验服务入口已归档")
    for p,h in [(switch,'607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673'),
                (engine,'e2e2ab4f935ade70961fc32e2424d630c7a9638661827688f80e50ca57390d87')]:
        check(hashlib.sha256(p.read_bytes()).hexdigest()==h,'可执行文件未通过哈希验证')
    check((folder/'.build.info').read_text().splitlines()[1].split('|')[7]=='127.0.0.1','请检查本机配置')
    from scan import scan
    check(path.suffix.lower()=='.stormreplay' and scan(path,False)['root']=='894aadafa4b36e176cd13fe490eb5b1e','仅支持目标版本的原始录像')
    copies=folder/'replays'
    copies.mkdir(exist_ok=True)
    dest=copies/(hashlib.sha256(path.read_bytes()).hexdigest()+'.StormReplay')
    if not dest.exists():
        with path.open('rb') as src,dest.open('xb') as out:
            shutil.copyfileobj(src,out)
    check(dest.read_bytes()==path.read_bytes(),'副本不一致')
    sys.path.insert(0,str(home/'src'))
    from zplayer.locale_cn import apply_cn
    from zplayer.casc import maps
    from zplayer.replays import read_header
    with dest.open('rb') as stream:
        if read_header(stream)['build']!=77692:raise ValueError('录像版本不符')
    missing=maps(scan(dest,True))
    check(not missing,'缺少地图依赖，请在 ZPlayer 中补齐')
    apply_cn()
    return launch(dest)


def launch(dest):
    print('正在离线打开 77692 录像副本……',flush=True)
    code=playback.start_switcher(switch,dest)
    print('切换器退出码',code)
    return code


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--setup',action='store_true')
    p.add_argument('replay',nargs='?')
    args=p.parse_args()
    if args.setup:
        if folder.name!='offline77692':
            p.error('实验副本不支持初始化')
        setup()
    else:
        path=args.replay
        if not path:
            import tkinter as tk
            from tkinter.filedialog import askopenfilename
            root=tk.Tk()
            root.withdraw()
            path=askopenfilename(title='选择 77692 录像',initialdir=home/'samples',filetypes=[('风暴英雄录像','*.StormReplay')])
            root.destroy()
        if path:
            try:
                sys.exit(run(Path(path).resolve()))
            except Exception as exc:
                print('启动失败：',exc,file=sys.stderr)
                sys.exit(1)
