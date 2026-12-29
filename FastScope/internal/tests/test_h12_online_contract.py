"""Protect the released v3 download/cache/selection behavior without networking."""
import sys,hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(D/'template'))
import installer
FROZEN={'INSTALL_Online.bat': 'd6bd42a0a1a92b27121eb9b23ea7e4b564830f1adbf0e57b4334aa6336a49972', 'Build-FastScope.ps1': 'd06518c5fde85cbbf59f692161496e7f00f6e12296412521daa154948f953f79', 'Build-Download.ps1': 'bc4b7f020d7e9d3edae183f6492c5b633fbc9c35fae88a4a2758dcf6aceaf1f1', 'Build-Tdm.ps1': '205215e68ab41fd2ce6c519f278ee1b47bd44d8f279b8858f6597cc8e84f4e07', 'Build-Viewer.ps1': 'ade012ccee1d6056fea623da99bfdb91c36ea2e21797ddc302f68e662b3d794d', 'BUILD_Offline.bat': '8a8975521c1a89ea55d3085ce67c4684a8655d66ebae60c7680519d2caf49078', 'UPDATE_FastScope.bat': '828591d832f64316b698595da6e87312930d421da19258e7bfaad0463527ff2b', 'extract_tdm492.py': '2080418cf8e7fd1a9b7b2149a5f47eaff8bf2bb6fd489da42d03758b072a4ad8'}
class OnlineContract(unittest.TestCase):
 def test_exact_v3_network_code(self):
  for name,digest in FROZEN.items():
   self.assertEqual(hashlib.sha256((D/name).read_bytes()).hexdigest(),digest,name)
 def test_unique_zero_multiple_explicit(self):
  with tempfile.TemporaryDirectory() as td, patch('builtins.input',side_effect=AssertionError("online must not prompt")):
   roots=[]
   for name in ('R2016a','custom','R2016b'):
    p=Path(td)/name;core=p/'bin/win64/libmx.dll';core.parent.mkdir(parents=True);exe=p/'bin/matlab.exe';exe.touch()
    pe=bytearray(96);pe[:2]=b'MZ';pe[60]=64;pe[64:70]=b'PE\0\0\x64\x86';core.write_bytes(pe)
    c=p/'toolbox/matlab/general/Contents.m';c.parent.mkdir(parents=True)
    c.write_text('% Version 9.1 (R2016b)' if name=='R2016b' else '% MATLAB Version 9.0 (R2016a)')
    roots.append(('R2016a',exe))
   a,b,x=roots;self.assertEqual(installer.select_auto([a,x]),[a])
   for rows in ([],[x],[a,b]):
    with self.assertRaises(ValueError):installer.select_auto(rows)
   self.assertEqual(installer.select_auto([a,b],str(b[1])),[b])
   with self.assertRaises(ValueError):installer.select_auto([a,b],str(x[1]))
