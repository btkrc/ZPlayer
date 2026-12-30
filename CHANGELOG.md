## [v1.2.0]

### Added

- Register a verified local resource package on the Builds page and assemble the new build in the shared CASC store. ZPlayer reuses existing objects and downloads only missing map dependencies.
- Uninstall individual builds from the Builds page. Review the estimated disk space savings before confirming. Resources shared with other installed builds, the source library, and replay files are preserved.
- Automatically fetch missing replay protocol tables for the exact base build from Blizzard's heroprotocol repository. ZPlayer checks installed protocols first and caches validated tables for offline use.
- Use protocol 91756 for replay base build 98858 when the exact protocol is unavailable. This fallback is limited to the tested build pair and preserves the replay's original version.
- Show a Creator badge when the replay owner's lobby ID uniquely matches a player and the account and slot agree. Observer and ambiguous records remain unmarked.
- Show matching colored bars beside players in the same premade party when the replay contains a verified party identifier. Solo players and players with missing or ambiguous party data remain unmarked.

### Fixed

- Use the matching Encoding and Install manifests for imported builds. This fixes the offline master index failure when playing build 98858 through its own launch profile.
- Flush committed SQLite changes before assembly so newly registered resources are immediately available.
- Resolve replay protocols locally during offline playback.
- Show a rescan prompt when neither an exact nor a verified compatible protocol is available. Other replays continue to load ([#1](https://github.com/btkrc/ZPlayer/issues/1)).
- Recognize custom games from the replay's game mode attribute when the matchmaking ID is absent. Preserve decoded talents and scores if later tracker events are damaged.
- Correct hero portraits in Brawl and ARAM by using the hero that spawned in the match. Map alternate forms such as D.Va's pilot and the Lost Vikings controller to their hero portraits.

## [v1.1.0]

### Added

- Display player account levels in replay details.
- Introduce a multi-folder favorites system with support for multiple collections per replay.
- Add collection management, including creation, renaming, deletion, and drag-and-drop sorting.
- Display collection membership in replay details.
- Add collection navigation with dynamic list titles and quick return to all replays.

### Changed

- Optimize replay parsing with parallel processing and visible progress.
- Improve localization of battleground, hero, and talent names.
- Migrate existing starred replays to the default collection without data loss.
- Enabled native text rendering for dynamic text, including player names, hero names, and battleground names, reducing stuttering when switching between replays while preserving the original font styling of headings and buttons.
- Reused replay list items and applied incremental updates to reduce unnecessary UI reconstruction when searching, sorting, or switching collections. Automatic scrolling is now triggered only when the selected replay is outside the visible area.
- In local regression tests, the P95 render-thread frame time for replay selection improved from 34 ms to 6 ms, while cross-battleground switching improved from 640 ms to 5 ms.

### Fixed

- Correct historical client language status detection.
- Restore the last selected replay and its list position on startup.
