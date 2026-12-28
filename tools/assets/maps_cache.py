import os,re
from pathlib import Path
cache=Path(os.environ['ProgramData'])/'Blizzard Entertainment/Battle.net/Cache'
import hashlib
from PIL import Image
from io import BytesIO
out=Path(__file__).resolve().parents[2]/'runtime/assets'
out.mkdir(parents=True,exist_ok=True)
best={}
for f in cache.rglob('*.s2mh'):
    b=f.read_bytes()
    m=re.search(rb'(\w+)\.StormMap',b)
    if not m:continue
    name=m[1].decode().lower()
    for z in re.finditer(b's2mv',b):
        i=z.start()+8
        k=b[i:i+32].hex()
        p=cache/k[:2]/k[2:4]/(k+'.s2mv')
        if not p.exists():continue
        data=p.read_bytes()
        if hashlib.sha256(data).hexdigest()!=k or not data.startswith(b'\0\0\2'):continue
        im=Image.open(BytesIO(data))
        if im.width>best.get(name,100):
            best[name]=im.width
            im.save(out/('map_'+name+'.png'))
            print(name,im.size)
