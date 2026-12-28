"""按录像的基础版本选择协议。只解码必要的元数据和追踪事件。"""
import sys
import importlib
import re
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'.deps'))
import mpyq
import heroprotocol
sys.path.insert(0,str(Path(heroprotocol.__file__).parent/'versions'))
import protocol77692

MODES={50001:'快速比赛',50021:'对抗电脑',50031:'乱斗',50041:'试用',50051:'非排名征召',50061:'英雄联赛',50071:'团队联赛',50091:'风暴联赛',50101:'无限乱斗'}
REGIONS={1:'美服',2:'欧服',3:'韩服',5:'国服'}

def text(x):
    return x.decode('utf8','replace') if isinstance(x,bytes) else str(x or '')

def read_header(f):
    if f.read(4)!=b'MPQ\x1b': raise ValueError('不是 MPQ 录像')
    f.seek(12)
    n=int.from_bytes(f.read(4),'little')
    if not 0<n<=65536: raise ValueError('头部长度异常')
    h=protocol77692.decode_replay_header(f.read(n))
    v=h['m_version']
    root=h.get('m_ngdpRootKey') or {}
    return dict(version='.'.join(str(v['m_'+k]) for k in ('major','minor','revision','build')),
        build=v['m_build'],base=v['m_baseBuild'],data=h.get('m_dataBuildNum'),
        root=bytes(root.get('m_data') or root.get('m_dataDeprecated') or []).hex(),
        duration=h['m_elapsedGameLoops']//16)

def parse(path):
    with path.open('rb') as f:
        r=read_header(f)
        p=importlib.import_module('protocol%d'%r['base'])
        f.seek(0)
        a=mpyq.MPQArchive(f,listfile=False)
        d=p.decode_replay_details(a.read_file('replay.details'))
        ts=d['m_timeUTC']/10**7-11644473600
        r.update(date=datetime.fromtimestamp(ts,timezone.utc).astimezone().strftime('%Y-%m-%d %H:%M'),
            title=text(d.get('m_title')),handles=[x.hex() for x in d.get('m_cacheHandles') or []],
            players=[],warnings=[],mode='未知',region='未知')
        slots={}
        try:
            init=p.decode_replay_initdata(a.read_file('replay.initData'))['m_syncLobbyState']
            opts=init['m_gameDescription']['m_gameOptions']
            mode=opts.get('m_ammId')
            r['mode']=MODES.get(mode,'模式 '+str(mode) if mode else '未知')
            slots={s['m_workingSetSlotId']:s for s in init['m_lobbyState']['m_slots'] if s.get('m_workingSetSlotId') is not None}
        except Exception as e:r['warnings'].append('大厅信息不可用 '+str(e))
        lobby=a.read_file('replay.server.battlelobby') or b''
        for j,pl in enumerate(d['m_playerList']):
            if pl.get('m_observe'):continue
            t=pl['m_toon']
            slot=pl.get('m_workingSetSlotId')
            account='-'.join([str(t['m_region']),text(t['m_programId']),str(t['m_realm']),str(t['m_id'])]) if t['m_id'] else ''
            if t['m_id']: r['region']=REGIONS.get(t['m_region'],str(t['m_region']))
            name=text(pl['m_name'])
            tags=set(re.findall(re.escape(pl['m_name'])+rb'#[0-9]{4,10}(?![0-9])',lobby)) if name else set()
            r['players'].append(dict(name=name,account=account,tag=text(next(iter(tags))) if len(tags)==1 else '',
                hero=text(pl.get('m_hero')),code=text(slots.get(slot,{}).get('m_hero')),side=pl['m_teamId'],
                won=pl['m_result']==1,slot=slot,k=None,d=None,a=None,talents=[]))
        try:
            skills={}
            stats={}
            for event in p.decode_replay_tracker_events(a.read_file('replay.tracker.events')):
                if event.get('m_eventName')==b'TalentChosen':
                    fields={x['m_key']:x['m_value'] for field in ('m_intData','m_stringData') for x in event.get(field) or []}
                    if b'PlayerID' in fields and fields.get(b'PurchaseName'):
                        skills.setdefault(fields[b'PlayerID'],[]).append(text(fields[b'PurchaseName']))
                if event['_event'].endswith('SScoreResultEvent'):
                    stats.update({x['m_name']:x['m_values'] for x in event['m_instanceList']})
            for player in r['players']:
                n=player['slot']
                if n is None:continue
                player['talents']=skills.get(n+1,[])
                for k,field in zip('kda',(b'SoloKill',b'Deaths',b'Assists')):
                    values=stats.get(field,[])
                    if n<len(values) and values[n]:player[k]=values[n][-1]['m_value']
        except Exception as e:r['warnings'].append('追踪数据不完整 '+str(e))
        return r

