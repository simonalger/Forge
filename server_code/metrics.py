"""Host load metrics: CPU, memory, swap, disk and load average.

Three entry points:

  * sample()         — called once a minute by the scheduled-task runner. Reads
                       /proc, appends one averaged sample to
                       forge-config/metrics.json and trims to ~26h of history.
                       CPU% for the minute is the delta of /proc/stat jiffies
                       since the previous sample, so it costs nothing extra.
  * load_now()       — an authenticated call the Load page polls every few
                       seconds for an instantaneous reading (the live gauges).
  * load_history()   — the stored samples, for the trend charts.
  * apps_memory()    — per-managed-app resident memory, from systemd.

Everything degrades gracefully: a metric we can't read comes back as None
rather than raising, so a missing /proc file never breaks the page.
"""
import datetime
import os
import time

from . import _config, _store
from .auth import authenticated

RETENTION = 1560  # samples kept (~26h at one per minute)


def _now_ts():
    return round(datetime.datetime.now(datetime.timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# /proc readers — each returns None (or a tuple of Nones) on any failure.
# ---------------------------------------------------------------------------

def _read_cpu():
    """(total_jiffies, idle_jiffies) from /proc/stat's aggregate 'cpu ' line."""
    try:
        with open('/proc/stat') as f:
            for line in f:
                if line.startswith('cpu '):
                    p = [int(x) for x in line.split()[1:9]]
                    idle = p[3] + (p[4] if len(p) > 4 else 0)  # idle + iowait
                    return sum(p), idle
    except (OSError, ValueError):
        pass
    return None


def _cpu_pct(prev, cur):
    if not prev or not cur:
        return None
    d_total = cur[0] - prev[0]
    d_idle = cur[1] - prev[1]
    if d_total <= 0:
        return None
    return max(0.0, min(100.0, (d_total - d_idle) / d_total * 100.0))


def _mem():
    """(used_bytes, total_bytes, swap_used_bytes, swap_total_bytes)."""
    info = {}
    try:
        with open('/proc/meminfo') as f:
            for line in f:
                key, _, rest = line.partition(':')
                info[key] = int(rest.split()[0]) * 1024  # kB -> bytes
    except (OSError, ValueError, IndexError):
        return None, None, None, None
    total = info.get('MemTotal')
    avail = info.get('MemAvailable')
    used = (total - avail) if (total is not None and avail is not None) else None
    sw_total = info.get('SwapTotal') or 0
    sw_free = info.get('SwapFree') or 0
    return used, total, sw_total - sw_free, sw_total


def _loadavg():
    try:
        with open('/proc/loadavg') as f:
            a, b, c = f.read().split()[:3]
            return [float(a), float(b), float(c)]
    except (OSError, ValueError):
        return None


def _cores():
    try:
        return os.cpu_count() or 1
    except Exception:
        return 1


def _disk_path():
    """The filesystem we care about: where managed apps (and their embedded
    Postgres data) live."""
    try:
        return _config.apps_base_dir()
    except Exception:
        return '/'


def _disk(path):
    """(used_bytes, total_bytes) for the filesystem containing `path`."""
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        return total - free, total
    except OSError:
        return None, None


def _reading(cpu):
    """Assemble a full reading dict given an already-computed cpu percentage."""
    used, total, sw_used, sw_total = _mem()
    d_used, d_total = _disk(_disk_path())
    return {
        't': _now_ts(),
        'cpu': round(cpu, 1) if cpu is not None else None,
        'mem_used': used, 'mem_total': total,
        'sw_used': sw_used, 'sw_total': sw_total,
        'disk_used': d_used, 'disk_total': d_total,
        'la': _loadavg(),
    }


# ---------------------------------------------------------------------------
# The once-a-minute sampler (called from the scheduled-task runner)
# ---------------------------------------------------------------------------

def sample():
    """Append one averaged sample to the metrics store. Cheap; CPU% comes from
    the jiffy delta since the last sample, so the per-minute average is exact."""
    cur = _read_cpu()
    prev = _store.read('metrics').get('prev_cpu')
    cpu = _cpu_pct(prev, cur)
    if cpu is None and cur:
        # No previous reading (first sample after a restart) — take a short
        # in-call delta so the first point isn't blank.
        time.sleep(0.3)
        cpu = _cpu_pct(cur, _read_cpu())
    reading = _reading(cpu)

    def _apply(data):
        samples = data.get('samples') or []
        samples.append(reading)
        data['samples'] = samples[-RETENTION:]
        data['prev_cpu'] = list(cur) if cur else None
        return data

    _store.update('metrics', _apply)


# ---------------------------------------------------------------------------
# Authenticated calls used by the Load page
# ---------------------------------------------------------------------------

@authenticated
def load_now():
    """Instantaneous reading. CPU% is measured over a short in-call window."""
    c1 = _read_cpu()
    time.sleep(0.4)
    cpu = _cpu_pct(c1, _read_cpu())
    reading = _reading(cpu)
    reading['cores'] = _cores()
    return reading


@authenticated
def load_history(span_seconds=86400):
    """Stored samples no older than `span_seconds` (default 24h)."""
    try:
        span = max(60, int(span_seconds))
    except (TypeError, ValueError):
        span = 86400
    cutoff = _now_ts() - span
    samples = _store.read('metrics').get('samples') or []
    return {
        'samples': [s for s in samples if s.get('t', 0) >= cutoff],
        'cores': _cores(),
    }


@authenticated
def apps_memory():
    """Resident memory per managed app, from systemd."""
    from . import systemd_ops
    out = []
    for _, app in sorted(_store.read('apps').items()):
        name = app.get('name')
        try:
            deployed = bool(app.get('domain')) and systemd_ops.unit_exists(name)
            st = (systemd_ops.status(name) if deployed
                  else {'state': 'not-deployed', 'memory': None})
        except Exception:
            st = {'state': 'unknown', 'memory': None}
        out.append({'name': name, 'memory': st.get('memory'), 'state': st.get('state')})
    return out
