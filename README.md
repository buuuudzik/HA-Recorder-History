# Home Assistant Apps

[Polski](README.pl.md)

## Recorder History

Recorder History adds a Home Assistant OS dashboard for measuring entity history and attributes, finding duplicate readings, scheduling cleanup, and reclaiming disk space. It supports SQLite and MariaDB on amd64 and aarch64.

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
