"""Shared configuration, validation and subprocess helpers for Forge.

This module is imported by every other server module. It deliberately has no
side effects beyond creating the forge-config directory.
"""
import os
import re
import subprocess
import sys

# ---------------------------------------------------------------------------
# Locating the app on disk
#
# Server modules in anvil-app-server are loaded from app source sent over the
# wire, so __file__ is not available. We need the app's own directory so that
# forge-config/ (the admin secret, sessions, registry, ...) lives next to the
# app and matches what run-forge.sh writes.
#
# The directory name is NOT reliable: when an app is cloned from Anvil the
# folder is named e.g. "Clone_of_Forge_3" while package_name stays "Forge".
# So we locate the app dir in this order:
#   1. The FORGE_APP_DIR env var, which run-forge.sh sets to the real dir.
#   2. A scan of sys.path entries (and their children) for an anvil.yaml whose
#      package_name matches ours — independent of what the folder is called.
#   3. As a last resort, <cwd>/<package>.
# ---------------------------------------------------------------------------

_PACKAGE = __name__.split('.')[0]
_app_dir = None


def _package_name_in(anvil_yaml_path):
    try:
        with open(anvil_yaml_path) as f:
            for line in f:
                if line.startswith('package_name:'):
                    return line.split(':', 1)[1].strip()
    except OSError:
        pass
    return None


def _looks_like_our_app(directory):
    ay = os.path.join(directory, 'anvil.yaml')
    return os.path.isfile(ay) and _package_name_in(ay) == _PACKAGE


def app_dir():
    global _app_dir
    if _app_dir is not None:
        return _app_dir

    # 1. Explicit override from run-forge.sh (unambiguous).
    env_dir = os.environ.get('FORGE_APP_DIR')
    if env_dir and os.path.isfile(os.path.join(env_dir, 'anvil.yaml')):
        _app_dir = os.path.abspath(env_dir)
        return _app_dir

    # 2. Find the app by package_name, not by folder name. Prefer a folder that
    #    is literally named after the package (the non-cloned case), then fall
    #    back to any sys.path entry/child whose anvil.yaml matches.
    for p in sys.path:
        named = os.path.join(p, _PACKAGE)
        if _looks_like_our_app(named):
            _app_dir = os.path.abspath(named)
            return _app_dir
    for p in sys.path:
        for directory in (p, *_child_dirs(p)):
            if _looks_like_our_app(directory):
                _app_dir = os.path.abspath(directory)
                return _app_dir

    # 3. Last resort.
    _app_dir = os.path.abspath(os.path.join(os.getcwd(), _PACKAGE))
    return _app_dir


def _child_dirs(parent):
    try:
        return [os.path.join(parent, d) for d in os.listdir(parent)]
    except OSError:
        return []


def config_dir():
    d = os.path.join(app_dir(), 'forge-config')
    if not os.path.isdir(d):
        os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def apps_base_dir():
    """Directory in which managed apps are cloned (default: next to Forge)."""
    configured = get_setting('apps_base_dir')
    return configured or os.path.dirname(app_dir())


# ---------------------------------------------------------------------------
# Settings (key/value pairs in forge-config/settings.json)
# ---------------------------------------------------------------------------

def get_setting(key, default=None):
    from . import _store
    value = _store.get('settings', key)
    return value if value is not None else default


def set_setting(key, value):
    from . import _store
    _store.put('settings', key, value)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

APP_NAME_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
DOMAIN_RE = re.compile(
    r'^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$', re.IGNORECASE)
ANVIL_APP_ID_RE = re.compile(r'^[A-Z0-9]{10,32}$')
BRANCH_RE = re.compile(r'^[A-Za-z0-9._/-]{1,200}$')
COMMIT_RE = re.compile(r'^[0-9a-f]{6,40}$', re.IGNORECASE)
TASK_NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,128}$')


def validate_app_name(name):
    if not isinstance(name, str) or not APP_NAME_RE.match(name):
        raise ValueError("App name may only contain letters, digits, hyphens and underscores")
    return name


def validate_domain(domain):
    if not isinstance(domain, str) or not DOMAIN_RE.match(domain):
        raise ValueError(f"'{domain}' is not a valid domain name")
    return domain.lower()


def validate_ref(ref_type, ref):
    if ref_type == 'branch':
        if not isinstance(ref, str) or not BRANCH_RE.match(ref) or ref.startswith('-'):
            raise ValueError(f"'{ref}' is not a valid branch name")
    elif ref_type == 'commit':
        if not isinstance(ref, str) or not COMMIT_RE.match(ref):
            raise ValueError(f"'{ref}' is not a valid commit hash")
    else:
        raise ValueError("ref_type must be 'branch' or 'commit'")
    return ref


def safe_app_path(name):
    """Return the validated absolute directory for a managed app."""
    validate_app_name(name)
    base = os.path.realpath(apps_base_dir())
    path = os.path.realpath(os.path.join(base, name))
    if os.path.dirname(path) != base:
        raise ValueError("App directory escapes the apps base directory")
    if path == os.path.realpath(app_dir()):
        raise ValueError("Refusing to operate on Forge's own directory")
    return path


# ---------------------------------------------------------------------------
# Subprocess helpers — always list form, never shell=True
# ---------------------------------------------------------------------------

class CommandError(Exception):
    def __init__(self, cmd, returncode, output):
        self.cmd = cmd
        self.returncode = returncode
        self.output = output
        super().__init__(f"Command failed ({returncode}): {' '.join(cmd)}\n{output[-2000:]}")


def run(cmd, check=True, timeout=120, cwd=None, env=None, input_text=None):
    """Run a command, returning its combined output. Raises CommandError on failure."""
    proc = subprocess.run(
        cmd, cwd=cwd, env=env, input=input_text,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise CommandError(cmd, proc.returncode, proc.stdout or '')
    return proc.stdout or ''


# ---------------------------------------------------------------------------
# Privileged operations all go through one root helper script (forge-helper),
# which is the only thing Forge is granted passwordless sudo for. The helper
# re-validates its inputs and hard-codes destination paths, so this is the
# entire privileged surface. See forge-helper + install.sh.
# ---------------------------------------------------------------------------

FORGE_HELPER = '/usr/local/bin/forge-helper'


def helper(*args, input_text=None, timeout=300):
    """Invoke forge-helper via sudo. Content (unit/nginx config) is passed on
    stdin via input_text rather than as a path, so nothing untrusted reaches a
    privileged file path."""
    cmd = ['sudo', '-n', get_setting('forge_helper_cmd', FORGE_HELPER)]
    cmd += [str(a) for a in args]
    return run(cmd, input_text=input_text, timeout=timeout)
