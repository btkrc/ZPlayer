import argparse
import importlib
import json
import sys
from pathlib import Path

base = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(base / ".deps"))
import mpyq
import heroprotocol

# 直接加载协议模块，兼容已移除 imp 的 Python 3.12。
sys.path.insert(0, str(Path(heroprotocol.__file__).parent / "versions"))
import protocol77692 as protocol


def scan(path, details):
    with path.open("rb") as stream:
        if stream.read(4) != b"MPQ\x1b":
            raise ValueError("缺少 MPQ 用户头")
        stream.seek(12)
        size = int.from_bytes(stream.read(4), "little")
        if not 0 < size <= 65536:
            raise ValueError("头部长度异常")
        h = protocol.decode_replay_header(stream.read(size))
        v = h["m_version"]
        def key(name):
            obj = h.get(name) or {}
            return bytes(obj.get("m_data") or obj.get("m_dataDeprecated") or []).hex() or None
        row = dict(version=".".join(str(v["m_"+i]) for i in ("major","minor","revision","build")),
                   build=v["m_build"], base=v["m_baseBuild"], data=h.get("m_dataBuildNum"),
                   root=key("m_ngdpRootKey"), compatibility=key("m_replayCompatibilityHash"))
        if details:
            try:
                stream.seek(0)
                archive = mpyq.MPQArchive(stream, listfile=False)
                mod = importlib.import_module("protocol%d" % row["base"])
                d = mod.decode_replay_details(archive.read_file("replay.details"))
                row.update(title=d["m_title"].decode(), map=d.get("m_mapFileName",b"").decode(),
                           handles=[b.hex() for b in d.get("m_cacheHandles") or []],
                           mods=[b.decode() for b in d.get("m_modPaths") or []])
            except Exception as exc:
                row["details_error"] = str(exc)
        return row


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--details", action="store_true", help="附加读取地图元数据")
    args = p.parse_args()
    if not args.folder.is_dir():
        p.error("目录不存在")
    groups, rows = {}, []
    for path in sorted(args.folder.rglob("*")):
        if not path.is_file() or path.suffix.lower() != ".stormreplay":
            continue
        try:
            r = scan(path, args.details)
            g = groups.setdefault(r["build"],dict(version=r["version"],count=0,variants=[]))
            g["count"] += 1
            variant = {k:r[k] for k in ("base","data","root","compatibility")}
            if variant not in g["variants"]:
                g["variants"].append(variant)
        except Exception as exc:
            r = dict(error=str(exc))
        rows.append(dict(file=str(path.relative_to(args.folder)), **r))
    out = base / "runtime/reports" / ("maps.json" if args.details else "scan.json")
    out.parent.mkdir(exist_ok=True,parents=True)
    out.write_text(json.dumps(dict(builds=groups,files=rows),ensure_ascii=False,indent=2),encoding="utf8")
    print(len(rows),len(groups),sum("error" in r for r in rows),sum("details_error" in r for r in rows))
    for k,g in sorted(groups.items()):
        print(g["version"],g["count"],len(g["variants"]))
