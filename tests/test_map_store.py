"""隔离测试归档、断点和损坏响应，不联网。"""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from zplayer import map_store as m

class MapTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder=Path(tmp.name)
        self.enterContext(patch.object(m,'STORE',folder/'store'))
        self.enterContext(patch.object(m,'CACHE',folder/'cache'))
        self.enterContext(patch.object(m.time,'sleep'))
        self.raw=b'content'
        self.key=hashlib.sha256(self.raw).hexdigest()
        self.dst=m.object_path(self.key)
        self.dst.parent.mkdir(parents=True)

    def test_resume_and_fallback(self):
        part=self.dst.with_suffix('.part')
        part.write_bytes(self.raw[:2])
        hosts=[]
        def run(cmd,**kwargs):
            hosts.append(cmd[-1])
            self.assertIn('-C',cmd)
            if len(hosts)==1:return SimpleNamespace(returncode=28,stdout=b'000')
            with part.open('ab') as f:f.write(self.raw[2:])
            return SimpleNamespace(returncode=0,stdout=b'206')
        with patch.object(m.subprocess,'run',side_effect=run):m.fetch(self.key)
        self.assertNotEqual(*hosts)
        self.assertEqual(self.dst.read_bytes(),self.raw)

    def test_bad_content(self):
        def run(*args,**kwargs):
            self.dst.with_suffix('.part').write_bytes(b'invalid')
            return SimpleNamespace(returncode=0,stdout=b'200')
        with patch.object(m.subprocess,'run',side_effect=run) as curl:
            with self.assertRaises(OSError):m.fetch(self.key)
            self.assertEqual(curl.call_count,6)
        self.assertFalse(self.dst.exists())

    def test_duplicate_and_report(self):
        path=m.object_path(self.key,m.CACHE)
        path.parent.mkdir(parents=True)
        path.write_bytes(self.raw)
        data=dict(keys=[self.key],replays=[dict(build=b,keys=[self.key]) for b in ['1','2']])
        m.save(m.STORE/'manifest.json',data)
        with patch.object(m,'manifest',return_value=data),patch.object(m,'fetch') as fetch:
            self.assertEqual(m.archive(True),0)
            fetch.assert_not_called()
        report=json.loads((m.STORE/'integrity.json').read_text('utf8'))
        self.assertEqual((report['complete'],report['verified'],report['ready']),(True,1,2))
        self.assertEqual(path.read_bytes(),self.raw)
        self.assertEqual(m.digest(self.dst),self.key)

    def test_real_manifest(self):
        plan=m.manifest()
        self.assertEqual((len(plan['replays']),len(set(plan['keys']))),(184,191))
        self.assertEqual(len({r['build'] for r in plan['replays']}),31)
        for row in plan['replays']:
            self.assertEqual([h[16:] for h in row['handles']],row['keys'])
