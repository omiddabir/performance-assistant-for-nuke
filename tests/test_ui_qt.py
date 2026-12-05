"""Real Qt widgets with simulated Nuke backend; not native Nuke certification."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
import tempfile
import importlib
import unittest
from unittest.mock import patch
from test_core import FakeNuke, hardware
try:
    from PySide6 import QtWidgets
except ImportError:
    QtWidgets = None

@unittest.skipIf(QtWidgets is None, 'Optional Qt test runtime is not installed')
class QtPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.nuke = FakeNuke(); self.messages = []
        self.nuke.message = self.messages.append; self.nuke.ask = lambda s: True
        self.mods = patch.dict(sys.modules, {'nuke': self.nuke}); self.mods.start(); self.addCleanup(self.mods.stop)
        self.env = patch.dict(os.environ, {'NPA_NUKE_DIR': self.tmp.name}); self.env.start(); self.addCleanup(self.env.stop)
        sys.modules.pop('nuke_performance_assistant.ui', None)
        self.ui = importlib.import_module('nuke_performance_assistant.ui')
        h = hardware(); h.update(os='Windows', cpu='Test CPU', physical_cores=8, warnings=[])
        with patch.object(self.ui, 'detect', return_value=h): self.panel = self.ui.AssistantPanel()
        self.addCleanup(self.panel.deleteLater)
        confirmation = patch.object(self.ui, 'confirm_apply', side_effect=lambda *args: self.nuke.ask('Confirm apply'))
        confirmation.start(); self.addCleanup(confirmation.stop)
    def drain(self): self.app.processEvents()
    def test_compact_tabs_footer_and_tooltips(self):
        self.assertEqual([self.panel.tabs.tabText(i) for i in range(self.panel.tabs.count())], ['Home','CPU','GPU','Cache','Frame Server'])
        self.assertFalse(hasattr(self.panel, 'locks'))
        for field in self.panel.fields.values(): self.assertTrue(field.toolTip())
        self.assertFalse(hasattr(self.panel, 'cpu_input'))
        self.assertIn('GiB', self.panel.hardware_labels['ram'].text())
    def test_edit_save_reopen_all_profiles_without_native_write(self):
        for name, count in [('Shot A', 7), ('Shot B', 14), ('Shot C', 5)]:
            self.panel.fields['threads'].setValue(count)
            with patch.object(self.ui.QtWidgets.QInputDialog, 'getText', return_value=(name, True)):
                self.panel._new_preset()
        from nuke_performance_assistant.presets import Presets
        profiles = Presets(self.panel.control.store.folder)
        for name, count in [('Shot A', 7), ('Shot B', 14), ('Shot C', 5)]:
            self.assertEqual(profiles.profiles[name]['threads'], count)
        self.assertFalse(self.panel.control.store.native.exists())
    def test_switch_retains_unsaved_drafts(self):
        for name in ('Shot A', 'Shot B'):
            self.panel.presets.save(name, {'threads': 8})
            self.panel.mode.addItem(name)
        self.panel.mode.setCurrentText('Shot A')
        self.panel.fields['threads'].setValue(7)
        self.panel.mode.setCurrentText('Shot B')
        self.panel.mode.setCurrentText('Shot A')
        self.assertEqual(self.panel.fields['threads'].value(), 7)
        self.assertIn('Preset not saved.', self.panel.status.text())
    def test_deferred_apply_then_restore(self):
        self.panel._auto()
        self.nuke.executing = lambda: True
        self.panel._apply()
        self.assertFalse(self.panel.control.store.native.exists())
        self.nuke.executing = lambda: False
        self.drain()
        self.assertTrue(self.panel.control.store.native.exists(), self.messages)
        with patch.object(self.ui.RestoreDialog, 'exec_', return_value=self.ui.QtWidgets.QDialog.Accepted), patch.object(self.ui, 'confirm_restore', return_value=True):
            self.panel._restore(); self.drain()
        self.assertEqual(self.nuke.env['threads'], 16)
    def test_cancel_save_confirmation_no_changes(self):
        self.panel._auto()
        self.nuke.ask = lambda s: False
        self.panel._apply(); self.drain()
        self.assertFalse(self.panel.control.store.native.exists())
        self.assertTrue(self.panel.isEnabled())
    def test_busy_execution_still_blocks_write(self):
        self.panel._auto()
        self.nuke.executing = lambda: True
        self.panel._apply(); self.drain()
        self.assertFalse(self.panel.control.store.native.exists())
        self.assertIn('rendering', self.messages[-1])
    def test_double_apply_is_single_save(self):
        self.panel._auto()
        with patch.object(self.panel.control, 'apply', wraps=self.panel.control.apply) as apply:
            self.panel._apply(); self.panel._apply(); self.drain()
            self.assertEqual(apply.call_count, 1)
    def test_user_auto_disabled_and_focused_full_threads(self):
        self.panel.presets.save('Shot', self.panel._values())
        self.panel.mode.addItem('Shot')
        self.panel.mode.setCurrentText('Shot')
        self.assertFalse(self.panel.auto.isEnabled())
        self.panel.mode.setCurrentText('Recommended')
        self.panel.fields['threads'].setValue(5)
        self.panel._auto()
        self.assertEqual(self.panel.fields['threads'].value(), 16)

    def test_diagnostic_dialog_is_save_mode_with_json_suffix(self):
        from unittest.mock import MagicMock
        import json
        from pathlib import Path
        target = Path(self.tmp.name) / 'diagnostic.json'
        dialog = MagicMock()
        dialog.exec_.return_value = self.ui.QtWidgets.QDialog.Accepted
        dialog.selectedFiles.return_value = [str(target)]
        cls = self.ui.QtWidgets.QFileDialog
        with patch.object(self.ui.QtWidgets, 'QFileDialog', return_value=dialog) as factory:
            factory.AcceptSave, factory.AnyFile = cls.AcceptSave, cls.AnyFile
            self.panel._export()
        dialog.setAcceptMode.assert_called_once_with(cls.AcceptSave)
        dialog.setDefaultSuffix.assert_called_once_with('json')
        self.assertEqual(json.loads(target.read_text())['tool'], '0.6.2-preview')
        self.assertFalse(self.panel.control.store.native.exists())

    def test_diagnostic_cancel_does_not_write(self):
        from unittest.mock import MagicMock
        from pathlib import Path
        target = Path(self.tmp.name) / 'diagnostic.json'
        dialog = MagicMock(); dialog.exec_.return_value = self.ui.QtWidgets.QDialog.Rejected
        dialog.selectedFiles.return_value = [str(target)]
        with patch.object(self.ui.QtWidgets, 'QFileDialog', return_value=dialog):
            self.panel._export()
        self.assertFalse(target.exists())

    def test_custom_profile_create_rename_delete_and_estimate(self):
        from nuke_performance_assistant.presets import Presets
        self.panel.worker_ram.setValue(12)
        with patch.object(self.ui.QtWidgets.QInputDialog, 'getText', return_value=('My comp', True)):
            self.panel._new_preset()
        self.assertEqual(self.panel.current_name, 'My comp')
        self.assertFalse(self.panel.auto.isEnabled())
        self.assertEqual(Presets(self.panel.control.store.folder).planning['My comp'], 12)
        with patch.object(self.ui.QtWidgets.QInputDialog, 'getText', return_value=('My render', True)):
            self.panel._rename_preset()
        self.assertNotIn('My comp', self.panel.presets.names())
        self.panel._delete_preset()
        self.assertNotIn('My render', self.panel.presets.names())
        self.assertFalse(self.panel.control.store.native.exists())

    def test_stale_preset_value_visible_and_apply_rejected(self):
        self.panel.presets.save('Other machine', {'threads': 32})
        self.panel.mode.addItem('Other machine')
        self.panel.mode.setCurrentText('Other machine')
        self.assertEqual(self.panel.fields['threads'].value(), 32)
        self.assertIn('16', self.panel.max_labels['threads'].text())
        self.panel._apply(); self.drain()
        self.assertFalse(self.panel.control.store.native.exists())
        self.assertIn('exceeds', self.messages[-1])

    def test_hardware_readonly_precise_and_auto_no_confirmation(self):
        self.panel.hardware['ram_gb'] = 93.6472549
        self.panel._refresh_hardware()
        self.assertEqual(self.panel._hw()['ram_gb'], 93.6472549)
        self.assertEqual(self.panel.hardware_labels['ram'].text(), '93.6 GiB')
        self.assertFalse(hasattr(self.panel, 'ram_input'))
        self.panel.fields['threads'].setValue(5)
        before = self.panel._values()
        with patch.object(self.nuke, 'ask', side_effect=AssertionError('No auto confirmation allowed')):
            self.panel._auto()
        self.assertEqual(self.panel.fields['threads'].value(), 16)
        self.assertFalse(self.panel.control.store.native.exists())
        self.assertFalse(hasattr(self.panel, 'undo_auto'))
        self.panel.reject()
        self.assertFalse(self.panel.control.store.native.exists())

    def test_noop_ok_closes_without_save_or_confirmation(self):
        self.panel._put(self.panel.control.current())
        with patch.object(self.nuke, 'ask', side_effect=AssertionError('No changes')):
            self.panel._apply(close=True); self.drain()
        self.assertFalse(self.panel.control.store.native.exists())
        self.assertEqual(self.panel.result(), self.ui.QtWidgets.QDialog.Accepted)

    def test_unknown_gpu_does_not_inherit_old_vram(self):
        from nuke_performance_assistant.policy import gpu_vram
        self.panel.hardware['gpus'] = [{'name':'GPU A','vram_gb':15.9921875}]
        self.panel._refresh_hardware()
        self.assertEqual(gpu_vram('GPU A',self.panel._hw()),15.9921875)
        self.assertIsNone(gpu_vram('GPU B',self.panel._hw()))

    def test_worker_confirmation_requires_edit_and_survives_save(self):
        from nuke_performance_assistant.presets import Presets
        self.assertFalse(self.panel.worker_ram_confirmed)
        label=self.panel.max_labels['workers']
        self.assertEqual(label.text(), 'Safe maximum for this computer: 1 (estimated, not measured)')
        self.assertNotIn('Budget max',label.text())
        self.panel._auto()
        self.assertFalse(self.panel.worker_ram_confirmed)
        with patch.object(self.ui, 'detect', return_value=dict(self.panel.hardware)):
            self.panel._scan()
        self.assertFalse(self.panel.worker_ram_confirmed)
        self.panel.worker_ram.setValue(9)
        self.assertTrue(self.panel.worker_ram_confirmed)
        self.assertNotIn('not measured',label.text())
        with patch.object(self.ui.QtWidgets.QInputDialog, 'getText', return_value=('Measured', True)):
            self.panel._save_preset()
        self.assertTrue(Presets(self.panel.control.store.folder).confirmed['Measured'])

    def test_switch_cannot_confirm_default_or_borrow_another_profile(self):
        for name in ('Shot A', 'Shot B'):
            self.panel.presets.save(name, {'threads': 8})
            self.panel.mode.addItem(name)
        self.panel.mode.setCurrentText('Shot A')
        self.panel.worker_ram.setValue(10)
        self.panel.mode.setCurrentText('Shot B')
        self.assertFalse(self.panel.worker_ram_confirmed)
        self.assertEqual(self.panel.worker_ram.value(),8)
        self.panel.mode.setCurrentText('Shot A')
        self.assertTrue(self.panel.worker_ram_confirmed)
        self.assertEqual(self.panel.worker_ram.value(),10)

    def test_ram_violation_disables_apply_and_ok_cannot_bypass(self):
        self.panel.hardware['ram_gb']=128
        self.panel.worker_ram.setValue(9)
        self.panel._put({'comp_pct':75,'workers':8})
        self.panel._refresh_review()
        self.assertFalse(self.panel.apply_button.isEnabled())
        self.assertIn('The memory plan needs',self.panel.block_explanation.text())
        self.panel._apply(close=True); self.drain()
        self.assertFalse(self.panel.control.store.native.exists())
        self.assertIn('The memory plan needs',self.messages[-1])


    def test_explicitly_retyping_default_can_confirm_it(self):
        self.assertFalse(self.panel.worker_ram_confirmed)
        self.panel.worker_ram.lineEdit().textEdited.emit('8.00')
        self.assertTrue(self.panel.worker_ram_confirmed)
        self.assertEqual(self.panel.worker_ram.value(),8)

    def test_restore_over_limit_uses_existing_confirmation_flow(self):
        self.panel.hardware['ram_gb']=128
        self.nuke.prefs._knobs['cache'].setValue(90)
        self.panel.control=self.ui.Controller(self.nuke)
        self.panel._put(dict(self.panel.control.current(),comp_pct=40))
        self.panel._apply(); self.drain()
        self.assertEqual(self.panel.control.current()['comp_pct'],40)
        with patch.object(self.ui.RestoreDialog, 'exec_', return_value=self.ui.QtWidgets.QDialog.Accepted):
            with patch.object(self.ui, 'confirm_restore', return_value=False) as confirm:
                self.panel._restore(); self.drain()
                self.assertEqual(self.panel.control.current()['comp_pct'],40)
                warnings = confirm.call_args[0][3]
                self.assertTrue(any('The memory plan needs' in w and '128.00' in w for w in warnings))
            with patch.object(self.ui, 'confirm_restore', return_value=True):
                self.panel._restore(); self.drain()
                self.assertEqual(self.panel.control.current()['comp_pct'],90)

    def test_auto_partial_block_status_keeps_good_fields(self):
        with patch.object(self.ui,'recommendations',return_value=({'threads':6},{'blocked_groups':{'disk':'Free some space or move the cache folder.'}})):
            self.panel._auto()
        self.assertEqual(self.panel.fields['threads'].value(),6)
        self.assertIn('Free some space',self.panel.status.text())

    def test_final_export_is_redacted(self):
        import json,re
        from pathlib import Path
        from unittest.mock import MagicMock
        target=Path(self.tmp.name)/'private-test.json'
        self.panel.hardware['gpus']=[{'name':'GPU','uuid':'secret','vram_gb':16}]
        self.panel.last_reasons={'nested':['Synthetic User','Render-Station','/home/Synthetic User/studio']}
        dialog=MagicMock(); dialog.exec_.return_value=self.ui.QtWidgets.QDialog.Accepted
        dialog.selectedFiles.return_value=[str(target)]
        cls=self.ui.QtWidgets.QFileDialog
        with patch.object(self.ui.QtWidgets,'QFileDialog',return_value=dialog) as factory, patch('nuke_performance_assistant.privacy.identities',return_value=[('Synthetic User','<user>'),('Render-Station','<computer>')]):
            factory.AcceptSave,factory.AnyFile=cls.AcceptSave,cls.AnyFile
            self.panel._export()
        result=json.loads(target.read_text())
        self.assertEqual(result['privacy']['level'],'redacted')
        self.assertNotIn('preference_schema',result)
        self.assertNotIn('uuid',result['hardware']['gpus'][0])
        def walk(value):
            if isinstance(value,dict):
                for item in value.values(): walk(item)
            elif isinstance(value,list):
                for item in value: walk(item)
            elif isinstance(value,str):
                self.assertNotIn('Synthetic User',value)
                self.assertNotIn('Render-Station',value)
                self.assertFalse(re.search(r'(?:[A-Za-z]:[\\/]|/(?:home|Users|tmp|workspace)/)[^<>]+',value),value)
        walk(result)

    def test_open_is_current_and_float_noise_is_not_edited(self):
        self.assertEqual(self.panel._values(), self.panel.control.current())
        self.assertFalse(self.panel.apply_button.isEnabled())
        self.assertNotIn('Preset not saved.', self.panel.status.text())
        self.nuke.prefs._knobs['cache'].setValue(68.69999694812911)
        self.panel.control = self.ui.Controller(self.nuke)
        self.panel._put(self.panel.control.current()); self.panel._remember_preset()
        self.panel.fields['comp_pct'].setValue(68.7)
        self.panel._edited('comp_pct')
        self.assertEqual(self.panel.status.text(), 'No pending changes.')
        self.nuke.prefs._knobs['cache'].setValue(68.1234)
        with patch.object(self.ui, 'detect', return_value=dict(self.panel.hardware)) as detect:
            other = self.ui.AssistantPanel(); self.addCleanup(other.deleteLater)
        detect.assert_called_once()
        self.assertFalse(other.apply_button.isEnabled())
        self.assertEqual(other._values()['comp_pct'],68.1234)
        self.assertIn('as of ',other.summary.text())

    def test_native_and_preset_dirty_states_are_separate(self):
        self.panel.fields['threads'].setValue(8)
        self.assertIn('Changes not applied yet.', self.panel.status.text())
        self.assertIn('Preset not saved.', self.panel.status.text())
        with patch.object(self.ui.QtWidgets.QInputDialog,'getText',return_value=('My test',True)):
            self.panel._save_preset()
        self.assertNotIn('Recommended', self.panel.presets.profiles)
        self.assertEqual(self.panel.current_name,'My test')
        self.assertIn('Changes not applied yet.',self.panel.status.text())
        self.assertNotIn('Preset not saved.',self.panel.status.text())
        self.panel.fields['threads'].setValue(7)
        self.panel._apply();self.drain()
        self.assertNotIn('Changes not applied yet.',self.panel.status.text())
        self.assertIn('Preset not saved.',self.panel.status.text())
        self.panel._save_preset()
        self.assertEqual(self.panel.status.text(),'No pending changes.')

    def test_recommended_cannot_save_without_new_unique_name(self):
        self.panel._auto()
        before=self.panel._values()
        with patch.object(self.ui.QtWidgets.QInputDialog,'getText',return_value=('',False)):
            self.panel._save_preset()
        self.assertEqual(self.panel.presets.names(),['Recommended'])
        self.assertEqual(self.panel._values(),before)
        with patch.object(self.ui.QtWidgets.QInputDialog,'getText',return_value=('Recommended',True)):
            with self.assertRaises(ValueError): self.panel._save_preset()
        self.assertFalse(self.panel.control.store.native.exists())

    def test_recommended_recalculates_and_headroom_scales(self):
        self.panel._auto(); first=self.panel._values()
        self.panel.headroom.setValue(50)
        self.assertLess(self.panel._values()['threads'],first['threads'])
        self.assertLess(self.panel._values()['comp_pct'],first['comp_pct'])
        self.panel.presets.save('Shot',{'threads':3});self.panel.mode.addItem('Shot')
        self.panel.mode.setCurrentText('Shot')
        self.panel.hardware['logical_cpus']=32
        self.panel.mode.setCurrentText('Recommended')
        self.assertEqual(self.panel._values()['threads'],16)  # 32 threads with 50% headroom
        self.assertFalse(self.panel.rename_action.isEnabled())
        self.assertFalse(self.panel.delete_action.isEnabled())

    def test_allowed_range_does_not_silently_clamp_typed_values(self):
        from test_native15 import fixture
        self.nuke.prefs=fixture()
        with patch.object(self.ui,'detect',return_value=dict(self.panel.hardware)):
            other=self.ui.AssistantPanel();self.addCleanup(other.deleteLater)
        for key,number in (('frame_timeout',121),('playback_pct',101),('paint_pct',-1)):
            other.fields[key].setValue(number);other._refresh_review()
            self.assertEqual(other.fields[key].value(),number)
            self.assertIn('Allowed range',other.max_labels[key].text())
            self.assertIn('not a hardware limit',other.max_labels[key].toolTip())
            self.assertNotIn('Safe maximum',other.max_labels[key].text())
        self.assertIn('Safe maximum for this computer',other.max_labels['texture_mb'].text())
        errors,_=other.control.check(other._values(),other._hw())
        self.assertTrue(errors)

    def test_restore_dialog_selects_backup_and_does_not_write_until_confirmed(self):
        self.panel._auto();self.panel._apply();self.drain()
        before=self.panel.control.current()
        dialog=self.ui.RestoreDialog(self.panel);self.addCleanup(dialog.deleteLater)
        self.assertGreater(dialog.table.rowCount(),0)
        self.assertRegex(dialog.choices.currentText(),r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$')
        self.assertEqual(dialog.selected_values()['threads'],16)
        dialog.reject()
        self.assertEqual(self.panel.control.current(),before)
        count=len(self.panel.control.store.setting_backups())
        from PySide6 import QtCore
        def cancel_confirm():
            for widget in self.app.topLevelWidgets():
                if widget.windowTitle()=='Confirm restore': widget.reject()
        QtCore.QTimer.singleShot(0,cancel_confirm)
        self.assertFalse(self.ui.confirm_restore(self.panel,before,dialog.selected_values(),['Review warning']))
        self.assertEqual(len(self.panel.control.store.setting_backups()),count)

    def test_open_migrates_and_keeps_selection_without_native_write(self):
        import json
        path=self.panel.control.store.folder/'presets.json';path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps({'schema':1,'selected':'Shared','presets':{'Shared':{'threads':5}}}))
        with patch.object(self.ui,'detect',return_value=dict(self.panel.hardware)):
            other=self.ui.AssistantPanel();self.addCleanup(other.deleteLater)
        self.assertEqual(other.current_name,'My Shared (migrated)')
        self.assertEqual(other.mode.itemText(0),'Recommended')
        self.assertEqual(other._values(),other.control.current())
        self.assertFalse(other.control.store.native.exists())

    def test_frame_help_moved_to_tooltip(self):
        page = self.panel.tabs.widget(4)
        labels = page.findChildren(QtWidgets.QLabel)
        caption = next(w for w in labels if w.text() == 'RAM per worker (GiB, estimate)')
        self.assertEqual(caption.toolTip(), self.panel.worker_ram.toolTip())
        self.assertIn('note its highest memory use in Task Manager', caption.toolTip())
        self.assertFalse(any(('Unconfirmed estimate' in w.text() or 'Render a representative' in w.text()
                              or 'Focus and export' in w.text()) for w in labels))
        self.assertIn('Open Nuke Preferences…', [w.text() for w in page.findChildren(QtWidgets.QPushButton)])

    def test_cache_note_tracks_disk_edit_drive_and_unknown(self):
        from test_native15 import fixture
        self.nuke.prefs = fixture()
        def drive(path):
            return {'total_gb': 1000., 'free_gb': 400.} if path == '/tmp' else {}
        with patch.object(self.ui, 'detect', return_value=self.panel.hardware), patch.object(self.ui, 'disk_info', side_effect=drive):
            panel = self.ui.AssistantPanel()
            self.addCleanup(panel.deleteLater)
            panel.fields['disk_gb'].setValue(12.35)
            self.assertIn('Now: 12.35 + 100 = 112.35 of 322.12 GB.', panel.cache_note.text())
            panel.fields['cache_path'].setText('/missing-drive')
            self.assertNotIn('Now:', panel.cache_note.text())
            self.assertNotIn('322.12', panel.cache_note.text())
            self.assertIn('They overlap', panel.cache_note.text())

    def test_recommended_status_compares_native_not_draft(self):
        panel = self.panel
        self.assertIn('differ from Recommended', panel.recommended_status.text())
        panel._auto()
        self.assertIn('differ from Recommended', panel.recommended_status.text())
        proposed = panel._values()
        self.nuke.prefs._knobs['cache'].setValue(proposed['comp_pct'] + .000001)
        panel.fields['threads'].setValue(2)
        draft = panel._values()
        native = panel.control.current()
        panel._refresh_review()
        self.assertEqual(panel.recommended_status.text(), 'Current settings match Recommended.')
        self.assertEqual(panel._values(), draft)
        self.assertEqual(panel.control.current(), native)
        self.assertFalse(panel.control.store.native.exists())
        panel.presets.save('Manual', {'threads': 2})
        panel.mode.addItem('Manual')
        panel.mode.setCurrentText('Manual')
        self.assertTrue(panel.recommended_status.isHidden())
        self.assertEqual(panel.recommended_status.text(), '')

    def test_recommended_comparison_ignores_draft_gpu_and_folder(self):
        from test_native15 import fixture
        self.nuke.prefs = fixture()
        with patch.object(self.ui, 'detect', return_value=self.panel.hardware), patch.object(self.ui, 'disk_info', return_value=self.panel.hardware['disk']):
            panel = self.ui.AssistantPanel()
            self.addCleanup(panel.deleteLater)
            panel.fields['gpu'].addItem('Different draft GPU')
            panel.fields['gpu'].setCurrentText('Different draft GPU')
            panel.fields['cache_path'].setText('/draft-only')
            native = panel.control.current()
            draft = panel._values()
            with patch.object(self.ui, 'recommendations', return_value=({}, {})) as recommend, patch.object(self.ui, 'disk_info', return_value={}) as disk:
                panel._refresh_review()
                self.assertEqual(recommend.call_args[0][1], native)
                self.assertEqual(disk.call_args[0][0], panel.control.cache_path())
            self.assertEqual(panel._values(), draft)
            self.assertEqual(panel.control.current(), native)
            self.assertEqual(panel.recommended_status.text(), 'Current settings match Recommended.')

    def test_pending_table_lists_only_changes_and_restart_note(self):
        self.assertEqual(self.panel.review.rowCount(), 0)
        self.panel._put({'threads': 5, 'workers': 2})
        self.panel._refresh_review()
        table = self.panel.review
        self.assertEqual([table.horizontalHeaderItem(i).text() for i in range(4)], ['Setting', 'Now', 'After', 'Note'])
        self.assertEqual(table.rowCount(), 2)
        rows = {table.item(i, 0).text(): [table.item(i, j).text() for j in range(1, 4)] for i in range(table.rowCount())}
        self.assertEqual(rows['Nuke compute threads'], ['16', '5', ''])
        self.assertEqual(rows['Worker processes'][2], 'Restart Nuke needed')
        self.assertEqual(table.editTriggers(), QtWidgets.QAbstractItemView.NoEditTriggers)

    def test_disabled_apply_explains_ram_and_marks_affected_fields(self):
        self.panel.hardware['ram_gb'] = 128
        self.panel.worker_ram.setValue(9)
        self.panel._put({'comp_pct': 75, 'workers': 8})
        self.panel._refresh_review()
        self.assertFalse(self.panel.apply_button.isEnabled())
        self.assertIn('The memory plan needs 200.00 GiB', self.panel.block_explanation.text())
        self.assertIn('What you can do:', self.panel.block_explanation.text())
        for key in ('comp_pct', 'workers'):
            self.assertEqual(self.panel.field_notes[key].text(), '⚠ Fix')
            self.assertIn('128.00', self.panel.field_notes[key].toolTip())
        self.panel._auto()
        self.assertTrue(self.panel.apply_button.isEnabled())
        self.assertEqual(self.panel.block_explanation.text(), '')

    def test_confirmation_groups_causes_orders_errors_and_expands_after_three(self):
        errors = ['The two disk caches allow 100 GB, but only 20 GB remains after keeping space free.']
        warnings = ['Texture cache alone exceeds 80% of graphics memory.',
                    'Texture and Blink caches together allow over 80% of graphics memory.',
                    'Comp cache does not limit all Nuke memory use.',
                    'Multiple Frame Server workers each need memory.',
                    'Compute thread limit exceeds the detected logical CPUs.']
        for restoring in (False, True):
            d = self.ui.ConfirmationDialog(self.panel, {'threads':16}, {'threads':8}, warnings,
                                           restoring=restoring, errors=errors)
            self.addCleanup(d.deleteLater)
            self.assertEqual(len(d.items), 5)
            self.assertEqual(d.items[0]['severity'], 'error')
            self.assertEqual(len(d.items[1]['messages']), 2)
            self.assertEqual(sum(not label.isHidden() for label in d.message_labels), 3)
            self.assertFalse(d.details.isHidden())
            d.details.click()
            self.assertTrue(all(not label.isHidden() for label in d.message_labels))
            d.details.click()
            self.assertEqual(sum(not label.isHidden() for label in d.message_labels), 3)

    def test_real_apply_dialog_cancel_then_accept_preserves_explicit_confirmation(self):
        self.panel._auto()
        initial = self.panel.control.current()
        from PySide6 import QtCore
        def answer(accept):
            def respond():
                for widget in self.app.topLevelWidgets():
                    if isinstance(widget, self.ui.ConfirmationDialog):
                        self.assertGreater(widget.table.rowCount(), 0)
                        widget.accept() if accept else widget.reject()
            QtCore.QTimer.singleShot(0, respond)
        # Bypass only the fixture's confirm_apply mock, exercising the real shared dialog.
        for accept in (False, True):
            dialog = self.ui.ConfirmationDialog(self.panel, initial, self.panel._values(), [])
            answer(accept)
            result = dialog.exec_()
            self.assertEqual(result == QtWidgets.QDialog.Accepted, accept)
            dialog.deleteLater()
            with patch.object(self.ui, 'confirm_apply', return_value=accept):
                self.panel._apply(); self.drain()
            self.assertEqual(self.panel.control.store.native.exists(), accept)
        self.assertNotEqual(self.panel.control.current(), initial)

    def test_gpu_elision_keeps_device_identity_and_unknown_memory_message(self):
        from test_native15 import fixture
        self.nuke.prefs = fixture()
        name = 'Synthetic graphics adapter ' + 'long model name ' * 15
        self.nuke.prefs._knobs['selectedGPUDeviceIndex'].choices = [name]
        self.nuke.prefs._knobs['selectedGPUDeviceIndex'].setValue(name)
        with patch.object(self.ui, 'detect', return_value=self.panel.hardware):
            panel = self.ui.AssistantPanel(); self.addCleanup(panel.deleteLater)
        panel.show(); self.drain()
        panel.resize(950, 700); self.drain()
        self.assertEqual(panel.fields['gpu'].currentText(), name)
        self.assertIn(name, panel.fields['gpu'].toolTip())
        self.assertEqual(panel.hardware_labels['gpu'].toolTip(), name)
        self.assertEqual(panel.gpu_note.text(), 'No memory information for this GPU; GPU cache limits are not changed.')
        self.assertTrue(panel.isSizeGripEnabled())
        panel.grab()  # Exercise both custom paint paths without changing the actual value.
        panel.tabs.setCurrentIndex(2); panel.grab()
        panel.reject()

    def test_visible_ui_strings_and_generated_messages_have_no_banned_words(self):
        import re
        from nuke_performance_assistant.limits import ceilings, check_limits
        from nuke_performance_assistant.policy import validate, recommendations
        from nuke_performance_assistant.specs import SPECS
        banned = re.compile(r'\b(ledger|invariant|fail-closed|heuristic|staged|native|budget|ceiling|snapshot)\b', re.I)
        texts = [s.title for s in SPECS] + [s.help for s in SPECS]
        # Scan source literals too, excluding documentation and internal identifiers.
        import ast
        from pathlib import Path
        root = Path(self.ui.__file__).parent
        for name in ('ui.py', 'specs.py', 'limits.py', 'policy.py', 'presentation.py', 'backend.py'):
            tree = ast.parse((root / name).read_text())
            docstrings = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body:
                    first = node.body[0]
                    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                        docstrings.add(id(first.value))
            texts.extend(node.value for node in ast.walk(tree)
                         if isinstance(node, ast.Constant) and isinstance(node.value, str)
                         and id(node) not in docstrings)

        for widget in self.panel.findChildren(QtWidgets.QWidget):
            texts.append(widget.toolTip())
            if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
                texts.append(widget.text())
        from test_core import current
        for h in (hardware(), dict(hardware(), ram_gb=None, gpus=[], disk={})):
            c = current(); v = dict(c, comp_pct=90, timeline_pct=80, workers=8, texture_mb=999999, disk_gb=999999)
            texts.extend(reason for _, reason in ceilings(h, v).values())
            texts.extend(check_limits(v, c, h))
            errors, warnings = validate(v, c, h, [c['gpu']])
            texts.extend(errors + warnings)
            _, reasons = recommendations(h, c, [c['gpu']])
            for value in reasons.values():
                texts.extend(value.values() if isinstance(value, dict) else [value])
        for text in texts: self.assertIsNone(banned.search(text), text)

    def test_related_ram_maxima_are_one_confirmation_cause(self):
        self.panel.hardware['ram_gb'] = 128
        self.panel.worker_ram.setValue(9)
        target = dict(self.panel.control.current(), comp_pct=75, workers=8)
        errors, warnings = self.panel.control.check(target, self.panel._hw(), restoring=True)
        self.assertFalse(errors)
        from nuke_performance_assistant.presentation import review_messages
        items = review_messages(errors, warnings)
        ram = [item for item in items if 'comp_pct' in item['fields']]
        self.assertEqual(len(ram), 1)
        self.assertIn('200.00', ram[0]['text'])
        self.assertIn('128.00', ram[0]['text'])
        self.assertNotIn('exceeds the safe maximum', ram[0]['text'])
        self.assertTrue({'comp_pct', 'workers'}.issubset(ram[0]['fields']))
