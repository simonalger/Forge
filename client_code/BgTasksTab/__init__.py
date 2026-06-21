from ._anvil_designer import BgTasksTabTemplate
from anvil import *
import datetime

from .. import api, ui

STATUS_KIND = {'running': 'ok', 'completed': 'muted', 'failed': 'bad',
               'killed': 'warn', 'missing': 'muted'}


class BgTasksTab(BgTasksTabTemplate):
    def __init__(self, parent_page, **properties):
        super().__init__(**properties)
        self.page = parent_page
        self._loading = False
        self._load_available()
        self.refresh()

    def _load_available(self):
        try:
            names = api.call('list_available_tasks', self.page.app_name)
        except Exception as e:
            ui.show_error(e)
            names = []
        self.task_dropdown.items = names
        if not names:
            self.task_dropdown.placeholder = 'no @background_task functions found'
        self.launch_button.enabled = bool(names)

    def refresh(self, quiet=False):
        if self._loading:
            return
        self._loading = True
        try:
            tasks = api.call('bg_list_tasks', self.page.app_name)
        except Exception as e:
            self._loading = False
            if not quiet:
                self.status_text.text = f"Could not list tasks: {e}"
                self.status_text.visible = True
            return
        finally:
            self._loading = False
        self.status_text.visible = False
        self.list_panel.clear()
        if not tasks:
            self.list_panel.add_component(Label(
                text='No background tasks have run yet.', role='f-muted'))
            return
        tasks = sorted(tasks, key=lambda t: t.get('start_time') or '', reverse=True)
        for task in tasks[:50]:
            self.list_panel.add_component(self._make_row(task))

    def _make_row(self, task):
        card = ColumnPanel(role='f-card-row')
        row = FlowPanel(spacing='medium')
        row.add_component(Label(text=task.get('task_name') or '?', role='f-bold'))
        status = task.get('status') or 'unknown'
        row.add_component(ui.chip(status, STATUS_KIND.get(status, 'muted')))
        started = task.get('start_time')
        row.add_component(Label(text=f"started {ui.fmt_dt(started)}", role='f-muted'))
        if status == 'running' and started:
            try:
                begin = datetime.datetime.fromisoformat(started)
                now = datetime.datetime.now(begin.tzinfo)
                row.add_component(Label(
                    text=f"({ui.fmt_uptime((now - begin).total_seconds())})",
                    role='f-muted'))
            except Exception:
                pass
        if task.get('error'):
            row.add_component(Label(text=str(task['error'])[:120], role='f-danger-text'))
        if status == 'running':
            kill = Button(icon='fa:times', role='f-btn-icon', tooltip='Kill task')
            kill.add_event_handler(
                'click', lambda t=task.get('id'), **e: self._kill(t))
            row.add_component(kill)
        card.add_component(row)
        return card

    def _kill(self, task_id):
        if not ui.confirm_dialog("Kill this running task?", ok_label="Kill"):
            return
        try:
            api.call('bg_kill_task', self.page.app_name, task_id)
            ui.notify("Kill signal sent")
        except Exception as e:
            ui.show_error(e)
        self.refresh(quiet=True)

    def launch_click(self, **event_args):
        name = self.task_dropdown.selected_value
        if not name or getattr(self, '_launching', False):
            return
        self._launching = True
        self.launch_button.enabled = False
        try:
            api.call('bg_launch_task', self.page.app_name, name)
            ui.notify(f"Launched {name}")
        except Exception as e:
            ui.show_error(e)
        finally:
            self._launching = False
            self.launch_button.enabled = True
        self.refresh(quiet=True)

    def refresh_click(self, **event_args):
        self._load_available()
        self.refresh()

    def refresh_timer_tick(self, **event_args):
        self.refresh(quiet=True)
