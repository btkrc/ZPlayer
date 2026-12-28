"""只读取本地扫描结果。网络请求仅使用官方 CDN 对象键。"""
import argparse
import hashlib
import json
import re
import struct
import subprocess
import zlib
from pathlib import Path

home = Path(__file__).resolve().parents[2]
cache = home / "research"
hosts = ["us","eu","kr"]
bc = "a1eb46877f0c27e66f1dcd169866b34b"
cc = "c4c30858ae105b3787872d17410004e0"
u = lambda b: int.from_bytes(b, "big")
md = lambda b: hashlib.md5(b).hexdigest()


def check(valid, msg):
    if not valid:
        raise ValueError(msg)


def decode(b, e, c):
    check(b[:4] == b"BLTE", "缺少 BLTE")
    n = u(b[4:8])
    check(md(b[:n] if n else b) == e, "EKey 校验失败")
    def unpack(a):
        if a[:1] == b"N":
            return a[1:]
        check(a[:1] == b"Z", "不支持的 BLTE 压缩或加密类型")
        return zlib.decompress(a[1:])
    if n:
        check(n == 12 + 24*u(b[9:12]), "分块表长度错误")
        pos = n
        parts = []
        for i in range(12,n,24):
            size, raw, digest = struct.unpack_from(">II16s",b,i)
            a = b[pos:pos+size]
            check(md(a) == digest.hex(), "分块校验失败")
            parts.append(unpack(a))
            check(len(parts[-1]) == raw, "解码长度不符")
            pos += size
        check(pos == len(b), "对象长度不符")
        d = b"".join(parts)
    else:
        d = unpack(b[8:])
    check(md(d) == c, "CKey 校验失败")
    return d


def fetch(key, content=None, alias=None, span=None, size=None):
    check(re.fullmatch("[0-9a-f]{32}",key), "对象键错误")
    cache.mkdir(exist_ok=True)
    path = cache / (alias or key)
    part = path.with_suffix(".part")
    def verify(p):
        b = p.read_bytes()
        if size is not None:
            check(len(b)==size,"大小不符")
        if content:
            return decode(b,key,content)
        check(md(b)==key,"配置哈希不符")
        return b
    if path.exists():
        return verify(path)
    obj = span[0] if span else key
    check(re.fullmatch("[0-9a-f]{32}",obj), "归档键错误")
    kind = "data" if content else "config"
    errors = []
    for host in hosts:
        url = f"https://{host}.cdn.blizzard.com/tpr/Hero-Live-a/{kind}/{obj[:2]}/{obj[2:4]}/{obj}"
        opts = ["-C","-"]
        if span:
            _, off, length = span
            opts = ["--range",f"{off}-{off+length-1}","--max-filesize",str(length)]
        result = subprocess.run(["curl.exe","-fsS","--connect-timeout","12","--max-time","240",
                                 "-w","%{http_code}",*opts,url,"-o",str(part)],capture_output=True)
        status = result.stdout.decode()
        if result.returncode or status not in (("206",) if span else ("200","206")):
            errors.append([url,status,result.returncode])
            if result.returncode in (33,36) or status=="416":
                part.unlink(missing_ok=True)
            continue
        try:
            d = verify(part)
            part.replace(path)
            return d
        except (ValueError,zlib.error) as exc:
            errors.append([url,str(exc)])
            part.unlink(missing_ok=True)
    raise IOError(str(errors))


def config(key,alias):
    return {k:v.split() for line in fetch(key,alias=alias).decode().splitlines()
            if " = " in line for k,v in [line.split(" = ",1)]}


def encoding(b):
    check(b[:5]==b"EN\x01\x10\x10","未知 EN 格式")
    pages = u(b[9:13])
    step = u(b[5:7])*1024
    start = 22+u(b[18:22])+32*pages
    result = {}
    for page in range(start,start+pages*step,step):
        i = page
        while i+38<=page+step and b[i]:
            count = b[i]
            result[b[i+6:i+22]] = b[i+22:i+22+16*count]
            i += 22+16*count
    return result


def install(b):
    check(b[:4]==b"IN\x01\x10","未知 IN 格式")
    i, count = 10,u(b[6:10])
    for _ in range(u(b[4:6])):
        i = b.index(0,i)+3+(count+7)//8
    out = {}
    for _ in range(count):
        j = b.index(0,i)
        out[b[i:j].decode()] = b[j+1:j+17].hex()
        i = j+21
    return out


def root_entries(d):
    check(d[:4]==b"MNDX","未知 Root 格式")
    off,count,_,stride = struct.unpack_from("<4I",d,32)
    check(stride==24 and off+count*stride<=len(d),"MNDX 表错误")
    return {key:size for _,key,size in struct.iter_unpack("<I16sI",d[off:off+count*stride])}


def write(name, obj):
    (home/"runtime/reports"/name).write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding="utf8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("build",type=int,nargs="?",default=77692)
    p.add_argument("--config",default=bc)
    p.add_argument("--cdn",default=cc)
    p.add_argument("--take",type=int,default=0,help="下载指定数量的缺失对象，负数表示全部")
    p.add_argument("--key",action="append",default=[],help="仅取指定 CKey，可重复")
    args = p.parse_args()
    g = json.loads((home/"runtime/reports/scan.json").read_text(encoding="utf8"))["builds"]
    build = str(args.build)
    cfg = config(args.config,"bc" if args.config==bc else None)
    cdn = config(args.cdn,"cc" if args.cdn==cc else None)
    def manifest(name):
        c,e = cfg[name][:2]
        return fetch(e,c,size=int(cfg[name+"-size"][1]))
    en = encoding(manifest("encoding"))
    ins = install(manifest("install"))
    dl = manifest("download")
    check(dl[:5]==b"DL\x01\x10\0","仅支持 DL v1 无校验字段")
    dl_keys = {dl[i:i+16] for i in range(11,11+22*u(dl[5:9]),22)}
    def keys(c):
        b = en.get(c,b"")
        return [b[i:i+16] for i in range(0,len(b),16)]
    roots = {k:{v["root"]:[e.hex() for e in keys(bytes.fromhex(v["root"]))]
                for v in x["variants"] if v["root"]} for k,x in g.items()}
    write("runtime/reports/roots.json",roots)
    write("install-"+cfg["build-name"][0]+".json",ins)
    root, = roots[build]
    e = roots[build][root][0]
    d = fetch(e,root,"rootus" if e=="3754b19843ce5a2862f0a8dddfc30e5f" else None)
    entries = root_entries(d)
    shared = set(entries) & set(en)
    from archives import locations
    loc = locations(cdn)
    mapped = {k:next((e for e in keys(k) if e in loc),en[k][:16]) for k in shared}
    report = dict(build=build,source=cfg["build-name"][0],root=root,ekey=e,bytes=len(d),
                  install=len(ins),download=len(dl_keys),encoding=len(en),unique=len(entries),
                  mapped=len(mapped),inDownload=sum(e in dl_keys for e in mapped.values()),
                  alsoInstalled=[n for n,c in ins.items() if bytes.fromhex(c) in entries],
                  missingEncoding=[k.hex() for k in entries if k not in en])
    report["missingIndex"]={k.hex():e.hex() for k,e in mapped.items() if e not in loc}
    report["encodedBytes"]=sum(loc[e][2] for e in mapped.values() if e in loc)
    report["loose"]=sum(loc[e][0]==e.hex() for e in mapped.values() if e in loc)
    report["archives"]=len(cdn["archives"])
    print({k:v if not isinstance(v,(list,dict)) else len(v) for k,v in report.items()})
    write("report-"+build+".json",report)
    errors={}
    verified=0
    wanted=[bytes.fromhex(k) for k in args.key]
    if args.take or wanted:
        for k in wanted or sorted(mapped,key=lambda k:(entries[k],k)):
            e=mapped.get(k,en.get(k,b"")[:16])
            if not e or e not in loc:
                errors[k.hex()]="无编码或索引"
                continue
            obj,off,length=loc[e]
            cached=(cache/e.hex()).exists()
            if cached and not wanted:
                continue
            try:
                fetch(e.hex(),k.hex(),span=None if obj==e.hex() else loc[e],size=length)
                verified+=1
            except (OSError,ValueError,zlib.error) as exc:
                errors[k.hex()]=[e.hex(),obj,off,length,str(exc)]
            if not wanted and args.take>0 and verified+len(errors)>=args.take:
                break
        write("transfer-"+build+".json",dict(verified=verified,errors=errors))
        print("校验通过",verified,"失败",len(errors))


if __name__=="__main__":
    main()
