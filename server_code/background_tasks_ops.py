"""Background-task management for managed apps, via Uplink."""
from . import _config, uplink_client
from .auth import authenticated


@authenticated
def bg_list_tasks(name):
    return uplink_client.call_app(name, 'bg_list', timeout=30)


@authenticated
def bg_launch_task(name, task_name):
    if not _config.TASK_NAME_RE.match(task_name or ''):
        raise ValueError(f"'{task_name}' is not a valid task name")
    return uplink_client.call_app(name, 'bg_launch', {'task_name': task_name}, timeout=30)


@authenticated
def bg_kill_task(name, task_id):
    return uplink_client.call_app(name, 'bg_kill', {'task_id': task_id}, timeout=30)
