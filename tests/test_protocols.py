"""在隔离缓存中测试精确协议选择、校验及重试，不访问网络。"""
import base64
import hashlib
import json
import sys
import tempfile
import unittest
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from zplayer import database as db
from zplayer.replays import protocols as proto


class Protocols(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(proto, 'CACHE', self.root/'cache'))
        self.enterContext(patch.multiple(db, DATA=self.root, DB=self.root/'test.sqlite'))
        self.enterContext(patch.object(proto, 'resolve', lru_cache(64)(proto.resolve.__wrapped__)))

    def test_cache(self):
        path = 'heroprotocol/versions/protocol123456.py'
        with patch.object(proto, '_fetch') as fetch:
            source = Path(proto.resolve(91756).__file__).read_bytes()
            fetch.assert_not_called()
            response = dict(type='file', path=path, encoding='base64', size=len(source),
                            content=base64.b64encode(source).decode(),
                            sha=hashlib.sha1(b'blob %d\0' % len(source)+source).hexdigest())
            fetch.return_value = json.dumps(response).encode()
            proto.resolve(123456)
            proto.resolve.cache_clear()
            proto.resolve(123456)
            fetch.assert_called_once_with(path)
            for bad in (dict(sha='0'*40), dict(path='other'), dict(size=1)):
                with self.assertRaises(ValueError):
                    proto._decode(json.dumps(dict(response, **bad)).encode(), path)
            proto.resolve.cache_clear()
            (proto.CACHE/'protocol123456.json').write_bytes(b'bad')
            fetch.side_effect = OSError()
            with self.assertRaises(proto.ProtocolError):
                proto.resolve(123456)

    def test_changed_logic(self):
        source = Path(proto.resolve(91756).__file__).read_bytes()+b'\nraise RuntimeError()\n'
        with patch.object(proto, '_read', side_effect=[OSError(), source]):
            with self.assertRaisesRegex(proto.ProtocolError, '校验失败'):
                proto.resolve(123456)
        self.assertFalse(proto.CACHE.exists())

    def test_validated_build_only(self):
        missing = HTTPError('https://api.github.com', 404, '', {}, None)
        with patch.object(proto, '_fetch', side_effect=missing) as fetch:
            self.assertIs(proto.resolve(98858), proto.resolve(91756))
            self.assertIs(proto.resolve(98858, prepared=True), proto.resolve(91756, prepared=True))
            fetch.assert_called_once()
            with self.assertRaises(proto.ProtocolError):
                proto.resolve(98857)
        proto.resolve.cache_clear()
        with patch.object(proto, '_fetch', side_effect=OSError()):
            self.assertIs(proto.resolve(98858), proto.resolve(91756))

    def test_exact_before_compatible(self):
        with patch.object(proto, '_read', side_effect=[OSError(), Path(proto.resolve(91756).__file__).read_bytes()]):
            self.assertIsNot(proto.resolve(98858), proto.resolve(91756))
        self.assertTrue((proto.CACHE/'protocol98858.json').is_file())
        with patch.object(proto, '_fetch') as fetch:
            proto.resolve(98858, prepared=True)
            fetch.assert_not_called()

    def test_invalid_response_cannot_trigger_compatibility(self):
        with patch.object(proto, '_fetch', return_value=b'{}'):
            with self.assertRaisesRegex(proto.ProtocolError, '校验失败'):
                proto.resolve(98858)

    def test_unpublished(self):
        for n in range(2):
            (self.root/f'{n}.StormReplay').touch()
        missing = HTTPError('https://api.github.com', 404, '', {}, None)
        with patch.object(db, 'read_header', return_value={'base':98859}), \
                patch.object(proto, '_fetch', side_effect=missing) as fetch:
            games, count = db.index(self.root)
            self.assertEqual(count, 2)
            self.assertTrue(all('98859 官方暂未提供' in g['error'] for g in games))
            fetch.assert_called_once_with('heroprotocol/versions/protocol98859.py')
            self.assertEqual(db.index(self.root, retry_protocols=False)[1], 0)
            self.assertEqual(db.index(self.root)[1], 2)
            self.assertEqual(fetch.call_count, 2)
