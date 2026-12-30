"""模拟发布失败和不匹配的增量引用，仅使用临时数据库及临时清单。"""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools/recovery'), str(ROOT/'src')]
import registry_import as reg
import client


class LocalRegistration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(reg,'home',self.root))
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('create table objects(ckey blob primary key, ekey blob, pack text, pos integer, size integer)')
        reg.ledger.schema(self.db)

    def test_publish_failure(self):
        backup = self.root/'backup'
        backup.mkdir()
        old, new = self.root/'plan.json', self.root/'report.json'
        old.write_bytes(b'original')
        self.db.execute("insert into verification_meta values(1,'a','{}')")
        with self.assertRaises(OSError):
            reg._publish(self.db,{new:{},old:{},self.root/'absent/file.json':{}},backup)
        self.assertFalse(new.exists())
        self.assertEqual(old.read_bytes(),b'original')
        self.assertEqual(self.db.execute('select count(*) from verification_meta').fetchone()[0],0)

    def test_checkpoint_before_immutable_read(self):
        # 保持第二个连接打开，模拟大厅读库导致已提交的登记记录尚在 WAL 中。
        folder = self.root/'library'
        folder.mkdir()
        path = folder/'objects.sqlite'
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        db.execute('pragma journal_mode=wal')
        db.execute('create table marker(id integer)')
        db.execute('insert into marker values(32)')
        db.commit()
        self.assertGreater((folder/'objects.sqlite-wal').stat().st_size,0)
        with patch.object(client,'base',self.root),patch.object(client,'_assemble_locked') as worker:
            client.assemble('98858',None)
            worker.assert_called_once()
        self.assertEqual((folder/'objects.sqlite-wal').stat().st_size,0)
        check = sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
        self.addCleanup(check.close)
        self.assertEqual(check.execute('select id from marker').fetchone(),(32,))

    def test_reuse_and_mismatch(self):
        old = dict(bit=1,planned=1,engine='01',root='a')
        extra = dict(bit=2,planned=2,engine='02',root='b')
        base = dict(versions={'1':old},sha256='original')
        extended = dict(versions={'1':old,'2':extra},sha256='original',layers=['added'])
        for name in ('a','b'):
            (self.root/name).write_bytes(b'abc')
        stamp = lambda name:reg.signature(self.root/name)
        self.db.execute("insert into objects values(x'01',x'11','a',0,3)")
        self.db.execute("insert into verification values(x'01',1,x'11','a',0,3,'valid',123,'original')")
        self.db.execute("insert into verification_packages values('a',?,1)",(stamp('a'),))
        before = reg.ledger.summarize(self.db,base)
        self.db.execute("insert into verification_meta values(1,'original',?)",(json.dumps(before),))
        self.db.commit()
        rows = [(b'\x02',b'\x22','b',0,3)]
        def extend(key):
            plan = [(b'\x01',3,key,3),(b'\x02',2,b'\x22',3)]
            with patch.object(reg,'records',return_value=plan), self.db:
                self.db.execute('begin immediate')
                return reg._extend(self.db,extended,'2',rows,{'b':stamp('b')})
        with self.assertRaisesRegex(ValueError,'账本不一致'):
            extend(b'wrong')
        self.assertEqual(self.db.execute('select count(*) from objects').fetchone()[0],1)
        result = extend(b'\x11')
        self.assertEqual(result['1'],before['1'])
        self.assertEqual(result['2']['verified'],2)
        self.assertEqual(self.db.execute("select mask,checked_ns,source from verification where ckey=x'01'").fetchone(),
                         (3,123,'original'))
