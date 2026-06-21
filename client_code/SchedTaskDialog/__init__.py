from ._anvil_designer import SchedTaskDialogTemplate
from anvil import *

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
TYPES = [('Every N minutes', 'minutes'), ('Every N hours', 'hours'),
         ('Every N days', 'days'), ('Every N weeks', 'weeks')]


class SchedTaskDialog(SchedTaskDialogTemplate):
    def __init__(self, available_tasks, task=None, **properties):
        super().__init__(**properties)
        task = task or {}
        current = task.get('task_name')
        items = list(available_tasks or [])
        if current and current not in items:
            items.insert(0, current)
        self.task_dropdown.items = items
        if items:
            self.task_dropdown.selected_value = current or items[0]
        self.type_dropdown.items = TYPES
        self.type_dropdown.selected_value = task.get('schedule_type') or 'minutes'
        self.interval_box.text = str(task.get('schedule_interval') or 1)
        self.dow_dropdown.items = [(d, i) for i, d in enumerate(DAYS)]
        self.dow_dropdown.selected_value = (
            int(task['day_of_week']) if task.get('day_of_week') is not None else 0)
        self.time_box.text = task.get('time_of_day') or '03:00'
        self.enabled_box.checked = bool(task.get('enabled', True))
        self.type_change()

    def type_change(self, **event_args):
        stype = self.type_dropdown.selected_value
        show_time = stype in ('days', 'weeks')
        show_dow = stype == 'weeks'
        self.time_box.visible = show_time
        self.time_label.visible = show_time
        self.dow_dropdown.visible = show_dow
        self.dow_label.visible = show_dow

    @property
    def values(self):
        stype = self.type_dropdown.selected_value
        try:
            interval = max(1, int(self.interval_box.text or 1))
        except ValueError:
            interval = 1
        return {
            'task_name': self.task_dropdown.selected_value,
            'schedule_type': stype,
            'schedule_interval': interval,
            'day_of_week': (self.dow_dropdown.selected_value
                            if stype == 'weeks' else None),
            'time_of_day': ((self.time_box.text or '').strip()
                            if stype in ('days', 'weeks') else None),
            'enabled': bool(self.enabled_box.checked),
        }
