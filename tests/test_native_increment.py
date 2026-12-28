"""原生增量的索引、幂等性和事务回滚测试。只写临时目录。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools/diagnostics'),str(ROOT/'tools/recovery')]
import native_increment as inc
from storage import pack


class Increment(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab=Path(tmp.name).resolve()
        self.data=self.lab/'client/HeroesData/data'
        self.enterContext(patch.multiple(inc,lab=self.lab,data=self.data,
                        pending=self.lab/'pending.json',current=self.lab/'current.json'))

    def test_offsets(self):
        pack(self.data,{'11'*16:b'old'})
        for f in self.data.glob('*.idx'):
            with f.open('ab') as h:
                h.truncate(2097152)
        prior=inc.indexes()
        old=next(row for bucket in prior for row in bucket)
        dest=self.lab/'next'
        pack(dest,{'22'*16:b'append'},first_volume=1,existing=prior)
        merged=b''.join(p.read_bytes() for p in dest.glob('*.idx'))
        self.assertIn(old,merged)
        self.assertIn(bytes.fromhex('22'*9)+(1<<30).to_bytes(5,'big')+(36).to_bytes(4,'little'),merged)
        self.assertEqual((dest/'data.001').read_bytes()[30:],b'append')
        self.assertFalse((dest/'data.000').exists())
        self.assertEqual((self.data/'data.000').read_bytes()[30:],b'old')

    def test_rollback_interruptions(self):
        for step in range(4):
            job=self.lab/str(step)
            rel=f'idx-{step}'
            extra=f'vol-{step}'
            inc.put(self.lab/rel,b'original')
            inc.put(job/'new'/rel,b'new')
            inc.put(job/'new'/extra,b'vol')
            inc.write(job/'moves.json',[rel,extra])
            inc.write(inc.pending,job.name)
            if step>=1:
                inc.move(self.lab/rel,job/'old'/rel)
            if step>=2:
                inc.move(job/'new'/rel,self.lab/rel)
            if step>=3:
                inc.move(job/'new'/extra,self.lab/extra)
            with patch.object(inc,'ensure_idle'),patch.object(inc,'validate'),patch.object(inc,'state'):
                inc.restore(job)
            self.assertEqual((self.lab/rel).read_bytes(),b'original')
            self.assertEqual((job/'new'/extra).read_bytes(),b'vol')
            self.assertFalse((self.lab/extra).exists())
            self.assertFalse(inc.pending.exists())

    def test_batch_union(self):
        import hashlib,struct
        # 第一个对象已经入卷，第二个由两个新版本共同引用。
        raw=b''.join(struct.pack('>16sQ16sI16sQB',bytes([i])*16,mask,bytes([i+5])*16,10,b'',0,0)
                     for i,mask in enumerate([7,6,2,4],1))
        specs={b:dict(bit=1<<i,planned=3,root=b,engine=b) for i,b in enumerate('123')}
        inc.put(self.lab/'verification.bin',raw)
        inc.write(self.lab/'verification-plan.json',dict(versions=specs,sha256=hashlib.sha256(raw).hexdigest()))
        for b in '23':
            inc.write(self.lab/f'library/{b}-integrity.json',dict(complete=True,verified=3,root=b,engine=b))
        with patch.multiple(inc,reports=self.lab,home=self.lab):
            versions,missing=inc.union(['2','3'],dict(versions=['1']))
            self.assertEqual(set(versions),{'2','3'})
            self.assertEqual(set(missing),{bytes([i])*16 for i in (2,3,4)})
            self.assertEqual(len(inc.union(['2'],dict(versions=['1']))[1]),2)

    def test_repeat(self):
        with patch.object(inc,'state',return_value={'versions':['81700']}),patch.object(inc,'validate'),patch.object(inc,'union') as plan:
            self.assertIsNone(inc.prepare('81700'))
            plan.assert_not_called()

    def test_no_overwrite(self):
        inc.put(self.lab/'original',b'old')
        inc.put(self.lab/'new',b'new')
        with self.assertRaises(ValueError):
            inc.move(self.lab/'new',self.lab/'original')
        self.assertEqual((self.lab/'original').read_bytes(),b'old')


if __name__=='__main__':
    unittest.main()
