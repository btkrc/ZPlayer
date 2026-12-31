"""本机只读录像测试。部署、清理与故障模拟全部使用临时目录。"""
import sys,json,tempfile,hashlib,sqlite3,unittest,io,threading
from pathlib import Path
from unittest.mock import patch,Mock
from contextlib import closing,nullcontext
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tools/recovery')]
from zplayer import client_job,casc,playback,map_store
import client,assemble,download

class Client(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base=Path(t.name).resolve()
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
            client._assemble_locked('86938',Mock())
            prep.assert_called_once()

    def test_map_conflict(self):
        game=client.replay_info(self.real(),'65006')
        key=game['handles'][0][16:]
        path=map_store.object_path(key,casc.SHARED)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'bad')
        with self.assertRaises(ValueError):casc.maps(game,True)
        self.assertEqual(path.read_bytes(),b'bad')

    def test_reject_corrupt_object(self):
        p=self.base/'bad.pack'
        p.write_bytes(b'not BLTE')
        with patch.object(assemble,'home',self.base):
            with self.assertRaises(ValueError):assemble.read_group([(bytes(16),bytes(16),p.name,0,8)])

    def test_resume_verify_and_pack(self):
        """用本地响应模拟断点续传、坏包换源、入库及组装器回读。"""
        lib=self.base/'library'
        stop=threading.Event()
        self.enterContext(patch.multiple(download,home=self.base,lib=lib,packs=lib/'packs',
                                         received=0,stop=stop))
        self.enterContext(patch.object(stop,'wait',return_value=False))
        db=self.enterContext(closing(download.connect()))
        raw=b'BLTE'+bytes(4)+b'Ntest'
        c,e=hashlib.md5(b'test').digest(),hashlib.md5(raw).digest()
        row=('ab'*16,100,len(raw),c,e)
        job,=download.split([row],set())
        download.partial(job).write_bytes(raw[:4])
        self.assertEqual(download.remaining(job),len(raw)-4)
        requests=[]
        def response(cmd,**kwargs):
            span=cmd[cmd.index('--range')+1]
            requests.append((cmd[-1],span))
            data=raw[4:-1]+b'X' if len(requests)==1 else raw
            header=f'HTTP/1.1 206 Partial Content\r\nContent-Range: bytes {span}/200\r\n\r\n'
            proc=Mock(stdout=io.BytesIO(header.encode()+data))
            proc.wait.return_value=proc.poll.return_value=0
            return nullcontext(proc)
        with patch.object(download.subprocess,'Popen',side_effect=response):
            path=download.download(job)
        self.assertEqual([span for _,span in requests],['104-112','100-112'])
        self.assertNotEqual(requests[0][0],requests[1][0])
        download.commit(db,path,job)
        rows=list(db.execute('select ckey,ekey,pack,pos,size from objects'))
        self.assertEqual(list(assemble.verified(rows,base=self.base)),[(c,e,raw)])
        self.assertFalse(download.split([row],download.audit(db,[row])))

    def test_invalid_job(self):
        for b in ['../65006','65006.work','0','']:
            with self.assertRaises(ValueError):client_job.validate(b)

    def test_error_snapshot(self):
        with self.assertRaises(ValueError):
            with client_job.run('65006','play') as job:
                job.update('写入',40)
                raise ValueError('测试中断')
        state=client_job.snapshots()['65006']
        self.assertFalse(state['running'])
        self.assertEqual(state['error'],'测试中断')
        self.assertEqual(state['percent'],40)
