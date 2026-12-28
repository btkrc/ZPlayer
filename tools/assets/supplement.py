"""从已有的第二套本地数据补齐后续版本英雄头像，不启动其客户端。"""
from catalog import *
from recover import encoding
import subprocess
from PIL import Image
from io import BytesIO
folder=Path(sys.argv[1])
bc=(folder/'.build.info').read_text().splitlines()[1].split('|')[2]
cfg=dict(x.split(' = ',1) for x in (folder/'HeroesData/config'/bc[:2]/bc[2:4]/bc).read_text().splitlines() if ' = ' in x)
data=folder/'HeroesData/data'
idx={}
for i in sorted(data.glob('*.idx')):
    b=i.read_bytes()
    for j in range(40,40+int.from_bytes(b[32:36],'little'),18):
        s,offset=divmod(int.from_bytes(b[j+9:j+14],'big'),1<<30)
        idx[b[j:j+9]]=(data/f'data.{s:03}',offset,int.from_bytes(b[j+14:j+18],'little'))
def read(c,e):
    f,pos,n=idx[bytes.fromhex(e)[:9]]
    with f.open('rb') as h:
        h.seek(pos)
        blob=h.read(n);return decode(blob if blob.startswith(b'BLTE') else blob[30:],e,c)
en=encoding(read(*cfg['encoding'].split()))
def load(c):return read(c.hex(),en[c][:16].hex())
d=load(bytes.fromhex(cfg['root']))
(work/'local.bin').write_bytes(d)
subprocess.run([work/'mar.exe',work/'local.bin',work/'local.tsv'],check=True)
names={int(i):n for t,i,n in (s.split('\t',2) for s in (work/'local.tsv').read_text('utf8').splitlines()) if t=='1' and ('draft_portrait_mei' in n or 'draft_portrait_hogger' in n or 'alterac' in n and 'ui_' in n)}
pos,n,count,stride=struct.unpack_from('<4I',d,32)
j=0
for flags,k,size in struct.iter_unpack('<I16sI',d[pos:pos+n*24]):
    if j in names and names[j].endswith('.dds'):
        print(names[j])
        try:Image.open(BytesIO(load(k))).save(work/'assets'/(Path(names[j]).stem+'.png'))
        except (ValueError,KeyError) as ex:print(ex,k.hex(),en[k].hex());print('本机无此对象')
    if flags&0x80000000:j+=1




