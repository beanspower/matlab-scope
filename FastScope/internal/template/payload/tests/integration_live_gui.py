"""Optional Qt integration smoke; requires viewer dependencies. Uses no MATLAB."""
import json
import pathlib
import sys
import tempfile
import time
import numpy as np
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"viewer"))
from PySide6 import QtWidgets, QtCore
from fastscope.gui import ScopeWindow

def until(app,fn,timeout=8):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        app.processEvents()
        if fn(): return
        time.sleep(.03)
    raise AssertionError("timeout")

def main():
    app=QtWidgets.QApplication([])
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)
        (p/"manifest.json").write_text(json.dumps({"version":1,"groups":[{"file":"group0.bin","names":["Vds","Id"]}]}))
        t=np.arange(1000)*1e-6
        np.column_stack([t,np.sin(t*10000),np.cos(t*10000)]).astype("<f8").tofile(p/"group0.bin")
        w=ScopeWindow([str(p)]); w.show()
        until(app,lambda: len(w.keys)==2 and len(w.curves)==2)
        until(app,lambda: bool(w.bounds) and bool(next(iter(w.bounds.values()))))
        w.follow.setChecked(True)  # H14: ongoing appends require explicit follow.
        old=list(w.bounds.values())[0][1]
        # Read while writer is open and flush a second batch.
        with (p/"group0.bin").open("ab") as f:
            x=np.arange(1000,2000)*1e-6
            np.column_stack([x,np.sin(x*10000),np.cos(x*10000)]).astype("<f8").tofile(f)
            f.flush()
            until(app,lambda: list(w.bounds.values())[0][1]>old)
            assert abs(list(w.bounds.values())[0][1]-.001999)<1e-10
        (p/"done").touch()
        w.mode.setCurrentIndex(0)
        until(app,lambda:len(w.plots)==1)
        w.mode.setCurrentIndex(1)
        until(app,lambda:len(w.plots)==2)
        w.close()
        app.processEvents()
    print("PASS actual GUI: live append, timestamp advancement, 2 channel overlay/separate modes")
if __name__=="__main__":main()
