"""Long-running operation tracking.

Cloning, deploying and deleting apps take longer than a server call is
allowed to run, so they execute as background tasks that report progress
into forge-config/ops.json. The client polls get_operation().
"""
import datetime
import secrets

from . import _store
from .auth import authenticated


def new_op(label):
    op_id = secrets.token_hex(8)
    _store.put('ops', op_id, {
        'label': label,
        'status': 'running',
        'log': '',
        'error': None,
        'started': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    return op_id


def _update(op_id, **changes):
    def _apply(ops):
        if op_id in ops:
            ops[op_id].update(changes)
    _store.update('ops', _apply)


def log(op_id, line):
    def _append(ops):
        op = ops.get(op_id)
        if op is not None:
            op['log'] = (op['log'] + line + '\n')[-20000:]
    _store.update('ops', _append)
    print(f"[forge-op {op_id}] {line}")


def finish(op_id, error=None):
    _update(op_id, status=('error' if error else 'done'), error=error)


def run_op_step(op_id, description, fn):
    """Run one step of an operation, logging the outcome. Re-raises errors."""
    log(op_id, description)
    try:
        return fn()
    except Exception as e:
        log(op_id, f"FAILED: {e}")
        raise


def cleanup_old_ops():
    """Drop ops older than a day; called from the scheduled-task runner."""
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=1)).isoformat()

    def _prune(ops):
        for op_id in [i for i, op in ops.items()
                      if not op.get('started') or op['started'] < cutoff]:
            del ops[op_id]
    _store.update('ops', _prune)


@authenticated
def get_operation(op_id):
    if not isinstance(op_id, str) or len(op_id) > 32:
        raise ValueError("Bad operation id")
    return _store.get('ops', op_id)
