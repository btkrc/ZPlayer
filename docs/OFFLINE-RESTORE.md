# 31 版离线恢复、备份和本地清理清单

适用于已核对的 55010 至 87990 共 31 个 Build。备份根与还原目标为两个不同的目录。本轮只增加恢复与独立运行能力，尚未生成压缩包或清理正式文件。

## 备份输入

以项目根为基准。原始资源清单约 76.23 GiB。未来压缩包可放在 `C:\ZPlayer-Backup\`。下表给出解压后相对于资源根的路径。除指定的配置映射和隐私精简外，保留原始文件内容及路径。

| 备份内位置 | 收集方式 |
|---|---|
| `library/objects.sqlite` | 停止下载、复核及组装，取得一致的 SQLite 快照。不能遗漏 WAL 中的事务，工具会拒绝非空 WAL。 |
| `library/packs/`、`research/`、`research/bulk/`、`research/ranges/` 下必要文件 | 以该快照执行 `SELECT DISTINCT pack FROM objects ORDER BY pack`，按原相对路径收集 4,002 个文件。只取 verification_packages 会少两个引导文件。 |
| `research/511d2714f652eaa2a82f660550a78030` | Install |
| `research/7e39145277ae9f3412e0631de6b7c532` | Encoding |
| `research/e91681210224b3399078d9b10ae0294d` | Download |
| `bootstrap/builds/*.info` | 从 `runtime/dual-casc/` 只取 31 个数字版号的 info 文件，二进制原样保存。 |
| `bootstrap/config/` | 从 `runtime/dual-casc/client/HeroesData/config/` 保留 35 份配置和两级哈希目录。 |
| `bootstrap/indices/*.index` | 从 `runtime/dual-casc/client/HeroesData/indices/` 取 195 个原始索引。`client/HeroesData/indices/` 是相同副本，只取一套。勿用 data 目录的本地 idx 替代。 |
| `runtime/reports/` | 必需文件为 `verification-plan.json`、`verification.bin`、`install-B89566.json`、`scan.json`。scan 仅保留顶层 builds，保留各版本 version 和 variants。 |
| `library/maps/objects/` | 保留 191 个按哈希分层的 s2ma 原件。 |
| `library/maps/manifest.json` | 保留 keys 和 replays。每行至少保留 build、keys，建议同时保留录像 sha256 方便关联。排除文件名、目录和玩家信息。 |

建议额外保留整包文件的 SHA-256 清单及对应的项目代码版本号。报告历史可单独保留在本机。原始库中的 31 个引擎和 21 个支持文件按内容键重新提取，两个 Vivox 文件名指向同一对象。无需重复保存 EXE、DLL、宿主客户端、统一归档、系统缓存、运行地图副本或临时数据。

代码与依赖单独管理。私人录像、`runtime/zplayer.sqlite`（含收藏、备注、路径及人工标记）单独备份，关闭程序后再取一致快照。大厅美术素材 `runtime/assets/` 属于本机提取结果，请本地保留。恢复工具只重建游戏及播放依赖，不生成大厅美术、私人索引或历史人工标记。

## 空目录恢复

在 Windows x64 项目中准备好 requirements.txt 对应的依赖和 Windows PowerShell，离线环境提前备好依赖。首次运行管理器前执行。示例中资源已解压到 C 盘，新项目位于另一目录。应在新项目根运行，目标盘建议至少有 82 GiB 可用空间，解压资源占用另计。

```powershell
$source = 'C:\ZPlayer-Backup\ZPlayer-Resources'
.\.venv\Scripts\python.exe -B -X utf8 tools\recovery\restore_native.py --source $source --check
.\.venv\Scripts\python.exe -B -X utf8 tools\recovery\restore_native.py --source $source --target .\runtime
```

- 第一条 Python 命令只做预检。它核对批次、4,002 个文件、对象键和边界、配置及索引、引导对象、引擎和支持文件内容、地图 SHA-256。未逐个解码全部游戏对象。
- 第二条命令仅接受不存在或为空的目标，不允许指向备份内部。不要将现有 runtime、已启动过的用户目录作为目标。失败时保留现场，不会自动删文件或覆盖已有环境。排除原因后使用新空目录。
- 工具按解压根定位 SQLite 里的相对路径，拒绝越界。数据库只读，旧卷标、文件身份和 valid 标记不作为本次通过的依据。逐对象校验 BLTE、EKey、CKey，将已验证字节写入同一套新分卷。执行原版引擎版本和暴雪签名检查、支持文件摘要及联合索引审计，不访问暴雪服务器。
- 完成后检查 `runtime/dual-casc/current.json` 及 `runtime/reports/native-verification.json`。完整记录应为 1,321,029 个计划对象、5 个引导对象、1,321,034 条索引。恢复报告把新归档基准与逐对象引用表 verification.bin 的摘要、校验时间和各版通过数量绑定。只有整批通过才发布 current.json。原始库的校验数据库不会被改写。
- 新实例需要重新人工确认。现有环境不需要运行上述命令。不要将新实例的 current.json 或数据库覆盖到旧实例。

## 日常运行保留清单

- 保留项目源代码、启动脚本、Python 环境、`replay/`、`runtime/zplayer.sqlite` 及其事务文件、`runtime/assets/`、`runtime/dual-casc/` 全部内容、`runtime/maps/` 和 `runtime/reports/`。不要清理正在使用的任务文件。不可单独移动或重写归档、索引和引擎，否则可能导致基准或实例标识失效。
- 完整环境下大厅使用 current.json、版本配置、scan、校验计划、引擎和索引。归档快速检查核对文件集合、大小和修改时间，不能代替全量内容复核。地图由 runtime/maps/objects 按需补入系统缓存，播放时检查 SHA-256。现有环境已补齐 191 个运行地图文件，约 161.43 MiB。
- 版本级标记继续使用原用户库。使用 `ZPlayer.cmd` 进入正式大厅。旧版 `play-77692.cmd` 仍依赖独立客户端，不属于正式大厅播放入口。

## 未来清理候选

先验证归档分卷和文件摘要，并在独立环境完成冷恢复及真实播放验收。本轮尚未进行整批冷恢复或实播，以下仅是未来候选路径。

1. 六个旧目录 `lab77692/`、`offline77692/`、`runtime/clients/65006/`、`pilot/`、`trial77692/`、`client/` 内的 `HeroesData/data/` 合计约 150.17 GiB。保留研究记录、配置和其他小文件。
2. 已备份的 `library/` 及 `research/` 中上述资源文件约 76 GiB。不要整删混有研究资料的 research。清理前确认备份位于独立可靠介质，且运行地图库及正式版本检查正常。清理后原始库复核、重新组装、下载续传等维护任务需要另行恢复原始资源。
3. 两项可释放约 226 GiB，已按运行地图副本的新增占用作近似估计。压缩包、异地副本及后续还原测试所需空间另计。
