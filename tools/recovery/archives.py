from concurrent.futures import ThreadPoolExecutor
from recover import *


def index(path,key):
    b=path.read_bytes()
    n,extra=divmod(len(b)-28,4120)
    check(not extra and md(b[-28:])==key,"索引尾部错误 "+key)
    check(md(b[n*4096:-28])[:16]==b[-28:-20].hex(),"目录校验失败")
    stride=20+b[-16]
    check(stride in (20,24),"未知索引宽度")
    for page in range(n):
        block=b[page*4096:(page+1)*4096]
        j=n*4112+page*8
        check(md(block)[:16]==b[j:j+8].hex(),"索引页错误")
        for i in range(0,4097-stride,stride):
            e=block[i:i+16]
            if e==bytes(16):
                break
            yield e,(key if stride==24 else e.hex(),u(block[i+20:i+stride]),u(block[i+16:i+20]))


def locations(cdn):
    result={}
    for k in cdn["archives"]:
        result.update(index(cache/"indices"/(k+".index"),k))
    result.update(index(cache/"fileindex",cdn["file-index"][0]))
    return result
def get_index(key,kind="data",loose=False):
    check(re.fullmatch("[0-9a-f]{32}",key),"非法键")
    path=(cache/"fileindex" if loose else cache/"indices"/(key+".index")) if kind=="data" else cache/(key+".index")
    path.parent.mkdir(exist_ok=True)
    if path.exists() and md(path.read_bytes()[-28:])==key:
        return path
    for region in hosts:
        url=f"https://{region}.cdn.blizzard.com/tpr/Hero-Live-a/{kind}/{key[:2]}/{key[2:4]}/{key}.index"
        r=subprocess.run(["curl.exe","-fsS","--connect-timeout","12","--max-time","120",url],capture_output=True)
        if not r.returncode and md(r.stdout[-28:])==key:
            path.write_bytes(r.stdout)
            return path
    raise IOError("无法取得索引 "+key)


def prepare(cdn):
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(get_index,cdn["archives"]))
    get_index(cdn["file-index"][0],loose=True)
    for key in cdn.get("patch-archives",[])+cdn.get("patch-file-index",[]):
        get_index(key,"patch")


if __name__=="__main__":
    prepare(config(cc,"cc"))
