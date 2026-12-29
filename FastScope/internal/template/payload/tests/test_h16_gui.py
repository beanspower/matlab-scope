"""H16 authoritative stopped topology; exercise real Qt, owner transport and raw history."""
import json,os,unittest
from pathlib import Path
from PySide6 import QtWidgets as W
from fastscope.gui import OwnerWatch
import test_h15_gui as fixture

class TopologyTests(unittest.TestCase):
 setUpClass=classmethod(fixture.PreviewTest.setUpClass.__func__)
 setUp=fixture.PreviewTest.setUp;tearDown=fixture.PreviewTest.tearDown;close=fixture.PreviewTest.close
 start=fixture.PreviewTest.start;until=fixture.PreviewTest.until;record=fixture.PreviewTest.record
 def test_current_list_is_authoritative_not_append_only(s):
  p=s.record('old',[['gh'],['gl']]);base=Path(p);(base/'layout.enabled').touch()
  old={f.name:f.read_bytes() for f in base.iterdir()}
  w=s.start([p]);watch=OwnerWatch(w);rd,wr=os.pipe();s.addCleanup(os.close,rd);s.addCleanup(os.close,wr);watch.previewRequested.connect(w.configure_preview);watch.start(rd)
  def wiring(ports):
   os.write(wr,b'PREVIEW\t'+json.dumps(dict(ports=ports)).encode().hex().encode()+b'\n')
   s.until(lambda:w.preview.named and w.preview.spec==tuple(map(tuple,ports)))
  def labels():par=w.tree.nodes[p];return [par.child(i).text(0) for i in range(par.childCount())]
  wiring([['gh'],['gl']]);s.until(lambda:w.view_ready)
  w.tree.items[p,'gh'].setText(2,'A');wiring([['gh'],['gl'],['gate']]);s.assertEqual(labels(),['gh','gl','gate']);s.assertEqual(set(w.curves),{(p,'gh'),(p,'gl')})
  wiring([['gh'],[],['gate']]);s.assertEqual(labels(),['gh','gate']);s.assertEqual(w.paths[p],['gh']);s.assertEqual(w.keys,[(p,'gh')]);s.assertEqual(w.tree.items[p,'gh'].text(2),'A')
  s.assertNotIn((p,'gl'),w.curves);s.assertEqual(w.stats_snapshot()[0],((p,'gh'),))
  w.open_calc();s.assertNotIn((p,'gl'),w.calc_codes.values())
  conf=json.loads((base/'layout.current.json').read_text());s.assertNotIn('gl',conf['records'][0])
  w.preview.items[3,1,'gate'].setText(0,'Gate driver');w.tree.click_item(w.preview.items[3,1,'gate'],1)
  w.commit_layout();layout=(base/'layout.current.json').read_bytes()
  # Explicit archive view: same historical file with all channels, non-writing.
  h=w.open_full_history();s.until(lambda:h.view_ready);s.assertFalse(h.owned);s.assertEqual(h.keys,[(p,'gh'),(p,'gl')]);s.assertEqual(h.engine.runs[p].nearest('gl',3),(3,203))
  h.tree.click_item(h.tree.items[p,'gh'],1);h.commit_layout();h.close();s.assertEqual((base/'layout.current.json').read_bytes(),layout)
  w.close();s.ws.remove(w);w=s.start([p]);w.configure_preview({'ports':[['gh'],[],['gate']]});s.until(lambda:w.view_ready)
  s.assertEqual(labels(),['gh','Gate driver']);s.assertFalse(w.tree.is_on(w.preview.items[3,1,'gate']))
  w.configure_preview({'ports':[['reconnected'],[],['gate']]});s.assertEqual(labels(),['reconnected','Gate driver']);s.assertFalse(w.curves);s.assertEqual(w.keys,[])
  w.configure_preview({'ports':[[],[],[]]});s.assertEqual(labels(),[]);s.assertFalse(w.curves);s.assertFalse(w.layout_data()['pending_channels'])
  w.configure_preview({'ports':[]});s.assertEqual(labels(),[])
  for f,d in old.items():s.assertEqual((base/f).read_bytes(),d)
 def test_opaque_connected_vector_then_compile(s):
  w=s.start();w.configure_preview({'ports':[[],['未命名信号 (P2)']]})
  s.assertEqual(len(w.preview.items),1);s.assertFalse(w.curves)
  p=s.record('compiled',[['compiled_1'],['compiled_2[1]','compiled_2[2]']]);doc=json.loads((Path(p)/'manifest.json').read_text());doc['groups'][0]['connected']=False;doc['groups'][1]['connected']=True;(Path(p)/'manifest.json').write_text(json.dumps(doc))
  w.request_switch(p,'-');s.until(lambda:w.view_ready)
  s.assertNotIn((p,'compiled_1'),w.curves);s.assertEqual(len(w.curves),2);s.assertFalse(w.preview.items)
  w.configure_preview({'ports':[[],['未命名信号 (P2)']]});s.assertEqual(len(w.preview.items),1);s.assertFalse(w.curves)
 def test_saved_alias_never_moves_to_different_port(s):
  p=s.record('first',[['gh'],['gl']]);w=s.start([p]);s.until(lambda:w.view_ready)
  w.tree.items[p,'gh'].setText(0,'old gate');layout=w.layout_data()
  q=s.record('second',[['gl'],['gh']]);v=s.start([q]);s.until(lambda:v.view_ready);v.apply_layout(layout)
  s.assertEqual(v.tree.items[q,'gh'].text(0),'gh');s.assertEqual(v.tree.items[q,'gl'].text(0),'gl')
 def test_canonical_vs_owned_display_same_samples(s):
  p=s.record('capture',[['trendsamp'],['vecA','vecB']]);file=Path(p)/'manifest.json';doc=json.loads(file.read_text())
  for g,labels in zip(doc['groups'],[['gh'],['gate[1]','gate[2]']]):g.update(connected=True,displayNames=labels)
  file.write_text(json.dumps(doc));w=s.start([p]);s.until(lambda:w.view_ready)
  s.assertEqual([w.tree.items[k].text(0) for k in w.keys],['gh','gate[1]','gate[2]'])
  w.configure_preview({'ports':[['gh'],['gate[1]','gate[2]']]})
  s.assertFalse(w.preview.items);s.assertEqual(w.keys[0],(p,'trendsamp'));s.assertEqual(w.engine.runs[p].nearest('trendsamp',3),(3,103))
  w.configure_preview({'ports':[['changed'],[]]});s.assertFalse(w.keys);s.assertEqual(w.preview.node.child(0).text(0),'changed')
  h=w.open_full_history();s.until(lambda:h.view_ready);s.assertEqual([h.tree.items[k].text(0) for k in h.keys],['trendsamp','vecA','vecB'])
