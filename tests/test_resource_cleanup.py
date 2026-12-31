"""隔离的真实 SQLite、BLTE 下载包、引用计划及清理事务。"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools/recovery'),str(ROOT/'src')]
import resource_cleanup as clean
import download
import ledger
import registry_import
import registration as reg
import verification_plan as plan
from zplayer import integrity,casc


class ResourceCleanup(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.lib=self.home/'library'
        self.packs=self.lib/'packs'
        self.packs.mkdir(parents=True)
        self.reports=self.home/'runtime/reports'
        self.reports.mkdir(parents=True)
        binary=self.reports/'verification.bin'
        self.old=dict(versions=[],generation='test')
        for module in (clean,ledger,reg):
            self.enterContext(patch.multiple(module,home=self.home,lib=self.lib,reports=self.reports))
        self.enterContext(patch.object(ledger,'plan',binary))
        self.enterContext(patch.object(plan,'reports',self.reports))
        self.enterContext(patch.object(registry_import,'home',self.home))
        self.enterContext(patch.multiple(download,home=self.home,packs=self.packs,lib=self.lib))
        self.enterContext(patch.multiple(clean.native,home=self.home,reports=self.reports,
            state=lambda:self.old,validate=lambda _:None,ensure_idle=lambda:None,pending=self.home/'pending'))
        self.enterContext(patch.object(casc.locale_cn,'configured',return_value=False))
        self.enterContext(patch.multiple(casc,ROOT=self.home,DATA=self.home/'runtime',REPORTS=self.reports,native_state=lambda:self.old,
            native_size=lambda _:100))
        self.db=self.enterContext(closing(sqlite3.connect(self.lib/'objects.sqlite')))
        self.db.execute('create table objects(ckey blob primary key,ekey blob,pack text,pos integer,size integer) without rowid')
        ledger.schema(self.db)
        self.keys=[]
        self.raw={}
        self.orig=[]
        # 第一个包混合独占、共享及另一版本独占对象，第二个包可整包回收。
        records=[]
        for group in ((1,3,2),(1,)):
            rows=[]
            buf=b''
            for mask in group:
                raw=str(len(records)).encode()
                k=hashlib.md5(raw).digest()
                data=b'BLTE'+bytes(4)+b'N'+raw
                e=hashlib.md5(data).digest()
                self.keys.append(k)
                self.raw[k]=data
                rows.append(('',len(buf),len(data),k,e))
                records.append(plan.fmt.pack(k,mask,e,len(data),e,0,1))
                buf+=data
            p=self.packs/(download.md(b''.join(r[3] for r in rows))+'.pack')
            self.orig.append(p)
            p.write_bytes(buf)
            download.record(self.db,p,0,rows)
            self.db.executemany("insert into verification values(?,?,?,?,?,?,'valid',123,'original')",
                ((k,mask,e,p.relative_to(self.home).as_posix(),o,n) for mask,(_,o,n,k,e) in zip(group,rows)))
            self.db.execute('insert into verification_packages values(?,?,?)',
                (p.relative_to(self.home).as_posix(),integrity.signature(p),3 if len(group)>1 else 1))
        binary.write_bytes(b''.join(records))
        download.save(self.reports/'roots.json',{'77692':{'a':['e']},'98858':{'b':['f']}})
        download.save(self.reports/'engines.json',{'77692':dict(ckey=self.keys[0].hex()),'98858':dict(ckey=self.keys[2].hex())})
        versions=plan.targets()
        versions['77692']['planned']=3
        versions['98858']['planned']=2
        self.meta=dict(versions=versions,sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
        download.save(self.reports/'verification-plan.json',self.meta)
        download.save(self.reports/'scan.json',dict(builds={
            b:dict(version=b,variants=[dict(root=v['root'])]) for b,v in versions.items()}))
        self.before=ledger.summarize(self.db,self.meta)
        self.db.execute('insert into verification_meta values(1,?,?)',(self.meta['sha256'],json.dumps(self.before)))
        self.db.commit()
        ledger.publish(self.db,self.meta,self.before,0)
        download.save(self.lib/'77692-integrity.json',self.before['77692'])

    def item(self,b):
        records,dirty=integrity.status(self.home)
        games=[dict(build=b,version=b,root=records[b]['root'])]
        return casc.inventory(games,(records,dirty,()),{})[b]

    def purge(self,b,token=None):
        clean.cleanup(b,token or clean.cleanup(b)[0],lambda *_:None)

    def test_purge_and_restore(self):
        b='77692'
        baseline=(self.lib/'77692-integrity.json').read_bytes()
        self.assertTrue(self.item(b)['canClean'])
        token,size,count=clean.cleanup(b)
        self.assertEqual((size,count),(20,2))
        self.assertEqual(ledger.read_summary(self.db),self.before)
        self.purge(b,token)
        self.assertFalse(any(p.exists() for p in self.orig))
        self.assertEqual((self.lib/'77692-integrity.json').read_bytes(),baseline)
        report=ledger.read_summary(self.db)
        self.assertEqual(report,ledger.read(self.reports/'verification-summary.json')['versions'])
        self.assertTrue(report[b]['cleaned'])
        self.assertEqual(report[b]['engineState'],'missing')
        self.assertEqual(self.item(b)['state'],'缺少资源')
        self.assertFalse(self.item(b)['canClean'])
        self.assertEqual(self.item(b)['shared'],'33.33%')
        self.assertEqual(self.item('98858')['state'],'待组装')
        self.assertFalse(integrity.status(self.home)[1])
        self.assertEqual(self.db.execute('select count(*) from objects').fetchone(),(2,))
        for k,e,p,o,n in self.db.execute('select * from objects'):
            download.verify_one((self.home/p).read_bytes(),('',o,n,k,e),0)
            self.assertEqual(self.db.execute('select checked_ns,source from verification where ckey=?',(k,)).fetchone(),(123,'original'))
        # 只用本地构造的响应，走下载器实际入包、账本补验及组装器差集。
        jobs=ledger.missing_jobs(self.db,1,self.meta['sha256'])
        self.assertEqual(len(jobs),2)
        for job in jobs:
            part=download.partial(job)
            part.write_bytes(self.raw[job[3][0][3]])
            download.commit(self.db,part,job)
        ledger.invalidate(self.db)
        self.assertEqual(ledger.supplement(self.db,1,2),2)
        result=ledger.summarize(self.db,self.meta)
        self.db.execute('update verification_meta set summary=?',(json.dumps(result),))
        self.db.commit()
        ledger.publish(self.db,self.meta,result,2)
        self.assertEqual(self.item(b)['state'],'待组装')
        self.assertTrue(self.item(b)['canClean'])
        with patch.object(integrity,'status',return_value=integrity.status(self.home)):
            _,additions=clean.native.union([b],dict(versions=['98858']))
        self.assertEqual(set(additions),{self.keys[0],self.keys[3]})

    def test_unassembled_references_and_second_cleanup(self):
        self.purge('98858')
        self.assertEqual(self.item('77692')['state'],'待组装')
        self.assertFalse(self.item('98858')['canClean'])
        self.purge('77692')
        self.assertEqual(self.db.execute('select ckey from objects').fetchall(),[(self.keys[1],)])
        with self.assertRaisesRegex(ValueError,'没有可安全'):
            clean.cleanup('98858')

    def test_confirmation_and_guards(self):
        token=clean.cleanup('98858')[0]
        self.old['generation']='other'
        with self.assertRaisesRegex(ValueError,'状态已改变'):
            self.purge('98858',token)
        self.old['versions']=['98858']
        with self.assertRaisesRegex(ValueError,'状态已改变'):
            clean.cleanup('98858')
        self.old['versions']=[]
        self.db.execute('update verification set mask=2 where mask=3')
        self.db.commit()
        with self.assertRaisesRegex(ValueError,'引用计划'):
            clean.cleanup('98858')
        self.db.execute('update verification set mask=3 where ckey=?',(self.keys[1],))
        self.db.commit()
        self.orig[0].write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'已改变'):
            self.purge('98858',token)
        self.assertFalse(self.item('98858')['canClean'])

    def test_rollback_after_publish_error(self):
        paths=[*self.orig,self.reports/'verification-summary.json',self.lib/'98858-integrity.json']
        previous={p:p.read_bytes() for p in paths}
        save=download.save
        def fail(path,value):
            if path==self.reports/'verification-summary.json':
                raise OSError('模拟写入失败')
            save(path,value)
        with patch.object(download,'save',side_effect=fail),self.assertRaisesRegex(OSError,'模拟'):
            self.purge('98858')
        self.assertEqual(ledger.read_summary(self.db),self.before)
        self.assertEqual(set(self.orig),set(self.packs.iterdir()))
        self.assertEqual(previous,{p:p.read_bytes() for p in paths})
        self.assertFalse(integrity.status(self.home)[1])
        self.assertEqual(self.db.execute('select count(*) from objects').fetchone(),(4,))

    def test_locked_pack_blocks_entire_cleanup(self):
        token=clean.cleanup('77692')[0]
        with self.orig[1].open('rb'),self.assertRaisesRegex(ValueError,'正在使用'):
            self.purge('77692',token)
        self.assertEqual(ledger.read_summary(self.db),self.before)
        self.assertEqual(set(self.orig),set(self.packs.iterdir()))
        self.purge('77692',token)

    def test_compaction_failure_preserves_originals(self):
        with patch.object(clean,'verify_compacted',side_effect=ValueError('压实后内容不一致')), \
             self.assertRaisesRegex(ValueError,'压实后'):
            self.purge('98858')
        self.assertEqual(set(self.orig),set(self.packs.iterdir()))
        self.assertEqual(ledger.read_summary(self.db),self.before)
        self.assertFalse(integrity.status(self.home)[1])

    def unregister(self,b):
        reg.change(b,reg.change(b),lambda *_:None)

    def test_unregister_and_reactivate(self):
        for build in ['98858','77692']:
            self.purge(build)
            self.assertTrue(self.item(build)['canUnregister'])
            before=ledger.read_summary(self.db)
            original=self.db.execute('select * from objects order by ckey').fetchall()
            stamp=self.db.execute('select checked_ns,source from verification where ckey=?',(self.keys[1],)).fetchone()
            self.unregister(build)
            active=ledger.read(self.reports/'verification-plan.json')
            self.assertNotIn(build,active['versions'])
            self.assertNotIn(build,ledger.read(self.reports/'scan.json')['builds'])
            self.assertEqual(set(ledger.checked_targets(active)),set(before)-{build})
            self.assertEqual(ledger.read_summary(self.db),{b:v for b,v in before.items() if b!=build})
            bit=before[build]['bit']
            self.assertTrue(all(not m&bit for _,m,*_ in plan.records(self.reports,active)))
            for table in ('verification','verification_packages'):
                self.assertFalse(self.db.execute('select 1 from '+table+' where mask & ?',(bit,)).fetchone())
            self.assertEqual(self.db.execute('select * from objects order by ckey').fetchall(),original)
            self.assertEqual(self.db.execute('select checked_ns,source from verification where ckey=?',(self.keys[1],)).fetchone(),stamp)
            self.assertEqual((self.lib/f'{build}-integrity.json').exists(),build=='77692')
            self.assertNotIn(build,{r['build'] for r in casc.version_rows([])})
            game=dict(build=build,version=build,root=before[build]['root'])
            current=(ledger.read_summary(self.db),{},())
            item=casc.inventory([game],current,{})[build]
            self.assertEqual(item['state'],'未登记')
            self.assertTrue(item['canReactivate'])
            self.assertFalse(item['canLaunch'])
            with patch.object(reg,'scan',return_value=dict(game,root='bad')),self.assertRaises(ValueError):
                reg.change(build,progress=lambda *_:None,replay='sample')
            with patch.object(reg,'scan',return_value=game):
                reg.change(build,progress=lambda *_:None,replay='sample')
            self.assertEqual(ledger.read_summary(self.db),before)
            self.assertEqual(ledger.read(self.reports/'verification-plan.json'),self.meta)
            self.assertEqual(self.item(build)['state'],'缺少资源')
            jobs=ledger.missing_jobs(self.db,bit,self.meta['sha256'])
            self.assertEqual(sum(len(job[3]) for job in jobs),before[build]['missing'])

    def test_unregister_guards(self):
        with self.assertRaises(ValueError):reg.change('98858')
        self.purge('98858')
        token=reg.change('98858')
        self.old['versions']=['98858']
        with self.assertRaises(ValueError):reg.change('98858')
        self.old.update(versions=[],generation='changed')
        with self.assertRaises(ValueError):reg.change('98858',token,lambda *_:None)
        self.db.execute("update verification set source='' where state='missing'")
        self.db.commit()
        self.assertFalse(self.item('98858')['canUnregister'])
        with self.assertRaises(ValueError):reg.change('98858')

    def test_reactivate_download_and_assembly_plan(self):
        b='98858'
        self.purge(b)
        retained=ledger.read_summary(self.db)['77692']
        self.unregister(b)
        with patch.object(reg,'scan',return_value=dict(build=b,version=b,root='b')):
            reg.change(b,progress=lambda *_:None,replay='sample')
        jobs=ledger.missing_jobs(self.db,2,self.meta['sha256'])
        self.assertEqual(len(jobs),1)
        job=jobs[0]
        part=download.partial(job)
        part.write_bytes(self.raw[self.keys[2]])
        download.commit(self.db,part,job)
        ledger.invalidate(self.db)
        self.assertEqual(ledger.supplement(self.db,2,1),1)
        result=ledger.summarize(self.db,self.meta)
        self.assertEqual(result['77692'],retained)
        self.db.execute('update verification_meta set summary=?',(json.dumps(result),))
        self.db.commit()
        ledger.publish(self.db,self.meta,result,1)
        self.assertEqual(self.item(b)['state'],'待组装')
        _,added=reg.native.union([b],dict(versions=['77692']))
        self.assertEqual(set(added),{self.keys[2]})

    def test_unregister_rollback(self):
        self.purge('98858')
        paths=[self.reports/n for n in ('verification-plan.json','scan.json','verification-summary.json')]
        paths.append(self.lib/'98858-integrity.json')
        previous={p:p.read_bytes() for p in paths}
        before=ledger.read_summary(self.db)
        rows=self.db.execute('select * from verification').fetchall()
        save=download.save
        def fail(path,value):
            if path==paths[0]:raise OSError('模拟发布失败')
            save(path,value)
        with patch.object(download,'save',side_effect=fail),self.assertRaises(OSError):
            self.unregister('98858')
        self.assertEqual(before,ledger.read_summary(self.db))
        self.assertEqual(rows,self.db.execute('select * from verification').fetchall())
        self.assertFalse((self.reports/'base.json').exists())
        self.assertEqual(previous,{p:p.read_bytes() for p in paths})
        self.assertTrue(self.item('98858')['canUnregister'])
