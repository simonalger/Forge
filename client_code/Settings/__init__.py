from ._anvil_designer import SettingsTemplate
from anvil import *

from .. import api, ui


class Settings(SettingsTemplate):
    def __init__(self, **properties):
        super().__init__(**properties)
        self.refresh()

    def refresh(self):
        try:
            s = api.call('get_settings')
            uplink_key = api.call('get_forge_uplink_key')
        except Exception as e:
            ui.show_error(e)
            return
        self.admin_email_box.text = s['admin_email']
        self.anvil_email_box.text = s['anvil_email']
        self.apps_dir_box.text = s['apps_base_dir_configured'] or s['apps_base_dir']
        self.server_cmd_box.text = s['anvil_app_server_cmd']
        self.public_key_area.text = s['global_ssh_public_key'] or ''
        self._has_ssh_key = bool(s.get('has_global_ssh_key'))
        smtp = s.get('smtp') or {}
        self.smtp_host_box.text = smtp.get('host') or ''
        self.smtp_port_box.text = str(smtp.get('port') or 587)
        self.smtp_user_box.text = smtp.get('username') or ''
        self.smtp_from_box.text = smtp.get('from_address') or ''
        self.tls_check.checked = bool(smtp.get('use_tls', True))
        self.uplink_key_box.text = uplink_key or '(not generated yet — launch Forge with run-forge.sh)'

    def save_general_click(self, **event_args):
        try:
            api.call('save_general_settings', self.admin_email_box.text,
                     self.anvil_email_box.text, self.apps_dir_box.text,
                     self.server_cmd_box.text)
            ui.notify("General settings saved")
        except Exception as e:
            ui.show_error(e)

    def save_ssh_click(self, **event_args):
        key = (self.ssh_key_area.text or '').strip()
        if not key:
            ui.show_error("Paste a private key first")
            return
        if getattr(self, '_has_ssh_key', False) and not ui.confirm_dialog(
                "Replace the existing global SSH key? Apps will use the new key "
                "on their next clone or fetch.", ok_label="Replace"):
            return
        try:
            public_key = api.call('save_global_ssh_key', key)
            self.public_key_area.text = public_key or ''
            self.ssh_key_area.text = ''
            self._has_ssh_key = True
            ui.notify("SSH key saved — add the public key to your Anvil account")
        except Exception as e:
            ui.show_error(e)

    def copy_uplink_click(self, **event_args):
        ui.copy_to_clipboard(self.uplink_key_box.text)

    def save_smtp_click(self, **event_args):
        try:
            port = int(self.smtp_port_box.text or 587)
        except ValueError:
            ui.show_error("SMTP port must be a number")
            return
        try:
            api.call('save_smtp_settings', self.smtp_host_box.text, port,
                     self.smtp_user_box.text, self.smtp_password_box.text or None,
                     self.smtp_from_box.text, bool(self.tls_check.checked))
            self.smtp_password_box.text = ''
            ui.notify("SMTP settings saved")
        except Exception as e:
            ui.show_error(e)

    def test_email_click(self, **event_args):
        self.test_email_button.enabled = False
        try:
            ui.notify(api.call('send_test_email'))
        except Exception as e:
            ui.show_error(e)
        finally:
            self.test_email_button.enabled = True

    def regen_uplink_click(self, **event_args):
        if not ui.confirm_dialog(
                "Regenerate Forge's uplink key? Managed apps using the old key "
                "will stop being able to send email until updated, and Forge "
                "must be restarted to pick up the new key.",
                ok_label="Regenerate"):
            return
        try:
            self.uplink_key_box.text = api.call('regenerate_forge_uplink_key')
            ui.notify("New uplink key written — restart Forge to apply it")
        except Exception as e:
            ui.show_error(e)

    def regen_secret_click(self, **event_args):
        if not ui.confirm_dialog(
                "Regenerate the admin secret? Every session (including this one) "
                "will be signed out.",
                ok_label="Regenerate"):
            return
        try:
            new_secret = api.call('regenerate_admin_secret')
        except Exception as e:
            ui.show_error(e)
            return
        panel = ColumnPanel()
        panel.add_component(Label(
            text="Your new admin secret (shown once — copy it now):", role='f-bold'))
        panel.add_component(TextBox(text=new_secret, role=['f-input', 'f-mono'], enabled=False))
        panel.add_component(ui.copy_button(new_secret, tooltip="Copy admin secret"))
        alert(content=panel, title="New admin secret", large=True)
        api.set_token(None)
        open_form('Login')
