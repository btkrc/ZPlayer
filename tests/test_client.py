"""本机只读录像测试。部署、清理与故障模拟全部使用临时目录。"""
import sys,json,tempfile,hashlib,sqlite3,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tools/recovery')]
from zplayer import client_job,casc,playback,map_store
import client,assemble

class Client(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base=Path(t.name).resolve()
        self.enterContext(patch.object(client_job,'CLIENTS',self.base/'clients'))
        self.enterContext(patch.object(client_job,'JOBS',self.base/'jobs'))
        self.enterContext(patch.object(casc,'SHARED',self.base/'cache'))
        self.enterContext(patch.object(playback,'ensure_idle'))

    def real(self):
        with closing(sqlite3.connect((ROOT/'runtime/zplayer.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
            return next(Path(path) for path,raw in db.execute("select path,payload from games where error=''")
                        if json.loads(raw)['build']==65006)

    def test_play_on_demand_and_reuse(self):
        source=self.real()
        raw=source.read_bytes()
        version={'versions':[]}
        with patch.object(client.native,'state',return_value=version),patch.object(client.native,'validate'), \
             patch.object(client,'assemble',side_effect=lambda b,j:version['versions'].append(b)) as build, \
             patch.object(client.native_replay,'replay') as launch,patch('zplayer.locale_cn.apply_cn'):
            for _ in range(2):client.play('65006',source,Mock())
            build.assert_called_once()
            self.assertEqual(launch.call_count,2)
            launch.assert_called_with(source,True,unittest.mock.ANY)
            self.assertEqual(source.read_bytes(),raw)
            with self.assertRaises(ValueError):client.replay_info(source,'81700')

    def test_no_dirty_flags(self):
        from zplayer import integrity
        report=casc.load(ROOT/'library/86938-integrity.json')
        with patch.object(integrity,'status',return_value=({'86938':report},{})),patch.object(client.native,'prepare',return_value=None) as prep:
            client.assemble('86938',Mock())
            prep.assert_called_once()

    def test_map_conflict(self):
        game=client.replay_info(self.real(),'65006')
        key=game['handles'][0][16:]
        path=map_store.object_path(key,casc.SHARED)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'bad')
        with self.assertRaises(ValueError):casc.maps(game,True)
        self.assertEqual(path.read_bytes(),b'bad')

    def client_folder(self):
        p=client_job.CLIENTS/'65006'
        files=['.build.info','storage-check.json','engine.sha256','Versions/Base65006/HeroesOfTheStorm_x64.exe','HeroesData/data/data.000']
        for name in files:
            (p/name).parent.mkdir(parents=True,exist_ok=True)
            (p/name).write_bytes(b'test')
        root=casc.load(ROOT/'library/65006-integrity.json')['root']
        (p/'.zplayer.json').write_text(json.dumps(dict(build='65006',root=root,files=files)))
        return p

    def test_cleanup_guards(self):
        p=self.client_folder()
        for b in ['77692','../65006','65006.work','0','']:
            with self.assertRaises(ValueError):client.clean(b,Mock())
        extra=p/'original.StormReplay'
        extra.write_bytes(b'keep')
        with self.assertRaises(ValueError):client.clean('65006',Mock())
        self.assertTrue((p/'engine.sha256').is_file())
        self.assertEqual(extra.read_bytes(),b'keep')

    def test_cleanup(self):
        p=self.client_folder()
        (p/'HeroesData/data/shmem').write_bytes(b'cache')
        outside=self.base/'original.StormReplay'
        outside.write_bytes(b'keep')
        client.clean('65006',Mock())
        self.assertFalse(p.exists())
        self.assertEqual(outside.read_bytes(),b'keep')

    def test_reject_corrupt_object(self):
        p=self.base/'bad.pack'
        p.write_bytes(b'not BLTE')
        with patch.object(assemble,'home',self.base):
            with self.assertRaises(ValueError):assemble.read_group([(bytes(16),bytes(16),p.name,0,8)])

    def test_error_snapshot(self):
        with self.assertRaises(ValueError):
            with client_job.run('65006','play') as job:
                job.update('写入',40)
                raise ValueError('测试中断')
        state=client_job.snapshots()['65006']
        self.assertFalse(state['running'])
        self.assertEqual(state['error'],'测试中断')
        self.assertEqual(state['percent'],40)
