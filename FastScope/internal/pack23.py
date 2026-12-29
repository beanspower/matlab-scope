"""Publish a verified full offline package. Never include extra files from a user's working directory."""
from pathlib import Path
import gzip,hashlib,json,sys,zipfile
def pack(internal,stage,dst):
    media=internal.parent
    index=json.loads((internal/'lite-members.json').read_text('utf-8'))
    stock=json.loads(gzip.decompress((stage/'stock23.json.gz').read_bytes()))
    verify=lambda file,h: file.is_file() and not file.is_symlink() and file_hash(file)==h
    writes=[]
    for rel,h in index.items():
        f=media/rel
        if not verify(f,h):raise ValueError('Source incomplete or modified: '+str(f))
        writes.append((f,'FastScope/'+rel))
    writes.append((internal/'lite-members.json','FastScope/internal/lite-members.json'))
    for k,h in stock.items():
        if k.startswith('viewer/runtime/'):rel=k
        elif k.startswith('tdm64/'):rel='toolchain/'+k
        else:continue
        f=stage/'payload'/rel
        if not verify(f,h):raise ValueError('Missing or altered vendor file: '+str(f))
        writes.append((f,'FastScope/internal/template/payload/'+rel))
    with zipfile.ZipFile(dst,'x',zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for f,r in writes:z.write(f,r)
    with zipfile.ZipFile(dst) as z:
        if len(z.namelist())!=len(set(z.namelist())) or z.testzip():raise ValueError('ZIP failed CRC/duplicate validation')
    print('Offline package verified:',len(writes),'files')
def file_hash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
if __name__=='__main__':pack(*map(Path,sys.argv[1:]))
