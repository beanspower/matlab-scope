"""Exercise actual H7 MATLAB bridge + byte I/O; Simulink block calls are test doubles."""
from pathlib import Path
import os, sys, shutil, tempfile, subprocess
here=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='fs-layout-') as d:
    d=Path(d)
    for f in ['qa.m','get_param.m','set_param.m','bdroot.m']:
        shutil.copy(here/(f+".fixture"),d/f)
    shutil.copy(here.parents[1]/'template/payload/matlab/fastscope_layout.m',d)
    subprocess.run([sys.argv[1] if len(sys.argv)>1 else 'octave-cli','-qf','--no-history','--eval','qa'],cwd=d,check=True,env=dict(os.environ,HOME=str(d),FASTSCOPE_INTERNAL_SMOKE_DIR=''))
