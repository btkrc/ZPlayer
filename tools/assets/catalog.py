"""将经校验的 MNDX 表映射到共享内容库，不修改游戏文件。"""
from pathlib import Path
import struct,sqlite3,hashlib,sys
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'tools/recovery'))
sys.path.append(str(root))
from recover import decode
work=root/'runtime'
def catalog():
    d=(work/'root.bin').read_bytes()
    if hashlib.md5(d).hexdigest()!='894aadafa4b36e176cd13fe490eb5b1e':raise ValueError('Root 不匹配')
    packages,files={},{}
    for line in (work/'names.tsv').read_text('utf8').splitlines():
        part,i,name=line.split('\t',2)
        (packages if part=='0' else files)[int(i)]=name
    pos,n,count,stride=struct.unpack_from('<4I',d,32)
    assert len(files)==count and stride==24
    with sqlite3.connect(work/'catalog.sqlite') as db:
        db.execute('create table if not exists assets(path text primary key,key blob,size integer) without rowid')
        j=0
        for flags,key,size in struct.iter_unpack('<I16sI',d[pos:pos+n*24]):
            path=packages[flags&0xffffff]+'/'+files[j]
            if path.endswith(('.dds','.png','.jpg','gamestrings.txt')) or '/zhcn.' in path:
                db.execute('insert or replace into assets values(?,?,?)',(path,key,size))
            if flags&0x80000000:j+=1
        assert j==count
        print(j,db.execute('select count(*) from assets').fetchone())
def unpack(where,folder):
    from PIL import Image
    from io import BytesIO
    folder.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(work/'catalog.sqlite',uri=True)
    db.execute('attach database ? as lib',((root/'library/objects.sqlite').as_uri()+'?mode=ro',))
    rows=db.execute('select path,key,ekey,pack,pos,o.size from assets join lib.objects o on ckey=key where '+where+' order by pack,pos')
    for path,key,ekey,pack,pos,size in rows:
        name=Path(path).stem
        dest=folder/(name+'.png' if not path.endswith('.txt') else path.replace('/','_'))
        if dest.exists():continue
        with (root/pack).open('rb') as f:
            f.seek(pos)
            raw=decode(f.read(size),ekey.hex(),key.hex())
        if path.endswith('.txt'):dest.write_bytes(raw)
        else:
            try:
                im=Image.open(BytesIO(raw))
                im.thumbnail((1920,1080))
                im.save(dest)
            except Exception as e:print(name,e)
    db.close()
if __name__=='__main__':
    catalog()
    unpack("""(path like '%/storm_ui_glues_draft_portrait_%.dds' or path like '%/ui_targetportrait_hero_%.dds'
    or (path like '%loadscreen%.dds' and path not like '%icon%') or path like '%zhcn.%/localizeddata/gamestrings.txt'
    or path like '%enus.%/localizeddata/gamestrings.txt'
    or path like '%/storm_ui_loading_nexusicon.dds' or path like '%/storm_ui_backdrop_galaxy2.dds'
    or path like '%replaypanel%.dds' or path like '%storm_ui_glues_background%.dds')""",work/'assets')
