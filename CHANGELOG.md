# Changelog

## 0.6.2-preview — UI clarity pass

- Plain-language limit messages, field explanations and clearer tooltips.
- Pending changes and Apply/Restore confirmations use tables; related warnings are grouped with expandable details.
- Long GPU names shorten visually, with full tooltips; unknown memory is explained.
- Safety calculations and storage behavior unchanged.

## 0.6.1-preview

- Fixed install download links to main and updated compatibility wording with the author’s Nuke 17.1 smoke test.

- One recalculated Recommended preset; saved legacy profiles migrate to custom profiles.
- Separate unapplied changes from unsaved presets, with float-noise tolerance.
- Recommended uses all usable threads and the full texture ceiling at 40% Blink before extra headroom; RAM and disk factors stay at 95%. Playback and paint overlap at 100% each. GPU reserve is the greater of 20% or 2 GiB.
- Timestamped setting backups before writes, confirmed key-level restore, and bounded retention.
- Total-RAM worker limits with a separate current-free-memory warning; fresh timestamped hardware scans.
- Preferences ranges and hardware-derived limits have distinct labels.

# 0.6.0-preview

- Shared memory checks account for comp cache, timeline, system reserves and Frame Server workers together. Extra workers require a user-confirmed memory estimate.
- Restore warns and asks for confirmation before returning to over-limit settings. Auto keeps useful CPU, RAM and GPU suggestions when another resource group cannot fit. Startup and hardware detection use the same available CPU count.
- Shared support diagnostics redact identities and folder paths, remove GPU UUIDs and omit the full Preferences list by default.

Author testing covers UI launch and Preferences saving on Windows Nuke 15.1 and 17.1. Other versions are untested. No performance improvement is claimed.
