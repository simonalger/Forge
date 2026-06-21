from ._anvil_designer import AppsTemplate
from anvil import *

from .. import api, ui
from ..AddAppDialog import AddAppDialog
from ..OpProgressDialog import run_operation


class Apps(AppsTemplate):
    def __init__(self, **properties):
        super().__init__(**properties)
        self._apps = []
        self.refresh()

    def refresh(self):
        try:
            self._apps = api.call('list_apps')
        except Exception as e:
            ui.show_error(e)
            return
        # Only offer the filter once there are enough apps to bother filtering.
        self.filter_box.visible = len(self._apps) > 5
        self._render()

    def _render(self):
        self.list_panel.clear()
        if not self._apps:
            self.status_text.text = "No apps yet — click Add App to clone one from Anvil."
            self.status_text.visible = True
            return
        q = (self.filter_box.text or '').strip().lower()
        shown = [a for a in self._apps
                 if q in a['name'].lower() or q in (a.get('domain') or '').lower()]
        self.status_text.visible = not shown
        if not shown:
            self.status_text.text = f"No apps match “{q}”."
            return
        self.status_text.visible = False
        for app in shown:
            self.list_panel.add_component(self._make_row(app))

    def filter_box_change(self, **event_args):
        self._render()

    def _make_row(self, app):
        card = ColumnPanel(role='f-card-row')
        row = FlowPanel(spacing='medium', align='left')
        name_link = Link(text=app['name'], role='f-link', bold=True, font_size=16)
        name_link.add_event_handler(
            'click', lambda n=app['name'], **e: get_open_form().navigate('app_detail', name=n))
        row.add_component(name_link)
        row.add_component(ui.status_chip(app.get('status')))
        row.add_component(Label(text=app['domain'] or 'not deployed', role='f-muted'))
        ref = app.get('deployed_ref')
        if ref:
            ref_label = f"{app.get('deployed_ref_type')}: {ref[:12]}"
            row.add_component(Label(text=ref_label, role=['f-mono', 'f-small']))
        card.add_component(row)
        return card

    def add_button_click(self, **event_args):
        dlg = AddAppDialog()
        if not alert(content=dlg, title="Add App", large=True,
                     buttons=[("Clone", True), ("Cancel", False)]):
            return
        values = dlg.values
        if not values['app_id'] or not values['name']:
            ui.show_error("App ID and name are both required")
            return
        try:
            op_id = api.call('add_app', values['app_id'], values['name'],
                             values['ssh_key_override'])
        except Exception as e:
            ui.show_error(e)
            return
        if run_operation(op_id, f"Cloning {values['name']}..."):
            ui.notify(f"Cloned {values['name']}")
        self.refresh()
