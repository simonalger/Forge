"""SMTP email relay.

Managed apps cannot send mail directly (port 25 is blocked on most VMs), so
they connect to Forge's Uplink and call forge_send_email. Forge sends the
message through the SMTP credentials configured in Settings.
"""
import os
import secrets
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import anvil.server

from . import _config
from .auth import authenticated, require_session


def _smtp_config():
    cfg = _config.get_setting('smtp') or {}
    missing = [k for k in ('host', 'port', 'from_address') if not cfg.get(k)]
    if missing:
        raise ValueError(f"SMTP is not configured (missing: {', '.join(missing)}). "
                         "Fill in the Email section of Forge's Settings page.")
    return cfg


def send_email(to, subject, body_text=None, body_html=None, from_address=None):
    cfg = _smtp_config()
    if not to:
        raise ValueError("No recipient given")
    if not (body_text or body_html):
        raise ValueError("Provide body_text and/or body_html")
    if isinstance(to, str):
        recipients = [to]
    elif isinstance(to, (list, tuple)):
        recipients = [r for r in to if isinstance(r, str) and r]
    else:
        raise ValueError("'to' must be an email address or a list of addresses")
    if not recipients:
        raise ValueError("No valid recipient given")

    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject or ''
    msg['From'] = from_address or cfg['from_address']
    msg['To'] = ', '.join(recipients)
    if body_text:
        msg.attach(MIMEText(body_text, 'plain'))
    if body_html:
        msg.attach(MIMEText(body_html, 'html'))

    host, port = cfg['host'], int(cfg['port'])
    use_tls = bool(cfg.get('use_tls', True))
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
    try:
        server.ehlo()
        if use_tls and port != 465:
            server.starttls()
            server.ehlo()
        if cfg.get('username'):
            server.login(cfg['username'], cfg.get('password') or '')
        server.sendmail(msg['From'], recipients, msg.as_string())
    finally:
        try:
            server.quit()
        except Exception:
            pass
    return True


def _caller_is_uplink():
    """True when the call arrives over a privileged (server) Uplink."""
    try:
        context = anvil.server.context
        if context.remote_caller is not None and context.remote_caller.is_trusted:
            return True
        return context.client is not None and context.client.type == 'uplink'
    except Exception:
        return False


@anvil.server.callable
def forge_send_email(to=None, subject=None, body_text=None, body_html=None,
                     from_address=None, session_token=None):
    """Called by managed apps over Forge's Uplink. Browser sessions may also
    use it, but only with a valid admin session token.

    The Uplink key is shared across all managed apps, so a caller-supplied
    `from_address` is NOT honoured over the Uplink (it would let any app spoof
    arbitrary senders through your SMTP account) — the configured From is always
    used. Only an authenticated admin session may override the From address."""
    if _caller_is_uplink():
        from_address = None  # force the configured From for relayed mail
    else:
        require_session(session_token)
    return send_email(to, subject, body_text=body_text, body_html=body_html,
                      from_address=from_address)


@authenticated
def send_test_email():
    admin_email = _config.get_setting('admin_email')
    if not admin_email:
        raise ValueError("Set the admin email in Settings first")
    send_email(admin_email, "Forge test email",
               body_text="This is a test email sent by Forge. Your SMTP settings work.")
    return f"Test email sent to {admin_email}"


# ---------------------------------------------------------------------------
# Forge's own Uplink key (used by managed apps to reach forge_send_email).
# The key is passed to anvil-app-server at launch; run-forge.sh keeps the
# file and the flag in sync.
# ---------------------------------------------------------------------------

def _uplink_key_path():
    return os.path.join(_config.config_dir(), 'uplink_key.txt')


@authenticated
def get_forge_uplink_key():
    path = _uplink_key_path()
    if os.path.isfile(path):
        with open(path) as f:
            return f.read().strip()
    return None


@authenticated
def regenerate_forge_uplink_key():
    key = secrets.token_hex(24)
    fd = os.open(_uplink_key_path(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(key)
    return key
