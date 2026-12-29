"""Rebuild source inventory & Lite release from the clean published tree.
Run after reviewing approved new source hashes in installer.py. Refuses vendor files.
Usage: python dev/build_source_archive.py <destination.zip>
"""
from pathlib import Path
import hashlib,json,sys,zipfile
def create(media,out):
    index={}
    for f in sorted(media.rglob('*')):
        rel=f.relative_to(media)
        if f.is_symlink():raise ValueError(f'Linked source: {f}')
        if '__pycache__' in rel.parts or not f.is_file() or rel.parts[0]=='output' or rel.as_posix()=='internal/lite-members.json':continue
        if any(i.startswith('fs_') and i[3:].isalnum() and len(i)==15 for i in rel.parts):raise ValueError('Build residue present')
        if 'runtime' in rel.parts or 'tdm64' in rel.parts:raise ValueError('Use a clean Lite tree only')
        if rel.parts[0] not in ('internal','tools','使用说明.txt','FastScope_Setup.bat'):raise ValueError('Unknown top-level source')
        index[rel.as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
    mf=media/'internal/lite-members.json'
    mf.write_bytes(json.dumps(index,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
    with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for r in sorted([*index,'internal/lite-members.json']):z.write(media/r,'FastScope/'+r)
    with zipfile.ZipFile(out) as z:
        if z.testzip():raise ValueError('Corrupt source archive')
    print('Lite CRC OK',out.stat().st_size,len(index)+1,hashlib.sha256(out.read_bytes()).hexdigest())
if __name__=='__main__':create(Path(__file__).resolve().parents[2],Path(sys.argv[1]))
