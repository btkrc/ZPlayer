[English](README.md) · [简体中文](README.zh-CN.md)

# ZPlayer

ZPlayer is a Windows desktop app for organizing and watching historical *Heroes of the Storm* replays. It reads `.StormReplay` files locally and uses the matching original game engine for playback. The app interface is in Simplified Chinese.

![ZPlayer showing historical game versions, replay counts and resource coverage](images/zplayer-versions.webp)

## What you can do

- Search by map, hero, player, account ID or game version. Sort by date, duration or version.
- Inspect team lineups, results, stats and talents where available. Save favorites and notes in a local SQLite database.
- Check which builds are installed, track map availability and mark a build as verified after watching a replay.
- Watch offline without a Battle.net login or launcher once the matching engine, CASC data and maps are available.

## Getting started

Use Windows 10 x64 or later and 64-bit Python 3.13. From the project directory, run these commands in PowerShell.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

For **offline playback**, prepare your own legally obtained game data. The [restore guide](docs/OFFLINE-RESTORE.md) covers a specific set of 31 builds. If restoring from that backup, do so **before the first launch** because the restore tool requires an empty output directory. The repository includes no game binaries, maps, extracted artwork or private replays. Browsing replay metadata works without a game installation.

1. Run `.\ZPlayer.cmd` and choose a replay folder with **选择目录**. The default is `replay/`.
2. Select a replay to inspect it. Click **播放录像** to play. A build awaiting manual verification can still be used.
3. Open **历史版本** to check resources or mark a build as verified. This records your confirmation for that build only.

ZPlayer leaves the original replays untouched. Playback may update the two language settings in the user's `Variables.txt` to Simplified Chinese and Mandarin and populate the shared Blizzard map cache. See [local artwork setup](assets/README.md) for portraits and map previews.

## License

ZPlayer’s own code is licensed under the [GNU GPL v3.0](LICENSE) (GPL-3.0-only). This license does not cover Blizzard game assets, original engines or trademarks. Third-party components retain their respective licenses. ZPlayer is an independent community project unaffiliated with Blizzard Entertainment.
