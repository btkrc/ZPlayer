"""本机集成测试。只用临时库保存测试备注，原始录像只读。"""
import sys,unittest,tempfile,hashlib,shutil
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from zplayer import database as db,assets,casc,locale_cn,replays,progress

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
        self.assertEqual(len(records),31)
        for build,r in records.items():
            self.assertTrue(r['complete'])
            self.assertEqual(r['verified'],r['planned'])
            self.assertEqual(r['pending']+r['missing']+r['corrupt'],0)
            self.assertEqual(r['engineState'],'valid')
            if build!='77692':
                self.assertEqual(casc.load(ROOT/'library'/f'{build}-integrity.json'),r)
        versions=casc.inventory([dict(build=b,root=r['root'],version=b) for b,r in records.items()])
        for build,v in versions.items():
            installed=build in casc.native_state()['versions']
            self.assertEqual(v['state'],('可播放' if v['ready'] else '待播放验证') if installed else '待组装')
            self.assertEqual(v['installed'],installed)
            self.assertTrue(v['canLaunch'])
            self.assertNotIn('playtest',v)
        self.assertTrue(versions['77692']['installed'])
        self.assertFalse(versions['77692']['managed'])
        self.assertTrue(all(v['shared']=='100.00%' for v in versions.values()))

    def test_real_library(self):
        games,n=db.index(ROOT/'replay')
        self.assertEqual(len(games),184)
        self.assertEqual(db.index(ROOT/'replay')[1],0)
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
        self.assertEqual(len(progress.snapshot()),30)

    def test_cmd_files(self):
        for p in [*ROOT.glob('*.cmd'),*(ROOT/'tools').rglob('*.cmd')]:
            b=p.read_bytes()
            self.assertTrue(b.isascii() and not b.startswith(b'\xef\xbb\xbf'))
            self.assertNotIn(b'\n',b.replace(b'\r\n',b''))

    def test_launcher(self):
        sys.path.insert(0,str(ROOT/'tools/recovery'))
        import offline
        with patch('zplayer.playback.game_running',return_value=False),patch('zplayer.playback.wait_for_exit'),patch.object(offline.subprocess,'run') as run,patch('zplayer.locale_cn.apply_cn') as cn:
            run.return_value.returncode=0
            for n in [0,1]:
                f=ROOT/f'samples/{n}.StormReplay'
                self.assertEqual(offline.run(f,False),0)
                cmd=run.call_args.args[0]
                self.assertEqual(cmd[-1],'-offline')
                self.assertNotEqual(Path(cmd[1]),f)
                self.assertEqual(Path(cmd[1]).read_bytes(),f.read_bytes())
            self.assertEqual(cn.call_count,2)
if __name__=='__main__':unittest.main()
