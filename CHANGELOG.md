## [Unreleased]

### Added

- Use the × button in the replay search box to clear the search without changing other filters or the sort order. The search box stays focused so you can type again immediately.

## [v1.3.0]

### Changed

- When no valid language preference is saved, ZPlayer checks the current user's Windows display language once and saves the result. All Chinese variants default to Simplified Chinese. Other languages and detection failures default to English.
- The language button now controls the ZPlayer interface, game text, and voices together. Confirm the change to update the interface immediately and apply the selected language the next time you play a replay.
- The favorites menu now grows with the folder list to use the available window space. Once the menu reaches the window edge, only the list scrolls, keeping the **New folder** button visible.

## [v1.2.1]

### Added

- Unregister a build after uninstalling it and clearing its exclusive downloads. After confirmation, ZPlayer removes the build's active references and verification records while preserving shared resources, replays, favorites, and notes. Builds with replays in the current folder appear as **Not registered** and can be registered again. Others disappear from the list.
- Clear downloaded resources exclusive to an unassembled build from the Builds page. Review the object count and estimated space savings before confirming. ZPlayer keeps the build registered, preserves resources referenced by other builds, and updates coverage so you can download the missing files and reassemble later.

### Changed

- Retired the standalone client launchers and experimental recovery scripts. Shared CASC assembly, offline playback, and backup restoration now use the same maintained tools. The Builds page checks the shared library lock and current verification summary without requiring an old batch download log.
- Browse replays, view map previews, and edit notes while ZPlayer checks historical clients in the background. Startup now verifies up to two engines at a time and skips the resource cleanup scan when all listed builds are already assembled. Playback remains disabled until the checks finish.

## [v1.2.0]

### Added

- Import verified local resource packages from the Builds page and assemble builds in the shared CASC store. ZPlayer reuses existing resources and downloads only missing map dependencies.
- Preview disk space savings before uninstalling an individual build. Resources needed by other installed builds, the source library, and replays are preserved.
- Automatically download missing replay protocols from Blizzard's heroprotocol repository and cache them for offline use.
- Fall back to a compatible protocol only when the exact protocol is unavailable and the specific pairing has been verified.
- Show a Creator badge only when the replay uniquely identifies a player as its creator.
- Mark members of the same premade party with matching colored bars when the replay provides reliable party data.

### Fixed

- Fixed an index error that could prevent offline playback for an imported build.
- Made newly registered resources immediately available for assembly.
- Prevented network requests for replay protocols during offline playback.
- Added a rescan prompt when no supported protocol is available for a replay. Other replays continue to load.
- Fixed custom game detection when the matchmaking ID is missing.
- Preserved talents and scores already read from a replay if later events are damaged.
- Corrected mismatched hero portraits in Brawl and ARAM, including heroes with alternate forms.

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
