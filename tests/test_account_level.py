"""只构造大厅记录片段，不使用私人录像。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from zplayer.replays import account_level, account_levels


def record(shift, account, level):
    # 把独立字段按大厅的位流规则写入，模拟不同对齐的同名玩家。
    buf = bytearray(27)
    pos = shift
    for value, width in [(5, 8), (0x4865726f, 32), (1, 32), (account, 64),
                         (5, 8), (0x4865726f, 32), (1, 32)]:
        while width:
            bits = min(width, 8 - pos % 8)
            width -= bits
            buf[pos // 8] |= ((value >> width) & ((1 << bits) - 1)) << (pos % 8)
            pos += bits
    tag = b'Player#12345'
    return bytes(buf) + bytes([len(tag) * 2 + 1]) + tag + level.to_bytes(4, 'big')


class AccountLevel(unittest.TestCase):
    def read(self, lobby, build=55010, account=1, control=2):
        player = dict(m_name=b'Player', m_control=control,
                      m_toon=dict(m_region=5, m_realm=1, m_id=account))
        return account_level(lobby, account_levels(lobby, build, 2), player)

    def test_same_name_and_boost(self):
        for build, shift in [(55010, 5), (65006, 5), (77692, 6), (87990, 6)]:
            lobby = record(2, 1, 1234) + bytes(4) + record(shift, 2, 99)
            self.assertEqual(self.read(lobby, build, 2), 99)
            self.assertEqual(self.read(lobby, build, 1), 1234)

    def test_unknown(self):
        data = record(2, 1, 1234)
        for blob in (b'', data[:-1], data + bytes(4) + data, record(2, 1, 0),
                     record(2, 1, 0xffffffff), data.replace(b'Player', b'OtherX')):
            self.assertIsNone(self.read(blob))
        self.assertIsNone(self.read(data, account=2))
        self.assertIsNone(self.read(data, control=3))
        self.assertIsNone(self.read(data, build=50000))
