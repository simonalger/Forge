"""Client-side wrapper for Forge server calls.

Every authenticated server function takes the session token as its first
argument; this module stores the token (in localStorage so a browser refresh
keeps you logged in) and injects it into every call.
"""
import anvil.server
from anvil import open_form

_token = None


def get_token():
    global _token
    if _token is None:
        try:
            from anvil.js.window import localStorage
            _token = localStorage.getItem('forge_token')
        except Exception:
            _token = None
    return _token


def set_token(token):
    global _token
    _token = token
    try:
        from anvil.js.window import localStorage
        if token:
            localStorage.setItem('forge_token', token)
        else:
            localStorage.removeItem('forge_token')
    except Exception:
        pass


def call(fn_name, *args, **kwargs):
    try:
        return anvil.server.call(fn_name, get_token(), *args, **kwargs)
    except anvil.server.PermissionDenied:
        set_token(None)
        open_form('Login')
        raise


def login(admin_secret):
    token = anvil.server.call('login', admin_secret)
    if token:
        set_token(token)
    return bool(token)


def logged_in():
    token = get_token()
    if not token:
        return False
    try:
        return bool(anvil.server.call('validate_session', token))
    except Exception:
        return False


def logout():
    try:
        anvil.server.call('logout', get_token())
    except Exception:
        pass
    set_token(None)
    open_form('Login')
