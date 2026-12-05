# Nuke Performance Assistant

**English** · [فارسی](START_HERE_FA.md)

Configure Nuke for the workstation you’re using. Performance Assistant reads your CPU, RAM, GPU memory and free cache space, then shows the proposed changes alongside Nuke’s current settings. Everything runs locally.

**0.6.2-preview** · Maintainer: Omid Dabirsiaghi · [Install ZIP](https://github.com/omiddabir/performance-assistant-for-nuke/raw/refs/heads/main/archives/Nuke_Performance_Assistant_v0.6.2_preview.zip)

## Install

1. Close Nuke and extract the ZIP. Copy the entire **nuke-performance-assistant** folder into your user **.nuke** directory. On Windows this is usually `%USERPROFILE%\.nuke`.
2. Add the following lines once to **.nuke/init.py**. Create that file if it does not exist.

```python
import nuke
nuke.pluginAddPath('./nuke-performance-assistant')
```

3. Keep the included **init.py** and **menu.py** inside the plugin folder. Restart Nuke and open **Tools → Performance Assistant**.

To update an existing installation, close Nuke and replace the plugin folder. Your saved presets live separately.

## Choose a preset

- **Recommended** recalculates suggestions from the detected computer. It cannot be renamed, deleted or overwritten.
- **New / Save preset / Manage** create, save, rename and delete your own local presets. Saving Recommended asks for a new name.
- Previously saved Shared, Comp focused and User preset profiles migrate to **My <old name> (migrated)**, keeping their values.

The dialog scans on opening and displays Nuke's current values. Choose **Auto configure** in Recommended to prepare suggestions, or select a custom preset to load it. **Leave free for other programs (%)** reduces Recommended CPU, memory and disk suggestions; it does not reserve resources in the operating system. Auto configure never applies settings.

**Apply** saves to Nuke; **Save preset** saves your profile separately. **Restore** lets you choose a dated copy and compare values before confirmation. The tool keeps the newest 20 setting copies and 20 older whole-file backup folders in its own storage; Restore changes only mapped settings. Stop active renders before applying and restart Nuke if prompted.

At zero extra headroom, Recommended uses all usable logical CPUs and the whole MiB texture ceiling at 40% Blink. Joint RAM cache targets and the shared disk budget use 95% of their limits; disk is split 75/25. Extra headroom reduces threads, texture, RAM cache and disk; Blink stays at 40%. Playback and paint each use up to 100% of the same comp cache, without another RAM allocation. GPU planning leaves at least 20% or 2 GiB for other use. These are estimates, not measured optimal settings. Worker RAM must be confirmed before allowing multiple workers. Insufficient free RAM now is a separate warning, not a change to the computer's capacity.

0.6.2-preview adds a pending-changes table, clearer limit explanations and table confirmations for Apply and Restore.

## Compatibility and feedback

Nuke 17.1 (Windows): 0.6.2-preview tested by the author: UI, Auto configure, Apply, Restore and confirmation dialogs. Automated widget tests use PySide6 only; PySide2 is untested.

Nuke 17.1 (Windows): 0.6.1-preview tested by the author: UI launches, Auto configure, Apply and Restore. Nuke 15.1 (Windows): earlier previews only; UI launches and settings save into Preferences. All other versions: Untested. Nuke 13 support is not claimed. No performance improvement is claimed. The independent timeline playback cache is configured in Nuke Preferences on builds without a verified mapping.

Diagnostics redact user and computer names, identifying folder paths and GPU UUIDs, and omit the full Preferences list. Hardware models, OS, Nuke version and setting values remain included. See the [compatibility notes](docs/COMPATIBILITY.md) and [MIT license](LICENSE).
