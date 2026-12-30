"""使用合成大厅位流及追踪事件测试组队标志和最终出战英雄。"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from zplayer import replays


def party_record(build, shift, key, collection=False, *, account=17, prefix=()):
    """按历史协议拼接账号记录，覆盖不同位偏移和可选字段。"""
    data = bytearray()
    pos = 0

    def write(width, value=0):
        nonlocal pos
        while width:
            if pos % 8 == 0:
                data.append(0)
            bits = min(8-pos % 8, width)
            width -= bits
            data[-1] |= ((value >> width) & ((1 << bits)-1)) << (pos % 8)
            pos += bits

    for width, value in prefix:
        write(width, value)
    if not prefix:
        write(shift)
    assert pos % 8 == shift
    for index in range(2):
        write(8, 5)
        write(32, 0x4865726f)
        write(32, 1)
        if index == 0:
            write(64, account)
    write(7)
    write(-pos % 8)
    write(16)
    write(239)
    write(1, int(not collection))
    if collection:
        write(12, 13)
        write(13, 0xabc)
        write(1)
    write(1)
    if build >= 61718:
        write(2)
    if build >= 66977:
        write(1)
    write(1, int(key is not None))
    if key is not None:
        write(64, key)
    write(1, 1)
    tag = b'Player#1234'
    write(7, len(tag))
    return bytes(data) + tag + (123).to_bytes(4, 'big')


class Roster(unittest.TestCase):
    def test_owner_by_lobby_id(self):
        def player(account, slot):
            return dict(m_name=b'Same', m_control=2, m_observe=0, m_workingSetSlotId=slot,
                        m_toon=dict(m_id=account, m_region=5, m_realm=1, m_programId=b'Hero'))

        first, second = player(17, 7), player(19, 1)
        for build in (55010, 65006, 77692, 98858):
            boost = int(build >= 69947)
            def find(owner=81, other=81, count=2, seed=42, slot=1, players=(second, first)):
                header = [(32, 42), (32, owner), (5, count), (32, 95), (5, 7)]
                lobby = party_record(build, 2, None, prefix=header)
                lobby += party_record(build, 5+boost, None, account=19,
                                      prefix=[(boost, 0), (32, other), (5, slot)])
                records = replays._lobby_records(lobby, build)
                return replays._replay_owner(lobby, records, seed, players)

            self.assertIs(find(), second)
            self.assertIs(find(owner=95), first)
            self.assertIsNone(find(owner=9))
            self.assertIsNone(find(owner=95, other=95))
            self.assertIsNone(find(count=3))
            self.assertIsNone(find(seed=None))
            self.assertIsNone(find(seed=43))
            self.assertIsNone(find(slot=7))
            self.assertIsNone(find(players=(first,)))
            self.assertIsNone(find(players=(first, player(20, 1))))
            self.assertIsNone(find(players=(first, dict(second, m_observe=1))))
            self.assertIsNone(find(players=(first, second, second)))

    def test_party_versions(self):
        for build in (55010, 65006, 67462, 87990):
            for shift in (2, 6 if build >= 69947 else 5):
                for key in (None, 0xfedcba9876543210):
                    data = party_record(build, shift, key, collection=shift == 2)
                    record = replays.account_levels(data, build, 2)[5, 1, 17]
                    self.assertEqual(record.party, key)
                    self.assertIsNone(replays.account_levels(data[:-1], build, 2)[5, 1, 17])

    def test_party_boundaries(self):
        players = [dict(account=str(i), side=i//5) for i in range(10)]
        # 高低半部相加相同的两枚键不能合并。跨边、单人及零值不标记。
        keys = [0x100000002, 0x200000001, 0x100000002, 0x200000001, 7, 7, 8, None, 0, 0]
        replays._mark_parties(players, keys)
        self.assertEqual([p.get('party') for p in players], [1, 2, 1, 2] + [None]*6)
        for size in (2, 3, 4, 5):
            team = [dict(account=str(i), side=1) for i in range(size)]
            replays._mark_parties(team, [19]*size)
            self.assertTrue(all(p['party'] == 1 for p in team))

    def test_final_hero(self):
        protocol = replays.protocol77692
        player = dict(m_teamId=0, m_workingSetSlotId=2, m_hero='维拉', m_name=b'p',
                      m_toon=dict(m_region=5, m_realm=1, m_id=0), m_result=1)
        init = dict(m_gameDescription=dict(m_gameOptions=dict(m_ammId=50101)),
                    m_lobbyState=dict(m_slots=[dict(m_workingSetSlotId=2, m_hero=b'Kerrigan')]))
        setup = dict(_event='Tracker.SPlayerSetupEvent', m_playerId=8, m_slotId=2)
        with (patch.object(replays, 'read_header', side_effect=lambda _: dict(base=77692, version='2.0')),
              patch.object(replays.mpyq, 'MPQArchive') as archive,
              patch.object(protocol, 'decode_replay_details', return_value=dict(m_timeUTC=130000000000000000, m_playerList=[player])),
              patch.object(protocol, 'decode_replay_initdata', return_value=dict(m_syncLobbyState=init)),
              patch.object(protocol, 'decode_replay_tracker_events') as events):
            archive.return_value.read_file.return_value = b''
            for unit, expected in [(b'HeroDemonHunter', 'DemonHunter'), (b'HeroDVaPilot', 'DVa'),
                                   (b'HeroLostVikingsController', 'LostVikings'), (None, '')]:
                events.return_value = [setup, dict(_event='Tracker.SStatGameEvent', m_eventName=b'PlayerSpawned',
                    m_intData=[dict(m_key=b'PlayerID', m_value=8)],
                    m_stringData=[dict(m_key=b'Hero', m_value=unit)])]
                self.assertEqual(replays.parse(Path(__file__))['players'][0]['code'], expected)

            def damaged_events():
                yield dict(_event='Tracker.SStatGameEvent', m_eventName=b'TalentChosen',
                           m_intData=[dict(m_key=b'PlayerID', m_value=3)],
                           m_stringData=[dict(m_key=b'PurchaseName', m_value=b'Talent')])
                raise ValueError('追踪流截断')

            def read_file(name):
                if name == 'replay.server.battlelobby':
                    raise ValueError('大厅流损坏')
                return b''

            archive.return_value.read_file.side_effect = read_file
            events.return_value = damaged_events()
            result = replays.parse(Path(__file__))
            self.assertEqual(len(result['warnings']), 2)
            self.assertEqual(result['players'][0]['talents'], ['Talent'])
            self.assertFalse(result['players'][0]['isOwner'])
