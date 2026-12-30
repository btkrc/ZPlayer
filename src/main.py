"""ZPlayer 桌面入口。"""
from pathlib import Path
import sys
from PySide6.QtCore import QUrl,QTimer
from PySide6.QtGui import QGuiApplication,QIcon,QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from zplayer.controller import Manager
from zplayer.i18n import Language
from zplayer.assets import ART
from zplayer.replays import ROOT

def bind_selection(app,window,settings):
    # 沿用录像索引的路径主键。启动扫描尚未结束或筛选为空时保留上次选择。
    key='lastReplayPath'
    window.setProperty('restorePath',settings.value(key,'',type=str))
    def save_selection():
        path=window.property('selectedPath')
        if path and path!=settings.value(key,'',type=str):
            settings.setValue(key,path)
            settings.sync()
    app.aboutToQuit.connect(save_selection)

def main():
    QQuickStyle.setStyle('Basic')
    app=QGuiApplication(sys.argv)
    app.setApplicationName('ZPlayer')
    app.setFont(QFont('Microsoft YaHei UI',10))
    app.setWindowIcon(QIcon(str(ART/'storm_ui_loading_nexusicon.png')))
    manager=Manager()
    engine=QQmlApplicationEngine()
    manager.translations=Language(engine)
    engine.rootContext().setContextProperty('backend',manager)
    engine.rootContext().setContextProperty('art',ART.as_uri()+'/')
    from PySide6.QtCore import qInstallMessageHandler
    qInstallMessageHandler(lambda typ,ctx,msg:print(msg,file=sys.stderr,flush=True))
    engine.load(QUrl.fromLocalFile(str(ROOT/'ui/Main.qml')))
    if not engine.rootObjects():return 1
    window=engine.rootObjects()[0]
    if '--check' in sys.argv:
        def validate():
            print('界面状态',window.property('countGames'),window.property('countVersions'),flush=True)
            def value(key):
                obj=window.property(key)
                return obj.toVariant() if hasattr(obj,'toVariant') else obj
            try:
                games=value('allGames')
                if not games or not window.property('countVersions'):
                    raise ValueError("录像库尚未就绪")
                window.setProperty('onlyReady',True)
                window.refilter()
                ready=value('filtered')
                if len(ready)!=sum(bool(g.get('ready')) for g in games):
                    raise ValueError("可播放筛选不符")
                build=str((ready or games)[0]['build'])
                window.showVersion(build)
                if value('selectedVersion')['build']!=build:
                    raise ValueError("版本选择不符")
                window.filterVersion(build)
                matched=value('filtered')
                if not matched or any(build not in g['query'] for g in matched):
                    raise ValueError("版本搜索不符")
                print("可播放",len(ready),"检索",build,len(matched))
            except Exception as exc:
                print("界面检查失败",exc)
                app.exit(2)
            else:app.exit(0)
        manager.loaded.connect(lambda *_:QTimer.singleShot(0,validate))
        QTimer.singleShot(60000,validate)
    else:
        bind_selection(app,window,manager.translations.settings)
    manager.start()
    result=app.exec()
    manager.timer.stop()
    manager.watch.stop()
    manager.pool.shutdown()
    manager.jobs.shutdown()
    return result
if __name__=='__main__':sys.exit(main())

