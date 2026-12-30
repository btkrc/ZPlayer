"""只用临时目录验证版本追加、共享分卷压实和失败恢复。"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools/diagnostics'),str(ROOT/'tools/recovery'),str(ROOT/'src')]
import native_increment as n
import native_uninstall as remove
import dual_casc
import verification_plan as vp


class NativeRemoval(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        client=self.root/'client'
        data=client/'HeroesData/data'
        self.enterContext(patch.multiple(n,lab=self.root,client=client,data=data,reports=self.root,
            active=client/'.build.info',current=self.root/'current.json',pending=self.root/'pending.json',
            history=self.root/'increments',ensure_idle=lambda:None))
        self.enterContext(patch.object(dual_casc,'data',data))
        self.keys=[bytes([i])*16 for i in (1,2,3)]
        plan=b''.join(vp.fmt.pack(k,mask,k,4,k,0,1) for k,mask in zip(self.keys,[1,2,3]))
        n.put(self.root/'verification.bin',plan)
        versions={}
        for i,b in enumerate(['70000','80000']):
            n.put(self.root/(b+'.info'),b.encode())
            n.put(client/f'Versions/Base{b}/HeroesOfTheStorm_x64.exe',b.encode())
            versions[b]=dict(bit=1<<i,engine=n.md(b.encode()))
        n.put(n.active,b'80000')
        n.write(self.root/'verification-plan.json',dict(versions=versions,sha256=hashlib.sha256(plan).hexdigest()))
        n.pack(data,{k.hex():b'test' for k in self.keys})
        for f in data.glob('*.idx'):
            with f.open('ab') as stream:stream.truncate(2097152)
        n.write(n.current,dict(versions=list(versions),files=n.snapshot(),generation='old'))

    def test_commit(self):
        token,size,*_=remove.estimate('80000')
        self.assertEqual(size,39)
        with patch.object(n,'audit'):
            remove.uninstall('80000',token,lambda *_:None)
        n.validate(n.state())
        self.assertEqual(n.state()['versions'],['70000'])
        self.assertEqual((n.data/'data.000').stat().st_size,68)
        self.assertEqual({r[:9] for bucket in n.indexes() for r in bucket},{self.keys[i][:9] for i in [0,2]})
        self.assertEqual(n.active.read_bytes(),b'70000')

    def test_rollback(self):
        token,*_=remove.estimate('70000')
        before=n.state()
        with self.assertRaises(ValueError):
            remove.uninstall('70000','wrong',lambda *_:None)
        with patch.object(n,'audit',side_effect=[3,ValueError('测试中断')]),self.assertRaisesRegex(ValueError,'测试中断'):
            remove.uninstall('70000',token,lambda *_:None)
        self.assertEqual(n.state(),before)
        n.validate(before)
        self.assertFalse(n.pending.exists())

    def test_append(self):
        meta=n.load(self.root/'verification-plan.json')
        self.assertEqual(vp.append_bit(meta['versions']),4)
        with self.assertRaises(ValueError):
            vp.append_bit({'a':dict(bit=2),'b':dict(bit=2)})
        with self.assertRaises(ValueError):
            vp.append_bit({'a':dict(bit=1<<62)})
        raw=(self.root/'verification-plan.json').read_bytes()
        n.put(self.root/'base.json',raw)
        keys=self.keys[2]
        digest=lambda data:hashlib.sha256(data).hexdigest()
        spec=dict(bit=4,planned=1)
        info=json.dumps(dict(build='60000',parent=digest(raw),spec=spec,
            **{'refs.bin':digest(keys),'added.bin':digest(b'')})).encode()
        directory=self.root/digest(info)
        n.put(directory/'meta.json',info)
        n.put(directory/'refs.bin',keys)
        n.put(directory/'added.bin',b'')
        meta['versions']['60000']=spec
        meta['layers']=[directory.name]
        self.assertEqual([r[1] for r in vp.records(self.root,meta)],[1,2,7])
        (directory/'refs.bin').write_bytes(self.keys[1])
        with self.assertRaises(ValueError):list(vp.records(self.root,meta))
