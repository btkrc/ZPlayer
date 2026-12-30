"""按录像的基础版本选择协议。只解码必要的元数据和追踪事件。"""
import sys
import importlib
import re
from pathlib import Path
from datetime import datetime, timezone
from typing import NamedTuple

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'.deps'))
import mpyq
import heroprotocol
from heroprotocol.decoders import BitPackedBuffer, TruncatedError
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

TAG_SUFFIX = re.compile(rb'#[0-9]{4,10}(?![0-9])')


class _LobbyRecord(NamedTuple):
    separator: int
    stop: int
    level: int
    party: int | None


def _party_key(record, shift, build, cooperative):
    """从已定位的双 Toon 记录读取完整的 64 位组队键，校验尾部对齐后才采用。"""
    buf = BitPackedBuffer(record)
    read = buf.read_bits
    try:
        # 两个 Toon 的固定部分共 26 字节，第二个使用变长内部账号。
        read(shift + 26 * 8)
        buf.read_aligned_bytes(read(7) + 2)
        read(8 + 25 * 8 + 24 + (64 if cooperative else 0) + 7)
        if not read(1):
            read(read(12) + 1)  # 可选的收藏位图及结束位
        # 禁言、语音处罚与工作人员标志在不同版本中占用的位数不同。
        read(1 + 2 * (build >= 61718) + (build >= 66977))
        if not read(1):
            return None
        key = read(64)
        read(1)
        tag = buf.read_aligned_bytes(read(7))
        if buf.done() and re.fullmatch(rb'[^#]+#[0-9]{4,10}', tag):
            return key or None
    except TruncatedError:
        pass
    return None


def account_levels(lobby, build, major, cooperative=False):
    """按区服、子服和账号 ID 索引大厅记录，提取账号等级及可选的预组队键。"""
    if build < (51978 if major == 2 else 52860):
        return {}
    records = []
    # 首位玩家与后续玩家的位偏移不同，后续记录还可能多出加成位。
    for shift in (2, 6 if build >= 69947 else 5):
        mask = (1 << shift) - 1

        def field(pos, size):
            # 字节内低位先读，跨字节按读取顺序从高到低拼接。
            return ((lobby[pos] >> shift) << (8 * size - 8 + shift)
                    | int.from_bytes(lobby[pos+1:pos+size], 'big') << shift
                    | lobby[pos+size] & mask)

        hero = int.from_bytes(b'Hero', 'big')
        marker = (hero >> shift & 0xffffff).to_bytes(3, 'big')
        for hit in re.finditer(re.escape(marker), lobby):
            pos = hit.start() - 2
            if pos < 0 or pos + 22 >= len(lobby):
                continue
            if field(pos+1, 4) == field(pos+18, 4) == hero:
                toon = field(pos, 1), field(pos+5, 4), field(pos+9, 8)
                records.append((pos, toon, shift))
    records.sort()
    result = {}
    for index, (pos, toon, shift) in enumerate(records):
        # 下一条记录的角色信息前有四字节标识。等级紧随对齐后的 BattleTag。
        last = index + 1 == len(records)
        end = len(lobby) if last else records[index+1][0] - 4
        matches = list(TAG_SUFFIX.finditer(lobby, pos+18, end))
        if not toon[2] or len(matches) != 1 or toon in result:
            result[toon] = None
            continue
        match = matches[0]
        stop = match.end()
        if stop+4 > end or (not last and stop+4 != end):
            result[toon] = None
            continue
        party = _party_key(lobby[pos:stop], shift, build, cooperative)
        result[toon] = _LobbyRecord(match.start(), stop, int.from_bytes(lobby[stop:stop+4], 'big'), party)
    return result


def account_level(lobby, levels, player):
    t = player['m_toon']
    record = levels.get((t['m_region'], t['m_realm'], t['m_id']))
    name = player.get('m_name')
    if not record or not name or player.get('m_control') != 2:
        return None
    separator, stop, level, _ = record
    start = separator - len(name)
    if start < 2 or lobby[start:separator] != name or not 0 < level < 65535:
        return None
    # 7 位长度字段可能跨字节，检查可能的对齐位置，排除同名后缀误匹配。
    x, y = lobby[start-2:start]
    size = stop - start
    if y >> 1 == size or any(y < 1 << k and ((x >> (k+1)) << k) + y == size for k in range(1, 8)):
        return level
    return None


def _mark_parties(players, keys):
    # 不持久化原始组队键，仅保留本场内的颜色编号。跨阵营冲突时放弃该组。
    groups = {}
    for player, key in zip(players, keys):
        if key and player['account']:
            groups.setdefault(key, []).append(player)
    number = 0
    for members in groups.values():
        if (2 <= len(members) <= 5 and len({p['side'] for p in members}) == 1
                and len({p['account'] for p in members}) == len(members)):
            number += 1
            for player in members:
                player['party'] = number


# 部分事件记录的是驾驶员、控制器或变身单位，头像以英雄本体命名。
HERO_FORMS = {'DVaPilot':'DVa', 'DVaMech':'DVa', 'LostVikingsController':'LostVikings',
              'AlexstraszaDragon':'Alexstrasza', 'GreymaneWorgen':'Greymane',
              'DeathwingWorldBreaker':'Deathwing'}


def parse(path):
    """读取大厅和追踪数据，保留缺失可选数据时仍可显示的阵容。"""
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
        mode=None
        try:
            init=p.decode_replay_initdata(a.read_file('replay.initData'))['m_syncLobbyState']
            opts=init['m_gameDescription']['m_gameOptions']
            mode=opts.get('m_ammId')
            r['mode']=MODES.get(mode,'模式 '+str(mode) if mode else '未知')
            slots={s['m_workingSetSlotId']:s for s in init['m_lobbyState']['m_slots'] if s.get('m_workingSetSlotId') is not None}
        except Exception as e:r['warnings'].append('大厅信息不可用 '+str(e))
        lobby=a.read_file('replay.server.battlelobby') or b''
        levels=account_levels(lobby,r['base'],int(r['version'].split('.')[0]),mode==50021)
        party_keys=[]
        for j,pl in enumerate(d['m_playerList']):
            if pl.get('m_observe'):continue
            t=pl['m_toon']
            slot=pl.get('m_workingSetSlotId')
            account='-'.join([str(t['m_region']),text(t['m_programId']),str(t['m_realm']),str(t['m_id'])]) if t['m_id'] else ''
            if t['m_id']: r['region']=REGIONS.get(t['m_region'],str(t['m_region']))
            name=text(pl['m_name'])
            record=levels.get((t['m_region'],t['m_realm'],t['m_id']))
            party_keys.append(record.party if record and pl.get('m_control')==2 else None)
            tags=set(re.findall(re.escape(pl['m_name'])+rb'#[0-9]{4,10}(?![0-9])',lobby)) if name else set()
            r['players'].append(dict(name=name,account=account,tag=text(next(iter(tags))) if len(tags)==1 else '',
                accountLevel=account_level(lobby,levels,pl),
                hero=text(pl.get('m_hero')),code=text(slots.get(slot,{}).get('m_hero')),side=pl['m_teamId'],
                won=pl['m_result']==1,slot=slot,k=None,d=None,a=None,talents=[]))
        _mark_parties(r['players'],party_keys)
        spawned,final,setup={},{},{}
        try:
            skills={}
            stats={}
            for event in p.decode_replay_tracker_events(a.read_file('replay.tracker.events')):
                if event['_event'].endswith('.SPlayerSetupEvent') and event.get('m_slotId') is not None:
                    setup[event['m_slotId']]=event['m_playerId']
                kind=event.get('m_eventName')
                if kind in (b'TalentChosen',b'PlayerSpawned',b'EndOfGameTalentChoices'):
                    fields={x['m_key']:x['m_value'] for field in ('m_intData','m_stringData') for x in event.get(field) or []}
                    if kind==b'TalentChosen' and b'PlayerID' in fields and fields.get(b'PurchaseName'):
                        skills.setdefault(fields[b'PlayerID'],[]).append(text(fields[b'PurchaseName']))
                    elif kind!=b'TalentChosen' and b'PlayerID' in fields and fields.get(b'Hero'):
                        code=text(fields[b'Hero']).removeprefix('Hero')
                        source=spawned if kind==b'PlayerSpawned' else final
                        source.setdefault(fields[b'PlayerID'],HERO_FORMS.get(code,code))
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
        for player in r['players']:
            # 乱斗大厅的预选英雄可能与出生英雄完全不同，不能用作兜底。
            pid=setup.get(player['slot'])
            code=spawned.get(pid) or final.get(pid)
            if code or mode in (50031,50101):
                player['code']=code or ''
        return r

