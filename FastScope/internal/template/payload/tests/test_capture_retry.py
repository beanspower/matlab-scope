"""Exercise retry boundaries with simulated digests; pins checked by release build."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import installer as ins


class CaptureRetry(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name)
        self.src=p/'payload'/'matlab'
        self.dst=p/'FastScope'/'v0.1.1-r2016a'/'releases'/'R2016a'/'matlab'
        for d in (self.src,self.dst):d.mkdir(parents=True); (d/'keep.h').write_bytes(b'accepted')
        self.new=self.src/'fastscope_capture.c';self.old=self.dst/self.new.name
        self.back=self.dst/(self.old.name+'.before-r2016a-macro-fix.bak')
        self.new.write_bytes(b'new');self.old.write_bytes(b'old')
        self.patcher=mock.patch.multiple(ins,_CAPTURE_OLD_SHA=hashlib.sha256(b'old').hexdigest(),
                                          _CAPTURE_NEW_SHA=hashlib.sha256(b'new').hexdigest())
        self.patcher.start();self.addCleanup(self.patcher.stop)

    def test_source_only_and_idempotent(self):
        ins.deploy(self.src,self.dst)
        self.assertEqual(self.back.read_bytes(),b'old');self.assertEqual(self.old.read_bytes(),b'new')
        ins.deploy(self.src,self.dst)
        self.assertEqual(len(list(self.dst.glob('*.bak'))),1)

    def test_conflicts_preserve_all_files(self):
        (self.dst/'keep.h').write_bytes(b'mine')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertFalse(self.back.exists());self.assertEqual(self.old.read_bytes(),b'old')
        (self.dst/'keep.h').write_bytes(b'accepted')
        self.new.write_bytes(b'unapproved update')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.old.read_bytes(),b'old')
        self.new.write_bytes(b'new');self.old.write_bytes(b'user revision')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.old.read_bytes(),b'user revision');self.assertFalse(self.back.exists())

    def test_mex_and_preexisting_backup_untouched(self):
        b=self.dst/'fastscope_capture.mexw64';b.write_bytes(b'private')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertFalse(self.back.exists());self.assertEqual(b.read_bytes(),b'private')
        b.unlink();self.back.write_bytes(b'personal backup')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.old.read_bytes(),b'old');self.assertEqual(self.back.read_bytes(),b'personal backup')

if __name__=='__main__':unittest.main()
