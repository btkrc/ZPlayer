# ZPlayer 开发与验证

## 数据流

- src/main.py 创建 Qt Quick 引擎。ui/Main.qml 管理搜索、详情与选择状态，ui/Versions.qml 展示版本。src/zplayer/controller.py 通过工作线程、信号和独立子进程隔离耗时操作。
- replays.py 先读取 MPQ 用户头，按 baseBuild 选择协议。大厅读取 details、初始化信息、玩家信息及追踪事件以取得实际阵容、比分和天赋。仅做恢复调查时使用 tools/recovery/scan.py 的默认头部模式。不要把包含玩家标识的本地报告加入仓库。
- database.py 用路径、文件大小、修改时间和解析模式版本判断缓存命中。更改解析结构时更新 SCHEMA。收藏和备注关联原路径。自动扫描间隔约 30 秒。
- assets.py 负责本地名称与图片。locale_cn.py 保留原配置字节和换行，在原文件未被并发修改时替换两项语言。大厅通过 tools/recovery/client.py 启动播放任务，所有已组装版本共用原版 Switcher 和 CASC。
- casc.py 检查配置、归档规模、索引、原版程序和地图。快速检查不等于重读数十 GB。recovery.py 负责显式复核、下载和组装。integrity.py 读取对象级结果和包变更信息。controller.py 约每 30 秒比较报告、校验快照及本地配置。progress.py 保留早期差集统计和百分比计算。版本页另读取后台传输日志。
- tools/recovery/ 下 survey.py 对照各 Root，union_plan.py 合并差集，shared_status.py 建立归属位图，union_download.py 执行固定批次。不要在传输中重建计划或归属表。不能把当前差集的固定对象数沿用到新的录像库。
- 共享库按解码内容 CKey 去重，保留归档、位置、长度及编码 EKey。原生运行目录仍使用引擎所需的 CASC 数据与索引。避免对已验收目录做硬链接写入实验。

## 按录像版本首启

tools/diagnostics/native_replay.py 校验录像头、共享存储、原版程序、版本配置和地图。播放时，src/zplayer/launch_profile.py 按需建立或复核 `runtime/dual-casc/profiles/<Build>/`。每个目录只保存对应 `<Build>.info` 的独立副本 `.build.info`，并通过 Windows 目录联接复用 `client/HeroesData`、`client/Support64` 和 `client/Versions/Base<Build>`。共享客户端的活动配置保持不变。

`Versions` 必须是只含一个目标 Base 的普通目录。用 profile 下的切换器路径和工作目录启动，传入按 SHA-256 命名的录像副本和 `-offline`。不能把启动路径解析回共享客户端，否则切换器可能先启动最高版本，交接后旧引擎在处理玩家重连时可能闪退。播放期间继续持有播放互斥锁和增量锁。

若迁移项目后旧联接失效，先退出游戏和后台任务，将受影响的 profile 目录改名留存，下一次播放会重新建立。不要递归清理联接指向的共享资源。

## 回归命令

从项目根目录运行。完整集成测试要求本机私人样本、共享库、缓存和报告。界面自检会加载当前索引，检查可播放筛选及版本搜索，不会打开游戏。

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -v
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_QUICK_BACKEND = 'software'
.\.venv\Scripts\python.exe -B -X utf8 src/main.py --check
Remove-Item Env:QT_QPA_PLATFORM, Env:QT_QUICK_BACKEND
```

无界面环境可能提示字体目录不存在。可视验收还需在 Windows 桌面打开 ZPlayer.cmd，核对中文字体、缩放、头像和真实战场。解析验证参考 [暴雪 heroprotocol](https://github.com/Blizzard/heroprotocol) 和 [Heroes.ReplayParser](https://github.com/barrett777/Heroes.ReplayParser)。

## 下次接续

先读 library/union-integrity.json。若尚未生成，核对后台任务与日志，避免重复运行。仅当完整复核结束后，才按实际授权规划单版本试装。先验证该版独立目录及签名，再核对对应录像的地图、语言、网络隔离、启动路径和战场时间。不能用引擎文件存在代替该版本播放验收。每次记录实验所用目录、版本、变更和回滚方法。


## 共享校验实现

verification_plan.py 只读本地 Root、Encoding、CDN 索引、宿主安装清单和 union-30.bin，生成 verification.bin 与 verification-plan.json。排序后的 Build 对应引用位，当前支持最多 63 版。每行保留 CKey、版本位图、EKey、长度、归档及偏移、历史来源。版本集合改变或计划摘要不符时停用自动迁移，不应直接覆盖现有证据。

ledger.py 在 library/objects.sqlite 增加 verification、verification_packages、verification_dirty、verification_meta。验证对象以 CKey 唯一，pack 关联文件标识、创建与修改时间、长度和受影响版本位图。历史时间取批次报告写入时间，补验取实际时间。首次迁移依据校验通过的批次范围、清单映射、包名与有序 CKey 摘要、偏移连续性、文件大小与时间交叉确认。未能关联的对象进入 pending。实际记录与外部报告不一致时，组装拒绝执行。

objects 插入、替换、更新、删除会通过 SQLite 触发器标记受影响的键。文件变更在查询时立即排除旧结果，复核时持久化失效。按包失效可同时影响多个版本。对待校验记录按目标版本位过滤后只验证一次，各版汇总共享结果。完整性报告按内容变化保存旧副本至 library/report-history。不要直接修改校验表或用复制历史统计数字修复状态。

结构就绪后允许直接播放。verified_clients 表使用 Build 作为主键，保存 Root 和组装实例标识。只有用户点击版本详情中的按钮才写入或撤销标记。每次刷新将版本状态映射至内存中的录像列表，不写入单份录像。创建或复用启动目录不会变更人工验证标记。地图进度仍单独取自 library/maps/progress.json。
