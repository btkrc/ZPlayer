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

_keys = (b'localeidassets', b'localeiddata')

def configured(locale, path=None):
    """逐项核对语言键，缺失或重复值冲突时不推断引擎会选哪一项。"""
    try:
        lines = (path or variables()).read_text('utf-8-sig').lower().splitlines()
    except (OSError, UnicodeError, ImportError):
        return False
    pairs = [line.partition('=') for line in lines]
    return all({v.strip() for k, sep, v in pairs if sep and k.strip() == key.decode()} == {locale.lower()}
               for key in _keys)

LOCALES = ('zhCN', 'enUS')
_tag = re.compile(rb'\b([a-zA-Z]{4})(\s+(?:text|speech))\b')

def tag_locale(info):
    """只接受一对相同且受支持的文本、语音标签。"""
    fields = info.partition(b'\n')[2].split(b'|')
    if len(fields) <= 8:
        return None
    tags = _tag.findall(fields[8])
    if len(tags) == 2 and {kind.strip() for _,kind in tags} == {b'text', b'speech'}:
        for locale in LOCALES:
            if all(code == locale.encode() for code,_ in tags):
                return locale
    return None

def localized_info(info, locale):
    """只替换 Tags 字段内的语言代码，保留原始换行、版本键及其他字段。"""
    if locale not in LOCALES or not tag_locale(info):
        raise ValueError('游戏语言标签异常')
    header, sep, body = info.partition(b'\n')
    fields = body.split(b'|')
    fields[8] = _tag.sub(lambda m: locale.encode()+m[2], fields[8])
    return header+sep+b'|'.join(fields)

def apply_locale(locale, path=None):
    """原子更新游戏语言键，首次改动前按原始字节备份。"""
    if locale not in LOCALES:
        raise ValueError('游戏语言标签异常')
    path = path or variables()
    path.parent.mkdir(parents=True,exist_ok=True)
    raw = path.read_bytes() if path.exists() else b''
    bom = raw[:3] if raw.startswith(b'\xef\xbb\xbf') else b''
    content = raw[len(bom):]
    newline = b'\r\n' if b'\r\n' in raw or not raw else b'\n'
    for key in _keys:
        content,n = re.subn(rb'(?im)^[ \t]*'+key+rb'[ \t]*=[^\r\n]*',key+b'='+locale.encode(),content)
        if not n:
            content=content.rstrip(b'\r\n')+newline+key+b'='+locale.encode()+newline
    content = bom + content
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
