from scan import scan,base
from recover import write
import os, hashlib,sys,subprocess
from pathlib import Path

def maps():
    root=Path(os.environ['ProgramData'])/'Blizzard Entertainment/Battle.net/Cache'
    report={}
    for p in sorted((base/'samples').glob('*.StormReplay')):
        d=scan(p,True)
        items={}
        for h in d['handles']:
            key=h[16:]
            assert len(key)==64 and h[:8]=='73326d61'
            dst=root/key[:2]/key[2:4]/(key+'.s2ma')
            src=base/'research'/('us'+dst.name)
            if not dst.exists() and not src.exists() and '--fetch' in sys.argv:
                subprocess.run(['curl.exe','-fsS','--max-time','90','https://us-hero-depot.classic.blizzard.com/'+dst.name,'-o',str(src)],check=True)
            if not dst.exists() and src.exists() and '--install' in sys.argv:
                data=src.read_bytes()
                if hashlib.sha256(data).hexdigest()!=key:
                    raise ValueError(key)
                dst.parent.mkdir(exist_ok=True,parents=True)
                with dst.open('xb') as f:
                    f.write(data)
            items[key]=dst.exists() and hashlib.sha256(dst.read_bytes()).hexdigest()==key
        report[p.stem]=dict(title=d['title'],handles=d['handles'],verified=items)
        print(p.stem,sum(items.values()),len(items))
    write('maps.json',report)

if __name__=='__main__':
    maps()
