import pathlib,json,urllib.request,hashlib,time,os
r=pathlib.Path('work/studio-zh-supervision/repair');m=json.loads((r/'windows-manifest.json').read_text());d=r/'runtime'/m['version'];d.mkdir(parents=True,exist_ok=True);target=d/'agy.exe';part=d/'agy.exe.part';start=time.monotonic()
if target.is_file() and hashlib.sha512(target.read_bytes()).hexdigest()==m['sha512']:
 print('Verified existing isolated CLI',m['version']);raise SystemExit()
h=hashlib.sha512();n=0
with urllib.request.urlopen(m['url'],timeout=40) as src,part.open('wb') as out:
 while chunk:=src.read(1024*1024):out.write(chunk);h.update(chunk);n+=len(chunk)
if h.hexdigest()!=m['sha512']:raise RuntimeError('Official SHA512 mismatch; will not execute payload')
os.replace(part,target);(r/'download-verification.json').write_text(json.dumps({'version':m['version'],'url':m['url'],'sha512':h.hexdigest(),'matches_official_manifest':True,'bytes':n,'elapsed_seconds':round(time.monotonic()-start,2)},indent=2),encoding='utf-8');print('Official isolated CLI verified:',m['version'],n,'bytes')
