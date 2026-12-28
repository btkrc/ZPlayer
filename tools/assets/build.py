"""从用户本地 CascLib 源码构建路径读取工具，保留已有路径表。"""
from pathlib import Path
import os,subprocess,sys
from catalog import root,work,decode

def main():
    work.mkdir(exist_ok=True)
    raw=(root/'research/rootus').read_bytes()
    data=decode(raw,'3754b19843ce5a2862f0a8dddfc30e5f','894aadafa4b36e176cd13fe490eb5b1e')
    binary=work/'root.bin'
    if binary.exists() and binary.read_bytes()!=data:
        raise ValueError('本地路径索引属于其他版本')
    if not binary.exists():binary.write_bytes(data)
    table=work/'names.tsv'
    if table.exists():
        print('已有路径表，保留原文件')
        return
    src=root/'research/casc-src/CascLib-3.0/src'
    part,marker,_=(src/'CascRootFile_MNDX.cpp').read_text('utf-8-sig').partition('typedef struct _FILE_MNDX_INFO')
    if not marker:raise ValueError('请使用 CascLib 3.0 源码')
    source=work/'mar.cpp'
    source.write_text(part+'\n'+Path(__file__).with_name('names.cpp').read_text('utf-8-sig'),'utf8')
    zig=Path(sys.prefix)/'Lib/site-packages/ziglang/zig.exe'
    exe=work/'mar.exe'
    subprocess.run([zig,'c++','-O2','-DNDEBUG','-fno-exceptions','-fno-rtti','-I',src,source,'-o',exe],
                   check=True,env=dict(os.environ,ZIG_GLOBAL_CACHE_DIR=str(work/'zig')))
    tmp=table.with_suffix('.new')
    subprocess.run([exe,binary,tmp],check=True)
    tmp.rename(table)

if __name__=='__main__':main()
