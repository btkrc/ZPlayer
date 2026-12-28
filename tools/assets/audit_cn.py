"""逐对象复核 77692 中文文件，并检测音频标识及文本种类。"""
from catalog import *
from collections import Counter
import json

def audit():
    db=sqlite3.connect((work/'catalog.sqlite').as_uri()+'?mode=ro',uri=True)
    db.execute('attach database ? as lib',((root/'library/objects.sqlite').as_uri()+'?mode=ro',))
    rows=db.execute("select path,key,ekey,pack,pos,o.size from assets a left join lib.objects o on o.ckey=a.key where path like '%/zhcn.%' order by pack,pos").fetchall()
    db.close()
    counters=Counter()
    errors=[]
    last=None
    warnings=[]
    for path,c,e,pack,pos,size in rows:
        try:
            if not pack:raise ValueError('未入库')
            if last!=pack:
                if last:stream.close()
                stream=(root/pack).open('rb')
                last=pack
            stream.seek(pos)
            raw=decode(stream.read(size),e.hex(),c.hex())
            if path.endswith('.ogg') and not raw.startswith(b'OggS'):warnings.append(path)
            if path.endswith('gamestrings.txt'):
                counters['heroNames']+=raw.count(b'Hero/Name/')
                counters['abilityDescriptions']+=raw.count(b'Button/Tooltip/')
            if 'announcer' in path and path.endswith('.ogg'):counters['announcer']+=1
            if path.endswith(('storm_ui_ingame_effects_splash2.dds','storm_ui_hud_tracer_stuck_text.dds')):
                counters['textureHeader']+=int(raw.startswith(b'DDS '))
            counters[Path(path).suffix]+=1
        except Exception as exc:errors.append([path,str(exc)])
    if last:stream.close()
    report=dict(paths=len(rows),errors=errors,counts=dict(counters),unrecognizedOgg=warnings)
    (work/'reports/zhcn-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(len(rows),len(errors),counters.most_common(12),len(warnings))
if __name__=='__main__':audit()
