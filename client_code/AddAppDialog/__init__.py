from ._anvil_designer import AddAppDialogTemplate
from anvil import *


class AddAppDialog(AddAppDialogTemplate):
    def __init__(self, **properties):
        super().__init__(**properties)

    def app_id_change(self, **event_args):
        if not (self.name_box.text or '').strip():
            self.name_box.text = (self.app_id_box.text or '').strip()

    @property
    def values(self):
        return {
            'app_id': (self.app_id_box.text or '').strip(),
            'name': (self.name_box.text or '').strip(),
            'ssh_key_override': (self.ssh_key_area.text or '').strip(),
        }
