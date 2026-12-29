"""Run the shipped FastScope manifest writer on a simulated Simulink topology, in GNU Octave only."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
base=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='fastscope-names-') as td:
    d=Path(td)
    shutil.copyfile(base.parents[1]/'template/payload/matlab/fastscope_prepare.m',d/'fastscope_prepare.m')
    shutil.copyfile(base.parents[1]/'template/payload/matlab/fastscope_preview.m',d/'fastscope_preview.m')
    shutil.copyfile(base/'names_qa.m',d/'names_qa.m')
    (d/'get_param.m').write_text("""function v=get_param(h,k)
global DB; if isnumeric(h),h=sprintf('h%d',h);end
o=DB(h);if ~isfield(o,k),error('Mock:NoProperty','%s missing on %s',k,h);end;v=o.(k);
end
""")
    (d/'fastscope_last.m').write_text("function fastscope_last(varargin)\nend\n")
    env=dict(os.environ,FASTSCOPE_INTERNAL_SMOKE_DIR=str(d/'runs'),HOME=str(d),USERPROFILE=str(d))
    subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','--no-history','-qf','--eval','names_qa'],cwd=d,env=env,check=True)
