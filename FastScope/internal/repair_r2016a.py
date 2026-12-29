"""Offline retry for the known R2016a failed compile; requires an installed viewer."""
import datetime as dt
import hashlib
import importlib.util
import os
from pathlib import Path
import sys
import traceback
import uuid


def load_installer():
    # Python embeddable ._pth deliberately omits host Python and the script dir.
    top=Path(__file__).resolve().parent
    spec=importlib.util.spec_from_file_location('fastscope_hotfix_installer',top/'template'/'installer.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod


def retry(root,ins,update=False):
    payload=ins.HERE/'payload'; dest=root/'releases'/'R2016a'/'matlab'
    if not (dest/'fastscope_capture.c').is_file() or not (root/'viewer'/'runtime'/'python.exe').is_file():
        raise RuntimeError('找不到先前失败安装的文件。本入口只用于重试，不会下载组件。全新安装请运行 INSTALL_Online.bat。')
    rows=ins.choose(ins.discover())
    if not rows: print('已取消，未更改。');return 0
    rel,exe=rows[0]
    logdir=root/'logs'/('repair_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8])
    logdir.mkdir(parents=True,exist_ok=False)
    result=[]
    try:
        # UPDATE is for existing validated installations. Check both source trees
        # before any source migration, then run the real installed Qt runtime.
        if update:
            ins.preflight_installed_update(payload,root,logdir)
        else:
            # Older H1-H3 failed installations can lack an owned library/MEX;
            # preserve their narrowly gated recovery path but also update viewer.
            ins.deploy(payload/'matlab',dest,current_log=logdir,preflight_only=True)
            ins.deploy(payload/'viewer',root/'viewer',preflight_only=True)
        ins.deploy(payload/'viewer',root/'viewer')
        ins.runtime_check(root)
        # Reuse the installed toolchain only. No pip, package downloads, registry
        # writes, or global compiler selection. Require the shipped gcc.exe hash.
        gcc=root/'toolchain'/'tdm64'/'bin'/'gcc.exe'
        pinned='27d8ea1223c1cf411773a39e8ef406d1f1d5d8956a0351ba8c74cc6c87978258'
        toolchain=None
        if gcc.exists() and hashlib.sha256(gcc.read_bytes()).hexdigest()==pinned:
            toolchain,diag=ins.bundled_compiler(root,root)
        else:diag='安装目录中无可核对的原版 TDM gcc.exe；不运行该文件，改试 MATLAB 已选的受支持编译器。'
        result.append(diag);print(diag)
        result.append(ins.setup_release(rel,exe,root,payload,logdir,toolchain=toolchain))
        print(result[-1])
        return 0
    except Exception as e:
        result.append('修复未成功：'+str(e));print(result[-1]);return 1
    finally:
        (logdir/'summary.txt').write_text('\n\n'.join(result)+'\n',encoding='utf-8-sig')
        print('本次日志：'+str(logdir))


def main():
    if os.name!='nt':print('仅适用于 Windows x64 上已尝试安装 FastScope 的 R2016a。');return 2
    base=os.environ.get('LOCALAPPDATA')
    if not base:raise RuntimeError('无法确定当前用户安装目录。')
    if sys.argv[1:]==['--update']:
        print('FastScope Hotfix22：显示组排序、完整快照计算及交互简化。有效的 H20 MEX 可复用；不联网。')
        return retry((Path(base)/'FastScope'/'v0.1.1-r2016a').resolve(),load_installer(),update=True)
    if sys.argv[1:]:raise ValueError('未知参数。')
    print('FastScope · R2016a 编译修复（仅重试先前失败的安装，不联网、不重新安装运行库）。')
    return retry((Path(base)/'FastScope'/'v0.1.1-r2016a').resolve(),load_installer())


if __name__=='__main__':
    try:rc=main()
    except (EOFError,KeyboardInterrupt):print('已取消。');rc=2
    except Exception:traceback.print_exc();rc=1
    raise SystemExit(rc)
