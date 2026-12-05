"""Explainable starting budgets, not measured optimal settings or Foundry presets."""
import math
from .specs import normalized, BY_KEY
from .tuning import (FACTOR_THREADS, FACTOR_TEXTURE, FACTOR_RAM_CACHE, FACTOR_DISK,
                     BLINK_BASELINE, PLAYBACK_PERCENT, PAINT_PERCENT,
                     DISK_COMP_SHARE, HEADROOM_DEFAULT, HEADROOM_MAX)


PROPOSAL_GROUPS = {
    'cpu': ('threads',),
    'ram': ('comp_pct', 'timeline_pct', 'workers', 'frame_server'),
    'gpu': ('texture_mb', 'blink_pct', 'blink_disabled', 'gpu'),
    'disk': ('disk_gb', 'paint_disk_gb', 'cache_path'),
    'shape': ('playback_pct', 'paint_pct'),
}


def blocked_message(group, hw):
    if group == 'disk':
        disk = hw.get('disk', {})
        free, total = disk.get('free_gb'), disk.get('total_gb')
        if free is not None and total is not None:
            scale = 1024 ** 3 / 1e9
            reserve = max(20., total * .1)
            if free < reserve:
                return ('The cache drive has {:.2f} GB free, below the {:.2f} GB reserve. '
                        'The drive could run out of space. What you can do: free space or move the cache folder.').format(free*scale, reserve*scale)
            return ('The cache settings do not fit the remaining {:.2f} GB. '
                    'The drive could run out of space. What you can do: lower either disk cache.').format(max(0.,free-reserve)*scale)
        return 'The cache drive capacity is unknown. Safe disk sizes cannot be checked. What you can do: choose an accessible cache folder.'
    return {
        'ram': 'The memory settings cannot be confirmed as safe. Work could run out of memory. What you can do: lower the comp cache.',
        'gpu': 'The graphics memory settings cannot be confirmed as safe. GPU processing could run out of memory. What you can do: lower the GPU caches.',
        'cpu': 'The thread setting cannot be confirmed as safe. It may exceed available CPUs. What you can do: scan the computer again.',
        'shape': 'The cache shares must be between 0 and 100 percent. These values are percentages of one cache. What you can do: enter a value in that range.',
    }[group]


def gpu_vram(device, hardware):
    name = normalized(device)
    matches = [g for g in hardware.get('gpus', []) if normalized(g['name']) == name]
    if len(matches) == 1:
        return matches[0].get('vram_gb')
    return None


def recommendations(hw, current, devices, mode='Recommended', locks=(), headroom=None):
    """Recalculate from capacities, keeping coupled peers in the same plan.

    Legacy mode names are accepted for callers, but all use the one Recommended
    policy. Named custom presets are loaded by Presets, not this function.
    RAM peers solve x=f*(pool-y), y=f*(pool-x) when both are mapped/editable.
    Additional headroom scales this baseline down; it never enlarges another cache.
    """
    from .limits import ram_budget, ceilings, disk_budget, check_limits, positive
    values, reasons = {}, {}
    if mode == 'User preset':  # Legacy external callers: never modify a custom draft.
        return values, reasons
    headroom = hw.get('headroom_pct', HEADROOM_DEFAULT) if headroom is None else headroom
    if isinstance(headroom, bool) or not isinstance(headroom, (int, float)) or not math.isfinite(headroom) or not 0 <= headroom <= HEADROOM_MAX:
        raise ValueError('Leave free for other programs must be between 0 and 50 percent.')
    scale = 1 - headroom / 100.
    def put(key, value, reason):
        if key in current and key not in locks:
            values[key], reasons[key] = value, reason
    def down(value):
        return math.floor(value * 100 + 1e-9) / 100.
    def scaled(key, baseline):
        spec = BY_KEY[key]
        value = max(spec.low, min(spec.high, baseline * scale))
        return math.floor(value) if spec.kind == 'int' else down(value)
    cpus = max(1, int(hw.get('logical_cpus') or 1))
    put('threads', max(1, math.floor(FACTOR_THREADS * cpus * scale)),
        'All available logical CPUs, reduced by your other-programs allowance.')
    selected = current.get('gpu')
    options = [d for d in devices if normalized(d) not in
               ('cpu', 'usecpu', 'nogpudevice', 'none', 'default', 'automatic', 'auto')]
    if selected not in options and len(options) == 1 and 'gpu' not in locks:
        selected = options[0]
        put('gpu', selected, 'Only explicit GPU available.')
    planned = dict(current, **values)
    ram = hw.get('ram_gb')
    if 'workers' in current and 'workers' not in locks:
        count = 1
        if hw.get('worker_ram_confirmed') is True and positive(ram):
            gpu_active = normalized(selected or '') not in ('', 'cpu', 'usecpu', 'none')
            desired = (current['workers'] if gpu_active and current.get('frame_server') else
                       (1 if gpu_active else max(1, cpus // 4)))
            minimum = dict(planned, comp_pct=BY_KEY['comp_pct'].low, workers=1)
            if 'timeline_pct' in current and 'timeline_pct' not in locks:
                minimum['timeline_pct'] = BY_KEY['timeline_pct'].low
            count = max(1, min(desired, int(ceilings(hw, minimum)['workers'][0])))
        planned['workers'] = count
        put('workers', max(1, math.floor(count * scale)), 'One worker until a representative peak is confirmed.'
            if hw.get('worker_ram_confirmed') is not True else 'Workers share the total RAM allowance.')
    # Use baseline worker count here: lowering workers for headroom must not
    # unintentionally raise the recommended comp/timeline values.
    ledger = ram_budget(hw, planned)
    if ledger['known']:
        keys = [k for k in ('comp_pct', 'timeline_pct') if k in current and k not in locks]
        pool = 100 * (ram - ledger['os_reserve'] - ledger['processing_reserve'] -
                      ledger['worker_count'] * ledger['peak']) / ram
        if len(keys) == 2:
            baseline = FACTOR_RAM_CACHE * max(0, pool) / (1 + FACTOR_RAM_CACHE)
            for key in keys:
                put(key, scaled(key, baseline), '95% of the jointly computed RAM limit, reduced for other programs.')
        elif keys:
            key = keys[0]
            cap = ceilings(hw, planned)[key][0]
            put(key, scaled(key, FACTOR_RAM_CACHE * cap), '95% of the shared RAM limit, reduced for other programs.')
    for key, share in (('playback_pct', PLAYBACK_PERCENT), ('paint_pct', PAINT_PERCENT)):
        put(key, share, 'Overlapping share of comp cache; no additional RAM allocation.')
    vram = gpu_vram(selected, hw) if selected else None
    if positive(vram):
        baseline = dict(planned, blink_disabled=False)
        baseline.setdefault('blink_pct', BLINK_BASELINE)
        if 'blink_pct' in current and 'blink_pct' not in locks:
            baseline['blink_pct'] = BLINK_BASELINE
            put('blink_pct', BLINK_BASELINE, '40% Blink baseline.')
        cap = ceilings(hw, baseline)['texture_mb'][0]
        put('texture_mb', scaled('texture_mb', FACTOR_TEXTURE * cap), 'Full texture limit at the baseline Blink share, reduced for other programs.')
    budget = disk_budget(hw)
    if budget is not None:
        keys = [k for k in ('disk_gb', 'paint_disk_gb') if k in current and k not in locks]
        fixed = sum(current.get(k, 0) for k in ('disk_gb', 'paint_disk_gb') if k not in keys)
        allowance = max(0, budget - fixed) * FACTOR_DISK
        for key in keys:
            share = (DISK_COMP_SHARE if key == 'disk_gb' else 1 - DISK_COMP_SHARE) if len(keys) == 2 else 1
            put(key, scaled(key, allowance * share), '95% of the joint disk allowance, split 75/25 and reduced for other programs.')
    planned = dict(current, **values)
    # Validate each independent group against current peers, never against a
    # failing group elsewhere. A rejected group is omitted, preserving its values.
    blocked = {}
    for group, keys in PROPOSAL_GROUPS.items():
        peers = {k: planned[k] for k in keys if k in planned}
        if not peers:
            continue
        if group == 'shape':
            errors = [k for k, v in peers.items() if not isinstance(v, (int, float))
                      or not math.isfinite(v) or not 0 <= v <= 100]
        else:
            errors = check_limits(peers, current, hw)
        unknown = ((group == 'ram' and not ledger['known'])
                   or (group == 'gpu' and not vram)
                   or (group == 'disk' and budget is None))
        if errors or unknown:
            blocked[group] = blocked_message(group, hw)
            for key in keys:
                values.pop(key, None)
                reasons.pop(key, None)
    # A machine unable to fit even the base OS/processing reserves has no useful
    # complete operating configuration, irrespective of its peripheral capacities.
    if ledger['known'] and ledger['os_reserve'] + ledger['processing_reserve'] > ledger['ram']:
        message = 'This computer cannot fit the minimum system memory allowance. There is no room for safe cache suggestions. What you can do: use a computer with more RAM.'
        blocked = {g: message for g, keys in PROPOSAL_GROUPS.items() if any(k in current for k in keys)}
        values = {}
    if blocked:
        reasons['blocked_groups'] = blocked
    if not values:
        reasons['blocked'] = 'No automatic changes are available. ' + (' '.join(blocked.values()) if blocked else 'Unlock a setting or choose another preset.')
    return values, reasons


def validate(values, current, hw, devices, restoring=False):
    errors, warnings = [], []
    merged = dict(current, **values)
    for key, value in values.items():
        spec = BY_KEY.get(key)
        if not spec:
            errors.append('Unknown setting: ' + key)
            continue
        if spec.kind in ('int', 'float'):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                errors.append(spec.title + ': expected a finite number. Nuke cannot use this value. What you can do: enter a number in the shown range.')
            elif not spec.low <= value <= spec.high or (spec.kind == 'int' and value != int(value)):
                errors.append(spec.title + ': value outside the supported range. Nuke settings cannot be saved safely. What you can do: enter a value in the shown range.')
        elif spec.kind == 'enum' and value not in devices:
            errors.append('GPU is no longer offered by this Nuke build. This device cannot be selected. What you can do: choose a listed GPU.')
        elif spec.kind == 'bool' and not isinstance(value, bool):
            errors.append(spec.title + ': expected true/false. Nuke cannot use this switch value. What you can do: select or clear the checkbox.')
    if errors:
        return errors, warnings
    if merged.get('threads', 1) > hw.get('logical_cpus', 1):
        errors.append('Compute thread limit exceeds the detected logical CPUs. More threads may slow work. What you can do: lower the thread count.')
    if merged.get('workers', 1) > 1:
        warnings.append('Multiple Frame Server workers each need memory. Together they could run out of RAM or GPU memory. What you can do: test one worker on a representative shot.')
    if merged.get('comp_pct', 0) + merged.get('timeline_pct', 0) > 80:
        warnings.append('Comp and timeline caches together allow over 80% of RAM. Other processing also needs memory. What you can do: lower either memory cache.')
    if merged.get('comp_pct', 0) >= 80:
        warnings.append('Comp cache does not limit all Nuke memory use. Nodes and plugins need additional memory. What you can do: leave RAM free for processing.')
    available = hw.get('available_gb')
    peak = hw.get('worker_ram_gb', 8.)
    if isinstance(available, (int, float)) and math.isfinite(available) and available >= 0 and isinstance(peak, (int, float)) and math.isfinite(peak) and peak > 0:
        needed = merged.get('workers', 0) * peak
        if needed > available:
            warnings.append('Only {:.2f} GB free right now. Workers may need {:.2f} GB and could run out of memory. What you can do: close other programs before rendering.'.format(available, needed))
    free = hw.get('disk', {}).get('free_gb')
    if any(k in values for k in ('disk_gb', 'paint_disk_gb')):
        if free is None:
            errors.append('Free space cannot be checked for the cache folder. Safe disk sizes cannot be checked. What you can do: choose an accessible cache folder.')
        elif merged.get('disk_gb', 0) + merged.get('paint_disk_gb', 0) > free * (1024 ** 3 / 1e9) * 0.8:
            warnings.append('The disk caches allow over 80% of currently free space. Existing cache use is not measured, so the drive could fill. What you can do: lower either disk cache.')
    vram = gpu_vram(merged.get('gpu', ''), hw)
    if any(k in values for k in ('texture_mb', 'blink_pct')):
        if vram:
            if merged.get('texture_mb', 0) / 1024 > vram * 0.8:
                errors.append('Texture cache alone exceeds 80% of graphics memory. Display and processing also need memory. What you can do: lower the texture cache.')
            if merged.get('texture_mb', 0) / 1024 + vram * merged.get('blink_pct', 0) / 100 > vram * 0.8:
                warnings.append('Texture and Blink caches together allow over 80% of graphics memory. Display and processing also need memory. What you can do: lower either GPU cache.')
        else:
            warnings.append('No memory information for this GPU; GPU cache limits are not changed. Safe increases cannot be checked. What you can do: select a GPU with known memory.')
    if restoring:
        warnings.extend(errors)
        errors = []
    return errors, warnings
