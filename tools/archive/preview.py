import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'recovery'))
"""仅从已下载的本地资源响应原版客户端，并记录未命中的官方数据区间。"""
import argparse
import bisect
import collections
import hashlib
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import download as dl
from minimal import home,cache,local_config,cc,locations,log,check,md

client=home/'client'


class Library:
    def __init__(self):
        loc=locations(local_config('cc',cc))
        self.sizes=collections.defaultdict(int)
        for k,o,l in loc.values():
            self.sizes[k]=max(self.sizes[k],o+l)
        self.by_archive=collections.defaultdict(list)
        db=dl.connect()
        for c,e,name,pos,size in db.execute('SELECT * FROM objects'):
            if e not in loc:
                continue
            k,o,l=loc[e]
            if l==size:
                self.by_archive[k].append((o,o+l,name,pos,c,e))
        db.close()
        for items in self.by_archive.values():
            items.sort()
        self.misses=set()
        self.lock=threading.Lock()

    def read(self,key,start,end):
        items=self.by_archive.get(key,[])
        i=max(0,bisect.bisect_right(items,(start,1<<63))-1)
        data=[]
        while start<end and i<len(items):
            a,b,name,offset,c,e=items[i]
            if not a<=start<b:
                break
            p=(home/name).resolve()
            check(p.is_relative_to(home),'资源位置错误')
            with p.open('rb') as f:
                f.seek(offset)
                buf=f.read(b-a)
            dl.verify_one(buf,(key,a,b-a,c,e),a)
            data.append(buf[start-a:min(end,b)-a])
            start=b
            i+=1
        return b''.join(data) if start>=end else None

    def missing(self,key,r):
        line=f'data {key} {r}'
        with self.lock:
            if line not in self.misses:
                self.misses.add(line)
                with log.open('a',encoding='ascii') as f:
                    f.write(line+'\n')
                print('缺少资源',key,r,flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'

    def do_GET(self):
        m=re.fullmatch(r'/tpr/Hero-Live-a/(data|patch|config)/([a-f0-9]{2})/([a-f0-9]{2})/([a-f0-9]{32})(\.index)?',self.path)
        if not m:
            return self.send_error(404)
        kind,a,b,key,suffix=m.groups()
        if key[:4]!=a+b:
            return self.send_error(404)
        r=self.headers.get('Range','')
        store=self.server.store
        p=None
        if suffix:
            p=client/'HeroesData/indices'/(key+suffix)
        elif kind=='config':
            p=client/'HeroesData/config'/a/b/key
        elif kind=='patch' and key=='9e195c6374cb05c91b2cf157cc8468c1':
            p=cache/key
        elif kind!='data':
            return self.send_error(404)
        size=(p.stat().st_size if p and p.is_file() else 0) if p else store.sizes.get(key,0)
        if not size:
            if not p:
                store.missing(key,r)
            return self.send_error(404)
        start,end=0,size
        if r:
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',r)
            if not match:
                return self.send_error(416)
            start=int(match[1])
            if match[2]:
                end=min(size,int(match[2])+1)
        if start>=end:
            return self.send_error(416)
        try:
            if p:
                data=p.read_bytes()
                check(md(data[-28:] if suffix else data[:147] if kind=='patch' else data)==key,'本地清单错误')
                buf=data[start:end]
            else:
                buf=store.read(key,start,end)
        except (ValueError,OSError,dl.zlib.error) as exc:
            print('读取失败',exc)
            buf=None
        if buf is None:
            if not p:
                store.missing(key,r)
            return self.send_error(404)
        self.send_response(206 if r else 200)
        if r:
            self.send_header('Content-Range',f'bytes {start}-{end-1}/{size}')
        self.send_header('Content-Length',str(len(buf)))
        self.end_headers()
        self.wfile.write(buf)

    def log_message(self,*args):
        pass


def play(sample):
    switch=client/'Support64/HeroesSwitcher_x64.exe'
    exe=client/'Versions/Base77692/HeroesOfTheStorm_x64.exe'
    for path,digest in [(switch,'607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673'),
                        (exe,'e2e2ab4f935ade70961fc32e2424d630c7a9638661827688f80e50ca57390d87')]:
        check(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'可执行文件与已验证的暴雪签名样本不一致')
    check((client/'.build.info').read_text().splitlines()[1].split('|')[7]=='127.0.0.1','宿主未指向本机')
    replay=home/'samples'/f'{sample}.StormReplay'
    check(replay.is_file(),'录像副本不存在')
    print('正在准备本机资源服务，不会转发游戏请求。')
    with ThreadingHTTPServer(('127.0.0.1',80),Handler) as server:
        server.store=Library()
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            print('正在启动原版录像。请在游戏退出后查看缺失请求记录。',flush=True)
            result=subprocess.run([str(switch),str(replay)],cwd=switch.parent)
            print('切换器退出码',result.returncode,'未命中区间',len(server.store.misses))
        finally:
            server.shutdown()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('sample',nargs='?',choices=['0','1'])
    sample=parser.parse_args().sample
    if sample is None:
        sample=input('选择录像副本，0 天空殿，1 诅咒谷，直接回车退出：').strip()
    if sample in ('0','1'):
        play(sample)
