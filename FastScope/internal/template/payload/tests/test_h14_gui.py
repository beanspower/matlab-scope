"""Real Qt: first pinned prefix while writer appends; empty configured scope; elided paths."""
import os,sys,time,json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'viewer'))
import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtTest import QTest
from fastscope.gui import ScopeWindow,OwnerWatch,interval_job
from fastscope.data import Run
class T(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.app=W.QApplication.instance() or W.QApplication([]);c.app.setQuitOnLastWindowClosed(False)
 def setUp(s):s.tmp=tempfile.TemporaryDirectory();s.addCleanup(s.tmp.cleanup);s.p=Path(s.tmp.name)/('project_name_'*7)/'Scope1';s.p.mkdir(parents=True);s.w=ScopeWindow(owned=True,ports=2);s.w.resize(1000,560);s.w.show();s.addCleanup(s.close)
 def close(s):s.w.close();s.app.processEvents();s.w.executor.shutdown(wait=True);s.w.stats_executor.shutdown(wait=True)
 def until(s,cb):
  deadline=time.monotonic()+20
  while time.monotonic()<deadline:
   s.app.processEvents();QTest.qWait(10)
   if cb():return
  s.fail(s.w.stage+' / '+s.w.info.toPlainText())
 def make(s,sz):
  (s.p/'manifest.json').write_text(json.dumps({'version':1,'groups':[{'names':['signal'],'file':'g.bin'}]}))
  s.add(0,sz)
 def add(s,first,num):
  with (s.p/'g.bin').open('ab') as f:
   for j in range(first,first+num,100000):
    t=np.arange(j,min(j+100000,first+num),dtype=float);np.c_[t*1.e-6,t].astype('<f8').tofile(f)
 def test_fixed_100MB_does_not_chase_150MB(s):
  n=6250000;m=n//2;s.make(n);w=s.w;orig=Run.prepare_index;entered=threading.Event();go=threading.Event();p=str(s.p)
  def gate(r,**kw):
   entered.set()
   if not go.wait(8):raise RuntimeError('test gate timeout')
   return orig(r,**kw)
  with patch.object(Run,'prepare_index',gate):
   w.open_run(p);s.until(entered.is_set);s.add(n,m);go.set()
   s.until(lambda:w.view_ready)
  s.assertFalse(w.follow.isChecked());s.assertEqual(w.counts[p],(n,));s.assertAlmostEqual(w.bounds[p][1],(n-1)*1e-6)
  w.plots[0].setXRange(0,10,padding=0);QTest.qWait(500);s.assertEqual(w.counts[p],(n,));s.assertAlmostEqual(w.curves[p,'signal'].xData[-1],(n-1)*1e-6)
  w.cursors.setChecked(True);w.lines[0][1].setValue(9);s.until(lambda:w.points.item(0,2) and float(w.points.item(0,2).text())==n-1)
  rows=interval_job([(p,'signal')],6.249990,9.37,None,{(p,'signal'):'linear'},threading.Event(),dict(w.counts));s.assertEqual(rows[0][2]['max'],n-1)
  w.refresh_once();s.until(lambda:w.counts[p]==(n+m,));s.assertFalse(w.follow.isChecked())
  s.add(n+m,2000);QTest.qWait(400);s.assertEqual(w.counts[p],(n+m,));w.follow.setChecked(True);s.until(lambda:w.counts[p]==(n+m+2000,))
  w.follow.setChecked(False);s.add(n+m+2000,1000);QTest.qWait(420);s.assertEqual(w.counts[p],(n+m+2000,))
 def test_ports_pipe_switch_and_path(s):
  w=s.w;s.assertEqual(w.config_node.childCount(),0);s.assertFalse(w.keys);s.assertIn('等待仿真',w.stage)
  rd,wr=os.pipe();s.addCleanup(os.close,rd);s.addCleanup(os.close,wr);watch=OwnerWatch(w);watch.configRequested.connect(w.configure_ports);watch.switchRequested.connect(w.request_switch);watch.start(rd)
  os.write(wr,b'CONFIG\t4\n');s.until(lambda:w.configured_ports==4 and w.config_node.childCount()==0);s.assertTrue(w.config_node.isExpanded());s.assertFalse(w.keys)
  s.make(0);token='0123456789abcdef'*2;os.write(wr,('SWITCH\t'+token+'\t'+str(s.p).encode().hex()+'\n').encode());s.until(lambda:'等待仿真首批数据' in w.stage)
  s.assertFalse(w.follow.isChecked());s.add(0,8);s.until(lambda:w.view_ready);s.add(8,10);QTest.qWait(400);s.assertEqual(w.counts[str(s.p)],(8,))
  s.assertEqual(w.token,token);s.assertTrue(w.sync.isEnabled());s.assertEqual(w.keys,[(str(s.p),'signal')])
  os.write(wr,b'CONFIG\t5\n');s.until(lambda:w.configured_ports==5 and w.config_node.childCount()==1);s.assertEqual(len(w.keys),1)
  path=w.path_label;s.assertEqual(path.toolTip(),str(s.p));path.setFixedWidth(145);s.app.processEvents();s.assertIn('…',path.text());s.assertNotEqual(path.text(),str(s.p));path.copy_path();s.assertEqual(s.app.clipboard().text(),str(s.p))
  path.setFixedWidth(1300);s.app.processEvents();s.assertTrue(path.text().endswith(str(s.p)))
 def test_grouped_record_scope_and_channel_eyes(s):
  w=s.w;parent=Path(s.tmp.name)/'FastScopeRuns'/'261223_173012';parent.mkdir(parents=True)
  s.p=parent/'Primary';s.p.mkdir();s.make(100);first=str(s.p)
  s.p=parent/'Secondary';s.p.mkdir();s.make(100);second=str(s.p)
  w.open_run(first);s.until(lambda:w.view_ready)
  doc=w.tree.records[(str(parent),True)];s.assertEqual(doc.childCount(),1);s.assertEqual(set(w.paths),{first});s.assertEqual(w.tree.nodes[first].parent(),doc)
  with patch.object(W.QInputDialog,'getItem',return_value=('Secondary',True)):w.choose_sibling(parent)
  s.until(lambda:len(w.paths)==2 and doc.childCount()==2)
  w.tree.click_item(w.tree.nodes[first],1);s.assertEqual({k[0] for k in w.curves},{second})
  w.tree.click_item(doc,1);s.assertEqual(len(w.curves),2);w.tree.click_item(doc,1);s.assertEqual(len(w.curves),0)
  w.tree.click_item(w.tree.items[(first,'signal')],1);s.assertEqual(set(w.curves),{(first,'signal')})
  w.table.selectRow(w.keys.index((second,'signal')));w.remove_run();s.assertEqual(doc.childCount(),1)
