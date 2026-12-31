"""共享 CASC 目录、分卷和索引快照。保留原有目录名以兼容已组装客户端。"""
import hashlib
from pathlib import Path
import sys

home = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(home/'tools/recovery'))
from assemble import verified
from storage import put, pack
from recover import check, md

lab = home/'runtime/dual-casc'
client = lab/'client'
data = client/'HeroesData/data'
reports = home/'runtime/reports'


def snapshot():
    """记录分卷元数据及索引摘要，供发布前后核对。"""
    return {p.name: [p.stat().st_size, p.stat().st_mtime_ns,
                     hashlib.sha256(p.read_bytes()).hexdigest() if p.suffix == '.idx' or p.name == 'shmem' else None]
            for p in data.iterdir() if p.is_file()}
