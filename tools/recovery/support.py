from storage import *
from archives import locations, ThreadPoolExecutor
cfg=config(bc,'bc')
en=encoding(fetch(cfg['encoding'][1],cfg['encoding'][0]))
loc=locations(config(cc,'cc'))
ins=install(fetch(cfg['install'][1],cfg['install'][0]))
def extract(name):
    c=ins[name]
    e=en[bytes.fromhex(c)][:16]
    obj,off,length=loc[e]
    try:
        d=fetch(e.hex(),c,span=None if obj==e.hex() else (obj,off,length),size=length)
        put(home/'client'/name,d)
        print(name,len(d),flush=True)
    except Exception as ex:
        print(name,str(ex),flush=True)
with ThreadPoolExecutor(6) as pool:
    list(pool.map(extract,[k for k in ins if k.startswith('Support64/') and k.lower().endswith('.dll') and 'api-ms' not in k and not any(x in k for x in ['dxcompiler','dxil','renderdoc','dbghelp','RzAPM'])]))
