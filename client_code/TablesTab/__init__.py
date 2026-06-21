from ._anvil_designer import TablesTabTemplate
from anvil import *
import json

from .. import api, ui
from ..AddRowDialog import AddRowDialog

PAGE_SIZE = 50
UNEDITABLE = ('link_single', 'link_multiple', 'liveObject', 'liveObjectArray', 'media')
CELL_HINTS = {'number': 'number', 'datetime': 'YYYY-MM-DDTHH:MM:SS',
              'date': 'YYYY-MM-DD', 'simpleObject': 'JSON'}


class TablesTab(TablesTabTemplate):
    def __init__(self, parent_page, **properties):
        super().__init__(**properties)
        self.page = parent_page
        self.columns = []
        self.current_page = 0
        self.total = 0
        self._load_tables()

    # ------------------------------------------------------------------
    def _load_tables(self):
        try:
            tables = api.call('dt_list_tables', self.page.app_name)
        except Exception as e:
            self._show_status(f"Could not connect to this app's Uplink: {e}")
            return
        if not tables:
            self._show_status("This app has no data tables.")
            return
        self.table_dropdown.items = tables
        self.table_dropdown.selected_value = tables[0]
        self.table_change()

    def _show_status(self, message):
        self.status_text.text = str(message)
        self.status_text.visible = True
        self.grid_panel.clear()
        self.pager_panel.visible = False

    @property
    def table_name(self):
        return self.table_dropdown.selected_value

    # ------------------------------------------------------------------
    def table_change(self, **event_args):
        if not self.table_name:
            return
        try:
            self.columns = api.call('dt_table_meta', self.page.app_name, self.table_name)
        except Exception as e:
            self._show_status(e)
            return
        self.current_page = 0
        self.load_rows()

    def load_rows(self):
        try:
            result = api.call('dt_search', self.page.app_name, self.table_name,
                              self.current_page, PAGE_SIZE)
        except Exception as e:
            self._show_status(e)
            return
        self.status_text.visible = False
        self.total = result['total']
        self._render_grid(result['rows'])
        pages = max(1, -(-self.total // PAGE_SIZE))
        self.page_text.text = f"Page {self.current_page + 1} of {pages} ({self.total} rows)"
        self.pager_panel.visible = True
        self.prev_button.enabled = self.current_page > 0
        self.next_button.enabled = self.current_page + 1 < pages

    # ------------------------------------------------------------------
    def _render_grid(self, rows):
        self.grid_panel.clear()
        grid = DataGrid(rows_per_page=PAGE_SIZE + 1, show_page_controls=False)
        grid.columns = [{'id': c['name'], 'title': f"{c['name']} ({c['type']})",
                         'data_key': c['name']} for c in self.columns]
        grid.columns += [{'id': '_actions', 'title': '', 'data_key': '_actions', 'width': 60}]
        for row in rows:
            grid.add_component(self._make_row_panel(row))
        if not rows:
            empty = DataRowPanel()
            empty.add_component(Label(text='(no rows)'),
                                column=self.columns[0]['name'] if self.columns else '_actions')
            grid.add_component(empty)
        self.grid_panel.add_component(grid)

    def _make_row_panel(self, row):
        panel = DataRowPanel()
        for col in self.columns:
            panel.add_component(
                self._make_cell(row, col['name'], col['type']), column=col['name'])
        delete_btn = Button(icon='fa:trash', role='f-btn-icon', tooltip='Delete row')
        delete_btn.add_event_handler(
            'click', lambda r=row['id'], **e: self._delete_row(r))
        panel.add_component(delete_btn, column='_actions')
        return panel

    def _make_cell(self, row, column, col_type):
        value = (row.get('values') or {}).get(column)
        if col_type in UNEDITABLE:
            lbl = Label(text=ui.cell_display(value), role=['f-mono', 'f-cell'])
            lbl.tooltip = ui.value_to_text(value)[:500]
            return lbl
        if col_type == 'bool':
            box = CheckBox(checked=bool(value))
            box.add_event_handler(
                'change',
                lambda r=row['id'], c=column, b=box, **e: self._save_cell(r, c, b.checked))
            return box
        link = Link(text=ui.cell_display(value) or '—', role=['f-link', 'f-cell'], font_size=13)
        link.tooltip = ui.value_to_text(value)[:500]
        link.add_event_handler(
            'click',
            lambda r=row['id'], c=column, t=col_type, v=value, l=link, **e:
                self._edit_cell(r, c, t, v, l))
        return link

    def _edit_cell(self, row_id, column, col_type, value, link):
        parent = link.parent
        if isinstance(value, (dict, list)):
            raw = json.dumps(value)
        elif value is None:
            raw = ''
        else:
            raw = str(value)
        box = TextBox(text=raw, role='f-mono', placeholder=CELL_HINTS.get(col_type, ''))
        state = {'done': False}

        def finish(save):
            # Enter saves; clicking away or Escape cancels (restores the cell
            # in place without writing), so an accidental blur never mutates data.
            if state['done']:
                return
            state['done'] = True
            if save:
                self._save_cell(row_id, column, box.text)
            else:
                try:
                    parent.add_component(link, column=column)
                    box.remove_from_parent()
                except Exception:
                    self.load_rows()

        box.add_event_handler('pressed_enter', lambda **e: finish(True))
        box.add_event_handler('lost_focus', lambda **e: finish(False))
        parent.add_component(box, column=column)
        link.remove_from_parent()
        box.focus()
        try:
            import anvil.js
            node = anvil.js.get_dom_node(box)
            el = node if getattr(node, 'tagName', '') == 'INPUT' else node.querySelector('input')
            if el is not None:
                el.addEventListener('keydown',
                                    lambda ev: finish(False) if ev.key == 'Escape' else None)
        except Exception:
            pass

    def _save_cell(self, row_id, column, value):
        try:
            api.call('dt_update_cell', self.page.app_name, self.table_name,
                     row_id, column, value)
            ui.notify(f"Saved {column}", timeout=2)
        except Exception as e:
            ui.show_error(e)
        self.load_rows()

    def _delete_row(self, row_id):
        if not ui.confirm_dialog("Delete this row? This cannot be undone.",
                                 ok_label="Delete row"):
            return
        try:
            api.call('dt_delete_row', self.page.app_name, self.table_name, row_id)
            ui.notify("Row deleted")
        except Exception as e:
            ui.show_error(e)
        self.load_rows()

    # ------------------------------------------------------------------
    def add_row_click(self, **event_args):
        if not self.table_name:
            return
        dlg = AddRowDialog(self.columns)
        if not alert(content=dlg, title=f"Add row to {self.table_name}", large=True,
                     buttons=[("Add", True), ("Cancel", False)]):
            return
        try:
            api.call('dt_add_row', self.page.app_name, self.table_name, dlg.values)
            ui.notify("Row added")
            # jump to the page the new row landed on so it's visible
            self.current_page = self.total // PAGE_SIZE
        except Exception as e:
            ui.show_error(e)
        self.load_rows()

    def refresh_click(self, **event_args):
        if self.table_name:
            self.table_change()
        else:
            self._load_tables()

    def prev_click(self, **event_args):
        if self.current_page > 0:
            self.current_page -= 1
            self.load_rows()

    def next_click(self, **event_args):
        self.current_page += 1
        self.load_rows()
