"""Plain text presentation shared by overview and save confirmation."""
from .specs import SPECS

def format_value(value):
    if value is None:
        return 'Unknown'
    if isinstance(value, bool):
        return 'On' if value else 'Off'
    if isinstance(value, float):
        return '{:.2f}'.format(value).rstrip('0').rstrip('.')
    return str(value)

def equivalent(old, new):
    if isinstance(old, bool) or isinstance(new, bool):
        return type(old) is type(new) and old == new
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return abs(old - new) <= max(0.0001, abs(old) * 1e-6)
    return old == new

def change_summary(current, proposed):
    lines = []
    for spec in SPECS:
        key = spec.key
        if key not in proposed or key not in current:
            continue
        old, new = current[key], proposed[key]
        if not equivalent(old, new):
            lines.append('{}: {} -> {}{}'.format(spec.title, format_value(old),
                format_value(new), ' (restart)' if spec.restart else ''))
    return '\n'.join(lines) if lines else 'No setting changes.'


def message_fields(message):
    """Associate human-readable causes with controls, without changing validation."""
    text = message.lower()
    if 'memory plan needs' in text or 'comp and timeline' in text:
        return ('comp_pct', 'timeline_pct', 'workers', 'frame_server')
    if 'two disk caches' in text or 'disk caches' in text or 'cache drive' in text or 'cache folder' in text:
        return ('disk_gb', 'paint_disk_gb', 'cache_path')
    if 'texture and blink' in text or 'no memory information for this gpu' in text:
        return ('texture_mb', 'blink_pct', 'gpu')
    for spec in SPECS:
        if spec.title.lower() in text:
            return (spec.key,)
    if 'worker' in text: return ('workers', 'frame_server')
    if 'texture cache' in text: return ('texture_mb',)
    if 'comp cache' in text: return ('comp_pct',)
    if 'thread' in text: return ('threads',)
    return ()


def review_messages(errors, warnings):
    """One item per related cause, errors first. Keep all distinct information."""
    groups = []
    indices = {}
    ram_over = any(m.startswith('The memory plan needs') for m in list(errors) + list(warnings))
    for severity, messages in (('error', errors), ('warning', warnings)):
        for message in messages:
            fields = message_fields(message)
            if any(k in fields for k in ('comp_pct', 'timeline_pct')):
                cause = 'ram'
            elif any(k in fields for k in ('disk_gb', 'paint_disk_gb', 'cache_path')):
                cause = 'disk'
            elif any(k in fields for k in ('texture_mb', 'blink_pct', 'gpu')):
                cause = 'gpu'
            elif 'workers' in fields:
                cause = 'ram' if 'shared RAM allowance' in message or (ram_over and 'safe maximum of 0.' in message) else 'workers'
            elif 'threads' in fields: cause = 'threads'
            else: cause = message
            if cause not in indices:
                indices[cause] = len(groups)
                groups.append(dict(severity=severity, fields=set(), messages=[]))
            item = groups[indices[cause]]
            item['fields'].update(fields)
            if message not in item['messages']: item['messages'].append(message)
    for item in groups:
        # A full RAM explanation already covers derived cache/worker size errors.
        complete = next((m for m in item['messages'] if m.startswith('The memory plan needs')), None)
        if complete:
            item['messages'] = [complete] + [m for m in item['messages']
                if m != complete and 'exceeds the safe maximum' not in m]
        item['text'] = '\n'.join(item['messages'])
    return groups
