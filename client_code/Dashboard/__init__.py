from ._anvil_designer import DashboardTemplate
from anvil import *

from .. import api, ui


class Dashboard(DashboardTemplate):
    def __init__(self, **properties):
        super().__init__(**properties)
        self._loading = False
        self._fail_count = 0
        from ..Load import Load
        self.load_panel.add_component(Load())  # live server-load gauges + charts
        self.refresh()

    def refresh_timer_tick(self, **event_args):
        self.refresh(quiet=True)

    def refresh(self, quiet=False):
        if self._loading:
            return
        self._loading = True
        try:
            apps = api.call('list_apps')
        except Exception as e:
            self._fail_count += 1
            if not quiet:
                ui.show_error(e)
            elif self._fail_count >= 3:
                self.status_text.text = "⚠  Can't reach Forge right now — retrying…"
                self.status_text.visible = True
            return
        finally:
            self._loading = False
        self._fail_count = 0
        self.status_text.visible = False
        self.cards_panel.clear()
        if not apps:
            self.cards_panel.add_component(Label(
                text=("No apps yet. Head to Apps → Add App to clone your first "
                      "app from Anvil."),
                role='f-muted'))
            return
        for app in apps:
            self.cards_panel.add_component(self._make_card(app))

    def _make_card(self, app):
        card = ColumnPanel(role='f-card')
        header = FlowPanel(spacing='medium', align='left')
        name_link = Link(text=app['name'], role='f-link', font_size=18, bold=True)
        name_link.add_event_handler(
            'click', lambda n=app['name'], **e: get_open_form().navigate('app_detail', name=n))
        header.add_component(name_link)
        header.add_component(ui.status_chip(app.get('status')))
        card.add_component(header)

        status = app.get('status') or {}
        domain = f"https://{app['domain']}" if app['domain'] else "not deployed"
        details = (f"{domain}   •   memory {ui.fmt_memory(status.get('memory'))}"
                   f"   •   up {ui.fmt_uptime(status.get('uptime'))}")
        card.add_component(Label(text=details, role='f-muted'))

        actions = FlowPanel(spacing='small', align='left')
        restart = Button(text='Restart', icon='fa:refresh', role='f-btn-tonal',
                         enabled=bool(app.get('deployed')))
        restart.add_event_handler(
            'click', lambda n=app['name'], b=restart, **e: self._restart(n, b))
        logs = Button(text='Logs', icon='fa:file-text-o', role='f-btn-text')
        logs.add_event_handler(
            'click', lambda n=app['name'], **e: get_open_form().navigate('app_detail', name=n, tab='logs'))
        actions.add_component(restart)
        actions.add_component(logs)
        card.add_component(actions)
        return card

    def _restart(self, name, button=None):
        if not ui.confirm_dialog(f"Restart {name}? It will be briefly unavailable.",
                                 ok_label="Restart"):
            return
        if button is not None:
            button.enabled = False
        try:
            api.call('app_action', name, 'restart')
            ui.notify(f"Restarted {name}")
        except Exception as e:
            ui.show_error(e)
        self.refresh(quiet=True)
