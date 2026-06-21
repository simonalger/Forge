"""Obtain SSL certificates with certbot's nginx plugin."""
from . import _config


def obtain_certificate(domain):
    domain = _config.validate_domain(domain)
    admin_email = _config.get_setting('admin_email')
    if not admin_email:
        raise ValueError("Set the admin email in Settings before deploying (certbot needs it)")
    return _config.helper('certbot', domain, admin_email, timeout=300)
