"""Known failed R2016a record_generated(mexpath) recovery. No actual MATLAB process."""
import datetime as dt
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import installer as ins

BODY="""ERROR
R2016a: build C MEX with the R2016a-compatible toolchain
出错 fastscope_setup_release>filedigest (line 86)
出错 fastscope_setup_release>record_generated (line 74)
出错 fastscope_setup_release (line 31)
        record_generated(mexpath);
"""

def pe():
    b=bytearray(4096); b[:2]=b'MZ';struct.pack_into('<I',b,60,128);b[128:134]=b'PE\0\0\x64\x86'
    struct.pack_into('<HH',b,150,0x2002,0x020b)
    words=b'mexFunction\0fastscope_prepare\0FastScope: nonfinite capture time.\0FastScope: allocation failed.\0'
    b[256:256+len(words)]=words
    return bytes(b)

class Unmarked(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);base=Path(tmp.name)
        self.src=base/'payload/matlab';self.root=base/'v0.1.1-r2016a'
        self.dst=self.root/'releases/R2016a/matlab'
        self.src.mkdir(parents=True);self.dst.mkdir(parents=True)
        self.setup=self.dst/'fastscope_setup_release.m'
        self.binary=self.dst/'fastscope_capture.mexw64'
        self.setup.write_bytes(b'old');(self.src/self.setup.name).write_bytes(b'new')
        for p in (self.src,self.dst):
            (p/'fastscope_capture.c').write_bytes(b'correct C')
            (p/'unrelated.h').write_bytes(b'keep')
        digest=lambda x:hashlib.sha256(x).hexdigest()
        scope=patch.multiple(ins,_CAPTURE_NEW_SHA=digest(b'correct C'),_SETUP_OLD_SHA=digest(b'old'),_SETUP_NEW_SHA=digest(b'new'))
        scope.start();self.addCleanup(scope.stop)
        self.stamp=dt.datetime.now().replace(microsecond=0)-dt.timedelta(seconds=10)
        self.log=self.root/'logs'/('repair_'+self.stamp.strftime('%Y%m%d_%H%M%S')+'_fcca694b')
        self.log.mkdir(parents=True)
        self.status=self.log/'R2016a.status.txt';self.status.write_text(BODY,encoding='utf-8-sig')
        self.binary.write_bytes(pe())
        os.utime(self.binary,(self.stamp.timestamp()+3,)*2)
        self.current=self.root/'logs'/('repair_'+(self.stamp+dt.timedelta(seconds=11)).strftime('%Y%m%d_%H%M%S')+'_1234abcd')
        self.current.mkdir()
    def deploy(self):ins.deploy(self.src,self.dst,self.current)
    def test_known_build_is_preserved_not_loaded(self):
        self.deploy()
        self.assertEqual(self.setup.read_bytes(),b'new');self.assertFalse(self.binary.exists())
        backups=list(self.dst.glob('FastScope_unmarked_MEX_backup_*/*.bak'))
        self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),pe())
        self.assertEqual(next(self.dst.glob('*.before-r2016a-digest-fix.bak')).read_bytes(),b'old')
        self.deploy();self.assertEqual(len(list(self.dst.glob('FastScope_unmarked_MEX_backup_*'))),1)
    def test_interrupted_setup_copy_already_new(self):
        self.setup.write_bytes(b'new');self.deploy()
        self.assertFalse(self.binary.exists());self.assertFalse(list(self.dst.glob('*.before-r2016a-digest-fix.bak')))
    def test_refuses_mismatched_status_then_partial_newer_run(self):
        self.status.write_text(BODY.replace('mexpath','libpath'),encoding='utf-8')
        with self.assertRaises(RuntimeError):self.deploy()
        self.assertEqual(self.setup.read_bytes(),b'old');self.assertTrue(self.binary.exists())
        self.status.write_text(BODY,encoding='utf-8')
        later=self.root/'logs'/('repair_'+(self.stamp+dt.timedelta(seconds=4)).strftime('%Y%m%d_%H%M%S')+'_ccffee00');later.mkdir()
        (later/'R2016a.matlab.log').touch()
        with self.assertRaises(RuntimeError):self.deploy()
        self.assertEqual(self.setup.read_bytes(),b'old');self.assertFalse(list(self.dst.glob('*.bak')))
    def test_mtime_and_unrelated_content(self):
        os.utime(self.binary,(self.stamp.timestamp()-80,)*2)
        with self.assertRaises(RuntimeError):self.deploy()
        os.utime(self.binary,(self.stamp.timestamp()+3,)*2)
        (self.dst/'unrelated.h').write_text('modified')
        with self.assertRaises(RuntimeError):self.deploy()
        self.assertTrue(self.binary.exists());self.assertEqual(self.setup.read_bytes(),b'old')
    def test_fake_dll_and_checksum_conflict(self):
        self.binary.write_bytes(pe().replace(b'fastscope_prepare',b'fastscope_pretend'))
        with self.assertRaises(RuntimeError):self.deploy()
        self.binary.write_bytes(pe())
        self.binary.with_name(self.binary.name+'.fastscope-checksum').write_text('unknown')
        with self.assertRaises(RuntimeError):self.deploy()
        self.assertTrue(self.binary.exists());self.assertEqual(self.setup.read_bytes(),b'old')

if __name__=='__main__':unittest.main()
