# Changelog

## 0.10.17

- Sort the entity inventory by logical size by default.

## 0.10.16

- Save and request a schedule run directly from the editor.

## 0.10.15

- Use in-app confirmation dialogs and show queued and running schedule progress in the entity inventory.

## 0.10.14

- Use the same run-mode menu in the schedule list, inventory, and Guide.

## 0.10.13

- Give the Guide tab a natural name in each supported language.

## 0.10.12

- Make schedule retention choices explicit and confirm changes to whole-history deduplication.
- Preview unsaved schedule settings against Recorder history directly in the editor.

## 0.10.11

- Add separate controls to clear saved entity measurements and operation history.

## 0.10.10

- Put the schedule list first and move schedule editing to a dialog.
- Sort schedules by name, next run, or creation date.
- Compare original and retained sample readings, with separate charts for different yearly thresholds.

## 0.10.9

- Round the size with sharing in the entity inventory.

## 0.10.8

- Use compact entry counts and rounded logical sizes in the entity inventory.
- Add a visible label above the inventory sort controls.

## 0.10.7

- Add a persistent global pause for schedules and queued runs.

## 0.10.6

- Use English as the default repository and app-store documentation language.
- Add a setting to override the detected interface language.
- Use a muted calendar with a plus for entities without a schedule.

## 0.10.5

- Replace the Easy Mode walkthrough with measurement coverage, quick schedule actions, disk history and a reclaim estimate.

## 0.10.4

- Show compact entry counts next to measured entity sizes in Easy Mode.

## 0.10.3

- Choose a schedule run mode directly from the entity inventory.

## 0.10.2

- Add an icon palette for size marks and label the inventory size filters.
- Use visible buttons for inventory sorting, analysis choices, chart measures, and schedule options.

## 0.10.1

- Simplify inventory size marking and filters, highlight linked schedules, and remove baseline comparisons.

## 0.10.0

- Make Easy Mode the entry point and link inventory entities directly to schedules.
- Add separate recurrence for current-year deduplication and an optional delta for previous years.
- Add sequential MariaDB table optimization and a daily disk-space chart for recorded sensors.

## 0.9.25

- Add Easy Mode with a six-step workflow, embedded tools and cleanup candidates ranked from existing measurements and previews.

## 0.9.24

- Make schedule editing explicit and add clearly labeled cancel controls.

## 0.9.23

- Optimize one selected MariaDB table and use its size for the disk-space check.

## 0.9.22

- Add a one-run disk-space override for repack and a preview of the largest MariaDB tables.

## 0.9.21

- Allow multiple exact states in state cleanup and as additional targets during deduplication.

## 0.9.20

- Protect configured values during deduplication, allowing only adjacent identical repeats to be removed. Zero is protected by default.

## 0.9.19

- Compare original and simplified numeric readings on a chart in the live duplicate preview.

## 0.9.18

- Add live filtering of saved schedules by schedule name, entity name or entity ID.

## 0.9.17

- Add a dedicated schedule queue view with highlighted waiting jobs, per-run priority and removal.

## 0.9.16

- Start entity suggestions after three characters and close the list and release focus after choosing an entity.

## 0.9.15

- Keep long entity names from crowding out counts, sizes and timestamps in the database summary.

## 0.9.14

- Show the entity’s current state and today’s numeric minimum and maximum in the schedule editor.

## 0.9.13

- Highlight running schedules and their status in the schedule list and operation history.

## 0.9.12

- Show today’s numeric minimum and maximum on demand in the entity inventory.

## 0.9.11

- Suggest entities by ID or display name in analysis, schedule, and inventory fields.

## 0.9.10

- Show the latest saved full-entity inventory measurement next to each schedule.

## 0.9.9

- Duplicate schedule settings and require explicit confirmation when the copied schedule targets the same entity.

## 0.9.8

- Add German, French and Spanish translations and use the Home Assistant interface language when available. Show the language picker and default to English otherwise.

## 0.9.7

- Add a read-only test action next to the manual schedule run and save its result in operation history.

## 0.9.6

- Queue scheduled cleanup requests persistently and let each schedule skip overlaps, keep one waiting run, or queue every run.

## 0.9.5

- Generate names for unnamed schedules using the entity name and cleanup settings.

## 0.9.4

- Adapt the schedule example values and units to recognizable entity types without reading Recorder history.

## 0.9.3

- Organize schedule settings into groups and illustrate the selected cleanup rules with an interactive sample chart.

## 0.9.2

- Allow one-off or recurring deduplication across all history while keeping retention-based purging separate.

## 0.9.1

- Add quick date ranges for the current year, the previous two calendar years, and all history.

## 0.9.0

- Add persistent cleanup schedules with calendar recurrence, manual runs, cancellation and history.
- Add direct cleanup, configurable samples, numeric sample charts and optional removal of an exact state during simplification.

## 0.8.11

- Display cleanup progress immediately using the approved preview count and show the percentage of confirmed deletions.

## 0.8.10

- Show a cleanup progress bar, confirmed and remaining deletions, and the size of the current batch.

## 0.8.9

- Apply the saved cleanup plan without rescanning the history. Commit MariaDB cleanup in bounded batches and report confirmed progress and partial results.

## 0.8.8

- Scan MariaDB cleanup candidates using a consistent snapshot and validate candidate rows and their context with targeted locks before deletion.

## 0.8.7

- Show the duplicate preview during analysis once it contains a duplicate and at least ten entries.

## 0.8.6

- Show live scan counts, candidate share, and estimated reclaimable bytes during duplicate and state removal previews.

## 0.8.5

- Preview up to 100 entries with their cleanup decisions and mark duplicates.
- Apply the configurable MariaDB timeout to cleanup, reduce delete batch size, and log progress.

## 0.8.4

- Show partial inventory measurement totals and the current batch wait in the dashboard.

## 0.8.3

- Measure inventory entities in batches ordered by timestamp and state ID and count shared attributes once across batches.

## 0.8.2

- Allow more time for MariaDB read-only analyses, retry an interrupted inventory measurement once, and log the affected entity.

## 0.8.1

- Show partial inventory totals and list every entity missing a full measurement in place of the pie chart.

## 0.8.0

- Show the total Recorder database size and chart saved entity measurements.

## 0.7.1

- Add a medium size mark and show size marks with one, two, or three filled bars.

## 0.7.0

- Maintenance tab with Recorder repack, automatic disk preflight, and backup confirmation.

## 0.6.10

- Show color-coded size badges for marked inventory entities.

## 0.6.9

- Replace ambiguous dashboard symbols with consistent action icons.

## 0.6.8

- Compare entity growth against a saved post-cleanup baseline and refresh all entities in the current filter.

## 0.6.7

- Mark very large entities and filter the inventory to show them.

## 0.6.6

- Mark small entities and hide them by default in the inventory.

## 0.6.5

- Prioritize an entity from the inventory without stopping an ongoing scan.

## 0.6.4

- Separate Analysis, Entity inventory, and Operation history tabs with independently scrollable tables.

## 0.6.3

- Pause and resume sequential entity inventory scans.

## 0.6.2

- Show friendly entity names alongside Recorder entity IDs.

## 0.6.1

- Wider desktop layout, refined spacing and controls, and clearer mobile tables and scan progress.

## 0.6.0

- Compact dashboard and a persistent entity inventory with sequential scans, discovery, progress, and per-entity refresh.

## 0.5.3

- Expand entity patterns such as `sensor.ble_rssi_*` into matching Recorder entity IDs.

## 0.5.2

- Copy entity IDs from results and entity history.

## 0.5.1

- Show completed operation durations, repeat an entity purge from history, and flag affected older results.

## 0.5.0

- Purge one entity’s state history or retain the last N days using Home Assistant Recorder.

## 0.4.1

- Suggest saved operations when a single entity is entered.

## 0.4.0

- Saved operation history with previews, statuses, and manual removal.
- Active operation display, cancellation for SQLite and MariaDB, and progress logs.

## 0.3.0

- English and Polish dashboard, Home Assistant configuration labels, and documentation.

## 0.2.0

- Support reporting, analysis, and cleanup for MariaDB Recorder databases.

## 0.1.0

- Report entity history and attribute sizes.
- Analyze entries by delta and preview removal of selected states.
- Delete entries transactionally after confirmation and preview verification.
