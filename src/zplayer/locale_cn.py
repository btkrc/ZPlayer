"""仅修改游戏的两个语言键。原始字节按内容备份。"""
import hashlib
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

def variables():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
        folder = os.path.expandvars(winreg.QueryValueEx(key, 'Personal')[0])
    return Path(folder)/'Heroes of the Storm/Variables.txt'

def apply_cn(path=None):
    path = path or variables()
    path.parent.mkdir(parents=True,exist_ok=True)
    raw = path.read_bytes() if path.exists() else b''
    content = raw
    newline = b'\r\n' if b'\r\n' in raw or not raw else b'\n'
    for key in (b'localeidassets',b'localeiddata'):
        content,n = re.subn(rb'(?im)^'+key+rb'[ \t]*=[^\r\n]*',key+b'=zhCN',content)
        if not n:
            content=content.rstrip(b'\r\n')+newline+key+b'=zhCN'+newline
    if raw == content:
        return
    backup=path.parent/'ZPlayerBackups'/hashlib.sha256(raw).hexdigest()/'Variables.txt'
    backup.parent.mkdir(parents=True,exist_ok=True)
    if not backup.exists():
        with backup.open('xb') as f:
            f.write(raw)
    if backup.read_bytes()!=raw:
        raise OSError('语言配置备份校验失败')
    with NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(content)
    if path.exists() and path.read_bytes()!=raw:
        raise OSError('游戏配置已变动，未覆盖')
    os.replace(tmp.name,path)
    return backup

if __name__=='__main__':
    print(apply_cn())
    print([x for x in variables().read_bytes().splitlines() if x.startswith(b'localeid')])
