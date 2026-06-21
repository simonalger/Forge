"""Write and remove nginx server blocks for managed apps.

Forge writes a plain HTTP server block with the WebSocket headers Anvil
needs; certbot then upgrades it to HTTPS (adding the 443 block and the
HTTP->HTTPS redirect) when the certificate is issued.
"""
import os

from . import _config

SITES_AVAILABLE = '/etc/nginx/sites-available'
SITES_ENABLED = '/etc/nginx/sites-enabled'


def conf_name(domain):
    return f"anvil-{_config.validate_domain(domain)}.conf"


def render_config(domain, port):
    domain = _config.validate_domain(domain)
    port = int(port)
    return f"""server {{
    listen 80;
    server_name {domain};

    location / {{
        proxy_pass http://127.0.0.1:{port};
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }}
}}
"""


def write_config(domain, port):
    # The helper writes the vhost, symlinks it into sites-enabled, runs
    # `nginx -t` and reloads — all under hard-coded anvil-<domain>.conf paths.
    domain = _config.validate_domain(domain)
    _config.helper('install-nginx', domain, input_text=render_config(domain, port))


def remove_config(domain):
    domain = _config.validate_domain(domain)
    _config.helper('remove-nginx', domain)


def test_and_reload():
    _config.helper('nginx-reload', timeout=30)
