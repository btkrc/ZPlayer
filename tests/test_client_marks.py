"""在临时索引中验证版本标记与大厅关联，不修改正式标记或启动游戏。"""
import json
import os
import sqlite3
import sys
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('QT_QUICK_BACKEND','software')
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from PySide6.QtCore import QObject,QUrl,QEventLoop,QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import Qt,QPointF
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtQml import QQmlApplicationEngine
from zplayer import assets,casc,database as db
from zplayer.controller import Manager

class ClientMarks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.enterContext(patch.object(db,'DB',self.base/'index.sqlite'))

    def test_rebuild(self):
        b='65006'
        root=casc.load(ROOT/'library/65006-integrity.json')['root']
        shared=self.base/'shared'
        exe=shared/'Versions/Base65006/HeroesOfTheStorm_x64.exe'
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b'first')
        import shutil
        info=casc.NATIVE/'65006.info'
        key=info.read_text().splitlines()[1].split('|')[2]
        rel=Path('HeroesData/config')/key[:2]/key[2:4]/key
        (shared/rel).parent.mkdir(parents=True)
        shutil.copyfile(casc.CLIENT/rel,shared/rel)
        with patch.object(casc,'CLIENT',shared):
            old=casc.client_instance(b,root)
            db.set_verified(b,old,True)
            (shared/'Versions/Base86938').mkdir()
            self.assertEqual(db.verified_clients()[b],casc.client_instance(b,root))
            with self.assertRaises(ValueError):casc.client_instance(b,'other')
            exe.write_bytes(b'rebuilt')
            self.assertNotEqual(db.verified_clients()[b],casc.client_instance(b,root))
            db.set_verified(b,old,False)
            self.assertEqual(db.verified_clients(),{})

    def test_lobby_and_restart(self):
        with closing(sqlite3.connect((ROOT/'runtime/zplayer.sqlite').as_uri()+'?mode=ro',uri=True)) as source,closing(sqlite3.connect(db.DB)) as dest:
            source.backup(dest)
        with closing(db.connect()) as con,con:
            con.execute('delete from verified_clients')
            before=con.execute('select * from games order by path').fetchall()
        app=QGuiApplication.instance() or QGuiApplication([])
        manager=Manager()
        manager.timer.stop()
        manager.watch.stop()
        manager.folder=str(ROOT/'replay')
        self.addCleanup(manager.pool.shutdown)
        self.addCleanup(manager.jobs.shutdown)
        engine=QQmlApplicationEngine()
        engine.rootContext().setContextProperty('backend',manager)
        engine.rootContext().setContextProperty('art',assets.ART.as_uri()+'/')
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        win=engine.rootObjects()[0]
        button=win.findChild(QObject,'verifyClientButton')
        play=win.findChild(QObject,'playReplayButton')
        def wait_for_load(action):
            loop=QEventLoop()
            timer=QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            errors=[]
            def fail(msg):
                errors.append(msg)
                loop.quit()
            manager.loaded.connect(loop.quit)
            manager.failure.connect(fail)
            timer.start(60000)
            app.processEvents()
            action()
            loop.exec()
            manager.loaded.disconnect(loop.quit)
            manager.failure.disconnect(fail)
            self.assertTrue(timer.isActive())
            timer.stop()
            self.assertFalse(errors,errors)
        def rows(build):
            return [g for g in manager.games.values() if str(g.get('build'))==build]
        wait_for_load(lambda:manager.scan(True))
        win.showVersion('65006')
        self.assertEqual(button.property('text'),'标记为已验证')
        self.assertTrue(button.property('enabled'))
        self.assertEqual(len(rows('65006')),25)
        self.assertTrue(all(r['canLaunch'] and not r['ready'] for r in rows('65006')))
        self.assertEqual(play.property('text'),'播放录像')
        with patch.object(manager,'start_client') as start:
            win.filterVersion('65006')
            QTest.qWait(100)
            listing=win.findChild(QQuickItem,'replayList')
            point=listing.mapToScene(QPointF(50,120)).toPoint()
            def selected():
                current=win.property('current')
                return (current.toVariant() if hasattr(current,'toVariant') else current)['path']
            QTest.mouseClick(win,Qt.LeftButton,Qt.NoModifier,point)
            second=selected()
            self.assertTrue(listing.hasActiveFocus())
            QTest.mouseDClick(win,Qt.LeftButton,Qt.NoModifier,point)
            QTest.keyClick(win,Qt.Key_Return)
            QTest.keyClick(win,Qt.Key_Enter)
            QTest.keyClick(win,Qt.Key_Down)
            self.assertNotEqual(selected(),second)
            QTest.keyClick(win,Qt.Key_Up)
            self.assertEqual(selected(),second)
            manager.jobs.submit(lambda:None).result(timeout=5)
            start.assert_not_called()
            play.click()
            manager.jobs.submit(lambda:None).result(timeout=5)
            app.processEvents()
            play.click()
            start.assert_called_once()
            loop=QEventLoop()
            QTimer.singleShot(1150,loop.quit)
            loop.exec()
            play.click()
            manager.jobs.submit(lambda:None).result(timeout=5)
            app.processEvents()
            play.click()
            self.assertEqual(start.call_count,2)
            win.showVersion('65006')
        app.processEvents()
        self.assertTrue(button.property("visible") and button.property("enabled"))
        wait_for_load(button.click)
        self.assertEqual(button.property('text'),'取消验证标记')
        self.assertTrue(all(r['ready'] and r['state']=='可播放' for r in rows('65006')))
        self.assertTrue(all(r['state']=='待播放验证' for r in rows('77692')))
        # 新连接和重新生成的版本列表只从版本表恢复人工选择。
        self.assertEqual(set(db.verified_clients()),{'65006'})
        self.assertTrue(casc.inventory(list(manager.games.values()))['65006']['ready'])
        script="""import sys
from pathlib import Path
sys.path.insert(0,'src')
from zplayer import database,casc
database.DB=Path(sys.argv[1])
game=dict(build=65006,version='2.32.3.65006',root=casc.load(casc.ROOT/'library/65006-integrity.json')['root'])
assert casc.inventory([game])['65006']['ready']
"""
        subprocess.run([sys.executable,'-B','-X','utf8','-c',script,str(db.DB)],cwd=ROOT,check=True)
        with patch.object(casc,'client_instance',return_value='new-instance'):
            rebuilt=casc.inventory(list(manager.games.values()))['65006']
            self.assertEqual(rebuilt['state'],'待播放验证')
            self.assertTrue(rebuilt['canLaunch'])
        win.setProperty('onlyReady',True)
        win.refilter()
        filtered=win.property('filtered')
        self.assertEqual(len(filtered.toVariant() if hasattr(filtered,'toVariant') else filtered),25)
        win.setProperty('onlyReady',False)
        win.refilter()
        app.processEvents()
        self.assertTrue(button.property("visible") and button.property("enabled"))
        wait_for_load(button.click)
        self.assertFalse(db.verified_clients())
        self.assertTrue(all(r['state']=='待播放验证' and r['canLaunch'] for r in rows('65006')))
        # 全部版本组装后，仍用临时视图覆盖未组装版本的按钮逻辑。
        index=casc.native_state()
        index['versions']=[b for b in index['versions'] if b!='84249']
        with patch.object(casc,'native_state',return_value=index):
            wait_for_load(lambda:manager.scan(True))
        win.showVersion('84249')
        self.assertFalse(button.property('enabled'))
        manager.verifyClient('84249','invalid',True)
        manager.pool.submit(lambda:None).result(timeout=30)
        self.assertFalse(db.verified_clients())
        with closing(db.connect()) as con:
            self.assertEqual(before,con.execute('select * from games order by path').fetchall())
        win.close()
