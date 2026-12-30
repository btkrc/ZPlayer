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
from PySide6.QtQuick import QQuickItem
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
        listing=window.findChild(QQuickItem,'replayList')
        sort=window.findChild(QQuickItem,'replaySort')
        def check_rows():
            app.processEvents()
            rows=window.property('filtered')
            if hasattr(rows,'toVariant'):rows=rows.toVariant()
            self.assertEqual(listing.property('count'),len(rows))
            if not rows:
                self.assertEqual(window.property('selectedPath'),'')
                return
            selected=listing.property('currentIndex')
            self.assertEqual(rows[selected]['path'],window.property('selectedPath'))
            top=listing.property('contentY')
            item=listing.property('currentItem')
            self.assertGreaterEqual(item.y(),top-1)
            self.assertLessEqual(item.y()+item.height(),top+listing.height()+1)
            for row in listing.property('contentItem').childItems():
                index=row.property('index')
                if index is None or not row.isVisible():continue
                data=row.property('modelData')
                if hasattr(data,'toVariant'):data=data.toVariant()
                self.assertEqual(data['path'],rows[index]['path'])

        search('')
        listing.setProperty('currentIndex',150)
        path=window.property('selectedPath')
        for key in (1,2,0):
            sort.setProperty('currentIndex',key)
            window.refilter()
            check_rows()
            self.assertEqual(window.property('selectedPath'),path)
        for query in ('67462','__no_results__','','65006',''):
            search(query)
            check_rows()
        # 相同结果不应把手动滚动的位置拉回选中项。
        listing.setProperty('contentY',listing.property('originY')+455)
        offset=listing.property('contentY')
        window.refilter()
        self.assertEqual(listing.property('contentY'),offset)
        # 相同路径的后台更新仍需传到复用的行和详情。
        backend.loaded.emit([dict(g,state='可播放',ready=True) for g in games],[],str(ROOT/'replay'))
        check_rows()
        row=listing.property('currentItem').property('modelData')
        self.assertTrue((row.toVariant() if hasattr(row,'toVariant') else row)['ready'])
        window.close()
        backend.pool.shutdown()
        backend.jobs.shutdown()
