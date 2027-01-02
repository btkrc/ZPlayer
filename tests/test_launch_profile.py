"""在临时目录模拟多版本客户端，使用真实 NTFS 联接，不启动游戏。"""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


@unittest.skipUnless(os.name == 'nt', '需要 Windows 目录联接')
class LaunchProfile(unittest.TestCase):
    def setUp(self):
        import _winapi
        from zplayer import launch_profile
        self.profiles = launch_profile
        self.junction = _winapi.CreateJunction
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve() / '测试 运行目录'
        self.client = self.folder / 'client'
        self.profile = self.folder / 'profiles/65285'
        self.engine = 'HeroesOfTheStorm_x64.exe'
        self.switch = Path('Support64/HeroesSwitcher_x64.exe')
        (self.client / 'Support64').mkdir(parents=True)
        (self.client / self.switch).write_bytes(b'switch')
        (self.client / 'HeroesData/data').mkdir(parents=True)
        (self.client / 'HeroesData/data/data.000').write_bytes(b'data')
        for build in ('65285', '87990'):
            engine = self.client / 'Versions' / ('Base' + build) / self.engine
            engine.parent.mkdir(parents=True)
            engine.write_bytes(build.encode())
            info = 'header\r\ncn|1|' + 'a' * 32 + '|||||127.0.0.1|Windows x86_64 zhCN text?zhCN speech?|||2.33.0.' + build + '\r\n'
            (self.folder / (build + '.info')).write_bytes(info.encode())
        self.active = self.client / '.build.info'
        self.active.write_bytes((self.folder / '87990.info').read_bytes())

    def prepare(self, build='65285', locale='zhCN'):
        raw, _ = self.profiles.build_info(self.folder, build)
        return self.profiles.prepare(self.folder, self.client, build, raw, locale)

    def test_select_and_reuse(self):
        from zplayer import playback
        original = self.active.read_bytes()
        for build in ('65285', '87990', '65285'):
            with self.subTest(build=build):
                profile = self.folder / 'profiles' / build
                switch = self.prepare(build)
                self.assertEqual(switch, profile / self.switch)
                self.assertTrue(switch.samefile(self.client / self.switch))
                self.assertEqual((profile / '.build.info').read_bytes(),
                                 (self.folder / (build + '.info')).read_bytes())
                self.assertEqual([p.name for p in (profile / 'Versions').iterdir()], ['Base' + build])
                for rel in ('HeroesData/data/data.000', f'Versions/Base{build}/{self.engine}'):
                    self.assertTrue((profile / rel).samefile(self.client / rel))
                stamp = (profile / '.build.info').stat().st_mtime_ns
                with patch.object(self.profiles._winapi, 'CreateJunction', side_effect=AssertionError):
                    self.assertEqual(self.prepare(build), switch)
                self.assertEqual((profile / '.build.info').stat().st_mtime_ns, stamp)
        self.assertEqual(self.active.read_bytes(), original)
        # 交给进程的切换器及工作目录都必须保留 profile 路径。
        replay = self.folder / 'copy.StormReplay'
        with patch.object(playback, 'MUTEX', playback.MUTEX + '.profile.test'), \
             patch.object(playback, 'game_running', return_value=False), \
             patch.object(playback, 'wait_for_exit'), \
             patch.object(playback.subprocess, 'run', return_value=Mock(returncode=0)) as run:
            playback.start_switcher(switch, replay)
            run.assert_called_once_with([str(switch), str(replay), '-offline'], cwd=switch.parent)

    def test_language_switch_only_updates_target(self):
        self.prepare('87990')
        other = self.folder / 'profiles/87990/.build.info'
        before = other.read_bytes()
        source = self.folder / '65285.info'
        original = source.read_bytes()
        self.prepare()
        active = self.profile / '.build.info'
        self.prepare(locale='enUS')
        self.assertEqual(active.read_bytes(), original.replace(b'zhCN', b'enUS'))
        stamp = active.stat().st_mtime_ns
        self.prepare(locale='enUS')
        self.assertEqual(active.stat().st_mtime_ns, stamp)
        self.prepare()
        self.assertEqual(active.read_bytes(), original)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(other.read_bytes(), before)
        self.assertEqual(self.active.read_bytes(), before)
        damaged = original.replace(b'127.0.0.1', b'127.0.0.2')
        active.write_bytes(damaged)
        with self.assertRaises(ValueError):
            self.prepare(locale='enUS')
        self.assertEqual(active.read_bytes(), damaged)

    def test_failed_language_update_preserves_profile(self):
        self.prepare()
        active = self.profile / '.build.info'
        before = active.read_bytes()
        entries = set(self.profile.iterdir())
        with patch.object(self.profiles.os, 'replace', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.prepare(locale='enUS')
        self.assertEqual(active.read_bytes(), before)
        self.assertEqual(set(self.profile.iterdir()), entries)

    def test_wrong_target(self):
        self.profile.mkdir(parents=True)
        bad = self.profile / 'HeroesData'
        self.junction(str(self.client / 'Support64'), str(bad))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertTrue(bad.samefile(self.client / 'Support64'))

    def test_unexpected_engine(self):
        self.prepare()
        (self.profile / 'Versions/Base87990').mkdir()
        with self.assertRaises(ValueError):
            self.prepare()

    def test_shared_versions_directory(self):
        self.profile.mkdir(parents=True)
        self.junction(str(self.client / 'Versions'), str(self.profile / 'Versions'))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse((self.profile / '.build.info').exists())
        self.assertEqual((self.client / 'Versions/Base87990' / self.engine).read_bytes(), b'87990')

    def test_redirected_parent(self):
        outside = self.folder / 'outside'
        outside.mkdir()
        self.junction(str(outside), str(self.folder / 'profiles'))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse(list(outside.iterdir()))

    def test_config_conflict(self):
        self.prepare()
        info = self.profile / '.build.info'
        info.write_bytes(b'unknown')
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(info.read_bytes(), b'unknown')

    def test_linked_config(self):
        self.profile.mkdir(parents=True)
        src = self.folder / '65285.info'
        os.link(src, self.profile / '.build.info')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_invalid_source(self):
        for name in ('../65285', '65285.work', '0', ''):
            with self.assertRaises(ValueError):
                self.prepare(name)
        (self.folder / '65285.info').write_bytes(self.active.read_bytes())
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse(self.profile.exists())
