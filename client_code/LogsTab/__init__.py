from ._anvil_designer import LogsTabTemplate
from anvil import *
import anvil.js

from .. import api, ui


class LogsTab(LogsTabTemplate):
    def __init__(self, parent_page, **properties):
        super().__init__(**properties)
        self.page = parent_page
        self._loading = False
        self.refresh()

    def refresh(self, quiet=False):
        if self._loading:
            return
        self._loading = True
        try:
            text = api.call('get_app_logs', self.page.app_name, 200)
        except Exception as e:
            if not quiet:
                ui.show_error(e)
            return
        finally:
            self._loading = False
        if text != self.log_area.text:
            self.log_area.text = text
            self._scroll_to_bottom()

    def _scroll_to_bottom(self):
        try:
            node = anvil.js.get_dom_node(self.log_area)
            textarea = node if node.tagName == 'TEXTAREA' else node.querySelector('textarea')
            if textarea is not None:
                textarea.scrollTop = textarea.scrollHeight
        except Exception:
            pass

    def refresh_click(self, **event_args):
        self.refresh()

    def refresh_timer_tick(self, **event_args):
        self.refresh(quiet=True)
