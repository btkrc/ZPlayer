"""为原版 Switcher 提供只暴露目标引擎的启动目录，不改动共享客户端。"""
import _winapi
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
from .locale_cn import localized_info, tag_locale


def _reject(path):
    raise ValueError(f'路径异常或目标已存在 {path}')


def _directory(path):
    # 逐级建立普通目录，禁止在未知联接下创建文件。
    if not os.path.lexists(path):
        path.mkdir()
    if not path.is_dir() or path.is_junction() or path.resolve() != path:
        _reject(path)


def _junction(path, target):
    if not target.is_dir() or target.resolve() != target:
        _reject(target)
    if not os.path.lexists(path):
        _winapi.CreateJunction(str(target), str(path))
    if not path.is_junction() or path.resolve() != target or not path.samefile(target):
        _reject(path)


def build_info(folder: Path, build: str) -> tuple[bytes, str]:
    """返回已核对版本的配置原文和 BuildConfig 键。"""
    if not re.fullmatch(r'[1-9][0-9]{3,7}', build):
        raise ValueError('非法版本号')
    source = folder / (build + '.info')
    if source.resolve() != source or not source.is_file():
        _reject(source)
    raw = source.read_bytes()
    lines = raw.decode('utf-8-sig').splitlines()
    fields = lines[1].split('|') if len(lines) == 2 else []
    if (len(fields) < 12 or fields[1] != '1' or fields[7] != '127.0.0.1'
            or not re.fullmatch('[0-9a-f]{32}', fields[2])
            or not fields[11].endswith('.' + build)):
        raise ValueError('当前配置与首启版本不符')
    return raw, fields[2]


def prepare(folder: Path, client: Path, build: str, info: bytes, locale: str) -> Path:
    """调用者持有播放锁和增量锁。只使用已通过 Root 校验的配置快照。"""
    for path in (folder, client):
        if path.resolve() != path:
            _reject(path)
    if build_info(folder, build)[0] != info:
        raise ValueError('当前配置与首启版本不符')
    target = localized_info(info, locale)
    profiles = folder / 'profiles'
    profile = profiles / build
    versions = profile / 'Versions'
    base = 'Base' + build
    for path in (profiles, profile, versions):
        _directory(path)

    # 将整个 Versions 联接过去会使切换器重新选择最高版本。
    for entry in versions.iterdir():
        if entry.name != base:
            _reject(entry)
    for entry in profile.iterdir():
        if entry.name not in ('HeroesData', 'Support64', 'Versions', '.build.info'):
            _reject(entry)
    for rel in (Path('HeroesData'), Path('Support64'), Path('Versions') / base):
        _junction(profile / rel, client / rel)

    active = profile / '.build.info'
    if not os.path.lexists(active):
        with active.open('xb') as f:
            f.write(target)
    attrs = active.lstat()
    if (attrs.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not stat.S_ISREG(attrs.st_mode) or attrs.st_nlink != 1):
        _reject(active)
    current = active.read_bytes()
    # 允许旧语言的合法副本，其他任何差异都不能借语言切换覆盖。
    if current != target:
        if localized_info(info, tag_locale(current)) != current:
            raise ValueError('当前配置与首启版本不符')
        with NamedTemporaryFile(dir=profile, delete=False) as tmp:
            pending = Path(tmp.name)
            tmp.write(target)
        try:
            if active.read_bytes() != current:
                _reject(active)
            os.replace(pending, active)
        finally:
            pending.unlink(missing_ok=True)
        if active.read_bytes() != target:
            _reject(active)

    switch = profile / 'Support64/HeroesSwitcher_x64.exe'
    engine = versions / base / 'HeroesOfTheStorm_x64.exe'
    for path in (switch, engine):
        if not path.is_file() or path.resolve() != client / path.relative_to(profile):
            _reject(path)
    # 必须传逻辑路径及其父目录，resolve 后启动会丢失当前版本的目录视图。
    return switch
