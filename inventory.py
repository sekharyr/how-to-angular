"""Local, incremental file inventory for Directory Playback."""
import codecs
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import stat
import tempfile


def describe(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        encoding = 'utf-8'
        binary = False
        chars = cr = lf = pairs = 0
        previous = ''
        decoder = None
        for block in iter(lambda: stream.read(262144), b''):
            sha.update(block)
            if encoding is None:
                continue
            if decoder is None:
                if block.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
                    encoding = 'utf-32'
                elif block.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
                    encoding = 'utf-16'
                elif block.startswith(codecs.BOM_UTF8):
                    encoding = 'utf-8-sig'
                decoder = codecs.getincrementaldecoder(encoding)()
            try:
                text = decoder.decode(block)
            except UnicodeError:
                encoding = None
                continue
            if '\0' in text or any(c in text for c in ('\x01','\x02','\x03','\x04','\x05','\x06','\x07')):
                binary = True
            chars += len(text)
            cr += text.count('\r')
            lf += text.count('\n')
            pairs += text.count('\r\n') + int(previous == '\r' and text.startswith('\n'))
            previous = text[-1:] or previous
        if encoding and decoder:
            try:
                decoder.decode(b'', final=True)
            except UnicodeError:
                encoding = None
        after = path.stat()
        if any(getattr(before,k)!=getattr(after,k) for k in ('st_size','st_ino','st_mtime_ns','st_dev')):
            raise ValueError(f'Changed while scanning: {path}')
    lines = cr + lf - pairs + int(previous not in ('','\r','\n'))
    return dict(playable=encoding is not None and not binary, bytes=before.st_size, sha256=sha.hexdigest(), encoding=encoding,
                characters=chars if encoding else None, lines=lines if encoding else None,
                endings=dict(CRLF=pairs,CR=cr-pairs,LF=lf-pairs) if encoding else None)


def create(root, progress=None):
    root = root.resolve()
    if not root.is_dir():
        raise ValueError('Choose an existing directory.')
    out = (Path(__file__).resolve().parent/'Inventories').resolve()
    if out.is_relative_to(root):
        raise ValueError('Move the viewer outside the folder being read.')
    dirs, paths, skipped = [], [], []
    def fail(error):
        raise error
    for base, subdirs, names in os.walk(root, onerror=fail):
        for name in subdirs[:] + names:
            path = Path(base)/name
            rel = path.relative_to(root).as_posix()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&1024:
                skipped.append(rel)
                if name in subdirs:
                    subdirs.remove(name)
            elif stat.S_ISDIR(info.st_mode):
                dirs.append(rel)
            elif stat.S_ISREG(info.st_mode):
                paths.append(rel)
            else:
                skipped.append(rel)
    paths.sort(key=lambda x:(x.casefold(),x))
    files = {}
    for i,name in enumerate(paths,1):
        if progress and (i==1 or i%100==0 or i==len(paths)):
            progress(i,len(paths))
        files[name]=describe(root/name)
    now = datetime.now().astimezone()
    result = dict(version=1,created=now.isoformat(),directory=root.name,
                  playable_files=sum(v["playable"] for v in files.values()),
                  total_files=len(files),directories=sorted(dirs),skipped=skipped,
                  counted_lines=sum(v['lines'] or 0 for v in files.values()),
                  unknown_encoding=sum(v['encoding'] is None for v in files.values()),files=files)
    out.mkdir(exist_ok=True)
    key=hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()[:12]
    target=out/f"{root.name}-{key}.json"
    with tempfile.NamedTemporaryFile(dir=out,delete=False,mode='w',encoding='utf8') as tmp:
        json.dump(result,tmp,indent=2)
    Path(tmp.name).replace(target)
    return target,paths,skipped
