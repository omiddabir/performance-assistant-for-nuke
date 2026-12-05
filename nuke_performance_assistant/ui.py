"""Compact native-styled Qt dialog. No external runtime dependencies in Nuke."""
import os
import copy
import math
from datetime import datetime
import nuke
if nuke.NUKE_VERSION_MAJOR >= 16:
    from PySide6 import QtCore, QtGui, QtWidgets
else:
    from PySide2 import QtCore, QtGui, QtWidgets
from .backend import Controller
from .hardware import detect, disk_info
from .policy import recommendations, gpu_vram
from .presets import Presets, NAMES
from .specs import SPECS, normalized, BY_KEY
from .limits import ceilings, check_limits
from .presentation import format_value, change_summary, equivalent, review_messages


class ElidedLabel(QtWidgets.QLabel):
    def setText(self, text):
        self.full_text = text
        self.setToolTip(text)
        super(ElidedLabel, self).setText(text)
        self.setMinimumWidth(0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        text = self.fontMetrics().elidedText(getattr(self, 'full_text', ''), QtCore.Qt.ElideRight, self.width())
        painter.drawText(self.rect(), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, text)


class ElidedComboBox(QtWidgets.QComboBox):
    def __init__(self):
        super(ElidedComboBox, self).__init__()
        self.setMinimumContentsLength(12)
        self.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)

    def paintEvent(self, event):
        painter = QtWidgets.QStylePainter(self)
        option = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)
        rect = self.style().subControlRect(QtWidgets.QStyle.CC_ComboBox, option,
                                          QtWidgets.QStyle.SC_ComboBoxEditField, self)
        option.currentText = self.fontMetrics().elidedText(self.currentText(), QtCore.Qt.ElideRight, rect.width())
        painter.drawComplexControl(QtWidgets.QStyle.CC_ComboBox, option)
        painter.drawControl(QtWidgets.QStyle.CE_ComboBoxLabel, option)


class AssistantPanel(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super(AssistantPanel, self).__init__(parent)
        self.setWindowTitle('Performance Assistant 0.6.2-preview')
        self.resize(1080, 760)
        self.setSizeGripEnabled(True)
        self.control = Controller(nuke)
        self.presets = Presets(self.control.store.folder)
        self.hardware = detect(self.control.cache_path())
        self.scanned_at = datetime.now().strftime('%H:%M')
        self.fields, self.current_labels, self.drafts = {}, {}, {}
        self.max_labels = {}
        self.field_notes = {}
        self.raw_values = {}
        self.worker_drafts = {}
        self.headroom_drafts = {}
        self.baselines = {}
        self.busy, self.pending, self.closed = True, False, False
        self.current_name = self.presets.selected
        layout = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.tabs)
        home = QtWidgets.QWidget()
        home_layout = QtWidgets.QVBoxLayout(home)
        self.tabs.addTab(home, 'Home')
        system_box = QtWidgets.QGroupBox('Detected system')
        system_layout = QtWidgets.QVBoxLayout(system_box)
        self.summary = QtWidgets.QLabel()
        self.summary.setTextFormat(QtCore.Qt.PlainText)
        self.summary.setWordWrap(True)
        system_layout.addWidget(self.summary)
        self.hardware_labels = {}
        grid = QtWidgets.QFormLayout()
        for key, title in [('cpu','CPU'), ('cores','Cores / threads'), ('ram','Usable RAM'), ('available','Available RAM at scan'), ('gpu','Selected device'), ('vram','Dedicated VRAM'), ('disk','Free cache disk')]:
            label = ElidedLabel() if key == 'gpu' else QtWidgets.QLabel(); label.setTextFormat(QtCore.Qt.PlainText); label.setWordWrap(True)
            self.hardware_labels[key] = label; grid.addRow(title, label)
        system_layout.addLayout(grid)
        system_layout.addWidget(QtWidgets.QLabel('GiB is the memory unit Windows shows as GB.'))
        home_layout.addWidget(system_box)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel('Preset'))
        self.mode = QtWidgets.QComboBox(); self.mode.addItems(self.presets.names())
        self.mode.setCurrentText(self.current_name)
        self.mode.setToolTip('Load an editable preset; nothing is applied yet.')
        row.addWidget(self.mode, 1)
        self.save_preset_button = self._button('Save preset', 'Save these values to the selected preset only.', self._save_preset)
        row.addWidget(self.save_preset_button)
        row.addWidget(self._button('New', 'Save a new local preset from these values.', self._new_preset))
        manage = QtWidgets.QPushButton('Manage')
        manage.setAutoDefault(False)
        manage.setToolTip('Rename or delete custom presets.')
        menu = QtWidgets.QMenu(manage)
        self.rename_action = menu.addAction('Rename custom preset')
        self.delete_action = menu.addAction('Delete custom preset')
        self.rename_action.triggered.connect(lambda: self._safe(self._rename_preset))
        self.delete_action.triggered.connect(lambda: self._safe(self._delete_preset))
        manage.setMenu(menu); row.addWidget(manage)
        home_layout.addLayout(row)
        self.recommended_status = QtWidgets.QLabel()
        home_layout.addWidget(self.recommended_status)
        row = QtWidgets.QHBoxLayout()
        self.auto = self._button('Auto configure', 'Recalculate this preset from hardware; replaces your unapplied edits.', self._auto)
        row.addWidget(self.auto)
        row.addWidget(self._button('Scan system', 'Refresh detected hardware; keep your unapplied values.', self._scan))
        row.addStretch()
        home_layout.addLayout(row)
        headroom_row = QtWidgets.QFormLayout()
        self.headroom = QtWidgets.QDoubleSpinBox(); self.headroom.setRange(0, 50); self.headroom.setDecimals(2)
        self.headroom.setValue(self.presets.headroom.get(self.current_name, 0))
        self.headroom.setToolTip('Reduce Recommended CPU, memory and disk suggestions proportionally. A high percentage leaves less for Nuke; a low percentage leaves less for other programs. This does not reserve resources in Windows.')
        headroom_row.addRow('Leave free for other programs (%)', self.headroom)
        home_layout.addLayout(headroom_row)
        self.worker_ram = QtWidgets.QDoubleSpinBox(); self.worker_ram.setRange(.25, 65536)
        self.worker_ram_confirmed = self.presets.confirmed.get(self.current_name, False)
        self.worker_ram.setValue(self.presets.planning.get(self.current_name, 8))
        self.worker_ram.setToolTip('Estimated memory one Frame Server worker needs. Render a typical shot with one worker, note its highest memory use in Task Manager, and enter it here to allow more workers. Too low allows too many workers; too high allows fewer workers.')
        self.review_title = QtWidgets.QLabel('Pending changes')
        home_layout.addWidget(self.review_title)
        self.review = changes_table({}, {})
        self.review.setToolTip('Pending changes: current value to proposed value.')
        home_layout.addWidget(self.review, 1)
        current = self.control.current()
        for group in ('CPU', 'GPU', 'Cache', 'Frame Server'):
            page = QtWidgets.QWidget(); form = QtWidgets.QFormLayout(page)
            form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
            for spec in (s for s in SPECS if s.group == group):
                if spec.key not in current:
                    field = QtWidgets.QLabel('Set in Nuke Preferences' if spec.key == 'timeline_pct' else 'Unavailable')
                    field.setToolTip(self.control.unavailable.get(spec.key, 'Not exposed by this Nuke build.'))
                    form.addRow(spec.title, field)
                    continue
                field = self._make_field(spec)
                tip = spec.help + (' Restart required.' if spec.restart else '')
                field.setToolTip(tip)
                label = QtWidgets.QLabel(spec.title); label.setToolTip(tip)
                wrap = QtWidgets.QWidget(); line = QtWidgets.QHBoxLayout(wrap)
                line.setContentsMargins(0, 0, 0, 0); line.addWidget(field, 1)
                if spec.kind == 'path':
                    line.addWidget(self._button('Browse', 'Choose an existing cache folder.', self._browse_cache))
                current_label = QtWidgets.QLabel('Current folder' if spec.kind == 'path' else 'Current: ' + format_value(current[spec.key]))
                current_label.setToolTip(str(current[spec.key]) if spec.kind == 'path' else 'Value currently loaded in Nuke.')
                line.addWidget(current_label)
                if spec.kind in ('int', 'float'):
                    maximum_label = QtWidgets.QLabel()
                    line.addWidget(maximum_label); self.max_labels[spec.key] = maximum_label
                note = QtWidgets.QLabel()
                note.setTextFormat(QtCore.Qt.PlainText)
                line.addWidget(note)
                self.field_notes[spec.key] = note
                self.current_labels[spec.key] = current_label
                form.addRow(label, wrap)
                self.fields[spec.key] = field
                self._set_value(spec.key, current[spec.key])
            if group == 'GPU':
                self.gpu_note = QtWidgets.QLabel()
                self.gpu_note.setWordWrap(True)
                form.addRow(self.gpu_note)
            if group == 'Frame Server':
                label = QtWidgets.QLabel('RAM per worker (GiB, estimate)')
                label.setToolTip(self.worker_ram.toolTip())
                form.addRow(label, self.worker_ram)
            if group in ('Cache', 'Frame Server'):
                form.addRow(self._button('Open Nuke Preferences…', 'Close this preview and edit Nuke Preferences.', self._native_preferences))
            if group == 'Cache':
                self.cache_note = QtWidgets.QLabel()
                self.cache_note.setWordWrap(True)
                form.addRow(self.cache_note)
            scroll = QtWidgets.QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(page)
            self.tabs.addTab(scroll, group)
        self.status = QtWidgets.QLabel('Not applied.')
        self.status.setWordWrap(True); layout.addWidget(self.status)
        footer = QtWidgets.QHBoxLayout()
        self.export_button = self._button('Diagnostics', 'Export local diagnostics; nothing is uploaded.', self._export)
        footer.addWidget(self.export_button)
        footer.addStretch()
        self.restore_button = self._button('Restore', 'Restore the last applied changes; presets stay saved.', self._restore)
        self.apply_button = self._button('Apply', 'Apply and persist values in Nuke; does not save the preset.', self._apply)
        self.ok_button = self._button('OK', 'Apply values and close.', lambda: self._apply(close=True))
        self.cancel_button = self._button('Cancel', 'Close without applying; completed saves are kept.', self.reject)
        for button in (self.restore_button, self.apply_button, self.ok_button, self.cancel_button):
            footer.addWidget(button)
        layout.addLayout(footer)
        self.block_explanation = QtWidgets.QLabel()
        self.block_explanation.setTextFormat(QtCore.Qt.PlainText)
        self.block_explanation.setWordWrap(True)
        layout.addWidget(self.block_explanation)
        self._refresh_hardware()
        self._put(current)
        self._remember_preset()
        self.open_current_display = True
        self.mode.currentTextChanged.connect(self._switch)
        self.mode.activated.connect(lambda index: self._switch(self.mode.itemText(index)) if self.open_current_display else None)
        self.busy = False
        self.headroom.valueChanged.connect(self._headroom_edited)
        for field in (self.worker_ram,):
            field.valueChanged.connect(self._worker_edited)
            field.lineEdit().textEdited.connect(self._worker_edited)
        self._refresh_review()
        if self.control.loaded_differences():
            self.status.setText('Loaded settings differ from the last save. Review before applying.')

    def _worker_edited(self, value):
        if self.busy: return
        self.worker_ram_confirmed = True
        self._edited('workers')

    def _load_worker_estimate(self, name):
        self.worker_ram.blockSignals(True)
        peak, confirmed = self.worker_drafts.get(name, (self.presets.planning.get(name, 8), self.presets.confirmed.get(name, False)))
        self.worker_ram.setValue(peak)
        self.worker_ram.blockSignals(False)
        self.worker_ram_confirmed = confirmed

    def _button(self, text, tip, action):
        button = QtWidgets.QPushButton(text)
        button.setAutoDefault(False); button.setToolTip(tip)
        button.clicked.connect(lambda checked=False: self._safe(action))
        return button

    def _safe(self, action):
        try:
            action()
        except Exception as exc:
            self.status.setText(str(exc))
            nuke.message('Performance Assistant: ' + str(exc))

    def _make_field(self, spec):
        if spec.kind == 'enum':
            field = ElidedComboBox(); field.addItems(self.control.devices())
            for index in range(field.count()):
                field.setItemData(index, field.itemText(index), QtCore.Qt.ToolTipRole)
            field.currentTextChanged.connect(lambda text, key=spec.key: self._edited(key))
        elif spec.kind == 'bool':
            field = QtWidgets.QCheckBox()
            field.toggled.connect(lambda value, key=spec.key: self._edited(key))
        elif spec.kind == 'path':
            field = QtWidgets.QLineEdit()
            field.textChanged.connect(lambda text, key=spec.key: self._edited(key))
        else:
            field = QtWidgets.QSpinBox() if spec.kind == 'int' else QtWidgets.QDoubleSpinBox()
            field.setRange(spec.low, spec.high) if spec.kind != 'int' else field.setRange(int(spec.low), int(spec.high))
            if spec.kind == 'float': field.setDecimals(2)
            if spec.key in ('frame_timeout', 'playback_pct', 'paint_pct'):
                field.setRange(-1000000000, 1000000000)  # Keep unsupported typed values visible for validation.
            field.setKeyboardTracking(False)
            field.valueChanged.connect(lambda value, key=spec.key: self._edited(key))
        return field

    def _set_value(self, key, value):
        field = self.fields[key]
        override = {'disk_gb': 'NUKE_DISK_CACHE_GB', 'cache_path': 'NUKE_DISK_CACHE'}.get(key)
        if override and os.environ.get(override):
            value = self.control.current()[key]
            field.setEnabled(False)
            field.setToolTip(override + ' is set for this session.')
        spec = next(s for s in SPECS if s.key == key)
        if spec.kind == 'enum':
            if field.findText(value) < 0:
                field.addItem(value)  # Show stale preset value; validation prevents applying it.
            field.setCurrentText(value)
        elif spec.kind == 'bool': field.setChecked(value)
        elif spec.kind == 'path': field.setText(value)
        else:
            # Preserve legacy/preset values outside a new budget for explicit review.
            if value > field.maximum(): field.setMaximum(value)
            field.setValue(value)
            self.raw_values[key] = value

    def _values(self):
        result = {}
        for spec in SPECS:
            if spec.key not in self.fields: continue
            field = self.fields[spec.key]
            if spec.kind == 'enum': value = field.currentText()
            elif spec.kind == 'bool': value = field.isChecked()
            elif spec.kind == 'path': value = field.text()
            else: value = self.raw_values.get(spec.key, field.value())
            result[spec.key] = value
        return result

    def _put(self, values):
        previous_busy = self.busy; self.busy = True
        try:
            for key, value in values.items():
                if key in self.fields: self._set_value(key, value)
        finally:
            self.busy = previous_busy

    def _refresh_hardware(self):
        self.summary.setText(self.hardware.get('os', 'System') + ' • Read-only hardware detection • as of ' + self.scanned_at)
        self.summary.setToolTip('Only the display is rounded. Calculations use the full detected precision.')
        self._refresh_vram()

    def _refresh_vram(self):
        hw = self.hardware
        def memory(value):
            return 'Unknown' if value is None else '{:.1f} GiB'.format(value)
        device = self._values().get('gpu', '')
        labels = dict(cpu=hw.get('cpu', 'Unknown'),
                      cores='{} physical / {} logical'.format(hw.get('physical_cores') or 'Unknown', hw['logical_cpus']),
                      ram=memory(hw.get('ram_gb')), available=memory(hw.get('available_gb')),
                      gpu=device or 'Unknown', vram=memory(gpu_vram(device, hw)),
                      disk=memory(hw.get('disk', {}).get('free_gb')))
        for key, value in labels.items(): self.hardware_labels[key].setText(value)
        if hasattr(self, 'gpu_note'):
            self.gpu_note.setText('No memory information for this GPU; GPU cache limits are not changed.'
                                  if gpu_vram(device, hw) is None else '')
        if 'gpu' in self.fields:
            self.fields['gpu'].setToolTip(self._values().get('gpu', '') + '\n' + BY_KEY['gpu'].help)
        self.hardware_labels['ram'].setToolTip('Usable RAM reported by the OS; may be lower than installed module capacity.')
        self.hardware_labels['vram'].setToolTip('Dedicated memory matched to the selected device. Shared system RAM is not VRAM.')
        self.summary.setToolTip('\n'.join(hw.get('warnings', [])) or 'Display rounded; calculations use full detected precision.')

    def _hw(self):
        hw = copy.deepcopy(self.hardware)
        hw['headroom_pct'] = self.headroom.value()
        hw['worker_ram_gb'] = self.worker_ram.value()
        hw['worker_ram_confirmed'] = self.worker_ram_confirmed
        hw['disk'] = disk_info(self.control.cache_path(self._values().get('cache_path')))
        return hw

    def _refresh_review(self):
        values = self._values()
        hw = self._hw()
        limits = ceilings(hw, values)
        allowance = limits['disk_gb'][0]
        note = ('These are limits, not reserved space. Comp playback and Comp paint are shares of the '
                'Comp cache in memory. They overlap, so each can be up to 100% without adding up '
                'to more than the Comp cache.')
        if allowance is not None:
            comp, paint = values.get('disk_gb', 0), values.get('paint_disk_gb', 0)
            note = ('Comp disk cache and RotoPaint disk cache are stored on the same drive, so together '
                    'they may use at most {0} GB (free space on the cache drive minus a safety reserve). '
                    'Now: {1} + {2} = {3} of {0} GB. ').format(
                        *map(format_value, (allowance, comp, paint, comp + paint))) + note
        self.cache_note.setText(note)
        current = self.control.current()
        recommended = self.current_name in NAMES
        self.recommended_status.setVisible(recommended)
        if recommended:
            comparison_hw = dict(hw)
            comparison_hw['disk'] = disk_info(self.control.cache_path())
            proposal, _ = recommendations(comparison_hw, current, self.control.devices(), 'Recommended')
            target = dict(current, **proposal)
            matches = all(equivalent(value, target[key]) for key, value in current.items())
            self.recommended_status.setText('Current settings match Recommended.' if matches else
                'Current settings differ from Recommended. Press Auto configure to review the changes.')
        else:
            self.recommended_status.clear()
        for key, label in self.max_labels.items():
            maximum, reason = limits[key]
            application_range = key in ('frame_timeout', 'playback_pct', 'paint_pct')
            label.setText('Safe maximum for this computer: ' + (format_value(maximum) if maximum is not None else 'Unknown'))
            if application_range:
                spec = BY_KEY[key]
                label.setText('Allowed range: {}–{}'.format(format_value(spec.low), format_value(spec.high)))
                reason = 'Preferences range, not a hardware limit. Typed values stay visible; Apply checks the supported range and Nuke readback.'
            if key == 'workers' and not self.worker_ram_confirmed:
                label.setText(label.text() + ' (estimated, not measured)')
            if key in ('disk_gb', 'paint_disk_gb') and maximum is not None:
                combined = values.get('disk_gb', 0) + values.get('paint_disk_gb', 0)
                label.setText('Safe maximum for this computer: {:g} GB (both caches)'.format(maximum))
                reason += '. Combined values: {:g} GB.'.format(combined)
            label.setToolTip(reason)
            if maximum is not None and not application_range:
                field = self.fields[key]
                field.blockSignals(True)
                field.setMaximum(max(field.minimum(), values[key], int(maximum) if isinstance(field, QtWidgets.QSpinBox) else maximum))
                field.blockSignals(False)
                label.setStyleSheet('color: #d99035;' if (combined if key in ('disk_gb', 'paint_disk_gb') else values[key]) > maximum + .0001 else '')
        changed = {k: v for k, v in values.items() if not equivalent(self.control.current().get(k), v)}
        errors, warnings = self.control.check(changed, hw)
        self.review_items = review_messages(errors, warnings)
        populate_changes(self.review, current, values)
        self.review_title.setText('Pending changes ({}){}'.format(len(changed), ' — review required' if errors else ''))
        blocking = review_messages(errors, [])
        self.block_explanation.setText('\n'.join('⚠ Cannot apply: ' + item['text'] for item in blocking)
                                       if errors else ('No changes to apply.' if not changed else ''))
        for key, label in self.field_notes.items():
            related = [item for item in self.review_items if key in item['fields']]
            blocked = any(item['severity'] == 'error' for item in related)
            label.setText(('⚠ Fix' if blocked else '⚠ Review') if related else '')
            label.setToolTip('\n'.join(item['text'] for item in related))
        self.apply_button.setEnabled(bool(changed) and not errors)
        self.rename_action.setEnabled(self.current_name not in NAMES)
        self.delete_action.setEnabled(self.current_name not in NAMES)
        self.auto.setEnabled(self.current_name in NAMES)
        self.restore_button.setEnabled(bool(self.control.store.setting_backups()))

    def _remember_preset(self):
        self.preset_baseline = (dict(self._values()), self.worker_ram.value(),
                                self.worker_ram_confirmed, self.headroom.value())
        self.baselines[self.current_name] = self.preset_baseline

    def _status_changes(self):
        values = self._values()
        native_changed = any(not equivalent(self.control.current().get(k), v) for k, v in values.items())
        baseline, peak, confirmed, headroom = self.preset_baseline
        preset_changed = (any(not equivalent(baseline.get(k), v) for k, v in values.items()) or
                          not equivalent(peak, self.worker_ram.value()) or
                          confirmed != self.worker_ram_confirmed or
                          not equivalent(headroom, self.headroom.value()))
        self.status.setText(' '.join(text for condition, text in (
            (native_changed, 'Changes not applied yet.'), (preset_changed, 'Preset not saved.')) if condition)
            or 'No pending changes.')

    def _edited(self, key):
        if self.busy: return
        self.raw_values.pop(key, None)
        if key == 'gpu': self._refresh_vram()
        self._refresh_review()
        self._status_changes()

    def _headroom_edited(self, value):
        if self.busy: return
        if self.current_name in NAMES:
            self._auto()
        else:
            self._edited('headroom')

    def _switch(self, name):
        if self.busy: return
        self.open_current_display = False
        if not (name == self.current_name and name not in NAMES):
            self.drafts[self.current_name] = self._values()
        self.worker_drafts[self.current_name] = (self.worker_ram.value(), self.worker_ram_confirmed)
        self.headroom_drafts[self.current_name] = self.headroom.value()
        try:
            self._load_worker_estimate(name)
            self.headroom.blockSignals(True)
            self.headroom.setValue(self.headroom_drafts.get(name, self.presets.headroom.get(name, 0)))
            self.headroom.blockSignals(False)
            values = self.drafts.get(name) if name not in NAMES else None
            if values is None:
                values = self.presets.load(name, self.control.current(), self._hw(), self.control.devices())
            self._put(values)
            self.current_name = name
            self.presets.select(name)
            if name in self.baselines and name not in NAMES:
                self.preset_baseline = self.baselines[name]
            else:
                self._remember_preset()
            self._load_worker_estimate(name)
            self._refresh_vram()
            self._refresh_review()
            self._status_changes()
        except Exception as exc:
            self.mode.blockSignals(True); self.mode.setCurrentText(self.current_name); self.mode.blockSignals(False)
            nuke.message(str(exc))

    def _recommendation(self, current, hw):
        # Compare and Auto use the same plan, including an explicitly selected device.
        inputs = dict(current)
        if 'gpu' in inputs and 'gpu' in self.fields:
            inputs['gpu'] = self.fields['gpu'].currentText()
        proposal, reasons = recommendations(hw, inputs, self.control.devices(), self.current_name)
        return inputs, proposal, reasons

    def _auto(self):
        if self.current_name not in NAMES: return
        inputs, values, reasons = self._recommendation(self.control.current(), self._hw())
        if 'blocked' in reasons:
            self.last_reasons = reasons
            self._refresh_review()
            self.status.setText(reasons['blocked'])
            return
        old_gpu = self._values().get('gpu')
        self._put(dict(inputs, **values))
        if self._values().get('gpu') != old_gpu: self._refresh_vram()
        self.last_reasons = reasons
        self._refresh_review()
        self._status_changes()
        if reasons.get('blocked_groups'):
            self.status.setText(self.status.text() + ' ' + ' '.join(reasons['blocked_groups'].values()))

    def _save_preset(self):
        if self.current_name in NAMES:
            self._new_preset()
            return
        values = self._values()
        changed = {k: v for k, v in values.items() if not equivalent(self.control.current().get(k), v)}
        errors, warnings = self.control.check(changed, self._hw())
        if errors: raise ValueError('\n'.join(errors))
        if warnings and not nuke.ask('\n'.join(warnings) + '\nSave preset anyway?'): return
        self.presets.save(self.current_name, values, worker_ram_gb=self.worker_ram.value(), worker_ram_confirmed=self.worker_ram_confirmed, headroom_pct=self.headroom.value())
        self.drafts[self.current_name] = dict(values)
        self._remember_preset()
        self._status_changes()

    def _reload_names(self, selected):
        self.mode.blockSignals(True)
        self.mode.clear(); self.mode.addItems(self.presets.names())
        self.mode.setCurrentText(selected); self.mode.blockSignals(False)
        self.current_name = selected
        self._refresh_review()

    def _new_preset(self):
        name, ok = QtWidgets.QInputDialog.getText(self, 'New preset', 'Name')
        if not ok: return
        name = name.strip()
        if name in self.presets.names(): raise ValueError('A preset with this name already exists.')
        # Store a snapshot; no native write. Oversized values remain reviewable on load.
        self.presets.save(name, self._values(), worker_ram_gb=self.worker_ram.value(), worker_ram_confirmed=self.worker_ram_confirmed, headroom_pct=self.headroom.value())
        self.drafts[self.current_name] = self._values()
        self._reload_names(name)
        self._remember_preset()
        self._status_changes()

    def _rename_preset(self):
        old = self.current_name
        if old in NAMES: raise ValueError('Built-in names are kept; use New to make a copy.')
        name, ok = QtWidgets.QInputDialog.getText(self, 'Rename preset', 'Name', text=old)
        if not ok or name.strip() == old: return
        name = name.strip()
        self.presets.rename(old, name)
        self.drafts.pop(old, None)
        self.worker_drafts.pop(old, None)
        self._reload_names(name)
        self.status.setText('Renamed; unsaved field edits still need Save preset.')

    def _delete_preset(self):
        name = self.current_name
        if name in NAMES: raise ValueError('Built-in presets cannot be deleted.')
        if not nuke.ask('Delete preset "{}"?'.format(name)): return
        self.presets.delete(name); self.drafts.pop(name, None)
        self.worker_drafts.pop(name, None)
        self._put(self.presets.load('Recommended', self.control.current(), self._hw(), self.control.devices()))
        self._load_worker_estimate('Recommended')
        self._reload_names('Recommended')
        self._remember_preset()
        self.status.setText('Preset deleted; Nuke settings unchanged.')

    def _native_preferences(self):
        menu = nuke.menu('Nuke')
        item = next((item for name in ('Edit/Preferences...', 'Edit/Preferences', 'Edit/Preferences…')
                     for item in [menu.findItem(name)] if item is not None), None)
        if item is None:
            nuke.message('Close the assistant and open Edit > Preferences > Performance.')
            return
        if any(not equivalent(self.control.current().get(k), v) for k, v in self._values().items()):
            if not nuke.ask('Close without applying these values and open Nuke Preferences?'):
                return
        self.reject()
        QtCore.QTimer.singleShot(0, item.invoke)

    def _browse_cache(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, 'Cache folder', self.control.cache_path())
        if path: self.fields['cache_path'].setText(path)

    def _scan(self):
        self.hardware = detect(self.control.cache_path(self._values().get('cache_path')))
        self.scanned_at = datetime.now().strftime('%H:%M')
        self._refresh_hardware()
        self._refresh_review()
        self.status.setText('Hardware refreshed. Values unchanged; review highlighted limits.')

    def _restore(self):
        if not self.control.store.setting_backups(): return
        dialog = RestoreDialog(self)
        accepted = dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec()
        if accepted == QtWidgets.QDialog.Accepted:
            self._queue(dialog.selected_values(), restoring=True, backup_restore=True)

    def _apply(self, close=False):
        self._queue(self._values(), close=close)

    def _queue(self, values, restoring=False, close=False, backup_restore=False):
        if self.pending: return
        snapshot, hw, name = dict(values), self._hw(), self.current_name
        self.pending = True
        self.setEnabled(False)
        def run():
            try:
                if self.closed: return
                current = self.control.current()
                changed = {k: v for k, v in snapshot.items() if not equivalent(current.get(k), v)}
                if not changed:
                    self.status.setText('No pending changes.')
                    if close: self.accept()
                    return
                errors, warnings = self.control.check(changed, hw, restoring=restoring)
                if errors: raise ValueError('\n'.join(errors))
                if restoring:
                    confirmed = confirm_restore(self, current, snapshot, warnings)
                else:
                    confirmed = confirm_apply(self, current, snapshot, warnings)
                if not confirmed: return
                result = self.control.apply(changed, hw, [], name, warnings_accepted=True, restoring=restoring, backup_restore=backup_restore)
                current = self.control.current(); self._put(current)
                for key, label in self.current_labels.items():
                    if key == 'cache_path':
                        label.setText('Current folder'); label.setToolTip(current[key])
                    else:
                        label.setText('Current: ' + format_value(current[key]))
                self._refresh_review()
                self._status_changes()
                status = 'Saved {} changes.'.format(len(result['changed']))
                if 'Preset not saved.' in self.status.text(): status += ' Preset not saved.'
                if result['restart']: status += ' Restart Nuke.'
                self.status.setText(status)
                nuke.message(status)
                if close: self.accept()
            except Exception as exc:
                self.status.setText(str(exc)); nuke.message('Performance Assistant: ' + str(exc))
            finally:
                self.pending = False
                if not self.closed: self.setEnabled(True)
        try:
            QtCore.QTimer.singleShot(0, run)
        except Exception:
            self.pending = False; self.setEnabled(True); raise

    def _export(self):
        dialog = QtWidgets.QFileDialog(self, 'Save diagnostics')
        dialog.setAcceptMode(QtWidgets.QFileDialog.AcceptSave)
        dialog.setFileMode(QtWidgets.QFileDialog.AnyFile)
        dialog.setNameFilter('JSON files (*.json)')
        dialog.setDefaultSuffix('json')
        dialog.selectFile('performance_assistant_diagnostics.json')
        accepted = dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec()
        if accepted == QtWidgets.QDialog.Accepted and dialog.selectedFiles():
            path = dialog.selectedFiles()[0]
            from .storage import atomic_write, json_bytes
            data = self.control.diagnostic()
            data.update(limits=ceilings(self._hw(), self._values()), hardware=self._hw(), staged=self._values(), preset=self.current_name,
                        reasoning=getattr(self, 'last_reasons', {}))
            from .privacy import redact_diagnostics
            atomic_write(path, json_bytes(redact_diagnostics(data)))
            self.status.setText('Diagnostics saved locally.')

    def reject(self):
        if self.pending: return
        self.closed = True
        super(AssistantPanel, self).reject()

    def showModalDialog(self):
        try:
            return self.exec_() if hasattr(self, 'exec_') else self.exec()
        finally:
            self.closed = True


def populate_changes(table, current, target):
    rows = [(spec, current[spec.key], target[spec.key]) for spec in SPECS
            if spec.key in current and spec.key in target
            and not equivalent(current[spec.key], target[spec.key])]
    table.setRowCount(len(rows))
    for row, (spec, before, after) in enumerate(rows):
        for col, value in enumerate((spec.title, format_value(before), format_value(after),
                                    'Restart Nuke needed' if spec.restart else '')):
            item = QtWidgets.QTableWidgetItem(value)
            item.setToolTip(value)
            table.setItem(row, col, item)


def changes_table(current, target):
    table = QtWidgets.QTableWidget(0, 4)
    table.setHorizontalHeaderLabels(['Setting', 'Now', 'After', 'Note'])
    table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
    for column in (1, 2, 3):
        table.horizontalHeader().setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeToContents)
    populate_changes(table, current, target)
    return table


class RestoreDialog(QtWidgets.QDialog):
    def __init__(self, panel):
        super(RestoreDialog, self).__init__(panel)
        self.setWindowTitle('Restore saved settings')
        self.setModal(True); self.resize(780, 520)
        self.panel = panel
        self.backups = panel.control.store.setting_backups()
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel('Choose a saved copy. Only this tool’s settings will be restored.'))
        self.choices = QtWidgets.QComboBox()
        self.choices.addItems([item['label'] for item in self.backups])
        layout.addWidget(self.choices)
        self.table_layout = QtWidgets.QVBoxLayout(); layout.addLayout(self.table_layout)
        self.table = None
        self.note = QtWidgets.QLabel(); self.note.setWordWrap(True); layout.addWidget(self.note)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText('Review restore')
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.choices.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def selected_values(self):
        values = self.backups[self.choices.currentIndex()]['values']
        return {k: v for k, v in values.items() if k in self.panel.control.current()}

    def refresh(self, index=0):
        if self.table is not None:
            self.table_layout.removeWidget(self.table); self.table.deleteLater()
        values = self.selected_values()
        self.table = changes_table(self.panel.control.current(), values)
        self.table_layout.addWidget(self.table)
        current = self.panel.control.current()
        changed = {k: v for k, v in values.items() if not equivalent(current.get(k), v)}
        errors, warnings = self.panel.control.check(changed, self.panel._hw(), restoring=True)
        self.note.setText('\n'.join(errors + warnings) or 'A confirmation follows before anything is written.')


class ConfirmationDialog(QtWidgets.QDialog):
    def __init__(self, panel, current, target, warnings, restoring=False, errors=()):
        super(ConfirmationDialog, self).__init__(panel)
        self.setWindowTitle('Confirm restore' if restoring else 'Confirm apply')
        self.resize(900, 620); self.setModal(True); self.setSizeGripEnabled(True)
        layout = QtWidgets.QVBoxLayout(self)
        self.table = changes_table(current, target)
        layout.addWidget(self.table, 1)
        note = QtWidgets.QLabel('Other unsaved Preferences are also saved. Stop background renders before continuing.')
        note.setWordWrap(True); layout.addWidget(note)
        self.items = review_messages(errors, warnings)
        self.message_labels = []
        scroll = QtWidgets.QScrollArea(); scroll.setWidgetResizable(True)
        page = QtWidgets.QWidget(); messages = QtWidgets.QVBoxLayout(page)
        for index, item in enumerate(self.items):
            label = QtWidgets.QLabel(('⛔ Cannot apply: ' if item['severity'] == 'error' else '⚠ Review: ') + item['text'])
            label.setTextFormat(QtCore.Qt.PlainText); label.setWordWrap(True)
            messages.addWidget(label); label.setVisible(index < 3)
            self.message_labels.append(label)
        messages.addStretch(); scroll.setWidget(page); layout.addWidget(scroll, 1)
        scroll.setVisible(bool(self.items))
        self.details = QtWidgets.QPushButton('Show details')
        self.details.setAutoDefault(False); self.details.setCheckable(True)
        self.details.setVisible(len(self.items) > 3)
        self.details.toggled.connect(self.show_details); layout.addWidget(self.details)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText('Restore' if restoring else 'Apply')
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(not errors)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def show_details(self, expanded):
        for label in self.message_labels[3:]: label.setVisible(expanded)
        self.details.setText('Hide details' if expanded else 'Show details')


def confirm_restore(panel, current, target, warnings):
    dialog = ConfirmationDialog(panel, current, target, warnings, restoring=True)
    result = dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec()
    return result == QtWidgets.QDialog.Accepted


def confirm_apply(panel, current, target, warnings):
    dialog = ConfirmationDialog(panel, current, target, warnings)
    result = dialog.exec_() if hasattr(dialog, 'exec_') else dialog.exec()
    return result == QtWidgets.QDialog.Accepted
