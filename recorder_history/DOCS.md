# Recorder History

[Polski](DOCS.pl.md)

Recorder History adds a sidebar panel to Home Assistant OS. It supports the current Recorder schema on SQLite and MariaDB on amd64 and aarch64.

## Installation

Add the Git repository under **Settings → Apps → Install app → Repositories**. Install **Recorder History**, start it, and open its web interface. Enable **Show in sidebar** to pin the panel.

For a local install, copy `recorder_history` to the `local_apps` Samba share or to `/local_apps` from Terminal & SSH. Older installations may use `addons`. Check for updates in the app store, then install **Recorder History** from **Local apps**.

## Configuration

- `language: auto` follows the Home Assistant interface. To override it, open the app’s **Configuration** tab, set **Interface language** to `en`, `pl`, `de`, `fr`, or `es`, and restart the app. In automatic mode the dashboard starts in English and shows a language picker if it cannot detect a supported Home Assistant language.
- Set `backend: sqlite` for the default Recorder database. The `database` option is a path relative to the Home Assistant configuration directory and defaults to `home-assistant_v2.db`.
- Cleanup is disabled by default. Back up Recorder before your first cleanup. To enable deletion, set `enable_cleanup: true` and restart the app.

### MariaDB

Set `backend: mariadb` and enter the connection details for the database used by Recorder.

```yaml
backend: mariadb
mariadb_host: core-mariadb
mariadb_port: 3306
mariadb_database: homeassistant
mariadb_user: homeassistant
enable_cleanup: false
```

Enter the password in `mariadb_password` or use a `!secret` reference in YAML mode. Save and restart the app. Reports and previews require `SELECT` on `states`, `states_meta`, and `state_attributes`. Cleanup also requires `UPDATE` and `DELETE` on `states`. Tables must use InnoDB. The optional `mariadb_analysis_timeout` sets the read timeout in seconds for analyses and cleanup and defaults to 600. For a server with a trusted TLS certificate, set `mariadb_tls: true` and use the hostname on the certificate.

## Using the dashboard

Use **Analysis** for the form and results, **Entity inventory** to browse measurements, and **Operation history** to reopen saved jobs. Longer tables scroll within their own region.

**Database summary** shows the size of SQLite database files, including WAL and journal files when present, or the estimated MariaDB tables and indexes size. The entity view uses saved measurements for every entity in the inventory, independently of its filters. If the inventory is empty or contains unmeasured entities, the panel asks you to complete the analysis there. Find new entities and refresh measurements to include recent changes: the inventory might not include newly recorded entities, and measurements can be from different times. The panel shows the measurement date range and each entity's date. The total with sharing sums individual entity measurements, so attributes shared between entities can be counted more than once. Entity measurements cover state history: indexes, free space and long-term statistics are excluded. Switch the chart between measures: entities above 1% appear separately and the rest are grouped as **Other**. The summary reads the inventory without starting a new job or saving an operation history entry.

The dashboard uses the first supported language in your browser preferences and falls back to English. Choose **English** or **Polski** in the language selector to override it. The panel remembers the choice in browser storage when available.

- **Size report** counts entries and estimates size by entity. Logical size counts attributes for every entry. The size with sharing counts each shared attribute record once across the range. Estimates exclude database indexes, page overhead, and free space.
- **Variation and duplicate analysis** estimates the share of the selected history that can be removed. The numeric delta uses the entity’s units. The comparison uses the last retained state and requires identical stored attributes. Text states must match exactly. The first and last entries in the selected range are retained.
- **Remove a specific state** matches the entire value, including case and spaces. For both cleanup operations, select at least one entity. The two most recently written entries per entity are protected.
- Dates use the browser time zone. The start is inclusive and the end is exclusive. Leave both dates blank to include all available history.

Simplification and state removal previews show up to 100 consecutive entries around the first match, when one exists. The **Decision** column marks which entries will be kept or deleted.

After confirmation, the app uses the most recent cleanup plan, available for two hours after analysis and until the app restarts. It checks the planned rows and their relevant context. MariaDB commits batches of up to 2,000 deletions per transaction. Committed deletions remain in effect after cancellation or failure. Generate a fresh preview before continuing. Cleanup clears references to deleted Recorder rows and can affect the activity log. Long-term statistics are stored separately. Recorder manages orphaned shared attributes. The database can reuse freed space and its file size may stay the same.

Rechecking and deleting a large range can delay Recorder writes. Begin with one entity and a short range when working with a large database.

### Entity patterns

Enter a pattern such as `sensor.ble_rssi_*` in **Entity IDs**, then select **Expand patterns**. The dashboard replaces each pattern with matching Recorder entity IDs in a sorted list. `*` matches any number of characters and `?` matches one. You can mix patterns and exact IDs. Starting a report or preview also expands patterns. The resulting list is limited to 500 entities. **Purge entity history** requires exactly one entity after expansion.

## Operation history and cancellation

The dashboard saves size reports, duplicate analyses, state removal previews, and cleanup runs. History shows the scope, timing, result, or failure reason. **Remove from history** deletes the saved operation from the app’s data. History survives restarts. Generate a fresh preview to apply a cleanup shown in history.

While an operation runs, the dashboard shows its stage and elapsed time. **Cancel operation** is available before the transaction commits. On MariaDB the app terminates its own job session, which rolls back uncommitted changes. The app log records the job ID, stages, timings, and final status.

Enter one entity to find saved operations involving it. The list includes reports covering multiple entities if the entity appears in their results. Select **Show all operations** to return to the full history.

## Purging entity history

Choose **Purge entity history** and enter exactly one entity ID. Use **0** for all recorded state history or enter the number of recent days to retain. After preview and confirmation, the app submits `recorder.purge_entities` and Recorder runs it in the background against its active database. Make sure the dashboard reads that same database. The dashboard cannot cancel a submitted purge. The operation runs once, and Recorder continues collecting new data. Long-term statistics are stored separately.

Completed operations show their duration. For a Recorder purge, the panel shows the submission time. Use **Prepare a new deletion** in a saved entity purge to generate a new preview with the same entity and retention period. Later cleanup flags earlier results as **Possibly outdated** when the affected entities and time ranges may overlap.

## Entity inventory

- **Analyze full history** scans and saves one entity at a time. The dashboard shows progress and the current entity. Completed measurements remain available after cancellation.
- **Find new entities** adds newly discovered entities without scanning their history. **Analyze unmeasured entities** fills in the missing measurements.
- Search by entity ID, sort by entry count or size, or show only entities without measurements. Use the refresh button to repeat one measurement and the open button to put that entity in the report form for further analysis.

Each saved measurement shows entry count, logical size, size with shared attributes, and measurement time. The last completed measurement for each entity survives app restarts and reflects its full history at the time of measurement.

Use **Pause** next to the progress bar to finish the current measurement and pause before the next entity. **Continue analysis** resumes the same job. The pause survives a dashboard reload while the app keeps running.

The row’s refresh button remains available during a scan. It moves the entity to the front of the queue, immediately after the current measurement. If the scanner is idle, the measurement starts immediately. A manually paused scan waits for you to resume it.

The size button in each row shows the current mark. Choose one, two or three bars to mark the entity as small, medium or very large. Choose `?` to clear the saved mark. A calendar with a check indicates a linked schedule.

The icons above the table toggle each size category independently. Small entities are hidden by default. The funnel refreshes all entities matching the current search and filters, including those on later pages.

**Pause all schedules** holds automatic and queued runs until you select **Resume all schedules**. The pause survives restarts and keeps each schedule’s settings. Active jobs can finish, and manual cleanup requests wait in the queue. Previews remain available.

## Easy Mode

Easy Mode shows measurement coverage for known entities. Measuring missing entities also checks the Recorder catalog for new ones. Create, edit or manually run a schedule next to the largest entities. Operation history is available in its own tab and via a shortcut in Easy Mode.

The chart uses recorded history of the `repack_data_free_sensor` sensor. The reclaim estimate uses free pages in SQLite or metadata for MariaDB tables with individual InnoDB files. In MariaDB, reading that metadata requires the `PROCESS` privilege.

## Database maintenance

The **Maintenance** tab submits the built-in `recorder.purge` action with `repack: true`. Enable `enable_cleanup`, make a backup, and confirm the app points to Recorder’s active database. Entering a retention period removes older data across the entire database. Leaving it blank sends 365,000 days to retain existing Home Assistant history.

Each checked volume needs at least twice the estimated database size plus 512 MiB of free space. For SQLite the app checks the database volume directly. For MariaDB, configure `repack_data_free_sensor` and `repack_temp_free_sensor` with sensors that report free space on the actual MariaDB data and temporary volumes. Use bytes or a supported byte-based unit, such as GB or GiB. If both directories share one volume, the two settings can use the same sensor. If MariaDB uses multiple temporary volumes, use a sensor reporting the smallest available space. Unavailable readings, readings older than five minutes, or insufficient free space block repack.

The app checks space again just before submitting. Recorder executes the job in the background. Free space can change before the rebuild starts. [Disk space requirements](https://www.home-assistant.io/integrations/recorder/#disk-space-requirements) · [Recorder action](https://www.home-assistant.io/actions/recorder.purge/)

In **Maintenance**, select a single MariaDB table to run `OPTIMIZE TABLE` on that table. The space check uses the selected table’s size. The MariaDB account needs `SELECT` and `INSERT` privileges on the target table.

## Schedules and direct cleanup

In **Schedules**, choose a single entity and either simplify with a delta or purge its history with a retention period. For simplification, the period excludes recent days. Use **Deduplicate all history** to skip that limit on subsequent runs or **Deduplicate all history now** to skip it once without changing the schedule. Both use the configured delta and optional extra state. These options are available only for simplification. Schedules can run once, daily, weekly or monthly and retain their selected time zone. They skip months without the selected day and nonexistent local times during clock changes.

**Run now** starts a cleanup even when its schedule is paused. **Pause** stops future automatic runs. **Cancel operation** stops work controlled by the add-on. Purges already queued with Recorder continue in the background. The add-on persists the queue and starts one job at a time in due order. For repeated requests, choose to skip new requests, keep one waiting run (the default), or queue every run including missed times after downtime. Pausing, deleting, or editing a schedule clears its waiting runs. Jobs handed off to Recorder continue under Home Assistant’s own execution rules. Operation history displays the schedule name. **Test without deleting** runs a read-only preview with the schedule settings and saves the result in operation history. The next scheduled time stays the same.

Set the sample to 1–1,000 entries. The chart is available for a single entity with at least two numeric values in the sample. Simplification can additionally remove an exact state, with up to 30 non-numeric states listed in the preview. **Clean up now** selects and removes candidates immediately after confirmation.
