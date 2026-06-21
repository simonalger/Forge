"""Standalone Uplink worker, run as a subprocess by uplink_client.py.

Forge's own server code runs inside the anvil-app-server downlink, which has
its own live `anvil.server` connection; calling anvil.server.connect() there
would clobber it. So every Uplink interaction with a managed app happens in
a fresh subprocess running this script:

    python _uplink_worker.py  < {"url": ..., "key": ..., "op": ..., "params": {...}}

It prints a single JSON document on stdout: {"ok": true, "result": ...} or
{"ok": false, "error": "..."}.

Requires the `anvil-uplink` package in the Python environment that runs
anvil-app-server.
"""
import datetime
import itertools
import json
import sys


def _jsonable(value, depth=0):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_jsonable(v, depth + 1) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v, depth + 1) for k, v in value.items()}
    type_name = type(value).__name__
    if type_name == 'Row' or 'Row' in type_name:
        try:
            return {'__link_row_id': value.get_id()}
        except Exception:
            return '<linked row>'
    if hasattr(value, 'content_type'):
        return f"<media: {getattr(value, 'content_type', '?')}>"
    return repr(value)


def _get_table(table_name):
    import anvil.tables
    # Attribute access, not item access: the uplink's lazy app_tables wrapper
    # routes everything through __getattr__.
    return getattr(anvil.tables.app_tables, table_name)


def _list_table_names():
    try:
        from anvil.tables.v2._app_tables import _fill_cache
        return sorted(_fill_cache().keys())
    except Exception:
        pass
    try:
        import anvil.tables
        return sorted(anvil.tables.list_tables())
    except Exception as e:
        raise RuntimeError(f"Could not enumerate tables: {e!r}")


def _coerce(value, col_type):
    """Coerce a value sent from the Forge UI to the column's Python type."""
    if value is None or value == '':
        return None
    if col_type == 'number':
        f = float(value)
        return int(f) if f.is_integer() else f
    if col_type == 'bool':
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ('true', '1', 'yes', 'on')
    if col_type == 'datetime':
        return datetime.datetime.fromisoformat(str(value))
    if col_type == 'date':
        return datetime.date.fromisoformat(str(value))
    if col_type == 'simpleObject':
        if isinstance(value, (dict, list, int, float, bool)):
            return value
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    if col_type in ('link_single', 'link_multiple', 'liveObject', 'liveObjectArray', 'media'):
        raise ValueError(f"Editing '{col_type}' columns is not supported from Forge")
    return str(value)


def _column_types(table):
    return {c['name']: c['type'] for c in table.list_columns()}


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------

def op_list_tables(params):
    return _list_table_names()


def op_table_meta(params):
    table = _get_table(params['table'])
    return [{'name': c['name'], 'type': c['type']} for c in table.list_columns()]


def op_search(params):
    table = _get_table(params['table'])
    page = max(0, int(params.get('page', 0)))
    page_size = max(1, min(int(params.get('page_size', 50)), 200))
    results = table.search()
    total = len(results)
    start = page * page_size
    rows = []
    for row in itertools.islice(iter(results), start, start + page_size):
        rows.append({'id': row.get_id(),
                     'values': {k: _jsonable(v) for k, v in dict(row).items()}})
    return {'total': total, 'page': page, 'page_size': page_size, 'rows': rows}


def op_update_cell(params):
    table = _get_table(params['table'])
    row = table.get_by_id(params['row_id'])
    if row is None:
        raise ValueError("Row no longer exists")
    column = params['column']
    col_type = _column_types(table).get(column)
    if col_type is None:
        raise ValueError(f"Unknown column: {column}")
    row[column] = _coerce(params.get('value'), col_type)
    return True


def op_delete_row(params):
    table = _get_table(params['table'])
    row = table.get_by_id(params['row_id'])
    if row is not None:
        row.delete()
    return True


def op_add_row(params):
    table = _get_table(params['table'])
    types = _column_types(table)
    values = {}
    for column, value in (params.get('values') or {}).items():
        if column not in types or value in (None, ''):
            continue
        values[column] = _coerce(value, types[column])
    table.add_row(**values)
    return True


def _task_info(task):
    info = {'id': None, 'task_name': None, 'start_time': None,
            'status': 'unknown', 'error': None}
    for field, getter in (('id', 'get_id'), ('task_name', 'get_task_name'),
                          ('start_time', 'get_start_time')):
        try:
            info[field] = _jsonable(getattr(task, getter)())
        except Exception:
            pass
    try:
        termination = task.get_termination_status()
        info['status'] = termination or 'running'
    except Exception as e:
        info['status'] = 'unknown'
        info['error'] = repr(e)
    if info['status'] == 'failed':
        try:
            task.get_error()
        except Exception as e:
            info['error'] = str(e)[:500]
    return info


def op_bg_list(params):
    import anvil.server
    tasks = anvil.server.list_background_tasks(all_environments=True)
    return [_task_info(t) for t in tasks]


def op_bg_launch(params):
    import anvil.server
    task = anvil.server.launch_background_task(params['task_name'])
    return _task_info(task)


def op_bg_kill(params):
    import anvil.server
    task = anvil.server.get_background_task(params['task_id'])
    if task is not None:
        task.kill()
    return True


OPS = {
    'list_tables': op_list_tables,
    'table_meta': op_table_meta,
    'search': op_search,
    'update_cell': op_update_cell,
    'delete_row': op_delete_row,
    'add_row': op_add_row,
    'bg_list': op_bg_list,
    'bg_launch': op_bg_launch,
    'bg_kill': op_bg_kill,
}


def main():
    request = json.loads(sys.stdin.read())
    import anvil.server
    anvil.server.connect(request['key'], url=request['url'], quiet=True)
    try:
        handler = OPS[request['op']]
        result = handler(request.get('params') or {})
        print(json.dumps({'ok': True, 'result': result}))
    finally:
        try:
            anvil.server.disconnect()
        except Exception:
            pass


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(json.dumps({'ok': False, 'error': f"{type(e).__name__}: {e}"}))
        sys.exit(0)
