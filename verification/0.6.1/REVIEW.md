# 0.6.1-preview review

Local branch: `release/0.6.1-preview`.
Base: merged main `30928afc88ec85748d25a3f930e2fdf6c31d7616` (PR 1).
No push, release, tag, or history rewrite. Changes are uncommitted for review.
The existing 0.6.0 install archive was not rebuilt: this delivery is a source patch.
README links explicitly identify that archive as the last published 0.6.0 package.

## Changes

- Opening rescans hardware and displays current Nuke values, with a local `as of HH:MM` timestamp. No implicit recommendation draft on open.
- Native float precision is preserved behind the rounded display until that field is edited. Existing `equivalent()` tolerance distinguishes real changes from float noise. Unapplied Nuke changes and unsaved preset edits have separate messages.
- Recommended is the sole built-in. It cannot be renamed/deleted/overwritten; Save asks for a unique custom name. Auto works only on Recommended. Custom presets retain drafts and are saved in the existing tool store. Selection persists separately from applying Nuke values.
- Migration preserves saved legacy built-in values, worker measurements/confirmation, and selection. Collision-safe `My <old name> (migrated)` names are used; schema remains 1. A migration marker prevents repeated migration. An older custom preset named Recommended is also preserved under a migrated name.
- All requested recommendation factors are in `tuning.py`. Threads use floor(0.95 × usable logical CPUs), minimum 1. RAM caches are solved together, disk uses 95% of the combined allowance split 75/25, and GPU starts at Blink 40% with texture floor(95% of its remaining allowance). Values are rounded down. Additional headroom scales baseline values down, without reallocating released capacity to another cache.
- If both independent RAM percentages are writable, x=f(pool-y), y=f(pool-x), so each baseline is f×pool/(1+f). Pool excludes OS/processing reserves and workers. If timeline is unmapped, its existing/default 5% reserve remains. This avoids independently spending the same RAM twice.
- GPU reserve is max(20% of VRAM, 2 GiB); unknown capacity preserves values. Independent blocked groups and all existing safety checks remain.
- Worker ceiling uses total RAM and reserves, never free-at-scan RAM. Insufficient free RAM produces the separate `Only X GB free right now` warning. Unconfirmed worker estimates still restrict proposals and allowed count to one. Frame Server enablement is not automatically changed.
- Undo auto removed. Every backend Apply records all mapped tool settings, version, Nuke version and actual local time BEFORE native/external setting writes. Backup failure prevents mutation. Second-stamped filenames are unique even for repeated same-second applies; collisions advance the filename by one second while payload/display retain the actual time.
- Restore lists dated JSON backups newest first, previews Before/After, then explicitly confirms a table and warnings. Restores write only mapped keys, including the selected backup's persistent thread setting. Hardware capacity violations become warnings on Restore; normal Apply still blocks. Invalid types, unavailable native controls, filesystem conflicts and failed native writes remain errors. No full preferences.nk is restored. Legacy whole-file backup folders are retained/pruned, not presented as invented key-level backups.
- Retention keeps 20 new setting JSONs and 20 recognized legacy backup folders, separately. Unrecognized entries, symlinks, Windows reparse points/junctions, and subtrees containing links are not deleted or traversed. Same-second collision and symlink/junction regressions are tested.
- Hardware limits say `Safe maximum for this computer`; timeout/playback/paint say `Allowed range`. Out-of-range typed values stay visible for validation. No new application-range spinbox clamping is assumed.
- Corrected the existing disk warning to compare decimal-GB cache values with converted free GiB. Its numerical safety limit is unchanged.

## Validation and limits of evidence

Command (from repository root):

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=/tmp/npa-qt python -m unittest discover -s tests -v
```

Final full output is `tests-full.txt`: **152 tests, all passed, no skips**.

- Main capacity sweep seed 20261115: 46,782 unique hardware scenarios × one Recommended preset × two headroom values (0, 50) = 93,564 cases; confirmed/unconfirmed worker variants = 187,128 checks. Both Auto and built-in load are compared within each case, not double-counted.
- Blocked unique scenario/headroom counts: RAM 1,470; GPU 2,034; disk 31,346; all-groups 0. Counts overlap. The independent tiny-system all-groups test remains.
- Restore sweep seed 51217: 512 pairs, 207 above RAM / 305 within RAM. Confirmation and exact restored values remain checked.
- Unknown-capacity sweep seed 71517: 4,096 cases; no increases.
- Extra factor sweep seed 6101: 320 hardware cases × factors (0.5, 0.95, 1) × headroom (0, 12.5, 25, 50) = 3,840 checks, including independent RAM arithmetic and monotonic reductions.
- 6/8/24 GiB cards and unknown VRAM have exact formula/boundary tests. The original GPU sweep oracle was strengthened from 80% to the new max(20%, 2 GiB) reserve.
- Python 3.7 grammar validation runs in the suite. Actual test interpreter: Python 3.12.14 (see environment.txt). Qt: PySide6 6.8.3 only. **PySide2 / Nuke 15 was not tested here. No licensed Nuke runtime was used; 0.6.1 is not yet native-tested.**
- The [Foundry 15.1 Preferences reference](https://learn.foundry.com/nuke/15.1/content/misc/available_preferences_studio.html) documents Blink's 40% baseline, cache shares and timeout semantics. It does not establish hard clamping of typed timeout/playback/paint values. No such native clamp is claimed. Existing catalogue ranges (timeout 1–120, shares 1–100) remain tool-supported validation ranges, not certified native bounds. The former additional 10-minute planning ceiling is removed. Native write/readback checks still reject a clamp rather than reporting false success.
- Screenshots are actual offscreen QWidget.grab() output with synthetic workstation data. They are not screenshots of a licensed Nuke session. `capture.py` reproduces Home, Restore and migrated preset list. Fusion test theme is used; Nuke supplies the runtime theme.
- The full output retains the expected PySide6 exec_ deprecation and offscreen platform notices; these are not test failures.

## Existing tests changed — exhaustive list

No existing test method was deleted. Assertions of safety/rollback, native mappings, privacy, confirmation and no-native-write behavior remain. New product rules necessarily replace the old preset policy's exact numeric expectations; these replacements are identified below rather than described as unchanged tests.

### tests/test_core.py

- `PolicyTests.test_budgets_not_maxima`: replace Shared's old disk allowance with the requested 95% decimal-GB combined allowance. CPU remains below all CPUs and RAM remains below original values.

### tests/test_presets.py

- `PresetTests.test_all_three_editable_persisted_independently`: three named custom presets replace three editable built-ins; independent overwrite/persistence checks remain.
- `PresetTests.test_defaults_and_user_snapshot`: one protected Recommended with 15 of 16 threads replaces Shared/Comp focused; explicit custom snapshot retains equality check.
- `PresetTests.test_external_edit_rejected`: use a custom name; conflict rejection remains unchanged.
- `PresetTests.test_invalid_and_unknown_values`: use a custom name; all invalid-number rejection assertions remain.
- `PresetTests.test_missing_mapping_is_not_added`: use a custom name; unsupported key stays excluded.
- `BudgetTests.test_focused_exposes_all_cpu_on_small_and_large_systems`: Recommended uses floor(95% × CPUs), min 1, instead of 100% of CPUs.
- `BudgetTests.test_joint_cache_and_noncache_reserves`: name changes to Recommended only; arithmetic assertion unchanged.
- `BudgetTests.test_focused_does_not_max_out_blink`: retain 40% Blink, replace old 128-MB quantization with exact floor(95% × texture ceiling).
- `BudgetTests.test_disk_budgets_scale_and_leave_reserve`: replace old 80% policy with requested 95% and explicit GiB-to-GB conversion; reserve still subtracted.
- `BudgetTests.test_unknown_worker_cost_does_not_guess_process_count`: name changes to Recommended only; one-worker assertion unchanged.

### tests/test_safety_invariants.py

- `InvariantSweepTests.test_full_capacity_sweep_presets_and_auto`: replace two removed preset names with one Recommended and headroom 0/50. Same hardware sweep, seeds, count assertions and confirmed/unconfirmed variants remain.
- `InvariantSweepTests.assert_safe` (helper): GPU assertion becomes stricter for small cards, requiring max(20%, 2 GiB) reserve. No other arithmetic oracle is weakened.

### tests/test_ui_qt.py

- `QtPanelTests.test_edit_save_reopen_all_profiles_without_native_write`: create three custom names using New, retain persistence and no-native-write checks.
- `QtPanelTests.test_switch_retains_unsaved_drafts`: switch between two custom presets; additionally assert unsaved status survives switching.
- `QtPanelTests.test_deferred_apply_then_restore`: explicitly Auto before Apply because open no longer stages recommendations; accept the new selection/table confirmation dialogs. Deferred write and exact original threads still checked.
- `QtPanelTests.test_cancel_save_confirmation_no_changes`: explicitly Auto before testing cancelled Apply; no write assertions unchanged.
- `QtPanelTests.test_busy_execution_still_blocks_write`: explicitly Auto before testing render guard; no write assertions unchanged.
- `QtPanelTests.test_double_apply_is_single_save`: explicitly Auto; one backend Apply assertion unchanged.
- `QtPanelTests.test_user_auto_disabled_and_focused_full_threads`: custom profile disables Auto; Recommended produces 15 of 16 threads.
- `QtPanelTests.test_diagnostic_dialog_is_save_mode_with_json_suffix`: version expectation 0.6.1-preview only.
- `QtPanelTests.test_hardware_readonly_precise_and_auto_no_confirmation`: expected threads now 15; removed Undo auto replaced by absence assertion and Cancel/no native write check.
- `QtPanelTests.test_worker_confirmation_requires_edit_and_survives_save`: save Recommended to a new named custom profile; explicit-edit confirmation persistence still checked.
- `QtPanelTests.test_switch_cannot_confirm_default_or_borrow_another_profile`: two custom profiles replace removed built-ins; confirmation isolation assertions unchanged.
- `QtPanelTests.test_restore_over_limit_uses_existing_confirmation_flow`: mocks new table confirmation instead of nuke.ask; rejected restore stays unchanged and accepted restore returns to 90%, with numeric RAM warnings verified.

### tests/test_v040.py

- `LimitsTests.test_worker_estimate_and_available_memory`: zero free RAM no longer changes total-capacity worker limit (4); a new dedicated test verifies free-RAM warnings separately.
- `CustomPresetTests.test_many_unicode_profiles_roundtrip_and_rename_delete`: total count 36 = 35 custom + one built-in, rather than 38. Persistence/delete assertions unchanged.
- `CustomPresetTests.test_delete_keeps_unsaved_builtin_default`: use Recommended and 15 threads; deleting a custom profile still does not save a built-in override.
- `CustomPresetTests.test_conflict_and_builtin_protection`: Recommended replaces removed protected names; conflict/invalid-name protections remain.

Existing method names were kept where possible so prior test identifiers remain traceable. Legacy policy mode strings are accepted by the backend for older callers; the UI exposes only Recommended and saved custom profiles.

## Delivery patch check

Patch applied cleanly to merged main 30928af; 21 changed/new files match byte-for-byte; Python 3.7 grammar checks pass.
Patch SHA256: 0329ce612d583d1933bf99f408219a2cbc143248a81d9c0b9c8fd050ea7e06fe

The patch contains source, tests and documentation. Full logs, screenshots and this review are separate delivery files in verification/0.6.1.
