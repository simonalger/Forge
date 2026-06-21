"""The app registry and lifecycle orchestration (clone / deploy / manage / delete).

The registry lives in forge-config/apps.json, keyed by app name. Slow
operations (clone, deploy, delete) run as background tasks that report
progress through _ops; the client polls get_operation().
"""
import datetime
import os
import secrets
import shutil

import anvil.server

from . import _config, _ops, _store, certbot_ops, git_ops, nginx_ops, systemd_ops
from .auth import authenticated


def _utcnow_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def get_app_record(name):
    _config.validate_app_name(name)
    app = _store.get('apps', name)
    if app is None:
        raise ValueError(f"Unknown app: {name}")
    return app


def _update_app(name, **changes):
    def _apply(apps):
        if name in apps:
            apps[name].update(changes)
    _store.update('apps', _apply)


def _new_app_record(name, app_dir, **fields):
    record = {
        'name': name, 'app_dir': app_dir, 'domain': None, 'port': None,
        'uplink_key': '', 'ssh_key_override': '', 'deployed_ref_type': None,
        'deployed_ref': None, 'last_deployed': None,
    }
    record.update(fields)
    return record


def _app_summary(app, with_status=True):
    info = {
        'name': app['name'],
        'app_dir': app['app_dir'],
        'domain': app.get('domain'),
        'port': app.get('port'),
        'deployed_ref_type': app.get('deployed_ref_type'),
        'deployed_ref': app.get('deployed_ref'),
        'last_deployed': app.get('last_deployed'),
        'has_ssh_override': bool(app.get('ssh_key_override')),
        'deployed': bool(app.get('domain')) and systemd_ops.unit_exists(app['name']),
    }
    if with_status:
        info['status'] = (systemd_ops.status(app['name']) if info['deployed']
                          else {'state': 'not-deployed', 'sub': None, 'memory': None, 'uptime': None})
        info['current_ref'] = git_ops.current_ref(app['app_dir'])
    return info


def sync_apps_from_systemd():
    """Register any anvil-*.service units Forge doesn't know about, so a
    rebuilt registry doesn't lose track of deployed apps."""
    try:
        units = systemd_ops.scan_units()
    except Exception as e:
        print(f"Forge: systemd scan failed: {e!r}")
        return

    def _merge(apps):
        for unit in units:
            if not unit['app_dir'] or not _config.APP_NAME_RE.match(unit['name'] or ''):
                continue
            if unit['name'] not in apps:
                apps[unit['name']] = _new_app_record(
                    unit['name'], unit['app_dir'], domain=unit['domain'],
                    port=unit['port'], uplink_key=unit['uplink_key'] or '')
                print(f"Forge: discovered existing app '{unit['name']}' from systemd")
    _store.update('apps', _merge)


try:
    sync_apps_from_systemd()
except Exception as _e:
    print(f"Forge: startup app sync skipped: {_e!r}")


# ---------------------------------------------------------------------------
# Listing / details
# ---------------------------------------------------------------------------

@authenticated
def list_apps():
    return [_app_summary(app) for _, app in sorted(_store.read('apps').items())]


@authenticated
def get_app_details(name):
    app = get_app_record(name)
    details = _app_summary(app)
    try:
        details['branches'] = git_ops.list_branches(app['app_dir'])
    except Exception as e:
        details['branches'] = []
        details['git_error'] = str(e)[:300]
    details['uplink_key'] = app.get('uplink_key')
    return details


@authenticated
def get_app_commits(name, branch=None, n=25):
    app = get_app_record(name)
    return git_ops.list_commits(app['app_dir'], branch=branch, n=n)


# ---------------------------------------------------------------------------
# Cloning
# ---------------------------------------------------------------------------

@authenticated
def add_app(app_id, name, ssh_key_override=''):
    _config.validate_app_name(name)
    if _store.get('apps', name) is not None:
        raise ValueError(f"An app called '{name}' already exists")
    dest = _config.safe_app_path(name)
    if os.path.exists(dest):
        raise ValueError(
            f"A directory already exists at {dest} (an old or orphaned clone?). "
            "Remove it first, or choose a different name.")
    git_ops.anvil_git_url(app_id)  # validates the app id + email setting early
    op_id = _ops.new_op(f"Clone {name}")
    anvil.server.launch_background_task(
        'forge_clone_app', op_id, app_id, name, ssh_key_override or '')
    return op_id


@anvil.server.background_task
def forge_clone_app(op_id, app_id, name, ssh_key_override):
    try:
        dest = _ops.run_op_step(
            op_id, f"Cloning app {app_id} into {name}...",
            lambda: git_ops.clone(app_id, name, override_key=ssh_key_override))
        record = _new_app_record(name, dest, ssh_key_override=ssh_key_override or '')

        def _register(apps):
            if name in apps:
                raise ValueError(f"An app called '{name}' already exists")
            apps[name] = record
        _store.update('apps', _register)
        _ops.log(op_id, f"Cloned to {dest}. The app is ready to deploy.")
        _ops.finish(op_id)
    except Exception as e:
        _ops.finish(op_id, error=str(e)[:1000])


# ---------------------------------------------------------------------------
# Deployment
# ---------------------------------------------------------------------------

@authenticated
def deploy_app(name, domain, ref_type='branch', ref='master'):
    get_app_record(name)
    _config.validate_domain(domain)
    _config.validate_ref(ref_type, ref)
    for other_name, other in _store.read('apps').items():
        if other.get('domain') == domain.lower() and other_name != name:
            raise ValueError(f"Domain {domain} is already used by app '{other_name}'")
    op_id = _ops.new_op(f"Deploy {name}")
    anvil.server.launch_background_task(
        'forge_deploy_app', op_id, name, domain.lower(), ref_type, ref)
    return op_id


def _reserve_deploy_slot(name):
    """Atomically assign a port + uplink key to the app (if not already set),
    under the store lock so concurrent deploys can't pick the same port and a
    retry after a later failure reuses the same slot. Returns (port, key)."""
    unit_ports = {u['port'] for u in systemd_ops.scan_units() if u['port']}
    out = {}

    def _assign(apps):
        app = apps.get(name)
        if app is None:
            raise ValueError(f"Unknown app: {name}")
        if not app.get('port'):
            used = set(unit_ports)
            used.update(int(a['port']) for a in apps.values() if a.get('port'))
            port = 3001
            while port in used:
                port += 1
            app['port'] = port
        if not app.get('uplink_key'):
            app['uplink_key'] = secrets.token_hex(24)
        out['port'], out['uplink_key'] = app['port'], app['uplink_key']
    _store.update('apps', _assign)
    return out['port'], out['uplink_key']


@anvil.server.background_task
def forge_deploy_app(op_id, name, domain, ref_type, ref):
    try:
        app = get_app_record(name)
        _ops.run_op_step(op_id, f"Checking out {ref_type} '{ref}'...",
                         lambda: git_ops.checkout(app, ref_type, ref))

        port, uplink_key = _reserve_deploy_slot(name)
        # Persist the deploy target up front, so that if a later (network) step
        # like certbot fails, the registry already reflects the port/key/domain
        # and a retry reuses the same slot instead of orphaning a unit on a new
        # port. last_deployed is only stamped once the deploy fully succeeds.
        _update_app(name, domain=domain, deployed_ref_type=ref_type, deployed_ref=ref)

        _ops.run_op_step(op_id, f"Writing systemd unit (port {port})...",
                         lambda: systemd_ops.write_unit(name, app['app_dir'], domain, port, uplink_key))
        _ops.run_op_step(op_id, "Enabling service...",
                         lambda: systemd_ops.systemctl('enable', name))
        _ops.run_op_step(op_id, "Writing nginx config...",
                         lambda: nginx_ops.write_config(domain, port))
        _ops.run_op_step(op_id, "Requesting SSL certificate (certbot)...",
                         lambda: certbot_ops.obtain_certificate(domain))
        _ops.run_op_step(op_id, "Starting service...",
                         lambda: systemd_ops.systemctl('restart', name))

        _update_app(name, last_deployed=_utcnow_iso())
        _ops.log(op_id, f"Deployed: https://{domain}")
        _ops.finish(op_id)
    except Exception as e:
        _ops.finish(op_id, error=str(e)[:1000])


@authenticated
def change_ref(name, ref_type, ref):
    get_app_record(name)
    _config.validate_ref(ref_type, ref)
    if not systemd_ops.unit_exists(name):
        raise ValueError("App is not deployed yet — use Deploy instead")
    op_id = _ops.new_op(f"Change ref of {name}")
    anvil.server.launch_background_task('forge_change_ref', op_id, name, ref_type, ref)
    return op_id


@anvil.server.background_task
def forge_change_ref(op_id, name, ref_type, ref):
    try:
        app = get_app_record(name)
        _ops.run_op_step(op_id, f"Checking out {ref_type} '{ref}'...",
                         lambda: git_ops.checkout(app, ref_type, ref))
        _ops.run_op_step(op_id, "Restarting service...",
                         lambda: systemd_ops.systemctl('restart', name))
        _update_app(name, deployed_ref_type=ref_type, deployed_ref=ref,
                    last_deployed=_utcnow_iso())
        _ops.finish(op_id)
    except Exception as e:
        _ops.finish(op_id, error=str(e)[:1000])


# ---------------------------------------------------------------------------
# Day-to-day management
# ---------------------------------------------------------------------------

@authenticated
def app_action(name, action):
    """start / stop / restart for a deployed app."""
    get_app_record(name)
    if action not in ('start', 'stop', 'restart'):
        raise ValueError(f"Unsupported action: {action}")
    systemd_ops.systemctl(action, name)
    return systemd_ops.status(name)


@authenticated
def fetch_app(name):
    app = get_app_record(name)
    out = git_ops.fetch(app)
    return out[-2000:] if out else "Fetched (already up to date)."


@authenticated
def set_app_ssh_key(name, key_text):
    get_app_record(name)
    _update_app(name, ssh_key_override=(key_text or '').strip())


@authenticated
def set_app_uplink_key(name, key_text):
    get_app_record(name)
    _update_app(name, uplink_key=(key_text or '').strip())


@authenticated
def delete_app(name, delete_directory=False):
    get_app_record(name)
    op_id = _ops.new_op(f"Delete {name}")
    anvil.server.launch_background_task(
        'forge_delete_app', op_id, name, bool(delete_directory))
    return op_id


@anvil.server.background_task
def forge_delete_app(op_id, name, delete_directory):
    try:
        app = get_app_record(name)
        if systemd_ops.unit_exists(name):
            _ops.run_op_step(op_id, "Stopping service...",
                             lambda: systemd_ops.systemctl('stop', name))
            _ops.run_op_step(op_id, "Disabling service...",
                             lambda: systemd_ops.systemctl('disable', name))
            _ops.run_op_step(op_id, "Removing systemd unit...",
                             lambda: systemd_ops.remove_unit(name))
        if app.get('domain'):
            _ops.run_op_step(op_id, "Removing nginx config...",
                             lambda: nginx_ops.remove_config(app['domain']))
        if delete_directory:
            app_dir = _config.safe_app_path(name)
            if os.path.isdir(app_dir):
                _ops.run_op_step(op_id, f"Deleting {app_dir} (including its database)...",
                                 lambda: shutil.rmtree(app_dir))

        def _drop_tasks(tasks):
            for task_id in [i for i, t in tasks.items() if t.get('app_name') == name]:
                del tasks[task_id]
        _store.update('scheduled_tasks', _drop_tasks)
        _store.delete('apps', name)
        _ops.log(op_id, "App removed.")
        _ops.finish(op_id)
    except Exception as e:
        _ops.finish(op_id, error=str(e)[:1000])
