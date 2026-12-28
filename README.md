**English** · [简体中文](README.zh-CN.md)

# ZPlayer

ZPlayer is a Windows replay manager for *Heroes of the Storm*. It identifies the game build that recorded each replay, rebuilds the matching client environment, and opens the replay in Blizzard’s original spectator view. Once the required files are local, you can watch offline without the Battle.net launcher or a login.

**Multiple game versions share one native CASC store.** Each build keeps its own engine and configuration. ZPlayer uses content hashes to reuse identical resources across builds. Adding a version extends the shared archives and updates the index, saving the space a separate full installation would take.

![ZPlayer’s build manager and shared CASC storage](images/zplayer-versions.webp)

## Installation

Use Windows 10 or later (x64) and 64-bit Python 3.13. Open PowerShell in the project folder and run the following commands.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

You can browse replays without installing the game. Playback requires legally obtained game data, including the matching engine, build metadata and maps. These files are not included. If you have a compatible resource backup, follow the [offline restore guide (in Chinese)](docs/OFFLINE-RESTORE.md) before first launch to initialize the shared store in an empty directory.

## From replay to offline playback

1. **Import replays.** Run `.\ZPlayer.cmd` and select **Open folder**. ZPlayer scans subfolders for `.StormReplay` files, reads the build number and Root key from each header, and indexes the results locally without changing the originals.
2. **Get game resources.** In **Builds**, select a version and click **Check resources**. With a matching resource plan and source library, ZPlayer identifies missing objects and estimates the download. Confirm to fetch only the missing content. Historical files must still be available from the source.
3. **Prepare maps.** If maps are missing, supply them locally or run `.\resume-maps.cmd` online. This downloader only accepts a predefined collection indexed under `replay/`. It reads replay dependencies, reuses cached files, downloads missing maps and verifies their SHA-256 hashes. Skip this step if the required maps are already local.
4. **Assemble and play.** Once the shared store is initialized and resources are verified, select a replay and click **Play replay**. ZPlayer automatically assembles the build on first use and reuses it thereafter. You can also choose **Assemble** under **Builds** to prepare it in advance.
5. **Watch offline.** ZPlayer checks the map dependencies, fills missing entries in Blizzard’s shared cache from the local map library, and starts the original Switcher with `-offline` to load the matching engine.

## Replay library

Browse maps and team lineups, search by hero, player, map or build, and save favorites and notes. The interface defaults to Simplified Chinese on Chinese systems and English elsewhere. The language switch in the header remembers your choice. It leaves replay data and the game’s Simplified Chinese text and Mandarin audio settings unchanged.

## License

ZPlayer’s own code is licensed under the [GNU GPL v3.0](LICENSE) (GPL-3.0-only). Blizzard game assets, engines and trademarks are excluded. Third-party components retain their own licenses. ZPlayer is an independent community project unaffiliated with Blizzard Entertainment.
