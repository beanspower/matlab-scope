"""Cross-tree update guard tests. No installed MEX or Qt/Windows required."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch
import hashlib,sys,unittest

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'template'))
import installer as ins


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        base=Path(temp.name);self.root=base/'v0.1.1-r2016a'
        self.pkg=base/'source'/'payload';self.mat=self.root/'releases/R2016a/matlab'
        self.gui=self.root/'viewer/fastscope/gui.py';self.prep=self.mat/'fastscope_prepare.m'
        self.pgui=self.pkg/'viewer/fastscope/gui.py';self.pprep=self.pkg/'matlab/fastscope_prepare.m'
        originals=[self.gui,self.prep];updates=[self.pgui,self.pprep]
        for f in originals+updates:f.parent.mkdir(parents=True,exist_ok=True)
        for f in originals:f.write_bytes(b'old')
        for f in updates:f.write_bytes(b'new')
        self.owned={}
        for name in ('fastscope_capture.mexw64','FastScope.slx'):
            f=self.mat/name;f.write_bytes(name.encode());tag=f.with_name(name+'.fastscope-checksum')
            tag.write_text(ins._sha(f));self.owned.update({f:f.read_bytes(),tag:tag.read_bytes()})
        stamp=self.mat/'fastscope_capture.mexw64.passed-smoke'
        stamp.write_text(ins._sha(self.mat/'fastscope_capture.mexw64'));self.owned[stamp]=stamp.read_bytes()
        self.log=self.root/'logs/repair_20260101_010101_12345678';self.log.mkdir(parents=True)
        self.old=hashlib.sha256(b'old').hexdigest();self.new=hashlib.sha256(b'new').hexdigest()
        for name in ('fastscope_build_library.m','fastscope_setup_release.m','fastscope_register_release.m','fastscope_open.m'):
            (self.mat/name).write_bytes(b'new');(self.pkg/'matlab'/name).write_bytes(b'new')
        (self.pgui.parent/'calculator.py').write_bytes(b'new')
        (self.pprep.parent/'fastscope_layout.m').write_bytes(b'new')
        (self.pgui.parent/'interval.py').write_bytes(b'new')
        (self.pgui.parent/'h8_ui.py').write_bytes(b'new')
        for file in (self.gui,self.pgui):file.with_name('data.py').write_bytes(b'new')
        for name in ('archive.py','h12_ui.py'):self.pgui.with_name(name).write_bytes(b'new')
        for f in (self.gui,self.pgui):f.with_name('analysis.py').write_bytes(b'new')
        for name in ('peaks.py','h13_sync.py'):self.pgui.with_name(name).write_bytes(b'new')
        self.pprep.with_name('fastscope_cohort.m').write_bytes(b'new')
        self.names=dict(_H20_EXTRA={},_H20_ADDED={},_H19_EXTRA={},_H19_ADDED={},_H19_REQUIRED={},_H15_NEW_VIEWER={},_H15_NEW_MATLAB={},_PEAKS_SHA=self.new,_SYNC_SHA=self.new,_COHORT_SHA=self.new,_ANALYSIS_NEW_SHA=self.new,_UI12_SHA=self.new,_ARCHIVE_SHA=self.new,_DATA_NEW_SHA=self.new,_OPEN_NEW_SHA=self.new,_UI8_SHA=self.new,_INTERVAL_SHA=self.new,_REGISTER_NEW_SHA=self.new,_CALC_SHA=self.new,_LAYOUT_SHA=self.new,_LIBRARY_NEW_SHA=self.new,_SETUP_NEW_SHA=self.new,_GUI_OLD_SHA=self.old,_GUI_NEW_SHA=self.new,_PREPARE_OLD_SHA=self.old,_PREPARE_NEW_SHA=self.new)

    def update(self):
        ins.preflight_installed_update(self.pkg,self.root,self.log)
        ins.deploy(self.pkg/'viewer',self.root/'viewer')
        ins.deploy(self.pkg/'matlab',self.mat,current_log=self.log)

    def test_sources_only_and_idempotence(self):
        with patch.multiple(ins,**self.names):
            self.update();self.update()
        for f in (self.gui,self.prep):
            self.assertEqual(f.read_bytes(),b'new');self.assertEqual(next(f.parent.glob('*.bak')).read_bytes(),b'old')
        for f,v in self.owned.items():self.assertEqual(f.read_bytes(),v)
        self.assertEqual(len(list(self.root.rglob('*.bak'))),2)

    def test_conflict_on_second_tree_no_first_tree_backup(self):
        self.prep.write_text('Customized')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):
            self.update()
        self.assertEqual(self.gui.read_bytes(),b'old');self.assertFalse(list(self.root.rglob('*.bak')))

    def test_no_unverified_new_source_or_bad_tags(self):
        self.pprep.write_bytes(b'unknown')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):self.update()
        self.pprep.write_bytes(b'new')
        (self.mat/'fastscope_capture.mexw64.passed-smoke').write_text('bad')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):self.update()
        self.assertFalse(list(self.root.rglob('*.bak')))

    def test_retry_after_interrupted_viewer_only_migration(self):
        with patch.multiple(ins,**self.names):
            ins.preflight_installed_update(self.pkg,self.root,self.log)
            ins.deploy(self.pkg/'viewer',self.root/'viewer')
            self.assertEqual(self.prep.read_bytes(),b'old')
            self.update()
        self.assertEqual(self.prep.read_bytes(),b'new')
        self.assertEqual(len(list(self.root.rglob('*.bak'))),2)
        self.assertTrue(all(f.read_bytes()==b'old' for f in self.root.rglob('*.bak')))

    def test_tampered_backup_refused_without_writes(self):
        bad=self.gui.with_name(self.gui.name+'.before-h5-zoom-fix.bak');bad.write_bytes(b'custom')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):self.update()
        self.assertEqual(self.gui.read_bytes(),b'old');self.assertEqual(self.prep.read_bytes(),b'old')

    def test_update_entry_runs_runtime_and_release_in_order(self):
        sys.path.insert(0,str(HERE));self.addCleanup(sys.path.remove,str(HERE))
        import repair_r2016a
        (self.mat/'fastscope_capture.c').touch();(self.pkg/'matlab/fastscope_capture.c').touch()
        rt=self.root/'viewer/runtime/python.exe';rt.parent.mkdir(parents=True);rt.touch()
        calls=[]
        def runtime(root):
            self.assertEqual(self.gui.read_bytes(),b'new');calls.append('runtime')
        def setup(rel,exe,root,payload,logdir,**kw):
            self.assertEqual(rel,'R2016a');self.assertEqual(calls,['runtime'])
            ins.deploy(payload/'matlab',self.mat,current_log=logdir);calls.append('setup');return 'simulated acceptance'
        with patch.multiple(ins,**self.names),patch.object(ins,'HERE',self.pkg.parent),patch.object(ins,'discover',return_value=[]),patch.object(ins,'choose',return_value=[('R2016a',Path('matlab.exe'))]),patch.object(ins,'runtime_check',runtime),patch.object(ins,'setup_release',setup):
            self.assertEqual(repair_r2016a.retry(self.root,ins,update=True),0)
        self.assertEqual(calls,['runtime','setup']);self.assertEqual(self.prep.read_bytes(),b'new')

    def test_other_migration_refused_by_update_entry(self):
        a=self.pkg/'matlab/fastscope_register_release.m';b=self.mat/a.name
        a.write_bytes(b'new');b.write_bytes(b'custom')
        with patch.multiple(ins,**self.names,_REGISTER_OLD_SHA=self.old),self.assertRaises(RuntimeError):self.update()
        self.assertEqual(b.read_bytes(),b'custom');self.assertEqual(self.gui.read_bytes(),b'old')
        self.assertFalse(list(self.root.rglob('*.bak')))

    def test_h8_toolbar_customization_or_conflicting_backup_refused(self):
        ui=self.gui.parent/'h8_ui.py';backup=ui.with_name('h8_ui.py.before-h9-toolbar.bak')
        prior=b'original-h8-toolbar';authorized=hashlib.sha256(prior).hexdigest()
        with patch.multiple(ins,**self.names,_UI8_PRIOR_SHA=authorized):
            ui.write_bytes(b'user-edited')
            with self.assertRaises(RuntimeError):self.update()
            self.assertEqual(ui.read_bytes(),b'user-edited');self.assertFalse(backup.exists())
            ui.write_bytes(prior);backup.write_bytes(b'custom original backup')
            with self.assertRaises(RuntimeError):self.update()
            self.assertEqual(self.gui.read_bytes(),b'old')
            self.assertEqual(backup.read_bytes(),b'custom original backup')
            self.assertFalse(any(self.gui.parent.glob('gui.py*.bak')))

    def test_full_clean_deploy_roundtrip(self):
        payload=HERE/'template/payload'
        clean=self.root.parent/'clean'/'v0.1.1-r2016a'
        for sub,d in [('viewer',clean/'viewer'),('matlab',clean/'releases/R2016a/matlab')]:
            src=payload/sub;ins.deploy(src,d);ins.deploy(src,d)
            for rel,digest in ins._h7_targets()[sub].items():self.assertEqual(ins._sha(d/rel),digest)
        self.assertFalse(list(clean.rglob('*.mexw64')));self.assertFalse(list(clean.rglob('*.slx')))

    def test_h11_changed_data_engine_stops_before_gui(self):
        f=self.gui.with_name('data.py');f.write_bytes(b'custom-user-edit')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):self.update()
        self.assertEqual(f.read_bytes(),b'custom-user-edit')
        self.assertEqual(self.gui.read_bytes(),b'old');self.assertFalse(list(self.root.rglob('*.bak')))

    def test_foreign_installed_customization_stops_all_changes(self):
        m=self.mat/'sl_customization.m';m.write_text('user customization')
        self.pkg=HERE/'template/payload'
        clean=self.root.parent/'isolated'/'v0.1.1-r2016a'/'releases'/'R2016a'/'matlab'
        ins.deploy(self.pkg/'matlab',clean)
        custom=clean/'sl_customization.m';custom.write_text('user customization')
        with self.assertRaisesRegex(RuntimeError,'已有其他内容'):ins.deploy(self.pkg/'matlab',clean,current_log=self.log)
        self.assertEqual(custom.read_text(),'user customization')
        self.assertEqual(m.read_text(),'user customization');self.assertFalse(list(self.root.rglob('*.bak')))

    def test_released_h25(self):self._released(25)
    def test_released_h24(self):self._released(24)
    def test_released_h23(self):self._released(23)
    def test_released_h22(self):self._released(22)
    def test_released_h21(self):self._released(21)
    def test_released_h20(self):self._released(20)
    def test_released_h19(self):self._released(19)
    def test_released_h18(self):self._released(18)
    def test_released_h17(self):self._released(17)
    def test_released_h16(self):self._released(16)
    def test_released_h15(self):self._released(15)
    def test_released_h14(self):self._released(14)
    def test_released_h13(self):self._released(13)
    def test_released_h12(self):self._released(12)
    def test_released_h11(self):self._released(11)
    def test_released_h10(self):self._released(10)
    def test_released_h10_cn1(self):self._released(10,'_ChinaOnline')
    def test_released_h10_cn2(self):self._released(10,'_ChinaOnline_v2')
    def test_released_h10_cn3(self):self._released(10,'_ChinaOnline_v3')
    def test_released_h9(self):self._released(9)
    def test_released_h8(self):self._released(8)
    def test_released_h1(self):self._released(1)
    def test_released_h2(self):self._released(2)
    def test_released_h3(self):self._released(3)
    def test_released_h7(self):self._released(7)

    def test_released_h4_to_current_exact_bytes(self):
        self._released(4)

    def test_released_h5_to_current_exact_bytes(self):
        self._released(5)

    def test_released_h6_to_current_exact_bytes(self):
        self._released(6)

    def test_additions_refuse_overwrite_and_verify_source(self):
        helper=self.mat/'fastscope_layout.m'
        helper.write_bytes(b'user file')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):self.update()
        self.assertFalse((self.gui.parent/'calculator.py').exists());self.assertEqual(helper.read_bytes(),b'user file')
        helper.unlink();(self.pgui.parent/'calculator.py').write_bytes(b'wrong')
        with patch.multiple(ins,**self.names),self.assertRaises(RuntimeError):self.update()
        self.assertEqual(self.gui.read_bytes(),b'old');self.assertFalse(list(self.root.rglob('*.bak')))

    def test_h5_bad_h6_backup_rejected(self):
        self.gui.write_bytes(b'h5');self.prep.write_bytes(b'new')
        b=self.gui.with_name(self.gui.name+'.before-h6-gestures.bak')
        b.write_bytes(b'custom')
        with patch.multiple(ins,**self.names,_GUI_H5_SHA=ins._sha(self.gui)),self.assertRaises(RuntimeError):
            self.update()
        self.assertEqual(self.gui.read_bytes(),b'h5');self.assertEqual(b.read_bytes(),b'custom')

    def _released(self,version,variant=""):
        archive=Path(__import__('os').environ.get('FASTSCOPE_TEST_ARCHIVES',HERE.parent))/('FastScope_R2016a_Lite_Hotfix%d%s.zip'%(version,variant))
        if not archive.is_file():self.skipTest('Developer test requires previous released Lite archive')
        release_hashes=['a1dc74f26eddb7f93c6c3c1fda75d10715032f59784e3038dd37d96e0d6b4375', 'a0630e3e8cc997d939bf6d26240a2e8cdbed190ef171f24426db2777340355b4', '08f7059bf2d4913aa3e880d2a3b917ae50cef1522e589fcbb027e317427caddb', '8bc8cffcf5b2f2f9a00468100e1359cd55e4781aadbc360af020d046cdfe3750', 'adf11a4c5de1f946f5e7a6b7999a577dfd5c0e3439e27f813ad6ef54f4a90eaa', 'c1cab85452bf76a0c7cc9ee1d9f72582edad921259c9b45a86f6e5937110c5ae', '281019ba048b6495e3dbd99189c4f278638f1e779eaac7c6a5a7b08f7526f6a1', 'ca4cb98f809fba00c1ff8c2bd32f15d563d61199e13cd0ca3d365528e6a7d685', '1b5dcc56871d1f76d5c890b256c88a743d48a990e0a4b1fc690e9f5de4904911']
        cn={'':'4d2d98a792b5649855533511d05387f8c8f550971eec1263051ce0dd17add555','_ChinaOnline':'92d3779bc783e22c20e92619f984618d91001d3049ef9c24d92f476fb039b73e','_ChinaOnline_v2':'41c0e6e14605a4775e1612f4e32a140dba94d50eab8ab5f7d98dd53e865c517f','_ChinaOnline_v3':'4cd0d60c618d36287f5aa4043522b8b83704810c55ccbca92ffb44c86651b056'}
        self.assertEqual(ins._sha(archive),'4bfa2166becbbe42bccea561782d3b6ea9b2fd8e3f0fc75f1ddbdc1ceb834f33' if version==25 else '63212ada60a08305dea4fe78bf6a2b1fa45d38b2243d46ce651b4d1e34f254b0' if version==24 else 'def751815758a890809c330e0b0f67db7a2865ffea4298c11435d166f17fff0d' if version==23 else 'b75e5d4a426576bd19e206ebfbf7576977eced3fd55d24d78eefdfd4056d508d' if version==22 else 'e29816cba6abc184b627922e95d77d15dd2da91adb2a1e9c1875a483daf085d0' if version==21 else '331ccd74a14848345e2a1831c57678ebadad5e2fe2659a88b1e8b691548e110e' if version==20 else 'e176e385b7673e98ab603c3115c4cf6d1baef2d5d310d217b51fae8a7510f53e' if version==19 else 'c7e78b2c815284b01ed7bc0a0dbd23edd331d2bd73a88a86262769192fc43641' if version==18 else '838dd081f9970d9e2601609644b14dab695097fbb5075e2b193899fba683c0dd' if version==17 else 'ff9417e957dcf4807aed2b645c6fba888e85af2d78d5f4117cba0b141092de0c' if version==16 else 'e8bdac0b4d39f36a6faa3dc9906c014c4074bd36c1967efaa23e1b394bf57784' if version==15 else 'c05ee4d5ec6e9365bbcf15ea9f2153c9dfe0bc23f29b7146a070ac7aa658e818' if version==14 else '32bbc3d212e46db3bed6a6e7f4d6182bbd50fc322ab2e969b336c380a0c6034e' if version==13 else '722da1b6f06f644f6f6dba0534ffa313d40efe31aa9c5d0aac75f958fb71f699' if version==12 else '6d46d3c4bdff1455a010ee79c644890c4662d73be5f79c1d6e8b0923a3494930' if version==11 else cn[variant] if version==10 else release_hashes[version-1])
        self.gui.unlink();self.prep.unlink()
        with ZipFile(archive) as z:
            for i in z.namelist():
                rel=i.partition('/template/payload/')[2]
                if rel and not rel.endswith('/') and rel.startswith(('matlab/','viewer/')):
                    dest=(self.mat/rel[7:]) if rel.startswith('matlab/') else (self.root/rel)
                    dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(i))
        self.pkg=HERE/'template/payload'
        # Verify every deployed source, not just ones individually named in
        # migration branches. Preserve pre-existing backups, generated
        # artifacts and unknown user files byte-for-byte including timestamps.
        self.gui.with_name(self.gui.name+'.older.bak').write_bytes(b'original backup')
        (self.mat/'user_notes.txt').write_bytes(b'user data')
        start={f:(ins._sha(f),f.stat().st_mtime_ns) for f in self.root.rglob('*') if f.is_file()}
        expected={}
        for sub,d in [('viewer',self.root/'viewer'),('matlab',self.mat)]:
            for f in (self.pkg/sub).rglob('*'):
                if f.is_file() and '__pycache__' not in f.parts:expected[d/f.relative_to(self.pkg/sub)]=ins._sha(f)
        modified={p for p in expected if p in start and expected[p]!=start[p][0]}
        new=set(expected)-set(start)
        self.update()
        for p,h in expected.items():self.assertEqual(ins._sha(p),h,str(p))
        for p,state in start.items():
            if p not in modified:self.assertEqual((ins._sha(p),p.stat().st_mtime_ns),state,str(p))
        produced={p for p in self.root.rglob('*') if p.is_file()}-set(start)-new
        self.assertEqual(len(produced),len(modified))
        for p in modified:
            matches=[q for q in produced if q.parent==p.parent and q.name.startswith(p.name+'.before-') and q.suffix=='.bak']
            self.assertEqual(len(matches),1,p);self.assertEqual(ins._sha(matches[0]),start[p][0])
        if version==25:
            self.assertEqual({p.name for p in modified},{'h22_order.py'})
            self.assertEqual(new,set())
            self.assertEqual({p.name for p in produced},{'h22_order.py.before-h26.bak'})
        if 21<=version<=24:
            common={'gui.py','calculator.py'}
            touched=({'h22_calculation.py','h22_order.py'} if version>=22 else {'h8_ui.py','h21_groups.py'})
            if version<=23:touched.add('h21_sync.py')
            self.assertEqual({p.name for p in modified},common|touched)
            extra={'h25_calc_ui.py'}
            if version<=22:extra.add('h23_filter.py')
            if version==21:extra|={'h22_controls.py','h22_calculation.py','h22_order.py'}
            self.assertEqual({p.name for p in new},extra)
            if version==24:self.assertTrue(all(p.name.endswith('.before-h25.bak') for p in produced))
        if version==9:
            self.assertTrue(self.gui.with_name('gui.py.before-h10-ui.bak').is_file())
            self.assertTrue(self.gui.with_name('h8_ui.py.before-h10-toolbar.bak').is_file())
        installed={p:(ins._sha(p),p.stat().st_mtime_ns) for p in self.root.rglob('*') if p.is_file()}
        self.update()
        self.assertEqual(installed,{p:(ins._sha(p),p.stat().st_mtime_ns) for p in self.root.rglob('*') if p.is_file()})
if __name__=='__main__':unittest.main()
