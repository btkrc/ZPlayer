**English** · [简体中文](README.zh-CN.md)

# ZPlayer

ZPlayer is a Windows replay manager for *Heroes of the Storm*. It automatically identifies the game version used to record each match (including older versions no longer supported by the official client), rebuilds the corresponding client environment, and launches Blizzard’s original game engine in spectator mode. Once all required files are available locally, you can watch replays offline without launching Battle.net or signing in.

**Multiple game versions share a single native CASC store.** Each build retains its own engine and configuration. ZPlayer uses content hashes to identify and reuse identical resources across builds. When you add a build, ZPlayer appends only the missing content to the shared archives and updates the index. This saves the disk space a full installation of each version would require.

ZPlayer can rebuild clients and play replays offline for all historical versions except *Heroes of the Storm* 1.0. It automatically retrieves and caches official replay protocols, so you don’t need to update the protocol library manually.

## Replay recovery and direct engine startup

An unresolved issue in Blizzard’s original client prevents some intact replays from loading. The cause is **how the client switches between engine versions**. A newer engine starts first, then hands the replay off to the historical engine through the Switcher. When the historical engine processes a player reconnect event, it can dereference a null pointer and crash.

ZPlayer avoids this crash and lets you watch the entire replay without modifying the original file or game engine, or bypassing synchronization checks.

ZPlayer reads the build number from the replay and launches the matching original engine directly. Skipping the initial launch of a newer engine eliminates the cross-version handoff and reduces startup overhead. All builds continue to share the same CASC store without duplicating game resources.

![ZPlayer’s build manager and shared CASC storage](images/zplayer-versions.webp)

## Known Issues

1. ZPlayer currently cannot play replays from the *Heroes of the Storm* 1.0 era (builds before 58623), primarily because the original Battle.net runtime libraries (`Battle.net.dll` and `Battle.net-64.dll`) are missing. These libraries are currently unavailable through official channels.

2. Player panels are missing from the loading screen. When the original client passes lobby data between engine versions, it can dereference a null pointer while calling `BattlenetAPI_GetServerTime`. Launching the matching engine directly in offline mode skips the lobby data read, so the engine never sets the `0x10000` flag that signals the data is ready. **We haven’t yet found a solution that works across all historical versions.** For now, ZPlayer prioritizes reliable playback and leaves the player panels hidden.

There are currently no firm plans to fix either issue, and we can’t guarantee that future releases will resolve them.

## Installation

Use Windows 10 or later (x64) and 64-bit Python 3.13. Open PowerShell in the project folder and run the following commands.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

You can browse replays without installing the game. ZPlayer can automatically download the game resources and map dependencies required by each historical build and rebuild the client environment. You don’t need to install *Heroes of the Storm* or the Battle.net desktop app beforehand.

This repository contains no original Blizzard game assets. If you already have a resource backup, you can follow the offline restore guide to restore the shared store without downloading the same files again.

## From import to offline playback

1. **Import replays.** Run `.\ZPlayer.cmd` and click **Open folder**. ZPlayer scans the selected folder and its subfolders for `.StormReplay` files, reads the build number and Root key from each replay header, and creates a local index without modifying the original files.
2. **Get game resources.** Under **Builds**, select the desired version and click **Check resources**. When a matching resource plan and source library are available, ZPlayer automatically identifies missing objects and estimates the download size. Once you confirm, it downloads only the missing content. Some historical files may no longer be available from the original source.
3. **Prepare maps.** If maps are missing, provide the files locally or run `.\resume-maps.cmd` while online. The downloader supports only the predefined replay collection indexed under `replay/`. It automatically identifies map dependencies, reuses cached files, downloads missing maps, and verifies their SHA-256 hashes.
4. **Assemble and play.** Once the shared store is initialized and the resources are verified, select a replay and click **Play replay**. ZPlayer automatically assembles the required build incrementally on first use and reuses it for subsequent replays. You can also click **Assemble** under **Builds** to prepare it in advance.
5. **Watch offline.** ZPlayer checks the map dependencies, fills missing entries in Blizzard’s shared cache from the local map library, and starts the original Switcher with `-offline` to load the matching engine.

## Replay library

View maps and both teams’ lineups, search by hero, player, map, or build, mark replays as favorites, and add notes.

If no valid language preference is saved, ZPlayer checks your Windows display language. It selects Simplified Chinese for all Chinese variants, including Traditional Chinese, and English for other languages or if detection fails. ZPlayer saves this choice so later changes to the Windows display language won’t affect it.

Use the language button in the header to switch between Simplified Chinese (with Mandarin audio) and English. Once you confirm, ZPlayer saves your choice and updates the interface immediately. The next time you play a replay, ZPlayer applies the same language to game text and voices. It backs up the game’s shared `Variables.txt` before changing it and updates only the selected build’s launch profile. Replay files remain unchanged.

## License

ZPlayer’s own code is licensed under the [GNU GPL v3.0](LICENSE) (GPL-3.0-only). Blizzard game assets, engines and trademarks are excluded. Third-party components retain their own licenses. ZPlayer is an independent community project unaffiliated with Blizzard Entertainment.
