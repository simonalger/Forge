"""Create, control and inspect systemd services for managed apps."""
import datetime
import getpass
import glob
import os
import re

from . import _config

UNIT_DIR = '/etc/systemd/system'


def unit_name(app_name):
    _config.validate_app_name(app_name)
    return f"anvil-{app_name}.service"


def _anvil_app_server_cmd():
    return _config.get_setting(
        'anvil_app_server_cmd', '/home/ubuntu/env/bin/anvil-app-server')


def render_unit(app_name, app_dir, domain, port, uplink_key):
    user = _config.get_setting('service_user', getpass.getuser())
    cmd = _anvil_app_server_cmd()
    return f"""[Unit]
Description=Anvil App: {domain}
After=network.target

[Service]
User={user}
WorkingDirectory={app_dir}
ExecStart={cmd} --app {app_dir} --origin https://{domain} --ip 127.0.0.1 --port {port} --disable-tls --uplink-key {uplink_key}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
"""


def write_unit(app_name, app_dir, domain, port, uplink_key):
    _config.validate_app_name(app_name)
    content = render_unit(app_name, app_dir, domain, port, uplink_key)
    # The helper installs the unit mode 0600 owned by the Forge user, so the
    # embedded uplink key is not world-readable, and runs daemon-reload.
    _config.helper('install-unit', app_name, input_text=content)


def remove_unit(app_name):
    _config.validate_app_name(app_name)
    _config.helper('remove-unit', app_name)


def systemctl(verb, app_name):
    if verb not in ('start', 'stop', 'restart', 'enable', 'disable'):
        raise ValueError(f"Unsupported systemctl verb: {verb}")
    _config.validate_app_name(app_name)
    _config.helper('service', verb, app_name, timeout=90)


def unit_exists(app_name):
    return os.path.isfile(os.path.join(UNIT_DIR, unit_name(app_name)))


def status(app_name):
    """Live status, readable without sudo."""
    if not unit_exists(app_name):
        return {'state': 'not-deployed', 'sub': None, 'memory': None, 'uptime': None}
    try:
        out = _config.run(
            ['systemctl', 'show', unit_name(app_name),
             '--property=ActiveState,SubState,MemoryCurrent,ActiveEnterTimestamp'],
            timeout=20)
    except _config.CommandError as e:
        return {'state': 'unknown', 'sub': str(e)[:200], 'memory': None, 'uptime': None}
    props = dict(line.split('=', 1) for line in out.splitlines() if '=' in line)
    state = props.get('ActiveState', 'unknown')
    uptime = memory = None
    if state == 'active':
        ts = props.get('ActiveEnterTimestamp', '')
        started = _parse_systemd_timestamp(ts)
        if started:
            uptime = int((datetime.datetime.now(datetime.timezone.utc) - started).total_seconds())
        raw_mem = props.get('MemoryCurrent', '')
        # systemd reports 2**64-1 (and sometimes very large values) when memory
        # accounting is unavailable; treat those as "unknown" rather than ~18 EB.
        if raw_mem.isdigit() and int(raw_mem) < 2 ** 63:
            memory = int(raw_mem)
    return {'state': state, 'sub': props.get('SubState'), 'memory': memory, 'uptime': uptime}


def _parse_systemd_timestamp(ts):
    # e.g. "Thu 2026-06-11 21:14:05 UTC"
    m = re.search(r'(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) (\S+)', ts or '')
    if not m:
        return None
    try:
        naive = datetime.datetime.fromisoformat(f"{m.group(1)} {m.group(2)}")
        if m.group(3) == 'UTC':
            return naive.replace(tzinfo=datetime.timezone.utc)
        # Local timezone: compare against local clock instead.
        return naive.astimezone()
    except ValueError:
        return None


def scan_units():
    """Parse existing anvil-*.service files so Forge can rediscover deployed
    apps after a restart, and so port assignment can avoid collisions."""
    found = []
    for path in glob.glob(os.path.join(UNIT_DIR, 'anvil-*.service')):
        name = os.path.basename(path)[len('anvil-'):-len('.service')]
        try:
            with open(path) as f:
                content = f.read()
        except OSError:
            continue
        exec_match = re.search(r'^ExecStart=(.*)$', content, re.MULTILINE)
        if not exec_match:
            continue
        exec_line = exec_match.group(1)
        def _flag(flag):
            m = re.search(re.escape(flag) + r'\s+(\S+)', exec_line)
            return m.group(1) if m else None
        origin = _flag('--origin') or ''
        domain = re.sub(r'^https?://', '', origin).rstrip('/') or None
        port = _flag('--port')
        found.append({
            'name': name,
            'app_dir': _flag('--app'),
            'port': int(port) if port and port.isdigit() else None,
            'domain': domain,
            'uplink_key': _flag('--uplink-key'),
        })
    return found


def next_free_port():
    from . import _store
    used = {u['port'] for u in scan_units() if u['port']}
    for app in _store.read('apps').values():
        if app.get('port'):
            used.add(int(app['port']))
    port = 3001
    while port in used:
        port += 1
    return port
