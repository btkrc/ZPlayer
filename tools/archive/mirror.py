import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
from recover import *
from archives import locations
import threading

# 只接受已验证 CDN 索引中出现的归档和对象，外发请求只使用官方对象键和范围。
class Mirror:
    def __init__(self):
        cfg=config(bc,'bc')
        cdn=config(cc,'cc')
        self.valid=set(cdn['archives'])
        self.loose={obj for obj,off,size in locations(cdn).values() if obj not in self.valid}
        self.patch=cfg['patch'][0]
        self.locks=[threading.Lock() for _ in range(32)]
        self.tmp=cache/'ranges'
        self.tmp.mkdir(exist_ok=True)
    def read(self,kind,k,r):
        if kind=='patch' and k==self.patch:
            target=cache/k
            if not target.exists():
                for h in hosts:
                    b=subprocess.run(['curl.exe','-fsS','--max-time','20',f'https://{h}.cdn.blizzard.com/tpr/Hero-Live-a/patch/{k[:2]}/{k[2:4]}/{k}'],capture_output=True).stdout
                    if md(b)==k:
                        target.write_bytes(b)
                        return b,0,len(b)
            return
        if kind!='data' or k not in self.valid|self.loose:
            return
        match=re.fullmatch(r'bytes=(\d+)-(\d+)',r)
        if not match:
            return
        a,b=map(int,match.groups())
        if not 0<b-a+1<=16777216:
            return
        name=self.tmp/f'{k}-{a}-{b}'
        with self.locks[hash(name)%32]:
            if not name.exists():
                for h in hosts:
                    url=f'https://{h}.cdn.blizzard.com/tpr/Hero-Live-a/data/{k[:2]}/{k[2:4]}/{k}'
                    result=subprocess.run(['curl.exe','-fsS','--connect-timeout','6','--max-time','35','--range',f'{a}-{b}','--max-filesize',str(b-a+1),'-D','-',url],capture_output=True)
                    if result.returncode:
                        continue
                    m=re.search(rb'(?i)content-range: bytes (\d+)-(\d+)/(\d+)',result.stdout)
                    if not m:
                        continue
                    start,end,total=map(int,m.groups())
                    if start!=a or end>b:
                        continue
                    body=result.stdout[m.end():].split(b'\r\n\r\n',1)[-1]
                    if len(body)==end-start+1:
                        name.write_bytes(struct.pack('>Q',total)+body)
                        break
            if name.exists():
                buf=name.read_bytes()
                return buf[8:],a,u(buf[:8])
