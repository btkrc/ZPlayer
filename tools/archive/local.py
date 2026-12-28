import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
"""仅监听本机。默认不联网，可选按官方索引补取数据。"""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from recover import *

mirror=None
class Local(BaseHTTPRequestHandler):
    def do_GET(self):
        m=re.fullmatch(r"/tpr/Hero-Live-a/(data|config|patch)/([0-9a-f]{2})/([0-9a-f]{2})/([0-9a-f]{32})(\.index)?",self.path)
        if not m:
            self.send_error(404)
            return
        kind,a,b,k,suffix=m.groups()
        r=self.headers.get("Range","")
        with (home/"runtime/reports/requests.log").open("a") as f:
            f.write(f"{kind} {k}{suffix or ''} {r}\n")
        path=cache/k
        if suffix:
            path=home/'client/HeroesData/indices'/(k+suffix)
        elif kind=='config':
            path=home/'client/HeroesData/config'/a/b/k
        if k=='3ccfe04945599417f3de95cb0750c8fb':
            path=cache/(k+'.probe')
        if k=='3754b19843ce5a2862f0a8dddfc30e5f':
            path=cache/'rootus'
        if not path.is_file() and mirror and not suffix:
            got=mirror.read(kind,k,r)
            if got:
                d,start,total=got
                self.send_response(206 if r else 200)
                if r:
                    self.send_header('Content-Range',f'bytes {start}-{start+len(d)-1}/{total}')
                self.send_header('Content-Length',str(len(d)))
                self.end_headers()
                self.wfile.write(d)
                return
        if not path.is_file():
            self.send_error(404)
            return
        d=path.read_bytes()
        if r:
            match=re.fullmatch(r"bytes=(\d+)-(\d*)",r)
            if not match:
                self.send_error(416)
                return
            start,end=match.groups()
            start,end=int(start),min(int(end) if end else len(d)-1,len(d)-1)
            if start>end:
                self.send_error(416)
                return
            self.send_response(206)
            self.send_header("Content-Range",f"bytes {start}-{end}/{len(d)}")
            d=d[start:end+1]
        else:
            self.send_response(200)
        self.send_header("Content-Length",str(len(d)))
        self.end_headers()
        self.wfile.write(d)
    def log_message(self,*args):
        pass

if __name__=='__main__':
    import time,sys
    if '--online' in sys.argv:
        from mirror import Mirror
        mirror=Mirror()
    with ThreadingHTTPServer(('127.0.0.1',80),Local) as server:
        server.timeout=1
        until=time.monotonic()+600
        while time.monotonic()<until:
            server.handle_request()
