import json,re
from .database import DATA
from functools import lru_cache

ART=DATA/'assets'
MAPS=dict(zip('诅咒谷 蛛后墓 末日塔 巨龙镇 恐魔园 天空殿 沃斯卡娅铸造厂 黑心湾 布莱克西斯禁区 花村寺 弹头枢纽站 炼狱圣坛 奥特兰克战道 白银城 鬼灵矿 永恒战场 布莱克西斯前哨'.split(),
              'cursedhollow tombofthespiderqueen towersofdoom dragonshire gardenofterror skytemple volskaya blackheartsbay braxisholdout hanamura warheadjunction infernalshrines alteracpass silvercity hauntedmines battlefieldofeternity braxisoutpost'.split()))

@lru_cache(None)
def art(stem):
    file=ART/(stem+'.png')
    return file.as_uri() if file.exists() else ''

@lru_cache(maxsize=64)
def cover_width(stem):
    """索引线程只读 PNG 头，避免 Qt 按统一的大尺寸放大小图并长期占用内存。"""
    try:
        with (ART/(stem+'.png')).open('rb') as stream:
            header=stream.read(24)
        if header[12:16]==b'IHDR':
            return min(1024,int.from_bytes(header[16:20],'big')) or 1024
    except OSError:
        pass
    return 1024

@lru_cache
def strings(language='zhcn'):
    names={}
    for f in ART.glob('*_'+language+'.*gamestrings.txt'):
        for line in f.read_text('utf-8-sig',errors='replace').splitlines():
            if line.startswith(('Button/Name/','Hero/Name/')) and '=' in line:
                k,v=line.split('=',1)
                names[k.casefold()]=v
    return names


MAP_EN=dict(zip(MAPS,[
    'Cursed Hollow','Tomb of the Spider Queen','Towers of Doom','Dragon Shire',
    'Garden of Terror','Sky Temple','Volskaya Foundry',"Blackheart's Bay",
    'Braxis Holdout','Hanamura Temple','Warhead Junction','Infernal Shrines',
    'Alterac Pass','Silver City','Haunted Mines','Battlefield of Eternity','Braxis Outpost'
]))
MAP_ZH={v:k for k,v in MAP_EN.items()}


@lru_cache(maxsize=64)
def names(root):
    if re.fullmatch('[0-9a-f]{32}',root):
        path=ART/'names'/(root+'.json')
        if path.is_file():
            data=json.loads(path.read_text('utf8'))
            heroes=data['heroes']
            return heroes,{v:k for k,v in heroes.items()},data['talents']
    cn,en=strings(),strings('enus')
    heroes={cn[k]:en[k] for k in cn.keys() & en.keys() if k.startswith('hero/')}
    return heroes,{v:k for k,v in heroes.items()},{}


def skill(key,language):
    lookup=strings(language)
    for candidate in (key,key.replace('Talent','',1)):
        value=lookup.get('button/name/'+candidate.lower())
        if value:return value
    return key


@lru_cache(maxsize=1)
def _portrait_codes():
    # 追踪流缺失时，按本地化英雄名反查有对应头像的内部代号，跳过同名变身形态。
    lookup={}
    for locale in ('zhcn','enus'):
        for key,label in strings(locale).items():
            if key.startswith('hero/name/'):
                code=key.split('/')[-1]
                if art('storm_ui_glues_draft_portrait_'+code):
                    lookup[label]=code
    return lookup


def decorate(g):
    title=g.get('title','')
    g['titleZh']=MAP_ZH.get(title,title)
    g['titleEn']=MAP_EN.get(title,title)
    stem='map_'+MAPS.get(g['titleZh'],'')
    g['picture']=art(stem)
    g['coverWidth']=cover_width(stem) if g['picture'] else 0
    t=g.get('duration',0)
    g['time']=f'{t//60:02}:{t%60:02}'
    en,zh,talents=names(g.get('root') or '')
    for p in g.get('players',[]):
        p['heroEn']=en.get(p['hero'],p['hero'])
        p['heroZh']=zh.get(p['hero'],p['hero'])
        p['portrait']=art('storm_ui_glues_draft_portrait_'+p['code'].lower()) if p['code'] else ''
        if not p['portrait']:
            lookup=_portrait_codes()
            code=lookup.get(p['heroZh']) or lookup.get(p['heroEn'])
            if code:
                p['portrait']=art('storm_ui_glues_draft_portrait_'+code)
        for field,locale,index in [('skills','zhcn',0),('skillsEn','enus',1)]:
            p[field]=[talents[k.lower()][index] if k.lower() in talents else skill(k,locale) for k in p['talents']]
    g['query']=' '.join([str(g.get(k,'')) for k in ('file','version','mode','region','titleZh','titleEn','note')]+
        [str(p[k]) for p in g.get('players',[]) for k in ('name','heroZh','heroEn','code','tag','account')]).casefold()
    return g
