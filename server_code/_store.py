"""Forge's persistence layer: flat JSON files instead of Data Tables.

Why: Forge keeps only a handful of tiny records (settings, sessions, the app
registry, scheduled tasks, operation progress). Storing them as JSON files in
forge-config/ means a cloned Forge needs no Data Tables setup at all, and
backing up Forge is just copying that one directory.

Concurrency: server calls and background tasks (deploys, the every-minute
scheduler) run in separate processes, so every read/write takes an fcntl
lock on a shared lock file, and writes are atomic (temp file + os.replace).
The data volumes here are tiny — one admin user — so a single global lock
is more than enough.
"""
import fcntl
import json
import os
import tempfile

from . import _config

STORES = ('settings', 'sessions', 'apps', 'scheduled_tasks', 'ops', 'metrics')


def _path(store):
    if store not in STORES:
        raise ValueError(f"Unknown store: {store}")
    return os.path.join(_config.config_dir(), f"{store}.json")


def _lock_path():
    return os.path.join(_config.config_dir(), '.store.lock')


class _locked:
    def __init__(self, exclusive=True):
        self.exclusive = exclusive

    def __enter__(self):
        self.fd = os.open(_lock_path(), os.O_WRONLY | os.O_CREAT, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX if self.exclusive else fcntl.LOCK_SH)
        return self

    def __exit__(self, *exc):
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)


def _read_unlocked(store):
    try:
        with open(_path(store)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        # A corrupt store should not brick Forge; start fresh but keep the
        # evidence for inspection.
        try:
            os.replace(_path(store), _path(store) + '.corrupt')
        except OSError:
            pass
        return {}


def _write_unlocked(store, data):
    fd, tmp = tempfile.mkstemp(dir=_config.config_dir(), prefix=f'.{store}-')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, _path(store))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read(store):
    """Return the store's contents as a dict (empty if it doesn't exist)."""
    with _locked(exclusive=False):
        return _read_unlocked(store)


def write(store, data):
    with _locked():
        _write_unlocked(store, data)


def update(store, fn):
    """Locked read-modify-write. fn receives the dict and may mutate it or
    return a replacement; the result is persisted and returned."""
    with _locked():
        data = _read_unlocked(store)
        result = fn(data)
        if result is None:
            result = data
        _write_unlocked(store, result)
        return result


def get(store, key, default=None):
    return read(store).get(key, default)


def put(store, key, value):
    def _set(data):
        data[key] = value
    update(store, _set)


def delete(store, key):
    def _del(data):
        data.pop(key, None)
    update(store, _del)
