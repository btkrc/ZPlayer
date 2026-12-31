"""使用合成小包验证离线恢复、路径约束和原生归档写入。"""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools/recovery'),str(ROOT/'src')]
import restore_native as restore


class Runtime(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()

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
