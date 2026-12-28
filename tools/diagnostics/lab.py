"""只在 lab77692 中切换发行描述，禁止对原恢复目录写入。"""
from pathlib import Path
import argparse
import hashlib
import subprocess
import json
import shutil
import time

home = Path(__file__).resolve().parents[2]
source = home / 'offline77692'
lab = home / 'lab77692'
profiles = ['base', 'host', 'host-min', 'host-version', 'old-root']
local_key = '5b13aab4d30fab8aa3620cded2a31a8e'
host_key = 'a1eb46877f0c27e66f1dcd169866b34b'
host_min = 'de06a969de3846a265546991a3da2d59'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def config(folder, key):
    return folder/'HeroesData/config'/key[:2]/key[2:4]/key


def verify(folder, key):
    raw = config(folder, key).read_bytes()
    require(hashlib.md5(raw).hexdigest() == key, '配置校验失败')
    return raw


def description(profile):
    local = (source/'local-cn.info').read_bytes()
    host = (source/'host-build.info').read_bytes()
    require(local_key.encode() in local and host_key.encode() in host, '未识别的基准配置')
    if profile == 'host':
        return host
    if profile == 'host-min':
        return host.replace(host_key.encode(), host_min.encode())
    if profile == 'host-version':
        return host.replace(host_key.encode(), local_key.encode())
    if profile == 'old-root':
        # 只改实验副本的发行版本和名称，保持目标资源树不变。
        cfg = verify(source, local_key).replace(b'B77692', b'B89566').replace(b'Heroes.49', b'Heroes.55')
        key = hashlib.md5(cfg).hexdigest()
        path = config(lab, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open('xb') as f:
                f.write(cfg)
        verify(lab, key)
        return host.replace(host_key.encode(), key.encode())
    return local


def prepare(profile):
    require(lab.resolve() == lab and lab.is_dir(), '实验目录异常')
    data = Path('HeroesData/data')
    originals = list((source/data).glob('data.???'))
    require(len(originals) == 55, '原始归档计数变化')
    for f in originals:
        dest = lab/data/f.name
        require(dest.is_file() and not dest.samefile(f) and dest.stat().st_size == f.stat().st_size, '副本不完整 '+f.name)
    info = lab/'.build.info'
    require(not info.samefile(source/'.build.info'), '禁止操作原始配置')
    for f in (source/data).glob('*.idx'):
        dest = lab/data/f.name
        require(dest.read_bytes() == f.read_bytes(), '索引已变化，请先检查 '+dest.name)
    raw = description(profile)
    key = raw.decode().splitlines()[1].split('|')[2]
    verify(lab, key)
    history = lab/'runs'/str(time.time_ns())
    history.mkdir(parents=True)
    shutil.copyfile(info, history/'before.info')
    variables = Path.home()/'Documents/Heroes of the Storm/Variables.txt'
    if variables.is_file():
        shutil.copyfile(variables, history/'Variables.txt')
    (history/'active.info').write_bytes(raw)
    tmp = history/'new.info'
    tmp.write_bytes(raw)
    tmp.replace(info)
    print('实验描述',profile,key,history.name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('profile', choices=profiles)
    args = parser.parse_args()
    ps = subprocess.run(['powershell.exe','-NoProfile','-Command',
        'if(Get-Process HeroesOfTheStorm_x64,HeroesSwitcher_x64 -ErrorAction SilentlyContinue){exit 2};exit 0'])
    require(ps.returncode == 0, '请先结束客户端')
    prepare(args.profile)
