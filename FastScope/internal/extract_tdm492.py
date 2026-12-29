"""Extract the twelve original .tar.lzma/.tar.xz components of the *one*
pinned TDM64 installer. Byte offsets below refer to stored (uncompressed NSIS
container) entries in this specific release; this is not a general NSIS parser.
Only the original TDM-GCC tools for Windows are copied; the installer never runs.
"""
import hashlib
import io
import lzma
from pathlib import Path, PurePosixPath
import shutil
import struct
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET

SHA = "1726812a66c7198596be65c0c263f9e40cebd33635c98ba3e553f427bfb29bba"
# Offsets of the uint32 byte lengths preceding each payload in the pinned NSIS.
ARCHIVES = (523003,3480130,11492529,11589383,11777251,11788758,
            11945286,12638216,12706355,18817134,33610580,40495434)
MANIFEST = 40676520

def extract(source, parent):
    blob = source.read_bytes()
    if len(blob) != 41144468 or hashlib.sha256(blob).hexdigest() != SHA:
        raise ValueError("TDM upstream installer SHA256/size mismatch (refusing to extract)")
    def entry(offset):
        n = struct.unpack_from("<I",blob,offset)[0]
        return memoryview(blob)[offset+4:offset+4+n]
    manifest = bytes(entry(MANIFEST))
    names = {int(a.attrib["arcsize"]):a.attrib["path"] for a in ET.fromstring(manifest).iter("Archive")}
    if len(names)!=12 or set(names)!={len(entry(off)) for off in ARCHIVES}:
        raise ValueError("Unexpected TDM archive manifest")
    parent.mkdir(parents=True,exist_ok=True)
    template_manifest = parent/"inner-manifest-tdm64.txt"
    if template_manifest.exists() and template_manifest.read_bytes().splitlines()!=manifest.splitlines():
        raise ValueError("TDM manifest in template differs from upstream")
    if not (parent/"TDM_PROVENANCE.md").is_file():
        raise ValueError("Staged template missing toolchain/TDM_PROVENANCE.md")
    dest = parent/"tdm64"
    if dest.exists():
        raise ValueError("Refusing to replace an existing toolchain: "+str(dest))
    with tempfile.TemporaryDirectory(dir=parent,prefix="_tdm_") as temp:
        out=Path(temp)/"tdm64"
        out.mkdir()
        # Use the same archive merge order as the reference vendor-archive staging.
        for off in sorted(ARCHIVES,key=lambda i:names[len(entry(i))]):
            data=entry(off)
            with lzma.LZMAFile(io.BytesIO(data)) as stream, tarfile.open(fileobj=stream,mode="r|") as tf:
                for item in tf:
                    leaf=PurePosixPath(item.name)
                    if leaf.is_absolute() or ".." in leaf.parts or any(c in item.name for c in "\\:"):
                        raise ValueError("Unsafe archive path: "+item.name)
                    path=out.joinpath(*leaf.parts)
                    if item.isdir(): path.mkdir(parents=True,exist_ok=True)
                    elif item.isfile():
                        path.parent.mkdir(parents=True,exist_ok=True)
                        with tf.extractfile(item) as r, path.open("wb") as w:
                            shutil.copyfileobj(r,w)
                    else: raise ValueError("Unsupported member: "+item.name)
        required=["bin/gcc.exe","bin/g++.exe","bin/ld.exe","bin/mingw32-make.exe",
                  "libexec/gcc/x86_64-w64-mingw32/4.9.2/cc1.exe","COPYING.winpthreads.txt",
                  "x86_64-w64-mingw32/include/windows.h","x86_64-w64-mingw32/lib/crt2.o"]
        files=sorted((p.relative_to(out).as_posix(),p) for p in out.rglob("*") if p.is_file())
        if len(files)!=5736 or len({n.casefold() for n,p in files})!=5736 or any(not (out/name).is_file() for name in required):
            raise ValueError("Incomplete TDM toolchain")
        # Pin paths (including case) and all file bytes, independent of mtime and ACLs.
        tree=hashlib.sha256()
        deploy=hashlib.sha256()
        caches=[]
        for name,p in files:
            with p.open("rb") as f:
                record=name.encode("utf8")+b"\x00"+hashlib.file_digest(f,"sha256").digest()
            tree.update(record)
            if name.endswith(".pyc") and name.startswith("bin/lib/"):
                caches.append(p)
            else:
                deploy.update(record)
        if tree.hexdigest()!="9a08526e7ec9d3e6252b82cc150019b3f0fdcc81762515b7f86993635e8e9595":
            raise ValueError("Extracted TDM tree differs from original verified release")
        # Match the already shipped R2016a payload. Exclude only these 30
        # verified legacy GDB Python bytecode caches; matching .py sources stay.
        if len(caches)!=30 or deploy.hexdigest()!="6a0d0422ae253c12c4f5ffbb2508e0887d79c71e001b1dc90754260c675cecf4":
            raise ValueError("TDM final install image differs from reference package")
        for p in caches:
            p.unlink()
        if not template_manifest.exists():
            template_manifest.write_bytes(manifest)
        out.rename(dest)
    print("Verified original TDM-GCC 4.9.2: 12 components, 5736 originals; 5706 install files.")

if __name__=="__main__":
    extract(Path(sys.argv[1]),Path(sys.argv[2]))
