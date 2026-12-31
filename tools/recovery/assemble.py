"""按资源包分组读取对象，校验后供原生组装和离线恢复使用。"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import itertools
from recover import home,check
from download import verify_one

def read_group(group,base=None):
    """校验同一资源包内的一组对象，允许从重定位后的备份读取。"""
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
    """限制在途资源包数量，按固定顺序交付已验证的原始字节。"""
    groups=(list(group) for _,group in itertools.groupby(rows,key=lambda r:r[2]))
    with ThreadPoolExecutor(max_workers=5) as pool:
        queue=deque()
        for group in groups:
            queue.append(pool.submit(read_group,group,base))
            if len(queue)>=6:yield from queue.popleft().result()
        while queue:yield from queue.popleft().result()
