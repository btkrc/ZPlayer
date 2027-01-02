"""为追加版本补齐独立 Encoding 和 Install，保留旧版引导对象及现有归档。"""
import time

import native_increment as n
from recover import check, md, decode, encoding, install
from verification_plan import config
from zplayer.launch_profile import build_info
from zplayer.locale_cn import localized_info, tag_locale


def cache_manifests(source, segment, meta):
    """保留经官方 BuildConfig 约束的引导对象，后续组装不再依赖导入目录。"""
    bc = meta['buildConfig']
    check(len(bc)==32 and all(x in '0123456789abcdef' for x in bc),'发行配置键无效')
    cfg = config(source/bc,bc)
    check(cfg['root']==[meta['spec']['root']] and cfg['build-name']==['B'+meta['build']], '配置版本不符')
    for name in (bc,cfg['encoding'][1],cfg['install'][1]):
        check(len(name)==32 and all(x in '0123456789abcdef' for x in name),'引导键无效')
        dst = segment/name
        check(dst.resolve()==dst,'清单目录被重定向')
        if not dst.exists():
            tmp = dst.with_suffix('.new')
            n.put(tmp,(source/name).read_bytes())
            tmp.rename(dst)
    return config(segment/bc,bc)


def ensure(build, progress):
    """仅处理追加层。首次将清单作为共享宿主对象追加，下次直接使用本地配置。"""
    plan = n.load(n.reports/'verification-plan.json')
    for digest in plan.get('layers',[]):
        check(len(digest)==64 and all(x in '0123456789abcdef' for x in digest),'追加摘要无效')
        segment = n.reports/digest
        meta = n.load(segment/'meta.json')
        check(n.digest(segment/'meta.json')==digest,'版本登记损坏')
        if meta['build']==build:
            check(meta['spec']==plan['versions'][build],'版本声明不一致')
            _prepare(build,segment,meta,progress)
            break


def _prepare(build,segment,meta,progress):
    info,key = build_info(n.lab,build)
    config_dir = n.client/'HeroesData/config'
    active = config(config_dir/key[:2]/key[2:4]/key,key)
    # 已有正式登记但缺少引导副本时，从本机原始导入层升级一次。
    bc = meta['buildConfig']
    source = segment if (segment/bc).is_file() else n.home/'runtime/registry-lab'
    cfg = cache_manifests(source,segment,meta)
    if all(active[k]==cfg[k] for k in ('encoding','install','root')):
        return
    progress('安装版本引导清单',97)
    old = n.state()
    n.validate(old)
    n.ensure_idle()
    check(build in old['versions'] and not n.pending.exists(),'共享环境发生变化')
    n.audit(n.data,old['versions'],reports=n.reports,shared_host=True)
    objects = {}
    for name in ('encoding','install'):
        c,e = cfg[name]
        raw = (segment/e).read_bytes()
        content = decode(raw,e,c)
        check([str(len(content)),str(len(raw))]==cfg[name+'-size'],'引导清单长度错误')
        if name=='encoding':
            root = bytes.fromhex(meta['spec']['root'])
            check(bytes.fromhex(meta['spec']['encoding']) in encoding(content)[root],'Encoding 缺少对应 Root')
        else:
            check(install(content)[f'Versions/Base{build}/HeroesOfTheStorm_x64.exe']==meta['spec']['engine'],'安装清单版本不符')
        objects[e] = raw
    # 使用本版原生引导键，保持离线配置不依赖在线 Download 及补丁清单。
    fields = ('root','install','install-size','encoding','encoding-size','build-name',
              'build-t1-manifest-version','build-release-name','build-uid','build-product')
    raw = ('# Build Configuration\n\n'+''.join(k+' = '+' '.join(cfg[k])+'\n' for k in fields)).encode()
    newkey = md(raw)
    updated = info.replace(key.encode(),newkey.encode()).replace(active['install'][1].encode(),cfg['install'][1].encode())
    check(updated.decode().splitlines()[1].split('|')[4]==cfg['install'][1],'首启清单键异常')
    job = n.history/f'{build}-{time.time_ns()}'
    stage = job/'new'
    folder = stage/'client/HeroesData/data'
    buckets = n.indexes()
    existing = {row[:9] for bucket in buckets for row in bucket}
    check(not any(bytes.fromhex(k)[:9] in existing for k in objects),'引导对象短键冲突')
    n.pack(folder,objects,first_volume=len(list(n.data.glob('data.???'))),existing=buckets)
    files = old['files'].copy()
    moves = []
    for path in sorted(folder.iterdir()):
        if path.suffix=='.idx':
            check(path.stat().st_size<=2097152,'索引容量不足')
            with path.open('ab') as f:
                f.truncate(2097152)
        else:
            check(not (n.data/path.name).exists(),'引导分卷冲突')
        files[path.name] = [path.stat().st_size,path.stat().st_mtime_ns,n.digest(path) if path.suffix=='.idx' else None]
        moves.append(path.relative_to(stage).as_posix())
    rel = f'client/HeroesData/config/{newkey[:2]}/{newkey[2:4]}/{newkey}'
    if not (n.lab/rel).exists():
        n.put(stage/rel,raw)
        moves.append(rel)
    else:
        check((n.lab/rel).read_bytes()==raw,'已存在不同配置')
    for rel in (build+'.info',f'profiles/{build}/.build.info','client/.build.info'):
        path = n.lab/rel
        if not path.exists() or (rel=='client/.build.info' and build!=max(old['versions'],key=int)):
            continue
        check(path.resolve()==path,'现有启动信息发生变化')
        current = path.read_bytes()
        # 引导清单升级只改配置键，保留已播放版本的 profile 语言。
        if rel.startswith('profiles/'):
            locale = tag_locale(current)
            check(current==localized_info(info,locale),'现有启动信息发生变化')
            n.put(stage/rel,localized_info(updated,locale))
        else:
            check(current==info,'现有启动信息发生变化')
            n.put(stage/rel,updated)
        moves.append(rel)
    n.write(stage/'current.json',dict(old,files=files,generation=job.name))
    moves.append('current.json')
    n.write(job/'moves.json',moves)
    n.ensure_idle()
    n.validate(old)
    n.write(n.pending,job.name)
    try:
        if (n.data/'shmem').exists():
            n.move(n.data/'shmem',job/'old/shmem')
        for rel in moves:
            dst = n.lab/rel
            if dst.exists():
                n.move(dst,job/'old'/rel)
            n.move(stage/rel,dst)
        n.validate(n.state())
        count = n.audit(n.data,old['versions'],reports=n.reports,shared_host=True)
        check(count==len(existing)+len(objects),'新增引导对象数量不符')
        n.write(job/'published.json',dict(build=build,bootstrap=list(objects),records=count))
    except BaseException:
        n.restore(job)
        raise
    n.move(n.pending,job/'committed.json')
    print('发布引导清单',build,newkey,count,flush=True)
