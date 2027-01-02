"""在临时目录中测试大厅进度、搜索、排序及选中状态。"""
import os
import tempfile
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('QT_QUICK_BACKEND','software')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tests')]
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtCore import QObject,QUrl,Qt,QPointF
from PySide6.QtTest import QTest
from qt_fixtures import artwork
from zplayer import assets,casc,database as db
from zplayer.controller import Manager

class Lobby(unittest.TestCase):
    def test_shared_progress_without_legacy_log(self):
        """缺少旧批次下载日志时仍按实际锁状态互斥，忽略过期的合并报告。"""
        import msvcrt
        root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        library=root/'library'
        library.mkdir()
        reports=root/'runtime/reports'
        reports.mkdir(parents=True)
        (library/'union-integrity.json').write_text('{"complete":true,"verified":1}')
        (reports/'verification-summary.json').write_text('{"versions":{"70000":{"missing":2}}}')
        self.enterContext(patch.multiple(db,ROOT=root,DATA=root/'runtime'))
        self.enterContext(patch.multiple(casc,REPORTS=reports,ROOT=root,native_state=lambda:{}))
        manager=Mock()
        Manager.progress(manager)
        manager.unionInfo.emit.assert_called_with('共享库中有 1 个版本缺少资源',False)
        with (library/'task.lock').open('w+b') as lock:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            Manager.progress(manager)
            manager.unionInfo.emit.assert_called_with('共享库中有 1 个版本缺少资源',True)
        Manager.progress(manager)
        manager.unionInfo.emit.assert_called_with('共享库中有 1 个版本缺少资源',False)

    def test_lobby(self):
        app=QGuiApplication.instance() or QGuiApplication([])
        root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        backend=Manager()
        for timer in (backend.timer,backend.watch):
            timer.stop()
        engine=QQmlApplicationEngine()
        engine.rootContext().setContextProperty('backend',backend)
        engine.rootContext().setContextProperty('art',artwork(root))
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        window=engine.rootObjects()[0]
        self.enterContext(patch.multiple(assets,art=lambda _: '',names=lambda _: ({},{},{}),
                                         _portrait_codes=lambda: {}))
        # 交错版本和阵容，列表足够长才能验证滚动和行复用。
        games=[]
        for i in range(60):
            build=(65006,77692,67462)[i%3]
            heroes=[('古','Cho'),('加尔','Gall')] if i%2==0 else [('雷诺','Raynor')]
            players=[dict(hero=hero,code=code,side=0,name=f'Player{i}-{j}',account=str(i*10+j),
                          tag='',talents=[],won=True,k=1,d=0,a=2) for j,(hero,code) in enumerate(heroes)]
            path=root/f'sample-{i}.StormReplay'
            games.append(assets.decorate(dict(path=str(path),file=path.name,note='',star=False,ready=False,
                state='待校验',build=build,version=str(build),date=f'2020-01-01 00:{i:02}:00',
                title='天空殿' if i%3 else '永恒战场',mode='',region='',duration=120-i,players=players)))
        backend.loaded.emit(games,[],str(root))

        def search(term):
            window.filterVersion(term)
            rows=window.property('filtered')
            if hasattr(rows,'toVariant'):rows=rows.toVariant()
            paths={g['path'] for g in rows}
            self.assertEqual(len(paths),len(rows))
            return paths

        pair={g['path'] for g in games[::2]}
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
        listing.setProperty('currentIndex',len(games)-2)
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
        backend.loaded.emit([dict(g,state='可播放',ready=True) for g in games],[],str(root))
        check_rows()
        row=listing.property('currentItem').property('modelData')
        self.assertTrue((row.toVariant() if hasattr(row,'toVariant') else row)['ready'])

        # 清空搜索应保留收藏夹、可播放筛选和排序，并能直接继续输入。
        clear=window.findChild(QQuickItem,'clearSearch')
        field=clear.parentItem()
        window.resize(1480,910)
        app.processEvents()
        self.assertFalse(clear.isVisible())
        size=field.size()
        backend.loaded.emit([dict(g,ready=i!=1) for i,g in enumerate(games)],[],str(root))
        backend.collectionsChanged.emit([dict(id=1,name='复盘')],{g['path']:[1] for g in games[:3]})
        search('__no_results__'*10)
        window.setProperty('onlyReady',True)
        sort.setProperty('currentIndex',1)
        window.findChild(QObject,'favoriteMenu').selectFolder(1)
        app.processEvents()
        self.assertTrue(clear.isVisible())
        self.assertEqual(listing.property('count'),0)
        self.assertEqual(field.size(),size)
        self.assertGreaterEqual(field.property('rightPadding'),field.width()-clear.x())
        center=clear.mapToScene(QPointF(clear.width()/2,clear.height()/2)).toPoint()
        QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,center)
        check_rows()
        self.assertFalse(clear.isVisible())
        self.assertEqual(field.property('text'),'')
        self.assertEqual(field.size(),size)
        self.assertTrue(field.hasActiveFocus())
        rows=window.property('filtered')
        if hasattr(rows,'toVariant'):rows=rows.toVariant()
        self.assertEqual([g['path'] for g in rows],[games[0]['path'],games[2]['path']])
        QTest.keyClick(window,Qt.Key_6)
        self.assertEqual(field.property('text'),'6')
        self.assertTrue(clear.isVisible())
        window.close()
        backend.pool.shutdown()
        backend.jobs.shutdown()
