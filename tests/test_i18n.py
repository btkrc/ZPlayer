"""真实 QML 窗口的语言切换不应改写录像或启动游戏。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('QT_QUICK_BACKEND','software')
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from PySide6.QtCore import QObject,QLocale,QSettings,QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from zplayer.controller import Manager
from zplayer.i18n import Language,initial_language
from zplayer.assets import ART


class Translation(unittest.TestCase):
    def test_interface(self):
        app=QGuiApplication.instance() or QGuiApplication([])
        engine=QQmlApplicationEngine()
        manager=Manager()
        manager.timer.stop()
        manager.watch.stop()
        self.addCleanup(manager.pool.shutdown)
        self.addCleanup(manager.jobs.shutdown)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path=str(Path(tmp.name)/'ui.ini')
        settings=QSettings(path,QSettings.IniFormat)
        for code,expected in [('zh_CN','zh'),('zh_TW','zh'),('en_US','en'),('fr_FR','en')]:
            self.assertEqual(initial_language(settings,QLocale(code)),expected)
        manager.translations=Language(engine,settings,QLocale('fr_FR'))
        self.addCleanup(manager.translations.apply,'zh')
        engine.rootContext().setContextProperty('backend',manager)
        engine.rootContext().setContextProperty('art',ART.as_uri()+'/')
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        win=engine.rootObjects()[0]
        toggle=win.findChild(QObject,'languageToggle')
        play=win.findChild(QObject,'playReplayButton')
        self.assertEqual(play.property('text'),'Play replay')
        self.assertEqual(manager.localized('正在解析  2 / 10','en'),'Parsing 2 / 10')
        self.assertEqual(manager.localized('待播放验证','en'),'Unverified')
        self.assertEqual(manager.localized('ValueError 不是 MPQ 录像','en'),'ValueError Invalid MPQ replay')
        sort=win.findChild(QObject,'replaySort')
        sort.setProperty('currentIndex',2)
        self.assertEqual(sort.property('displayText'),'Game version')
        toggle.click()
        app.processEvents()
        self.assertEqual(sort.property('currentIndex'),2)
        self.assertEqual(play.property('text'),'播放录像')
        self.assertEqual(initial_language(QSettings(path,QSettings.IniFormat),QLocale('en_US')),'zh')
        toggle.click()
        app.processEvents()
        self.assertEqual(play.property('text'),'Play replay')
        self.assertEqual(initial_language(QSettings(path,QSettings.IniFormat),QLocale('zh_CN')),'en')
        win.close()
