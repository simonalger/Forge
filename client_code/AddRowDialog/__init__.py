from ._anvil_designer import AddRowDialogTemplate
from anvil import *

from .. import ui

UNEDITABLE = ('link_single', 'link_multiple', 'liveObject', 'liveObjectArray', 'media')

HINTS = {
    'number': 'number',
    'datetime': 'YYYY-MM-DDTHH:MM:SS',
    'date': 'YYYY-MM-DD',
    'simpleObject': 'JSON (or plain text)',
}


class AddRowDialog(AddRowDialogTemplate):
    """A form with one input per (editable) column of the target table."""

    def __init__(self, columns, **properties):
        super().__init__(**properties)
        self._inputs = {}
        for col in columns:
            name, col_type = col['name'], col['type']
            if col_type in UNEDITABLE:
                self.fields_panel.add_component(Label(
                    text=f"{name} ({col_type}) — cannot be set from Forge",
                    role='f-small'))
                continue
            if col_type == 'bool':
                widget = CheckBox(text=name)
            else:
                self.fields_panel.add_component(
                    ui.field_label(f"{name} ({col_type})"))
                widget = TextBox(role='f-input', placeholder=HINTS.get(col_type, ''))
            self._inputs[name] = (widget, col_type)
            self.fields_panel.add_component(widget)

    @property
    def values(self):
        out = {}
        for name, (widget, col_type) in self._inputs.items():
            if col_type == 'bool':
                out[name] = bool(widget.checked)
            else:
                text = (widget.text or '').strip()
                if text != '':
                    out[name] = text
        return out
