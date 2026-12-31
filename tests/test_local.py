"""本机集成测试。只用临时库保存测试备注，原始录像只读。"""
import sys,unittest,tempfile,hashlib,shutil,sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tools/recovery')]
import client
from zplayer import database as db,assets,casc,locale_cn,playback,progress

class Local(unittest.TestCase):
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

    def test_incremental_and_isolation(self):
        with tempfile.TemporaryDirectory() as td,patch.object(db,'DB',Path(td)/'test.sqlite'):
            p=Path(td)/'含 空格.StormReplay'
            shutil.copyfile(ROOT/'samples/0.StormReplay',p)
            initial=p.read_bytes()
            games,n=db.index(td)
            self.assertEqual((len(games),n),(1,1))
            self.assertFalse(games[0]['error'])
            db.save(str(p),'star',True)
            db.save(str(p),'note','测试记录')
            (Path(td)/'bad.STORMREPLAY').write_bytes(b'bad')
            games,n=db.index(td)
            self.assertEqual(n,1)
            self.assertEqual(sum(bool(g['error']) for g in games),1)
            valid=next(g for g in games if not g['error'])
            self.assertTrue(valid['star'])
            self.assertEqual(valid['note'],'测试记录')
            self.assertEqual(db.index(td)[1],0)
            self.assertEqual(initial,p.read_bytes())
            self.assertEqual(valid['duration'],1114)
            self.assertTrue(any((p['hero'],p['k'],p['d'],p['a'])==('雷诺',15,0,21) for p in valid['players']))

    def test_missing_last_object(self):
        self.assertEqual(progress.percent(974819,974820),'99.99%')
        self.assertEqual(progress.percent(974820,974820),'100.00%')
        self.assertEqual(progress.percent(0,0),'未知')

    def test_shared_only(self):
        from zplayer import integrity
        records,dirty=integrity.status()
        self.assertFalse(dirty)
        plan=casc.load(casc.REPORTS/'verification-plan.json')
        self.assertEqual(set(records),set(plan['versions']))
        installed=set(casc.native_state()['versions'])
        self.assertTrue(installed<=records.keys())
        # 基础备份与追加层分别核对，已清理的追加版本仍应保留登记和缺失状态。
        base=casc.load(casc.REPORTS/'base.json') if plan.get('layers') else plan
        self.assertEqual(len(base['versions']),31)
        self.assertEqual(casc.load(casc.REPORTS/'verification-summary.json')['versions'],records)
        for build,r in records.items():
            self.assertEqual(r['root'],plan['versions'][build]['root'])
            self.assertEqual(r['verified']+r['missing'],r['planned'])
            self.assertEqual(r['pending']+r['corrupt'],0)
            self.assertEqual(r['complete'],not r['missing'])
            if build in installed or build in base['versions']:self.assertTrue(r['complete'])
            if r['complete']:self.assertEqual(r['engineState'],'valid')
            if build!='77692':
                self.assertEqual(casc.load(ROOT/'library'/f'{build}-integrity.json'),r)
        versions=casc.inventory([dict(build=b,root=r['root'],version=b) for b,r in records.items()],marks={})
        for build,v in versions.items():
            r=records[build]
            state='待播放验证' if build in installed else ('待组装' if r['complete'] else '缺少资源')
            self.assertEqual(v['state'],state)
            self.assertEqual(v['installed'],build in installed)
            self.assertEqual(v['canLaunch'],r['complete'])
            self.assertEqual(v['shared'],progress.percent(r['verified'],r['planned']))
            self.assertNotIn('playtest',v)
        self.assertTrue(versions['77692']['installed'])
        self.assertFalse(versions['77692']['managed'])

    def test_real_library(self):
        # 从用户库只读复制缓存，索引升级和增量扫描均写入临时数据库。
        tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))/'games.sqlite'
        with closing(sqlite3.connect(db.DB.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(tmp)) as dst:
            src.backup(dst)
        self.enterContext(patch.object(db,'DB',tmp))
        games,n=db.index(ROOT/'replay',retry_protocols=False)
        self.assertEqual(len(games),184)
        self.assertEqual(db.index(ROOT/'replay',retry_protocols=False)[1],0)
        versions=casc.inventory(games)
        self.assertEqual(len(versions),31)
        self.assertTrue(versions['77692']['installed'])
        for g in games:
            self.assertFalse(g['error'])
            self.assertFalse(g['warnings'])
            assets.decorate(g)
            self.assertTrue(g['picture'])
            self.assertEqual(sum(p['won'] for p in g['players']),5)
            for side in [0,1]:self.assertEqual(sum(p['side']==side for p in g['players']),5)
            self.assertTrue(all(p['portrait'] and p['name'] and p['hero'] for p in g['players']))
            if g['build']==77692:self.assertEqual(casc.maps(g),[])
        self.assertEqual(set(versions),{str(g['build']) for g in games})
        self.assertTrue(all(v['installed'] and v['shared']=='100.00%' for v in versions.values()))

    def test_cmd_files(self):
        for p in [*ROOT.glob('*.cmd'),*(ROOT/'tools').rglob('*.cmd')]:
            b=p.read_bytes()
            self.assertTrue(b.isascii() and not b.startswith(b'\xef\xbb\xbf'))
            self.assertNotIn(b'\n',b.replace(b'\r\n',b''))

    def test_launcher(self):
        # 仅替换最终创建游戏进程的边界。配置、地图缓存、录像副本和联接均写入临时目录。
        folder=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        variables=folder/'Variables.txt'
        for b in casc.native_state()['versions']:
            shutil.copyfile(casc.NATIVE/(b+'.info'),folder/(b+'.info'))
        self.enterContext(patch.object(client.native_replay,'lab',folder))
        self.enterContext(patch.object(casc,'SHARED',folder/'cache'))
        self.enterContext(patch.object(locale_cn,'variables',return_value=variables))
        self.enterContext(patch.object(client.native_replay,'variables',return_value=variables))
        self.enterContext(patch.object(playback,'game_running',return_value=False))
        self.enterContext(patch.object(playback,'wait_for_exit'))
        runner=self.enterContext(patch.object(playback,'subprocess'))
        runner.run.return_value.returncode=0
        for n in (0,1):
            source=ROOT/f'samples/{n}.StormReplay'
            raw=source.read_bytes()
            client.play('77692',source,Mock())
            profile=folder/'profiles/77692'
            copy=folder/'replays'/(hashlib.sha256(raw).hexdigest()+'.StormReplay')
            switch=profile/'Support64/HeroesSwitcher_x64.exe'
            runner.run.assert_called_with([str(switch),str(copy),'-offline'],cwd=switch.parent)
            self.assertTrue(switch.samefile(casc.CLIENT/'Support64/HeroesSwitcher_x64.exe'))
            self.assertFalse(copy.samefile(source))
            self.assertEqual(copy.read_bytes(),raw)
            self.assertEqual(source.read_bytes(),raw)
            self.assertTrue(locale_cn.configured(variables))
        self.assertEqual(runner.run.call_count,2)

if __name__=='__main__':unittest.main()
