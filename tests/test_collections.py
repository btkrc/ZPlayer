"""在临时索引中检查旧星标迁移和多收藏夹关系。"""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from zplayer import database as db


class Collections(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(db,DATA=self.root,DB=self.root/'index.sqlite'))
        self.replay=self.root/'原始.StormReplay'
        self.replay.write_bytes(b'replay')
        self.path=str(self.replay)

    def test_empty_and_validation(self):
        self.assertEqual(db.collections(),([dict(id=1,name='默认收藏')],{}))
        for action,name in [('create',' '),('create','默认收藏'),('rename','x'*41)]:
            with self.assertRaises(ValueError):
                db.edit_collection(action,1,name)
        db.edit_collection('rename',1,'比赛')
        self.assertEqual(db.collections()[0],[dict(id=1,name='比赛')])
        db.edit_collection('delete',1)
        self.assertEqual(db.collections(),([],{}))
        with self.assertRaises(sqlite3.IntegrityError):
            db.edit_collection('create',0,'回滚','不存在')
        self.assertEqual(db.collections(),([],{}))
        db.edit_collection('create',name='新收藏')
        self.assertEqual(db.collections()[0],[dict(id=2,name='新收藏')])

    def test_migration_and_membership(self):
        with closing(sqlite3.connect(db.DB)) as con,con:
            con.execute('create table games(path text primary key,star integer,note text)')
            con.executemany('insert into games values(?,?,?)',[(self.path,1,'备注'),('b',0,'')])
        self.assertEqual(db.collections()[1],{self.path:[1]})
        db.edit_collection('create',0,'复盘',self.path)
        db.edit_collection('add',2,path=self.path)
        self.assertCountEqual(db.collections()[1][self.path],[1,2])
        db.edit_collection('delete',1)
        db.edit_collection('rename',2,'精彩')
        self.assertEqual(db.collections()[1],{self.path:[2]})
        with closing(db.connect()) as con:
            self.assertEqual(con.execute('select sum(star) from games').fetchone()[0],1)
        db.edit_collection('delete',2)
        self.assertEqual(db.collections(),([],{}))
        with closing(db.connect()) as con:
            self.assertEqual(tuple(con.execute('select star,note from games where path=?',(self.path,)).fetchone()),(0,'备注'))
        self.assertEqual(self.replay.read_bytes(),b'replay')

    def test_order_survives_reopening_and_edits(self):
        with closing(db.connect()) as con,con:
            con.execute("insert into games(path,note) values(?,'备注')",(self.path,))
        for name in ('精彩','复盘'):
            db.edit_collection('create',name=name,path=self.path)
        def order():
            return [f['id'] for f in db.collections()[0]]
        self.assertEqual(order(),[1,2,3])
        db.move_collection(3,1)
        self.assertEqual(order(),[3,1,2])
        db.move_collection(1,0)
        db.edit_collection('rename',3,'已复盘')
        self.assertEqual(order(),[3,2,1])
        self.assertCountEqual(db.collections()[1][self.path],[2,3])
        db.edit_collection('delete',2)
        db.edit_collection('create',name='新夹')
        for args in [(-1,1),(1,-1),(3,2)]:
            with self.assertRaises(ValueError):
                db.move_collection(*args)
        self.assertEqual(order(),[3,1,4])
        self.assertEqual(db.collections()[1],{self.path:[3]})
        with closing(db.connect()) as con:
            self.assertEqual(tuple(con.execute('select star,note from games').fetchone()),(1,'备注'))
