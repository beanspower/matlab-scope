"""FastScope H23 unified source migration and safe recovery (standard library only)."""
from pathlib import Path
import datetime, gzip, hashlib, importlib.util, json, os, traceback, uuid, time, threading
from contextlib import contextmanager

INVENTORY_SHA='4eeebd373cc76419a1ffbd78cced9ef33d984c37c75b7b1568b643b6e1f195be'

def inventory(ins):
    raw=(ins.HERE/'stock23.json.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=INVENTORY_SHA:raise ValueError('安装清单损坏，请重新解压完整软件包。')
    return json.loads(gzip.decompress(raw))

@contextmanager
def stage(emit,message,heartbeat=8):
    """Report elapsed waiting time, not an invented completion percentage."""
    emit(message)
    start=time.monotonic()
    stop=threading.Event()
    def pulse():
        while not stop.wait(heartbeat):
            emit(f'{message} · 已等待 {time.monotonic()-start:.0f} 秒')
    t=threading.Thread(target=pulse,daemon=True)
    t.start()
    try:
        yield
    finally:
        stop.set();t.join()
    emit(f'{message} · 完成 ({time.monotonic()-start:.1f}s)')

def verify_vendor(ins,base,stock,prefix,skip_caches=False,*,emit=print):
    plan=[(k,h) for k,h in stock.items() if k.startswith(prefix+'/')]
    done=0
    read=0
    clock=time.monotonic()
    started=clock
    label=('查看器依赖' if prefix=='viewer/runtime' else 'TDM 编译器')
    def progress(force=False):
        nonlocal clock
        now=time.monotonic()
        if force or now-clock>=1.0:
            emit(f'{label}校验：{done}/{len(plan)} 文件 ({100*done/max(len(plan),1):.0f}%) · 已读取 {read/(1024*1024):.1f} MiB · {now-started:.1f}s')
            clock=now
    progress(True)
    missing=[]
    for k,h in plan:
        p=base / k[len(prefix)+1:]
        ins._safe_ancestry(p,base)
        if not ins._present(p):
            if not (skip_caches and 'runtime/'+p.relative_to(base).as_posix() in ins._VIEWER_CACHE_REPAIR):
                missing.append(k)
        else:
            if not ins._regular(p):raise RuntimeError(f'文件与原版校验不符，未覆盖：{p}')
            sha=hashlib.sha256()
            with p.open('rb') as fh:
                for chunk in iter(lambda:fh.read(1024*1024),b''):
                    sha.update(chunk);read+=len(chunk);progress()
            if sha.hexdigest()!=h:raise RuntimeError(f'文件与原版校验不符，未覆盖：{p}')
        done+=1;progress()
    progress(True)
    emit(f'{label}：已检查 {done} 文件；需补齐 {len(missing)} 文件。')
    if prefix=='viewer/runtime' and base.is_dir():
        emit('检查运行目录中是否存在未核验程序…')
        for item in base.rglob('*'):
            if not item.is_file():continue
            r=item.relative_to(base)
            if prefix+'/'+r.as_posix() in stock:continue
            if '__pycache__' in r.parts and item.suffix=='.pyc':continue
            if item.suffix.lower() in ('.py','.pyd','.dll','.exe','.pth','.pyc','.zip'):
                raise RuntimeError(f'运行目录包含未核验的程序文件，已保留：{item}')
    return missing

def install(ins,matlab_root=None,full=False):
    if os.name!='nt':raise RuntimeError('仅支持 Windows x64 R2016a。')
    base=Path(os.environ['LOCALAPPDATA']).absolute()
    return run(ins,base,matlab_root,full)

def run(ins,base,matlab_root=None,full=False):
    root=base/'FastScope/v0.1.1-r2016a'
    m=root/'releases/R2016a/matlab';p=ins.HERE/'payload';v=root/'viewer'
    sources=[(p/'viewer',v),(p/'matlab',m)]
    for a,b in sources:ins._safe_ancestry(b/'probe',base)
    ins._safe_ancestry(root/'logs/probe',base);ins._safe_ancestry(root/'toolchain/tdm64/probe',base)
    log=root/'logs'/('setup26_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6])
    log.mkdir(parents=True,exist_ok=False)
    progress_file=log/'progress.txt'
    def emit(message):
        text=str(message)
        print(text,flush=True)
        with progress_file.open('a',encoding='utf-8') as out:
            out.write(datetime.datetime.now().strftime('%H:%M:%S ') + text + '\n')
    report=[]
    rc=1
    emit('安装日志：'+str(log))
    try:
        emit('[1/6] 检查安装包、识别 MATLAB R2016a x64 …')
        stock=inventory(ins)
        rows=ins.select_auto(ins.discover() if not matlab_root else (),matlab_root)
        emit('自动选择：'+str(rows[0][1]))
        tdm=root/'toolchain/tdm64'
        srctdm=p/'toolchain/tdm64'
        emit('[2/6] 校验依赖文件（安全校验，不是重新下载）…')
        if full:
            emit('检查安装介质中的原版依赖')
            bad=verify_vendor(ins,p/'viewer/runtime',stock,'viewer/runtime',emit=emit)+verify_vendor(ins,srctdm,stock,'tdm64',emit=emit)
            if bad:raise ValueError('完整安装介质缺少文件：'+str(bad[:4]))
            if (v/'runtime').is_dir():
                emit('核对已经安装的查看器依赖')
                verify_vendor(ins,v/'runtime',stock,'viewer/runtime',True,emit=emit)
            if tdm.is_dir():
                emit('核对已经安装的编译器')
                verify_vendor(ins,tdm,stock,'tdm64',emit=emit)
            sources.append((srctdm,tdm))
        else:
            bad=verify_vendor(ins,v/'runtime',stock,'viewer/runtime',True,emit=emit)
            bad+=verify_vendor(ins,tdm,stock,'tdm64',emit=emit)
            if bad:
                msg='已安装依赖不完整，将优先从校验缓存补齐：'+str(bad[:3])
                emit(msg);report.append(msg);rc=78;return rc
        emit('[3/6] 核对源文件和已安装版本，保护已有配置、模型和录波…')
        for a,b in sources[:2]:
            for k,h in stock.items():
                if not k.startswith(a.name+'/') or k.startswith('viewer/runtime/'):continue
                f=a/k[len(a.name)+1:]
                if not ins._regular(f) or ins._sha(f)!=h:raise ValueError(f'软件包源文件损坏：{f}')
            for f in a.rglob('*'):
                if not f.is_file() or 'runtime' in f.relative_to(a).parts:continue
                k=a.name+'/'+f.relative_to(a).as_posix()
                if '__pycache__' not in f.parts and k not in stock:raise ValueError(f'软件包包含未知源文件：{f}')
        ins._H23_STOCK=stock
        with stage(emit,'执行更新前完整预检'):
            for a,b in sources:ins.deploy(a,b,current_log=log,preflight_only=True)
        emit('[4/6] 安装或更新已核验文件…')
        with stage(emit,'部署查看器'):
            ins.deploy(p/'viewer',v,current_log=log)
        with stage(emit,'查看器运行库自检'):
            ins.runtime_check(root)
        if full:
            with stage(emit,'部署便携编译器'):
                ins.deploy(srctdm,tdm,current_log=log)
        emit('[5/6] 检查 R2016a 兼容编译器…')
        with stage(emit,'编译器探测'):
            chain,diag=ins.bundled_compiler(root,root)
            if not chain and full:chain,diag=ins.bundled_compiler(p,root)
        emit(diag);report.append(diag)
        rel,exe=rows[0]
        emit('[6/6] 启动 MATLAB，验证/生成 MEX、注册库并执行仿真自检…')
        with stage(emit,'等待 R2016a 完成（首次可能需几分钟）'):
            result=ins.setup_release(rel,exe,root,p,log,toolchain=chain,unattended=True)
        report.append(result);emit(result)
        emit('安装完成。打开 Simulink 库浏览器 → FastScope。')
        rc=0;return rc
    except Exception as exc:
        report.append('ERROR: '+str(exc));emit('安装未完成：'+str(exc));raise
    finally:
        ins._H23_STOCK={}
        report.insert(0,'Result: '+('OK' if rc==0 else 'CACHE FALLBACK' if rc==78 else 'ERROR'))
        (log/'summary.txt').write_text('\n'.join(report)+'\n',encoding='utf-8-sig')
        emit('本次日志：'+str(log))

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--full',action='store_true');ap.add_argument('--matlab-root')
    args=ap.parse_args()
    spec=importlib.util.spec_from_file_location('fsinstaller',Path(__file__).with_name('installer.py'))
    ins=importlib.util.module_from_spec(spec);spec.loader.exec_module(ins)
    try:rc=install(ins,args.matlab_root,args.full)
    except Exception:traceback.print_exc();rc=1
    raise SystemExit(rc)
