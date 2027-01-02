"""大厅和命令行共用，按真实录像头部检查资源及原版程序，保持活动版本不变。"""
import argparse
import hashlib
import sqlite3
from contextlib import nullcontext
from contextlib import closing
from pathlib import Path
from native_increment import state,validate,pending
from dual_casc import home,lab,client,reports,check,put,md
from dual_test import digest
from scan import scan
from zplayer.casc import maps
from zplayer.playback import ensure_idle
from zplayer.replays import read_header
from zplayer import launch_profile, playback
from zplayer.locale_cn import apply_locale,configured,tag_locale
import json


def select(build,title):
    db=home/'runtime/zplayer.sqlite'
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        for path,body in conn.execute('select path,payload from games where payload is not null order by path'):
            game=json.loads(body)
            if str(game.get('build'))==build and game.get('title')==title and Path(path).is_file():
                return Path(path)
    raise ValueError('本地未找到目标录像')


def replay(path,launch,job=None):
    check(path.suffix.lower()=='.stormreplay','仅接受风暴英雄录像')
    with path.open('rb') as f:
        header=read_header(f)
    check(header['build']==header['base']==header['data'],'需要单独处理该版本组合')
    b=str(header['build'])
    old=state()
    check(not pending.exists(),'存在未完成事务')
    validate(old)
    check(b in old['versions'],'请先增量组装 '+b)
    versions=json.loads((reports/'verification-plan.json').read_bytes())['versions']
    configs={}
    for k in old['versions']:
        configs[k],key=launch_profile.build_info(lab,k)
        exe=client/f'Versions/Base{k}/HeroesOfTheStorm_x64.exe'
        check(md(exe.read_bytes())==versions[k]['engine'],'引擎内容不符 '+k)
        cfg=(client/'HeroesData/config'/key[:2]/key[2:4]/key).read_bytes()
        check(md(cfg)==key and ('root = '+versions[k]['root']) in cfg.decode().splitlines(),'配置错误')
    check(header['root']==versions[b]['root'],'录像 Root 不匹配')
    switch=client/'Support64/HeroesSwitcher_x64.exe'
    check(digest(switch)=='607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673','切换器不匹配')
    blob=path.read_bytes()
    copy=lab/'replays'/(hashlib.sha256(blob).hexdigest()+'.StormReplay')
    put(copy,blob)
    game=scan(copy,True,offline=True)
    check(game['root']==header['root'] and game['build']==header['build'],'录像发生变化')
    missing=maps(game)
    print('首启版本',b,game['title'],header['duration'],'秒，地图依赖',len(game['handles']),'待补入缓存',len(missing),flush=True)
    if launch:
        ensure_idle()
        check(not maps(game,fetch=True),'地图依赖不完整')
        from zplayer.i18n import game_locale
        locale=game_locale()
        ensure_idle()
        switch=launch_profile.prepare(lab,client,b,configs[b],locale)
        apply_locale(locale)
        check(tag_locale((switch.parent.parent/'.build.info').read_bytes())==locale,'游戏语言标签异常')
        check(configured(locale),'游戏语言配置不匹配')
        code=playback.start_switcher(switch,copy,job)
        check(not code,f'切换器退出码 {code}')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['inspect','launch'])
    parser.add_argument('target')
    parser.add_argument('--map',default='天空殿')
    args=parser.parse_args()
    import msvcrt
    guard=playback.reservation() if args.action=='launch' else nullcontext()
    with guard, (lab/'increment.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        replay(select(args.target,args.map) if args.target.isdigit() else Path(args.target),args.action=='launch')
