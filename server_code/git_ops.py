"""Git operations for cloning and updating managed apps via Anvil's SSH git access."""
import os
import subprocess
import tempfile
from urllib.parse import quote

from . import _config


def anvil_git_url(app_id):
    email = _config.get_setting('anvil_email')
    if not email:
        raise ValueError("Set your Anvil account email in Settings first")
    app_id = (app_id or '').strip()
    if not _config.ANVIL_APP_ID_RE.match(app_id):
        raise ValueError(f"'{app_id}' does not look like an Anvil app ID")
    return f"ssh://{quote(email, safe='')}@anvil.works:2222/{app_id}.git"


def _key_for_app(app_row=None, override_key=None):
    key = (override_key or '').strip()
    if not key and app_row is not None:
        key = (app_row['ssh_key_override'] or '').strip()
    if not key:
        key = (_config.get_setting('global_ssh_key') or '').strip()
    if not key:
        raise ValueError("No SSH key configured — paste one in Settings first")
    return key


def _git(args, key_text, cwd=None, timeout=300):
    """Run a git command with the given SSH private key. The key is written
    to a 0600 temp file and removed as soon as the command finishes."""
    keyfile = tempfile.NamedTemporaryFile(
        mode='w', prefix='forge-key-', suffix='.pem', delete=False)
    try:
        os.chmod(keyfile.name, 0o600)
        keyfile.write(key_text.strip() + '\n')
        keyfile.close()
        env = dict(os.environ,
                   GIT_SSH_COMMAND=(
                       f"ssh -i {keyfile.name} -o IdentitiesOnly=yes "
                       f"-o StrictHostKeyChecking=accept-new -o BatchMode=yes"),
                   GIT_TERMINAL_PROMPT='0')
        return _config.run(['git'] + args, cwd=cwd, env=env, timeout=timeout)
    finally:
        try:
            os.unlink(keyfile.name)
        except OSError:
            pass


def _git_local(args, cwd, timeout=60):
    """Git commands that never touch the network."""
    return _config.run(['git'] + args, cwd=cwd, timeout=timeout)


def clone(app_id, name, override_key=None):
    """Clone an Anvil app into the apps base directory. Returns the app dir."""
    dest = _config.safe_app_path(name)
    if os.path.exists(dest):
        raise ValueError(f"Directory already exists: {dest}")
    url = anvil_git_url(app_id)
    key = _key_for_app(override_key=override_key)
    _git(['clone', url, dest], key, timeout=600)
    return dest


def fetch(app_row):
    """Non-destructive `git fetch` so Forge knows about remote changes."""
    return _git(['fetch', 'origin', '--prune'], _key_for_app(app_row),
                cwd=app_row['app_dir'], timeout=300)


def list_branches(app_dir):
    out = _git_local(['for-each-ref', '--format=%(refname:short)',
                      'refs/remotes/origin', 'refs/heads'], cwd=app_dir)
    branches = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.endswith('/HEAD'):
            continue
        name = line[len('origin/'):] if line.startswith('origin/') else line
        if name and name not in branches:
            branches.append(name)
    return branches


def list_commits(app_dir, branch=None, n=25):
    ref = []
    if branch:
        _config.validate_ref('branch', branch)
        # Prefer the remote-tracking ref; fall back to the local branch.
        for cand in (f'origin/{branch}', branch):
            try:
                _git_local(['rev-parse', '--verify', '--quiet', cand + '^{commit}'], cwd=app_dir)
                ref = [cand]
                break
            except _config.CommandError:
                continue
    out = _git_local(['log', '--format=%H%x09%h%x09%cI%x09%s', f'-{int(n)}'] + ref,
                     cwd=app_dir)
    commits = []
    for line in out.splitlines():
        parts = line.split('\t', 3)
        if len(parts) == 4:
            commits.append({'hash': parts[0], 'short': parts[1],
                            'date': parts[2], 'message': parts[3]})
    return commits


def checkout(app_row, ref_type, ref):
    """Check out the requested ref. For a branch this also pulls the latest
    commit; for a commit hash it pins a detached checkout."""
    _config.validate_ref(ref_type, ref)
    app_dir = app_row['app_dir']
    if ref_type == 'branch':
        key = _key_for_app(app_row)
        _git(['fetch', 'origin', '--prune'], key, cwd=app_dir, timeout=300)
        _git_local(['checkout', '-f', '-B', ref, f'origin/{ref}'], cwd=app_dir)
    else:
        _git_local(['checkout', '-f', '--detach', ref], cwd=app_dir)


def current_ref(app_dir):
    try:
        head = _git_local(['rev-parse', '--short', 'HEAD'], cwd=app_dir).strip()
        branch = _git_local(['rev-parse', '--abbrev-ref', 'HEAD'], cwd=app_dir).strip()
        return {'commit': head, 'branch': None if branch == 'HEAD' else branch}
    except _config.CommandError:
        return {'commit': None, 'branch': None}


def public_key_from_private(key_text):
    """Derive the OpenSSH public key for a pasted private key."""
    keyfile = tempfile.NamedTemporaryFile(
        mode='w', prefix='forge-key-', suffix='.pem', delete=False)
    try:
        os.chmod(keyfile.name, 0o600)
        keyfile.write(key_text.strip() + '\n')
        keyfile.close()
        return _config.run(['ssh-keygen', '-y', '-f', keyfile.name], timeout=20).strip()
    finally:
        try:
            os.unlink(keyfile.name)
        except OSError:
            pass
