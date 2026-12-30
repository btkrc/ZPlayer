"""原始库缺席时的大厅、地图部署与启动交接。游戏进程使用替身。"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools/recovery'),str(ROOT/'src')]
import restore_native as restore
import client
from zplayer import casc,database,integrity,map_store,locale_cn,launch_profile


class Runtime(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()

    def test_all_installed_profiles(self):
        # 只在临时目录建立联接。共享客户端保持原样，不运行游戏。
        active=casc.CLIENT/'.build.info'
        before=active.read_bytes()
        versions=casc.native_state()['versions']
        self.assertTrue(versions)
        for build in versions:
            with self.subTest(build=build):
                info=(casc.NATIVE/(build+'.info')).read_bytes()
                (self.base/(build+'.info')).write_bytes(info)
                switch=launch_profile.prepare(self.base,casc.CLIENT,build,info)
                profile=self.base/'profiles'/build
                self.assertEqual(switch,profile/'Support64/HeroesSwitcher_x64.exe')
                self.assertEqual((profile/'.build.info').read_bytes(),info)
                self.assertEqual([p.name for p in (profile/'Versions').iterdir()],['Base'+build])
                for rel in ['HeroesData/data',f'Versions/Base{build}/HeroesOfTheStorm_x64.exe']:
                    self.assertTrue((profile/rel).samefile(casc.CLIENT/rel))
        self.assertEqual(active.read_bytes(),before)

    def test_no_library(self):
        with closing(sqlite3.connect((ROOT/'runtime/zplayer.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
            games=[dict(json.loads(payload),path=path) for payload,path in db.execute('select payload,path from games')]
        self.enterContext(patch.object(database,'DB',self.base/'user.sqlite'))
        self.enterContext(patch.object(casc,'ROOT',self.base))
        self.enterContext(patch.object(map_store,'STORE',self.base/'library/maps'))
        self.enterContext(patch.object(integrity,'status',side_effect=AssertionError('读取原始数据库')))
        self.enterContext(patch.object(casc,'SHARED',self.base/'cache'))
        versions=casc.inventory(games)
        installed=set(casc.native_state()['versions'])
        self.assertEqual(set(versions),{str(g['build']) for g in games if g.get('build')})
        self.assertEqual({b for b,v in versions.items() if v['installed']},installed)
        for b,v in versions.items():
            self.assertFalse(v.get('canClean'))
            self.assertEqual(v['canLaunch'],b in installed)
            if b in installed:self.assertEqual(v['state'],'待播放验证')
        token=versions['65006']['instance']
        database.set_verified('65006',token,True)
        self.assertTrue(casc.inventory(games)['65006']['ready'])
        database.set_verified('65006',token,False)
        self.assertFalse(casc.inventory(games)['65006']['ready'])
        # 从空缓存开始，逐一核对所有真实录像的依赖。
        for g in games:self.assertFalse(casc.maps(g,True))
        self.assertEqual({p.stem for p in casc.SHARED.rglob('*.s2ma')},
                         {h[16:] for g in games for h in g['handles']})
        replay=Path(next(g['path'] for g in games if str(g['build'])=='65006'))
        scratch=self.base/'variables.txt'
        for info in casc.NATIVE.glob('*.info'):
            restore.put(self.base/info.name,info.read_bytes())
        with patch.object(client.native_replay,'variables',return_value=scratch),patch.object(locale_cn,'variables',return_value=scratch), \
             patch.object(client.native_replay,'ensure_idle'),patch.object(client.playback,'start_switcher',return_value=0) as launch, \
             patch.object(client,'assemble',side_effect=AssertionError('不应启动组装')), \
             patch.object(client.native_replay,'lab',self.base):
            client.play('65006',replay,Mock())
            launch.assert_called_once()
            switch=launch.call_args.args[0]
            self.assertEqual(switch,self.base/'profiles/65006/Support64/HeroesSwitcher_x64.exe')
            self.assertTrue(switch.samefile(casc.CLIENT/'Support64/HeroesSwitcher_x64.exe'))
            self.assertNotEqual(launch.call_args.args[1],replay)
            self.assertEqual(launch.call_args.args[1].read_bytes(),replay.read_bytes())
        self.assertFalse((self.base/'library').exists())

    def test_relocation_and_verification(self):
        p=self.base/'library/packs/a.pack'
        p.parent.mkdir(parents=True)
        content=b'abc'
        raw=b'BLTE'+bytes(4)+b'N'+content
        p.write_bytes(raw)
        name=p.relative_to(self.base).as_posix()
        self.assertEqual(restore.locate(self.base,name),p)
        for rel in ('../library/a','library/packs/../../outside',str(p),'runtime/old'):
            with self.assertRaises(ValueError):restore.locate(self.base,rel)
        row=(hashlib.md5(content).digest(),hashlib.md5(raw).digest(),name,0,len(raw))
        self.assertEqual(restore.read_group([row],self.base)[0][2],raw)
        p.write_bytes(raw[:-1]+b'X')
        with self.assertRaises(ValueError):restore.read_group([row],self.base)
        with self.assertRaises(ValueError):restore.restore(self.base,self.base/'library')
        self.assertEqual(p.read_bytes(),raw[:-1]+b'X')

    def test_small_archive(self):
        # 用小型测试对象跑通从包到原生 IDX 的写入，不复制正式分卷。
        payload=b'abc'
        buf=b'BLTE'+bytes(4)+b'N'+payload
        c,e=hashlib.md5(payload).digest(),hashlib.md5(buf).digest()
        name='library/packs/test.pack'
        restore.put(self.base/name,buf)
        out=self.base/'runtime'
        rows=[(c,e,name,0,len(buf))]
        targets={c:['Support64/example.dll','Support64/alias.dll']}
        folder=out/'dual-casc/client'
        with patch.object(restore,'seeds',return_value=[]):
            restore.pack(folder/'HeroesData/data',{},restore.contents(self.base,rows,[],targets,folder))
        self.assertFalse(targets)
        for f in ('example.dll','alias.dll'):
            self.assertEqual((folder/'Support64'/f).read_bytes(),payload)
        self.assertEqual((folder/'HeroesData/data/data.000').read_bytes()[30:],buf)
        self.assertEqual(len(list((folder/'HeroesData/data').glob('*.idx'))),16)
