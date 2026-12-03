# 0.6.1 refinement review
Version unchanged; branch release/0.6.1-preview; no push or commit.

The requested factor, wording, cache-note and status edits were already present in the local files at the beginning of this session. They were retained and verified. This session corrected the status comparison to use the current Nuke GPU and cache path, rather than draft fields, and added an isolation regression test.

Patch bases:
- against-current-local-state.patch: exact incremental changes this session.
- refinements-from-delivered-0.6.1.patch: all refinements relative to the previously delivered 0.6.1 ZIP. Do not apply both patches.

155 tests passed, zero failures/skips. Full output in tests-full.txt.
PySide6 6.8.3 offscreen only. PySide2 and native Nuke not tested.
Python 3.7 syntax parsing passed.
Screenshots use synthetic hardware and Fusion style, not native Nuke.

Existing test changes relative to delivered ZIP:
CPU expectations changed from 95% to all usable logical CPUs; texture expectations changed to the full safe ceiling; playback/paint expectations changed to 100%; worker label assertions changed to the requested wording. The single-factor sweep now patches four independent factors and retains its cases. The exact_95_percent_rules test was renamed exact_resource_factors_and_shared_ram_solution; its RAM and disk arithmetic checks remain. GPU reserve and RAM/disk invariants remain intact. The invariant oracle additionally checks exact thread/texture/share recommendations. No safety tests were removed.

Exact affected existing test names:
tests/test_core.py::test_budgets_not_maxima
tests/test_presets.py::test_defaults_and_user_snapshot
tests/test_presets.py::test_focused_exposes_all_cpu_on_small_and_large_systems
tests/test_presets.py::test_focused_does_not_max_out_blink
tests/test_ui_qt.py::test_user_auto_disabled_and_focused_full_threads
tests/test_ui_qt.py::test_hardware_readonly_precise_and_auto_no_confirmation
tests/test_ui_qt.py::test_worker_confirmation_requires_edit_and_survives_save
tests/test_ui_qt.py::test_recommended_recalculates_and_headroom_scales
tests/test_v040.py::test_delete_keeps_unsaved_builtin_default
tests/test_v061.py::test_exact_95_percent_rules_and_shared_ram_solution (renamed)
tests/test_v061.py::test_small_and_large_vram_floor_and_unknown
tests/test_v061.py::test_headroom_and_factor_sweep
tests/test_v061.py::test_protected_recalculation_custom_selection_and_delete
