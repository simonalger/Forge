<p align="center">
  <img src="assets/forge-logo.svg" alt="Forge" width="430">
</p>

<p align="center"><strong>A management console for self-hosted Anvil apps.</strong></p>

<p align="center">
  <a href="LICENSE"><img alt="License: Unlicense" src="https://img.shields.io/badge/license-Unlicense-brightgreen.svg"></a>
  <a href="https://github.com/anvil-works/anvil-runtime"><img alt="runs on Anvil App Server" src="https://img.shields.io/badge/runs%20on-Anvil%20App%20Server-ea580c.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10+-3776ab.svg">
</p>

[Anvil](https://anvil.works) apps can be hosted on your own server using the
open-source [Anvil App Server](https://github.com/anvil-works/anvil-runtime).
That works well — but you lose the management tooling that comes with Anvil's
hosted platform. There's no App Logs viewer, no Data Tables editor, no
Background Tasks panel, Scheduled Tasks don't run, and the built-in Email
service isn't available. Deploying each app also means hand-writing systemd
units and nginx configs.

Forge is a web console that runs on your server and fills that gap:

- **App lifecycle** — clone apps straight from your Anvil account (over the
  same SSH git access the Anvil editor offers), then deploy each one as a
  systemd service behind nginx with a Let's Encrypt certificate — all from
  the browser. Start, stop, restart, switch the deployed branch, pin a
  commit, or delete.
- **Logs** — a live, auto-refreshing view of each app's journal.
- **Data Tables** — browse and edit any managed app's data tables: inline
  cell editing, adding and deleting rows, pagination.
- **Background Tasks** — see running and finished tasks, launch or kill them.
  Forge finds your `@anvil.server.background_task` functions automatically by
  scanning the app's source.
- **Scheduled Tasks** — a replacement for Anvil's scheduler: run any
  background task every N minutes, hours, days or weeks, with run history and
  enable/disable toggles per task.
- **Email relay** — most cloud providers block outgoing mail from VMs, so
  self-hosted apps usually can't send email directly. Forge accepts a
  one-line call from your apps and relays the message through SMTP
  credentials you configure once (e.g. Mailgun, SendGrid, Amazon SES, or
  your own provider's relay).

Forge is itself an ordinary Anvil app run with `anvil-app-server`. It is the
only app on the server you manage by hand — everything else is managed
through Forge.

There are **no user accounts**: Forge is protected by a single admin secret,
generated on first startup (read it with `cat forge-config/admin_secret.txt`).
Log in once and your session lasts a week.

---

## Prerequisites

An Ubuntu server (other distros work with adjusted paths) with:

- **Python 3.10+** and a virtualenv containing `anvil-app-server` and
  `anvil-uplink`:

  ```bash
  python3 -m venv ~/env
  ~/env/bin/pip install anvil-app-server anvil-uplink
  ```

- **Java 21+** (the App Server needs it): `sudo apt install openjdk-21-jre-headless`
- **nginx**: `sudo apt install nginx`
- **certbot** with the nginx plugin: `sudo apt install certbot python3-certbot-nginx`
- **git** and **openssh-client** (almost certainly already installed)

These instructions assume the `ubuntu` user with the virtualenv at
`/home/ubuntu/env`. If your setup differs, adjust the paths (and the
"anvil-app-server command" setting inside Forge).

### Firewall

Open ports **80** and **443** (HTTP/HTTPS). Nothing else needs to be exposed —
each app listens only on `127.0.0.1`, with nginx in front.

### How Forge gets root-level actions done (the helper script)

Forge runs as an ordinary unprivileged user. The privileged actions it needs
(managing `anvil-*` systemd units, nginx vhosts and certificates) are funnelled
through **one root-owned script, `forge-helper`**, and Forge is granted
passwordless `sudo` on *that script only* — not on `systemctl`/`nginx`/`certbot`
directly. The helper re-validates every argument and hard-codes the destination
paths, so the grant can't be turned into general root access.

`install.sh` sets this up for you: it installs `/usr/local/bin/forge-helper`
(root-owned, `0755`) and writes `/etc/sudoers.d/forge` containing exactly:

```
ubuntu ALL=(root) NOPASSWD: /usr/local/bin/forge-helper
```

That single, auditable entry is the entire privileged surface. (If you upgrade
Forge later, re-copy the helper — see [Upgrading](#upgrading).)

### Journal access

The log viewer reads `journalctl` without sudo. Give your user access once:

```bash
sudo usermod -aG systemd-journal ubuntu   # then log out and back in
```

---

## Installation

Installing Forge needs **no Anvil account** — it's a plain `git clone` from
GitHub. (You only sign into Anvil later, inside Forge's Settings, so Forge can
clone *your own* apps from your account.)

On a fresh Ubuntu server (e.g. an AWS Lightsail instance, 2 GB+ RAM), with a
DNS A-record for your Forge domain already pointing at it and ports 80 + 443
open:

```bash
cd ~
git clone https://github.com/simonalger/Forge.git
cd Forge
bash install.sh forge.example.com you@example.com
```

That one command does everything: installs Java 21, nginx and certbot;
creates the Python environment; sets up the permissions Forge needs; starts
Forge as a systemd service behind nginx with a Let's Encrypt certificate; and
prints your URL and admin secret at the end.

When it finishes, open `https://forge.example.com` and log in. Control Forge
with `sudo systemctl {status|restart|stop} forge`.

> The clone directory should contain only letters, digits and underscores
> (`Forge` is fine).

<details>
<summary>What <code>install.sh</code> sets up (if you prefer to do it by hand)</summary>

- `sudo apt install openjdk-21-jre-headless nginx certbot python3-certbot-nginx python3-venv git`
- a virtualenv at `~/env` with `anvil-app-server` + `anvil-uplink`
- the `forge-helper` root script + `/etc/sudoers.d/forge` granting sudo on it only
- your user added to the `systemd-journal` group (for the log viewer)
- seeds `forge-config/settings.json` with your admin email + the `anvil-app-server` path
- a `forge.service` systemd unit running `run-forge.sh https://<domain> --port 3000 --ip 127.0.0.1`
- an nginx vhost proxying `<domain>` → `127.0.0.1:3000` **with the WebSocket
  `Upgrade`/`Connection` headers** (mandatory — Anvil's client-server
  connection fails without them), then `certbot --nginx`

`run-forge.sh` is what actually launches Forge: it generates the admin secret
and Forge's Uplink key on first run (the secret is printed only to an
interactive terminal, never the journal), and passes everything to
`anvil-app-server`.
</details>

---

## First-time setup

1. **Get the admin secret.** `install.sh` prints it at the end; otherwise read
   it any time with `cat /home/ubuntu/Forge/forge-config/admin_secret.txt`.
   (For security it is **not** written to the journal.)
2. **Log in** at `https://forge.example.com`.
3. **Settings → General**: set your **admin email** (Let's Encrypt requires
   an email address when issuing certificates) and your **Anvil account
   email** (used to build the git URLs for cloning your apps). Check that
   the "anvil-app-server command" matches your virtualenv
   (`/home/ubuntu/env/bin/anvil-app-server`).
4. **Settings → SSH key**: paste an SSH **private key**; Forge shows you the
   corresponding public key. Add that public key to your Anvil account
   (Anvil Editor → My Account → SSH Keys) so Forge can clone your apps.
   A dedicated key is a good idea: `ssh-keygen -t ed25519 -f forge_key -N ''`.
5. **Apps → Add App**: enter the app ID from the editor URL
   (`https://anvil.works/build/apps/LFTF5HDGDVHN2JAF` → `LFTF5HDGDVHN2JAF`)
   and a name. Forge clones the app onto the server.
6. **Deploy** from the app's Overview tab: pick a domain (its DNS A-record
   must already point at this server) and a branch or commit. Forge checks
   out the code, writes the systemd unit and nginx config, obtains the SSL
   certificate and starts the app. From then on, updating the app is:
   push from the Anvil editor → **Fetch from origin** → **Change deployed
   ref** (or just restart, if you track a branch).

### Uplink keys are handled for you

The Data Tables, Background Tasks and Scheduled Tasks features talk to each
app through [Anvil's Uplink](https://anvil.works/docs/uplink). On a
self-hosted server the editor's Uplink keys don't apply; instead, Forge
generates a key per app when it deploys it and connects over the app's local
port. There is nothing to configure.

---

## Scheduled tasks

Forge checks once a minute for due tasks and launches the corresponding
`@anvil.server.background_task` function in the target app. Schedules work
like Anvil's: every N minutes / hours / days (at a UTC time) / weeks (on a
weekday at a UTC time). Each task shows its last run, last result and next
run time.

## Sending email from your apps

Self-hosted apps can't use Anvil's Email service, and most VM providers
block direct outgoing mail. Forge solves this with a relay: configure SMTP
once under **Settings → Email** (and confirm with **Send test email**), then
call Forge from any managed app:

```python
import anvil.server
import anvil.secrets

def send_email(to, subject, body_text=None, body_html=None):
    # Store Forge's uplink key (shown in Settings -> Forge Uplink) in your
    # app's App Secrets, and use your Forge domain below.
    anvil.server.connect(anvil.secrets.get_secret('forge_uplink_key'),
                         url='wss://forge.example.com/_/uplink', quiet=True)
    try:
        anvil.server.call('forge_send_email', to=to, subject=subject,
                          body_text=body_text, body_html=body_html)
    finally:
        anvil.server.disconnect()
```

> The Uplink URL path on a self-hosted App Server is `/_/uplink`.

## Operating Forge (day 2)

### Upgrading

Upgrades are a pull + restart. `forge-config/` is gitignored, so your secret,
settings and app registry are preserved:

```bash
cd ~/Forge
git pull
# if forge-helper changed, re-copy it (it's root-owned, not pulled in place):
sudo install -o root -g root -m 0755 forge-helper /usr/local/bin/forge-helper
sudo systemctl restart forge
```

Re-running `bash install.sh <domain> <email>` is also safe and does the same.

### Backup & restore

Forge's own state is the `forge-config/` directory:

```bash
tar czf forge-config-backup.tgz -C ~/Forge forge-config
# restore: stop forge, extract over ~/Forge/, start forge
```

This backs up **Forge**, not the apps it manages. Each managed app keeps its own
database in `<app-dir>/.anvil-data/` — back those up separately if the apps hold
data you care about.

### Sizing

Every app (Forge included) runs its own JVM **and** an embedded Postgres —
roughly **0.4–0.6 GB RAM each**. Budget about `0.5 GB × apps + 1 GB` and add
swap; a 2 GB box comfortably runs Forge plus ~2 apps. Per-app memory is shown on
the Dashboard and each app's Overview.

### Monitoring & uninstalling

`journalctl -u forge -f` follows Forge itself; each managed app has its Logs tab
(or `journalctl -u anvil-<name> -f`). A managed app that keeps restarting
(`Restart=always`) shows as flapping in its status/logs. To remove Forge,
`bash uninstall.sh` tears down the Forge service, helper, sudoers entry and Forge's
own vhost/cert, while leaving the apps it manages (and `forge-config/`) in place.

## Security model

- One **admin secret** (48 hex chars, stored with mode 0600 in
  `forge-config/admin_secret.txt`), printed only when first generated and never
  to the journal. Regenerate it from Settings, or by deleting the file and
  restarting Forge. Failed logins are logged and rate-limited.
- **Sessions** are 7-day random tokens in Forge's own store, validated
  server-side on every call.
- **Privileged actions go through one root helper** (`forge-helper`); Forge has
  passwordless sudo on that script only, not on `systemctl`/`nginx`/`certbot`.
- All subprocess invocations use list form with validated inputs (app names
  `[A-Za-z0-9_-]`, domain validation, git ref validation); SSH keys touch
  disk only as 0600 temp files that are deleted immediately after use.
- **All of Forge's state lives in `forge-config/`** (mode 0700, gitignored):
  the admin secret and uplink key, plus settings, sessions, the app registry
  and scheduled tasks as JSON files. Backing up Forge = copying that one
  directory. Forge uses no Data Tables of its own, so there is no database
  schema to set up when cloning it.

## Under the hood

- Forge is a plain Anvil app: server modules orchestrate git, systemd, nginx
  and certbot; the per-app Data Tables / Background Tasks features run over
  each app's Uplink.
- Forge's own records (settings, sessions, app registry, schedules) are
  small JSON files in `forge-config/`, written atomically under a file lock —
  no Data Tables service, nothing to migrate.
- The UI is built from standard Anvil components styled with **Tailwind CSS
  v4**, including a dark/light theme (dark by default — toggle in the
  sidebar). The Tailwind engine is vendored at `theme/assets/tailwind.js`
  and compiles in the browser, so there is no CDN dependency, no Node build
  step, and no Anvil app dependencies. All styling lives in one block in
  `anvil.yaml`.
- The scheduled-task runner is registered in `anvil.yaml`'s native
  `scheduled_tasks` support, so it survives restarts with no extra process.

## License

Public domain ([The Unlicense](https://unlicense.org)) — do whatever you
like with it. The vendored Tailwind CSS browser build keeps its own MIT
license; see `THIRD_PARTY_LICENSES.md`.

## Troubleshooting

- **"Could not connect to this app's Uplink"** — the app must be deployed and
  running (the Uplink key is added at deploy time; redeploy apps created
  outside Forge once).
- **Data Tables tab errors for an app** — make sure `anvil-uplink` is
  installed in the same virtualenv as `anvil-app-server`.
- **Deploy fails at the certificate step** — check the domain's DNS really
  points at this server and port 80 is reachable from the internet.
- **App fails to start after deploy** — open the Logs tab; the most common
  cause is a Python package the app needs that isn't in the virtualenv.
