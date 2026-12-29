"""R2016a library build failure with MEX checksum present and no successful smoke stamp."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import installer as ins


class LibraryRetry(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        t=Path(self.tmp.name);self.root=t/'v0.1.1-r2016a';self.src=t/'payload/matlab';self.src.mkdir(parents=True)
        self.dst=self.root/'releases/R2016a/matlab';self.dst.mkdir(parents=True)
        self.builder=self.dst/'fastscope_build_library.m';self.builder.write_bytes(b'old')
        (self.src/self.builder.name).write_bytes(b'new')
        for d in (self.src,self.dst):(d/'fastscope_setup_release.m').write_bytes(b'unchanged')
        self.bin=self.dst/'fastscope_capture.mexw64';self.bin.write_bytes(b'simulated previously owned MEX')
        self.tag=self.dst/(self.bin.name+'.fastscope-checksum');self.tag.write_text(ins._sha(self.bin))
        self.suffix='.before-r2016a-params-fix.bak'
        h=lambda b:hashlib.sha256(b).hexdigest()
        scope=patch.multiple(ins,_LIBRARY_OLD_SHA=h(b'old'),_LIBRARY_NEW_SHA=h(b'new'))
        scope.start();self.addCleanup(scope.stop)

    def test_dispatch_with_owned_mex_and_no_slx(self):
        run=self.root/'logs/repair_20261222_120000_1234abcd';run.mkdir(parents=True)
        (run/'R2016a.status.txt').write_text("ERROR\nR2016a: build Simulink library\nfastscope_build_library",encoding="utf-8")
        latest=self.root/'logs/repair_20261222_130000_abcdef01';latest.mkdir(parents=True)
        before=(self.bin.read_bytes(),self.bin.stat().st_mtime_ns,self.tag.read_bytes(),self.tag.stat().st_mtime_ns)
        called=[]
        def fake(cmd,**kw):
            called.append(cmd)
            self.assertEqual(self.builder.read_bytes(),b'new')
            self.assertFalse((self.dst/'FastScope.slx').exists())
            self.assertFalse((self.dst/(self.bin.name+'.passed-smoke')).exists())
            self.assertEqual((self.bin.read_bytes(),self.bin.stat().st_mtime_ns,self.tag.read_bytes(),self.tag.stat().st_mtime_ns),before)
            Path(kw['env']['FASTSCOPE_INSTALL_STATUS']).write_text('OK\nsimulated MATLAB dispatch')
            return SimpleNamespace(returncode=0)
        ins.setup_release('R2016a',Path('matlab.exe'),self.root,self.src.parent,latest,runner=fake)
        self.assertEqual(len(called),1)
        self.assertEqual((self.dst/(self.builder.name+self.suffix)).read_bytes(),b'old')
        ins.deploy(self.src,self.dst)
        self.assertEqual(len(list(self.dst.glob('*.bak'))),1)

    def test_unknown_library_or_bad_mex_tag_blocks_before_any_change(self):
        bad=self.dst/'FastScope.slx';bad.write_bytes(b'private file')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(bad.read_bytes(),b'private file');self.assertEqual(self.builder.read_bytes(),b'old')
        self.assertFalse(list(self.dst.glob('*.bak')))
        bad.unlink();self.tag.write_text('wrong digest')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertFalse(list(self.dst.glob('*.bak')));self.assertEqual(self.builder.read_bytes(),b'old')

    def test_different_builder_or_backup_is_preserved(self):
        self.builder.write_bytes(b'edited')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.builder.read_bytes(),b'edited')
        self.builder.write_bytes(b'old');(self.src/self.builder.name).write_bytes(b'unpinned')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.builder.read_bytes(),b'old')
        (self.src/self.builder.name).write_bytes(b'new')
        backup=self.dst/(self.builder.name+self.suffix);backup.write_bytes(b'private backup')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(backup.read_bytes(),b'private backup');self.assertEqual(self.builder.read_bytes(),b'old')

if __name__=='__main__':unittest.main()
