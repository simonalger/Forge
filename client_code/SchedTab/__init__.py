from ._anvil_designer import SchedTabTemplate
from anvil import *

from .. import api, ui
from ..SchedTaskDialog import SchedTaskDialog


class SchedTab(SchedTabTemplate):
    def __init__(self, parent_page, **properties):
        super().__init__(**properties)
        self.page = parent_page
        self._available = None
        self.refresh()

    def _available_tasks(self):
        if self._available is None:
            try:
                self._available = api.call('list_available_tasks', self.page.app_name)
            except Exception as e:
                ui.show_error(e)
                self._available = []
        return self._available

    def refresh(self):
        try:
            tasks = api.call('sched_list', self.page.app_name)
        except Exception as e:
            self.status_text.text = str(e)
            self.status_text.visible = True
            return
        self.status_text.visible = False
        self.list_panel.clear()
        if not tasks:
            self.list_panel.add_component(Label(
                text='No scheduled tasks for this app yet.', role='f-muted'))
            return
        for task in tasks:
            self.list_panel.add_component(self._make_row(task))

    def _make_row(self, task):
        card = ColumnPanel(role='f-card-row')
        row = FlowPanel(spacing='medium')
        toggle = CheckBox(checked=bool(task.get('enabled')), tooltip='Enabled')
        toggle.add_event_handler(
            'change', lambda t=task, s=toggle, **e: self._toggle(t, s.checked))
        row.add_component(toggle)
        row.add_component(Label(text=task['task_name'], role='f-bold'))
        row.add_component(Label(text=ui.describe_schedule(task), role='f-muted'))
        edit = Button(icon='fa:pencil', role='f-btn-icon', tooltip='Edit')
        edit.add_event_handler('click', lambda t=task, **e: self._edit(t))
        row.add_component(edit)
        delete = Button(icon='fa:trash', role='f-btn-icon', tooltip='Delete')
        delete.add_event_handler('click', lambda t=task, **e: self._delete(t))
        row.add_component(delete)
        card.add_component(row)

        last = task.get('last_run')
        status = task.get('last_run_status')
        status_part = f" ({status})" if status else ""
        card.add_component(Label(
            text=(f"last run {ui.fmt_dt(last)}{status_part}   •   "
                  f"next run {ui.fmt_dt(task.get('next_run'))}"),
            role='f-small'))
        return card

    def _toggle(self, task, enabled):
        try:
            api.call('sched_set_enabled', task['id'], enabled)
            ui.notify("Enabled" if enabled else "Disabled", timeout=2)
        except Exception as e:
            ui.show_error(e)
        self.refresh()

    def _edit(self, task=None):
        dlg = SchedTaskDialog(self._available_tasks(), task=task)
        title = "Edit scheduled task" if task else "Add scheduled task"
        if not alert(content=dlg, title=title, large=True,
                     buttons=[("Save", True), ("Cancel", False)]):
            return
        values = dlg.values
        if not values['task_name']:
            ui.show_error("Pick a background task to schedule")
            return
        try:
            api.call('sched_save', self.page.app_name, values,
                     task['id'] if task else None)
            ui.notify("Saved")
        except Exception as e:
            ui.show_error(e)
        self.refresh()

    def _delete(self, task):
        if not ui.confirm_dialog(f"Delete the schedule for '{task['task_name']}'?",
                                 ok_label="Delete"):
            return
        try:
            api.call('sched_delete', task['id'])
        except Exception as e:
            ui.show_error(e)
        self.refresh()

    def add_click(self, **event_args):
        self._edit(None)
