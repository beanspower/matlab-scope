"""Offline checks, standard library only. See THIRD_PARTY_NOTICES.md."""
import argparse, base64, csv, hashlib, json, os, struct, sys, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
R = ROOT / "viewer" / "runtime"
S = R / "Lib" / "site-packages"
# Pinned digests for unmodified archive contents; not a signature of this script.
PINS = {'LICENSE.txt': 'e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419',
 'Lib/site-packages/numpy-2.2.6.dist-info/RECORD': 'f9b5c4102ead068cf19db677d65d5fd8b24e6515ccf5b2aeb3f77b8b5ad838a7',
 'Lib/site-packages/pyqtgraph-0.13.7.dist-info/RECORD': 'd51e6ea42d400012b5fde1e1efd9f42718d0cc363af3fb7398a643800ef6dc42',
 'Lib/site-packages/pyside6_essentials-6.9.3.dist-info/RECORD': '78e29a25df453a859a97c744d0c7a2c1c5b3521790b6d912913a5e9fce87bfb5',
 'Lib/site-packages/shiboken6-6.9.3.dist-info/RECORD': '436a6e0b2db87bc70f2f4ae57df94088d41feb76d710b0c0fd943bde1c31295d',
 '_asyncio.pyd': 'c77de90cad749087a0c5dc5e19d78d24f6ef44e7e5ac19b8420cfc0cea62395d',
 '_bz2.pyd': '65f610646d10d5babea080e060d244b546ec52c54012e5e937dc72dcc2e2e7bc',
 '_ctypes.pyd': '0e56107a891100535f2da79d85a5ae65ff1227b4765bd108f8593ac1a1110d81',
 '_decimal.pyd': 'aeacfead2befcc0768063a037bb64bd32109ae09cb144e5f571b04dd7965db9d',
 '_elementtree.pyd': '5009a9a53c03ef8387443b5cf6ce08e5c3a79727466a0b931c5bbca915bf89ca',
 '_hashlib.pyd': '03d233dbace599168eaffec823de6ed7beec8c2a4ebfe9b8a3d8e042a59af3ba',
 '_lzma.pyd': 'e3deecc1f59a3b811c608861decd84de1e8df8bafd5e2b39188861318c5a38cf',
 '_msi.pyd': 'b49332bae154ebdd8c3d5e7ddfdde336d9c47f91ba028dc67bafb2420b3dbb5c',
 '_multiprocessing.pyd': '2c636df7059cb0dd7e978dd735c7c5c8ddb09cf94754cf9e232296b96c5c545a',
 '_overlapped.pyd': '662126ff80c3a1b4cedf74074029c12ae4743e6d3b37376e39ac70aacb7d4d3c',
 '_queue.pyd': '48e76e0ad63f6932b4a77b5819f41c1e7595636ca8d9e824f0943a14b8bb5035',
 '_socket.pyd': '3efa4636cf9e350856f6927d67a4c2564bf9bd2758a00bbf17d3aece5b60016d',
 '_sqlite3.pyd': '64b51df2805c58b023a875e8ae3be7ac7f61ef664f32ca6c90f6315da47ef0bc',
 '_ssl.pyd': '0bc527d2dbc50009f43b2ed5d5982c4f63f4b647647ffa9eda612dcda80f6040',
 '_uuid.pyd': 'acce4f281d7ffb2dec0997527faf25b1df62ad7bd3032c568ddcf65c90edc867',
 '_wmi.pyd': 'a980f1e7a29842bd946863fc2693fbeb555a9dc0f9e1630dfed9a2fcdef3ece2',
 '_zoneinfo.pyd': '76f1439cda82ab6976df6ba505c4079444703f6d44d8b0259ce59c0ff4279fb4',
 'libcrypto-3.dll': 'ccfffddcd3defb8d899026298af9af43bc186130f8483d77e97c93233d5f27d7',
 'libffi-8.dll': 'eff52743773eb550fcc6ce3efc37c85724502233b6b002a35496d828bd7b280a',
 'libssl-3.dll': '007142039f04d04e0ed607bda53de095e5bc6a8a10d26ecedde94ea7d2d7eefe',
 'pyexpat.pyd': 'd615e193d1affcdbfe504e90d3621cbdcff94bf72b79d899126534507fd6d27a',
 'python.cat': '5d85439736ae088d9680b391e2bca55ca7e9cc5b41a12ebe8e2f554506c7e72e',
 'python.exe': '4d6f5f81a4bca11191c4c7c6b43632694d0a4ce74e068619d8fdc161d469859a',
 'python3.dll': 'fb975a606e7fbf74f64260e3f60c3490b4f74a183c0926fd6ed1ac4c52ac7b1c',
 'python312.dll': '9a0e3435aaa680d868150f87ab3e388ad2eebc22f87e036155c7b4eda8cd2120',
 'python312.zip': 'fb131c0ef7e35cc5250a74c8cd18744bf4115fb8163710711f3758d7df3d1f88',
 'pythonw.exe': 'd72294fb338bc2fc8896d25a7395a4db466425427e1559e77185d5135a830681',
 'select.pyd': 'd4d7181b11db0bd22a6cd5cda6f8583d1f5c77615fd0a6ca33350619d6e0438a',
 'sqlite3.dll': '8daa45684bf6688fca28d956b2e8942f2fa98f656675ce68e6d61dd869848a7a',
 'unicodedata.pyd': '208ee1cd3cbad0828433ca7246b05be2b1ff5569983d27d296c0b38888585488',
 'vcruntime140.dll': '052ad6a20d375957e82aa6a3c441ea548d89be0981516ca7eb306e063d5027f4',
 'vcruntime140_1.dll': '6a99bc0128e0c7d6cbbf615fcc26909565e17d4ca3451b97f8987f9c6acbc6c8',
 'winsound.pyd': '100e8d676777603c7258daf9b2f23ef001f09f1596d8708de359326fff72bddd'}


def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1<<20), b""):
            h.update(b)
    return h


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def static():
    for rel, sha in PINS.items():
        check(digest(R/rel).hexdigest()==sha, "pinned file mismatch: " + rel)
    paths=(R/"python312._pth").read_text("utf-8-sig").splitlines()
    check([x.strip() for x in paths if x.strip() and not x.startswith("#")] ==
          ["python312.zip",".","Lib/site-packages","..","import site"],
          "unexpected Python isolation paths")
    counts=[]
    for record in sorted(S.glob("*.dist-info/RECORD")):
        check(record.relative_to(R).as_posix() in PINS,"unexpected wheel: " + record.parent.name)
        n=0
        with record.open(encoding="utf-8",newline="") as f:
            for rel, alg, size in csv.reader(f):
                p=(S/rel).resolve()
                check(S in p.parents,"invalid RECORD path: "+rel)
                if p==record and not alg:
                    continue
                check(alg.startswith("sha256="),"non-SHA256 or missing digest: "+rel)
                check(p.is_file() and p.stat().st_size==int(size),"absent/wrong size: "+rel)
                enc=base64.urlsafe_b64encode(digest(p).digest()).decode("ascii").rstrip("=")
                check(enc==alg[7:],"bad digest: "+rel)
                n+=1
        counts.append((record.parent.name,n))
    check(len(counts)==4,"expected exactly four wheel records")
    for rel in ["python.exe","pythonw.exe","Lib/site-packages/PySide6/plugins/platforms/qwindows.dll",
                "Lib/site-packages/PySide6/Qt6Widgets.dll","Lib/site-packages/PySide6/QtGui.pyd",
                "Lib/site-packages/PySide6/msvcp140.dll","vcruntime140.dll","vcruntime140_1.dll"]:
        check((R/rel).is_file(),"missing runtime component: "+rel)
    num_pe=0
    for p in R.rglob("*"):
        if p.suffix.lower() in (".dll",".exe",".pyd"):
            with p.open("rb") as f:
                check(f.read(2)==b"MZ","not PE: "+str(p))
                f.seek(60); offset=struct.unpack("<I",f.read(4))[0]; f.seek(offset)
                check(f.read(6)==b"PE\x00\x00\x64\x86","not x64: "+str(p))
            num_pe+=1
    print("OK static:",counts,"PE AMD64 images:",num_pe)


def smoke():
    check(os.name=="nt","--smoke requires Windows x64 with a desktop session")
    # No site packages or Python installation needed on the host.
    cmd = """
from PySide6 import QtCore,QtGui,QtWidgets
import numpy as np, pyqtgraph as pg, fastscope.gui
from pathlib import Path
import sys
root=Path(sys.executable).resolve().parent
assert all(Path(m.__file__).resolve().is_relative_to(root) for m in [np,pg,QtCore])
assert Path(fastscope.gui.__file__).resolve().is_relative_to(root.parent/'fastscope')
assert np.__version__=='2.2.6' and pg.__version__=='0.13.7'
assert np.allclose(np.linalg.solve(np.eye(2),[1,2]),[1,2])
app=QtWidgets.QApplication([])
w=pg.PlotWidget(); w.plot([0,1],[1,0]); w.resize(320,240)
w.show(); app.processEvents()
assert app.platformName()=='windows' and not w.grab().isNull()
w.close(); print('OK Windows Qt widget and NumPy: Qt',QtCore.qVersion())
"""
    env=dict(os.environ,QT_QPA_PLATFORM="windows",PYQTGRAPH_QT_LIB="PySide6")
    subprocess.run([str(R/"python.exe"),"-c",cmd],env=env,check=True,timeout=45)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--smoke",action="store_true")
    args=ap.parse_args()
    static()
    if args.smoke: smoke()
