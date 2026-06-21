from ._anvil_designer import LoginTemplate
from anvil import *

from .. import api


class Login(LoginTemplate):
    def __init__(self, **properties):
        super().__init__(**properties)
        if api.logged_in():
            open_form('Shell')

    def login_click(self, **event_args):
        secret = (self.secret_box.text or '').strip()
        if not secret:
            self.error_text.text = "Enter the admin secret."
            self.error_text.visible = True
            return
        self.login_button.enabled = False
        self.error_text.visible = False
        try:
            ok = api.login(secret)
        except Exception:
            self.error_text.text = "Couldn't reach Forge — try again in a moment."
            self.error_text.visible = True
            return
        finally:
            self.login_button.enabled = True
        if ok:
            open_form('Shell')
        else:
            self.error_text.text = "That secret is not correct."
            self.error_text.visible = True
