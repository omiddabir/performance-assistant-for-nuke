# Implementation research

Reviewed 2026-11-05. Primary Foundry sources are listed below. No third-party plugin code was copied.

- [PySide transition in Nuke 16+](https://support.foundry.com/hc/en-us/articles/25604028087570-Q100715-How-to-address-Python-PySide-issues-in-Nuke-16): motivates using Nuke's native PythonPanel controls instead of direct Qt imports.
- [Python environment and panel basics](https://learn.foundry.com/nuke/developers/latest/pythondevguide/basics.html): documents mutable `nuke.env['threads']`, environment inspection, native controls and PythonPanel dialogs.
- [Thread-limit guidance](https://support.foundry.com/hc/en-us/articles/208462129-Q100117-Limiting-threads-in-Nuke-with-the-m-flag): explains launch-time thread limits and why maximum thread counts are not always best. The startup hook respects explicit launch arguments.
- [Preferences reference](https://learn.foundry.com/nuke/content/misc/available_preferences_studio.html): distinguishes compute-related settings, independent Frame Server processes, GPU caches, RAM/disk caches, and restart-sensitive controls. Comp caching does not bound all memory used by a process. Comp playback/paint are subordinate limits rather than additional full RAM pools. Numeric policies in this project are our heuristics, not values prescribed by this page.
- [Saving preferences](https://modosdk.foundry.com/nuke/content/getting_started/using_interface/nuke_studio_environments.html): describes the versioned preference file under the user `.nuke` directory.
- [Node Python API](https://learn.foundry.com/nuke/developers/latest/pythondevguide/_autosummary/nuke.Node.html): provides preference-node knob access and serialization. The preview serializes the live preference node using Nuke's own API; native reload testing is still required.
- [Startup scripts](https://support.foundry.com/hc/en-us/articles/360003811839-Q100490-What-are-the-init-py-and-menu-py-startup-script-files): supports separation of early initialization from GUI menu registration.

Unresolved empirical questions: exact knob labels/types/units across maintenance builds; preference reload ordering with studio startup scripts; actual worker pool initialization; rendering performance; Windows/macOS hardware probes. These are explicitly represented in the acceptance checklist rather than inferred from unit tests.


## 0.2.0 event-loop correction (2026-11-06)

The render guard can report execution inside a PyScript callback. It is not a sufficient render-only test in that context. Apply/Restore now leave that callback via a single-shot Qt timer, then use the existing guard. Qt documents zero-delay timers on the event loop: https://doc.qt.io/qt-6/qtimer.html . Foundry documents the PySide2-to-PySide6 change: https://support.foundry.com/hc/en-us/articles/360002448139-Q100465-How-to-load-plugins-for-different-versions-of-Nuke . Native confirmation of the deferred fix is pending.


## 0.3.0 research

Foundry Preferences explicitly describes comp cache as a cache limit and comp playback/paint as overlapping sub-limits. The same document states Blink 40% is preferred in most cases and larger values may slow processing. Therefore Comp focused exposes all compute threads without maximizing every cache. Frame Server processes have independent memory costs and require a restart after count changes. Enablement and timeout have observed native knob IDs. No source proving the worker-count key was found; the release leaves it unavailable and exports read-only candidates for review.

Sources: https://learn.foundry.com/nuke/content/misc/available_preferences_studio.html ; https://learn.foundry.com/nuke/current/content/comp_environment/rendering/frame_server_renders.html ; https://learn.foundry.com/nuke/developers/latest/HieroPythonDevGuide/api/api_core.html

## 0.4.0 evidence

The adapter checks the following FnNsFrameServer mapping:
workerCount creates hiero.core.ApplicationSettings and reads
`int(settings.value("frameserver/workercount"))`. The adapter requires this same
source evidence at runtime. The official core API documents setValue as
saving application settings, stringifying numeric values:
https://learn.foundry.com/nuke/developers/latest/HieroPythonDevGuide/_modules/hiero/core.html

Worker restarts and distinctions from export limits:
https://learn.foundry.com/nuke/current/content/comp_environment/rendering/frame_server_renders.html

Focus/export key names have not been confirmed. They remain untouched rather
than interpreting UI labels as ApplicationSettings keys. Dynamic ceilings and
per-worker estimates are plugin planning policies, not Foundry-certified maxima.


## 0.5.0 CPU and playback distinction

The Foundry developer guide explicitly documents threads as writable and as the
number of threads spawned when rendering:
https://learn.foundry.com/nuke/developers/105/pythondevguide/basics.html
Playback cache size is the independent timeline Viewer cache, unlike comp playback:
https://learn.foundry.com/nuke/content/misc/available_preferences_studio.html
No authoritative read/write mapping for that timeline setting was found. This
release extends read-only diagnostics and does not invent one.


## 0.6.1 range and policy review

Reviewed 2026-11-17 against the [Foundry Preferences reference](https://learn.foundry.com/nuke/content/misc/available_preferences_studio.html).
Blink's 40% baseline is documented. The page describes playback/paint as shares of
comp cache, and frame timeout as minutes; it does not establish hard typed-value
clamping for these controls. The panel leaves out-of-range typed values visible, checks the
existing catalogue ranges on Apply, and retains the native write/readback rejection
check. The existing catalogue supports timeout 1–120 minutes and playback/paint
1–100 percent; these are tool-supported Preferences ranges, not certified native
hard bounds. The former additional 10-minute planning ceiling is removed.

Recommended policy factors live in tuning.py. For two writable RAM cache peers,
both solve x = f*(pool-y), y = f*(pool-x), giving x=y=f*pool/(1+f), before the
other-programs reduction. Here pool excludes OS/processing reserves and configured
workers. If timeline is not mapped, its existing/default 5% allowance remains.
This simultaneous solution avoids calculating independent competing ceilings.
Headroom scales the baseline down without spending memory released by another
scaled cache. Small-card VRAM reserve is max(20% of VRAM, 2 GiB).
