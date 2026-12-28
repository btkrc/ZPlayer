"""Windows 全局的所有录像入口共用启动锁，绝不结束游戏进程。"""
import ctypes
from ctypes import wintypes as w
from contextlib import contextmanager
import subprocess
import sys
import time
import threading
from .casc import ROOT

TOOLS=ROOT/'tools/recovery'
BUSY='风暴英雄正在启动、切换版本或运行中。请关闭游戏并等待几秒后再播放。'
MUTEX=r'Global\ZPlayer.Heroes.Replay'
NAMES={'heroesofthestorm_x64.exe','heroesofthestorm.exe','heroesswitcher_x64.exe','heroesswitcher.exe'}
QUIET_SECONDS=5
_owner=threading.local()


class ProcessEntry(ctypes.Structure):
    _fields_=[('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),
              ('heap',ctypes.c_size_t),('module',w.DWORD),('threads',w.DWORD),
              ('parent',w.DWORD),('priority',w.LONG),('flags',w.DWORD),('name',w.WCHAR*260)]


kernel=ctypes.WinDLL('kernel32',use_last_error=True)
def api(name,result,*types):
    fn=getattr(kernel,name)
    fn.restype=result
    fn.argtypes=types
    return fn


_create=api('CreateMutexW',w.HANDLE,w.LPVOID,w.BOOL,w.LPCWSTR)
_close=api('CloseHandle',w.BOOL,w.HANDLE)
_snapshot=api('CreateToolhelp32Snapshot',w.HANDLE,w.DWORD,w.DWORD)
_first=api('Process32FirstW',w.BOOL,w.HANDLE,ctypes.POINTER(ProcessEntry))
_next=api('Process32NextW',w.BOOL,w.HANDLE,ctypes.POINTER(ProcessEntry))


def game_running():
    # 一次快照同时检查各个安装目录、不同版本和切换器，避免两次查询之间漏检。
    handle=_snapshot(2,0)
    if handle==ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        row=ProcessEntry()
        row.size=ctypes.sizeof(row)
        more=_first(handle,ctypes.byref(row))
        while more:
            if row.name.lower() in NAMES:
                return True
            more=_next(handle,ctypes.byref(row))
        error=ctypes.get_last_error()
        if error!=18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(error)
        return False
    finally:
        _close(handle)


def ensure_idle():
    if game_running():
        raise ValueError(BUSY)


@contextmanager
def reservation():
    # 以对象是否已存在判重，绝不排队。进程异常退出时系统关闭句柄。
    ctypes.set_last_error(0)
    handle=_create(None,False,MUTEX)
    error=ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    try:
        if error==183:  # ERROR_ALREADY_EXISTS
            raise ValueError(BUSY)
        ensure_idle()
        _owner.active=True
        try:
            yield
        finally:
            _owner.active=False
    finally:
        _close(handle)


def wait_for_exit():
    quiet=None
    while True:
        if game_running():
            quiet=None
        elif quiet is None:
            quiet=time.monotonic()
        elif time.monotonic()-quiet>=QUIET_SECONDS:
            return
        time.sleep(0.5)


def start_switcher(switch,copy,job=None):
    # 直接调用底层入口也必须持锁。
    if not getattr(_owner,"active",False):
        with reservation():
            return start_switcher(switch,copy,job)
    ensure_idle()
    result=subprocess.run([str(switch),str(copy),'-offline'],cwd=switch.parent)
    if result.returncode==0 or game_running():
        try:
            if job:job.update('游戏运行或版本切换中',100)
        finally:
            wait_for_exit()
    return result.returncode


def launch(game):
    subprocess.run([sys.executable,'-B','-X','utf8',str(TOOLS/'client.py'),'play',
                    str(game['build']),'--replay',str(game['path'])],check=True,cwd=ROOT)
