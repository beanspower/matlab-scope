"""Portable unit tests; these simulate Windows discovery and MATLAB process outcomes."""
import os
from pathlib import Path
import sys
import tempfile
import struct
import unittest
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import installer as ins

class Key:
    def __init__(self,n):self.n=n
    def __enter__(self):return self
    def __exit__(self,*args):pass

class FakeReg:
    HKEY_LOCAL_MACHINE='machine';HKEY_CURRENT_USER='user'
    KEY_WOW64_64KEY=16;KEY_WOW64_32KEY=32;KEY_READ=1
    def __init__(self,p):self.p=p;self.views=set()
    def OpenKey(self,k,n,zero,mode):
        if not isinstance(k,Key):
            self.views.add((k,mode))
            if k=='user' and mode==33 and n==r'SOFTWARE\MathWorks\MATLAB':return Key('base')
            raise OSError
        if k.n=='base' and n=='9.0':return Key(n)
        raise OSError
    def QueryInfoKey(self,k):return (1,0,0)
    def EnumKey(self,k,i):return '9.0'
    def QueryValueEx(self,k,attr):
        if attr=='MATLABROOT':return str(self.p),1
        raise OSError

class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name)

    def create_mat(self,p):
        (p/'bin'/'win64').mkdir(parents=True);(p/'bin'/'matlab.exe').touch()
        pe=bytearray(140);pe[:2]=b'MZ';struct.pack_into('<I',pe,60,128);pe[128:134]=b'PE\0\0\x64\x86'
        (p/'bin'/'win64'/'libmx.dll').write_bytes(pe); return p

    def test_discover_all_sources(self):
        special=self.create_mat(self.d/'odd')
        standard=self.create_mat(self.d/'Program Files'/'MATLAB'/'R2021b')
        custom=self.create_mat(self.d/'custom')
        (custom/'VersionInfo.xml').write_text('<release>R2020a</release>')
        r=FakeReg(special)
        env={'ProgramFiles':str(self.d/'Program Files'),'PATH':os.pathsep.join(map(str,[standard/'bin',custom/'bin']))}
        rows=ins.discover(env,r)
        self.assertEqual([x[0] for x in rows],['R2016a'])
        self.assertEqual(len(r.views),4)
        with patch('builtins.input',return_value=''):self.assertEqual([r for r,p in ins.choose(rows)],['R2016a'])

    def test_no_clobber_and_status(self):
        pkg=self.d/'payload';m=pkg/'matlab';m.mkdir(parents=True)
        (m/'fastscope_setup_release.m').write_text('function fastscope_setup_release; end')
        log=self.d/'log';log.mkdir();root=self.d/'install';exe=self.d/'matlab.exe'
        def runner(cmd,**kw):
            self.assertEqual(cmd[0],str(exe));self.assertIn('-wait',cmd);self.assertIn('fastscope_setup_release',cmd[-1])
            self.assertEqual(kw['env']['FASTSCOPE_EXPECT_RELEASE'],'R2016a')
            Path(kw['env']['FASTSCOPE_INSTALL_STATUS']).write_text('OK\nsuccess')
            return SimpleNamespace(returncode=0)
        self.assertEqual(ins.setup_release('R2016a',exe,root,pkg,log,runner),'OK\nsuccess')
        generated=root/'releases'/'R2016a'/'matlab';ins.deploy(m,generated)
        (generated/'fastscope_setup_release.m').write_text('USER EDIT')
        with self.assertRaises(RuntimeError):ins.deploy(m,generated)
        self.assertEqual((generated/'fastscope_setup_release.m').read_text(),'USER EDIT')
        with self.assertRaisesRegex(RuntimeError,'退出码 0'):
            newlog=self.d/'again';newlog.mkdir(); (generated/'fastscope_setup_release.m').write_text('function fastscope_setup_release; end')
            ins.setup_release('R2016a',exe,root,pkg,newlog,lambda *a,**k:SimpleNamespace(returncode=0))
        with self.assertRaisesRegex(ValueError,'R2016a'):
            ins.setup_release('R2021b',exe,root,pkg,log,runner)

    def test_requires_real_win64_payload(self):
        p=self.create_mat(self.d/'R2016a')
        self.assertIsNotNone(ins.locate(p))
        dll=p/'bin'/'win64'/'libmx.dll'; raw=bytearray(dll.read_bytes());raw[132:134]=b'\x4c\x01';dll.write_bytes(raw)
        self.assertIsNone(ins.locate(p))

    def test_bundled_and_scoped_environment(self):
        pkg=self.d/'payload';root=self.d/'root';m=pkg/'matlab';m.mkdir(parents=True)
        (m/'fastscope_setup_release.m').touch()
        tool=pkg/'toolchain'/'tdm64'/'bin';tool.mkdir(parents=True);(tool/'gcc.exe').touch()
        responses={'-dumpmachine':b'x86_64-w64-mingw32', '-dumpversion':b'4.9.2','--version':b'gcc (tdm64-1) 4.9.2'}
        def gcc(argv,**kw):return SimpleNamespace(returncode=0,stdout=responses[argv[1]])
        alias,diag=ins.bundled_compiler(pkg,root,gcc);self.assertIsNotNone(alias);self.assertIn('4.9.2',diag)
        previous=dict(os.environ);log=self.d/'log';log.mkdir()
        def matlab(argv,**kw):
            env=kw['env'];self.assertEqual(env['MW_MINGW64_LOC'],alias);self.assertEqual(env['FASTSCOPE_TDM_ROOT'],alias)
            self.assertEqual(env.get('PATH'),previous.get('PATH'))
            Path(env['FASTSCOPE_INSTALL_STATUS']).write_text('OK\n');return SimpleNamespace(returncode=0)
        ins.setup_release('R2016a',self.d/'matlab.exe',root,pkg,log,matlab,toolchain=alias)
        self.assertEqual(dict(os.environ),previous)
        responses['-dumpmachine']=b'i686-w64-mingw32'
        self.assertIsNone(ins.bundled_compiler(pkg,root,gcc)[0])
        self.assertIsNone(ins.bundled_compiler(self.d/'absent',root,gcc)[0])

    def test_preflight_failure(self):
        with self.assertRaisesRegex(RuntimeError,'42'):
            ins.runtime_check(self.d,lambda *a,**k:SimpleNamespace(returncode=42,stdout=b'bad plugin'))

if __name__=='__main__':unittest.main()
