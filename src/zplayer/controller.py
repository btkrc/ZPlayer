from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import json,subprocess,sys
from PySide6.QtCore import QObject,Signal,Slot,QTimer,QUrl,Property
from . import database as db,assets,casc,recovery,playback,client_job

from .i18n import localized


class Manager(QObject):
    languageChanged=Signal()
    translations=None

    @Property(str,notify=languageChanged)
    def language(self):
        return self.translations.code if self.translations else 'zh'

    @Slot()
    def switchLanguage(self):
        if self.translations:
            self.translations.toggle()
            self.languageChanged.emit()

    @Slot(str,str,result=str)
    def localized(self,text,language):
        return localized(text,language)

    unionInfo=Signal(str,bool)
    clientInfo=Signal('QVariantMap')
    mapInfo=Signal('QVariantMap')
    loaded=Signal('QVariantList','QVariantList',str)
    collectionsChanged=Signal('QVariantList','QVariantMap')
    parsing=Signal(int,int)
    status=Signal(str)
    failure=Signal(str)
    busy=Signal(bool)
    result=Signal(object)
    confirm=Signal(str,str,str,str)
    def __init__(self):
        super().__init__()
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.jobs=ThreadPoolExecutor(max_workers=1)
        self.folder=str(db.ROOT/'replay')
        self.running=self.scanning=False
        self.games={}
        self.result.connect(self.publish)
        self.timer=QTimer(self,interval=30000)
        self.timer.timeout.connect(lambda:self.scan(False))
        self.timer.start()
        self.watch=QTimer(self,interval=3500)
        self.watch.timeout.connect(lambda:self.pool.submit(self.progress))
        self.watch.start()
        self.pending={}
        self.previousJobs={}
        self.workers={}
        self.reportStamp=None

    def progress(self):
        import msvcrt
        if casc.assembled_only(casc.native_state()):
            self.unionInfo.emit('使用本地原生 CASC 运行环境',False)
            self.mapInfo.emit(casc.load(db.DATA/'maps/integrity.json'))
            self.client_progress()
            return
        log=db.DATA/'union-download.log'
        report=casc.load(db.ROOT/'library/union-integrity.json')
        running=False
        if log.exists():
            try:
                with (db.ROOT/'library/task.lock').open('r+b') as f:
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:running=True
        summary=casc.load(db.DATA/'reports/verification-summary.json').get('versions',{})
        incomplete=sum(1 for r in summary.values() if r.get('missing'))
        if incomplete and not running:
            text=f'共享库中有 {incomplete} 个版本缺少资源'
        elif report.get('complete'):
            text='共享库增量已复核  '+str(report['verified'])+' 个对象'
        elif running and log.exists():
            with log.open('rb') as f:
                f.seek(max(log.stat().st_size-1024,0))
                lines=f.read().decode('utf8','ignore').strip().splitlines()
                text='合并下载  '+(lines[-1].strip() if lines and '%' in lines[-1] else '准备并校验本地对象…')
        elif report:text='增量缺失 '+str(report['missing'])+' 项，可续传'
        else:text='本地共享库'
        self.unionInfo.emit(text,running)
        folder=db.ROOT/'library/maps'
        info=casc.load(folder/'progress.json')
        if info.get('phase') in ('下载中','核对本地','最终复核'):
            try:
                with (folder/'task.lock').open('r+b') as f:
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                info['phase']='已暂停'
            except OSError:pass
        self.mapInfo.emit(info)
        self.client_progress()

    def client_progress(self):
        jobs=client_job.snapshots()
        if jobs!=self.previousJobs:
            previous=self.previousJobs
            self.previousJobs=jobs
            self.clientInfo.emit(jobs)
            if any(not j['running'] and previous.get(b,{}).get('running') for b,j in jobs.items()):
                self.scan(True)
        for b,proc in list(self.workers.items()):
            if proc.poll() is not None:
                self.workers.pop(b,None)
                info=jobs.get(b,{})
                if proc.returncode:self.failure.emit(info.get('error') or '后台任务失败，请查看 runtime/jobs/'+b+'.log')
                else:self.status.emit(info.get('phase','后台任务结束'))
                self.scan(True)

    def start_client(self,b,op,path=None,confirmation=None):
        b=client_job.validate(b)
        if op=='play':playback.ensure_idle()
        if self.workers or any(r['running'] for r in client_job.snapshots().values()):
            raise ValueError(playback.BUSY if op=='play' else '请等待当前客户端任务结束')
        client_job.JOBS.mkdir(exist_ok=True,parents=True)
        args=[sys.executable,'-B','-X','utf8','-u',str(playback.TOOLS/'client.py'),op,b]
        if path:args+=['--folder' if op=='register' else '--replay',path]
        if confirmation:args+=['--confirmation',confirmation]
        with (client_job.JOBS/(b+'.log')).open('ab') as log:
            self.workers[b]=subprocess.Popen(args,cwd=db.ROOT,stdin=subprocess.DEVNULL,
                stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
        self.status.emit('已提交共享客户端任务 '+b)


    @Slot()
    def start(self):
        def init():
            with closing(db.connect()) as con:
                row=con.execute("select value from settings where key='folder'").fetchone()
                if row and Path(row[0]).is_dir():self.folder=row[0]
            try:self.progress()
            except OSError as exc:self.status.emit('读取任务进度失败 '+str(exc))
            self.refresh(True)
        self.scanning=True
        self.pool.submit(init)

    @Slot(QUrl)
    def choose(self,url):
        if self.scanning:
            self.status.emit('扫描中，请稍后切换目录')
            return
        self.folder=url.toLocalFile()
        self.scan(True)

    @Slot(bool)
    def scan(self,force):
        if self.scanning:return
        self.scanning=True
        self.pool.submit(self.refresh,force)

    def refresh(self,force):
        try:
            games,n=db.index(self.folder,self.parsing.emit,retry_protocols=force)
            current=casc.snapshot()
            marks=casc.migrate_marks(db.verified_clients())
            stamp=(current,marks)
            if not force and not n and stamp==self.reportStamp and {g['path'] for g in games}==set(self.games):return
            versions=casc.inventory(games,current,marks)
            with closing(db.connect()) as con,con:
                for v in versions.values():
                    con.execute('insert or replace into versions values(?,?,?)',(int(v['build']),v['state'],json.dumps(v,ensure_ascii=False)))
            for g in games:
                assets.decorate(g)
                v=versions.get(str(g.get('build')),{})
                g['ready']=v.get('ready',False)
                g['installed']=v.get('installed',False)
                g['canLaunch']=v.get('canLaunch',False)
                g['state']=v.get('state','异常')
            self.reportStamp=stamp
            self.collectionsChanged.emit(*db.collections())
            self.result.emit((games,sorted(versions.values(),key=lambda v:int(v['build']),reverse=True),self.folder))
        except Exception as e:self.failure.emit(str(e))
        finally:
            self.parsing.emit(0,0)
            self.scanning=False

    @Slot(object)
    def publish(self,data):
        self.games={g['path']:g for g in data[0]}
        self.loaded.emit(*data)
        if not self.running:self.status.emit('本地索引已同步')

    @Slot(str,str,bool)
    def verifyClient(self,build,instance,enabled):
        # 与扫描共用串行工作队列，避免旧的扫描结果覆盖用户操作。
        game=next((g for g in self.games.values() if str(g.get('build'))==build),None)
        def update():
            try:
                if not game or not instance:raise ValueError('只能标记已组装的客户端')
                version=casc.inventory([game])[build]
                if not version['installed'] or version['instance']!=instance:
                    raise ValueError('客户端已变化，请刷新后再操作')
                db.set_verified(build,instance,enabled)
                self.refresh(True)
            except Exception as exc:self.failure.emit(str(exc))
        self.pool.submit(update)

    @Slot(str,int,str,str)
    def editCollection(self,action,folder,name,path):
        if path and path not in self.games:return
        self._update_collections(db.edit_collection,action,folder,name,path)

    @Slot(int,int)
    def moveCollection(self,folder,before):
        self._update_collections(db.move_collection,folder,before)

    def _update_collections(self,operation,*args):
        def update():
            try:
                operation(*args)
                self.collectionsChanged.emit(*db.collections())
            except Exception as exc:self.failure.emit(str(exc))
        self.pool.submit(update)

    @Slot(str,str,str)
    def save(self,path,field,value):
        if path not in self.games:return
        data=value=='1' if field=='star' else value
        self.games[path][field]=data
        if field=='note':assets.decorate(self.games[path])
        def write():
            try:db.save(path,field,data)
            except Exception as e:self.failure.emit(str(e))
        self.pool.submit(write)

    @Slot(str)
    def locate(self,path):
        if path in self.games:subprocess.Popen(['explorer.exe','/select,',str(Path(path))])

    def submit(self,work):
        if self.running:return
        self.running=True
        self.busy.emit(True)
        def run():
            try:work()
            except Exception as e:self.failure.emit(str(e))
            finally:
                self.running=False
                self.busy.emit(False)
        self.jobs.submit(run)

    @Slot(str)
    def play(self,path):
        if path not in self.games:return
        if self.running:
            self.failure.emit('请等待当前任务结束后再播放。')
            return
        g=self.games[path]
        def work():
            self.status.emit('检查客户端、录像与本地地图…')
            if not g.get('canLaunch'):raise ValueError('当前版本的客户端或资源尚未就绪')
            self.start_client(g['build'],'play',path)
        self.submit(work)

    @Slot(str,str)
    def restore(self,b,op):
        if op=='register':
            folder=self.folder
            self.submit(lambda:self.start_client(b,op,folder))
            return
        if op in ('estimate','estimate-resources'):
            def preview():
                build=client_job.validate(b)
                playback.ensure_idle()
                if op=='estimate-resources':self.status.emit('正在核算独占资源及可回收空间…')
                proc=subprocess.run([sys.executable,'-B','-X','utf8',str(playback.TOOLS/'client.py'),op,build],
                                    cwd=db.ROOT,capture_output=True,encoding='utf8',creationflags=subprocess.CREATE_NO_WINDOW)
                if proc.returncode:raise ValueError('无法核对共享存储，请确认客户端空闲且索引完整')
                if op=='estimate-resources':
                    token,size,count=proc.stdout.split()
                    self.status.emit('独占资源核算完成')
                    self.pending['purge',build]=token
                    self.confirm.emit('清理资源',f'清理版本 {build} 的 {count} 个独占对象，预计释放 {int(size)/2**20:,.2f} MiB。保留共享资源、版本登记和录像。再次组装前需重新下载，历史资源可能不再可用。','purge',build)
                    return
                token,size=proc.stdout.split()
                self.pending['uninstall',build]=token
                self.confirm.emit('卸载版本',f'卸载版本 {build}，预计释放 {int(size)/2**30:.2f} GiB。保留共享资源、原始资源库和录像。重新组装需要原始资源库及临时空间。','uninstall',build)
            self.submit(preview)
            return
        if op in ('uninstall','purge'):
            token=self.pending.pop((op,b),None)
            if token:self.submit(lambda:self.start_client(b,op,confirmation=token))
            return
        if op=='assemble':
            self.submit(lambda:self.start_client(b,op))
            return
        if op not in ('check','download') or b in casc.native_state().get('versions',[]):return
        def work():
            report=recovery.execute(b,op,self.pending.pop(b,0),self.status.emit)
            self.scan(True)
            if report.get('corrupt'):
                raise ValueError('发现损坏的资源，已保留原件。请检查校验报告。')
            if report.get('pending'):
                raise ValueError('仍有待校验对象，请检查校验报告。')
            if op=='check' and report.get('missing') and (b!='77692' or report.get('cleaned')):
                cost=report.get('transferBytes',0)
                if report.get('unknown'):raise ValueError('仍有无法定位的对象，详见完整性报告')
                self.pending[b]=cost
                self.confirm.emit('确认增量下载',f'版本 {b} 需传输约 {cost/2**30:.2f} GiB，失败重试可能增加流量。下载后可增量组装。','download',b)
            elif report.get('missing'):raise ValueError('仍有缺少的对象，请查看校验报告')
            else:self.status.emit('复核完成，结果已写入本机报告')
        self.submit(work)
