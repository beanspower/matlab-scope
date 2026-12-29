"""Progress must reflect actual scanned files/bytes, and report success/errors."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest,sys,hashlib
from unittest.mock import patch
D=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(D/'template'))
import setup23 as app,installer as ins
import test_h23_setup
class Progress(unittest.TestCase):
 def test_counts_and_hash_error(self):
  with TemporaryDirectory() as t:
   p=Path(t)
   data=b'x'*1048576
   (p/'a').write_bytes(data);(p/'b').write_bytes(data)
   h=hashlib.sha256(data).hexdigest();stock={'tdm64/'+k:h for k in 'abc'}
   events=[]
   self.assertEqual(app.verify_vendor(ins,p,stock,'tdm64',emit=events.append),['tdm64/c'])
   self.assertIn('0/3',events[0]);self.assertIn('3/3',events[-2]);self.assertIn('2.0 MiB',events[-2]);self.assertIn('1 文件',events[-1])
   (p/'b').write_bytes(b'changed')
   with self.assertRaises(RuntimeError):app.verify_vendor(ins,p,stock,'tdm64',emit=events.append)
 def test_heartbeat(self):
  import time
  events=[]
  with app.stage(events.append,'test',heartbeat=.01):time.sleep(.055)
  self.assertTrue(any('已等待' in s for s in events));self.assertIn('完成',events[-1])
  with self.assertRaises(ValueError):
   with app.stage(events.append,'failure',heartbeat=.01):raise ValueError('bad')
  self.assertEqual(events[-1],'failure')
 def test_root_launcher_no_success_pause(self):
  for f in (D.parent/'FastScope_Setup.bat',D.parent/'tools/BUILD_Offline.bat'):
   s=f.read_text('ascii')
   self.assertIn('if not "%rc%"=="0" if not defined FASTSCOPE_NO_PAUSE pause',s)
   self.assertEqual(s.count('pause'),1);self.assertIn('exit /b %rc%',s)

class ProgressRun(test_h23_setup.Setup):
 def test_success_error_logs_and_no_input(self):
  with patch('builtins.input',side_effect=AssertionError('unexpected input')):
   self.assertEqual(app.run(ins,self.base,full=True),0)
   logs=sorted((self.r/'logs').glob('*/summary.txt'))
   summary=logs[-1].read_text('utf-8-sig');progress=logs[-1].with_name('progress.txt').read_text()
   self.assertTrue(summary.startswith('Result: OK'))
   for i in range(1,7):self.assertIn(f'[{i}/6]',progress)
   self.assertIn('安装完成',progress)
   with patch.object(ins,'select_auto',side_effect=ValueError('two candidates')):
    with self.assertRaises(ValueError):app.run(ins,self.base)
   logs=list((self.r/'logs').glob('*/summary.txt'));self.assertTrue(any(f.read_text('utf-8-sig').startswith('Result: ERROR') for f in logs))
