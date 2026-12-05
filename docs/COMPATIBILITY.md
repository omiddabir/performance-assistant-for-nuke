# 0.6.2-preview compatibility

Nuke 17.1 (Windows): 0.6.2-preview tested by the author: UI, Auto configure, Apply, Restore and confirmation dialogs.

Nuke 17.1 (Windows): 0.6.1-preview tested by the author: UI launches, Auto configure, Apply and Restore.

| Nuke version | Author testing |
| --- | --- |
| 15.1 (Windows) | Earlier previews only: UI launches; settings save into Preferences |
| 17.1 (Windows) | 0.6.2-preview: UI, Auto configure, Apply, Restore and confirmation dialogs |
| All other versions | Untested |

No Nuke 13 support is claimed. No performance improvement is claimed.
The implementation retains existing version guards; those guards do not certify support.
Automated tests simulate Nuke APIs. Offscreen widget tests use PySide6 only; PySide2 was not tested.
Hardware detection, GPU memory information and exposed controls vary by system.
Independent timeline playback cache and some Frame Server controls have no verified mapping.
Suggestions are estimates; measure worker memory on representative shots.
Stop renders before Apply. GPU and worker changes may require restarting Nuke.
Confirmed Restore can return settings exceeding the current computer's RAM capacity after warning.
Diagnostics are redacted by default but retain hardware models, OS, Nuke version and values.
