"""Global settings (General, SSH key, SMTP) exposed to the client."""
import os

from . import _config, git_ops
from .auth import authenticated

# Sensitive roots we won't let apps be cloned into / deleted from.
_FORBIDDEN_BASE_DIRS = {'/', '/etc', '/home', '/root', '/usr', '/var', '/bin',
                        '/boot', '/dev', '/lib', '/proc', '/sys', '/tmp'}


def _validate_apps_base_dir(path):
    path = (path or '').strip()
    if not path:
        return None  # use the default (parent of the Forge dir)
    if not os.path.isabs(path):
        raise ValueError("Apps directory must be an absolute path")
    real = os.path.realpath(path)
    if real in _FORBIDDEN_BASE_DIRS:
        raise ValueError(f"{real} is too sensitive to use as the apps directory")
    if not os.path.isdir(real):
        raise ValueError(f"Apps directory does not exist: {real}")
    if not os.access(real, os.W_OK):
        raise ValueError(f"Apps directory is not writable by Forge: {real}")
    return real


@authenticated
def get_settings():
    smtp = dict(_config.get_setting('smtp') or {})
    smtp['has_password'] = bool(smtp.pop('password', None))
    global_key = (_config.get_setting('global_ssh_key') or '').strip()
    public_key = None
    if global_key:
        try:
            public_key = git_ops.public_key_from_private(global_key)
        except Exception as e:
            public_key = f"(could not derive public key: {e})"
    return {
        'admin_email': _config.get_setting('admin_email') or '',
        'anvil_email': _config.get_setting('anvil_email') or '',
        'apps_base_dir': _config.apps_base_dir(),
        'apps_base_dir_configured': _config.get_setting('apps_base_dir') or '',
        'anvil_app_server_cmd': _config.get_setting(
            'anvil_app_server_cmd', '/home/ubuntu/env/bin/anvil-app-server'),
        'has_global_ssh_key': bool(global_key),
        'global_ssh_public_key': public_key,
        'smtp': smtp,
    }


@authenticated
def save_general_settings(admin_email, anvil_email, apps_base_dir='', anvil_app_server_cmd=''):
    _config.set_setting('admin_email', (admin_email or '').strip())
    _config.set_setting('anvil_email', (anvil_email or '').strip())
    _config.set_setting('apps_base_dir', _validate_apps_base_dir(apps_base_dir))
    if (anvil_app_server_cmd or '').strip():
        _config.set_setting('anvil_app_server_cmd', anvil_app_server_cmd.strip())
    return True


@authenticated
def save_global_ssh_key(private_key):
    private_key = (private_key or '').strip()
    if private_key:
        # Validate before saving so typos surface immediately.
        public_key = git_ops.public_key_from_private(private_key)
    else:
        public_key = None
    _config.set_setting('global_ssh_key', private_key)
    return public_key


@authenticated
def save_smtp_settings(host, port, username, password, from_address, use_tls):
    current = _config.get_setting('smtp') or {}
    _config.set_setting('smtp', {
        'host': (host or '').strip(),
        'port': int(port or 587),
        'username': (username or '').strip(),
        # An empty password field means "keep the existing one".
        'password': password if password else current.get('password', ''),
        'from_address': (from_address or '').strip(),
        'use_tls': bool(use_tls),
    })
    return True
