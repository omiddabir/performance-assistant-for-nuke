"""Run from repository root with PySide6 on PYTHONPATH; synthetic data only."""
import importlib
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path[:0] = [str(Path.cwd()), str(Path.cwd() / 'tests')]
from PySide6 import QtWidgets
from test_core import FakeNuke, Knob
from test_native15 import fixture
from nuke_performance_assistant.storage import Store
from nuke_performance_assistant.backend import version_key

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle('Fusion')
app.setStyleSheet('QWidget { font-size: 13px; }')
out = Path('verification/refinements')
with tempfile.TemporaryDirectory() as temp:
    nuke = FakeNuke(); nuke.prefs = fixture(); nuke.env['threads'] = 32
    nuke.prefs._knobs['worker'] = Knob('frame server processes to run*', 1, 'Int_Knob')
    nuke.prefs._knobs['selectedGPUDeviceIndex'].choices = [nuke.prefs._knobs['selectedGPUDeviceIndex'].value()]
    nuke.message = lambda text: None; nuke.ask = lambda text: True
    hw = dict(os='Windows', cpu='Synthetic 16-core workstation', physical_cores=16,
              logical_cpus=32, ram_gb=128., available_gb=100., warnings=[],
              gpus=[dict(name=nuke.prefs._knobs['selectedGPUDeviceIndex'].value(), vram_gb=24.)],
              disk=dict(free_gb=500.,total_gb=1000.))
    store = Store(temp,version_key(nuke)); store.folder.mkdir(parents=True)
    (store.folder / 'presets.json').write_text(json.dumps(dict(schema=1,selected='Comp focused',presets={
        'Shared':dict(threads=16), 'Comp focused':dict(threads=30), 'User preset':dict(threads=20)})))
    with patch.dict(os.environ,{'NPA_NUKE_DIR':temp}), patch.dict(sys.modules,{'nuke':nuke}):
        sys.modules.pop('nuke_performance_assistant.ui',None)
        ui = importlib.import_module('nuke_performance_assistant.ui')
        with patch.object(ui,'detect',return_value=hw), patch.object(ui,'disk_info',return_value=hw['disk']), patch('nuke_performance_assistant.backend.disk_info',return_value=hw['disk']):
            panel = ui.AssistantPanel();panel.resize(1100,760);panel.show();app.processEvents()
            panel.mode.showPopup();app.processEvents()
            panel.mode.view().window().grab().save(str(out/'migrated-presets.png'))
            panel.mode.hidePopup()
            panel.mode.setCurrentText('Recommended');panel._auto();app.processEvents()
            panel.grab().save(str(out/'home.png'))
            for index, name in ((3, 'cache.png'), (4, 'frame-server.png')):
                panel.tabs.setCurrentIndex(index);app.processEvents()
                panel.grab().save(str(out/name))
            panel._apply();app.processEvents()
            restore = ui.RestoreDialog(panel);restore.show();app.processEvents()
            restore.grab().save(str(out/'restore.png'))
            restore.reject();panel.reject();app.processEvents()
print('Captured Home, Restore and migrated preset list using widget.grab().')
