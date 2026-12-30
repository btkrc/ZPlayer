"""从本机历史 Root 导出双语名称。只读共享库，输出仅供本地使用。"""
import json
import sqlite3
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from catalog import root, work, decode


def read(db, key):
    e, pack, pos, size = db.execute('select ekey,pack,pos,size from objects where ckey=?', (key,)).fetchone()
    with (root/pack).open('rb') as f:
        f.seek(pos)
        return decode(f.read(size), e.hex(), key.hex())


@lru_cache(None)
def labels(db, key):
    result = {}
    for line in read(db, key).decode('utf-8-sig').splitlines():
        if line.startswith(('Button/Name/', 'Hero/Name/', 'Abil/Name/')) and '=' in line:
            name, value = line.split('=', 1)
            result[name.casefold()] = value.split(' /// ', 1)[0]
    return result


@lru_cache(None)
def faces(db, key):
    result = {}
    data = read(db, key)
    if b'<CTalent ' in data:
        tree = ET.fromstring(data)
        overrides = {button.get('id'): button.find('Name').get('value')
                     for button in tree.iter('CButton') if button.find('Name') is not None}
        for talent in tree.iter('CTalent'):
            face = talent.find('Face')
            if talent.get('id') and face is not None and face.get('value'):
                button = face.get('value')
                result[talent.get('id').lower()] = (overrides.get(button) or 'Button/Name/'+button).lower()
    return result


def extract(db, key, folder):
    raw = read(db, bytes.fromhex(key))
    binary, table = folder/'root.bin', folder/'names.tsv'
    binary.write_bytes(raw)
    subprocess.run([work/'mar.exe', binary, table], check=True)
    packages, files = {}, {}
    for line in table.read_text('utf8').splitlines():
        part, i, name = line.split('\t', 2)
        if part == '0':
            packages[int(i)] = name
        elif name.endswith('gamestrings.txt') or (name.startswith('gamedata/') and
                name.endswith('.xml') and (name.count('/') == 1 or
                name.startswith('gamedata/heroes/') and name.count('/') == 3)):
            files[int(i)] = name
    offset, count = struct.unpack_from('<II', raw, 32)
    cn, en, buttons = {}, {}, {}
    j = 0
    for flags, k, size in struct.iter_unpack('<I16sI', raw[offset:offset+count*24]):
        if j in files:
            package = packages[flags & 0xffffff]
            if package.startswith(('mods/heroesdata.', 'mods/heromods/', 'mods/heroes.')):
                if files[j].endswith('.txt'):
                    if '/zhcn.' in package:
                        cn.update(labels(db, k))
                    if '/enus.' in package:
                        en.update(labels(db, k))
                elif '/base.' in package:
                    buttons.update(faces(db, k))
        if flags & 0x80000000:
            j += 1
    heroes = {cn[k]: en[k] for k in sorted(cn.keys() & en.keys()) if k.startswith('hero/')}
    talents = {}
    for id_, name in buttons.items():
        if name in cn and name in en:
            talents[id_] = [cn[name], en[name]]
    return dict(heroes=heroes, talents=talents)


if __name__ == '__main__':
    roots = json.loads((work/'reports/roots.json').read_text())
    directory = work/'assets'/'names'
    directory.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect((root/'library/objects.sqlite').as_uri()+'?mode=ro',uri=True)) as db, tempfile.TemporaryDirectory(dir=work) as temp:
        for build in sorted(roots, reverse=True):
            key, = roots[build]
            names = extract(db, key, Path(temp))
            print(build, len(names['heroes']), len(names['talents']), flush=True)
            target = directory/(key+'.json')
            tmp = target.with_suffix('.tmp')
            tmp.write_text(json.dumps(names, ensure_ascii=False), 'utf8')
            tmp.replace(target)
