"""真实 QML 窗口的语言切换不应改写录像或启动游戏。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('QT_QUICK_BACKEND','software')
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tests')]
from PySide6.QtCore import QObject,QLocale,QSettings,QUrl,Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from zplayer.controller import Manager
from zplayer.i18n import Language,initial_language,game_locale
from qt_fixtures import artwork


class Translation(unittest.TestCase):
    def test_first_run_and_restart(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ('zh_CN','zh_TW','zh_HK','zh_MO','zh_SG','zh-Hans','zh-Hant',
                     'en_US','fr_FR','ja_JP','de_DE','C','unknown'):
            with self.subTest(name=name):
                path=str(root/(name+'.ini'))
                settings=QSettings(path,QSettings.IniFormat)
                settings.setValue('lastReplayPath','example.StormReplay')
                expected='zh' if name.startswith('zh') else 'en'
                with patch('zplayer.i18n._windows_ui_locale',return_value=QLocale(name)):
                    self.assertEqual(initial_language(settings),expected)
                self.assertIn('language='+expected,Path(path).read_text('utf8'))
                reopened=QSettings(path,QSettings.IniFormat)
                self.assertEqual(reopened.value('lastReplayPath'),'example.StormReplay')
                other=QLocale('en_US' if expected=='zh' else 'zh_TW')
                with patch('zplayer.i18n._windows_ui_locale',return_value=other) as detect, \
                     patch('zplayer.i18n.ui_settings',return_value=reopened):
                    self.assertEqual(initial_language(reopened),expected)
                    self.assertEqual(game_locale(),'zhCN' if expected=='zh' else 'enUS')
                    detect.assert_not_called()

    def test_invalid_preferences_and_detection_failures(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        for index,value in enumerate(('', 'invalid', 1, ['zh','en'])):
            with self.subTest(value=value):
                settings=QSettings(str(root/f'invalid{index}.ini'),QSettings.IniFormat)
                settings.setValue('language',value)
                with patch('zplayer.i18n._windows_ui_locale',return_value=QLocale('zh_TW')):
                    self.assertEqual(initial_language(settings),'zh')
                self.assertEqual(settings.value('language'),'zh')

        broken=Mock()
        broken.language.side_effect=RuntimeError('识别失败')
        for index,value in enumerate((None,'',QLocale('und'),broken)):
            with self.subTest(index=index):
                settings=QSettings(str(root/f'failure{index}.ini'),QSettings.IniFormat)
                with patch('zplayer.i18n._windows_ui_locale',return_value=value), \
                     patch('zplayer.i18n.ui_settings',return_value=settings):
                    self.assertEqual(game_locale(),'enUS')
                self.assertEqual(settings.value('language'),'en')

    def test_windows_language_api_failures(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch('zplayer.i18n.ctypes.WinDLL',create=True) as dll:
            kernel=dll.return_value
            for index,(language_id,result) in enumerate(((0,1),(0xfc04,0),(0x804,1))):
                with self.subTest(language_id=language_id):
                    settings=QSettings(str(root/f'api{index}.ini'),QSettings.IniFormat)
                    kernel.GetUserDefaultUILanguage.return_value=language_id
                    # 成功返回但未填充语言名时也必须使用英文。
                    kernel.LCIDToLocaleName.return_value=result
                    self.assertEqual(initial_language(settings),'en')
                    if not language_id:
                        kernel.LCIDToLocaleName.assert_not_called()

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
        with patch('zplayer.i18n._windows_ui_locale',side_effect=OSError('无法读取显示语言')):
            manager.translations=Language(engine,settings)
        self.assertEqual(settings.value('language'),'en')
        self.addCleanup(manager.translations.apply,'zh')
        engine.rootContext().setContextProperty('backend',manager)
        engine.rootContext().setContextProperty('art',artwork(Path(tmp.name)))
        engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
        win=engine.rootObjects()[0]
        self.assertFalse(win.findChild(QObject,'languagePrompt').property('visible'))
        toggle=win.findChild(QObject,'languageToggle')
        def switch():
            previous=manager.language
            expected=('Changing the language will also change the ZPlayer interface, game text, and game voice language. Do you want to continue?'
                      if previous=='en' else '切换语言将同时更改 ZPlayer 界面、游戏文本和游戏语音。是否继续？')
            before=settings.value('language')
            toggle.click()
            app.processEvents()
            dialog=win.findChild(QObject,'languagePrompt')
            self.assertTrue(dialog.property('visible'))
            self.assertEqual(dialog.property('details'),expected)
            cancel=win.findChild(QObject,'cancelLanguage')
            self.assertEqual(cancel.property('text'),'Cancel' if previous=='en' else '取消')
            cancel.click()
            app.processEvents()
            self.assertFalse(dialog.property('visible'))
            self.assertEqual(manager.language,previous)
            self.assertEqual(settings.value('language'),before)
            toggle.click()
            app.processEvents()
            win.findChild(QObject,'confirmLanguage').click()
            app.processEvents()
            self.assertNotEqual(manager.language,previous)
            with patch('zplayer.i18n.ui_settings',return_value=QSettings(path,QSettings.IniFormat)):
                self.assertEqual(game_locale(),'zhCN' if previous=='en' else 'enUS')

        play=win.findChild(QObject,'playReplayButton')
        self.assertEqual(play.property('text'),'Play replay')
        clear=win.findChild(QObject,'clearResourcesButton')
        win.setProperty('versionPage',True)
        for installed,available in [(True,True),(False,False),(False,True)]:
            win.setProperty('selectedVersion',dict(build='98858',version='98858',state='待组装',
                                                    native=installed,installed=installed,canClean=available))
            app.processEvents()
            self.assertEqual(clear.property('visible'),available and not installed)
        self.assertEqual(clear.property('text'),'Clear resources')
        # 点击只预估；确认使用生成时的版本与令牌，重复确认不会再提交任务。
        with patch.object(manager,'submit',side_effect=lambda work:work()),patch.object(manager,'start_client') as launch, \
             patch('zplayer.controller.playback.ensure_idle'),patch('zplayer.controller.subprocess.run') as proc:
            proc.return_value.returncode=0
            proc.return_value.stdout='proof 2097152 3'
            clear.click()
            app.processEvents()
            self.assertEqual(proc.call_args.args[0][-2:],['estimate-resources','98858'])
            launch.assert_not_called()
            self.assertEqual(win.property('op'),'purge')
            self.assertIn('3 objects exclusive to build 98858',manager.localized(win.property('body'),'en'))
            self.assertIn('2.00 MiB',win.property('body'))
            self.assertEqual(manager.localized(win.property('message'),'en'),'Resource estimate ready')
            QTest.keyClick(win,Qt.Key_Escape)
            app.processEvents()
            self.assertFalse(win.findChild(QObject,'confirmOperation').property('visible'))
            launch.assert_not_called()
            clear.click()
            app.processEvents()
            win.findChild(QObject,'confirmOperation').click()
            manager.restore('98858','purge')
            launch.assert_called_once_with('98858','purge',confirmation='proof')
        unregister=win.findChild(QObject,'unregisterVersionButton')
        reactivate=win.findChild(QObject,'reactivateVersionButton')
        for installed,clean,allowed in [(True,False,True),(False,True,True),(False,False,False),(False,False,True)]:
            win.setProperty('selectedVersion',dict(build='98858',version='98858',state='缺少资源',installed=installed,
                                                   native=installed,canClean=clean,canUnregister=allowed))
            app.processEvents()
            self.assertEqual(unregister.property('visible'),allowed and not installed and not clean)
        self.assertEqual(unregister.property('text'),'Unregister build')
        with patch.object(manager,'submit',side_effect=lambda work:work()),patch.object(manager,'start_client') as launch, \
             patch('zplayer.controller.playback.ensure_idle'),patch('zplayer.controller.subprocess.run') as proc:
            proc.return_value.returncode=0
            proc.return_value.stdout='token'
            unregister.click()
            app.processEvents()
            launch.assert_not_called()
            self.assertEqual(proc.call_args.args[0][-2:],['estimate-unregister','98858'])
            self.assertEqual(win.property('op'),'unregister')
            self.assertIn('Unregister build 98858?',manager.localized(win.property('body'),'en'))
            QTest.keyClick(win,Qt.Key_Escape)
            app.processEvents()
            launch.assert_not_called()
            unregister.click()
            app.processEvents()
            win.findChild(QObject,'confirmOperation').click()
            manager.restore('98858','unregister')
            launch.assert_called_once_with('98858','unregister',confirmation='token')
            win.setProperty('selectedVersion',dict(build='98858',version='98858',state='未登记',canReactivate=True))
            app.processEvents()
            self.assertFalse(unregister.property('visible'))
            self.assertTrue(reactivate.property('visible'))
            self.assertEqual(reactivate.property('text'),'Register again')
            with patch.object(manager,'games',{'a':dict(build=98858,path='a')}):
                reactivate.click()
                launch.assert_called_with('98858','reactivate','a')
            switch()
            app.processEvents()
            self.assertEqual(reactivate.property('text'),'重新登记')
            self.assertEqual(unregister.property('text'),'注销版本')
            switch()
            app.processEvents()
        win.setProperty('versionPage',False)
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
        switch()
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
        self.assertEqual(clear.property('text'),'清理资源')
        self.assertEqual(initial_language(QSettings(path,QSettings.IniFormat),QLocale('en_US')),'zh')
        switch()
        app.processEvents()
        self.assertEqual(play.property('text'),'Play replay')
        self.assertEqual(initial_language(QSettings(path,QSettings.IniFormat),QLocale('zh_CN')),'en')
        win.close()
