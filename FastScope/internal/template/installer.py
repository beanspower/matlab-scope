"""FastScope per-user Windows installer. Uses only the bundled Python standard library."""
from __future__ import annotations

import datetime as dt
import filecmp
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import uuid

HERE = Path(__file__).resolve().parent
TARGET = 'R2016a'
RELEASE = re.compile(r'(?<![a-z0-9])(R20\d\d[ab])(?![a-z0-9])', re.I)
COMMAND = ("try, addpath(getenv('FASTSCOPE_INSTALL_MATLAB'),'-begin'); fastscope_setup_release; "
           "exit(0); catch e, disp(getReport(e,'extended','hyperlinks','off')); exit(1); end")


def release_from(s):
    m=RELEASE.search(str(s))
    return 'R'+m.group(1)[1:].lower() if m else None


def locate(path,hint=''):
    """Return (release, absolute matlab.exe) or None. Do not execute candidates."""
    text=os.path.expandvars(str(path).strip().strip('"'))
    if not text:return None
    p=Path(text)
    if p.name.lower()=='matlab.exe': exe=p
    elif p.name.lower()=='bin': exe=p/'matlab.exe'
    else: exe=p/'bin'/'matlab.exe'
    if not exe.is_file(): return None
    exe=exe.resolve()
    root=exe.parent.parent
    release=None
    try:
        with (root/'VersionInfo.xml').open('r',encoding='utf-8-sig',errors='replace') as f:
            tag=re.search(r'<release>\s*(R20\d\d[ab])\s*</release>',f.read(200_000),re.I)
            if tag:release=release_from(tag.group(1))
    except OSError: pass
    release=release or release_from(root.name) or release_from(hint)
    if not release and hint=='9.0':release=TARGET
    if release!=TARGET:return None
    # The launcher may itself be 32-bit; inspect the real MATLAB x64 engine/DLL.
    for marker in ('libmx.dll','MATLAB.exe','libmex.dll'):
        target=root/'bin'/'win64'/marker
        if amd64_pe(target): return TARGET,exe
    return None


def amd64_pe(file):
    try:
        with file.open('rb') as f:
            if f.read(2)!=b'MZ':return False
            f.seek(0x3c);off=int.from_bytes(f.read(4),'little')
            if off<64 or off>32_000_000:return False
            f.seek(off)
            return f.read(6)==b'PE\0\0\x64\x86'
    except OSError:return False


def registry_candidates(reg=None):
    if reg is None:
        try: import winreg as reg
        except ImportError: return
    for h in (reg.HKEY_LOCAL_MACHINE,reg.HKEY_CURRENT_USER):
        for view in (reg.KEY_WOW64_64KEY,reg.KEY_WOW64_32KEY):
            mode=reg.KEY_READ|view
            for base in (r'SOFTWARE\MathWorks\MATLAB',r'SOFTWARE\MathWorks\MATLAB\Releases'):
                try:
                    with reg.OpenKey(h,base,0,mode) as k:
                        for i in range(reg.QueryInfoKey(k)[0]):
                            try:
                                name=reg.EnumKey(k,i)
                                with reg.OpenKey(k,name,0,mode) as leaf:
                                    for attr in ('MATLABROOT','InstallLocation','InstallPath',''):
                                        try:
                                            value=reg.QueryValueEx(leaf,attr)[0]
                                            if isinstance(value,str) and value:yield value,name
                                        except OSError: pass
                            except OSError: pass
                except OSError: pass


def discover(env=None, reg=None):
    env=os.environ if env is None else env
    candidates=list(registry_candidates(reg))
    for k in ('ProgramW6432','ProgramFiles','ProgramFiles(x86)'):
        if not env.get(k):continue
        try: candidates.extend((p,p.name) for p in (Path(env[k])/'MATLAB').glob('R20*') if p.is_dir())
        except OSError: pass
    for d in env.get('PATH','').split(os.pathsep):
        if d.strip('" '):candidates.append((Path(d.strip('" '))/'matlab.exe',''))
    rows={}
    for p,hint in candidates:
        try:row=locate(p,hint)
        except (ValueError,OSError):continue
        if row:rows[os.path.normcase(str(row[1]))]=row
    return sorted(rows.values(), key=lambda row:(row[0],str(row[1]).lower()))



def verified_auto_target(path):
    """Require release metadata ON DISK + the existing 64-bit engine check.
    Root name, PATH and registry alone are discovery hints, never proof."""
    row=locate(path,'R2016a')
    if not row:return None
    root=row[1].parent.parent;marks=[]
    xml=root/'VersionInfo.xml'
    if xml.exists():
        import xml.etree.ElementTree as ET
        try:
            with xml.open('rb') as f:raw=f.read(200_001)
            if len(raw)>200_000:return None
            for el in ET.fromstring(raw).iter():
                if el.tag.split('}')[-1].lower()=='release':
                    text=(el.text or '').strip()
                    m=re.fullmatch(r'R?(20\d\d[ab])',text,re.I)
                    if not m:return None
                    marks.append('R'+m[1].lower())
        except (OSError,ET.ParseError):return None
    # MATLAB R2016a need not have VersionInfo.xml. Its shipped general
    # Contents.m includes version metadata. Read headers as data, never run them.
    for contents in (root/'toolbox/matlab/general/Contents.m',root/'toolbox/matlab/Contents.m'):
        if not contents.is_file():continue
        try:
            with contents.open('rb') as f:header=f.read(8192).decode('utf-8-sig','replace')
        except OSError:return None
        for line in header.splitlines()[:18]:
            m=re.match(r'^\s*%\s*(?:MATLAB\s+)?Version\s+(\d+(?:\.\d+)+)\s*\(\s*R?(20\d\d[ab])\s*\)',line,re.I)
            if m:
                marks.append('R'+m[2].lower())
                if m[1].split('.')[:2]!=['9','0']:return None
    return row if marks and all(x==TARGET for x in marks) else None


def select_auto(rows,explicit=None):
    hint=r'在解压目录打开命令提示符，运行：FastScope_Setup.bat -MatlabRoot "D:\实际安装目录\R2016a"'
    if explicit:
        try:row=verified_auto_target(explicit)
        except (OSError,ValueError):row=None
        if not row:
            raise ValueError(f'指定路径不是可核实的 R2016a 64 位 MATLAB：{explicit}。未启动 MATLAB。请检查版本、位数、根目录与产品文件。')
        return [row]
    found={}
    for _release,p in rows:
        try:row=verified_auto_target(p)
        except (OSError,ValueError):continue
        if row:found[os.path.normcase(str(row[1]))]=row
    if len(found)==1:return list(found.values())
    if not found:raise ValueError('没有找到可核实的 MATLAB R2016a 64 位。未启动 MATLAB。请确认已安装该发行版；若装在自定义目录，'+hint)
    choices='\n'.join('  '+str(row[1].parent.parent) for row in found.values())
    raise ValueError('找到多个可核实的 R2016a 64 位安装，为避免装错，未启动 MATLAB。\n'+choices+'\n'+hint)


def choose(rows):
    rows=[r for r in rows if r[0]==TARGET]
    print('\n本安装包仅安装至 MATLAB R2016a 64 位，不会启动或配置其他发行版。')
    while True:
        for n,(rel,p) in enumerate(rows,1):print(f'  {n}. {rel} x64   {p}')
        if len(rows)==1:
            print('已检测到目标安装，按回车开始；M 手动指定其他目录，Q 退出。')
        elif not rows:
            print('未发现 R2016a 64 位，按回车手动输入安装目录，或 Q 退出。')
        else:print('检测到多个 R2016a 64 位目录，请输入其中一个编号；M 手动指定，Q 退出。')
        ans=input('> ').strip().lower()
        if ans=='q':return []
        if not ans and len(rows)==1:return [rows[0]]
        if ans=='m' or (not rows and not ans):
            path=input('R2016a 根目录或 bin\\matlab.exe 路径：').strip()
            # Nonstandard root names: MATLAB will independently check the release.
            row=locate(path,'R2016a')
            if row:
                rows=[row]
                continue
            print('未找到有效的 R2016a x64 安装（需要 bin\\matlab.exe 与 win64 MATLAB 核心文件）。')
            continue
        try:
            n=int(ans)
            if 1<=n<=len(rows):return [rows[n-1]]
        except ValueError:pass
        print('请输入一个有效编号、M 或 Q。')


# A previously delivered ZIP omitted precisely two CPython 3.10 caches which are
# nevertheless real authenticated entries of the upstream PySide6 wheel RECORD.
# Existing installs can be repaired WITHOUT overwriting any file. Other missing
# or changed files remain conflicts requiring the owner's attention.
_VIEWER_CACHE_REPAIR = {
    'runtime/Lib/site-packages/PySide6/support/__pycache__/__init__.cpython-310.pyc':
        '673a20c0b62bf62abcd264c71fc8f2c4769389d73fff8dd4d305fc5f12a33096',
    'runtime/Lib/site-packages/PySide6/support/__pycache__/deprecated.cpython-310.pyc':
        'f79ac5d7a99f85300b3aaf3abe082a7342a1c5e81e858f42156e08b2f7bfe7fb',
}


# Single source-only retry from the released R2016a C-macro fix. Never
# authorize a transition by path or source hash alone: both digests must match.
_CAPTURE_OLD_SHA = '5202920ac95718f3249f7222aca0850857c3e9ea814a974e4c468a5597e243fe'
_CAPTURE_NEW_SHA = 'a38e071a1d8b15f011e4f5692baa85e80e58f7f55b64435a9e900cecf2e7bae9'


_SETUP_OLD_SHA='8e756c9d8e01a0096b2b05aeb358d1e2840aaa1ded6e0a87d499f68dde73fbf9'
_SETUP_H6_SHA='dd77a547f3ba32aff950da8251a17d37509b35eb9bdbf4b28978416c42841207'
_SETUP_H7_SHA='59092dfb1691d3a8479994ebf47b1cb5b8f09719f2ba9cc36f79f8e1f95711c4'
_SETUP_NEW_SHA='4096379263ba4b1343cea0df8c5b420dbae156dd3f0f6ab187e65467f34fe7ca'
_LIBRARY_OLD_SHA='ade4794357322081426e18bde0aaacbdaef124671f6a3ceb0febd246ca87be88'
_LIBRARY_H6_SHA='763a2e0218b41011762d3fc6d030537c7ca528c9615c471f7643d91b8d236299'
_LIBRARY_H7_SHA='4de6d6a41098c0c1996925250641ccc6d49191470ed53885e3a4aa549b82537f'
_LIBRARY_NEW_SHA='8a63dd689125f80d211890717a094bceb6034db60e3c646987f1d3f59a4c6fc2'
_REGISTER_OLD_SHA='36f79cb4cc2f95e43e69e517afb56af3349427a1625d6aa75968ff05b7ad7632'
_REGISTER_NEW_SHA='5e0e3989c995522786b220de2a81d174d3a3fc3d86bfee66105c3ec9d2b40e81'

# H7 cumulative source upgrades. Every preimage and target is release-pinned.
_GUI_OLD_SHA='6d68366da544af632274059aa80c28f7d55cd97fabed6f535c7b2f36a8616a6f'
_GUI_H5_SHA='7ab66eb8336760edd84dc1ee67ba9a66ec2c25a6264f6a030cc59fa37c468fb8'
_GUI_H6_SHA='cb4b959f9e3f1aa60d02b697dafad6223579daa536ac90929399de458b6baf77'
_GUI_H7_SHA='171a157c9ee5dda73d0c75c901b3ecb8201e30fa49ee39b7f094653647b49c77'
_GUI_H8_SHA='8596327c64293bd1d102a9ca7e30614680f527628a27b197c7f6b5451a50da94'
_GUI_H9_SHA='81db2a9553683d1ee9b4fc1aafcf061d3fc26e6ad76dcba54a4f22152c6fc4d0'
_DATA_H10_SHA='1c93a778ef7894829aeb8fc4c17307aa819164a9e96d149e5235a12c659c1125'
_DATA_NEW_SHA='f78292d9e8a628566fc1315e7af79a538e14be434e873a9388abdc3daa483b04'
_ANALYSIS_H11_SHA='6e505cac99e34210a3e8bbb753c9108eb9bef96ea5c9cea62f7d0b03c5dd730e'
_ANALYSIS_NEW_SHA='e60d83085b858033b46fcb91d86626e20c1040a41a74683c3784ca05cf0d743e'
_ARCHIVE_SHA='7fb05c24276a56e723d84513abfe75ed448715a3a0908e70f100cab2ceb35c86'
_UI12_SHA='a7a80ad129dcea1fa9271c8397f9878dc67ecba97eabefb640f59706aa4f44c3'
_GUI_NEW_SHA='1b7fe58939b5b6687fc2c9e71ea8d36bdd680d365cb10041a3cf69f80f2f357d'
_GUI_H11_SHA='81e1bb23ac310c06cddf203e6730fde08858a0ab9782dc81c1e623356b301f12'
_GUI_H10_SHA='f16c769e440fab7f1cf77d518a8ba16be59565a603aa5b68895dd6a03c7c2545'
_PREPARE_OLD_SHA='c85aa6008dc92595fcffa181d48dbeeddd70b0a05be0aa41f639dd9e994e07cb'
_PREPARE_H6_SHA='2ad666c62e2beca04893df454e8183f87c3d9c2d978dbf692b1f229e3dfa13c0'
_PREPARE_H7_SHA='38117183046b3edd1ae4dd9b71b3d603df4b31d228b7932fd9dc5a09b3750f81'
_PREPARE_H9_SHA='59bcb3cb4a5030b8693466b6a6d248b0ec4fc49cf182b72e11999a96da32d58d'
_PREPARE_NEW_SHA='e467f58ce6d3a7eaca8102d6448d57897c15d246862bd20205d0a55537acc63c'
_PREPARE_H11_SHA='87f38bbac425c948df658057f42312be6e268e050ced9dd71d7ce65d1370c783'
_OPEN_H9_SHA='5d33c720ba338b005b38628279db0241dfab14dcd6416a93ae38eba9b672fd0a'
_OPEN_NEW_SHA='1a051ad6c8247c6221b9e74b99dcf22f5f3a4ad75e4536cdbbf23dbbcfc1348c'

_CALC_SHA='fe9527ac3ff75ea4a99e6d36abeca042d92a921eeb4a300d44364b9315cc18f7'
_LAYOUT_SHA='5102b3d48702c0447327e2b281e5f21c6303c2b6778a5eb0bae726e9df9d33e3'

_UI8_PRIOR_SHA='f768c6636d1af9e306511372cfde2fe232d96756a114759e507ed3c18da126b5'
_UI9_PRIOR_SHA='352ebbf2325e4526504948e6f33525c3696dd8e6b0226e7f38d5371cb37b33db'
_UI8_SHA='b4c6f34975b0fc32b55ad7592786400b6bf8ecefb4c4f24e307622f9e504c9e0'
_UI11_SHA='213e1831a90ed607ea9565914b9854f01292373160fde2ee18c1e29801cb7552'
_INTERVAL_SHA='15c6a9f20b35d03227d0bc48f3a4ba3e392a15b0a2d8e329775f157c5035c6cf'

_PEAKS_SHA='b7644e6ac91fe9c9524cac50d1c7e23d15cfaa0637ce8c45c8cf1ba08caadc83'

_SYNC_SHA='df049ea0c305621cf58e5c1088dbe61155c40f57bc22a92bd896fb869cc60252'

_COHORT_SHA='475c26479505bbebca6b7f31eb8b4146370bbc043d63bc4abd2077ac568d0670'

_H12_ORIGINALS={'fastscope/archive.py': 'bcb894c45f5f855ddfbc5ca307e91095f7648cb9958040dd58b836937e533598', 'fastscope/gui.py': '9141be93584e21a1f27f305382f658d3ecb542f431ed82f1e5fdf6788e28f2fd', 'fastscope/data.py': 'afaf3391720132877904763e142044e0d8bbea74cbfc0d8124534f9e243c52ba', 'fastscope/h8_ui.py': 'b6785db971250639c2af506e396854c28731abe2616189a312ae396b78442b83', 'fastscope/h12_ui.py': 'd747dcd48e9ff9b57464e7c7cf2e4b8ec3f0f3d17093c9e30ae16fd402217115', 'fastscope_prepare.m': 'db4d0a8d0719858a0b15b7bd5c3cb304ab65cba23b5c560dbd67ca16ca6272fb', 'fastscope_layout.m': '942a324dc5b0be1454dac799027b4ace20a040df7df99e2eb8e7e8b857d60d33', 'fastscope_build_library.m': '1bcfc9f00e87aa6e3d970b7a7bf81e3751ccfd03b62fb6585ef688151a273ab8', 'fastscope_setup_release.m': '557e9324d9c9ccc90a82cc04cd2d01df6dea4f3fccf0b08963587fd5880d5015', 'fastscope_open.m': '82a1c1b820628f74b206b9ddcf78154e8cf35ade6019be69a4b7b43d58c66fed'}

_H13_ORIGINALS={'fastscope/gui.py': '2b3886b4899b53dace75c004b20ef455b2f809e1767b96e07b6f64ef23be53fe', 'fastscope/data.py': '62d467d6b15b744e5e3641fd05b34f164a2e390c4b32f4067316b2d03e9cbb22', 'fastscope/peaks.py': 'b1ee3848fd546298fe8311f4ec8e5ed8fb0d976ce9df8bbf6de54147cd1afd43', 'fastscope/h8_ui.py': 'e350c0d3feb5004defd48a3daaa4a160fa4020483823cf2dd239ba5ac8e6708e', 'fastscope_open.m': 'ffb7dac2800fb096d49b8e9596c4822953399b9e838037124551368d6b12e009', 'fastscope_build_library.m': '50a438dd31a3f28e54abbe984b8cec4df214585674060535347ebd604dddb7a3', 'fastscope_setup_release.m': 'af95c436dc0671aa4b41762d1a97e87248e4c6be6673472ed6e9773fbff0faba', 'fastscope_prepare.m': '12ddb5f559a6781e17015903598aa0ab75cc0ed3df0a78b28bfd74c409addc2a', 'fastscope_cohort.m': 'c07a02396500c4ed0eef4eb5c3b5f07ad0bb81d83fc0b5db883ba06bf5eb5567'}

_H14_ORIGINALS={'fastscope_open.m': '542bb231e4f2c30c5228793909609e2f218cd46ca11c96748dcc31c7f9999784', 'fastscope/h8_ui.py': '4a66022cff953f4cfa2f1960c9a58b6cda08e09304f5508261dcce175b3b2ff5', 'fastscope/gui.py': 'a6dab6806e858a5d085e3986e211c762bb666da86ef7df70a170c7e616143254'}
_H15_NEW_MATLAB={'sl_customization.m': '6dfa9af80afa037f6f3955e9d2566fdc93d5a17b4d1e126342ab96632f77050a', 'fastscope_preview.m': 'ce5fb491cf30e240c6d11ca236cb709825474cedbdf816861bcac1f26034a61c'}
_H15_NEW_VIEWER={'fastscope/h15_preview.py': '2e73771ac689f6c82fac4c96dc64d5f9a8e41e6c1377e37b5c58de93da0da202', 'fastscope/h21_sync.py': '43f9af8b27c4e67a7a6ad54e579749c3546f5feb9e779b4a00076863201846ff', 'fastscope/h21_groups.py': 'e633e0ce1dfd5f3a3c13d999ff8383449a1016650271f6901d605384a34efebc', 'fastscope/h21_measure.py': '5dee2aa21e8f0f1ab78961bec633ee0fb45b0f4a27edf21cc3dc30c0219aebbe', 'fastscope/h22_order.py': 'af0d289443e292f2b2b4fbdcf149a39454f51f78dc6df8f793e805fcb836c5d1', 'fastscope/h22_controls.py': 'c609743e31c65dd0545d100382a1166c571df4c9a38c28485d5b73c11e46bc6d', 'fastscope/h22_calculation.py': 'ebefd7fe3f489760755d3a0bd7928563f72fb4c8c97cef8f3a87256102bced5d'}
_H23_ORIGINALS={'fastscope/gui.py': 'a2d5d65cddc57705b98b0d898d93d6f58a2b141cbe6d4a3479f1e1d271fd431a', 'fastscope/h21_sync.py': '43f9af8b27c4e67a7a6ad54e579749c3546f5feb9e779b4a00076863201846ff'}
_H22_ORIGINALS={'fastscope/gui.py': '1b7fe58939b5b6687fc2c9e71ea8d36bdd680d365cb10041a3cf69f80f2f357d', 'fastscope/h22_order.py': 'af0d289443e292f2b2b4fbdcf149a39454f51f78dc6df8f793e805fcb836c5d1'}
_H15_NEW_VIEWER.update({'fastscope/h22_order.py': 'c2cc76fa8a45114299c71f1526361bf6d82f83cc7d4e51aab5dfefd9a2a2ad22', 'fastscope/h23_filter.py': 'be0d00b50da732ac22417e8dd2eb83aed7db5ea1b0712e4cb502811d15f38ecc'})
_GUI_NEW_SHA='a2d5d65cddc57705b98b0d898d93d6f58a2b141cbe6d4a3479f1e1d271fd431a'
_H15_NEW_VIEWER.update({'fastscope/h21_sync.py': '610ac729e9dc70c4ebc244734698718cb828b176be91894211fb0e487f3e71b8'})
_GUI_NEW_SHA='d681da4b1d792005c16572f768b4ca93f8c0228e648b16c64849df041846f216'
_H21_ORIGINALS={'fastscope/h21_groups.py': 'a82f172781635755c15cfe5ea9189c5186c67bae483c28df649f370668e1cbbd', 'fastscope/h21_sync.py': '143636bd59ea7292400e83e0a680b1e656447cf602c353d7cb7962eaecee1541', 'fastscope/h8_ui.py': 'e243fa33a18afe036deb00360e329b4044ec11c15af9edfa347556ad56c75e55', 'fastscope/gui.py': 'f6cf52575e2669c8230df8206a6c5ee7e3f1a479adce57ee9ef2d57a4318d607'}

_H19_ABI=('f479107887aa1c7b0e53defb83a8c25baabba0429888b775ba80ce356df8d302', 'c1b2669ccf65e8de7791e87e4663ccfa5829c7e35d9b2c98317eadd6d4782657', 'fdef007d46aaecc13236caeb920c23836d10e0b62227df0127528bcb067a143d', '2328d68da183a20c28cd3ca81bce0db7d6e3da881b91df5a1d757a94c92ca32d')
_H20_ORIGINALS={'fastscope/gui.py': '6350d6383ddb1286ef88866ec77a30c302475f09e035277a46f800e489502ea8', 'fastscope/h8_ui.py': '5c32099a4536d76b0336b895a3b1ca6fee55dc184d8949209df59b3c9bfe4661', 'fastscope/data.py': '79ac6690bc4b74c72960d7daab80cc083819888df64292387e812f2ef8d9536d', 'fastscope/h12_ui.py': 'd747dcd48e9ff9b57464e7c7cf2e4b8ec3f0f3d17093c9e30ae16fd402217115', 'fastscope_open.m': '9e92b6f73b535233cb827a2268deeaea9f0e402e647959a69dee8209ae537244', 'sl_customization.m': '7ec29cfee9765254746d5862695b0e96fdad503e091f85577d38a6220f22e1e2'}
_H19_ORIGINALS={'fastscope_capture.c': 'f479107887aa1c7b0e53defb83a8c25baabba0429888b775ba80ce356df8d302', 'fs_fxp.h': 'fdef007d46aaecc13236caeb920c23836d10e0b62227df0127528bcb067a143d', 'fastscope_prepare.m': 'd802bab0086c9e201ee2ea3ee24ede4c9581a334e93af96ce393fb7dbe0dbaf3', 'fastscope_preview.m': 'a1237472adb93078353fcd38042ea49373c9556ea201ff7aecdc5477a6d5039f', 'fastscope_setup_release.m': '4df3cd0d0560a516269dafc6379b3a820d6a19066c4283dd7321ee028df5be84', 'fastscope_smoketest_fixedpoint.m': '78096502fa646e3b0eb372f4d178c113424c9550346cb69f12ddb7f7f3678af0', 'fastscope/gui.py': '250921e01b8c5a1e036b1b4963ee4bf6bd7147ccaa9d706580af519b90286dc9', 'fastscope/h8_ui.py': '99e165e3cf8e7bd5c91db8bc8576c0a49347d6b78819cb007e12df7ade8ab9c8', 'fastscope/h15_preview.py': 'ec09bfd4bd7126223533f5f8220b232bd127290237aa96faaa6b7626a6967db7'}
_H18_ORIGINALS={'fastscope_capture.c': '83e4f37ee5dd2821527a5088bb22da7015fa2bc53a7aa01ce9571e3e671b5bdf', 'fastscope_open.m': 'a136ec9cf62884b9218e2f0b295617e75a3deda3de4f1933e6df64a247a57455', 'fastscope_prepare.m': 'efda2c453b54d564d3e47204f36a05f4d29ae6fafac701e24905295b92294f9d', 'fastscope_preview.m': '1604e80680bcc372fdcdc15617694931eb9ef216de0e04845ee345c66e5ff8c9', 'fastscope_compile_2016a.m': 'cf04fd4506760057e23f71bae0416b043b53497be2a4614182b402c3e29eb386', 'fastscope_install.m': '056a0d10c2a7701908af4b72aa87c3fedd88c8845ba909805d7fefc08b43bb94', 'fastscope_setup_release.m': '2357e0b78730050c50ec05ab665b88444f07001cf4fe8ad2af37495373e52f79', 'fastscope/gui.py': '113aa35fc39b679c70609555e861b20332713e4076eb5f8149f5a84e29854041', 'fastscope/h15_preview.py': 'db17b5dcd861c5d757e13ba03be3db1b5e4198832f814bef2df845f577d4cf6f'}
_H19_EXTRA={'fastscope_compile_2016a.m': '2328d68da183a20c28cd3ca81bce0db7d6e3da881b91df5a1d757a94c92ca32d', 'fastscope_install.m': 'b5ba62479b287a79205578bb8ba7daa3dc9f45a416ac903b88ce9c87ed89f36f'}
_H19_ADDED={'fs_fxp.h': '3e3896398e56fd0d8bf6ffcdf7f61ae0fb858133b787c056491f1d5d7104f013', 'fastscope_smoketest_fixedpoint.m': '7c2b1fa46feea3a57db976f0eb5c367e93791ac7473e497765cab736729c62e7', 'fastscope_topology.m': '5eeb88963800a06163408c3e0a17a55c6d599afec117a7abdb5a63fc8552e7b9'}
_H20_EXTRA={}
_H20_ADDED={'fs_cplx.h': '173ca1c8b4e491b7de3b530bc198437a373d634334a792557f941611fbee7a13', 'fastscope_smoketest_numeric.m': 'f59b39e90b138c76e6326b2046fa3eeadbcf30c1b7cb3a57a616bb6012a92af0'}
_H19_REQUIRED={'fastscope_capture.c': 'a38e071a1d8b15f011e4f5692baa85e80e58f7f55b64435a9e900cecf2e7bae9', 'fs_record.h': 'c1b2669ccf65e8de7791e87e4663ccfa5829c7e35d9b2c98317eadd6d4782657'}
_H17_ORIGINALS={'fastscope/data.py': '06b99aa72ed46090a9e675dc7e5cf81e1a59334dbc07d8fc552150a232df32e2', 'fastscope/gui.py': '2217ed96b82d2d0d6f6e1ac745b481208f60f22f3f3cbf4be3a0052b9b89129a', 'fastscope/h8_ui.py': '9506eba2a621c8723899fa7cdb8333f8270ca2faf351147e9e70955c3e4a1725'}
_H16_ORIGINALS={'fastscope_preview.m': 'd7166900f3f1492cc0851bce76dbf8cc0c6ca68975636ec98b6ab16b812522a0', 'fastscope_prepare.m': '53a7e54a2fd215d162d4ae1da03cf525cab882dab3d029102a9128a355facc81'}
_H15_ORIGINALS={'sl_customization.m': '71b6d32d02a4c2cbc46a40a2dacbfa28f759ebaec6d9fcd976e6b960e6334908', 'fastscope_preview.m': 'b369463870bf1cf3c7c4d83dc0f0cada34da63aa868daffda55332592aee8406', 'fastscope_open.m': 'c0774a1d9d2d840f1137db7d8308457de25c06646f6e05cf505bc68fede15e6c', 'fastscope_prepare.m': 'ab6097eec2fd6e5c2f44c59dad4892069d461403cec23f9d249a5367fd69a092', 'fastscope/gui.py': '0205b91422ac7a2dabcf0f17890d52a16649b9e082a716b1083098d48e5e635a', 'fastscope/h8_ui.py': '0f3f0f9c4259a593abef0f9561c83dfadf72b59c093fe074405d120169b5b2a0', 'fastscope/h15_preview.py': 'f06da0f4f1ebf512d3588a66845b0dcaf8a50bc0105147457c76e948c22375d4'}

# H25 viewer-only migration. Old hashes are from the byte-verified H24 Lite.
_H24_ORIGINALS={'fastscope/calculator.py': 'fe9527ac3ff75ea4a99e6d36abeca042d92a921eeb4a300d44364b9315cc18f7', 'fastscope/gui.py': 'd681da4b1d792005c16572f768b4ca93f8c0228e648b16c64849df041846f216', 'fastscope/h22_calculation.py': 'ebefd7fe3f489760755d3a0bd7928563f72fb4c8c97cef8f3a87256102bced5d', 'fastscope/h22_order.py': 'c2cc76fa8a45114299c71f1526361bf6d82f83cc7d4e51aab5dfefd9a2a2ad22'}
# H26: allow precisely the published H25 order implementation as a migration source.
_H25_ORIGINALS={'fastscope/h22_order.py': '7ba412074f294976c4b7ad48a54e434af5502b5718e59899de1c117b99f23bc4'}
_H15_NEW_VIEWER.update({'fastscope/h22_calculation.py': 'c33c31256e06d1f896338bea5124a29cdf296cebb0df192a7f5b65fd373cf5ef', 'fastscope/h22_order.py': '7ba412074f294976c4b7ad48a54e434af5502b5718e59899de1c117b99f23bc4', 'fastscope/h25_calc_ui.py': 'afa050d00c83dabfbcd516ee1717d251059f62dcb30e0af1ab80b4a27cb0e7cb'})
_H15_NEW_VIEWER['fastscope/h22_order.py']='cfca228ea8a0c934052de99847c835a0e6eb5e8bf510928fc5253b678bebfcb3'
_GUI_NEW_SHA='651650ba0ce4258933348f219abc4cd470a9106d48d41bebd30e0cf62d040637'
_CALC_SHA='59ff7acd72a2c1b85cf712fe33b06fd1df59d17accc4dc0d66c7152f05fdfb8d'

def _h7_targets():
    return {'viewer':{**_H15_NEW_VIEWER,'fastscope/peaks.py':_PEAKS_SHA,'fastscope/h13_sync.py':_SYNC_SHA,'fastscope/gui.py':_GUI_NEW_SHA,'fastscope/analysis.py':_ANALYSIS_NEW_SHA,'fastscope/archive.py':_ARCHIVE_SHA,'fastscope/h12_ui.py':_UI12_SHA,'fastscope/data.py':_DATA_NEW_SHA, 'fastscope/calculator.py':_CALC_SHA,'fastscope/interval.py':_INTERVAL_SHA,'fastscope/h8_ui.py':_UI8_SHA},
            'matlab':{**_H20_EXTRA,**_H20_ADDED,**_H19_REQUIRED,**_H19_EXTRA,**_H19_ADDED,**_H15_NEW_MATLAB,'fastscope_cohort.m':_COHORT_SHA,'fastscope_open.m':_OPEN_NEW_SHA,'fastscope_prepare.m':_PREPARE_NEW_SHA,'fastscope_setup_release.m':_SETUP_NEW_SHA,
                      'fastscope_build_library.m':_LIBRARY_NEW_SHA,'fastscope_layout.m':_LAYOUT_SHA,'fastscope_register_release.m':_REGISTER_NEW_SHA}}

def _safe_ancestry(path,root):
    for d in (path.parent,*path.parent.parents):
        if d.is_symlink() or getattr(os.path,'isjunction',lambda _:False)(d):
            raise RuntimeError(f'安装目录包含链接，未覆盖：{d}')
        if d==root: return
    raise RuntimeError(f'安装来源路径错误：{path}')

def _add_source(dst,raw):
    # Publish fully-written bytes without replacing user files appearing during install.
    temp=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.fastscope_add_',suffix='.tmp',dir=dst.parent,delete=False) as f:
            temp=Path(f.name);f.write(raw);f.flush();os.fsync(f.fileno())
        if os.name=='nt':os.rename(temp,dst) # Windows rename fails on existing target.
        else:os.link(temp,dst) # POSIX rename would replace an existing target.
    finally:
        if temp is not None:temp.unlink(missing_ok=True)

def _regular(p):
    return p.is_file() and not p.is_symlink() and not getattr(os.path,'isjunction',lambda _:False)(p)

def _present(p):
    return p.exists() or p.is_symlink()

def _sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def _preflight_backup(old,before,suffix):
    b=old.with_name(old.name+suffix)
    if _present(b) and (not _regular(b) or b.read_bytes()!=before):
        raise RuntimeError(f'已有备份内容不符或不是普通文件，未更改：{b}')
    return b

def _failed_build_evidence(root,current_log,binfile):
    # Only compare actual prior MATLAB launches. Empty current/preflight-only
    # directories are not MATLAB attempts. Never fall back to an older success/error
    # after a newer MATLAB log (even if the newer run has no status yet).
    logs=root/'logs';rows=[]
    if logs.is_dir() and not logs.is_symlink():
        for d in logs.iterdir():
            if d==current_log or not d.is_dir() or d.is_symlink():continue
            m=re.fullmatch(r'(?:repair_)?(\d{8}_\d{6})_[0-9a-fA-F]{6,32}',d.name)
            if not m:continue
            st=d/'R2016a.status.txt';log=d/'R2016a.matlab.log'
            if not (_present(st) or _present(log)):continue
            try:start=dt.datetime.strptime(m[1],'%Y%m%d_%H%M%S').timestamp()
            except ValueError:continue
            rows.append((start,max((p.stat().st_mtime for p in (st,log) if _regular(p)),default=0),st))
    if not rows:return None
    rows.sort(key=lambda v:(v[0],v[1]),reverse=True)
    start,end,st=rows[0]
    if not _regular(st) or st.stat().st_size>2_000_000:return None
    body=st.read_text(encoding='utf-8-sig',errors='replace')
    lines=body.splitlines()
    if len(lines)<2 or lines[0].strip()!='ERROR' or lines[1].strip()!='R2016a: build C MEX with the R2016a-compatible toolchain':return None
    if not all(token in body for token in ('fastscope_setup_release>filedigest','fastscope_setup_release>record_generated')):return None
    if not re.search(r'record_generated\s*\(\s*mexpath\s*\)',body):return None
    if not start-5<=binfile.stat().st_mtime<=st.stat().st_mtime+5:return None
    return st

def _generated_preflight(dst,current_log,src):
    binary=dst/'fastscope_capture.mexw64';lib=dst/'FastScope.slx'
    stamp=binary.with_name(binary.name+'.passed-smoke')
    for obj in (lib,binary):
        tag=obj.with_name(obj.name+'.fastscope-checksum')
        if _present(tag):
            if not _regular(obj) or not _regular(tag) or tag.stat().st_size>256 or tag.read_bytes().strip().decode('ascii','replace')!=_sha(obj):
                raise RuntimeError(f'现有生成文件或校验标记不一致，保留原样：{obj}')
        elif _present(obj) and obj==lib:
            raise RuntimeError(f'已有未标记的库文件，保留原样：{obj}')
    if _present(stamp):
        tag=binary.with_name(binary.name+'.fastscope-checksum')
        if not _regular(binary) or not _regular(tag) or not _regular(stamp) or stamp.stat().st_size>256 or stamp.read_bytes().strip()!=tag.read_bytes().strip():
            raise RuntimeError(f'现有测试标记与文件不一致，保留原样：{stamp}')
    abi=binary.with_name(binary.name+'.source-abi')
    if _present(abi):
        if not _regular(abi) or abi.stat().st_size>400 or not _regular(stamp):
            raise RuntimeError(f'未知 MEX ABI 标记，保留原样：{abi}')
        text=abi.read_bytes().strip()
        if not (re.fullmatch(rb'FSABI1(:[0-9a-f]{64}){5}',text) or re.fullmatch(rb'FSABI2(:[0-9a-f]{64}){6}',text)) or text.split(b':')[1]!=_sha(binary).encode():
            raise RuntimeError(f'MEX 与 ABI 标记不符，保留原样：{abi}')
        files=[dst/n for n in ('fastscope_capture.c','fs_record.h','fs_fxp.h','fastscope_compile_2016a.m')]
        mode=text.split(b':',1)[0]
        if mode==b'FSABI2':files.append(dst/'fs_cplx.h')
        installed=tuple(_sha(p) if _regular(p) else None for p in files)
        recorded=tuple(s.decode('ascii') for s in text.split(b':')[2:])
        expected_old=_H19_ABI
        expected_new=tuple(_sha(src/p.name) if _regular(src/p.name) else None for p in files)
        recoverable=mode==b'FSABI1' and recorded==expected_old
        if recoverable:
            for p,seen,o,n in zip(files,installed,expected_old,expected_new):
                if seen==o:continue
                saved=p.with_name(p.name+'.before-h20.bak')
                if seen!=n or not _regular(saved) or _sha(saved)!=o:recoverable=False;break
        if recorded!=installed and not recoverable:
            raise RuntimeError(f'当前 MEX ABI 与安装源文件不一致，旧文件未改动：{abi}')
    if not _present(binary) or _present(binary.with_name(binary.name+'.fastscope-checksum')):return None
    # An orphan MEX is never accepted as valid, executed or deleted. Only a
    # corroborated result from the immediately preceding known failed run may be
    # moved out of the way so that MATLAB recompiles a fresh copy.
    problem=f'无法将无校验标记的 MEX 与上次已知的校验失败可靠对应，保留原样：{binary}'
    if not _regular(binary) or not (1024<=binary.stat().st_size<=128*1024*1024):raise RuntimeError(problem)
    for folder,name,allowed in ((src,'fastscope_capture.c',(_CAPTURE_NEW_SHA,)),(dst,'fastscope_capture.c',(_CAPTURE_NEW_SHA,_H18_ORIGINALS.get('fastscope_capture.c'),_H19_ORIGINALS.get('fastscope_capture.c'))),
                                 (src,'fastscope_setup_release.m',(_SETUP_NEW_SHA,)),(dst,'fastscope_setup_release.m',(_SETUP_OLD_SHA,_SETUP_H6_SHA,_SETUP_NEW_SHA))):
        p=folder/name
        if not _regular(p) or _sha(p) not in allowed:raise RuntimeError(problem)
    st=_failed_build_evidence(dst.parents[2],current_log,binary)
    if st is None:raise RuntimeError(problem)
    raw=binary.read_bytes()
    off=int.from_bytes(raw[60:64],'little')
    if raw[:2]!=b'MZ' or not (64<=off<=len(raw)-26) or raw[off:off+6]!=b'PE\x00\x00\x64\x86' or raw[off+24:off+26]!=b'\x0b\x02' or not int.from_bytes(raw[off+22:off+24],'little')&0x2000:
        raise RuntimeError(problem)
    if not all(lit in raw for lit in (b'mexFunction',b'fastscope_prepare',b'FastScope: nonfinite capture time.',b'FastScope: allocation failed.')):
        raise RuntimeError(problem)
    return binary,hashlib.sha256(raw).hexdigest(),st

def _preserve_unmarked(plan):
    binary,digest,st=plan
    if not _regular(binary) or _sha(binary)!=digest or any(_present(binary.with_name(binary.name+s)) for s in ('.fastscope-checksum','.passed-smoke')):
        raise RuntimeError('待备份的 MEX 或标记发生变化；未移动该文件。')
    dest=Path(tempfile.mkdtemp(prefix='FastScope_unmarked_MEX_backup_',dir=binary.parent))/(binary.name+'.bak')
    binary.rename(dest) # Same volume; destination in a new exclusively created private directory.
    print(f'已保留上次失败时的 MEX：{dest}\n失败记录：{st}；不会加载此备份，将重新编译。')


def _capture_source_retry(old, before, after,suffix):
    if old.is_symlink() or old.read_bytes()!=before:
        raise RuntimeError(f'源文件在检查后发生变化，未覆盖：{old}')
    backup=_preflight_backup(old,before,suffix)
    if backup.is_symlink():raise RuntimeError(f'备份路径是链接，未覆盖：{backup}')
    if backup.exists():
        if not backup.is_file() or backup.read_bytes()!=before:
            raise RuntimeError(f'已有备份内容不符，未更改：{backup}')
    else:
        with backup.open('xb') as f:
            f.write(before);f.flush();os.fsync(f.fileno())
    temp=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.fastscope_fix_',suffix='.tmp',dir=old.parent,delete=False) as f:
            temp=Path(f.name)
            f.write(after);f.flush();os.fsync(f.fileno())
        if old.is_symlink() or old.read_bytes()!=before:
            raise RuntimeError(f'源文件在修复过程中发生变化，未覆盖：{old}')
        temp.replace(old)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)
    print('已更新核验过的 FastScope 原版文件，旧版备份：'+str(backup))


_H23_STOCK = {}  # enabled by unified setup only after media and path validation

def deploy(src,dst,current_log=None,preflight_only=False):
    """Transactional first install. Reruns verify existing files; never clobber changed files."""
    if not src.is_dir():raise FileNotFoundError(f'安装介质不完整：{src}')
    if src.name in ('matlab','viewer') and src==HERE/'payload'/src.name:
        for rel,digest in ({**_H20_EXTRA,**_H20_ADDED,**_H19_EXTRA,**_H19_REQUIRED,**_H19_ADDED,**_H15_NEW_MATLAB} if src.name=='matlab' else _H15_NEW_VIEWER).items():
            f=src/rel
            if not _regular(f) or _sha(f)!=digest:raise RuntimeError(f'拒绝安装来源未验证的 FastScope 扩展：{f}')
    if not preflight_only:dst.parent.mkdir(parents=True,exist_ok=True)
    if not dst.exists():
        if preflight_only:return
        with tempfile.TemporaryDirectory(prefix='.fastscope_stage_',dir=dst.parent) as td:
            stage=Path(td)/'payload'
            shutil.copytree(src,stage)
            os.rename(stage,dst)
        return
    if not dst.is_dir():raise OSError(f'目标不是目录：{dst}')
    files=[f.relative_to(src) for f in src.rglob('*') if f.is_file()]
    # Local Python app caches are not shipped sources or part of an install.
    # Do NOT exclude wheel-owned caches in viewer/runtime (manifested upstream).
    if src.name=='viewer':
        files=[r for r in files if not (r.parts[0]=='fastscope' and '__pycache__' in r.parts)]
    source_retries=[]
    matlab=(src.name=='matlab' and src.parent.name=='payload' and tuple(dst.parts[-4:])==('v0.1.1-r2016a','releases','R2016a','matlab'))
    changed={'fastscope_capture.c':(_CAPTURE_OLD_SHA,_CAPTURE_NEW_SHA,'.before-r2016a-macro-fix.bak'),
             'fastscope_setup_release.m':(_SETUP_OLD_SHA,_SETUP_NEW_SHA,'.before-r2016a-digest-fix.bak'),
             'fastscope_build_library.m':(_LIBRARY_OLD_SHA,_LIBRARY_NEW_SHA,'.before-r2016a-params-fix.bak'),
             'fastscope_register_release.m':(_REGISTER_OLD_SHA,_REGISTER_NEW_SHA,'.before-r2016a-startup-fix.bak')}
    viewer=(src.name==dst.name=='viewer' and src.parent.name=='payload' and dst.parent.name=='v0.1.1-r2016a')
    changed=changed if matlab else {}
    if matlab:changed.update({k:(_H18_ORIGINALS[k],v,'.before-h19.bak') for k,v in _H19_EXTRA.items()})
    if matlab:changed.update({k:(_H19_ORIGINALS[k],v,'.before-h20.bak') for k,v in _H20_EXTRA.items()})
    if matlab:changed['fastscope_open.m']=(_OPEN_H9_SHA,_OPEN_NEW_SHA,'.before-h10-open.bak')
    if matlab:changed['fastscope_prepare.m']=(_PREPARE_OLD_SHA,_PREPARE_NEW_SHA,'.before-h5-names-fix.bak')
    if viewer:changed['fastscope/data.py']=(_DATA_H10_SHA,_DATA_NEW_SHA,'.before-h11-progress.bak')
    if viewer:changed['fastscope/analysis.py']=(_ANALYSIS_H11_SHA,_ANALYSIS_NEW_SHA,'.before-h12-fft.bak')
    if viewer:changed['fastscope/gui.py']=(_GUI_OLD_SHA,_GUI_NEW_SHA,'.before-h5-zoom-fix.bak')
    additions=({**_H15_NEW_VIEWER,'fastscope/peaks.py':_PEAKS_SHA,'fastscope/h13_sync.py':_SYNC_SHA,'fastscope/archive.py':_ARCHIVE_SHA,'fastscope/h12_ui.py':_UI12_SHA,'fastscope/calculator.py':_CALC_SHA,'fastscope/interval.py':_INTERVAL_SHA,'fastscope/h8_ui.py':_UI8_SHA} if viewer else
               {**_H20_ADDED,**_H19_ADDED,**_H15_NEW_MATLAB,'fastscope_cohort.m':_COHORT_SHA,'fastscope_layout.m':_LAYOUT_SHA} if matlab else {})
    repairs=[];new_sources=[]
    for rel in files:
        old=dst/rel
        rk=rel.as_posix()
        if _H23_STOCK and not _present(old):
            key=src.name+'/'+rk
            if key not in _H23_STOCK or not _regular(src/rel) or _sha(src/rel)!=_H23_STOCK[key]:
                raise RuntimeError(f'Cannot restore unverified missing file: {old}')
            _safe_ancestry(old,dst)
            if not preflight_only: repairs.append((old,src/rel))
            continue
        if rk in additions:
            _safe_ancestry(old,dst.parents[2] if matlab else dst.parent)
            source=src/rel
            if not _regular(source) or _sha(source)!=additions[rk]:raise RuntimeError(f'H7 新增源文件未通过校验：{source}')
            raw=source.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=additions[rk]:raise RuntimeError(f'源文件在检查后发生变化：{source}')
            if not _present(old):
                new_sources.append((old,raw));continue
            if rk in _H25_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H25_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h26.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H24_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H24_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h25.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H23_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H23_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h24.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H22_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H22_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h23.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H21_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H21_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h22.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H20_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H20_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h21.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H19_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H19_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h20.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H18_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H18_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h19.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H17_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H17_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h18.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H16_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H16_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h17.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H15_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H15_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h16.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H14_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H14_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h15.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H13_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H13_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h14.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if rk in _H12_ORIGINALS and _regular(old):
                before=old.read_bytes()
                if hashlib.sha256(before).hexdigest()==_H12_ORIGINALS[rk] and before!=raw:
                    suffix='.before-h13.bak';_preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if viewer and rk=='fastscope/h8_ui.py' and _regular(old):
                before=old.read_bytes()
                prior=hashlib.sha256(before).hexdigest()
                suffix={_UI11_SHA:'.before-h12-style.bak',_UI8_PRIOR_SHA:'.before-h9-toolbar.bak',_UI9_PRIOR_SHA:'.before-h10-toolbar.bak'}.get(prior)
                if suffix and before!=raw:
                    _preflight_backup(old,before,suffix)
                    source_retries.append((old,before,raw,suffix));continue
            if not _regular(old) or old.read_bytes()!=raw:raise RuntimeError(f'H7 新增文件路径已有其他内容；未修改：{old}')
            continue
        sha=_VIEWER_CACHE_REPAIR.get(rel.as_posix()) if src.name==dst.name=='viewer' else None
        if sha and not old.exists() and not old.is_symlink():
            raw=(src/rel).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=sha:
                raise RuntimeError(f'拒绝修复：补充文件不是已核验的官方 PySide6 文件：{src/rel}')
            repairs.append((old,raw))
            continue
        if rel.as_posix() in changed and not (_regular(old) and _regular(src/rel)):
            raise RuntimeError(f'源文件缺失或不是普通文件，保留原样：{old}')
        if rel.as_posix() in changed:
            # Never follow a redirected directory for migrated source.
            _safe_ancestry(old,dst.parents[2] if matlab else dst.parent)
            prior,new,suffix=changed[rel.as_posix()]
            before=old.read_bytes();after=(src/rel).read_bytes()
            installed_hash=hashlib.sha256(before).hexdigest()
            if viewer and rel.as_posix()=='fastscope/gui.py' and installed_hash==_GUI_H5_SHA:
                # Keep the H4 originals preserved by H5; H6 gets its own backup.
                prior,suffix=_GUI_H5_SHA,'.before-h6-gestures.bak'
            if viewer and rk=='fastscope/gui.py' and installed_hash==_GUI_H6_SHA:
                prior,suffix=_GUI_H6_SHA,'.before-h7-ui.bak'
            if matlab and rk in ('fastscope_prepare.m','fastscope_build_library.m','fastscope_setup_release.m'):
                h6={'fastscope_prepare.m':_PREPARE_H6_SHA,'fastscope_build_library.m':_LIBRARY_H6_SHA,
                    'fastscope_setup_release.m':_SETUP_H6_SHA}[rk]
                if installed_hash==h6:prior,suffix=h6,'.before-h7-layout.bak'
            if matlab and rk=='fastscope_prepare.m' and installed_hash==_PREPARE_H11_SHA:
                prior,suffix=_PREPARE_H11_SHA,'.before-h12-storage.bak'
            if viewer and rk=='fastscope/gui.py' and installed_hash==_GUI_H11_SHA:
                prior,suffix=_GUI_H11_SHA,'.before-h12-ui.bak'
            if viewer and rk=='fastscope/gui.py' and installed_hash==_GUI_H10_SHA:
                prior,suffix=_GUI_H10_SHA,'.before-h11-ui.bak'
            if viewer and rk=='fastscope/gui.py' and installed_hash==_GUI_H9_SHA:
                prior,suffix=_GUI_H9_SHA,'.before-h10-ui.bak'
            if viewer and rk=='fastscope/gui.py' and installed_hash==_GUI_H8_SHA:
                prior,suffix=_GUI_H8_SHA,'.before-h9-ui.bak'
            if viewer and rk=='fastscope/gui.py' and installed_hash==_GUI_H7_SHA:
                prior,suffix=_GUI_H7_SHA,'.before-h8-ui.bak'
            if matlab and rk in ('fastscope_prepare.m','fastscope_build_library.m','fastscope_setup_release.m'):
                h7={'fastscope_prepare.m':_PREPARE_H7_SHA,'fastscope_build_library.m':_LIBRARY_H7_SHA,
                    'fastscope_setup_release.m':_SETUP_H7_SHA}[rk]
                if installed_hash==h7:prior,suffix=h7,'.before-h8-library.bak'
            if matlab and rk=='fastscope_prepare.m' and installed_hash==_PREPARE_H9_SHA:
                prior,suffix=_PREPARE_H9_SHA,'.before-h10-owner.bak'
            if rk in _H12_ORIGINALS and installed_hash==_H12_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h13.bak'
            if rk in _H13_ORIGINALS and installed_hash==_H13_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h14.bak'
            if rk in _H14_ORIGINALS and installed_hash==_H14_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h15.bak'
            if rk in _H15_ORIGINALS and installed_hash==_H15_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h16.bak'
            if rk in _H16_ORIGINALS and installed_hash==_H16_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h17.bak'
            if rk in _H17_ORIGINALS and installed_hash==_H17_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h18.bak'
            if rk in _H18_ORIGINALS and installed_hash==_H18_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h19.bak'
            if rk in _H19_ORIGINALS and installed_hash==_H19_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h20.bak'
            if rk in _H20_ORIGINALS and installed_hash==_H20_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h21.bak'
            if rk in _H21_ORIGINALS and installed_hash==_H21_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h22.bak'
            if rk in _H22_ORIGINALS and installed_hash==_H22_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h23.bak'
            if rk in _H23_ORIGINALS and installed_hash==_H23_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h24.bak'
            if rk in _H24_ORIGINALS and installed_hash==_H24_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h25.bak'
            if rk in _H25_ORIGINALS and installed_hash==_H25_ORIGINALS[rk]:prior,suffix=installed_hash,'.before-h26.bak'
            if before!=after and installed_hash==prior and hashlib.sha256(after).hexdigest()==new:
                if rel.as_posix()=='fastscope_capture.c' and _present(dst/'fastscope_capture.mexw64'):
                    obj=dst/'fastscope_capture.mexw64';tag=obj.with_name(obj.name+'.fastscope-checksum')
                    safe=(_regular(obj) and _regular(tag) and tag.stat().st_size<=256 and tag.read_bytes().strip()==_sha(obj).encode())
                    if not (installed_hash in (_H18_ORIGINALS.get(rk),_H19_ORIGINALS.get(rk)) and (safe or _generated_preflight(dst,current_log,src))):
                        raise RuntimeError(f'旧 C 源码的目录已存在未知 MEX，保留原样：{dst}')
                _preflight_backup(old,before,suffix)
                source_retries.append((old,before,after,suffix)); continue
        if not old.is_file() or not filecmp.cmp(src/rel,old,shallow=False):
            raise RuntimeError(f'已有安装文件缺失或与包不同，未覆盖：{old}\n请先自行备份并将该安装目录移开，再重新运行安装器。')


    # First check every existing source/destination; a separate conflict must not
    # trigger ANY repair. Exclusive creation also protects files added meanwhile.
    recovery=_generated_preflight(dst,current_log,src) if matlab else None
    if preflight_only:return
    if recovery:_preserve_unmarked(recovery)
    for dest,raw in new_sources:_add_source(dest,raw)
    for retry in source_retries:_capture_source_retry(*retry)
    for old,raw in repairs:
        old.parent.mkdir(parents=True,exist_ok=True)
        if isinstance(raw,Path):
            buf=raw.read_bytes()
            if hashlib.sha256(buf).hexdigest()!=_H23_STOCK[src.name+'/'+old.relative_to(dst).as_posix()]:
                raise RuntimeError(f'Repair source changed: {raw}')
            _add_source(old,buf);continue
        with old.open('xb') as new:
            new.write(raw)
        print('已补全缺失的 PySide6 原版文件：'+str(old))


def preflight_installed_update(payload,root,logdir):
    """Check both destinations before touching either; require owned outputs; MATLAB decides whether the stock library needs its H7 callback."""
    m=root/'releases'/TARGET/'matlab'
    targets=_h7_targets()
    for tree,mapping in targets.items():
        for rel,digest in mapping.items():
            f=payload/tree/rel
            if not _regular(f) or _sha(f)!=digest:raise RuntimeError(f'更新包源文件未通过校验：{f}')
    for name in ('fastscope_capture.mexw64','fastscope_capture.mexw64.fastscope-checksum',
                 'fastscope_capture.mexw64.passed-smoke','FastScope.slx','FastScope.slx.fastscope-checksum'):
        if not _regular(m/name):raise RuntimeError(f'更新要求已通过测试的 R2016a 安装，缺少：{m/name}。首次安装或失败重试请使用相应入口。')
    # This entry is intentionally narrower than REPAIR/INSTALL. Reject a tree
    # that also needs one of the older migrations; don't silently repair it.
    for src,dst in ((payload/'viewer',root/'viewer'), (payload/'matlab',m)):
        allowed=targets[src.name]
        for f in src.rglob('*'):
            rel=f.relative_to(src)
            if not f.is_file() or rel.as_posix() in allowed:continue
            if src.name=='viewer' and rel.parts[0]=='fastscope' and '__pycache__' in rel.parts:continue
            other=dst/rel
            if not _regular(other) or not filecmp.cmp(f,other,shallow=False):
                raise RuntimeError(f'已有安装不是相符的版本；本次更新不修改此文件：{other}')
    for name,accepted in (('fastscope_build_library.m',(_LIBRARY_OLD_SHA,_LIBRARY_H6_SHA,_LIBRARY_H7_SHA,_LIBRARY_NEW_SHA)),
                          ('fastscope_setup_release.m',(_SETUP_OLD_SHA,_SETUP_H6_SHA,_SETUP_H7_SHA,_SETUP_NEW_SHA))):
        if not _regular(m/name) or _sha(m/name) not in (*accepted,_H12_ORIGINALS[name],_H13_ORIGINALS.get(name),_H14_ORIGINALS.get(name),_H18_ORIGINALS.get(name),_H19_ORIGINALS.get(name)):
            raise RuntimeError(f'更新仅适用于已验证的 Hotfix1 或更新版本，未修改：{m/name}')
    deploy(payload/'viewer',root/'viewer',preflight_only=True)
    deploy(payload/'matlab',m,current_log=logdir,preflight_only=True)


def runtime_check(root,runner=subprocess.run):
    viewer=root/'viewer'
    # This also exercises the Qt platform plugin and the packaged FastScope imports.
    cmd=[str(viewer/'runtime'/'python.exe'),'-B','-c',
         'from fastscope.gui import ScopeWindow; from PySide6.QtWidgets import QApplication; '
         'import numpy as np; app=QApplication([]); assert np.arange(3).sum()==3; print("FastScope runtime OK")']
    cp=runner(cmd,cwd=viewer,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90,check=False)
    if cp.returncode:raise RuntimeError('查看器运行库自检失败（退出码 '+str(cp.returncode)+'）：\n'+
                                           cp.stdout.decode('utf-8','replace')[-2400:])


def safe_compiler_path(root):
    """Old TDM must not receive spaces; prefer an actual existing Win32 short alias."""
    path=str(root.resolve())
    if path.isascii() and not any(c.isspace() for c in path):return path
    if os.name!='nt':raise ValueError('编译器路径含空格或非 ASCII 字符且没有 Windows 短路径。')
    import ctypes
    from ctypes import wintypes
    fn=ctypes.WinDLL('kernel32',use_last_error=True).GetShortPathNameW
    fn.argtypes=(wintypes.LPCWSTR,wintypes.LPWSTR,wintypes.DWORD);fn.restype=wintypes.DWORD
    n=fn(path,None,0)
    if n:
        buf=ctypes.create_unicode_buffer(n+1)
        n2=fn(path,buf,len(buf))
        if n2 and n2<len(buf):
            alias=buf.value
            if alias.isascii() and not any(c.isspace() for c in alias) and os.path.samefile(path,alias):return alias
    raise ValueError('旧版 TDM 编译器需要无空格/ASCII 路径；此目录没有可用的 8.3 短名称。')


def bundled_compiler(payload,root,runner=subprocess.run):
    src=payload/'toolchain'/'tdm64';dst=root/'toolchain'/'tdm64'
    if not src.is_dir():
        return None,'安装包不含便携 TDM；将尝试当前 MATLAB 已安装且受支持的 C 编译器。'
    try:
        # The no-download retry probes the already installed compiler in place.
        if src.resolve()!=dst.resolve(): deploy(src,dst)
        where='用户专用目录'
        try:alias=safe_compiler_path(dst)
        except ValueError:
            # TDM is needed only while this installer builds the MEX; this second,
            # already verified copy is useful on volumes that disable 8.3 aliases.
            alias=safe_compiler_path(src);where='本次解压目录（仅安装时使用）'
        gcc=Path(alias)/'bin'/'gcc.exe'
        if not gcc.is_file(): raise FileNotFoundError('未找到包内 bin/gcc.exe')
        def probe(flag):
            cp=runner([str(gcc),flag],cwd=dst,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=30,check=False)
            txt=cp.stdout.decode('utf-8','replace').strip()
            if cp.returncode:raise RuntimeError(f'gcc {flag} 退出码 {cp.returncode}: {txt[:250]}')
            return txt
        ver=probe('-dumpversion');machine=probe('-dumpmachine');banner=probe('--version')
        if ver!='4.9.2' or machine!='x86_64-w64-mingw32' or not re.search(r'tdm',banner,re.I):
            raise ValueError(f'意外的编译器：版本={ver}、目标={machine}、标识={banner[:140]}')
        return alias,f'包内 TDM-GCC {ver}，{machine}（{where}）；编译器探测通过，仍须 MATLAB 编译与仿真验收。'
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
        return None,'包内编译器未通过检查：'+str(e)+'；不使用该编译器，改试 MATLAB 已安装且受支持的 C 编译器。'


def setup_release(rel,exe,root,payload,logdir,runner=subprocess.run,toolchain=None,unattended=False):
    if rel!=TARGET:raise ValueError('此发行包只支持 R2016a x64，不会启动其他 MATLAB。')
    m=root/'releases'/rel/'matlab'
    deploy(payload/'matlab',m,current_log=logdir)
    if not (m/'fastscope_setup_release.m').is_file():raise RuntimeError('MATLAB 安装入口缺失')
    status=logdir/(rel+'.status.txt'); log=logdir/(rel+'.matlab.log')
    if status.exists():raise RuntimeError('本次状态路径已存在；拒绝将历史记录视为成功。')
    mexroot=root
    if toolchain:
        try:mexroot=Path(safe_compiler_path(root))
        except (OSError,ValueError):pass  # MATLAB quotes source paths; native smoke test is authoritative.
    env=dict(os.environ,FASTSCOPE_INSTALL_MATLAB=str(mexroot/'releases'/rel/'matlab'),FASTSCOPE_INSTALL_ROOT=str(mexroot),
             FASTSCOPE_INSTALL_STATUS=str(status),FASTSCOPE_EXPECT_RELEASE=rel)
    env.pop('FASTSCOPE_TDM_ROOT',None)
    if toolchain:
        env.update(FASTSCOPE_TDM_ROOT=toolchain,MW_MINGW64_LOC=toolchain)
    cmd=[str(exe),'-wait','-nosplash','-nodesktop','-logfile',str(log),'-r',COMMAND]
    print(f'\n[{rel}] 正在运行 MATLAB（首次启动/编译可能需几分钟）。日志：{log}',flush=True)
    # CWD is neutral; do not run from an existing Simulink project.
    cp=runner(cmd,cwd=logdir,env=env,check=False,**({'stdin':subprocess.DEVNULL} if unattended else {}))
    body=status.read_text(encoding='utf-8-sig',errors='replace') if status.exists() else ''
    if cp.returncode or not body.splitlines() or body.splitlines()[0].strip()!='OK':
        raise RuntimeError(f'MATLAB 退出码 {cp.returncode}；{body.strip() or "未收到成功标记，见 MATLAB 日志（若已启动）"}')
    return body.strip()


def main(*,auto=False,matlab_root=None):
    if os.name!='nt':
        print('此安装器只适用于 Windows x64。');return 2
    print('FastScope 0.1.1 | MATLAB R2016a Windows x64 专用版\n无需管理员权限，不修改系统 PATH 或现有模型。')
    envroot=os.environ.get('LOCALAPPDATA')
    if not envroot:raise RuntimeError('缺少 LOCALAPPDATA，不能安全确定当前用户安装位置。')
    root=(Path(envroot)/'FastScope'/'v0.1.1-r2016a').resolve()
    payload=HERE/'payload'
    print(f'安装位置：{root}\n需要已安装并授权的 R2016a 和 Simulink。仅为当前用户生成/注册库与 MEX；优先检查随包编译器，不改变系统或 MATLAB 的默认编译器。')
    if auto:
        try:rows=select_auto(discover() if not matlab_root else (),matlab_root)
        except ValueError as exc:
            print('自动安装停止：'+str(exc));return 2
        print('已核实并自动选择 MATLAB R2016a 64 位：'+str(rows[0][1]),flush=True)
    else:rows=choose(discover())
    if not rows:
        print('已取消，未安装。');return 0
    directory=root/'logs'/(dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6])
    directory.mkdir(parents=True,exist_ok=False)
    results=[];failed=False
    try:
        print('正在部署并检查内置查看器…',flush=True)
        deploy(payload/'matlab',root/'releases'/TARGET/'matlab',current_log=directory,preflight_only=True)
        deploy(payload/'viewer',root/'viewer')
        runtime_check(root)
        toolchain,diag=bundled_compiler(payload,root)
        print(diag,flush=True); results.append(diag)
        (directory/'compiler.txt').write_text(diag+'\n',encoding='utf-8-sig')
        for rel,exe in rows:
            try:results.append('成功 '+rel+': '+setup_release(rel,exe,root,payload,directory,toolchain=toolchain,unattended=auto))
            except Exception as e:results.append('失败 '+rel+': '+str(e));failed=True
            print(results[-1])
    except Exception as e:
        failed=True;results.append('失败：'+str(e));print(results[-1])
    (directory/'summary.txt').write_text('\n\n'.join(results)+'\n',encoding='utf-8-sig')
    print(f'\n安装结果和日志：{directory}')
    if failed:print('未完成的发行版不能视为安装成功。请按日志修复编译器/许可等问题，再重新运行。')
    else:print('安装成功。打开所选 MATLAB 的 Simulink Library Browser，找到 FastScope 库。')
    return int(failed)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--auto',action='store_true')
    parser.add_argument('--matlab-root')
    args=parser.parse_args()
    if args.matlab_root and not args.auto:parser.error('--matlab-root requires --auto')
    try:
        if args.auto and (HERE/'setup23.py').is_file():
            import runpy
            rc=runpy.run_path(str(HERE/'setup23.py'))['install'](sys.modules[__name__],args.matlab_root,full=True)
        else:rc=main(auto=args.auto,matlab_root=args.matlab_root)
    except (EOFError,KeyboardInterrupt): print('\n安装已取消。');rc=2
    except Exception:traceback.print_exc();rc=1
    raise SystemExit(rc)
