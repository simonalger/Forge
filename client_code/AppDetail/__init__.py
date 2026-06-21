from ._anvil_designer import AppDetailTemplate
from anvil import *

from .. import api, ui

TABS = [
    ('overview', 'Overview'),
    ('logs', 'Logs'),
    ('tables', 'Data Tables'),
    ('bg_tasks', 'Background Tasks'),
    ('scheduled', 'Scheduled Tasks'),
]


class AppDetail(AppDetailTemplate):
    def __init__(self, name=None, tab='overview', **properties):
        super().__init__(**properties)
        self.app_name = name
        self.details = None
        self._tab_buttons = {}
        for key, label in TABS:
            btn = Button(text=label, role='f-tab')
            btn.add_event_handler('click', lambda k=key, **e: self.show_tab(k))
            self._tab_buttons[key] = btn
            self.tab_bar.add_component(btn)
        self.refresh_details()
        self.show_tab(tab)

    def refresh_details(self):
        try:
            self.details = api.call('get_app_details', self.app_name)
        except Exception as e:
            ui.show_error(e)
            self.details = {'name': self.app_name}
        self.heading_name.text = self.details.get('name') or ''
        self.chip_panel.clear()
        self.chip_panel.add_component(ui.status_chip(self.details.get('status')))
        if self.details.get('domain'):
            self.chip_panel.add_component(
                Link(text=self.details['domain'], role='f-link',
                     url=f"https://{self.details['domain']}"))

    def show_tab(self, key, **tab_kwargs):
        from ..OverviewTab import OverviewTab
        from ..LogsTab import LogsTab
        from ..TablesTab import TablesTab
        from ..BgTasksTab import BgTasksTab
        from ..SchedTab import SchedTab
        tabs = {'overview': OverviewTab, 'logs': LogsTab, 'tables': TablesTab,
                'bg_tasks': BgTasksTab, 'scheduled': SchedTab}
        if key not in tabs:
            key = 'overview'
        for tab_key, btn in self._tab_buttons.items():
            btn.role = ['f-tab', 'f-tab-active'] if tab_key == key else 'f-tab'
        self.tab_content.clear()
        self.tab_content.add_component(tabs[key](self, **tab_kwargs))

    def back_click(self, **event_args):
        get_open_form().navigate('apps')
