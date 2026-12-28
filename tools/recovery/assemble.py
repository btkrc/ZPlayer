"""用共享库为已完成下载的版本组装独立目录。不对既有目录做覆盖操作。"""
from pathlib import Path
from uuid import uuid4
import sys,shutil,sqlite3,subprocess,json,hashlib,time,itertools
from storage import home,cache,put,pack,check,md
from recover import root_entries,decode
from download import verify_one,lib

from concurrent.futures import ThreadPoolExecutor
from collections import deque
sys.path.insert(0,str(home/'src'))
from zplayer.client_job import validate,run

def read_group(group,base=None):
    home_dir=base or home
    file=(home_dir/group[0][2]).resolve()
    check(file.is_relative_to(home_dir),'对象路径越界')
    output=[]
    with file.open('rb',buffering=1024*1024) as f:
        for c,k,_,pos,size in group:
            if f.tell()!=pos:f.seek(pos)
            buf=f.read(size)
            try:verify_one(buf,('',0,size,c,k),0)
            except Exception as exc:raise ValueError('校验失败 '+c.hex()+' '+str(exc)) from exc
            output.append((c,k,buf))
    return output

def verified(rows,*,base=None):
    # 限制在途资源包数量，按固定顺序将已验证的同一份字节写入 CASC。
    groups=(list(group) for _,group in itertools.groupby(rows,key=lambda r:r[2]))
    with ThreadPoolExecutor(max_workers=5) as pool:
        queue=deque()
        for group in groups:
            queue.append(pool.submit(read_group,group,base))
            if len(queue)>=6:yield from queue.popleft().result()
        while queue:yield from queue.popleft().result()

def assemble(build,job):
    validate(build)
    job.update('核对本机清单',1)
    check(build.isdigit() and build!='77692','禁止覆盖已验收版本')
    src=home/'offline77692'
    dest=home/'runtime/clients'/build
    check(not dest.exists(),'已有客户端，拒绝覆盖')
    report=json.loads((lib/f'{build}-integrity.json').read_text())
    sys.path.insert(0,str(home/'src'))
    from zplayer.integrity import status,stage
    records,flags=status(home)
    record=records.get(build)
    key=json.loads((home/'runtime/reports/engines.json').read_text())[build]['ckey']
    check(record==report and stage(record,flags.get(build,[]),report['root'],key)=='待组装','本版校验记录不完整或资源已变化，请先复核')
    check(shutil.disk_usage(home).free>report['encodedBytes']+3_000_000_000,'独立归档磁盘空间不足')
    path=dest.with_name(build+'.work-'+str(time.time_ns()))
    root=report['root']
    e=json.loads((home/'runtime/reports/roots.json').read_text())[build][root][0]
    keys=set(root_entries(decode((cache/e).read_bytes(),e,root)))
    keys.add(bytes.fromhex(root))
    engine=bytes.fromhex(json.loads((home/'runtime/reports/engines.json').read_text())[build]['ckey'])
    keys.add(engine)
    db=sqlite3.connect((lib/'objects.sqlite').as_uri()+'?mode=ro',uri=True)
    rows=[r for r in db.execute('select ckey,ekey,pack,pos,size from objects') if r[0] in keys]
    check(len(rows)==len(keys),'共享对象不完整')
    rows.sort(key=lambda r:(r[2],r[3]))
    db.close()
    check(len(rows)==report['planned'],'版本所需对象与报告不符')
    job.update('生成中文客户端配置',3)
    for name in ['Support64','HeroesData/config','HeroesData/indices']:
        shutil.copytree(src/name,path/name)
    info=(src/'.build.info').read_text()
    key=info.splitlines()[1].split('|')[2]
    cfg=(src/'HeroesData/config'/key[:2]/key[2:4]/key).read_bytes()
    version=json.loads((home/'runtime/reports/scan.json').read_text('utf8'))['builds'][build]['version']
    cfg=cfg.replace(b'B77692',b'B'+build.encode()).replace(b'894aadafa4b36e176cd13fe490eb5b1e',root.encode()).replace(b'Heroes.49',('Heroes.'+version.split('.')[1]).encode())
    new=md(cfg)
    put(path/'HeroesData/config'/new[:2]/new[2:4]/new,cfg)
    put(path/'.build.info',info.replace(key,new).replace('2.49.1.77692',version).encode())
    seed={line.split()[-1]:cache/line.split()[-1] for line in cfg.decode().splitlines() if line.startswith(('encoding =','install ='))}
    exe=path/f'Versions/Base{build}/HeroesOfTheStorm_x64.exe'
    for line in cfg.decode().splitlines():
        if line.startswith(('encoding =','install =')):
            c,k=line.split()[-2:]
            buf=seed[k].read_bytes()
            verify_one(buf,('',0,len(buf),bytes.fromhex(c),bytes.fromhex(k)),0)
            seed[k]=buf
    def objects():
        total=0
        last=time.monotonic()
        for done,(c,k,buf) in enumerate(verified(rows),1):
            if c==engine:put(exe,decode(buf,k.hex(),c.hex()))
            if k.hex() not in seed:yield k.hex(),buf
            total+=len(buf)
            if time.monotonic()-last>=2:
                job.update(f'校验并写入 {done:,} / {len(rows):,}',round(4+90*total/report['encodedBytes'],1))
                last=time.monotonic()
        check(total==report['encodedBytes'],'包长度合计不符')
        job.update('生成本地索引',95)
    data=path/'HeroesData/data'
    pack(data,seed,objects())
    for f in data.glob('*.idx'):
        with f.open('ab') as h:h.write(bytes(max(0,2097152-f.stat().st_size)))
    files=list(data.glob('data.???'))
    put(path/'storage-check.json',json.dumps(dict(archives=len(files),records=len(keys)+len(seed),size=sum(f.stat().st_size for f in files))).encode())
    publish(path,build,job)

def publish(path,build,job):
    validate(build)
    dest=home/'runtime/clients'/build
    check(path.resolve()==path and path.parent==dest.parent and path.name.startswith(build+'.work-') and not dest.exists(),'组装路径不符')
    report=json.loads((lib/f'{build}-integrity.json').read_text())
    root=report['root']
    version=json.loads((home/'runtime/reports/scan.json').read_text('utf8'))['builds'][build]['version']
    exe=path/f'Versions/Base{build}/HeroesOfTheStorm_x64.exe'
    check(md(exe.read_bytes())==report['engine'],'引擎内容键不匹配')
    data=path/'HeroesData/data'
    files=list(data.glob('data.???'))
    counts=json.loads((path/'storage-check.json').read_text())
    check(len(files)==counts['archives'] and sum(f.stat().st_size for f in files)==counts['size']
          and counts['records']==report['planned']+2 and len(list(data.glob('*.idx')))==16,'组装结果不完整')
    job.update('检查引擎版本和暴雪签名',98)
    command=r"""$ErrorActionPreference='Stop'
$env:PSModulePath="$PSHOME\Modules"
Import-Module Microsoft.PowerShell.Security
$f=Get-Item -LiteralPath $env:ZPLAYER_ENGINE
$s=Get-AuthenticodeSignature -LiteralPath $f.FullName
if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Blizzard Entertainment'){exit 2}
if($f.VersionInfo.FileVersion -ne $env:ZPLAYER_VERSION){exit 3}"""
    import os
    ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    signed=subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',command],
        env=dict(os.environ,ZPLAYER_ENGINE=str(exe),ZPLAYER_VERSION=version),creationflags=subprocess.CREATE_NO_WINDOW)
    check(not signed.returncode,{2:'暴雪签名无效',3:'引擎文件版本不符'}.get(signed.returncode,'系统签名检查未完成'))
    put(path/'engine.sha256',hashlib.sha256(exe.read_bytes()).hexdigest().encode())
    switch=path/'Support64/HeroesSwitcher_x64.exe'
    check(hashlib.sha256(switch.read_bytes()).hexdigest()=='607572b9ecadc899a17239751d5fee70944cffd7e055762461b11dcb7f9d0673','切换器哈希不符')
    marker=dict(build=build,root=root,instance=uuid4().hex,files=sorted(f.relative_to(path).as_posix() for f in path.rglob('*') if f.is_file()))
    put(path/'.zplayer.json',json.dumps(marker).encode())
    path.rename(dest)
    job.update('独立客户端已就绪',99)

if __name__=='__main__':
    with run(sys.argv[1],'assemble') as job:assemble(sys.argv[1],job)
