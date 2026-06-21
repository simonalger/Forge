"""Small UI helpers shared by Forge forms.

Styling is done through Anvil roles, which map to Tailwind @apply rules in
the <style type="text/tailwindcss"> block configured in anvil.yaml.
"""
import anvil

STATE_CHIPS = {
    'active': ('running', 'f-chip-ok'),
    'failed': ('failed', 'f-chip-bad'),
    'activating': ('starting', 'f-chip-warn'),
    'deactivating': ('stopping', 'f-chip-warn'),
    'inactive': ('stopped', 'f-chip-muted'),
    'not-deployed': ('not deployed', 'f-chip-muted'),
}


def current_theme():
    try:
        from anvil.js.window import localStorage
        return localStorage.getItem('forge_theme') or 'dark'
    except Exception:
        return 'dark'


def set_theme(theme):
    """Apply 'dark' or 'light' and remember the choice."""
    try:
        from anvil.js.window import document, localStorage
        localStorage.setItem('forge_theme', theme)
        if theme == 'dark':
            document.documentElement.classList.add('dark')
        else:
            document.documentElement.classList.remove('dark')
    except Exception:
        pass


def toggle_theme():
    theme = 'light' if current_theme() == 'dark' else 'dark'
    set_theme(theme)
    return theme


def notify(message, style='success', timeout=4):
    anvil.Notification(str(message), style=style, timeout=timeout).show()


def copy_to_clipboard(text):
    """Copy text to the clipboard via the browser API, with a notification."""
    text = '' if text is None else str(text)
    try:
        from anvil.js.window import navigator
        navigator.clipboard.writeText(text)
        notify("Copied to clipboard", timeout=2)
    except Exception:
        notify("Couldn't copy automatically — select the text and press Ctrl/Cmd-C",
               style='warning', timeout=4)


def copy_button(get_text, tooltip="Copy to clipboard"):
    """A small icon button that copies get_text (a string or a callable returning
    one) to the clipboard when clicked."""
    btn = anvil.Button(icon='fa:clipboard', role='f-btn-icon', tooltip=tooltip)
    btn.add_event_handler(
        'click', lambda **e: copy_to_clipboard(get_text() if callable(get_text) else get_text))
    return btn


def show_error(exc_or_message):
    msg = str(exc_or_message)
    if ': ' in msg and msg.split(':', 1)[0].endswith('Error'):
        msg = msg.split(': ', 1)[1]
    anvil.Notification(msg, style='danger', timeout=8).show()


def chip(state_or_text, kind=None):
    """A status chip. Pass a systemd state (mapped to colours) or text+kind."""
    if kind is None:
        label, role = STATE_CHIPS.get(state_or_text, (state_or_text or '?', 'f-chip-muted'))
    else:
        label, role = state_or_text, f'f-chip-{kind}'
    return anvil.Label(text=label, role=role)


def status_chip(status):
    return chip((status or {}).get('state', 'unknown'))


def field_label(text):
    return anvil.Label(text=text, role='f-field-label')


def fmt_uptime(seconds):
    if seconds is None:
        return '—'
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def fmt_memory(num_bytes):
    if not num_bytes:
        return '—'
    mb = num_bytes / (1024 * 1024)
    return f"{mb/1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"


def fmt_dt(value):
    """Format a datetime (or ISO string) as 'YYYY-MM-DD HH:MM UTC'."""
    if value is None:
        return '—'
    if isinstance(value, str):
        text = value.replace('T', ' ')
        return text[:16] + ' UTC' if len(text) >= 16 else text
    try:
        return value.strftime('%Y-%m-%d %H:%M UTC')
    except Exception:
        return str(value)


def describe_schedule(task):
    n = int(task.get('schedule_interval') or 1)
    stype = task.get('schedule_type')
    unit = {'minutes': 'minute', 'hours': 'hour', 'days': 'day', 'weeks': 'week'}.get(stype, stype)
    every = f"every {n} {unit}s" if n != 1 else f"every {unit}"
    if stype == 'days' and task.get('time_of_day'):
        every += f" at {task['time_of_day']} UTC"
    if stype == 'weeks':
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        dow = task.get('day_of_week')
        if dow is not None:
            every += f" on {days[int(dow) % 7]}"
        if task.get('time_of_day'):
            every += f" at {task['time_of_day']} UTC"
    return every


def confirm_dialog(text, title="Are you sure?", ok_label="Confirm"):
    return anvil.confirm(text, title=title,
                         buttons=[(ok_label, True), ("Cancel", False)])


def value_to_text(value):
    """Render a cell value for the data tables grid (full text)."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (dict, list)):
        import json
        return json.dumps(value)
    return str(value)


def cell_display(value, limit=50):
    """A short preview of a cell value, truncated so a long simpleObject/JSON
    value can't blow up the row. The full value is still used when editing."""
    text = value_to_text(value).replace('\n', ' ')
    if len(text) > limit:
        text = text[:limit].rstrip() + '…'
    return text
