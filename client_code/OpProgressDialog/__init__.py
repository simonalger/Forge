from ._anvil_designer import OpProgressDialogTemplate
from anvil import *

from .. import api, ui


class OpProgressDialog(OpProgressDialogTemplate):
    """Polls a long-running server operation and shows its log."""

    def __init__(self, op_id, label="Working...", **properties):
        super().__init__(**properties)
        self.op_id = op_id
        self.succeeded = None
        self.heading_label.text = label
        self.poll_timer_tick()

    def poll_timer_tick(self, **event_args):
        if self.succeeded is not None:
            return
        try:
            op = api.call('get_operation', self.op_id)
        except Exception as e:
            self._finish(False, str(e))
            return
        if op is None:
            self._finish(False, "Operation not found")
            return
        self.log_area.text = op.get('log') or ''
        if op.get('status') == 'done':
            self._finish(True)
        elif op.get('status') == 'error':
            self._finish(False, op.get('error'))

    def _finish(self, ok, error=None):
        self.succeeded = ok
        self.poll_timer.interval = 0
        self.status_panel.clear()
        if ok:
            self.status_panel.add_component(ui.chip('finished', 'ok'))
        else:
            self.status_panel.add_component(ui.chip('failed', 'bad'))
            if error:
                self.log_area.text = (self.log_area.text or '') + f"\n{error}"
        self.close_button.enabled = True

    def close_click(self, **event_args):
        self.raise_event('x-close-alert', value=bool(self.succeeded))


def run_operation(op_id, label):
    """Open the dialog and block until the operation finishes. True on success."""
    return alert(content=OpProgressDialog(op_id, label=label),
                 title='', large=True, dismissible=False, buttons=[])
