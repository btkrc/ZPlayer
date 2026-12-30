## [Unreleased]

### Added

- Show matching colored bars beside players in the same premade party when the replay contains a verified party identifier. Solo players and players with missing or ambiguous party data remain unmarked.

### Fixed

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
