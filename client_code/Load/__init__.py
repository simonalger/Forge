"""The Load panel (embedded at the top of the Dashboard): how hard the host
is working.

Two data paths feed it:
  * server history (one sample/minute, kept ~26h) backs every timespan chart;
  * a live reading polled every 5s animates the gauges and densifies the
    short spans (the live points sit in front of the minute-resolution history).

The gauges and charts are hand-built SVG injected into one container, so they
match Forge's amber theme exactly rather than dragging in a charting library.
All styling lives in theme/assets/theme.css.
"""
import math

from ._anvil_designer import LoadTemplate
from anvil import *
import anvil.js
from anvil.js.window import document

from .. import api, ui

SPANS = [('5m', 300), ('15m', 900), ('1h', 3600), ('6h', 21600), ('24h', 86400)]
SPAN_LABEL = {secs: label for label, secs in SPANS}
LIVE_CAP = 720  # live readings kept client-side (~1h at 5s)


def _health_color(frac):
    """Green below 70%, amber to ~88%, red above — matches Forge's chip palette."""
    if frac is None:
        return '#94a3b8'
    if frac < 0.70:
        return '#34d399'
    if frac < 0.88:
        return '#f59e0b'
    return '#f87171'


def _esc(text):
    return (str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


def _gauge_svg(pct, cap=''):
    circ = 2 * math.pi * 50
    if pct is None:
        big, color, dash = '—', '#94a3b8', 0.0
    else:
        pct = max(0.0, min(100.0, pct))
        big = f'{pct:.0f}%'
        color = _health_color(pct / 100.0)
        dash = pct / 100.0 * circ
    return f'''<svg viewBox="0 0 120 120" class="gauge-svg">
      <circle class="gauge-track" cx="60" cy="60" r="50"/>
      <circle class="gauge-val" cx="60" cy="60" r="50" stroke="{color}"
        stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 60 60)"/>
      <text class="gauge-pct" x="60" y="56">{big}</text>
      <text class="gauge-cap" x="60" y="76">{_esc(cap)}</text>
    </svg>'''


def _smooth_path(pts):
    """A Catmull-Rom -> cubic-bezier path through pts; looks elegant even when
    a 5-minute view has only a handful of points."""
    if not pts:
        return ''
    if len(pts) == 1:
        x, y = pts[0]
        return f'M {x:.1f},{y:.1f}'
    d = f'M {pts[0][0]:.1f},{pts[0][1]:.1f}'
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1x, c1y = p1[0] + (p2[0] - p0[0]) / 6.0, p1[1] + (p2[1] - p0[1]) / 6.0
        c2x, c2y = p2[0] - (p3[0] - p1[0]) / 6.0, p2[1] - (p3[1] - p1[1]) / 6.0
        d += f' C {c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {p2[0]:.1f},{p2[1]:.1f}'
    return d


def _area_chart_svg(series, key, t0, t1, span_label, max_y=100):
    W, H = 1000, 210
    padL, padR, padT, padB = 8, 12, 12, 26
    plotW, plotH = W - padL - padR, H - padT - padB
    base_y = padT + plotH
    span = max(1, t1 - t0)

    grid = ''
    for frac in (0, .25, .5, .75, 1):
        y = padT + (1 - frac) * plotH
        grid += f'<line class="chart-grid" x1="{padL}" y1="{y:.1f}" x2="{W - padR}" y2="{y:.1f}"/>'
        grid += f'<text class="chart-ylbl" x="{padL + 2}" y="{y - 4:.1f}">{int(frac * max_y)}%</text>'
    grid += f'<text class="chart-xlbl" x="{padL + 2}" y="{H - 7}">-{span_label}</text>'
    grid += f'<text class="chart-xlbl chart-xlbl-end" x="{W - padR}" y="{H - 7}">now</text>'

    pts = []
    for t, v in series:
        if v is None:
            continue
        x = min(max(padL + (t - t0) / span * plotW, padL), W - padR)
        y = padT + (1 - min(v, max_y) / max_y) * plotH
        pts.append((x, y))

    body = ''
    if len(pts) >= 2:
        line = _smooth_path(pts)
        area = line + f' L {pts[-1][0]:.1f},{base_y:.1f} L {pts[0][0]:.1f},{base_y:.1f} Z'
        body = (f'<path d="{area}" fill="url(#grad-{key})"/>'
                f'<path d="{line}" fill="none" stroke="url(#line-{key})" '
                f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    if pts:
        ex, ey = pts[-1]
        body += (f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="6" fill="#fb923c" fill-opacity="0.25"/>'
                 f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.5" fill="#fb923c"/>')

    return f'''<svg viewBox="0 0 {W} {H}" class="chart-svg">
      <defs>
        <linearGradient id="grad-{key}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#f59e0b" stop-opacity="0.40"/>
          <stop offset="1" stop-color="#f59e0b" stop-opacity="0"/>
        </linearGradient>
        <linearGradient id="line-{key}" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stop-color="#fbbf24"/>
          <stop offset="1" stop-color="#ea580c"/>
        </linearGradient>
      </defs>
      {grid}{body}
    </svg>'''


class Load(LoadTemplate):
    def __init__(self, **properties):
        super().__init__(**properties)
        self._span = 300
        self._history = []   # one-per-minute samples from the server (≤26h)
        self._live = []      # 5s live readings collected while the page is open
        self._apps = []      # per-app memory
        self._now = None     # latest live reading
        self._cores = 1
        self._el = None
        self._mount()
        self._fetch_history()
        self._fetch_apps()
        self._poll_live()
        self._render()

    # --- DOM plumbing ------------------------------------------------------
    def _mount(self):
        try:
            host = anvil.js.get_dom_node(self.canvas)
            self._el = document.createElement('div')
            host.appendChild(self._el)
            self._el.addEventListener('click', self._on_click)
        except Exception:
            self._el = None

    def _on_click(self, e):
        try:
            target = e.target.closest('[data-span]')
            if target is not None:
                self._span = int(target.getAttribute('data-span'))
                self._render()
        except Exception:
            pass

    # --- data --------------------------------------------------------------
    def _fetch_history(self):
        try:
            res = api.call('load_history', 86400)
            self._history = res.get('samples') or []
            self._cores = res.get('cores') or self._cores
        except Exception:
            pass  # keep the last good history; the Dashboard owns the disconnect banner

    def _fetch_apps(self):
        try:
            self._apps = api.call('apps_memory') or []
        except Exception:
            pass  # a missing per-app breakdown shouldn't blank the page

    def _poll_live(self):
        try:
            now = api.call('load_now')
            self._now = now
            self._cores = now.get('cores') or self._cores
            self._live.append(now)
            if len(self._live) > LIVE_CAP:
                self._live = self._live[-LIVE_CAP:]
        except Exception:
            pass  # hold the last reading; the gauges simply don't advance

    def live_tick(self, **event_args):
        self._poll_live()
        self._render()

    def history_tick(self, **event_args):
        self._fetch_history()
        self._fetch_apps()
        self._render()

    # --- series helpers ----------------------------------------------------
    def _now_t(self):
        if self._now and self._now.get('t'):
            return self._now['t']
        if self._live:
            return self._live[-1]['t']
        if self._history:
            return self._history[-1]['t']
        return 0

    @staticmethod
    def _value(sample, kind):
        if kind == 'cpu':
            return sample.get('cpu')
        if kind == 'mem':
            t = sample.get('mem_total')
            return (sample.get('mem_used') / t * 100.0) if t else None
        if kind == 'disk':
            t = sample.get('disk_total')
            return (sample.get('disk_used') / t * 100.0) if t else None
        return None

    def _series(self, kind):
        """History (1-min, older) then live (5s, recent) within the span — the
        live points pick up where the minute-resolution history leaves off."""
        t1 = self._now_t()
        t0 = t1 - self._span
        live = [(s['t'], self._value(s, kind)) for s in self._live if s.get('t', 0) >= t0]
        first_live = live[0][0] if live else None
        hist = [(s['t'], self._value(s, kind)) for s in self._history
                if s.get('t', 0) >= t0 and (first_live is None or s['t'] < first_live - 30)]
        return hist + live, t0, t1

    # --- rendering ---------------------------------------------------------
    def _render(self):
        if self._el is None:
            return
        try:
            self._el.innerHTML = self._html()
        except Exception:
            pass

    def _html(self):
        n = self._now or {}
        cores = self._cores or 1
        span_label = SPAN_LABEL.get(self._span, '')

        # span toggle
        btns = ''.join(
            f'<button class="load-span-btn{" active" if secs == self._span else ""}" '
            f'data-span="{secs}">{label}</button>'
            for label, secs in SPANS)
        spans = f'<div class="load-spans">{btns}</div>'

        # gauges
        cpu = n.get('cpu')
        mem_used, mem_total = n.get('mem_used'), n.get('mem_total')
        disk_used, disk_total = n.get('disk_used'), n.get('disk_total')
        sw_used, sw_total = n.get('sw_used'), n.get('sw_total')
        mem_pct = (mem_used / mem_total * 100.0) if mem_total else None
        disk_pct = (disk_used / disk_total * 100.0) if disk_total else None

        cpu_tile = self._tile('CPU', _gauge_svg(cpu), f'{cores} cores')
        if not sw_total:
            swap = 'no swap'
        elif sw_used:
            swap = f'swap {ui.fmt_memory(sw_used)} / {ui.fmt_memory(sw_total)}'
        else:
            swap = f'swap idle ({ui.fmt_memory(sw_total)})'
        mem_tile = self._tile(
            'Memory', _gauge_svg(mem_pct),
            f'{ui.fmt_memory(mem_used)} / {ui.fmt_memory(mem_total)} · {swap}')
        disk_tile = self._tile(
            'Disk', _gauge_svg(disk_pct),
            f'{ui.fmt_memory(disk_used)} / {ui.fmt_memory(disk_total)} · apps volume')
        load_tile = self._load_tile(n.get('la'), cores)
        tiles = f'<div class="load-tiles">{cpu_tile}{mem_tile}{disk_tile}{load_tile}</div>'

        # trend charts
        charts = ''.join(
            self._chart_card(icon, title, kind, now_label)
            for icon, title, kind, now_label in (
                ('fa:microchip', 'CPU', 'cpu',
                 f'{cpu:.0f}%' if cpu is not None else '—'),
                ('fa:server', 'Memory', 'mem',
                 f'{mem_pct:.0f}%' if mem_pct is not None else '—'),
                ('fa:hdd-o', 'Disk', 'disk',
                 f'{disk_pct:.0f}%' if disk_pct is not None else '—')))
        charts = f'<div class="load-charts">{charts}</div>'

        apps = self._apps_card(mem_total)
        return f'<div class="load-wrap">{spans}{tiles}{charts}{apps}</div>'

    def _tile(self, label, gauge, sub):
        return (f'<div class="load-tile">'
                f'<div class="load-tile-head">{_esc(label)}</div>'
                f'<div class="load-gauge">{gauge}</div>'
                f'<div class="load-tile-sub">{_esc(sub)}</div></div>')

    def _load_tile(self, la, cores):
        la = la or [None, None, None]
        labels = ('1 min', '5 min', '15 min')
        items = ''
        for value, lbl in zip(la, labels):
            if value is None:
                num, color = '—', '#94a3b8'
            else:
                num = f'{value:.2f}'
                color = _health_color(value / cores)
            items += (f'<div class="la-item"><div class="la-num" style="color:{color}">{num}</div>'
                      f'<div class="la-lbl">{lbl}</div></div>')
        return (f'<div class="load-tile">'
                f'<div class="load-tile-head">Load average</div>'
                f'<div class="la-row">{items}</div>'
                f'<div class="load-tile-sub">{cores} cores</div></div>')

    def _chart_card(self, icon, title, kind, now_label):
        series, t0, t1 = self._series(kind)
        has_data = any(v is not None for _, v in series)
        if has_data:
            inner = _area_chart_svg(series, kind, t0, t1, SPAN_LABEL.get(self._span, ''))
        else:
            inner = ('<div class="load-empty">Collecting data — the first points '
                     'appear within a minute.</div>')
        return (f'<div class="load-card">'
                f'<div class="load-card-head">'
                f'<span class="load-card-title">{_esc(title)}</span>'
                f'<span class="load-card-now">{_esc(now_label)}</span></div>'
                f'<div class="load-chart">{inner}</div></div>')

    def _apps_card(self, mem_total):
        rows = []
        for app in self._apps:
            name = _esc(app.get('name'))
            mem = app.get('memory')
            state = app.get('state')
            if mem and mem_total:
                pct = max(1.0, min(100.0, mem / mem_total * 100.0))
                bar = (f'<div class="app-bar"><div class="app-bar-fill" '
                       f'style="width:{pct:.1f}%"></div></div>')
                value = ui.fmt_memory(mem)
            else:
                bar = '<div class="app-bar"></div>'
                value = '—' if state in ('not-deployed', None) else 'stopped'
            rows.append(f'<div class="app-row"><span class="app-name">{name}</span>'
                        f'{bar}<span class="app-mem">{_esc(value)}</span></div>')
        if not rows:
            return ''
        return (f'<div class="load-card"><div class="load-card-head">'
                f'<span class="load-card-title">Memory by app</span></div>'
                f'<div class="app-list">{"".join(rows)}</div></div>')
