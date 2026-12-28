"""播放锁测试使用独立名称，绝不启动游戏。"""
from pathlib import Path
import subprocess
import sys
import unittest
import uuid
from unittest.mock import patch,Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from zplayer import playback as p


class Guard(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(p,'MUTEX',p.MUTEX+'.test.'+uuid.uuid4().hex))

    def test_second_process_and_release(self):
        code="""import sys
sys.path.insert(0,'src')
from zplayer import playback as p
p.MUTEX=sys.argv[1]
p.game_running=lambda:False
try:
    with p.reservation():print('free')
except ValueError as exc:
    assert str(exc)==p.BUSY
    print('busy')
"""
        def probe():
            return subprocess.check_output([sys.executable,'-B','-c',code,p.MUTEX],cwd=ROOT).strip()
        with patch.object(p,'game_running',return_value=False):
            with p.reservation():
                self.assertEqual(probe(),b'busy')
            self.assertEqual(probe(),b'free')

    def test_external_engine(self):
        with patch.object(p,'game_running',return_value=True),patch.object(p.subprocess,'run') as run:
            with self.assertRaisesRegex(ValueError,'运行中'):
                p.start_switcher(Path('unused'),Path('unused'))
            run.assert_not_called()

    def test_handoff(self):
        # 首次切换器退出后延迟出现首个引擎，交接时短暂无进程，末次退出后才放行。
        clock=[0]
        def sleep(seconds):
            clock[0]+=seconds
            with self.assertRaises(ValueError):
                with p.reservation():pass
        def running():
            return 2<=clock[0]<4 or 8<=clock[0]<10
        with patch.object(p,'game_running',side_effect=running),patch.object(p.time,'sleep',side_effect=sleep), \
             patch.object(p.time,'monotonic',side_effect=lambda:clock[0]),patch.object(p.subprocess,'run',return_value=Mock(returncode=0)) as run:
            p.start_switcher(Path('unused'),Path('unused'))
            self.assertEqual(clock[0],15)
            run.assert_called_once()
            with p.reservation():pass

    def test_start_failure(self):
        with patch.object(p,'game_running',return_value=False),patch.object(p.subprocess,'run',side_effect=OSError):
            with self.assertRaises(OSError):
                p.start_switcher(Path('unused'),Path('unused'))
            with p.reservation():pass
