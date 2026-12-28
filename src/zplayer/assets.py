from .database import DATA
from functools import lru_cache

ART=DATA/'assets'
MAPS=dict(zip('诅咒谷 蛛后墓 末日塔 巨龙镇 恐魔园 天空殿 沃斯卡娅铸造厂 黑心湾 布莱克西斯禁区 花村寺 弹头枢纽站 炼狱圣坛 奥特兰克战道 白银城 鬼灵矿 永恒战场 布莱克西斯前哨'.split(),
              'cursedhollow tombofthespiderqueen towersofdoom dragonshire gardenofterror skytemple volskaya blackheartsbay braxisholdout hanamura warheadjunction infernalshrines alteracpass silvercity hauntedmines battlefieldofeternity braxisoutpost'.split()))

@lru_cache(None)
def art(stem):
    file=ART/(stem+'.png')
    return file.as_uri() if file.exists() else ''

@lru_cache
def strings():
    names={}
    for f in ART.glob('*gamestrings.txt'):
        for line in f.read_text('utf-8-sig',errors='replace').splitlines():
            if line.startswith(('Button/Name/','Hero/Name/')) and '=' in line:
                k,v=line.split('=',1)
                names[k.casefold()]=v
    return names

def decorate(g):
    g['picture']=art('map_'+MAPS.get(g.get('title'),''))
    t=g.get('duration',0)
    g['time']=f'{t//60:02}:{t%60:02}'
    for p in g.get('players',[]):
        p['portrait']=art('storm_ui_glues_draft_portrait_'+p['code'].lower())
        p['skills']=[strings().get('button/name/'+k.lower(),strings().get('button/name/'+k.replace('Talent','',1).lower(),k)) for k in p['talents']]
    g['query']=' '.join([str(g.get(k,'')) for k in ('file','version','mode','region','title','note')]+
        [str(p[k]) for p in g.get('players',[]) for k in ('name','hero','code','tag','account')]).casefold()
    return g
