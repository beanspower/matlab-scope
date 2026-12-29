"""Narrow upgrade regression: never overwrite / trust an arbitrary missing file."""
import hashlib
from pathlib import Path
import tempfile
import sys
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import installer as ins


class LegacyViewerRepair(unittest.TestCase):
    def test_missing_official_files_only(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/'in'/'viewer';dst=p/'out'/'viewer'
            src.mkdir(parents=True);dst.mkdir(parents=True)
            a,b=list(ins._VIEWER_CACHE_REPAIR)
            raw=b'two official files in this simulated case'
            for name in (a,b):
                (src/name).parent.mkdir(parents=True,exist_ok=True);(src/name).write_bytes(raw)
            (src/'keep').write_bytes(b'unchanged')
            fake=hashlib.sha256(raw).hexdigest()
            with mock.patch.dict(ins._VIEWER_CACHE_REPAIR,{a:fake,b:fake}):
                with self.assertRaises(RuntimeError):ins.deploy(src,dst)
                self.assertFalse((dst/a).exists())
                (dst/'keep').write_bytes(b'unchanged')
                (src/b).write_bytes(b'wrong hash')
                with self.assertRaises(RuntimeError):ins.deploy(src,dst)
                self.assertFalse((dst/a).exists())
                (src/b).write_bytes(raw)
                ins.deploy(src,dst)
                self.assertEqual((dst/a).read_bytes(),raw)
                self.assertEqual((dst/b).read_bytes(),raw)
                (dst/a).write_bytes(b'user-changed')
                with self.assertRaises(RuntimeError):ins.deploy(src,dst)
                self.assertEqual((dst/a).read_bytes(),b'user-changed')
