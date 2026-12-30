# 本地素材

界面读取 runtime/assets/。图片、文本、语音和原版游戏文件均留在用户电脑，不随项目分发。现有图片无需重建。

如需在本机复现提取，请先准备已验证的 research/rootus、共享库和地图缓存。仅首次生成路径表时需要将 [CascLib 3.0](https://github.com/ladislav-zezula/CascLib) 源码放在 research/casc-src/CascLib-3.0，并在虚拟环境安装 ziglang==0.14.1。build.py 使用其 MNDX 实现和 names.cpp 生成本地读取工具。运行以下 PowerShell 命令。

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -X utf8 tools/assets/build.py
& $python -X utf8 tools/assets/catalog.py
& $python -X utf8 tools/assets/names.py
& $python -X utf8 tools/assets/maps_cache.py
& $python -X utf8 tools/assets/audit_cn.py
```

catalog.py 建立 runtime/catalog.sqlite，从已校验的内容库提取图片和中英文文本。names.py 使用本机 mar.exe、版本 Root 清单和共享库，将各版本英雄、天赋的双语名称表写入 runtime/assets/names/。重启大厅即可读取，切换语言不需要重新解析。未找到对应版本的名称时使用本地通用词表或原始标识。maps_cache.py 使用系统地图缓存内的 s2mh 和 s2mv。77692 尚无的后期英雄头像来自另一套本机数据。可选的 supplement.py 接收已有客户端根目录作为唯一参数，只读访问其归档。无需安装或启动其他客户端。
