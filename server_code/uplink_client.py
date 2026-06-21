"""Run Uplink operations against managed apps in a clean subprocess.

See _uplink_worker.py for why a subprocess is required. The connection goes
to the app's local port (ws://127.0.0.1:<port>/_/uplink), so it works even
if DNS or the TLS certificate is broken.
"""
import json
import os
import subprocess
import sys

from . import _config, _store


class UplinkError(Exception):
    pass


def _worker_path():
    return os.path.join(_config.app_dir(), 'server_code', '_uplink_worker.py')


def _app_uplink_target(name):
    _config.validate_app_name(name)
    app = _store.get('apps', name)
    if app is None:
        raise ValueError(f"Unknown app: {name}")
    if not app.get('port'):
        raise UplinkError(f"'{name}' is not deployed yet, so it has no Uplink to connect to")
    if not app.get('uplink_key'):
        raise UplinkError(f"'{name}' has no Uplink key. Redeploy it from Forge to assign one.")
    return f"ws://127.0.0.1:{int(app['port'])}/_/uplink", app['uplink_key']


def call_app(name, op, params=None, timeout=60):
    """Connect to a managed app's Uplink, run one operation, disconnect."""
    url, key = _app_uplink_target(name)
    request = json.dumps({'url': url, 'key': key, 'op': op, 'params': params or {}})
    try:
        proc = subprocess.run(
            [sys.executable, _worker_path()],
            input=request, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise UplinkError(f"Uplink call to '{name}' timed out after {timeout}s")
    out = (proc.stdout or '').strip().splitlines()
    payload = None
    for line in reversed(out):
        line = line.strip()
        if line.startswith('{'):
            try:
                payload = json.loads(line)
                break
            except ValueError:
                continue
    if payload is None:
        detail = (proc.stderr or proc.stdout or '')[-800:]
        raise UplinkError(f"Uplink worker produced no result. {detail}")
    if not payload.get('ok'):
        raise UplinkError(payload.get('error') or 'Unknown uplink error')
    return payload.get('result')
