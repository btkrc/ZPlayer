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
        menu=win.findChild(QObject,'favoriteMenu')
        button=win.findChild(QObject,'favoritesButton')
        heading=win.findChild(QObject,'replayHeading')
        back=win.findChild(QObject,'backToReplays')
        rows=win.findChild(QObject,'favoriteRows')
        manager.collectionsChanged.emit([dict(id=1,name='默认收藏'),dict(id=2,name='精彩对局')],{})
        self.assertEqual(heading.property('text'),'All replays')
        self.assertFalse(back.property('visible'))
        button.click()
        app.processEvents()
        self.assertEqual(rows.property('count'),3)
        menu.selectFolder(-1)
        self.assertFalse(menu.property('visible'))
        self.assertEqual(heading.property('text'),'All favorites')
        self.assertTrue(back.property('visible'))
        self.assertEqual(back.property('text'),'Back to all replays')
        self.assertEqual(button.property('text'),'Manage favorites')
        menu.selectFolder(1)
        self.assertEqual(heading.property('text'),'Default favorites')
        self.assertEqual(manager.localized('正在解析  2 / 10','en'),'Parsing 2 / 10')
        self.assertEqual(manager.localized('待播放验证','en'),'Unverified')
        self.assertEqual(manager.localized('ValueError 不是 MPQ 录像','en'),'ValueError Invalid MPQ replay')
        progress=win.findChild(QObject,'parseProgress')
        count=win.findChild(QObject,'parseCount')
        manager.parsing.emit(3,8)
        self.assertTrue(progress.property('visible'))
        self.assertEqual(count.property('text'),'Parsing 3 / 8')
        details=win.findChild(QObject,'playerDetails')
        win.setProperty('player',dict(name='玩家ABC',heroZh='吉安娜',heroEn='Jaina',
                                      skills=['暴风雪'],skillsEn=['Blizzard'],accountLevel=1234))
        self.assertIn('Jaina',details.property('title'))
        self.assertIn('Blizzard',details.property('details'))
        self.assertIn('Account level    Lv.1234',details.property('details'))
        sort=win.findChild(QObject,'replaySort')
        sort.setProperty('currentIndex',2)
        self.assertEqual(sort.property('displayText'),'Game version')
        toggle.click()
        app.processEvents()
        self.assertEqual(count.property('text'),'正在解析  3 / 8')
        self.assertEqual(heading.property('text'),'默认收藏')
        self.assertEqual(button.property('text'),'收藏管理')
        menu.selectFolder(2)
        self.assertEqual(heading.property('text'),'精彩对局')
        back.click()
        self.assertEqual(heading.property('text'),'全部录像')
        self.assertFalse(back.property('visible'))
        menu.selectFolder(1)
        button.click()
        manager.collectionsChanged.emit([],{})
        app.processEvents()
        self.assertEqual(heading.property('text'),'全部录像')
        self.assertFalse(back.property('visible'))
        self.assertFalse(menu.property('visible'))
        self.assertEqual(rows.property('count'),1)
        menu.showAt(button,'sample.StormReplay')
        self.assertEqual(rows.property('count'),0)
        menu.close()
        manager.parsing.emit(0,0)
        self.assertFalse(progress.property('visible'))
        self.assertIn('吉安娜    玩家ABC',details.property('title'))
        self.assertIn('暴风雪',details.property('details'))
        self.assertIn('账号等级    Lv.1234',details.property('details'))
        self.assertEqual(sort.property('currentIndex'),2)
        self.assertEqual(play.property('text'),'播放录像')
        self.assertEqual(initial_language(QSettings(path,QSettings.IniFormat),QLocale('en_US')),'zh')
        toggle.click()
        app.processEvents()
        self.assertEqual(play.property('text'),'Play replay')
        self.assertEqual(initial_language(QSettings(path,QSettings.IniFormat),QLocale('zh_CN')),'en')
        win.close()
