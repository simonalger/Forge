#!/usr/bin/env bash
#
# One-command setup for Forge on a fresh Ubuntu/Debian server (e.g. AWS Lightsail).
#
#   bash install.sh <forge-domain> <admin-email>
#   e.g.  bash install.sh forge.example.com you@example.com
#
# Run it as your normal sudo-capable user (NOT root). When it finishes, Forge is
# running as a systemd service behind nginx with a Let's Encrypt certificate, and
# the script prints your URL + admin secret. Re-running it is safe.
#
# Prerequisites: the domain's DNS A-record points at this server, ports 80 + 443
# are open, and the box has ~2 GB RAM.
#
set -euo pipefail

# --- pretty output (colours only on a terminal) --------------------------------
if [ -t 1 ]; then
  B=$'\033[1m'; DIM=$'\033[2m'; R=$'\033[0m'
  AMBER=$'\033[1;33m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[31m'
else
  B=''; DIM=''; R=''; AMBER=''; GREEN=''; YELLOW=''; RED=''
fi
say()  { printf '\n%s==>%s %s\n' "$AMBER" "$R" "$*"; }
ok()   { printf '    %s✓%s %s\n' "$GREEN" "$R" "$*"; }
warn() { printf '    %s!%s %s\n' "$YELLOW" "$R" "$*"; }
die()  { printf '\n%sError:%s %s\n' "$RED" "$R" "$*" >&2; exit 1; }

usage() {
  cat <<EOF
${B}Forge installer${R}

  bash install.sh <forge-domain> <admin-email>
  e.g.  bash install.sh forge.example.com you@example.com

Sets up Forge as a systemd service behind nginx + HTTPS on a fresh Ubuntu box.
EOF
  exit "${1:-0}"
}

case "${1:-}" in -h|--help) usage 0 ;; esac

FORGE_DOMAIN="$(printf '%s' "${1:-}" | tr 'A-Z' 'a-z')"
ADMIN_EMAIL="${2:-}"
FORGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_USER="$(id -un)"
ENV_DIR="$HOME/env"

printf '%s' "$B"
cat <<'BANNER'
  ⚒  F O R G E   installer
BANNER
printf '%s' "$R"

# --- preflight -----------------------------------------------------------------
say "Pre-flight checks"

[ -n "$FORGE_DOMAIN" ] && [ -n "$ADMIN_EMAIL" ] || usage 1
[ "$(id -u)" -ne 0 ] || die "Run as your normal user (the script uses sudo where needed), not as root."
command -v apt-get >/dev/null || die "This installer needs apt (Debian/Ubuntu). On other distros, follow the manual steps in the README."

DOMAIN_RE='^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$'
EMAIL_RE='^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'
[[ "$FORGE_DOMAIN" =~ $DOMAIN_RE ]] || die "'$FORGE_DOMAIN' is not a valid domain."
[[ "$ADMIN_EMAIL" =~ $EMAIL_RE ]]   || die "'$ADMIN_EMAIL' is not a valid email address."
[ "$FORGE_DOMAIN" != "forge.example.com" ] || die "Replace forge.example.com with your real domain."
[ "$ADMIN_EMAIL" != "you@example.com" ]    || die "Replace you@example.com with your real email."
[ -f "$FORGE_DIR/run-forge.sh" ] && [ -f "$FORGE_DIR/forge-helper" ] || die "Run this from inside the cloned Forge directory."
ok "arguments look good ($FORGE_DOMAIN, $ADMIN_EMAIL)"

# sudo works? Prefer passwordless (the Lightsail/EC2 default, where the user
# logs in by SSH key and has no password at all). Only fall back to an
# interactive prompt if the box genuinely requires a sudo password — never hang
# silently on `sudo -v`, which can prompt even when real commands wouldn't.
if sudo -n true 2>/dev/null; then
  ok "sudo available (passwordless)"
else
  warn "sudo on this box wants a password — you'll be asked once (Ctrl-C to abort)."
  sudo -v || die "Couldn't get sudo for $RUN_USER. On a default Lightsail box sudo is passwordless; if yours isn't, make sure $RUN_USER can run sudo."
  ok "sudo available"
fi

# RAM (each app is a JVM + Postgres; <~2 GB will struggle)
MEM_MB="$(free -m 2>/dev/null | awk '/^Mem:/{print $2}')"
if [ -n "${MEM_MB:-}" ] && [ "$MEM_MB" -lt 1800 ]; then
  warn "this box has ${MEM_MB} MB RAM. Forge + each managed app each use ~0.5 GB; consider 2 GB+ and swap."
else
  ok "memory: ${MEM_MB:-?} MB"
fi

# DNS — the #1 cause of a failed certificate. Check before we get there.
PUBLIC_IP="$(curl -fsS --max-time 8 https://api.ipify.org 2>/dev/null || true)"
DOMAIN_IP="$(getent ahostsv4 "$FORGE_DOMAIN" 2>/dev/null | awk 'NR==1{print $1}')"
DNS_OK=1
if [ -z "$DOMAIN_IP" ]; then
  DNS_OK=0
  warn "$FORGE_DOMAIN does not resolve yet — add a DNS A-record pointing at this server${PUBLIC_IP:+ ($PUBLIC_IP)}."
  warn "The cert step will fail until it does (Forge will still come up on HTTP)."
elif [ -n "$PUBLIC_IP" ] && [ "$DOMAIN_IP" != "$PUBLIC_IP" ]; then
  DNS_OK=0
  warn "$FORGE_DOMAIN points to $DOMAIN_IP, but this server's public IP is $PUBLIC_IP."
  warn "The cert step will fail until they match (Forge will still come up on HTTP)."
else
  ok "DNS: $FORGE_DOMAIN → ${DOMAIN_IP:-$PUBLIC_IP}"
fi

[ -e /etc/systemd/system/forge.service ] && warn "existing install detected — updating it (re-runs are safe)."

printf '\n%sInstalling Forge for%s %s as %s. Ctrl-C now to abort.%s\n' \
  "$DIM" "$R" "$B$FORGE_DOMAIN$R" "$B$RUN_USER$R" ""
sleep 2

# --- install -------------------------------------------------------------------
say "[1/6] Installing system packages (Java 21, nginx, certbot, git)"
# This folds in everything a blank Ubuntu box needs, including Anvil's own
# manual prerequisites (apt update, a JVM, python3-venv). We use Java 21 —
# current anvil-app-server requires it; Anvil's older docs say openjdk-8.
# Note: we deliberately do NOT enable unprivileged binding to port 443
# (net.ipv4.ip_unprivileged_port_start). Forge runs each app on a high
# localhost port with nginx terminating TLS on 443, so nothing needs to bind
# a privileged port directly — that Anvil step doesn't apply to this setup.
sudo apt-get update -y
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
  openjdk-21-jre-headless nginx certbot python3-certbot-nginx python3-venv git openssl curl

say "[2/6] Creating the Python environment at $ENV_DIR"
if [ ! -x "$ENV_DIR/bin/anvil-app-server" ]; then
  python3 -m venv "$ENV_DIR"
  "$ENV_DIR/bin/pip" install --quiet --upgrade pip
  "$ENV_DIR/bin/pip" install --quiet anvil-app-server anvil-uplink
  ok "installed anvil-app-server + anvil-uplink"
else
  ok "already present"
fi

say "[3/6] Granting Forge the permissions it needs"
sudo usermod -aG systemd-journal "$RUN_USER"
sudo install -o root -g root -m 0755 "$FORGE_DIR/forge-helper" /usr/local/bin/forge-helper
echo "$RUN_USER ALL=(root) NOPASSWD: /usr/local/bin/forge-helper" \
  | sudo tee /etc/sudoers.d/forge >/dev/null
sudo chmod 440 /etc/sudoers.d/forge
sudo visudo -cf /etc/sudoers.d/forge >/dev/null
ok "installed forge-helper + narrow sudoers rule, joined systemd-journal"

say "[4/6] Seeding settings + starting the Forge service"
CONFIG_DIR="$FORGE_DIR/forge-config"
mkdir -p "$CONFIG_DIR"; chmod 700 "$CONFIG_DIR"
if [ ! -f "$CONFIG_DIR/settings.json" ]; then
  cat > "$CONFIG_DIR/settings.json" <<JSON
{
 "admin_email": "$ADMIN_EMAIL",
 "anvil_app_server_cmd": "$ENV_DIR/bin/anvil-app-server"
}
JSON
  chmod 600 "$CONFIG_DIR/settings.json"
fi
sudo tee /etc/systemd/system/forge.service >/dev/null <<EOF
[Unit]
Description=Forge (Anvil app manager)
After=network.target

[Service]
User=$RUN_USER
WorkingDirectory=$FORGE_DIR
Environment=PATH=$ENV_DIR/bin:/usr/bin:/bin
ExecStart=/bin/bash $FORGE_DIR/run-forge.sh https://$FORGE_DOMAIN --port 3000 --ip 127.0.0.1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now forge
ok "forge.service started"

say "[5/6] Configuring nginx for $FORGE_DOMAIN"
sudo rm -f /etc/nginx/sites-enabled/default
sudo tee /etc/nginx/sites-available/forge.conf >/dev/null <<'NGINX'
server {
    listen 80;
    server_name FORGE_DOMAIN_PLACEHOLDER;
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }
}
NGINX
sudo sed -i "s/FORGE_DOMAIN_PLACEHOLDER/$FORGE_DOMAIN/" /etc/nginx/sites-available/forge.conf
sudo ln -sf /etc/nginx/sites-available/forge.conf /etc/nginx/sites-enabled/forge.conf
sudo nginx -t
sudo systemctl reload nginx
ok "nginx serving $FORGE_DOMAIN → 127.0.0.1:3000"

say "[6/6] Obtaining the Let's Encrypt certificate"
CERT_OK=1
if sudo certbot --nginx -d "$FORGE_DOMAIN" -m "$ADMIN_EMAIL" --agree-tos --no-eff-email --redirect -n; then
  ok "HTTPS enabled for $FORGE_DOMAIN"
else
  CERT_OK=0
  warn "certbot could not issue a certificate (most often: DNS for $FORGE_DOMAIN is not pointing here yet)."
  warn "Forge is up on HTTP. Once DNS resolves, finish with:"
  warn "  sudo certbot --nginx -d $FORGE_DOMAIN -m $ADMIN_EMAIL --agree-tos --no-eff-email --redirect"
fi

# --- done ----------------------------------------------------------------------
SECRET="$(cat "$CONFIG_DIR/admin_secret.txt" 2>/dev/null || true)"
SCHEME=https; [ "$CERT_OK" -eq 1 ] || SCHEME=http
printf '\n%s' "$GREEN"
echo "============================================================"
printf '%s' "$R$B"
echo "  Forge is running:  $SCHEME://$FORGE_DOMAIN"
echo "  Admin secret:      ${SECRET:-(cat $CONFIG_DIR/admin_secret.txt)}"
printf '%s' "$R"
echo "------------------------------------------------------------"
echo "  Control it:   sudo systemctl {status|restart|stop} forge"
echo "  Logs:         journalctl -u forge -f"
echo "  Next:         log in, then Settings → add your Anvil email + SSH key"
printf '%s' "$GREEN"
echo "============================================================"
printf '%s\n' "$R"
