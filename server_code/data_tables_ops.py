"""Data Tables viewer/editor for managed apps, via Uplink."""
from . import uplink_client
from .auth import authenticated


@authenticated
def dt_list_tables(name):
    return uplink_client.call_app(name, 'list_tables', timeout=30)


@authenticated
def dt_table_meta(name, table):
    return uplink_client.call_app(name, 'table_meta', {'table': table}, timeout=30)


@authenticated
def dt_search(name, table, page=0, page_size=50):
    return uplink_client.call_app(
        name, 'search', {'table': table, 'page': page, 'page_size': page_size}, timeout=60)


@authenticated
def dt_update_cell(name, table, row_id, column, value):
    return uplink_client.call_app(
        name, 'update_cell',
        {'table': table, 'row_id': row_id, 'column': column, 'value': value}, timeout=30)


@authenticated
def dt_delete_row(name, table, row_id):
    return uplink_client.call_app(
        name, 'delete_row', {'table': table, 'row_id': row_id}, timeout=30)


@authenticated
def dt_add_row(name, table, values):
    return uplink_client.call_app(
        name, 'add_row', {'table': table, 'values': values}, timeout=30)
