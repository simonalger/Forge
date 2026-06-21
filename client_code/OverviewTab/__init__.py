from ._anvil_designer import OverviewTabTemplate
from anvil import *

from .. import api, ui
from ..DeployDialog import DeployDialog
from ..OpProgressDialog import run_operation


class OverviewTab(OverviewTabTemplate):
    def __init__(self, parent_page, **properties):
        super().__init__(**properties)
        self.page = parent_page
        self.build()

    # ------------------------------------------------------------------
    def build(self):
        d = self.page.details or {}
        status = d.get('status') or {}
        current = d.get('current_ref') or {}
        deployed = d.get('deployed')

        self.info_panel.clear()
        card = ColumnPanel(role='f-card')
        rows = [
            ('Status', f"{status.get('state', '?')} ({status.get('sub') or '—'})"),
            ('Domain', d.get('domain') or '—'),
            ('Internal port', d.get('port') or '—'),
            ('Deployed ref', (f"{d.get('deployed_ref_type')}: {d.get('deployed_ref')}"
                              if d.get('deployed_ref') else '—')),
            ('Checked out', (f"{current.get('branch') or 'detached'} @ {current.get('commit')}"
                             if current.get('commit') else '—')),
            ('Last deployed', ui.fmt_dt(d.get('last_deployed'))),
            ('Memory', ui.fmt_memory(status.get('memory'))),
            ('Uptime', ui.fmt_uptime(status.get('uptime'))),
            ('App directory', d.get('app_dir') or '—'),
            ('SSH key', 'per-app override' if d.get('has_ssh_override') else 'global key'),
            ('Uplink key', d.get('uplink_key') or '(assigned at first deploy)'),
        ]
        for label, value in rows:
            line = FlowPanel(spacing='medium', spacing_above='none', spacing_below='none')
            line.add_component(Label(text=f'{label}:', role='f-bold'))
            line.add_component(Label(text=str(value), role='f-muted'))
            card.add_component(line)
        if d.get('git_error'):
            card.add_component(Label(text=f"git: {d['git_error']}", role='f-danger-text'))
        self.info_panel.add_component(card)

        self.actions_panel.clear()
        running = status.get('state') == 'active'
        for label, icon, handler, enabled in [
            ('Start', 'fa:play', lambda **e: self._action('start'), deployed and not running),
            ('Stop', 'fa:stop', lambda **e: self._action('stop'), deployed and running),
            ('Restart', 'fa:refresh', lambda **e: self._action('restart'), deployed),
            ('Fetch from origin', 'fa:cloud-download', self._fetch, True),
            ('Deploy' if not deployed else 'Change deployed ref', 'fa:rocket',
             self._deploy, True),
            ('SSH key override', 'fa:key', self._edit_ssh_key, True),
        ]:
            btn = Button(text=label, icon=icon, role='f-btn-tonal', enabled=bool(enabled))
            btn.add_event_handler('click', handler)
            self.actions_panel.add_component(btn)

        self.danger_panel.clear()
        delete_btn = Button(text='Delete app', icon='fa:trash', role='f-btn-danger')
        delete_btn.add_event_handler('click', self._delete)
        self.danger_panel.add_component(delete_btn)

    def _refresh(self):
        self.page.refresh_details()
        self.build()

    # ------------------------------------------------------------------
    def _set_actions_enabled(self, enabled):
        for c in self.actions_panel.get_components():
            try:
                c.enabled = enabled
            except Exception:
                pass

    def _action(self, action, **event_args):
        if getattr(self, '_busy', False):
            return
        self._busy = True
        self._set_actions_enabled(False)
        try:
            api.call('app_action', self.page.app_name, action)
            ui.notify(f"{action} OK")
        except Exception as e:
            ui.show_error(e)
        finally:
            self._busy = False
        self._refresh()

    def _fetch(self, **event_args):
        try:
            out = api.call('fetch_app', self.page.app_name)
            alert(out or 'Fetched.', title='git fetch', large=True)
        except Exception as e:
            ui.show_error(e)
        self._refresh()

    def _deploy(self, **event_args):
        # Fetch from origin first so newly-pushed branches/commits are offered.
        try:
            with Notification("Fetching latest from origin…", timeout=None):
                api.call('fetch_app', self.page.app_name)
                self.page.refresh_details()
        except Exception:
            pass
        d = self.page.details
        deployed = d.get('deployed')
        dlg = DeployDialog(d, ask_domain=not deployed)
        title = 'Deploy app' if not deployed else 'Change deployed ref'
        if not alert(content=dlg, title=title, large=True,
                     buttons=[("Go", True), ("Cancel", False)]):
            return
        v = dlg.values
        try:
            if deployed:
                op_id = api.call('change_ref', self.page.app_name, v['ref_type'], v['ref'])
                label = f"Switching {self.page.app_name} to {v['ref']}..."
            else:
                if not v['domain']:
                    ui.show_error("A domain is required to deploy")
                    return
                op_id = api.call('deploy_app', self.page.app_name, v['domain'],
                                 v['ref_type'], v['ref'])
                label = f"Deploying {self.page.app_name} to {v['domain']}..."
        except Exception as e:
            ui.show_error(e)
            return
        run_operation(op_id, label)
        self._refresh()

    def _edit_ssh_key(self, **event_args):
        panel = ColumnPanel()
        panel.add_component(ui.field_label(
            'Per-app SSH private key (blank = use global key)'))
        box = TextArea(role=['f-input', 'f-mono'], height=140)
        panel.add_component(box)
        if alert(content=panel, title='SSH key override', large=True,
                 buttons=[("Save", True), ("Cancel", False)]):
            try:
                api.call('set_app_ssh_key', self.page.app_name, box.text or '')
                ui.notify("SSH key updated")
            except Exception as e:
                ui.show_error(e)
            self._refresh()

    def _delete(self, **event_args):
        check = CheckBox(text="Also delete the app directory — this permanently "
                              "destroys the app's database!")
        panel = ColumnPanel()
        panel.add_component(Label(
            text=f"This removes {self.page.app_name}'s service and nginx config.",
            role='f-muted'))
        panel.add_component(check)
        if not alert(content=panel, title=f"Delete {self.page.app_name}?",
                     buttons=[("Delete", True), ("Cancel", False)]):
            return
        try:
            op_id = api.call('delete_app', self.page.app_name, bool(check.checked))
        except Exception as e:
            ui.show_error(e)
            return
        if run_operation(op_id, f"Deleting {self.page.app_name}..."):
            ui.notify("App deleted")
            get_open_form().navigate('apps')
