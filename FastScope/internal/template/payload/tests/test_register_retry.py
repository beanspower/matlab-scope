"""Registration-only retry must not alter previously validated binary/library files."""
import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import installer as ins


class RegisterRetry(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); base=Path(temp.name)
        self.root=base/'v0.1.1-r2016a'; self.src=base/'payload/matlab'; self.src.mkdir(parents=True)
        self.dst=self.root/'releases/R2016a/matlab'; self.dst.mkdir(parents=True)
        self.name='fastscope_register_release.m'; self.old=self.dst/self.name
        self.old.write_bytes(b'old');(self.src/self.name).write_bytes(b'new')
        for f in (self.src,self.dst):(f/'fastscope_setup_release.m').write_text('unchanged setup')
        self.gen=[]
        for name in ('fastscope_capture.mexw64','FastScope.slx'):
            p=self.dst/name;p.write_bytes(name.encode())
            tag=self.dst/(name+'.fastscope-checksum');tag.write_text(ins._sha(p));self.gen.extend([p,tag])
        self.stamp=self.dst/'fastscope_capture.mexw64.passed-smoke';self.stamp.write_text(ins._sha(self.gen[0]));self.gen.append(self.stamp)
        h=lambda b:hashlib.sha256(b).hexdigest()
        p=patch.multiple(ins,_REGISTER_OLD_SHA=h(b'old'),_REGISTER_NEW_SHA=h(b'new'))
        p.start();self.addCleanup(p.stop)

    def test_smoked_release_dispatch(self):
        earlier=self.root/'logs/repair_20261222_124800_1234abcd';earlier.mkdir(parents=True)
        (earlier/'R2016a.status.txt').write_text("ERROR\nR2016a: register library for future MATLAB sessions\nstartup resolves to variable.",encoding='utf-8')
        current=self.root/'logs/repair_20261222_135500_abcdef01';current.mkdir(parents=True)
        original={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in self.gen}
        def matlab(args,**kw):
            self.assertIn('fastscope_setup_release',args[-1])
            self.assertEqual(original,{p:(p.read_bytes(),p.stat().st_mtime_ns) for p in self.gen})
            self.assertEqual(self.old.read_bytes(),b'new')
            Path(kw['env']['FASTSCOPE_INSTALL_STATUS']).write_text('OK\nsimulated registration')
            return SimpleNamespace(returncode=0)
        ins.setup_release('R2016a',Path('matlab.exe'),self.root,self.src.parent,current,runner=matlab)
        bak=self.dst/(self.name+'.before-r2016a-startup-fix.bak')
        self.assertEqual(bak.read_bytes(),b'old')
        ins.deploy(self.src,self.dst)
        self.assertEqual(len(list(self.dst.glob('*.bak'))),1)

    def test_wrong_stamp_or_edited_library_blocks_register_replacement(self):
        self.stamp.write_text('wrong')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.old.read_bytes(),b'old')
        self.stamp.write_text(ins._sha(self.gen[0]));self.gen[2].write_text('user-changed library')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertFalse(list(self.dst.glob('*.bak')));self.assertEqual(self.gen[2].read_text(),'user-changed library')

    def test_user_register_edit_or_unrecognized_package_not_overwritten(self):
        self.old.write_text('user edit')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertEqual(self.old.read_text(),'user edit')
        self.old.write_bytes(b'old');(self.src/self.name).write_text('not approved')
        with self.assertRaises(RuntimeError):ins.deploy(self.src,self.dst)
        self.assertFalse(list(self.dst.glob('*.bak')));self.assertEqual(self.old.read_bytes(),b'old')

if __name__=='__main__':unittest.main()
