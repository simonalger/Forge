from ._anvil_designer import ShellTemplate
from anvil import *

from .. import api, ui


class Shell(ShellTemplate):
    def __init__(self, page='dashboard', **page_kwargs):
        properties = {k: page_kwargs.pop(k) for k in list(page_kwargs)
                      if k in ('item',)}
        super().__init__(**properties)
        self._shell_el = None
        self._wire_sidebar()
        self._sync_theme_link()
        self.navigate(page, **page_kwargs)

    def _wire_sidebar(self):
        """Wire the mobile hamburger/backdrop toggle directly in the DOM, so it
        does not depend on a script in anvil.yaml's (cloud-managed) head_html."""
        try:
            import anvil.js
            root = anvil.js.get_dom_node(self)
            shell = root.querySelector('#forge-shell') or root
            self._shell_el = shell
            ham = root.querySelector('.forge-hamburger')
            backdrop = root.querySelector('.forge-backdrop')
            if ham is not None:
                ham.addEventListener('click', lambda e: shell.classList.toggle('sidebar-open'))
            if backdrop is not None:
                backdrop.addEventListener('click', lambda e: shell.classList.remove('sidebar-open'))
        except Exception:
            self._shell_el = None

    def _close_sidebar(self):
        try:
            if self._shell_el is not None:
                self._shell_el.classList.remove('sidebar-open')
        except Exception:
            pass

    def _sync_theme_link(self):
        dark = ui.current_theme() == 'dark'
        self.theme_link.text = 'Light mode' if dark else 'Dark mode'
        self.theme_link.icon = 'fa:sun-o' if dark else 'fa:moon-o'

    def theme_link_click(self, **event_args):
        ui.toggle_theme()
        self._sync_theme_link()

    def navigate(self, page, **kwargs):
        from ..Dashboard import Dashboard
        from ..Apps import Apps
        from ..AppDetail import AppDetail
        from ..Settings import Settings
        pages = {'dashboard': Dashboard, 'apps': Apps,
                 'app_detail': AppDetail, 'settings': Settings}
        form_cls = pages.get(page, Dashboard)
        self.content_panel.clear()
        self.content_panel.add_component(form_cls(**kwargs))
        self._close_sidebar()  # close the mobile slide-out after navigating
        selected = 'apps' if page == 'app_detail' else page
        for link, key in ((self.nav_dashboard, 'dashboard'),
                          (self.nav_apps, 'apps'),
                          (self.nav_settings, 'settings')):
            link.role = ['f-nav', 'f-nav-active'] if key == selected else 'f-nav'

    def nav_dashboard_click(self, **event_args):
        self.navigate('dashboard')

    def nav_apps_click(self, **event_args):
        self.navigate('apps')

    def nav_settings_click(self, **event_args):
        self.navigate('settings')

    def nav_logout_click(self, **event_args):
        api.logout()
