"""在独立目录试用本地版本描述，保留原始官方文件。"""
from storage import home,cache,bc,cc,md,put,check
import shutil
import sys

def configure(folder):
    base=(cache/'bc').read_bytes()
    check(md(base)==bc,'宿主配置错误')
    cfg=base.replace(b'6991cecf95c1917af07b52c9a063d64c',b'894aadafa4b36e176cd13fe490eb5b1e').replace(b'B89566',b'B77692').replace(b'Heroes.55',b'Heroes.49')
    # 本地描述只保留已有清单和当前可用字段，不假定宿主的补丁和发行哈希适用于旧引擎。
    cfg=b'\n'.join(line for line in cfg.splitlines() if not line.startswith((b'patch',b'size',b'build-content',b'build-base',b'build-fixed',b'build-replay',b'download')))+b'\n'
    key=md(cfg)
    put(folder/'HeroesData/config'/key[:2]/key[2:4]/key,cfg)
    info=(home/'client/.build.info').read_text().replace(bc,key).replace('2.55.3.89566','2.49.1.77692')
    put(folder/'.build.info',info.encode())
    print('本地配置',key)

if __name__=='__main__':
    dest=home/'trial77692'
    check(not dest.exists(),'已存在')
    for item in ('Versions','Support64','HeroesData/config','HeroesData/indices'):
        shutil.copytree(home/'client'/item,dest/item)
    from storage import pack
    keys={}
    for line in (cache/'bc').read_text().splitlines():
        if line.split(' = ')[0] in ('encoding','install','download'):
            k=line.split()[-1]
            keys[k]=cache/k
    keys['3754b19843ce5a2862f0a8dddfc30e5f']=cache/'rootus'
    pack(dest/'HeroesData/data',keys)
    configure(dest)
