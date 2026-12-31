"""隔离测试有效记录跨版本复用、变更失效与状态分派。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib,json,sqlite3,sys,unittest
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'tools/recovery'),str(root/'src')]
import ledger
from zplayer import integrity,casc

class Evidence(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.enterContext(patch.object(ledger,'home',self.base))
        self.enterContext(patch.multiple(casc,NATIVE=self.base,CLIENT=self.base,DATA=self.base))
        self.enterContext(patch.object(casc.locale_cn,'configured',return_value=False))
        folder=self.base/'library'
        folder.mkdir()
        self.file=folder/'test.pack'
        raw=b'abc'
        self.data=b'BLTE'+bytes(4)+b'N'+raw
        self.file.write_bytes(self.data)
        self.c=hashlib.md5(raw).digest()
        self.e=hashlib.md5(self.data).digest()
        self.db=sqlite3.connect(folder/'objects.sqlite')
        self.addCleanup(self.db.close)
        self.db.execute('create table objects(ckey blob primary key,ekey blob,pack text,pos integer,size integer)')
        ledger.schema(self.db)
        self.db.execute("insert into verification values(?,3,?,NULL,0,?,'missing',0,'')",(self.c,self.e,len(self.data)))
        self.db.execute("insert into objects values(?,?,'library/test.pack',0,?)",(self.c,self.e,len(self.data)))
        self.meta=dict(versions={str(i):dict(bit=i,planned=1,engine=self.c.hex(),root='root') for i in (1,2)},sha256='test')
        self.verify= self.enterContext(patch.object(ledger,'verify_one',wraps=ledger.verify_one))

    def run_check(self,bits):
        ledger.invalidate(self.db)
        ledger.supplement(self.db,bits,10)
        records=ledger.summarize(self.db,self.meta)
        self.db.execute('insert or replace into verification_meta values(1,?,?)',('test',json.dumps(records)))
        self.db.commit()
        return records

    def test_shared(self):
        self.assertTrue(self.run_check(1)['2']['complete'])
        self.run_check(2)
        self.assertEqual(self.verify.call_count,1)
        self.file.write_bytes(self.data[:-1]+b'x')
        self.assertIn('pending',integrity.status(self.base)[1]['1'])
        result=self.run_check(2)
        self.assertEqual(result['1']['corrupt'],1)
        self.assertEqual(integrity.stage(result['1'],[],'root',self.c.hex()),'异常')
        self.assertEqual(self.verify.call_count,2)
        self.file.write_bytes(self.data)
        self.assertTrue(self.run_check(1)['2']['complete'])

    def test_missing_and_index_change(self):
        self.run_check(1)
        self.file.unlink()
        self.assertIn('missing',integrity.status(self.base)[1]['2'])
        self.assertEqual(self.run_check(2)['1']['missing'],1)
        self.file.write_bytes(self.data)
        self.assertTrue(self.run_check(2)['1']['complete'])
        self.db.execute('update objects set pos=1')
        self.db.commit()
        self.assertIn('pending',integrity.status(self.base)[1]['2'])
        self.assertEqual(self.run_check(1)['2']['corrupt'],1)
        self.db.execute('delete from objects')
        self.db.commit()
        self.assertEqual(self.run_check(2)['1']['missing'],1)

    def test_report_refresh(self):
        r=self.run_check(1)['1']
        path=self.base/'library/1-integrity.json'
        sample=[dict(build='1',version='1',root='root')]
        with patch.object(casc,'ROOT',self.base),patch.object(casc,'REPORTS',self.base),patch.object(casc,'native_size',return_value=100):
            (self.base/'engines.json').write_text(json.dumps({'1':{'ckey':self.c.hex()}}))
            old=casc.snapshot()
            self.assertEqual(casc.inventory(sample,old,marks={})['1']['state'],'待校验')
            path.write_text(json.dumps(r))
            current=casc.snapshot()
            self.assertNotEqual(current,old)
            self.assertEqual(casc.inventory(sample,current,marks={})['1']['state'],'待组装')
            self.enterContext(patch.object(casc,'native_state',return_value={'versions':['1']}))
            self.assertEqual(casc.inventory(sample,current,marks={})['1']['state'],'异常')
            (self.base/'verification-plan.json').write_text(json.dumps({'versions':{'1':r}}))
            (self.base/'scan.json').write_text(json.dumps({'builds':{'1':{'version':'1','variants':[{'root':'root'}]}}}))
            (self.base/'1.info').write_text('header\n'+'|'*11+'1')
            exe=self.base/'Versions/Base1/HeroesOfTheStorm_x64.exe'
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b'abc')
            with patch.object(casc,'client_instance',return_value='shared'):
                item=casc.inventory(sample,current,marks={})['1']
                self.assertEqual(item['state'],'待播放验证')
                self.assertTrue(item['canLaunch'])
                self.assertFalse(item['ready'])

    def test_wrong_identity(self):
        r=self.run_check(1)['1']
        self.assertEqual(integrity.stage(r,[],'other',self.c.hex()),'待校验')
        self.db.execute('update objects set ekey=?',(bytes(16),))
        self.assertEqual(self.run_check(2)['1']['corrupt'],1)
