"""用本机录像索引直接测试大厅的搜索框及筛选结果。"""
import json
import os
import sqlite3
import sys
import unittest
from pathlib import Path
from contextlib import closing

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('QT_QUICK_BACKEND','software')
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtCore import QUrl
from zplayer import assets,database
from zplayer.controller import Manager

class Search(unittest.TestCase):
    def test_lobby(self):
        app=QGuiApplication.instance() or QGuiApplication([])
        backend=Manager()
        for timer in (backend.timer,backend.watch):
            timer.stop()
        engine=QQmlApplicationEngine()
        engine.rootContext().setContextProperty('backend',backend)
        engine.rootContext().setContextProperty('art',assets.ART.as_uri()+'/')
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        window=engine.rootObjects()[0]
        games=[]
        with closing(sqlite3.connect(database.DB.as_uri()+'?mode=ro',uri=True)) as db:
            for path,raw,note in db.execute("select path,payload,note from games where error=''"):
                p=Path(path)
                if p.is_relative_to(ROOT/'replay') and p.is_file():
                    games.append(assets.decorate(dict(json.loads(raw),path=path,file=p.name,note=note,star=False,ready=False)))
        self.assertEqual(len(games),184)
        backend.loaded.emit(games,[],str(ROOT/'replay'))

        def search(term):
            window.filterVersion(term)
            rows=window.property('filtered')
            if hasattr(rows,'toVariant'):rows=rows.toVariant()
            paths={g['path'] for g in rows}
            self.assertEqual(len(paths),len(rows))
            return paths

        pair={g['path'] for g in games if any({'古','加尔'} <=
              {p['hero'] for p in g['players'] if p['side']==side} for side in (0,1))}
        self.assertEqual(len(pair),31)
        for term in ('古加尔',"Cho'gall","CHO'GALL"):
            self.assertEqual(search(term),pair)
        for term in ('古','加尔','Cho','Gall','雷诺','天空殿',games[0]['players'][0]['name'],'77692'):
            expected={g['path'] for g in games if term.lower() in g['query']}
            self.assertTrue(expected)
            self.assertEqual(search(term),expected)
        self.assertEqual(search('古加尔 65006'),pair & search('65006'))
        self.assertFalse(window.matchesTerm(dict(query='',players=[dict(code='Cho',side=0),dict(code='Gall',side=1)]),'古加尔'))
        window.close()
        backend.pool.shutdown()
        backend.jobs.shutdown()
