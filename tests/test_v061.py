"""0.6.1 regressions: independent arithmetic, real storage and offscreen UI."""
import copy
import json
import math
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime
from test_core import hardware, current, FakeNuke
from nuke_performance_assistant.policy import recommendations, validate
from nuke_performance_assistant.limits import ceilings, check_limits, ram_budget
from nuke_performance_assistant.presets import Presets, LEGACY_NAMES
from nuke_performance_assistant.storage import Store
from nuke_performance_assistant.backend import Controller


class RecommendationTests(unittest.TestCase):
    def test_exact_resource_factors_and_shared_ram_solution(self):
        h = hardware(); h.update(ram_gb=128, worker_ram_confirmed=False, worker_ram_gb=8)
        c = current(); c['frame_server'] = False
        v, why = recommendations(h, c, [c['gpu']])
        self.assertEqual(v['threads'], 16)
        self.assertEqual(v['workers'], 1)
        self.assertNotIn('frame_server', v)
        self.assertEqual(v['blink_pct'], 40)
        self.assertEqual(v['texture_mb'], math.floor(16 * .4 * 1024))
        self.assertEqual((v['playback_pct'], v['paint_pct']), (100, 100))
        pool = 100 * (128 - 12.8 - 12.8 - 8) / 128
        each = math.floor((.95 * pool / 1.95) * 100) / 100
        self.assertEqual((v['comp_pct'], v['timeline_pct']), (each, each))
        allowance = .95 * (400 - 100) * 1024**3 / 1e9
        self.assertEqual(v['disk_gb'], math.floor(allowance * .75 * 100) / 100)
        self.assertEqual(v['paint_disk_gb'], math.floor(allowance * .25 * 100) / 100)
        del c['timeline_pct']
        v, _ = recommendations(h, c, [c['gpu']])
        cap = ceilings(h, dict(c, workers=1))['comp_pct'][0]
        self.assertEqual(v['comp_pct'], math.floor(.95 * cap * 100) / 100)

    def test_small_and_large_vram_floor_and_unknown(self):
        for vram in (6, 8, 24):
            h = hardware(); h['gpus'][0]['vram_gb'] = vram
            c = current(); c['blink_pct'] = 40
            cap = math.floor((vram - max(.2 * vram, 2) - .4 * vram) * 1024)
            self.assertEqual(ceilings(h, c)['texture_mb'][0], cap)
            v, _ = recommendations(h, c, [c['gpu']])
            self.assertEqual(v['texture_mb'], cap)
            self.assertLessEqual(v['texture_mb']/1024 + vram*v['blink_pct']/100, vram-max(.2*vram, 2))
            self.assertTrue(check_limits({'texture_mb': cap + 1}, c, h))
        h['gpus'] = []
        v, _ = recommendations(h, c, [c['gpu']])
        for key in ('texture_mb', 'blink_pct', 'gpu'):
            self.assertNotIn(key, v)

    def test_worker_ceiling_independent_of_available_ram_and_warning(self):
        h=hardware(); h.update(worker_ram_gb=8, ram_gb=128, worker_ram_confirmed=True)
        c=current(); c.update(comp_pct=25, timeline_pct=5, workers=4)
        caps=[]
        for free in (0, 1, 31.9, 32, 100, None):
            h['available_gb']=free
            caps.append(ceilings(h,c)['workers'][0])
            warnings=validate({},c,h,[c['gpu']])[1]
            self.assertEqual(any(w.startswith('Only ') for w in warnings), free is not None and free < 32)
        self.assertEqual(len(set(caps)),1)
        self.assertEqual(caps[0],8)

    def test_headroom_and_factor_sweep(self):
        rng=random.Random(6101); checks=0
        for index in range(320):
            h=hardware(); h.update(ram_gb=rng.randint(16,1024), logical_cpus=rng.randint(2,128),
                                  worker_ram_gb=rng.choice((1.,8.,16.)),worker_ram_confirmed=bool(index%2))
            h['gpus'][0]['vram_gb']=rng.choice((4,6,8,24,48))
            h['disk']={'free_gb':rng.uniform(5,4000),'total_gb':5000}
            c=current(); c['frame_server']=False
            for factor in (.5,.95,1.):
                with patch.multiple('nuke_performance_assistant.policy', FACTOR_THREADS=factor,
                                    FACTOR_TEXTURE=factor, FACTOR_RAM_CACHE=factor, FACTOR_DISK=factor):
                    previous=None
                    for headroom in (0,12.5,25,50):
                        v, reasons=recommendations(h,c,[c['gpu']],headroom=headroom)
                        self.assertFalse(check_limits(v,c,h))
                        merged=dict(c,**v)
                        if 'comp_pct' in v:
                            ram=h['ram_gb']; peak=h['worker_ram_gb']
                            used=2*max(4,ram*.1)+ram*(merged['comp_pct']+merged['timeline_pct'])/100+merged['workers']*peak
                            self.assertLessEqual(used,ram+1e-8)
                        if previous:
                            for key in ('threads','workers','comp_pct','timeline_pct','texture_mb','blink_pct','disk_gb','paint_disk_gb'):
                                if key in v and key in previous: self.assertLessEqual(v[key],previous[key])
                        self.assertEqual(v['threads'],max(1,math.floor(factor*h['logical_cpus']*(1-headroom/100))))
                        previous=v; checks+=1
        print('RECOMMENDED FACTOR SWEEP seed=6101 hardware=320 factors=3 headroom=4 cases={}'.format(checks),flush=True)

    def test_disk_warning_uses_decimal_gb_like_setting_values(self):
        h=hardware();h['disk']['free_gb']=500
        c=current();c.update(disk_gb=306.01,paint_disk_gb=102)
        warnings=validate({'disk_gb':306.01},c,h,[c['gpu']])[1]
        self.assertFalse(any('80% of currently free' in w for w in warnings))
        warnings=validate({'disk_gb':400},c,h,[c['gpu']])[1]
        self.assertTrue(any('80% of currently free' in w for w in warnings))

    def test_headroom_validation(self):
        for value in (-1,51,float('nan'),True,'20'):
            with self.assertRaises(ValueError): recommendations(hardware(),current(),[],headroom=value)


class MigrationTests(unittest.TestCase):
    def test_migration_preserves_values_selection_metadata_and_is_once(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'presets.json'
            data={'schema':1,'selected':'Comp focused','presets':{name:{'threads':i+2} for i,name in enumerate(LEGACY_NAMES)},
                  'worker_ram_gb':{'Comp focused':12},'worker_ram_confirmed':{'Comp focused':True}}
            path.write_text(json.dumps(data))
            p=Presets(d)
            self.assertEqual(p.selected,'My Comp focused (migrated)')
            self.assertEqual(p.names()[0],'Recommended')
            for i,name in enumerate(LEGACY_NAMES):
                self.assertEqual(p.profiles['My {} (migrated)'.format(name)],{'threads':i+2})
            self.assertTrue(p.confirmed[p.selected]); self.assertEqual(p.planning[p.selected],12)
            before=path.read_bytes()
            q=Presets(d)
            self.assertEqual(q.profiles,p.profiles); self.assertEqual(path.read_bytes(),before)
            self.assertFalse((Path(d)/'preferences17.1.nk').exists())

    def test_collision_and_missing_selected_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'presets.json'
            path.write_text(json.dumps({'schema':1,'selected':'Missing','presets':{
                'Shared':{'threads':2},'My Shared (migrated)':{'threads':3}, 'Recommended':{'threads':4}}}))
            p=Presets(d)
            self.assertEqual(p.selected,'Recommended')
            self.assertEqual(p.profiles['My Shared (migrated)']['threads'],3)
            self.assertEqual(p.profiles['My Shared (migrated 2)']['threads'],2)
            self.assertEqual(p.profiles['My Recommended (migrated)']['threads'],4)
            self.assertNotIn('Recommended',p.profiles)

    def test_protected_recalculation_custom_selection_and_delete(self):
        with tempfile.TemporaryDirectory() as d:
            p=Presets(d)
            for operation in (lambda:p.save('Recommended',{}),lambda:p.rename('Recommended','X'),lambda:p.delete('Recommended')):
                with self.assertRaises(ValueError): operation()
            h=hardware(); a=p.load('Recommended',current(),h,[])
            h['logical_cpus']=32
            self.assertEqual(p.load('Recommended',current(),h,[])['threads'],32)
            self.assertEqual(a['threads'],16)
            p.save('My work',{'threads':6},headroom_pct=25)
            p.select('Recommended'); p.select('My work')
            self.assertEqual(Presets(d).selected,'My work')
            self.assertEqual(Presets(d).headroom['My work'],25)
            p.rename('My work','New'); self.assertEqual(Presets(d).headroom['New'],25)
            p.delete('New'); self.assertEqual(Presets(d).selected,'Recommended')


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.env=patch.dict(os.environ,{'NPA_NUKE_DIR':self.tmp.name});self.env.start();self.addCleanup(self.env.stop)
        self.nuke=FakeNuke(); self.c=Controller(self.nuke)

    def test_backup_all_values_precedes_any_setting_write(self):
        before=self.c.current(); real=self.c._set
        def set_value(key,value):
            entries=self.c.store.setting_backups()
            self.assertEqual(entries[0]['values'],before)
            self.assertEqual(entries[0]['nuke_version'],'17.1')
            self.assertEqual(entries[0]['tool_version'],'0.6.2-preview')
            return real(key,value)
        with patch.object(self.c,'_set',side_effect=set_value):
            self.c.apply({'threads':8},hardware(),[],'Recommended',warnings_accepted=True)
        self.assertNotIn('unrelated',self.c.store.setting_backups()[0]['values'])

    def test_backup_failure_changes_nothing(self):
        before=self.c.current()
        with patch.object(self.c.store,'save_settings',side_effect=OSError('backup full')):
            with self.assertRaises(OSError): self.c.apply({'threads':8},hardware(),[],'Recommended',warnings_accepted=True)
        self.assertEqual(self.c.current(),before);self.assertFalse(self.c.store.native.exists())

    def test_same_second_collision_newest_first_and_twenty_retained(self):
        real=datetime
        with patch('nuke_performance_assistant.storage.datetime') as dt:
            dt.now.return_value=real(2026,1,1,12,30)
            dt.fromisoformat.side_effect=real.fromisoformat
            dt.strptime.side_effect=real.strptime
            for i in range(25): self.c.store.save_settings({'threads':i+1},'0.6.1-preview','17.1')
            entries=self.c.store.setting_backups()
        self.assertEqual(len(entries),20)
        self.assertEqual(entries[0]['values']['threads'],25)
        self.assertEqual(entries[-1]['values']['threads'],6)
        self.assertEqual(entries[0]['label'],'2026-01-01 12:30')

    def test_folder_retention_unrelated_files_and_symlinks_untouched(self):
        root=self.c.store.folder/'backups';root.mkdir(parents=True)
        for i in range(25):
            path=root/('20260101-1200{:02d}-1234abcd'.format(i));path.mkdir();(path/'state.json').write_text('{}')
        (root/'notes.json').write_text('keep')
        outside=Path(self.tmp.name)/'outside';outside.mkdir();(outside/'valuable').write_text('keep')
        link=root/'20200101-120000-abcdefab';link.symlink_to(outside,target_is_directory=True)
        subtree=root/'20200102-120000-abcdefab';subtree.mkdir();(subtree/'redirect').symlink_to(outside,target_is_directory=True)
        self.c.store.prune_backups()
        self.assertEqual(len(list(root.glob('20260101-*'))),20)
        self.assertEqual((outside/'valuable').read_text(),'keep')
        self.assertTrue(link.is_symlink()); self.assertTrue((subtree/'redirect').is_symlink())
        self.assertEqual((root/'notes.json').read_text(),'keep')

    def test_windows_junction_attribute_is_treated_as_link(self):
        from types import SimpleNamespace
        from nuke_performance_assistant.storage import is_link
        with patch.object(Path, 'is_symlink', return_value=False), patch.object(Path, 'lstat', return_value=SimpleNamespace(st_file_attributes=0x400)):
            self.assertTrue(is_link(Path(self.tmp.name)/'junction'))

    def test_symlink_backup_root_rejected(self):
        self.c.store.folder.mkdir(parents=True)
        outside=Path(self.tmp.name)/'outside';outside.mkdir()
        (self.c.store.folder/'backups').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(RuntimeError): self.c.apply({'threads':8},hardware(),[],'Recommended',warnings_accepted=True)
        self.assertEqual(list(outside.iterdir()),[]);self.assertEqual(self.c.current()['threads'],16)

    def test_selected_older_backup_roundtrip_and_thread_persistence(self):
        before=self.c.current()
        self.c.apply({'threads':8,'comp_pct':40},hardware(),[],'Recommended',warnings_accepted=True)
        original=self.c.store.setting_backups()[0]['values']
        self.c.apply({'threads':6,'comp_pct':30},hardware(),[],'Recommended',warnings_accepted=True)
        self.c.apply(original,hardware(),[],'Recommended',warnings_accepted=True,restoring=True,backup_restore=True)
        self.assertEqual(self.c.current(),before)
        self.assertEqual(self.c.state['threads'],16)
        self.assertEqual(len(self.c.store.setting_backups()),3)

    def test_restore_hardware_limits_are_warnings_invalid_types_still_errors(self):
        h=hardware();h.update(logical_cpus=2,ram_gb=16,worker_ram_gb=8,worker_ram_confirmed=False)
        target={'threads':16,'comp_pct':90,'workers':8}
        errors,warnings=self.c.check(target,h,restoring=True)
        self.assertFalse(errors);self.assertTrue(any('The memory plan needs' in w for w in warnings))
        with self.assertRaisesRegex(ValueError,'Review warnings'):self.c.apply(target,h,[],'Recommended',restoring=True)
        self.c.apply(target,h,[],'Recommended',restoring=True,warnings_accepted=True,backup_restore=True)
        self.assertEqual(self.c.current()['workers'],8)
        self.assertTrue(self.c.check({'workers':'bad'},h,restoring=True)[0])
