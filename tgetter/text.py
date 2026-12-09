"""Formatting of sizes, durations and times for people. Shared by both windows."""

import time


def fmt_bytes(n):
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.2f} {unit}'
        n /= 1024


def fmt_time(seconds):
    if seconds is None or seconds < 0 or seconds == float('inf'):
        return '—'
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f'{h}:{m:02}:{s:02}' if h else f'{m}:{s:02}'


def fmt_eta(seconds):
    """'About 4 min left' style, for people rather than for logs."""
    if seconds is None or seconds < 0 or seconds == float('inf'):
        return ''
    if seconds < 45:
        return 'Less than a minute left'
    minutes = round(seconds / 60)
    if minutes < 60:
        return f'About {minutes} min left'
    hours, minutes = divmod(minutes, 60)
    return f'About {hours} h {minutes:02} min left'


def fmt_ts(ts):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(ts)) if ts else '—'
