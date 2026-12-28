import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
from recover import *
g=json.load(open('runtime/reports/roots.json'))
def root(k):
 c,e=next(iter(g[str(k)].items()))
 return fetch(e[0],c,'rootus' if k==77692 else None)
d=root(81700)
old=root_entries(root(77692))
off,count=struct.unpack_from('<II',d,32)
cfg=config(bc,'bc')
en=encoding(fetch(cfg['encoding'][1],cfg['encoding'][0]))
rows=[(i,s,k.hex(),en[k][:16].hex()) for i,(f,k,s) in enumerate(struct.iter_unpack('<I16sI',d[off:off+count*24])) if f&0xffffff==2 and s>30000000 and k not in old]
print(len(rows))
for r in rows:print(*r)
from archives import locations,ThreadPoolExecutor
loc=locations(config(cc,'cc'))
def partial(r):
 i,s,c,e=r
 obj,start,size=loc[bytes.fromhex(e)]
 def part(a,b):
  name=cache/(e+'.'+str(a))
  for h in ['eu','us','kr']:
   if name.exists() and name.stat().st_size==b-a:
    return name.read_bytes()
   url=f'https://{h}.cdn.blizzard.com/tpr/Hero-Live-a/{obj[:2]}/{obj[2:4]}/{obj}'
   subprocess.run(['curl.exe','-fsS','--connect-timeout','10','--max-time','45','--range',f'{start+a}-{start+b-1}','--max-filesize',str(b-a),url,'-o',str(name)])
  return name.read_bytes()
 try:
  head=part(0,32768)
  n=u(head[4:8])
  check(md(head[:n])==e,'头校验失败')
  chunks=[]
  pos=n
  for j in range(12,n,24):
   length=u(head[j:j+4])
   chunks.append((pos,length,head[j+8:j+24]))
   pos+=length
  check(pos==size,'长度错误')
  chunks=chunks[-18:]
  offset=chunks[0][0]
  tail=part(offset,size)
  out=b''
  for pos,length,digest in chunks:
   b=tail[pos-offset:pos-offset+length]
   check(md(b)==digest.hex(),'块校验失败')
   out+=zlib.decompress(b[1:]) if b[0]==90 else b[1:]
  print(i,e,[v.decode('utf-16le') for v in re.findall(rb'(?:[0-9.]\x00){10,}',out)][-5:],flush=True)
 except Exception as ex:
  print(i,ex,flush=True)
with ThreadPoolExecutor(5) as pool:
 list(pool.map(partial,rows))
