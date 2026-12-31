"""用临时配置测试语言切换、进度及公开启动脚本。"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from zplayer import locale_cn,progress


class Settings(unittest.TestCase):
    def test_speech_config(self):
        info=b'header\ncn|1|key||||||Windows x86_64 zhCN text?zhCN speech?|'
        self.assertTrue(locale_cn.chinese_tags(info))
        self.assertFalse(locale_cn.chinese_tags(info.replace(b'zhCN speech',b'enUS speech')))
        self.assertFalse(locale_cn.chinese_tags(info.replace(b'zhCN speech',b'')))
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'Variables.txt'
            self.assertFalse(locale_cn.configured(path))
            raw=b'\xef\xbb\xbflocaleidassets=zhCN\n localeidassets = enUS\nlocaleiddata=zhCN\n'
            path.write_bytes(raw)
            self.assertFalse(locale_cn.configured(path))
            self.assertEqual(locale_cn.apply_cn(path).read_bytes(),raw)
            self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
            self.assertTrue(locale_cn.configured(path))
            self.assertIsNone(locale_cn.apply_cn(path))

    def test_locale_backup(self):
        with tempfile.TemporaryDirectory() as td:
            v=Path(td)/'Variables.txt'
            raw=b'localeidassets=enUS\r\nlocaleiddata=enUS\r\nOtherKey=17\r\n'
            v.write_bytes(raw)
            back=locale_cn.apply_cn(v)
            self.assertEqual(back.read_bytes(),raw)
            self.assertEqual(v.read_bytes(),raw.replace(b'enUS',b'zhCN'))
            self.assertIsNone(locale_cn.apply_cn(v))

    def test_missing_last_object(self):
        self.assertEqual(progress.percent(99999,100000),'99.99%')
        self.assertEqual(progress.percent(100000,100000),'100.00%')
        self.assertEqual(progress.percent(0,0),'未知')

    def test_cmd_files(self):
        for p in (ROOT/'ZPlayer.cmd',ROOT/'resume-maps.cmd'):
            b=p.read_bytes()
            self.assertTrue(b.isascii() and not b.startswith(b'\xef\xbb\xbf'))
            self.assertNotIn(b'\n',b.replace(b'\r\n',b''))
