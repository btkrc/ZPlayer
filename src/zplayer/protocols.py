"""优先精确匹配基础版本。远端文件仅作为协议表读取，从不导入缓存目录。"""
import ast
import base64
import hashlib
import importlib.util
import json
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import FunctionType, SimpleNamespace
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from http.client import HTTPException

import heroprotocol

CACHE = Path(__file__).resolve().parents[2] / 'runtime/protocols'
API = 'https://api.github.com/repos/Blizzard/heroprotocol/contents/'
RAW = 'https://raw.githubusercontent.com/Blizzard/heroprotocol/master/'
LIMIT = 256 * 1024
# 只纳入用真实录像逐流对照过的基础版本，不按版本大小推断。
# 98858 对照样本来自 Heroes Lounge 27928，事件数与 StormReplayParser 2.5.0 一致。
COMPATIBLE = {98858: 91756}


class ProtocolError(Exception):
    """可在重新扫描时重试的协议错误。"""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _read(url):
    request = Request(url, headers={'User-Agent': 'ZPlayer'})
    with build_opener(_NoRedirect).open(request, timeout=12) as response:
        return response.read(LIMIT + 1)


def _fetch(path):
    try:
        return _read(API + path)
    except HTTPError as exc:
        if exc.code not in (403, 429, 500, 502, 503, 504):
            raise
    except (OSError, HTTPException):
        pass
    # API 匿名请求受限时，同一官方仓库的原始文件服务仍可能可用。
    # 此处通过 HTTPS 确认来源，本地计算的摘要仅用于复读时发现缓存损坏。
    source = _read(RAW + path)
    return json.dumps(dict(path=path, type='file', encoding='base64', size=len(source),
                           content=base64.b64encode(source).decode('ascii'),
                           sha256=hashlib.sha256(source).hexdigest())).encode()


def _tables(source):
    tables, logic = {}, []
    for node in ast.parse(source.decode('utf-8-sig')).body:
        if isinstance(node, ast.Assign):
            target, = node.targets
            if target.id in tables:
                raise ValueError
            tables[target.id] = ast.literal_eval(node.value)
        else:
            logic.append(ast.dump(node))
    return tables, logic


@lru_cache(maxsize=1)
def _template():
    # 只复用本地生成器的通用解码函数。若官方修改算法，停止加载并提示升级。
    module = _installed(91756)
    tables, logic = _tables(Path(module.__file__).read_bytes())
    return module, tables, logic


def _decode(raw, path):
    if len(raw) > LIMIT:
        raise ValueError
    info = json.loads(raw)
    source = base64.b64decode(''.join(info['content'].split()), validate=True)
    blob = b'blob %d\0' % len(source) + source
    valid = (info['sha'] == hashlib.sha1(blob).hexdigest() if 'sha' in info
             else info['sha256'] == hashlib.sha256(source).hexdigest())
    if (info['type'] != 'file' or info['encoding'] != 'base64' or info['path'] != path
            or info['size'] != len(source) or not valid):
        raise ValueError
    module, expected, logic = _template()
    tables, actual = _tables(source)
    if (actual != logic or tables.keys() != expected.keys()
            or any(type(v) != type(expected[k]) for k, v in tables.items())):
        raise ValueError
    types = tables['typeinfos']
    allowed = {name for name, _ in expected['typeinfos']}
    if any(name not in allowed for name, _ in types):
        raise ValueError
    if any(not 0 <= v < len(types) for k, v in tables.items() if k.endswith('_typeid')):
        raise ValueError
    # 每个版本独立的全局表，避免并行解析污染已安装协议。
    scope = dict(vars(module), **tables)
    for name, fn in vars(module).items():
        if isinstance(fn, FunctionType) and fn.__module__ == module.__name__:
            scope[name] = FunctionType(fn.__code__, scope, name, fn.__defaults__)
    return SimpleNamespace(**scope)


def _installed(build):
    # 旧包的 versions/__init__.py 依赖 Python 3.12 已移除的 imp。
    name = f'protocol{build}'
    path = Path(heroprotocol.__file__).parent / 'versions' / (name + '.py')
    if path.is_file():
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


@lru_cache(maxsize=64)
def resolve(build, *, prepared=False):
    """精确协议优先。扫描线程已尝试获取协议时，工作进程只读本地文件。"""
    if type(build) is not int or not 0 < build <= 0xffffffff:
        raise ValueError('无效基础版本')
    name = f'protocol{build}'
    local = _installed(build)
    if local:
        return local
    path = f'heroprotocol/versions/{name}.py'
    cache = CACHE / (name + '.json')
    if cache.is_file():
        try:
            with cache.open('rb') as stream:
                return _decode(stream.read(LIMIT + 1), path)
        except Exception:
            pass  # 损坏的缓存不能参与解码，重新获取后才替换。
    fallback = COMPATIBLE.get(build)
    if prepared:
        if fallback:
            return resolve(fallback, prepared=True)
        raise ProtocolError(f'{build} 官方暂未提供对应录像协议，请稍后重新扫描')
    try:
        raw = _fetch(path)
    except HTTPError as exc:
        if fallback and exc.code in (403, 404, 429, 500, 502, 503, 504):
            return resolve(fallback)
        if exc.code == 404:
            raise ProtocolError(f'{build} 官方暂未提供对应录像协议，请稍后重新扫描') from exc
        raise ProtocolError(f'{build} 官方协议服务暂不可用，请稍后重新扫描') from exc
    except (OSError, HTTPException) as exc:
        if fallback:
            return resolve(fallback)
        raise ProtocolError(f'{build} 无法获取录像协议，请联网后重新扫描') from exc
    try:
        module = _decode(raw, path)
    except Exception as exc:
        raise ProtocolError(f'{build} 协议校验失败或格式不兼容，请检查更新') from exc
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=CACHE, delete=False, suffix='.tmp') as tmp:
            tmp.write(raw)
        Path(tmp.name).replace(cache)
    except OSError as exc:
        raise ProtocolError(f'{build} 无法写入协议缓存，请检查磁盘空间和目录权限后重新扫描') from exc
    return module
