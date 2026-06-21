"""Read systemd journal logs for managed apps."""
import subprocess

from . import _config
from .auth import authenticated


@authenticated
def get_app_logs(name, lines=200):
    _config.validate_app_name(name)
    lines = max(10, min(int(lines), 2000))
    unit = f"anvil-{name}"
    try:
        return subprocess.check_output(
            ['journalctl', '-u', unit, '-n', str(lines), '--no-pager', '-o', 'short-iso'],
            stderr=subprocess.STDOUT, text=True, timeout=30)
    except subprocess.CalledProcessError as e:
        return (f"Could not read the journal for {unit}:\n{e.output}\n\n"
                "Hint: the user running Forge must be in the 'systemd-journal' group:\n"
                "  sudo usermod -aG systemd-journal $USER   (then log out and back in)")
    except FileNotFoundError:
        return "journalctl is not available on this system."
