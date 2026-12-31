"""在用户索引副本上重建真实录像缓存，检查后台进度与语言切换。"""
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from PySide6.QtCore import QObject, QLocale, QSettings, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from zplayer import casc, database as db, integrity
from zplayer.assets import ART
from zplayer.controller import Manager
from zplayer.i18n import Language


def records(conn):
    return (conn.execute('select path,star,note from games order by path').fetchall(),
            conn.execute('select * from verified_clients order by build').fetchall())


class LobbyScan(unittest.TestCase):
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
        self.enterContext(patch.object(casc,'native_state',return_value={}))
        manager=Mock()
        Manager.progress(manager)
        manager.unionInfo.emit.assert_called_with('共享库中有 1 个版本缺少资源',False)
        with (library/'task.lock').open('w+b') as lock:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            Manager.progress(manager)
            manager.unionInfo.emit.assert_called_with('共享库中有 1 个版本缺少资源',True)
        Manager.progress(manager)
        manager.unionInfo.emit.assert_called_with('共享库中有 1 个版本缺少资源',False)

    def test_browse_during_startup_check(self):
        """阻塞版本核对，验证首屏不等待校验，且不会提前放行播放或覆盖编辑。"""
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target = temp/'index.sqlite'
        with closing(sqlite3.connect(db.DB.as_uri()+'?mode=ro', uri=True)) as source, \
                closing(sqlite3.connect(target)) as copy:
            source.backup(copy)
            copy.execute("insert or replace into settings values('folder',?)",(str(ROOT/'replay'),))
            copy.commit()
        self.enterContext(patch.object(db,'DB',target))
        app = QGuiApplication.instance() or QGuiApplication([])
        engine = QQmlApplicationEngine()
        manager = Manager()
        manager.timer.stop()
        manager.watch.stop()
        gate = threading.Event()
        inventory = casc.inventory
        def check(games,current,marks,*,parallel):
            if not gate.wait(20):raise TimeoutError('未收到放行信号')
            return inventory(games,current,marks,parallel=parallel)
        self.enterContext(patch.object(casc,'inventory',side_effect=check))
        # 这里覆盖只含已组装版本的启动路径，未关联录像的登记项在完整列表测试中核对。
        self.enterContext(patch.object(casc,'version_rows',side_effect=list))
        self.enterContext(patch.object(integrity,'resource_masks',side_effect=AssertionError('无需查独占资源')))
        self.enterContext(patch.object(manager,'progress'))
        self.addCleanup(manager.jobs.shutdown)
        self.addCleanup(manager.pool.shutdown)
        self.addCleanup(gate.set)
        engine.rootContext().setContextProperty('backend',manager)
        engine.rootContext().setContextProperty('art',ART.as_uri()+'/')
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        win = engine.rootObjects()[0]
        play = win.findChild(QObject,'playReplayButton')
        listing = win.findChild(QQuickItem,'replayList')
        note = next(x for x in win.findChildren(QQuickItem) if x.property('placeholderText')=='添加个人备注')
        errors = []
        manager.failure.connect(errors.append)
        def wait_for(condition):
            end=time.monotonic()+90
            while not condition() and not errors and time.monotonic()<end:
                app.processEvents()
                time.sleep(.005)
            self.assertEqual(errors,[])
            self.assertTrue(condition())
        manager.start()
        wait_for(lambda:win.property('countGames')==184)
        self.assertEqual(win.property('countVersions'),31)
        self.assertFalse(play.property('enabled'))
        first=win.property('selectedPath')
        self.assertFalse(manager.games[first]['canLaunch'])
        manager.save(first,'note','启动时保存')
        manager.pool.submit(lambda:None).result(timeout=10)
        with closing(db.connect()) as con:
            self.assertEqual(con.execute('select note from games where path=?',(first,)).fetchone()[0],'启动时保存')
        listing.setProperty('currentIndex',1 if listing.property('currentIndex')==0 else 0)
        selected=win.property('selectedPath')
        self.assertNotEqual(first,selected)
        note.setProperty('text','尚未保存')
        gate.set()
        wait_for(lambda:not win.property('checkingClients'))
        self.assertTrue(play.property('enabled'))
        self.assertEqual(win.property('selectedPath'),selected)
        self.assertEqual(note.property('text'),'尚未保存')
        self.assertEqual(manager.games[first]['note'],'启动时保存')
        self.assertTrue(manager.games[selected]['canLaunch'])
        win.close()

    def test_local_library(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        target = temp/'index.sqlite'
        with closing(sqlite3.connect(db.DB.as_uri()+'?mode=ro', uri=True)) as source, \
                closing(sqlite3.connect(target)) as copy:
            source.backup(copy)
            before = records(copy)
            copy.execute("update games set stamp='old'")
            copy.commit()
        self.enterContext(patch.object(db, 'DB', target))
        app = QGuiApplication.instance() or QGuiApplication([])
        engine = QQmlApplicationEngine()
        manager = Manager()
        manager.timer.stop()
        manager.watch.stop()
        self.addCleanup(manager.pool.shutdown)
        self.addCleanup(manager.jobs.shutdown)
        settings = QSettings(str(temp/'ui.ini'), QSettings.IniFormat)
        manager.translations = Language(engine, settings, QLocale('zh_CN'))
        engine.rootContext().setContextProperty('backend', manager)
        engine.rootContext().setContextProperty('art', ART.as_uri()+'/')
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        win = engine.rootObjects()[0]
        progress = win.findChild(QObject, 'parseProgress')
        toggle = win.findChild(QObject, 'languageToggle')
        title = win.findChild(QObject, 'mapTitle')
        errors = []
        manager.failure.connect(errors.append)
        manager.scan(True)
        start = time.monotonic()
        switched = False
        while manager.scanning and time.monotonic()-start < 180:
            app.processEvents()
            if not switched and 0 < win.property('parseDone') < win.property('parseTotal'):
                self.assertTrue(progress.property('visible'))
                toggle.click()
                self.assertEqual(manager.language, 'en')
                switched = True
            time.sleep(.01)
        app.processEvents()
        self.assertFalse(manager.scanning)
        self.assertFalse(errors, errors)
        self.assertTrue(switched)
        self.assertFalse(progress.property('visible'))
        self.assertEqual(win.property('countGames'), 184)
        builds={str(g['build']) for g in manager.games.values()}
        planned=casc.load(casc.REPORTS/'verification-plan.json')['versions']
        self.assertEqual(win.property('countVersions'),len(builds|planned.keys()))
        versions=win.property('versions')
        if hasattr(versions,'toVariant'):versions=versions.toVariant()
        self.assertEqual(sum(v['count'] for v in versions),184)
        current = win.property('current')
        def visible_labels(item, label):
            if not item.isVisible():
                return 0
            return int(item.property('text') == label) + sum(visible_labels(c, label) for c in item.childItems())

        self.assertEqual(sum(p['isOwner'] for p in current['players']), 1)
        self.assertEqual(visible_labels(win.contentItem(), 'Creator'), 1)
        player = current['players'][0]
        win.setProperty('player', player)
        details = win.findChild(QObject, 'playerDetails')
        self.assertIn(player['heroEn'], details.property('title'))
        self.assertIn(player['name'], details.property('title'))
        self.assertIn('\n'.join(player['skillsEn']), details.property('details'))
        self.assertEqual(title.property('text'), current['titleEn'])
        self.assertNotEqual(current['titleEn'], current['titleZh'])
        with patch.object(db, 'parse', side_effect=AssertionError):
            toggle.click()
            app.processEvents()
            self.assertEqual(title.property('text'), current['titleZh'])
            self.assertEqual(visible_labels(win.contentItem(), '创建者'), 1)
            self.assertEqual(win.property('current'), current)
            self.assertIn(player['heroZh'], details.property('title'))
            self.assertIn(player['name'], details.property('title'))
            self.assertIn('\n'.join(player['skills']), details.property('details'))
            self.assertEqual(db.index(ROOT/'replay')[1], 0)
        with closing(sqlite3.connect(target)) as copy:
            self.assertEqual(records(copy), before)
        win.close()
