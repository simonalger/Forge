"""Scheduled tasks for managed apps.

Forge replaces Anvil's cloud scheduler: a runner fires every minute (wired
up natively in anvil.yaml's scheduled_tasks), finds due entries in
forge-config/scheduled_tasks.json and launches the target background task
in the managed app over its Uplink.
"""
import datetime
import uuid

import anvil.server

from . import _config, _ops, _store, uplink_client
from .auth import authenticated

SCHEDULE_TYPES = ('minutes', 'hours', 'days', 'weeks')


def _utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def _parse_time_of_day(time_of_day):
    try:
        hour, minute = (time_of_day or '00:00').split(':')
        return int(hour), int(minute)
    except (ValueError, AttributeError):
        raise ValueError(f"time_of_day must be HH:MM (got {time_of_day!r})")


def compute_next_run(schedule_type, interval, day_of_week=None, time_of_day=None,
                     after=None, base=None):
    """Earliest run time strictly after `after` (default: now), in UTC.

    For minute/hour cadences, if `base` (the previous intended run time) is
    given, the next run is advanced from it by whole intervals — so the
    schedule keeps its cadence instead of drifting by however long the run
    took, while still collapsing any runs missed during downtime into one."""
    now = after or _utcnow()
    interval = max(1, int(interval))
    if schedule_type in ('minutes', 'hours'):
        step = datetime.timedelta(**{schedule_type: interval})
        nxt = (base + step) if base is not None else (now + step)
        while nxt <= now:
            nxt += step
        return nxt

    hour, minute = _parse_time_of_day(time_of_day)
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if schedule_type == 'days':
        while candidate <= now:
            candidate += datetime.timedelta(days=interval)
        return candidate
    if schedule_type == 'weeks':
        dow = int(day_of_week or 0)  # 0=Monday .. 6=Sunday
        candidate += datetime.timedelta(days=(dow - candidate.weekday()) % 7)
        while candidate <= now:
            candidate += datetime.timedelta(weeks=interval)
        return candidate
    raise ValueError(f"schedule_type must be one of {SCHEDULE_TYPES}")


def _task_summary(task_id, task):
    return {
        'id': task_id,
        'app_name': task.get('app_name'),
        'task_name': task.get('task_name'),
        'schedule_type': task.get('schedule_type'),
        'schedule_interval': task.get('schedule_interval'),
        'day_of_week': task.get('day_of_week'),
        'time_of_day': task.get('time_of_day'),
        'enabled': task.get('enabled'),
        'last_run': task.get('last_run'),
        'last_run_status': task.get('last_run_status'),
        'next_run': task.get('next_run'),
    }


def _get_task(task_id):
    task = _store.get('scheduled_tasks', task_id) if isinstance(task_id, str) else None
    if task is None:
        raise ValueError("That scheduled task no longer exists")
    return task


@authenticated
def sched_list(name):
    from .apps import get_app_record
    get_app_record(name)
    return [_task_summary(task_id, task)
            for task_id, task in sorted(_store.read('scheduled_tasks').items())
            if task.get('app_name') == name]


@authenticated
def sched_save(name, fields, task_id=None):
    from .apps import get_app_record
    get_app_record(name)
    if not _config.TASK_NAME_RE.match(fields.get('task_name') or ''):
        raise ValueError("Choose a valid background task name")
    schedule_type = fields.get('schedule_type')
    if schedule_type not in SCHEDULE_TYPES:
        raise ValueError(f"schedule_type must be one of {SCHEDULE_TYPES}")
    interval = max(1, int(fields.get('schedule_interval') or 1))
    day_of_week = fields.get('day_of_week')
    time_of_day = fields.get('time_of_day')
    if schedule_type in ('days', 'weeks'):
        _parse_time_of_day(time_of_day)
    if schedule_type == 'weeks' and day_of_week is None:
        raise ValueError("Pick a day of the week for weekly schedules")

    values = dict(
        app_name=name, task_name=fields['task_name'], schedule_type=schedule_type,
        schedule_interval=interval,
        day_of_week=int(day_of_week) if day_of_week is not None else None,
        time_of_day=time_of_day or None,
        enabled=bool(fields.get('enabled', True)),
        next_run=compute_next_run(schedule_type, interval, day_of_week, time_of_day).isoformat())

    if task_id:
        task = dict(_get_task(task_id))
        task.update(values)
    else:
        task_id = uuid.uuid4().hex
        task = dict(last_run=None, last_run_status=None, **values)
    _store.put('scheduled_tasks', task_id, task)
    return _task_summary(task_id, task)


@authenticated
def sched_delete(task_id):
    if isinstance(task_id, str):
        _store.delete('scheduled_tasks', task_id)


@authenticated
def sched_set_enabled(task_id, enabled):
    task = dict(_get_task(task_id))
    task['enabled'] = bool(enabled)
    if enabled and (not task.get('next_run') or task['next_run'] <= _utcnow().isoformat()):
        task['next_run'] = compute_next_run(
            task['schedule_type'], task['schedule_interval'],
            task['day_of_week'], task['time_of_day']).isoformat()
    _store.put('scheduled_tasks', task_id, task)
    return _task_summary(task_id, task)


# ---------------------------------------------------------------------------
# The every-minute runner (wired up in anvil.yaml -> scheduled_tasks)
# ---------------------------------------------------------------------------

def _merge_task(task_id, **changes):
    """Apply changes to a single task under the store lock, without clobbering
    any concurrent edits to its other fields (and a no-op if it was deleted)."""
    def _apply(tasks):
        t = tasks.get(task_id)
        if t is not None:
            t.update(changes)
    _store.update('scheduled_tasks', _apply)


@anvil.server.background_task
def forge_scheduled_task_runner():
    now = _utcnow()
    for task_id, task in _store.read('scheduled_tasks').items():
        if not task.get('enabled'):
            continue
        prev_next = task.get('next_run')
        if not prev_next:
            _merge_task(task_id, next_run=compute_next_run(
                task['schedule_type'], task['schedule_interval'],
                task['day_of_week'], task['time_of_day']).isoformat())
            continue
        if prev_next > now.isoformat():
            continue
        status = 'failed'
        try:
            uplink_client.call_app(task['app_name'], 'bg_launch',
                                   {'task_name': task['task_name']}, timeout=30)
            status = 'success'
        except Exception as e:
            print(f"Forge scheduler: {task['task_name']} on "
                  f"{task.get('app_name')} failed: {e}")
        try:
            base = datetime.datetime.fromisoformat(prev_next)
        except ValueError:
            base = None
        # Merge only the run-tracking fields back, so an edit/disable/delete that
        # landed during the (up to 30s) launch above is not overwritten.
        _merge_task(
            task_id, last_run=now.isoformat(), last_run_status=status,
            next_run=compute_next_run(
                task['schedule_type'], task['schedule_interval'],
                task['day_of_week'], task['time_of_day'], after=now, base=base).isoformat())
    try:
        from . import metrics
        metrics.sample()
    except Exception as e:
        print(f"Forge: load sampling failed: {e}")
    try:
        _ops.cleanup_old_ops()
    except Exception:
        pass
