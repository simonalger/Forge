"""Admin-secret authentication and session management.

Forge has a single admin secret, stored 0600 in forge-config/admin_secret.txt.
It is generated on first run and is NOT reprinted to the journal on every
startup (only shown once, on a TTY, when first generated) — recover it any time
with `cat forge-config/admin_secret.txt`. Sessions are tokens in
forge-config/sessions.json.
"""
import datetime
import functools
import hmac
import os
import secrets
import sys
import time

import anvil.server

from . import _config, _store

SESSION_DAYS = 7
LOGIN_FAILURE_WINDOW = 900  # seconds; failures older than this reset the counter
MAX_BACKOFF = 5  # seconds


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def _secret_path():
    return os.path.join(_config.config_dir(), 'admin_secret.txt')


def _write_secret(secret):
    fd = os.open(_secret_path(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(secret)


def ensure_admin_secret():
    """Return the admin secret, generating it on first call. The value is
    printed only when freshly generated, and only to an interactive terminal —
    so it never lands in the systemd journal."""
    path = _secret_path()
    if not os.path.isfile(path):
        secret = secrets.token_hex(24)
        _write_secret(secret)
        if sys.stdout.isatty():
            print(f"\n=== FORGE ADMIN SECRET (generated): {secret} ===\n")
        else:
            print("Forge: generated a new admin secret. Read it with: "
                  "cat forge-config/admin_secret.txt")
    with open(path) as f:
        return f.read().strip()


# Ensure the secret exists at startup (prints only on first generation).
ensure_admin_secret()


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

def _prune_expired(sessions):
    now = _utcnow().isoformat()
    for token in [t for t, s in sessions.items()
                  if not s.get('expires_at') or s['expires_at'] <= now]:
        del sessions[token]


def _session_valid(token):
    if not isinstance(token, str) or len(token) < 24:
        return False
    session = _store.get('sessions', token)
    return (session is not None and session.get('expires_at')
            and session['expires_at'] > _utcnow().isoformat())


def require_session(token):
    if not _session_valid(token):
        raise anvil.server.PermissionDenied("Not logged in (or session expired)")


def authenticated(fn):
    """Register fn as a server callable that requires a valid session token
    as its first argument."""
    @functools.wraps(fn)
    def wrapper(session_token=None, *args, **kwargs):
        require_session(session_token)
        return fn(*args, **kwargs)
    anvil.server.callable(wrapper)
    return fn


# ---------------------------------------------------------------------------
# Failed-login tracking (visibility + a small backoff against abuse)
# ---------------------------------------------------------------------------

def _client_ip():
    try:
        return anvil.server.context.client.ip
    except Exception:
        return '?'


def _record_login_failure():
    now = _utcnow()

    def _inc(s):
        lf = s.get('_login_failures') or {}
        last = lf.get('last')
        if last:
            try:
                if (now - datetime.datetime.fromisoformat(last)).total_seconds() > LOGIN_FAILURE_WINDOW:
                    lf = {}
            except ValueError:
                lf = {}
        lf['count'] = (lf.get('count') or 0) + 1
        lf['last'] = now.isoformat()
        s['_login_failures'] = lf
    data = _store.update('settings', _inc)
    return (data.get('_login_failures') or {}).get('count', 1)


def _reset_login_failures():
    _store.update('settings', lambda s: s.pop('_login_failures', None))


@anvil.server.callable
def login(admin_secret):
    stored = ensure_admin_secret()
    ok = isinstance(admin_secret, str) and hmac.compare_digest(stored, admin_secret.strip())
    if not ok:
        n = _record_login_failure()
        print(f"Forge: failed admin login from {_client_ip()} (attempt #{n})")
        time.sleep(min(n, MAX_BACKOFF))  # throttle repeated attempts
        return None
    _reset_login_failures()
    now = _utcnow()
    token = secrets.token_hex(24)

    def _add(sessions):
        _prune_expired(sessions)
        sessions[token] = {
            'created_at': now.isoformat(),
            'expires_at': (now + datetime.timedelta(days=SESSION_DAYS)).isoformat(),
        }
    _store.update('sessions', _add)
    return token


@anvil.server.callable
def validate_session(session_token):
    return _session_valid(session_token)


@anvil.server.callable
def logout(session_token):
    if isinstance(session_token, str):
        _store.delete('sessions', session_token)


@authenticated
def regenerate_admin_secret():
    """Overwrite the admin secret, invalidate every session and return the new
    secret (shown on screen exactly once; not written to the journal)."""
    new_secret = secrets.token_hex(24)
    _write_secret(new_secret)
    _store.write('sessions', {})
    return new_secret
