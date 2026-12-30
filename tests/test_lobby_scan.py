"""在用户索引副本上重建真实录像缓存，检查后台进度与语言切换。"""
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from PySide6.QtCore import QObject, QLocale, QSettings, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from zplayer import database as db
from zplayer.assets import ART
from zplayer.controller import Manager
from zplayer.i18n import Language


def records(conn):
    return (conn.execute('select path,star,note from games order by path').fetchall(),
            conn.execute('select * from verified_clients order by build').fetchall())


class LobbyScan(unittest.TestCase):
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
        self.assertEqual(win.property('countVersions'), 31)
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
