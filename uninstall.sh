#!/usr/bin/env bash
#
# Remove Forge itself from this server.
#
# This removes the Forge service, its root helper, the sudoers entry and Forge's
# own nginx vhost/cert. It does NOT touch the apps Forge manages — their systemd
# units, nginx vhosts, directories and databases are left in place. Delete those
# from Forge's UI first if you want them gone.
#
set -euo pipefail

echo "This will remove the Forge service, /usr/local/bin/forge-helper, the"
echo "sudoers entry, and (optionally) Forge's own nginx vhost + certificate."
echo "It will NOT remove the apps Forge manages, or ~/Forge and its forge-config/."
read -r -p "Continue? [y/N] " ans
case "$ans" in y|Y) ;; *) echo "Aborted."; exit 0 ;; esac

sudo systemctl disable --now forge 2>/dev/null || true
sudo rm -f /etc/systemd/system/forge.service
sudo systemctl daemon-reload
sudo rm -f /etc/sudoers.d/forge
sudo rm -f /usr/local/bin/forge-helper
sudo usermod -rG '' "$(id -un)" 2>/dev/null || true  # no-op safeguard; journal group left as-is

read -r -p "Forge's own domain (remove its nginx vhost + cert), or blank to skip: " dom
if [ -n "$dom" ]; then
  sudo rm -f /etc/nginx/sites-enabled/forge.conf /etc/nginx/sites-available/forge.conf
  sudo nginx -t && sudo systemctl reload nginx || true
  sudo certbot delete --cert-name "$dom" -n 2>/dev/null || true
fi

echo ""
echo "Forge's service is removed. ~/Forge and forge-config/ are untouched —"
echo "delete them manually if you also want Forge's code and state gone."
