import urllib.request,json,hashlib,base64,io,tarfile,pathlib
version='0.16.22'
meta=json.load(urllib.request.urlopen('https://registry.npmjs.org/katex/'+version,timeout=30))
data=urllib.request.urlopen('https://registry.npmjs.org/katex/-/katex-'+version+'.tgz',timeout=40).read()
if 'sha512-'+base64.b64encode(hashlib.sha512(data).digest()).decode()!=meta['dist']['integrity']:raise ValueError('Checksum mismatch')
root=pathlib.Path(__file__).resolve().parent/'math'
with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
    for entry in archive:
        src=pathlib.PurePosixPath(entry.name)
        if not entry.isfile() or '..' in src.parts:continue
        if str(src)=='package/LICENSE':dest=root/'LICENSE'
        elif str(src) in ('package/dist/katex.min.js','package/dist/katex.min.css'):dest=root/src.name
        elif str(src.parent)=='package/dist/fonts' and src.suffix in ('.woff','.woff2','.ttf'):dest=root/'fonts'/src.name
        else:continue
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes(archive.extractfile(entry).read())
if not (root/'katex.min.js').exists():raise ValueError('Install failed')
print('KaTeX installed. Reload Duo.')
