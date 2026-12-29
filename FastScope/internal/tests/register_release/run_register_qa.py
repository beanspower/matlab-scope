"""Isolated GNU Octave regression. No MATLAB model, real profile or real prefs touched."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

base = Path(__file__).resolve().parent
source = base.parents[1] / "template/payload/matlab/fastscope_register_release.m"
with tempfile.TemporaryDirectory(prefix="fs-register-") as temp:
    work = Path(temp)
    for name in ["old", "new", "empty", "safe", "external", "home", "declined", "broken"]:
        (work / name).mkdir()
    shutil.copyfile(source, work / "new" / source.name)
    # Recreate the released bug, leaving every string literal unchanged.
    (work / "old" / source.name).write_bytes(source.read_bytes().replace(b"startupFile", b"startup"))
    shutil.copyfile(base / "qa.m", work / "qa.m")
    (work / "userpath.m").write_text("function v=userpath\nglobal U;v=U;\nend\n", encoding="ascii")
    (work / "setpref.m").write_text(
        "function setpref(g,k,v)\nglobal P;assert(strcmp(g,'FastScope')&&"
        "strcmp(k,'InstallDir_R2016a'));P{end+1}=v;\nend\n", encoding="ascii"
    )
    env = dict(os.environ, HOME=str(work / "home"), USERPROFILE=str(work / "home"))
    subprocess.run([sys.argv[1] if len(sys.argv) > 1 else "octave-cli",
                    "--no-history", "-qf", "--eval", "qa"], cwd=work, env=env, check=True)
