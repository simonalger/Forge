from ._anvil_designer import DeployDialogTemplate
from anvil import *

from .. import api, ui

TRACK = 'Latest commit on a branch'
PIN = 'A specific commit'


class DeployDialog(DeployDialogTemplate):
    """Pick a domain (deploy only) and a branch/commit to run."""

    def __init__(self, app, ask_domain=True, **properties):
        super().__init__(**properties)
        self.app = app
        self.domain_box.visible = ask_domain
        self.domain_label.visible = ask_domain
        if app.get('domain'):
            self.domain_box.text = app['domain']
        self.mode_dropdown.items = [TRACK, PIN]
        self.mode_dropdown.selected_value = (
            PIN if app.get('deployed_ref_type') == 'commit' else TRACK)
        branches = app.get('branches') or ['master']
        self.branch_dropdown.items = branches
        default_branch = app.get('deployed_ref') if app.get('deployed_ref_type') == 'branch' else None
        self.branch_dropdown.selected_value = (
            default_branch if default_branch in branches
            else ('master' if 'master' in branches else branches[0]))
        self.mode_change()

    def mode_change(self, **event_args):
        pinning = self.mode_dropdown.selected_value == PIN
        self.commit_dropdown.visible = pinning
        if pinning:
            self._load_commits()

    def branch_change(self, **event_args):
        if self.commit_dropdown.visible:
            self._load_commits()

    def _load_commits(self):
        try:
            commits = api.call('get_app_commits', self.app['name'],
                               self.branch_dropdown.selected_value)
        except Exception as e:
            ui.show_error(e)
            commits = []
        self.commit_dropdown.items = [
            (f"{c['short']}  {c['date'][:10]}  {c['message'][:60]}", c['hash'])
            for c in commits]
        if commits:
            self.commit_dropdown.selected_value = commits[0]['hash']

    @property
    def values(self):
        pinning = self.mode_dropdown.selected_value == PIN
        return {
            'domain': (self.domain_box.text or '').strip().lower(),
            'ref_type': 'commit' if pinning else 'branch',
            'ref': (self.commit_dropdown.selected_value if pinning
                    else self.branch_dropdown.selected_value),
        }
