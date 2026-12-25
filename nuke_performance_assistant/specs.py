"""Small, explicit preference catalogue; no fuzzy knob-name guessing."""
import re
from dataclasses import dataclass


def normalized(value):
    return re.sub(r'[^a-z0-9%]+', '', str(value).lower())


@dataclass(frozen=True)
class Spec:
    key: str
    title: str
    group: str
    kind: str
    labels: tuple
    low: float = 0
    high: float = 100
    restart: bool = False
    help: str = ''


SPECS = (
    Spec('threads', 'Nuke compute threads', 'CPU', 'int', (), 1, 65536,
         help='Limits CPU render threads in the main Nuke process. Too high may slow work; too low leaves fewer threads available.'),
    Spec('workers', 'Worker processes', 'Frame Server', 'int',
         ('frame server processes to run',), 1, 256, True,
         'Runs separate render processes. Too many need more RAM and GPU memory; too few allow fewer frames in parallel.'),
    Spec('frame_server', 'Use Frame Server', 'Frame Server', 'bool',
         ('render using frame server (Nuke)', 'render using frame server'),
         restart=True, help='Renders image sequences using background workers. On uses separate processes and memory; off does not use these workers.'),
    Spec('frame_timeout', 'Render timeout (minutes)', 'Frame Server', 'float',
         ('frame server render timeout',), 1, 120, False,
         'Sets the Frame Server render timeout in minutes. Too short can stop a render early; too long delays a timeout.'),
    Spec('gpu', 'Default Blink device', 'GPU', 'enum', ('default blink device',), restart=True,
         help='Selects the device used by GPU-capable Blink nodes. Choose a device with enough memory for your work; this is not a numeric limit.'),
    Spec('texture_mb', 'GPU texture cache (MB)', 'GPU', 'int',
         ('GPU texture cache size', 'GPU texture cache size (MB)'), 1, 1048576, True,
         'Limits GPU memory for cached Viewer textures. Too high leaves less memory for processing; too low holds fewer textures.'),
    Spec('blink_pct', 'Blink cache (%)', 'GPU', 'float',
         ('blink cache size %', 'blink cache size', 'blink cache size (%)'), 1, 100, True,
         'Sets the graphics memory share for Blink caching. Too high may slow processing; too low holds less cached data.'),
    Spec('blink_disabled', 'Disable Blink cache', 'GPU', 'bool', ('disable blink cache',),
         restart=True, help='Turns off reuse of cached Blink GPU data. On prevents that reuse; off permits caching within the Blink limit.'),
    Spec('comp_pct', 'Comp cache (% of system RAM)', 'Cache', 'float',
         ('comp cache size (%)', 'comp cache size (% of system memory)', 'comp cache size'), 1, 90,
         help='Limits RAM used for the comp cache. Too high leaves less RAM for processing; too low holds fewer cached frames.'),
    Spec('timeline_pct', 'Playback cache size (% of RAM)', 'Cache', 'float',
         ('playback cache size', 'playback cache size (% of system RAM)'), 1, 80,
         help='Limits the separate timeline Viewer RAM cache. Too high leaves less RAM for other work; too low holds fewer frames.'),
    Spec('playback_pct', 'Comp playback (% of comp cache)', 'Cache', 'float',
         ('comp playback cache size (% of comp cache)',), 1, 100,
         help='Sets the comp cache share available for Viewer playback. A high share allows more playback caching; a low share holds fewer frames. It overlaps the paint share.'),
    Spec('paint_pct', 'Comp paint (% of comp cache)', 'Cache', 'float',
         ('comp paint cache size (% of comp cache)',), 1, 100,
         help='Sets the comp cache share available for painting. A high share allows more paint caching; a low share holds less paint data. It overlaps the playback share.'),
    Spec('disk_gb', 'Comp disk cache (GB)', 'Cache', 'float',
         ('comp disk cache size', 'comp disk cache size (GB)'), 1, 1048576,
         help='Limits disk space for cached comp frames. Too high risks filling the drive; too low holds fewer cached frames.'),
    Spec('paint_disk_gb', 'RotoPaint disk cache (GB)', 'Cache', 'float',
         ('rotopaint cache size', 'rotopaint cache size (GB)'), 1, 1048576,
         help='Limits disk space for cached RotoPaint tiles. Too high risks filling the drive; too low holds fewer cached tiles.'),
    Spec('cache_path', 'Temporary / cache directory', 'Cache', 'path', ('temp directory',),
         restart=True, help='Chooses the folder for temporary and cached files. An inaccessible or full folder prevents saving cache files. This is a location, not a numeric limit.'),
)
BY_KEY = {s.key: s for s in SPECS}
NUMERIC_CLASSES = {'Int_Knob', 'Unsigned_Knob', 'Double_Knob', 'Scale_Knob', 'Array_Knob'}


# Exact internal identifiers observed in the native preference schema.
# Labels in Preferences may be rewritten by its UI and are not authoritative.
NATIVE_NAMES = {
    'frame_timeout': ('FrameServerRenderTimeout',),
    'frame_server': ('RenderWithFrameServer',),
    'gpu': ('selectedGPUDeviceIndex',),
    'texture_mb': ('viewer_texture_vram',),
    'blink_pct': ('BlinkCacheMemoryPercentage',),
    'blink_disabled': ('DisableBlinkCache',),
    'comp_pct': ('CacheLimit',),
    'playback_pct': ('PlaybackLimit',),
    'paint_pct': ('PaintCacheLimit',),
    'disk_gb': ('diskCacheGB',),
    'paint_disk_gb': ('PaintCacheGB',),
    'cache_path': ('DiskCachePath',),
}


def compatible(spec, knob):
    cls = knob.Class()
    if spec.kind in ('int', 'float'):
        if cls not in NUMERIC_CLASSES:
            return False
        try:
            return knob.arraySize() == 1
        except AttributeError:
            return cls != 'Array_Knob'  # Never guess the size of a generic array.
    return ((spec.kind == 'bool' and cls == 'Boolean_Knob')
            or (spec.kind == 'enum' and cls == 'Enumeration_Knob')
            or (spec.kind == 'path' and cls in ('File_Knob', 'String_Knob')))


def discover(preferences):
    """Exact internal ID first, exact label fallback, always type/shape checked."""
    found, unavailable = {}, {}
    knobs = preferences.knobs()
    for spec in SPECS:
        if spec.key == 'threads':
            continue
        named = [(name, knobs[name]) for name in NATIVE_NAMES.get(spec.key, ()) if name in knobs]
        if named:
            matches = [(name, knob) for name, knob in named if compatible(spec, knob)]
            if len(named) != 1 or len(matches) != 1:
                unavailable[spec.key] = 'Known identifier has an unexpected type/shape; left unchanged.'
                continue
        else:
            labels = {normalized(v) for v in spec.labels}
            matches = [(name, knob) for name, knob in knobs.items()
                       if normalized((knob.label() or '').replace('*', '')) in labels
                       and compatible(spec, knob)]
        if len(matches) == 1:
            found[spec.key] = matches[0]
        else:
            unavailable[spec.key] = ('Ambiguous preference; left unchanged.' if matches else
                                     'Not mapped in this build; left unchanged.')
    return found, unavailable
