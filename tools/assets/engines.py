"""根据 MNDX 中准确的版本路径定位引擎，按 CKey 查库，不运行提取物。"""
from catalog import *
import re,json
def inventory():
    targets=json.loads((work/'reports/roots.json').read_text())
    db=sqlite3.connect((root/'library/objects.sqlite').as_uri()+'?mode=ro',uri=True)
    result={}
    for label in ('root','local'):
        namesfile=work/('names.tsv' if label=='root' else 'local.tsv')
        if not namesfile.exists():continue
        names={}
        for line in namesfile.read_text('utf8').splitlines():
            part,i,name=line.split('\t',2)
            m=re.fullmatch(r'versions/base(\d+)/heroesofthestorm_x64.exe',name)
            if part=='1' and m and m[1] in targets:names[int(i)]=m[1]
        d=(work/(label+'.bin')).read_bytes()
        pos,n=struct.unpack_from('<II',d,32)
        j=0
        for flags,k,size in struct.iter_unpack('<I16sI',d[pos:pos+n*24]):
            if j in names:
                row=db.execute('select ekey,pack,pos,size from objects where ckey=?',(k,)).fetchone()
                build=names[j]
                if row or build not in result:
                    result[build]=dict(ckey=k.hex(),size=size,local=bool(row))
            if flags&0x80000000:j+=1
    (work/'reports/engines.json').write_text(json.dumps(result,indent=2))
    print('找到',len(result),'库中已有',sum(v['local'] for v in result.values()),'缺少路径',targets.keys()-result.keys())
if __name__=='__main__':inventory()
