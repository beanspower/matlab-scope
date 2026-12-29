"""Run H19 setup control flow and real Java file digests/copies on temporary files.
Octave doubles ONLY for MATLAB platform, lookup and Simulink/registration/compilation.
No claim of building a real Windows MEX or executing an R2016a solver here."""
from pathlib import Path
import tempfile, subprocess,sys,os,shutil
M=Path(__file__).resolve().parents[2]/'template/payload/matlab'
with tempfile.TemporaryDirectory() as td:
 d=Path(td);m=d/'releases/R2016a/matlab';m.mkdir(parents=True)
 setup=(M/'fastscope_setup_release.m').read_text().replace("['R' version('-release')]","'R2016a'").replace("~ispc || ~strcmp(computer('arch'),'win64')","false").replace("~license('test','Simulink')","false").replace("['fastscope_capture.' mexext]","'fastscope_capture.mexw64'").replace("~library_ready(libpath)","false").replace('check_layout_roundtrip;','% stub layout acceptance').replace("which('fastscope_capture')","locate_mex(here)").replace("which('FastScope.slx')","libpath").replace("getReport(err,'extended','hyperlinks','off')","err.message").replace('mislocked(\'fastscope_capture\')','false')
 (m/'fastscope_setup_release.m').write_text(setup+"\nfunction p=locate_mex(here)\np=fullfile(pwd,'fastscope_capture.mexw64');if exist(p,'file')==0,p=fullfile(here,'fastscope_capture.mexw64');end\nend\n")
 def fun(name,body): (m/(name+'.m')).write_text(body)
 fun('fastscope_compile_2016a',"""function used=fastscope_compile_2016a(h,out)
 if strcmp(getenv('FAULT'),'compile'),error('test:compile','compile');end
 q=fullfile(h,'compile-count');f=fopen(q,'ab');fwrite(f,1);fclose(f);
 f=fopen(fullfile(out,'fastscope_capture.mexw64'),'wb');fwrite(f,uint8(['new-' getenv('GEN')]));fclose(f);used='fake';
 end""")
 for f in ['fs_record.h','fs_fxp.h','fastscope_capture.c','fs_cplx.h']:(m/f).write_text('source')
 fun('load_system','function load_system(varargin)\nend')
 fun('fastscope_smoketest',"""function fastscope_smoketest
 if strcmp(getenv('FAULT'),'smoke'),error('test:smoke','smoke');end
 end""")
 fun('fastscope_smoketest_numeric',"function fastscope_smoketest_numeric, if strcmp(getenv('FAULT'),'numeric'),error('test:numeric','numeric');end;end")
 fun('fastscope_smoketest_fixedpoint',"""function v=fastscope_smoketest_fixedpoint
 if strcmp(getenv('FAULT'),'fixedpoint'),error('test:fixed','fixedpoint');end
 v=false;end""")
 fun('fastscope_register_release',"""function fastscope_register_release(varargin)
 if strcmp(getenv('FAULT'),'register'),error('test:register','register');end
 end""")
 import hashlib
 lib=m/'FastScope.slx';lib.write_bytes(b'library');(m/(lib.name+'.fastscope-checksum')).write_text(hashlib.sha256(b'library').hexdigest())
 env=dict(os.environ,HOME=td,FASTSCOPE_INSTALL_STATUS=str(d/'status'),FASTSCOPE_INSTALL_MATLAB=str(m),FASTSCOPE_INSTALL_ROOT=str(d),FASTSCOPE_EXPECT_RELEASE='R2016a',GEN='one')
 cmd=[sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval',"addpath(getenv('FASTSCOPE_INSTALL_MATLAB'));fastscope_setup_release"]
 def run(fault='',ok=True):
  res=subprocess.run(cmd,cwd=d,env=dict(env,FAULT=fault),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
  assert (res.returncode==0)==ok,(res.returncode,res.stdout);return (d/'status').read_text()
 suf=['','.fastscope-checksum','.passed-smoke','.source-abi'];mx=m/'fastscope_capture.mexw64'
 def snapshot():return [(m/(mx.name+s)).read_bytes() if (m/(mx.name+s)).exists() else None for s in suf]
 def count():return (m/'compile-count').stat().st_size
 old=b'old tested binary';mx.write_bytes(old);digest=hashlib.sha256(old).hexdigest().encode()
 for s in suf[1:3]:(m/(mx.name+s)).write_bytes(digest)
 old_inputs=['fastscope_capture.c','fs_record.h','fs_fxp.h','fastscope_compile_2016a.m']
 (m/(mx.name+'.source-abi')).write_text('FSABI1:'+':'.join([digest.decode()]+[hashlib.sha256((m/f).read_bytes()).hexdigest() for f in old_inputs]))
 before=snapshot()
 for f in ['compile','smoke','numeric','fixedpoint','register']:
  run(f,False);assert snapshot()==before,(f,snapshot());assert lib.read_bytes()==b'library'
 assert 'NOT VERIFIED' in run();assert snapshot()[0]==b'new-one';n=count();after=snapshot();run();assert count()==n and snapshot()==after
 env['GEN']='two';(m/'fs_fxp.h').write_text('new header');run('register',False);assert snapshot()==after;run();assert snapshot()[0]==b'new-two'
 abi=m/(mx.name+'.source-abi');abi.write_text('edited');n=count();run('',False);assert count()==n and abi.read_text()=='edited'
 for s in suf:(m/(mx.name+s)).unlink()
 run('smoke',False);assert snapshot()==[None]*4;run();assert snapshot()[0]==b'new-two'
 print('PASS: H19 FSABI1 trusted MEX; compile, mandatory matrix/complex smoke, fixed-point and postpublish faults preserve original MEX + all sidecars; success/ABI-change/reuse; edited marker refusal; clean install.')
