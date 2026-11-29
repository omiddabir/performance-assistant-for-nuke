"""All Recommended policy factors; these are estimates, not performance promises."""
FACTOR_THREADS = 1.0
FACTOR_TEXTURE = 1.0
FACTOR_RAM_CACHE = 0.95
FACTOR_DISK = 0.95
BLINK_BASELINE = 40.0
# Both shares overlap within comp cache; the RAM ledger counts comp cache only once.
PLAYBACK_PERCENT = 100
PAINT_PERCENT = 100
DISK_COMP_SHARE = 0.75
HEADROOM_DEFAULT = 0.0
HEADROOM_MAX = 50.0
VRAM_RESERVE_FRACTION = 0.20
VRAM_RESERVE_MIN_GIB = 2.0
