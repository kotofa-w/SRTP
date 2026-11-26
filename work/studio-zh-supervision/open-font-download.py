from pathlib import Path
import urllib.request,hashlib,json,concurrent.futures
root=Path('work/studio-zh-supervision/open-font');root.mkdir(exist_ok=True)
urls={'NotoSansSC-VF.ttf':'https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/Variable/TTF/Subset/NotoSansSC-VF.ttf','LICENSE.txt':'https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/LICENSE'}
def get(it):
 name,url=it;p=root/name
 data=urllib.request.urlopen(url,timeout=40).read();p.write_bytes(data)
 return name,{'url':url,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
d=dict(concurrent.futures.ThreadPoolExecutor(max_workers=2).map(get,urls.items()));(root/'source.json').write_text(json.dumps(d,indent=2),encoding='utf-8');print(json.dumps(d))
