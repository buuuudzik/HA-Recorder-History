# Home Assistant Apps

[Polski](README.pl.md)

## Recorder History

Home Assistant’s Recorder keeps the history behind your dashboards. The more you record, the faster that history grows and the harder it gets to see what’s taking up space. **Recorder History helps you decide what’s worth keeping, how long to keep it, and how much space you can reclaim.**

See which entities use the most space, preview deduplication at a threshold you choose, and schedule cleanup with different rules for recent and older data. The dashboard supports SQLite and MariaDB on Home Assistant OS (amd64 and aarch64).

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fbuuuudzik%2FHA-Recorder-History)

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/buuuudzik)

### Demo

<details>
<summary>Watch the Recorder History demo (GIF, 19 MB)</summary>

![Animated demo of the Recorder History dashboard](docs/media/recorder-history-demo.gif)

</details>

### Quick start

The screenshots below use example data.

1. **Measure history.** In **Guide**, select **Analyze all entities**. On later visits, use **Find and measure missing entities** to extend the inventory, or **Refresh all** if measurements are old.

   ![Guide showing measurement coverage, the largest entities, and today's free disk space](docs/media/easy-mode.png)

2. **Choose an entity to clean up.** In **Entity inventory**, sort by **Logical size** or **Entries**. Use the calendar with a plus to create a schedule or the checked calendar to edit one. The play button offers the available run modes.

   ![Entity inventory with a schedule's run modes open](docs/media/entity-inventory.png)

3. **Review the effect before running a cleanup.** In the schedule editor, set the delta and how many days to retain. The sample charts compare the original values in gray with the values retained after cleanup in red. Use **Test without deleting** in **Schedules** to preview the effect on actual history. When you are ready, run the appropriate mode and check **Operation history**.

   ![Schedule editor comparing original and retained sample readings for two yearly deltas](docs/media/schedule-preview.png)

4. **Reclaim disk space after cleanup.** In **Guide**, select **Recalculate estimate**. If there is space to reclaim, open **Maintenance**, check the available disk space, and choose the appropriate optimization.

### Install from the app store

1. Copy this repository’s URL.
2. In Home Assistant, open **Settings → Apps → Install app**. Open **Repositories** from the store menu, paste the URL, and select **Add**.
3. Under **Home Assistant Apps**, install and start **Recorder History**. Enable **Show in sidebar** to pin the dashboard.

Supervisor builds the image on your device during installation. Cleanup is disabled by default. Back up the Recorder database before enabling it.

### Update a local installation

1. Copy the current `recorder_history` folder from this repository over the existing app folder on your Home Assistant device. Use the `local_apps` Samba share or `/local_apps/recorder_history` in Terminal & SSH. Older installations may use `/addons/recorder_history`. Check that `config.yaml` is directly inside the app folder.
2. Open the Home Assistant app store and select **Check for updates** from the menu.
3. Open the local **Recorder History** app. Select **Update** if the version is newer, or **Rebuild** from the app menu if the version is the same. You can also rebuild from Terminal & SSH.

   ```sh
   ha apps rebuild --force local_recorder_history
   ```

4. Check the installed version. Start the app if needed and open the dashboard.

Updating in place preserves the configuration and saved operation history. [Home Assistant local testing guide](https://contributors.home-assistant.io/apps/guides/testing/#a-real-device)

[Configuration, usage, and local installation](recorder_history/DOCS.md)
