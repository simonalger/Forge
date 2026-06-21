"""Discover @anvil.server.background_task functions in a managed app's source.

Forge has the app's files on disk, so no Uplink call is needed: we scan the
server code for the decorator and take the name from the following def.
"""
import os
import re

from . import _config
from .auth import authenticated

_DECORATOR_RE = re.compile(r'^\s*@anvil\.server\.background_task\s*(\(.*\))?\s*$')
_DEF_RE = re.compile(r'^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(')


def discover_background_tasks(app_dir):
    names = []
    server_dir = os.path.join(app_dir, 'server_code')
    if not os.path.isdir(server_dir):
        return names
    for root, _dirs, files in os.walk(server_dir):
        for fname in files:
            if not fname.endswith('.py'):
                continue
            try:
                with open(os.path.join(root, fname), encoding='utf-8', errors='replace') as f:
                    source_lines = f.readlines()
            except OSError:
                continue
            pending_decorator = False
            for line in source_lines:
                if _DECORATOR_RE.match(line):
                    pending_decorator = True
                    continue
                if pending_decorator:
                    m = _DEF_RE.match(line)
                    if m:
                        if m.group(1) not in names:
                            names.append(m.group(1))
                        pending_decorator = False
                    elif line.strip() and not line.strip().startswith('@'):
                        pending_decorator = False
    return sorted(names)


@authenticated
def list_available_tasks(name):
    from .apps import get_app_record
    app = get_app_record(name)
    return discover_background_tasks(app['app_dir'])
